// Exported C API, lifecycle, bootstrap, and DllMain for cef_wrapper
// Licensed under MIT (c) 2026 Jeyfar

#include "cef_handlers.h"
#include "wrapper_state.h"

#include <chrono>
#include <cstdio>
#include <filesystem>
#include <thread>
#include <vector>

#include "include/cef_command_line.h"
#include "include/cef_navigation_entry.h"
#include "include/cef_sandbox_win.h"
#include "include/cef_version_info.h"

namespace fs = std::filesystem;

static std::mutex g_subprocess_mutex;
static std::wstring g_subprocess_path;

// ---------- Callback setters ----------
extern "C" CEF_API void cefwrapper_set_fullscreen_callback(FullscreenCallback callback) { g_fullscreen_callback.store(callback); }
extern "C" CEF_API void cefwrapper_set_favicon_callback(FaviconCallback callback) { g_favicon_callback.store(callback); }
extern "C" CEF_API void cefwrapper_set_loading_callback(LoadingStateCallback callback) { g_loading_callback.store(callback); }
extern "C" CEF_API void cefwrapper_set_popup_callback(PopupCallback callback) { g_popup_callback.store(callback); }
extern "C" CEF_API void cefwrapper_set_title_callback(TitleCallback callback) { g_title_callback.store(callback); }
extern "C" CEF_API void cefwrapper_set_address_callback(AddressCallback callback) { g_address_callback.store(callback); }
extern "C" CEF_API void cefwrapper_set_key_callback(KeyEventCallback callback) { g_key_callback.store(callback); }
extern "C" CEF_API void cefwrapper_set_context_menu_callback(ContextMenuCallback callback) { g_context_menu_callback.store(callback); }
extern "C" CEF_API void cefwrapper_set_download_start_callback(DownloadStartCallback callback) { g_download_start_callback.store(callback); }
extern "C" CEF_API void cefwrapper_set_download_progress_callback(DownloadProgressCallback callback) { g_download_progress_callback.store(callback); }

extern "C" CEF_API int cefwrapper_register_scheme(const char* scheme_name, SchemeRequestCallback callback) {
    if (!scheme_name || !scheme_name[0] || !callback) return 0;
    std::string scheme(scheme_name);
    for (char& c : scheme) {
        c = static_cast<char>(std::tolower(static_cast<unsigned char>(c)));
    }
    {
        std::lock_guard<std::mutex> lk(g_scheme_mutex);
        g_scheme_handlers[scheme] = callback;
    }
    if (g_cef_initialized.load()) {
        RunOnUI([scheme]() {
            CefRegisterSchemeHandlerFactory(scheme, "", CreateCustomSchemeFactory(scheme));
        });
    }
    return 1;
}

extern "C" CEF_API int cefwrapper_register_scheme_stream(
    const char* scheme_name,
    SchemeStreamOpenCallback on_open,
    SchemeStreamReadCallback on_read,
    SchemeStreamCloseCallback on_close) {
    if (!scheme_name || !scheme_name[0] || !on_open || !on_read) return 0;
    std::string scheme(scheme_name);
    for (char& c : scheme) {
        c = static_cast<char>(std::tolower(static_cast<unsigned char>(c)));
    }
    {
        std::lock_guard<std::mutex> lk(g_scheme_mutex);
        StreamSchemeCallbacks cbs;
        cbs.on_open = on_open;
        cbs.on_read = on_read;
        cbs.on_close = on_close;
        g_stream_scheme_handlers[scheme] = cbs;
    }
    if (g_cef_initialized.load()) {
        RunOnUI([scheme]() {
            CefRegisterSchemeHandlerFactory(scheme, "", CreateCustomSchemeFactory(scheme));
        });
    }
    return 1;
}

extern "C" CEF_API void cefwrapper_set_scheme_cors(const char* scheme_name, const char* allowed_origins) {
    if (!scheme_name || !scheme_name[0]) return;
    std::string scheme(scheme_name);
    for (char& c : scheme) {
        c = static_cast<char>(std::tolower(static_cast<unsigned char>(c)));
    }
    std::lock_guard<std::mutex> lk(g_scheme_mutex);
    if (allowed_origins && allowed_origins[0]) {
        g_scheme_cors_origins[scheme] = std::string(allowed_origins);
    } else {
        g_scheme_cors_origins.erase(scheme);
    }
}

