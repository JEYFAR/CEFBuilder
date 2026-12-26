// CEF Handler implementations for cef_wrapper
// Licensed under MIT (c) 2026 Jeyfar

#include "cef_handlers.h"

#include <algorithm>
#include <cstring>
#include <filesystem>
#include <set>
#include <sstream>
#include <thread>
#include <vector>

#include "include/cef_command_line.h"
#include "include/cef_resource_handler.h"

namespace fs = std::filesystem;

namespace {

constexpr int kCustomSchemeOptions =
    CEF_SCHEME_OPTION_STANDARD |
    CEF_SCHEME_OPTION_SECURE |
    CEF_SCHEME_OPTION_CORS_ENABLED |
    CEF_SCHEME_OPTION_FETCH_ENABLED;

struct SchemeResponseBuffer {
    int status_code = 404;
    std::string mime_type = "text/plain; charset=utf-8";
    std::vector<uint8_t> body;
    bool written = false;
};

void WriteSchemeResponse(void* ctx, int status_code, const char* mime_type, const uint8_t* data, int data_len) {
    if (!ctx) return;
    auto* buf = static_cast<SchemeResponseBuffer*>(ctx);
    buf->status_code = status_code > 0 ? status_code : 200;
    buf->mime_type = (mime_type && mime_type[0]) ? std::string(mime_type) : std::string("application/octet-stream");
    if (data && data_len > 0) {
        buf->body.assign(data, data + data_len);
    } else {
        buf->body.clear();
    }
    buf->written = true;
}

// Opcional: quema aquí orígenes CORS permitidos en el binario de la DLL (ej. "https://miapp.com" o "*").
// Si está vacío, se usa lo configurado en runtime vía cefwrapper_set_scheme_cors() (por defecto: solo el mismo esquema).
constexpr const char* kBakedCorsOrigins = "";

bool EqualsIgnoreCase(const std::string& a, const std::string& b) {
    if (a.size() != b.size()) return false;
    return std::equal(a.begin(), a.end(), b.begin(),
                      [](char x, char y) {
                          return std::tolower(static_cast<unsigned char>(x)) ==
                                 std::tolower(static_cast<unsigned char>(y));
                      });
}

std::string TrimWhitespace(const std::string& s) {
    size_t start = 0;
    while (start < s.size() && (s[start] == ' ' || s[start] == '\t' || s[start] == '\r' || s[start] == '\n')) ++start;
    size_t end = s.size();
    while (end > start && (s[end - 1] == ' ' || s[end - 1] == '\t' || s[end - 1] == '\r' || s[end - 1] == '\n')) --end;
    return s.substr(start, end - start);
}

bool IsMutationMethod(const std::string& method) {
    return EqualsIgnoreCase(method, "POST") ||
           EqualsIgnoreCase(method, "PUT") ||
           EqualsIgnoreCase(method, "PATCH") ||
           EqualsIgnoreCase(method, "DELETE");
}

std::string ResolveAllowedCorsOrigin(const std::string& scheme, const std::string& origin) {
    std::string policy = (kBakedCorsOrigins && kBakedCorsOrigins[0]) ? std::string(kBakedCorsOrigins) : std::string();
    if (policy.empty()) {
        std::lock_guard<std::mutex> lk(g_scheme_mutex);
        auto it = g_scheme_cors_origins.find(scheme);
        if (it != g_scheme_cors_origins.end()) policy = it->second;
    }

    std::string prefix = scheme + "://";
    if (origin.size() >= prefix.size() && EqualsIgnoreCase(origin.substr(0, prefix.size()), prefix)) {
        return origin;
    }
    if (!policy.empty()) {
        std::string trimmed = TrimWhitespace(policy);
        if (trimmed == "*") {
            return "*";
        }
        if (!origin.empty()) {
            std::stringstream ss(trimmed);
            std::string item;
            while (std::getline(ss, item, ',')) {
                std::string cand = TrimWhitespace(item);
                if (!cand.empty() && (cand == "*" || EqualsIgnoreCase(cand, origin))) {
                    return (cand == "*") ? "*" : origin;
                }
            }
        }
    }
    return "";
}

bool IsRequestOriginAuthorized(const std::string& scheme, const std::string& method, const std::string& origin) {
    if (EqualsIgnoreCase(method, "OPTIONS")) return true;
    if (IsMutationMethod(method)) {
        // Todo POST/PUT/PATCH/DELETE requiere un Origin explícito y autorizado (bloquea CSRF desde webs externas)
        return !origin.empty() && !ResolveAllowedCorsOrigin(scheme, origin).empty();
    }
    // GET/HEAD sin Origin (navegación directa) permitido; si trae Origin externo, validar política
    if (!origin.empty()) {
        return !ResolveAllowedCorsOrigin(scheme, origin).empty();
    }
    return true;
}

void ApplyMimeAndCors(CefRefPtr<CefResponse> response,
                      const std::string& raw_mime,
                      const std::string& scheme,
                      const std::string& origin) {
    // CefResponse::SetMimeType requiere solo el MIME base (ej. "text/html"), sin "; charset=..."
    std::string mime = raw_mime;
    std::string charset;
    auto semi = mime.find(';');
    if (semi != std::string::npos) {
        std::string rest = mime.substr(semi + 1);
        mime = mime.substr(0, semi);
        auto pos = rest.find("charset=");
        if (pos != std::string::npos) {
            charset = rest.substr(pos + 8);
            while (!charset.empty() && (charset.front() == ' ' || charset.front() == '"')) charset.erase(charset.begin());
            while (!charset.empty() && (charset.back() == ' ' || charset.back() == '"' || charset.back() == ';')) charset.pop_back();
        }
    }
    while (!mime.empty() && mime.back() == ' ') mime.pop_back();
    response->SetMimeType(mime.empty() ? "application/octet-stream" : mime);
    if (!charset.empty()) {
        response->SetCharset(charset);
    }

    std::string allow_origin = ResolveAllowedCorsOrigin(scheme, origin);
    if (!allow_origin.empty()) {
        response->SetHeaderByName("Access-Control-Allow-Origin", allow_origin, true);
        response->SetHeaderByName("Access-Control-Allow-Methods", "GET, POST, PUT, PATCH, DELETE, OPTIONS", true);
        response->SetHeaderByName("Access-Control-Allow-Headers", "*", true);
        response->SetHeaderByName("Access-Control-Max-Age", "86400", true);
    }
}

std::vector<uint8_t> ExtractPostBytes(CefRefPtr<CefRequest> request) {
    std::vector<uint8_t> post_bytes;
    CefRefPtr<CefPostData> post = request ? request->GetPostData() : nullptr;
    if (post) {
        CefPostData::ElementVector elements;
        post->GetElements(elements);
        for (const auto& elem : elements) {
            if (elem && elem->GetType() == PDE_TYPE_BYTES && elem->GetBytesCount() > 0) {
                size_t n = elem->GetBytesCount();
                size_t old_sz = post_bytes.size();
                post_bytes.resize(old_sz + n);
                elem->GetBytes(n, post_bytes.data() + old_sz);
            }
        }
    }
    return post_bytes;
}

class CustomSchemeResourceHandler : public CefResourceHandler {
public:
    explicit CustomSchemeResourceHandler(std::string scheme) : scheme_(std::move(scheme)) {}

