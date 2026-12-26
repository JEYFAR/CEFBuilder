// Internal shared state implementation for cef_wrapper
// Licensed under MIT (c) 2026 Jeyfar

#include "wrapper_state.h"

std::unordered_map<uint64, BrowserEntry> g_map;
std::mutex g_map_mutex;
std::unordered_map<uint32_t, CefRefPtr<CefDownloadItemCallback>> g_active_downloads;
std::mutex g_downloads_mutex;
std::wstring g_download_dir;
std::mutex g_download_dir_mutex;
std::unordered_map<std::string, SchemeRequestCallback> g_scheme_handlers;
std::unordered_map<std::string, StreamSchemeCallbacks> g_stream_scheme_handlers;
std::unordered_map<std::string, std::string> g_scheme_cors_origins;
std::mutex g_scheme_mutex;
std::vector<std::string> g_extra_switches;
std::mutex g_switches_mutex;

CefRefPtr<CefApp> g_app;
std::atomic<bool> g_cef_initialized{false};
std::atomic<bool> g_shutting_down{false};
std::atomic<int> g_alive_browsers{0};
std::atomic<int> g_pending_creates{0};

std::atomic<FullscreenCallback>       g_fullscreen_callback{nullptr};
std::atomic<FaviconCallback>          g_favicon_callback{nullptr};
std::atomic<LoadingStateCallback>     g_loading_callback{nullptr};
std::atomic<PopupCallback>            g_popup_callback{nullptr};
std::atomic<TitleCallback>            g_title_callback{nullptr};
std::atomic<AddressCallback>          g_address_callback{nullptr};
std::atomic<KeyEventCallback>         g_key_callback{nullptr};
std::atomic<ContextMenuCallback>      g_context_menu_callback{nullptr};
std::atomic<DownloadStartCallback>    g_download_start_callback{nullptr};
std::atomic<DownloadProgressCallback> g_download_progress_callback{nullptr};

HMODULE GetThisModuleHandle() {
    HMODULE h = NULL;
    if (!GetModuleHandleExW(
            GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS | GET_MODULE_HANDLE_EX_FLAG_UNCHANGED_REFCOUNT,
            reinterpret_cast<LPCWSTR>(GetThisModuleHandle), &h)) {
        h = GetModuleHandleW(NULL);
    }
    return h;
}

uint64 FindTargetId(CefRefPtr<CefBrowser> browser) {
    if (!browser) return 0;
    std::lock_guard<std::mutex> lk(g_map_mutex);
    for (const auto& p : g_map) {
        if (p.second.browser && p.second.browser->IsSame(browser)) {
            return p.second.parent_winid ? p.second.parent_winid : p.second.browser_hwnd;
        }
    }
    return 0;
}

CefRefPtr<CefBrowser> FindBrowser(uint64 browser_or_parent) {
    std::lock_guard<std::mutex> lk(g_map_mutex);
    auto it = g_map.find(browser_or_parent);
    if (it != g_map.end()) return it->second.browser;
    for (const auto& p : g_map) {
        if (p.second.browser_hwnd == browser_or_parent) return p.second.browser;
    }
    return nullptr;
}

void DecrementAtomicPositive(std::atomic<int>& counter) {
    int val = counter.load();
    while (val > 0 && !counter.compare_exchange_weak(val, val - 1)) {
    }
}

void RunOnUI(std::function<void()> fn) {
    if (!CefCurrentlyOn(TID_UI)) {
        CefPostTask(TID_UI, CefRefPtr<CefTask>(new LambdaTask(std::move(fn))));
    } else {
        fn();
    }
}

void RunFrameAction(uint64 browser_hwnd_or_parent, std::function<void(CefRefPtr<CefFrame>)> action) {
    CefRefPtr<CefBrowser> browser = FindBrowser(browser_hwnd_or_parent);
    if (!browser) return;
    RunOnUI([browser, action = std::move(action)]() {
        CEF_REQUIRE_UI_THREAD();
        CefRefPtr<CefFrame> frame = browser->GetFocusedFrame();
        if (!frame) frame = browser->GetMainFrame();
        if (frame) action(frame);
    });
}

void ClearAllCallbacks() {
    g_fullscreen_callback.store(nullptr);
    g_favicon_callback.store(nullptr);
    g_loading_callback.store(nullptr);
    g_popup_callback.store(nullptr);
    g_title_callback.store(nullptr);
    g_address_callback.store(nullptr);
    g_key_callback.store(nullptr);
    g_context_menu_callback.store(nullptr);
    g_download_start_callback.store(nullptr);
    g_download_progress_callback.store(nullptr);
    {
        std::lock_guard<std::mutex> lk(g_scheme_mutex);
        g_scheme_handlers.clear();
        g_stream_scheme_handlers.clear();
        g_scheme_cors_origins.clear();
    }
}