// ---------- Downloads ----------
extern "C" CEF_API void cefwrapper_set_download_dir(const wchar_t* dir_path) {
    std::lock_guard<std::mutex> lk(g_download_dir_mutex);
    g_download_dir = (dir_path && wcslen(dir_path) > 0) ? std::wstring(dir_path) : L"";
}

extern "C" CEF_API void cefwrapper_cancel_download(uint32_t download_id) {
    CefRefPtr<CefDownloadItemCallback> cb;
    {
        std::lock_guard<std::mutex> lk(g_downloads_mutex);
        auto it = g_active_downloads.find(download_id);
        if (it != g_active_downloads.end()) {
            cb = it->second;
            g_active_downloads.erase(it);
        }
    }
    if (cb) {
        RunOnUI([cb]() {
            CEF_REQUIRE_UI_THREAD();
            cb->Cancel();
        });
    }
}

// ---------- Lifecycle ----------
extern "C" CEF_API const char* cefwrapper_get_version() {
    static std::string s_version;
    if (s_version.empty()) {
        char buf[160] = {0};
        std::snprintf(
            buf, sizeof(buf),
            "CEF %d.%d.%d / Chromium %d.%d.%d.%d",
            cef_version_info(0), cef_version_info(1), cef_version_info(2),
            cef_version_info(4), cef_version_info(5), cef_version_info(6), cef_version_info(7));
        s_version = buf;
    }
    return s_version.c_str();
}

extern "C" CEF_API void cefwrapper_set_subprocess_path(const wchar_t* exe_path) {
    std::lock_guard<std::mutex> lk(g_subprocess_mutex);
    g_subprocess_path = (exe_path && exe_path[0]) ? std::wstring(exe_path) : L"";
}

extern "C" CEF_API int cefwrapper_execute_process(void* hinstance) {
    HINSTANCE hInst = hinstance ? reinterpret_cast<HINSTANCE>(hinstance) : GetModuleHandleW(nullptr);
    CefMainArgs main_args(hInst);
    CefRefPtr<CefApp> app = new SimpleApp();
    return CefExecuteProcess(main_args, app, nullptr);
}

extern "C" CEF_API int cefwrapper_initialize(const wchar_t* cache_path, const wchar_t* locale, int argc, const wchar_t** argv) {
    if (g_cef_initialized.load()) return 1;
    g_shutting_down.store(false);

    {
        std::lock_guard<std::mutex> lk(g_switches_mutex);
        g_extra_switches.clear();
        if (argv && argc > 1) {
            for (int i = 1; i < argc; ++i) {
                if (!argv[i] || !argv[i][0]) continue;
                std::string s = CefString(argv[i]).ToString();
                while (!s.empty() && s.front() == '-') s.erase(s.begin());
                if (!s.empty()) g_extra_switches.push_back(std::move(s));
            }
        }
    }

    fs::path dll_dir;
    {
        HMODULE mod = GetThisModuleHandle();
        wchar_t module_path[MAX_PATH] = {0};
        if (mod && GetModuleFileNameW(mod, module_path, static_cast<DWORD>(std::size(module_path))) != 0) {
            dll_dir = fs::path(module_path).parent_path();
        } else {
            dll_dir = fs::current_path();
            OutputDebugStringW(L"cefwrapper_initialize: GetModuleFileNameW falló, usando current_path() como fallback\n");
        }
    }

    fs::path subprocess_path;
    {
        std::lock_guard<std::mutex> lk(g_subprocess_mutex);
        if (!g_subprocess_path.empty()) {
            subprocess_path = fs::path(g_subprocess_path);
        }
    }
    if (subprocess_path.empty()) {
        fs::path custom_helper = dll_dir / "cef_helper.exe";
        if (fs::exists(custom_helper)) {
            subprocess_path = custom_helper;
        } else {
            subprocess_path = dll_dir / "cef_wrapper.exe";
        }
    }

    CefSettings settings;
    if (cache_path && wcslen(cache_path) > 0) {
        std::wstring cache_wstr(cache_path);
        CefString(&settings.cache_path).FromWString(cache_wstr);
        CefString(&settings.root_cache_path).FromWString(cache_wstr);
    }
    CefString(&settings.browser_subprocess_path).FromWString(subprocess_path.wstring());

    if (locale && wcslen(locale) > 0) {
        CefString(&settings.locale).FromWString(std::wstring(locale));
        CefString(&settings.accept_language_list).FromWString(std::wstring(locale));
    }

    settings.no_sandbox = true;

    g_app = new SimpleApp();
    CefMainArgs main_args(GetThisModuleHandle());
    bool ok = CefInitialize(main_args, settings, g_app.get(), NULL) != 0;
    g_cef_initialized.store(ok);
    if (!ok) {
        g_app = nullptr;
    }
    return ok ? 1 : 0;
}