    bool Open(CefRefPtr<CefRequest> request, bool& handle_request, CefRefPtr<CefCallback> callback) override {
        (void)callback;
        handle_request = true;
        if (g_shutting_down.load() || !request) return false;

        SchemeRequestCallback cb = nullptr;
        {
            std::lock_guard<std::mutex> lk(g_scheme_mutex);
            auto it = g_scheme_handlers.find(scheme_);
            if (it != g_scheme_handlers.end()) cb = it->second;
        }
        if (!cb) return false;

        std::string method = request->GetMethod().ToString();
        std::string url = request->GetURL().ToString();
        origin_ = request->GetHeaderByName("Origin").ToString();
        if (EqualsIgnoreCase(method, "OPTIONS")) {
            resp_.status_code = 204;
            resp_.mime_type = "text/plain";
            resp_.body.clear();
            resp_.written = true;
            return true;
        }
        if (!IsRequestOriginAuthorized(scheme_, method, origin_)) {
            resp_.status_code = 403;
            resp_.mime_type = "text/plain; charset=utf-8";
            const char* msg = "Forbidden";
            resp_.body.assign(msg, msg + 9);
            resp_.written = true;
            return true;
        }
        std::vector<uint8_t> post_bytes = ExtractPostBytes(request);

        int handled = cb(
            method.c_str(),
            url.c_str(),
            post_bytes.empty() ? nullptr : post_bytes.data(),
            static_cast<int>(post_bytes.size()),
            &WriteSchemeResponse,
            &resp_);

        if (!handled || !resp_.written) {
            resp_.status_code = 404;
            resp_.mime_type = "text/plain; charset=utf-8";
            const char* msg = "Not Found";
            resp_.body.assign(msg, msg + 9);
        }
        return true;
    }

    void GetResponseHeaders(CefRefPtr<CefResponse> response, int64_t& response_length, CefString& redirectUrl) override {
        (void)redirectUrl;
        response->SetStatus(resp_.status_code);
        ApplyMimeAndCors(response, resp_.mime_type, scheme_, origin_);
        response_length = static_cast<int64_t>(resp_.body.size());
    }

