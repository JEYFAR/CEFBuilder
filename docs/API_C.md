# C ABI Reference (`cef_wrapper.h`)

**[English](API_C.md) | [Español](API_C_ES.md)** · [Back to README](../README.md)

`cef_wrapper.dll` exposes a flat C ABI (`extern "C"`, `__declspec(dllexport)`) defined in [`cef_wrapper_source/cef_wrapper.h`](../cef_wrapper_source/cef_wrapper.h). It can be consumed from Python (`ctypes`), C/C++, C#, Rust, Go, or any language supporting C FFI.

> **ID convention:** `cefw_uint64` (`unsigned long long`) identifies a browser by its **parent `HWND`** (`parent_win_id`). Lookup functions also accept the child `browser_hwnd` as a fallback, but using `parent_win_id` consistently is recommended.

---

## 1. Lifecycle

| Function | Signature | Description |
| --- | --- | --- |
| `cefwrapper_initialize` | `int (const wchar_t* cache_path, const wchar_t* locale, int argc, const wchar_t** argv)` | Initializes CEF once per process. Sets both `cache_path` and `root_cache_path` to `cache_path`, forwards extra CLI switches from `argv[1..argc-1]` into `OnBeforeCommandLineProcessing` (e.g., `--disable-gpu`), points `browser_subprocess_path` to the custom path set via `cefwrapper_set_subprocess_path` (or `<dll_dir>\cef_helper.exe`, falling back to `<dll_dir>\cef_wrapper.exe`), and sets `no_sandbox = true`. Returns `1` on success, `0` on failure. |
| `cefwrapper_do_message_loop_work` | `void (void)` | Pumps a single iteration of the CEF message loop. Call on the UI thread every ~10–16 ms. |
| `cefwrapper_shutdown` | `void (void)` | Clears all callbacks, cancels active downloads, requests `CloseBrowser(true)` on every open browser, pumps `CefDoMessageLoopWork()` until `g_alive_browsers == 0` and `g_pending_creates == 0` (5 s safety timeout), releases `g_app`, and calls `CefShutdown()`. |
| `cefwrapper_get_version` | `const char* (void)` | Queries `libcef.dll` at runtime via `cef_version_info(0..7)` and returns a static UTF-8 string such as `"CEF 156.0.31 / Chromium 156.0.8078.152"`. |
| `cefwrapper_set_subprocess_path` | `void (const wchar_t* exe_path)` | Overrides `browser_subprocess_path` before `cefwrapper_initialize()` (e.g., a renamed helper like `MyAppHelper.exe` or a single-executable host). Pass `NULL`/`L""` to restore auto-detection (`cef_helper.exe`). |
| `cefwrapper_execute_process` | `int (void* hinstance)` | Runs `CefExecuteProcess(CefMainArgs(hinstance), new SimpleApp(), nullptr)` for custom subprocess helpers (such as `cef_helper.exe` or a single-executable app) without needing CEF's `bootstrap.exe`. Make sure `chrome_elf.dll` is loaded first in the subprocess. |

---

## 2. Browser Management

| Function | Signature | Description |
| --- | --- | --- |
| `cefwrapper_create_browser` | `int (cefw_uint64 parent_win_id, const char* url, int w, int h)` | Shorthand for `cefwrapper_create_browser_ex(parent_win_id, 0, 0, w, h, url)`. |
| `cefwrapper_create_browser_ex` | `int (cefw_uint64 parent_win_id, int x, int y, int w, int h, const char* url)` | Creates a child browser (`CEF_RUNTIME_STYLE_ALLOY`, `SetAsChild`) attached to `parent_win_id`. Automatically ensures `WS_CLIPCHILDREN` on the parent. Returns `1` if queued, `0` if CEF is not initialized or shutting down. |
| `cefwrapper_destroy_browser` | `void (cefw_uint64 browser_or_parent_winid)` | Requests `host->CloseBrowser(true)` on the UI thread (idempotent). The internal map entry is removed later in `OnBeforeClose`. |
| `cefwrapper_get_browser_hwnd` | `cefw_uint64 (cefw_uint64 parent_win_id)` | Returns the native `CefBrowserWindow` `HWND`, or `0` if not yet created. |

---

## 3. Windowing & Focus

| Function | Signature | Description |
| --- | --- | --- |
| `cefwrapper_resize_browser` | `int (cefw_uint64 browser_or_parent_winid, int w, int h)` | Resizes the child browser window to match `GetClientRect(parent)` (or `w×h` when detached). Safe no-op if `OnAfterCreated` has not run yet. |
| `cefwrapper_set_fullscreen` | `void (cefw_uint64 browser_or_parent, int fullscreen)` | Notifies `FullscreenCallback` if registered (letting the host manage fullscreen). Otherwise toggles `WS_CHILD`/`WS_POPUP` directly on the browser `HWND`. |
| `cefwrapper_set_focus` | `void (cefw_uint64 browser_hwnd_or_parent, int focus)` | Calls `host->SetFocus(focus != 0)` on the UI thread. Call when switching tabs or on `WM_SETFOCUS`. |
| `cefwrapper_is_fullscreen` | `int (cefw_uint64 browser_hwnd_or_parent)` | Returns `1` if fullscreen is active, `0` otherwise. |