static void CreateBrowserOnUI(uint64 parent_win_id, const std::string& url, int x, int y, int w, int h) {
    CEF_REQUIRE_UI_THREAD();
    if (g_shutting_down.load()) {
        DecrementAtomicPositive(g_pending_creates);
        return;
    }

    CefWindowInfo window_info;
    // Alloy evita la UI/ventanas propias de Chrome runtime en browsers embebidos
    window_info.runtime_style = CEF_RUNTIME_STYLE_ALLOY;
    CefBrowserSettings browser_settings;
    HWND parent_hwnd = reinterpret_cast<HWND>(static_cast<UINT_PTR>(parent_win_id));
    CefRect crect(x, y, (w > 0 ? w : 800), (h > 0 ? h : 600));

    bool is_child = false;
    if (IsWindow(parent_hwnd)) {
        window_info.SetAsChild(parent_hwnd, crect);
        is_child = true;
        LONG style = GetWindowLong(parent_hwnd, GWL_STYLE);
        if (!(style & WS_CLIPCHILDREN)) {
            SetWindowLong(parent_hwnd, GWL_STYLE, style | WS_CLIPCHILDREN);
        }
    }

    {
        std::lock_guard<std::mutex> lk(g_map_mutex);
        BrowserEntry be;
        be.parent_winid = parent_win_id;
        be.browser = nullptr;
        be.browser_hwnd = 0;
        be.anchor_x = is_child ? 0 : x;
        be.anchor_y = is_child ? 0 : y;
        be.last_w = (w > 0 ? w : 800);
        be.last_h = (h > 0 ? h : 600);
        be.url = url;
        g_map[parent_win_id] = be;
    }

    CefRefPtr<SimpleLifeSpanHandler> life = new SimpleLifeSpanHandler(parent_win_id);
    CefRefPtr<SimpleClient> client = new SimpleClient(life);

    bool queued = CefBrowserHost::CreateBrowser(
        window_info, client.get(), CefString(url), browser_settings, nullptr, nullptr);
    if (!queued) {
        {
            std::lock_guard<std::mutex> lk(g_map_mutex);
            g_map.erase(parent_win_id);
        }
        DecrementAtomicPositive(g_pending_creates);
    }
}

extern "C" CEF_API int cefwrapper_create_browser(uint64 parent_win_id, const char* url, int w, int h) {
    return cefwrapper_create_browser_ex(parent_win_id, 0, 0, w, h, url);
}

extern "C" CEF_API int cefwrapper_create_browser_ex(uint64 parent_win_id, int x, int y, int w, int h, const char* url) {
    if (!g_cef_initialized.load() || g_shutting_down.load()) return 0;
    std::string url_str = url ? std::string(url) : std::string("about:blank");

    g_pending_creates.fetch_add(1);
    RunOnUI([parent_win_id, url_str, x, y, w, h]() {
        CreateBrowserOnUI(parent_win_id, url_str, x, y, w, h);
    });
    return 1;
}

extern "C" CEF_API void cefwrapper_destroy_browser(uint64 browser_or_parent_winid) {
    if (!g_cef_initialized.load()) return;

    CefRefPtr<CefBrowserHost> host;
    {
        std::lock_guard<std::mutex> lk(g_map_mutex);
        auto it = g_map.find(browser_or_parent_winid);
        if (it == g_map.end()) {
            for (auto iter = g_map.begin(); iter != g_map.end(); ++iter) {
                if (iter->second.browser_hwnd == browser_or_parent_winid) {
                    it = iter;
                    break;
                }
            }
        }
        if (it != g_map.end() && !it->second.closing) {
            it->second.closing = true;
            if (it->second.browser) {
                host = it->second.browser->GetHost();
            }
        }
    }

    if (host) {
        RunOnUI([host]() {
            CEF_REQUIRE_UI_THREAD();
            host->CloseBrowser(true);
        });
    }
}