    bool Read(void* data_out, int bytes_to_read, int& bytes_read, CefRefPtr<CefResourceReadCallback> callback) override {
        (void)callback;
        if (offset_ >= resp_.body.size()) {
            bytes_read = 0;
            return false;
        }
        size_t avail = resp_.body.size() - offset_;
        size_t chunk = (static_cast<size_t>(bytes_to_read) < avail) ? static_cast<size_t>(bytes_to_read) : avail;
        std::memcpy(data_out, resp_.body.data() + offset_, chunk);
        offset_ += chunk;
        bytes_read = static_cast<int>(chunk);
        return true;
    }

    void Cancel() override {}

private:
    std::string scheme_;
    std::string origin_;
    SchemeResponseBuffer resp_;
    size_t offset_ = 0;
    IMPLEMENT_REFCOUNTING(CustomSchemeResourceHandler);
};

class StreamSchemeResourceHandler : public CefResourceHandler {
public:
    StreamSchemeResourceHandler(std::string scheme, StreamSchemeCallbacks cbs)
        : scheme_(std::move(scheme)), cbs_(cbs) {}

    ~StreamSchemeResourceHandler() override {
        RequestClose();
    }

    bool Open(CefRefPtr<CefRequest> request, bool& handle_request, CefRefPtr<CefCallback> callback) override {
        if (g_shutting_down.load() || !request || !cbs_.on_open || !cbs_.on_read) {
            handle_request = true;
            return false;
        }
        std::string method = request->GetMethod().ToString();
        std::string url = request->GetURL().ToString();
        origin_ = request->GetHeaderByName("Origin").ToString();
        if (EqualsIgnoreCase(method, "OPTIONS")) {
            status_code_ = 204;
            mime_type_ = "text/plain";
            content_length_ = 0;
            handle_request = true;
            return true;
        }
        if (!IsRequestOriginAuthorized(scheme_, method, origin_)) {
            status_code_ = 403;
            mime_type_ = "text/plain; charset=utf-8";
            static_body_ = "Forbidden";
            content_length_ = static_cast<int64_t>(static_body_.size());
            handle_request = true;
            return true;
        }
        std::vector<uint8_t> post_bytes = ExtractPostBytes(request);

        handle_request = false;
        CefRefPtr<StreamSchemeResourceHandler> self(this);
        // Hilo dedicado por operación para que un stream lento (ej. ffmpeg) no bloquee otros streams ni TID_FILE_USER_VISIBLE
        std::thread([self, method = std::move(method), url = std::move(url),
                     post_bytes = std::move(post_bytes), callback]() {
            if (self->canceled_.load() || g_shutting_down.load()) {
                callback->Cancel();
                return;
            }
            int status = 200;
            char mime_buf[256] = {0};
            int64_t content_len = -1;
            void* handle = self->cbs_.on_open(
                method.c_str(),
                url.c_str(),
                post_bytes.empty() ? nullptr : post_bytes.data(),
                static_cast<int>(post_bytes.size()),
                &status,
                mime_buf,
                static_cast<int>(sizeof(mime_buf)),
                &content_len);

            if (self->canceled_.load() || g_shutting_down.load()) {
                if (handle && self->cbs_.on_close) self->cbs_.on_close(handle);
                callback->Cancel();
                return;
            }

            if (!handle) {
                self->status_code_ = 404;
                self->mime_type_ = "text/plain; charset=utf-8";
                self->static_body_ = "Not Found";
                self->content_length_ = static_cast<int64_t>(self->static_body_.size());
            } else {
                bool close_now = false;
                {
                    std::lock_guard<std::mutex> lk(self->handle_mtx_);
                    if (self->close_pending_ || self->canceled_.load()) {
                        close_now = true;
                    } else {
                        self->stream_handle_ = handle;
                        self->status_code_ = status > 0 ? status : 200;
                        self->mime_type_ = mime_buf[0] ? std::string(mime_buf) : std::string("application/octet-stream");
                        self->content_length_ = content_len;
                    }
                }
                if (close_now) {
                    if (self->cbs_.on_close) self->cbs_.on_close(handle);
                    callback->Cancel();
                    return;
                }
            }
            callback->Continue();
        }).detach();
        return true;
    }

    void GetResponseHeaders(CefRefPtr<CefResponse> response, int64_t& response_length, CefString& redirectUrl) override {
        (void)redirectUrl;
        response->SetStatus(status_code_);
        ApplyMimeAndCors(response, mime_type_, scheme_, origin_);
        response_length = content_length_;
    }