---

## 4. Navigation & State

| Function | Signature | Description |
| --- | --- | --- |
| `cefwrapper_get_title` | `const char* (cefw_uint64 id)` | Returns the last cached UTF-8 page title (backed by a `thread_local` buffer). |
| `cefwrapper_get_url` | `const char* (cefw_uint64 id)` | Returns the last cached UTF-8 main-frame URL (`thread_local` buffer), or `NULL` if empty. |
| `cefwrapper_set_url` | `void (cefw_uint64 id, const char* url)` | Loads `url` in the main frame (`frame->LoadURL`). |
| `cefwrapper_reload` | `void (cefw_uint64 id)` | Native `browser->Reload()`. |
| `cefwrapper_reload_ignore_cache` | `void (cefw_uint64 id)` | Native `browser->ReloadIgnoreCache()`. |
| `cefwrapper_stop_load` | `void (cefw_uint64 id)` | Stops current navigation (`browser->StopLoad()`). |
| `cefwrapper_GoBack` | `void (cefw_uint64 id)` | Navigates back if `browser->CanGoBack()`. |
| `cefwrapper_GoForward` | `void (cefw_uint64 id)` | Navigates forward if `browser->CanGoForward()`. |
| `cefwrapper_can_go_back` | `int (cefw_uint64 id)` | Returns `1` if the browser can navigate back, `0` otherwise (updated in `OnLoadingStateChange`). |
| `cefwrapper_can_go_forward` | `int (cefw_uint64 id)` | Returns `1` if the browser can navigate forward, `0` otherwise. |
| `cefwrapper_get_navigation_entries` | `const char* (cefw_uint64 id)` | Synchronously collects the tab's navigation stack via `GetNavigationEntries` on `TID_UI` and returns a UTF-8 JSON array (`[{"index", "current", "title", "url"}, ...]`) in a `thread_local` buffer. |
| `cefwrapper_is_loading` | `int (cefw_uint64 id)` | Returns `1` while the browser is loading, `0` otherwise. |

---

## 5. Scripting & Frame Edit Actions

All frame actions execute on `TID_UI` against `browser->GetFocusedFrame()` (falling back to `GetMainFrame()`).

| Function | Signature | Action |
| --- | --- | --- |
| `cefwrapper_ExecuteJavaScript` | `void (cefw_uint64 id, const char* script, const char* frame_name)` | Executes UTF-8 JS in `frame_name` (or main frame if `NULL`/empty). |
| `cefwrapper_undo` | `void (cefw_uint64 id)` | `frame->Undo()` |
| `cefwrapper_redo` | `void (cefw_uint64 id)` | `frame->Redo()` |
| `cefwrapper_cut` | `void (cefw_uint64 id)` | `frame->Cut()` |
| `cefwrapper_copy` | `void (cefw_uint64 id)` | `frame->Copy()` |
| `cefwrapper_paste` | `void (cefw_uint64 id)` | `frame->Paste()` |
| `cefwrapper_delete` | `void (cefw_uint64 id)` | `frame->Delete()` |
| `cefwrapper_select_all` | `void (cefw_uint64 id)` | `frame->SelectAll()` |
| `cefwrapper_view_source` | `void (cefw_uint64 id)` | `frame->ViewSource()` |
| `cefwrapper_print` | `void (cefw_uint64 id)` | `host->Print()` |

---

## 6. Downloads

| Function | Signature | Description |
| --- | --- | --- |
| `cefwrapper_set_download_dir` | `void (const wchar_t* dir_path)` | Sets an automatic download directory (saves silently to `dir_path\<suggested_name>`). Pass `NULL` or `L""` to show the native Windows "Save As" dialog. |
| `cefwrapper_cancel_download` | `void (uint32_t download_id)` | Cancels an active download by ID on the UI thread. |

---

## 7. Custom URL Schemes & Async Chunked Streaming

Register custom app protocols (e.g., `myapp://newtab`, `myapp://api/...`, `myapp://stream/...`) **before** `cefwrapper_initialize()` so `SimpleApp::OnRegisterCustomSchemes` registers them in both the browser process and all subprocesses (`--cef-custom-schemes`) with `STANDARD | SECURE | CORS_ENABLED | FETCH_ENABLED`.

- **MIME & charset:** `"text/html; charset=utf-8"` is automatically split into `SetMimeType("text/html")` + `SetCharset("utf-8")`.
- **Origin / anti-CSRF guard:** Before invoking your Python/C handler, C++ enforces `IsRequestOriginAuthorized`: every `POST`/`PUT`/`PATCH`/`DELETE` request **must** include an explicit `Origin` matching `<scheme>://` or the configured CORS allowlist, otherwise CEF immediately returns `403 Forbidden` (blocking cross-site CSRF from external web pages). `GET`/`HEAD` requests with an untrusted `Origin` are also rejected with `403`.
- **CORS policy & `OPTIONS` preflight:** By default, `Access-Control-Allow-Origin` is echoed only for `<scheme>://` origins. Call `cefwrapper_set_scheme_cors(scheme, origins)` with `"*"` (allow any origin, including `https://` / `localhost`) or a comma-separated allowlist (`"https://myapp.com,http://localhost:3000"`). Preflight `OPTIONS` requests automatically return `204 No Content`. To **hardcode/bake** the policy into the DLL binary so runtime callers cannot override it, set `kBakedCorsOrigins` in `cef_handlers.cpp` before compiling.