extern "C" CEF_API uint64 cefwrapper_get_browser_hwnd(uint64 parent_win_id) {
    std::lock_guard<std::mutex> lk(g_map_mutex);
    auto it = g_map.find(parent_win_id);
    if (it != g_map.end()) return it->second.browser_hwnd;
    return 0;
}

extern "C" CEF_API const char* cefwrapper_get_title(uint64 browser_hwnd_or_parent) {
    thread_local std::string title_buf;
    std::string title;
    {
        std::lock_guard<std::mutex> lk(g_map_mutex);
        auto it = g_map.find(browser_hwnd_or_parent);
        if (it != g_map.end()) {
            title = it->second.title;
        } else {
            for (const auto& p : g_map) {
                if (p.second.browser_hwnd == browser_hwnd_or_parent) {
                    title = p.second.title;
                    break;
                }
            }
        }
    }
    title_buf = std::move(title);
    return title_buf.c_str();
}

extern "C" CEF_API const char* cefwrapper_get_url(uint64 browser_hwnd_or_parent) {
    thread_local std::string url_buf;
    std::string url;
    {
        std::lock_guard<std::mutex> lk(g_map_mutex);
        auto it = g_map.find(browser_hwnd_or_parent);
        if (it != g_map.end()) {
            url = it->second.url;
        } else {
            for (const auto& p : g_map) {
                if (p.second.browser_hwnd == browser_hwnd_or_parent) {
                    url = p.second.url;
                    break;
                }
            }
        }
    }
    if (url.empty()) return nullptr;
    url_buf = std::move(url);
    return url_buf.c_str();
}

extern "C" CEF_API int cefwrapper_is_loading(uint64 browser_hwnd_or_parent) {
    std::lock_guard<std::mutex> lk(g_map_mutex);
    auto it = g_map.find(browser_hwnd_or_parent);
    if (it != g_map.end()) return it->second.is_loading ? 1 : 0;
    for (const auto& p : g_map) {
        if (p.second.browser_hwnd == browser_hwnd_or_parent) return p.second.is_loading ? 1 : 0;
    }
    return 0;
}

extern "C" CEF_API int cefwrapper_can_go_back(uint64 browser_hwnd_or_parent) {
    std::lock_guard<std::mutex> lk(g_map_mutex);
    auto it = g_map.find(browser_hwnd_or_parent);
    if (it != g_map.end()) return it->second.can_go_back ? 1 : 0;
    for (const auto& p : g_map) {
        if (p.second.browser_hwnd == browser_hwnd_or_parent) return p.second.can_go_back ? 1 : 0;
    }
    return 0;
}

extern "C" CEF_API int cefwrapper_can_go_forward(uint64 browser_hwnd_or_parent) {
    std::lock_guard<std::mutex> lk(g_map_mutex);
    auto it = g_map.find(browser_hwnd_or_parent);
    if (it != g_map.end()) return it->second.can_go_forward ? 1 : 0;
    for (const auto& p : g_map) {
        if (p.second.browser_hwnd == browser_hwnd_or_parent) return p.second.can_go_forward ? 1 : 0;
    }
    return 0;
}

namespace {

std::string JsonEscape(const std::string& s) {
    std::string out;
    out.reserve(s.size() + 8);
    for (unsigned char c : s) {
        switch (c) {
            case '"':  out += "\\\""; break;
            case '\\': out += "\\\\"; break;
            case '\b': out += "\\b"; break;
            case '\f': out += "\\f"; break;
            case '\n': out += "\\n"; break;
            case '\r': out += "\\r"; break;
            case '\t': out += "\\t"; break;
            default:
                if (c < 0x20) {
                    char buf[8];
                    snprintf(buf, sizeof(buf), "\\u%04x", c);
                    out += buf;
                } else {
                    out.push_back(static_cast<char>(c));
                }
        }
    }
    return out;
}

class NavEntryCollector : public CefNavigationEntryVisitor {
public:
    std::string json = "[";
    bool first = true;

    bool Visit(CefRefPtr<CefNavigationEntry> entry, bool current, int index, int total) override {
        (void)total;
        if (!entry || !entry->IsValid()) return true;
        if (!first) json += ",";
        first = false;
        std::string title = entry->GetTitle().ToString();
        std::string url = entry->GetDisplayURL().ToString();
        if (url.empty()) url = entry->GetURL().ToString();
        json += "{\"index\":";
        json += std::to_string(index);
        json += ",\"current\":";
        json += (current ? "true" : "false");
        json += ",\"title\":\"";
        json += JsonEscape(title);
        json += "\",\"url\":\"";
        json += JsonEscape(url);
        json += "\"}";
        return true;
    }