    bool Read(void* data_out, int bytes_to_read, int& bytes_read, CefRefPtr<CefResourceReadCallback> callback) override {
        if (!static_body_.empty()) {
            if (static_offset_ >= static_body_.size()) {
                bytes_read = 0;
                return false;
            }
            size_t avail = static_body_.size() - static_offset_;
            size_t chunk = (static_cast<size_t>(bytes_to_read) < avail) ? static_cast<size_t>(bytes_to_read) : avail;
            std::memcpy(data_out, static_body_.data() + static_offset_, chunk);
            static_offset_ += chunk;
            bytes_read = static_cast<int>(chunk);
            return true;
        }

        if (canceled_.load() || g_shutting_down.load()) {
            RequestClose();
            bytes_read = 0;
            return false;
        }

        void* handle = BeginIo();
        if (!handle) {
            bytes_read = 0;
            return false;
        }

        bytes_read = 0;
        CefRefPtr<StreamSchemeResourceHandler> self(this);
        std::thread([self, handle, data_out, bytes_to_read, callback]() {
            int n = 0;
            if (!self->canceled_.load() && !g_shutting_down.load()) {
                n = self->cbs_.on_read(handle, static_cast<uint8_t*>(data_out), bytes_to_read);
            }
            if (n <= 0) {
                self->MarkClosePending();
            }
            self->EndIo();
            callback->Continue(n > 0 ? n : (n == 0 ? 0 : -2));  // ERR_FAILED = -2
        }).detach();
        return true;
    }

    void Cancel() override {
        canceled_.store(true);
        RequestClose();
    }

private:
    void* BeginIo() {
        std::lock_guard<std::mutex> lk(handle_mtx_);
        if (close_pending_ || !stream_handle_) return nullptr;
        ++in_flight_;
        return stream_handle_;
    }

    void MarkClosePending() {
        std::lock_guard<std::mutex> lk(handle_mtx_);
        close_pending_ = true;
    }

    void EndIo() {
        void* to_close = nullptr;
        {
            std::lock_guard<std::mutex> lk(handle_mtx_);
            if (in_flight_ > 0) --in_flight_;
            if (in_flight_ == 0 && close_pending_ && stream_handle_) {
                to_close = stream_handle_;
                stream_handle_ = nullptr;
            }
        }
        if (to_close && cbs_.on_close) {
            cbs_.on_close(to_close);
        }
    }

    void RequestClose() {
        void* to_close = nullptr;
        {
            std::lock_guard<std::mutex> lk(handle_mtx_);
            close_pending_ = true;
            if (in_flight_ == 0 && stream_handle_) {
                to_close = stream_handle_;
                stream_handle_ = nullptr;
            }
        }
        if (to_close && cbs_.on_close) {
            cbs_.on_close(to_close);
        }
    }

    std::string scheme_;
    std::string origin_;
    StreamSchemeCallbacks cbs_;
    std::mutex handle_mtx_;
    void* stream_handle_ = nullptr;
    int in_flight_ = 0;
    bool close_pending_ = false;
    std::atomic<bool> canceled_{false};
    int status_code_ = 200;
    std::string mime_type_ = "application/octet-stream";
    int64_t content_length_ = -1;
    std::string static_body_;
    size_t static_offset_ = 0;
    IMPLEMENT_REFCOUNTING(StreamSchemeResourceHandler);
};

class CustomSchemeHandlerFactory : public CefSchemeHandlerFactory {
public:
    explicit CustomSchemeHandlerFactory(std::string scheme) : scheme_(std::move(scheme)) {}

    CefRefPtr<CefResourceHandler> Create(CefRefPtr<CefBrowser> browser,
                                         CefRefPtr<CefFrame> frame,
                                         const CefString& scheme_name,
                                         CefRefPtr<CefRequest> request) override {
        (void)browser;
        (void)frame;
        (void)scheme_name;
        (void)request;
        StreamSchemeCallbacks stream_cbs;
        {
            std::lock_guard<std::mutex> lk(g_scheme_mutex);
            auto it = g_stream_scheme_handlers.find(scheme_);
            if (it != g_stream_scheme_handlers.end()) {
                stream_cbs = it->second;
            }
        }
        if (stream_cbs.on_open && stream_cbs.on_read) {
            return new StreamSchemeResourceHandler(scheme_, stream_cbs);
        }
        return new CustomSchemeResourceHandler(scheme_);
    }

private:
    std::string scheme_;
    IMPLEMENT_REFCOUNTING(CustomSchemeHandlerFactory);
};

std::set<std::string> CollectAllCustomSchemes() {
    std::set<std::string> names;
    std::lock_guard<std::mutex> lk(g_scheme_mutex);
    for (const auto& kv : g_scheme_handlers) names.insert(kv.first);
    for (const auto& kv : g_stream_scheme_handlers) names.insert(kv.first);
    return names;
}

}  // namespace

CefRefPtr<CefSchemeHandlerFactory> CreateCustomSchemeFactory(const std::string& scheme) {
    return new CustomSchemeHandlerFactory(scheme);
}