| Function | Signature | Description |
| --- | --- | --- |
| `cefwrapper_register_scheme` | `int (const char* scheme_name, SchemeRequestCallback callback)` | One-shot handler: `callback(method, url, post_data, post_len, write_response, ctx)` writes status, MIME type, and full response bytes via `write_response`. |
| `cefwrapper_register_scheme_stream` | `int (const char* scheme_name, SchemeStreamOpenCallback on_open, SchemeStreamReadCallback on_read, SchemeStreamCloseCallback on_close)` | **Async chunked streaming** handler running each stream read on a dedicated detached `std::thread` (so a slow stream like `ffmpeg` never stalls other requests, UI, or IO threads), with race-free `in_flight_`/`close_pending_` cancellation. `on_open` returns an opaque handle (`NULL` = 404) and sets `*out_content_length` (`-1` for unknown/chunked streams). `on_read(handle, out_buf, max_bytes)` returns `>0` bytes read, `0` for EOF, or `<0` for error. `on_close(handle)` is guaranteed to run exactly once on EOF, error, or tab `Cancel()` (ideal for terminating `ffmpeg` / subprocess pipes). |
| `cefwrapper_set_scheme_cors` | `void (const char* scheme_name, const char* allowed_origins)` | Configures allowed CORS origins for `scheme_name`: `NULL`/`""` (same-scheme only), `"*"` (open to any page), or comma-separated list (e.g. `"https://myapp.com,http://localhost:3000"`). |

---

## 8. Callbacks

All callback pointers are stored in `std::atomic` and invoked with **no internal mutex held**. Pass `NULL` to any setter to unregister.

| Setter | Callback Signature | Trigger & Notes |
| --- | --- | --- |
| `cefwrapper_set_fullscreen_callback` | `void (cefw_uint64 browser_id, int is_fullscreen)` | Fired on HTML5 fullscreen enter/exit. When set, the host owns window fullscreen state. |
| `cefwrapper_set_favicon_callback` | `void (cefw_uint64 browser_id, const uint8_t* bgra_data, int width, int height)` | Delivers 32-bit premultiplied BGRA bitmap (up to 32×32 px). Copy the buffer before returning. |
| `cefwrapper_set_loading_callback` | `void (cefw_uint64 browser_id, int is_loading)` | Fired on `OnLoadingStateChange`. |
| `cefwrapper_set_popup_callback` | `void (cefw_uint64 browser_id, const char* url)` | Fired on `OnBeforePopup`, `OnOpenURLFromTab` (middle-click / Ctrl+click), and native Alloy menu *"Open link in new tab"*. Stray OS popups are always canceled. |
| `cefwrapper_set_title_callback` | `void (cefw_uint64 browser_id, const char* title)` | Fired on `OnTitleChange` (UTF-8). |
| `cefwrapper_set_address_callback` | `void (cefw_uint64 browser_id, const char* url)` | Fired on `OnAddressChange` for the main frame only (UTF-8). |
| `cefwrapper_set_key_callback` | `void (cefw_uint64 browser_id, int windows_key_code, int modifiers)` | Fired on `KEYEVENT_RAWKEYDOWN` for intercepted app shortcuts (`F5`, `Alt+Left/Right`, `Ctrl+T/W/L/R/H/J/P/U/Tab`). `modifiers` uses CEF `EVENTFLAG_*` bitmask. |
| `cefwrapper_set_context_menu_callback` | `void (cefw_uint64 browser_id, int x, int y, const char* link_url, const char* src_url, const char* selection_text, int is_editable, int can_go_back, int can_go_forward)` | When registered, suppresses the native Alloy context menu and delegates menu rendering to the host. `x, y` are client coordinates. |
| `cefwrapper_set_download_start_callback` | `void (cefw_uint64 browser_id, uint32_t download_id, const char* url, const char* suggested_name, int64_t total_bytes)` | Fired in `OnBeforeDownload`. |
| `cefwrapper_set_download_progress_callback` | `void (cefw_uint64 browser_id, uint32_t download_id, const char* full_path, int64_t received_bytes, int64_t total_bytes, int percent, int is_in_progress, int is_complete, int is_canceled)` | Fired repeatedly in `OnDownloadUpdated`. |

### Threading & Re-entrancy Rules
- All strings (`const char*`) and `bgra_data` pointers are **only valid during the callback call** — copy them immediately.
- **Never** run blocking dialogs or re-entrant GUI event loops directly inside a callback. Enqueue data to your host's main loop (e.g., `queue.SimpleQueue` or Qt `QueuedConnection`).