    IMPLEMENT_REFCOUNTING(NavEntryCollector);
};

}  // namespace

extern "C" CEF_API const char* cefwrapper_get_navigation_entries(uint64 browser_hwnd_or_parent) {
    thread_local std::string nav_buf;
    nav_buf = "[]";
    if (!g_cef_initialized.load() || !CefCurrentlyOn(TID_UI)) {
        return nav_buf.c_str();
    }
    CefRefPtr<CefBrowser> browser = FindBrowser(browser_hwnd_or_parent);
    if (!browser || !browser->GetHost()) {
        return nav_buf.c_str();
    }
    CefRefPtr<NavEntryCollector> collector = new NavEntryCollector();
    browser->GetHost()->GetNavigationEntries(collector, false);
    collector->json += "]";
    nav_buf = std::move(collector->json);
    return nav_buf.c_str();
}

extern "C" CEF_API void cefwrapper_do_message_loop_work() {
    if (!g_cef_initialized.load()) return;
    CefDoMessageLoopWork();
}

// ---------- Navigation ----------
extern "C" CEF_API void cefwrapper_reload(uint64 id) {
    CefRefPtr<CefBrowser> browser = FindBrowser(id);
    if (!browser) return;
    RunOnUI([browser]() { CEF_REQUIRE_UI_THREAD(); browser->Reload(); });
}

extern "C" CEF_API void cefwrapper_reload_ignore_cache(uint64 id) {
    CefRefPtr<CefBrowser> browser = FindBrowser(id);
    if (!browser) return;
    RunOnUI([browser]() { CEF_REQUIRE_UI_THREAD(); browser->ReloadIgnoreCache(); });
}

extern "C" CEF_API void cefwrapper_stop_load(uint64 id) {
    CefRefPtr<CefBrowser> browser = FindBrowser(id);
    if (!browser) return;
    RunOnUI([browser]() { CEF_REQUIRE_UI_THREAD(); browser->StopLoad(); });
}

extern "C" CEF_API void cefwrapper_set_url(uint64 id, const char* url) {
    if (!url) return;
    CefRefPtr<CefBrowser> browser = FindBrowser(id);
    if (!browser) return;
    RunOnUI([browser, url_str = std::string(url)]() {
        CEF_REQUIRE_UI_THREAD();
        CefRefPtr<CefFrame> frame = browser->GetMainFrame();
        if (frame) frame->LoadURL(url_str);
    });
}

extern "C" CEF_API void cefwrapper_GoBack(uint64 id) {
    CefRefPtr<CefBrowser> browser = FindBrowser(id);
    if (!browser) return;
    RunOnUI([browser]() { CEF_REQUIRE_UI_THREAD(); if (browser->CanGoBack()) browser->GoBack(); });
}

extern "C" CEF_API void cefwrapper_GoForward(uint64 id) {
    CefRefPtr<CefBrowser> browser = FindBrowser(id);
    if (!browser) return;
    RunOnUI([browser]() { CEF_REQUIRE_UI_THREAD(); if (browser->CanGoForward()) browser->GoForward(); });
}

// ---------- Scripting & frame actions ----------
extern "C" CEF_API void cefwrapper_ExecuteJavaScript(uint64 id, const char* script, const char* frame_name) {
    if (!script) return;
    CefRefPtr<CefBrowser> browser = FindBrowser(id);
    if (!browser) return;
    std::string script_str = script;
    std::string frame_str = frame_name ? frame_name : "";
    RunOnUI([browser, script_str, frame_str]() {
        CEF_REQUIRE_UI_THREAD();
        CefRefPtr<CefFrame> frame = frame_str.empty()
            ? browser->GetMainFrame()
            : browser->GetFrameByName(frame_str);
        if (frame) frame->ExecuteJavaScript(script_str, frame->GetURL(), 0);
    });
}