// ---------- SimpleApp ----------
void SimpleApp::OnBeforeCommandLineProcessing(const CefString& process_type,
                                              CefRefPtr<CefCommandLine> command_line) {
    (void)process_type;
    if (!command_line) return;
    std::vector<std::string> switches;
    {
        std::lock_guard<std::mutex> lk(g_switches_mutex);
        switches = g_extra_switches;
    }
    for (const auto& sw : switches) {
        auto eq = sw.find('=');
        if (eq != std::string::npos) {
            command_line->AppendSwitchWithValue(sw.substr(0, eq), sw.substr(eq + 1));
        } else if (!sw.empty()) {
            command_line->AppendSwitch(sw);
        }
    }
}

void SimpleApp::OnRegisterCustomSchemes(CefRawPtr<CefSchemeRegistrar> registrar) {
    // 1) Esquemas registrados en el proceso principal antes de CefInitialize
    for (const auto& name : CollectAllCustomSchemes()) {
        registrar->AddCustomScheme(name, kCustomSchemeOptions);
    }
    // 2) Esquemas propagados a todos los subprocesos (renderer, network, utility) vía switch
    CefRefPtr<CefCommandLine> cmd = CefCommandLine::GetGlobalCommandLine();
    if (!cmd || !cmd->HasSwitch("cef-custom-schemes")) {
        cmd = CefCommandLine::CreateCommandLine();
        cmd->InitFromString(::GetCommandLineW());
    }
    if (cmd && cmd->HasSwitch("cef-custom-schemes")) {
        std::string list = cmd->GetSwitchValue("cef-custom-schemes").ToString();
        std::stringstream ss(list);
        std::string item;
        while (std::getline(ss, item, ',')) {
            if (!item.empty()) {
                registrar->AddCustomScheme(item, kCustomSchemeOptions);
            }
        }
    }
}

void SimpleApp::OnBeforeChildProcessLaunch(CefRefPtr<CefCommandLine> command_line) {
    if (!command_line) return;
    std::string joined;
    for (const auto& name : CollectAllCustomSchemes()) {
        if (!joined.empty()) joined += ",";
        joined += name;
    }
    if (!joined.empty()) {
        command_line->AppendSwitchWithValue("cef-custom-schemes", joined);
    }
}

void SimpleApp::OnContextInitialized() {
    CEF_REQUIRE_UI_THREAD();
    for (const auto& s : CollectAllCustomSchemes()) {
        CefRegisterSchemeHandlerFactory(s, "", CreateCustomSchemeFactory(s));
    }
    OutputDebugStringW(L"SimpleApp::OnContextInitialized - CEF Ready\n");
}

bool SimpleApp::OnAlreadyRunningAppRelaunch(CefRefPtr<CefCommandLine> command_line,
                                            const CefString& current_directory) {
    (void)command_line;
    (void)current_directory;
    HWND target = nullptr;
    {
        std::lock_guard<std::mutex> lk(g_map_mutex);
        for (const auto& kv : g_map) {
            HWND p = reinterpret_cast<HWND>(kv.first);
            if (p && ::IsWindow(p)) {
                target = ::GetAncestor(p, GA_ROOT);
                if (!target) target = p;
                break;
            }
        }
    }
    if (target && ::IsWindow(target)) {
        if (::IsIconic(target)) {
            ::ShowWindow(target, SW_RESTORE);
        }
        ::SetForegroundWindow(target);
    }
    // true = consumido -> evita que Chromium abra una ventana completa de Chrome UI
    return true;
}

// ---------- SimpleLifeSpanHandler ----------
bool SimpleLifeSpanHandler::OnBeforePopup(CefRefPtr<CefBrowser> browser,
                                          CefRefPtr<CefFrame> frame,
                                          int popup_id,
                                          const CefString& target_url,
                                          const CefString& target_frame_name,
                                          WindowOpenDisposition target_disposition,
                                          bool user_gesture,
                                          const CefPopupFeatures& popupFeatures,
                                          CefWindowInfo& windowInfo,
                                          CefRefPtr<CefClient>& client,
                                          CefBrowserSettings& settings,
                                          CefRefPtr<CefDictionaryValue>& extra_info,
                                          bool* no_javascript_access) {
    CEF_REQUIRE_UI_THREAD();
    (void)browser;
    (void)frame;
    (void)popup_id;
    (void)target_frame_name;
    (void)target_disposition;
    (void)user_gesture;
    (void)popupFeatures;
    (void)windowInfo;
    (void)client;
    (void)settings;
    (void)extra_info;
    (void)no_javascript_access;

    std::string url_str = target_url.ToString();
    PopupCallback cb = g_popup_callback.load();
    if (cb && !url_str.empty()) {
        cb(parent_winid_, url_str.c_str());
    }
    return true;
}

void SimpleLifeSpanHandler::OnAfterCreated(CefRefPtr<CefBrowser> browser) {
    CEF_REQUIRE_UI_THREAD();
    HWND hwnd = browser->GetHost()->GetWindowHandle();
    g_alive_browsers.fetch_add(1);
    DecrementAtomicPositive(g_pending_creates);

    bool should_close = false;
    {
        std::lock_guard<std::mutex> lk(g_map_mutex);
        auto it = g_map.find(parent_winid_);
        if (it != g_map.end()) {
            it->second.browser = browser;
            it->second.browser_hwnd = reinterpret_cast<uint64>(hwnd);
            should_close = it->second.closing;
        } else {
            BrowserEntry be;
            be.parent_winid = parent_winid_;
            be.browser = browser;
            be.browser_hwnd = reinterpret_cast<uint64>(hwnd);
            g_map[parent_winid_] = be;
        }
    }
    if (should_close) {
        browser->GetHost()->CloseBrowser(true);
    }
}

bool SimpleLifeSpanHandler::DoClose(CefRefPtr<CefBrowser> browser) {
    CEF_REQUIRE_UI_THREAD();
    (void)browser;
    return false;
}

void SimpleLifeSpanHandler::OnBeforeClose(CefRefPtr<CefBrowser> browser) {
    CEF_REQUIRE_UI_THREAD();
    {
        std::lock_guard<std::mutex> lk(g_map_mutex);
        for (auto it = g_map.begin(); it != g_map.end();) {
            if (it->second.browser && it->second.browser->IsSame(browser)) {
                it = g_map.erase(it);
            } else {
                ++it;
            }
        }
    }
    DecrementAtomicPositive(g_alive_browsers);
}

// ---------- Favicon Callback ----------
class SimpleDownloadImageCallback : public CefDownloadImageCallback {
public:
    explicit SimpleDownloadImageCallback(uint64 browser_id) : browser_id_(browser_id) {}

    void OnDownloadImageFinished(const CefString& image_url, int http_status_code,
                                 CefRefPtr<CefImage> image) override {
        (void)image_url;
        (void)http_status_code;
        FaviconCallback cb = g_favicon_callback.load();
        if (image && cb) {
            int width = 0, height = 0;
            CefRefPtr<CefBinaryValue> binary = image->GetAsBitmap(
                1.0, CEF_COLOR_TYPE_BGRA_8888, CEF_ALPHA_TYPE_PREMULTIPLIED, width, height);
            if (binary && width > 0 && height > 0) {
                size_t size = binary->GetSize();
                std::vector<uint8_t> buffer(size);
                binary->GetData(buffer.data(), size, 0);
                cb(browser_id_, buffer.data(), width, height);
            }
        }
    }

private:
    uint64 browser_id_;
    IMPLEMENT_REFCOUNTING(SimpleDownloadImageCallback);
};

// ---------- Display Handler ----------
class SimpleDisplayHandler : public CefDisplayHandler {
public:
    void OnTitleChange(CefRefPtr<CefBrowser> browser, const CefString& title) override {
        CEF_REQUIRE_UI_THREAD();
        std::string title_str = title.ToString();
        uint64 target = 0;
        {
            std::lock_guard<std::mutex> lk(g_map_mutex);
            for (auto& p : g_map) {
                if (p.second.browser && p.second.browser->IsSame(browser)) {
                    p.second.title = title_str;
                    target = p.second.parent_winid ? p.second.parent_winid : p.second.browser_hwnd;
                    break;
                }
            }
        }
        TitleCallback cb = g_title_callback.load();
        if (target && cb) {
            cb(target, title_str.c_str());
        }
    }

    void OnAddressChange(CefRefPtr<CefBrowser> browser, CefRefPtr<CefFrame> frame, const CefString& url) override {
        CEF_REQUIRE_UI_THREAD();
        if (!frame || !frame->IsMain()) return;
        std::string url_str = url.ToString();
        uint64 target = 0;
        {
            std::lock_guard<std::mutex> lk(g_map_mutex);
            for (auto& p : g_map) {
                if (p.second.browser && p.second.browser->IsSame(browser)) {
                    p.second.url = url_str;
                    target = p.second.parent_winid ? p.second.parent_winid : p.second.browser_hwnd;
                    break;
                }
            }
        }
        AddressCallback cb = g_address_callback.load();
        if (target && cb) {
            cb(target, url_str.c_str());
        }
    }

    void OnFullscreenModeChange(CefRefPtr<CefBrowser> browser, bool fullscreen) override {
        CEF_REQUIRE_UI_THREAD();
        uint64 target = FindTargetId(browser);
        if (!target) {
            target = reinterpret_cast<uint64>(browser->GetHost()->GetWindowHandle());
        }
        cefwrapper_set_fullscreen(target, fullscreen ? 1 : 0);
    }

    void OnFaviconURLChange(CefRefPtr<CefBrowser> browser, const std::vector<CefString>& icon_urls) override {
        CEF_REQUIRE_UI_THREAD();
        if (!icon_urls.empty() && g_favicon_callback.load()) {
            uint64 target = FindTargetId(browser);
            if (!target) {
                target = reinterpret_cast<uint64>(browser->GetHost()->GetWindowHandle());
            }
            browser->GetHost()->DownloadImage(
                icon_urls[0], true, 32, false, new SimpleDownloadImageCallback(target));
        }
    }