extern "C" CEF_API void cefwrapper_undo(uint64 id)        { RunFrameAction(id, [](CefRefPtr<CefFrame> f) { f->Undo(); }); }
extern "C" CEF_API void cefwrapper_redo(uint64 id)        { RunFrameAction(id, [](CefRefPtr<CefFrame> f) { f->Redo(); }); }
extern "C" CEF_API void cefwrapper_cut(uint64 id)         { RunFrameAction(id, [](CefRefPtr<CefFrame> f) { f->Cut(); }); }
extern "C" CEF_API void cefwrapper_copy(uint64 id)        { RunFrameAction(id, [](CefRefPtr<CefFrame> f) { f->Copy(); }); }
extern "C" CEF_API void cefwrapper_paste(uint64 id)       { RunFrameAction(id, [](CefRefPtr<CefFrame> f) { f->Paste(); }); }
extern "C" CEF_API void cefwrapper_delete(uint64 id)      { RunFrameAction(id, [](CefRefPtr<CefFrame> f) { f->Delete(); }); }
extern "C" CEF_API void cefwrapper_select_all(uint64 id)  { RunFrameAction(id, [](CefRefPtr<CefFrame> f) { f->SelectAll(); }); }
extern "C" CEF_API void cefwrapper_view_source(uint64 id) { RunFrameAction(id, [](CefRefPtr<CefFrame> f) { f->ViewSource(); }); }

extern "C" CEF_API void cefwrapper_print(uint64 id) {
    CefRefPtr<CefBrowser> browser = FindBrowser(id);
    if (!browser) return;
    CefRefPtr<CefBrowserHost> host = browser->GetHost();
    if (!host) return;
    RunOnUI([host]() { CEF_REQUIRE_UI_THREAD(); host->Print(); });
}

// ---------- Shutdown ----------
extern "C" CEF_API void cefwrapper_shutdown() {
    if (!g_cef_initialized.load()) return;
    if (g_shutting_down.exchange(true)) return;

    ClearAllCallbacks();

    std::vector<CefRefPtr<CefDownloadItemCallback>> downloads_to_cancel;
    {
        std::lock_guard<std::mutex> lk(g_downloads_mutex);
        for (auto& p : g_active_downloads) {
            if (p.second) downloads_to_cancel.push_back(p.second);
        }
        g_active_downloads.clear();
    }
    for (auto& dl_cb : downloads_to_cancel) {
        RunOnUI([dl_cb]() {
            CEF_REQUIRE_UI_THREAD();
            dl_cb->Cancel();
        });
    }
    downloads_to_cancel.clear();

    std::vector<CefRefPtr<CefBrowserHost>> hosts_to_close;
    {
        std::lock_guard<std::mutex> lk(g_map_mutex);
        for (auto& p : g_map) {
            if (!p.second.closing && p.second.browser) {
                p.second.closing = true;
                CefRefPtr<CefBrowserHost> host = p.second.browser->GetHost();
                if (host) hosts_to_close.push_back(host);
            }
        }
    }

    for (auto& host : hosts_to_close) {
        RunOnUI([host]() {
            CEF_REQUIRE_UI_THREAD();
            host->CloseBrowser(true);
        });
    }
    hosts_to_close.clear();

    auto deadline = std::chrono::steady_clock::now() + std::chrono::seconds(5);
    while ((g_alive_browsers.load() > 0 || g_pending_creates.load() > 0) &&
           std::chrono::steady_clock::now() < deadline) {
        CefDoMessageLoopWork();
        std::this_thread::sleep_for(std::chrono::milliseconds(5));
    }

    for (int i = 0; i < 5; ++i) {
        CefDoMessageLoopWork();
        std::this_thread::sleep_for(std::chrono::milliseconds(5));
    }

    {
        std::lock_guard<std::mutex> lk(g_map_mutex);
        g_map.clear();
    }

    g_app = nullptr;
    CefShutdown();
    g_cef_initialized.store(false);
    g_shutting_down.store(false);
}

// ---------- Bootstrap Support ----------
#if defined(CEF_USE_BOOTSTRAP)
CEF_BOOTSTRAP_EXPORT int RunWinMain(HINSTANCE hInstance,
                                    LPTSTR lpCmdLine,
                                    int nCmdShow,
                                    void* sandbox_info,
                                    cef_version_info_t* version_info) {
    (void)lpCmdLine;
    (void)nCmdShow;
    (void)version_info;

    CefMainArgs main_args(hInstance);
    CefRefPtr<CefApp> app = new SimpleApp();
    return CefExecuteProcess(main_args, app, sandbox_info);
}
#endif  // CEF_USE_BOOTSTRAP

BOOL APIENTRY DllMain(HMODULE hModule, DWORD ul_reason_for_call, LPVOID lpReserved) {
    (void)hModule;
    (void)lpReserved;
    return TRUE;
}