    IMPLEMENT_REFCOUNTING(SimpleDisplayHandler);
};

// ---------- Load Handler ----------
class SimpleLoadHandler : public CefLoadHandler {
public:
    void OnLoadingStateChange(CefRefPtr<CefBrowser> browser, bool isLoading, bool canGoBack, bool canGoForward) override {
        CEF_REQUIRE_UI_THREAD();
        uint64 target = 0;
        {
            std::lock_guard<std::mutex> lk(g_map_mutex);
            for (auto& p : g_map) {
                if (p.second.browser && p.second.browser->IsSame(browser)) {
                    p.second.is_loading = isLoading;
                    p.second.can_go_back = canGoBack;
                    p.second.can_go_forward = canGoForward;
                    target = p.second.parent_winid ? p.second.parent_winid : p.second.browser_hwnd;
                    break;
                }
            }
        }
        LoadingStateCallback cb = g_loading_callback.load();
        if (target && cb) {
            cb(target, isLoading ? 1 : 0);
        }
    }

    IMPLEMENT_REFCOUNTING(SimpleLoadHandler);
};

// ---------- Keyboard Handler ----------
class SimpleKeyboardHandler : public CefKeyboardHandler {
public:
    bool OnPreKeyEvent(CefRefPtr<CefBrowser> browser,
                       const CefKeyEvent& event,
                       CefEventHandle os_event,
                       bool* is_keyboard_shortcut) override {
        CEF_REQUIRE_UI_THREAD();
        (void)os_event;
        if (event.type != KEYEVENT_RAWKEYDOWN) return false;

        KeyEventCallback cb = g_key_callback.load();
        if (!cb) return false;

        const bool ctrl = (event.modifiers & EVENTFLAG_CONTROL_DOWN) != 0;
        const bool alt = (event.modifiers & EVENTFLAG_ALT_DOWN) != 0;
        const int vk = event.windows_key_code;

        const bool is_app_shortcut =
            (vk == VK_F5) ||
            (alt && !ctrl && (vk == VK_LEFT || vk == VK_RIGHT)) ||
            (ctrl && !alt && (vk == 'T' || vk == 'W' || vk == 'L' || vk == 'R' || vk == 'H' || vk == 'J' || vk == 'P' || vk == 'U' || vk == VK_TAB));

        if (!is_app_shortcut) return false;

        if (is_keyboard_shortcut) *is_keyboard_shortcut = true;
        uint64 target = FindTargetId(browser);
        if (target) {
            cb(target, vk, static_cast<int>(event.modifiers));
        }
        return true;
    }

    IMPLEMENT_REFCOUNTING(SimpleKeyboardHandler);
};

// ---------- Request Handler ----------
class SimpleRequestHandler : public CefRequestHandler {
public:
    bool OnOpenURLFromTab(CefRefPtr<CefBrowser> browser,
                          CefRefPtr<CefFrame> frame,
                          const CefString& target_url,
                          WindowOpenDisposition target_disposition,
                          bool user_gesture) override {
        CEF_REQUIRE_UI_THREAD();
        (void)frame;
        (void)user_gesture;

        if (target_disposition == CEF_WOD_NEW_FOREGROUND_TAB ||
            target_disposition == CEF_WOD_NEW_BACKGROUND_TAB ||
            target_disposition == CEF_WOD_NEW_POPUP ||
            target_disposition == CEF_WOD_NEW_WINDOW) {
            std::string url_str = target_url.ToString();
            PopupCallback cb = g_popup_callback.load();
            uint64 target = FindTargetId(browser);
            if (cb && target && !url_str.empty()) {
                cb(target, url_str.c_str());
            }
            return true;
        }
        return false;
    }

    IMPLEMENT_REFCOUNTING(SimpleRequestHandler);
};

// ---------- Context Menu Handler ----------
class SimpleContextMenuHandler : public CefContextMenuHandler {
public:
    void OnBeforeContextMenu(CefRefPtr<CefBrowser> browser,
                             CefRefPtr<CefFrame> frame,
                             CefRefPtr<CefContextMenuParams> params,
                             CefRefPtr<CefMenuModel> model) override {
        CEF_REQUIRE_UI_THREAD();
        (void)browser;
        (void)frame;
        if (!g_context_menu_callback.load() && params && model && !params->GetLinkUrl().empty()) {
            model->InsertItemAt(0, kMenuIdOpenLinkNewTab, L"Abrir enlace en una pesta\u00f1a nueva");
            model->InsertSeparatorAt(1);
        }
    }

    bool RunContextMenu(CefRefPtr<CefBrowser> browser,
                        CefRefPtr<CefFrame> frame,
                        CefRefPtr<CefContextMenuParams> params,
                        CefRefPtr<CefMenuModel> model,
                        CefRefPtr<CefRunContextMenuCallback> callback) override {
        CEF_REQUIRE_UI_THREAD();
        (void)frame;
        (void)model;

        ContextMenuCallback cb = g_context_menu_callback.load();
        if (!cb || !params) return false;

        uint64 target = FindTargetId(browser);
        if (target) {
            std::string link_url = params->GetLinkUrl().ToString();
            std::string src_url = params->GetSourceUrl().ToString();
            std::string selection = params->GetSelectionText().ToString();
            cb(target,
               params->GetXCoord(),
               params->GetYCoord(),
               link_url.c_str(),
               src_url.c_str(),
               selection.c_str(),
               params->IsEditable() ? 1 : 0,
               browser->CanGoBack() ? 1 : 0,
               browser->CanGoForward() ? 1 : 0);
        }
        if (callback) callback->Cancel();
        return true;
    }

    bool OnContextMenuCommand(CefRefPtr<CefBrowser> browser,
                              CefRefPtr<CefFrame> frame,
                              CefRefPtr<CefContextMenuParams> params,
                              int command_id,
                              EventFlags event_flags) override {
        CEF_REQUIRE_UI_THREAD();
        (void)frame;
        (void)event_flags;

        if (command_id == kMenuIdOpenLinkNewTab && params) {
            std::string url_str = params->GetLinkUrl().ToString();
            PopupCallback cb = g_popup_callback.load();
            uint64 target = FindTargetId(browser);
            if (cb && target && !url_str.empty()) {
                cb(target, url_str.c_str());
            }
            return true;
        }
        return false;
    }

    IMPLEMENT_REFCOUNTING(SimpleContextMenuHandler);
};

// ---------- Download Handler ----------
class SimpleDownloadHandler : public CefDownloadHandler {
public:
    bool OnBeforeDownload(CefRefPtr<CefBrowser> browser,
                          CefRefPtr<CefDownloadItem> download_item,
                          const CefString& suggested_name,
                          CefRefPtr<CefBeforeDownloadCallback> callback) override {
        CEF_REQUIRE_UI_THREAD();
        if (!download_item || !callback) return false;

        uint64 target = FindTargetId(browser);
        uint32_t dl_id = download_item->GetId();
        std::string url_str = download_item->GetURL().ToString();
        std::string name_str = suggested_name.ToString();
        int64_t total = download_item->GetTotalBytes();

        DownloadStartCallback cb = g_download_start_callback.load();
        if (cb && target) {
            cb(target, dl_id, url_str.c_str(), name_str.c_str(), total);
        }

        std::wstring custom_dir;
        {
            std::lock_guard<std::mutex> lk(g_download_dir_mutex);
            custom_dir = g_download_dir;
        }

        if (!custom_dir.empty()) {
            fs::path out_path = fs::path(custom_dir) / suggested_name.ToWString();
            callback->Continue(out_path.wstring(), false);
        } else {
            callback->Continue(suggested_name, true);
        }
        return true;
    }

    void OnDownloadUpdated(CefRefPtr<CefBrowser> browser,
                           CefRefPtr<CefDownloadItem> download_item,
                           CefRefPtr<CefDownloadItemCallback> callback) override {
        CEF_REQUIRE_UI_THREAD();
        if (!download_item) return;

        uint32_t dl_id = download_item->GetId();
        bool in_progress = download_item->IsInProgress();
        bool complete = download_item->IsComplete();
        bool canceled = download_item->IsCanceled();

        {
            std::lock_guard<std::mutex> lk(g_downloads_mutex);
            if (in_progress && callback) {
                g_active_downloads[dl_id] = callback;
            } else {
                g_active_downloads.erase(dl_id);
            }
        }

        DownloadProgressCallback cb = g_download_progress_callback.load();
        if (cb) {
            uint64 target = FindTargetId(browser);
            std::string full_path = download_item->GetFullPath().ToString();
            cb(target,
               dl_id,
               full_path.c_str(),
               download_item->GetReceivedBytes(),
               download_item->GetTotalBytes(),
               download_item->GetPercentComplete(),
               in_progress ? 1 : 0,
               complete ? 1 : 0,
               canceled ? 1 : 0);
        }
    }

    IMPLEMENT_REFCOUNTING(SimpleDownloadHandler);
};

// ---------- SimpleClient ----------
SimpleClient::SimpleClient(CefRefPtr<SimpleLifeSpanHandler> life) : life_(std::move(life)) {
    display_ = new SimpleDisplayHandler();
    load_handler_ = new SimpleLoadHandler();
    keyboard_handler_ = new SimpleKeyboardHandler();
    request_handler_ = new SimpleRequestHandler();
    context_menu_handler_ = new SimpleContextMenuHandler();
    download_handler_ = new SimpleDownloadHandler();
}
