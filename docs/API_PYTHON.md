# Python API Reference (`cef_bindings.py` & `browser_widget.py`)

**[English](API_PYTHON.md) | [Español](API_PYTHON_ES.md)** · [Back to README](../README.md)

CEFBuilder provides two Python layers:
1. **`cef_bindings.py`** — Zero-dependency universal `ctypes` wrapper (`CEFHost` + `CEFBrowserView`). Works with Win32, PySide6/PyQt, wxPython, or any toolkit that exposes an integer `HWND`.
2. **`browser_widget.py`** — Optional PySide6 `QWidget` adapter built on top of `cef_bindings.py`, buffering all C callbacks through a thread-safe `queue.SimpleQueue()` drained on the Qt main thread.

---

## 1. `cef_bindings.py` (Universal, GUI-agnostic)

### Module Helpers
- `load_cef_dll(dll_path=None) -> CDLL | None`: Loads `cef_wrapper.dll` (calling `os.add_dll_directory` on Windows) and maps all 51 `argtypes`/`restype` signatures.
- `cef`: Auto-loaded default `CDLL` instance (or `None` if `cef_wrapper.dll` is missing next to the script/executable).
- `decode_cstr(ptr) -> str`: Safely decodes `bytes | None` from C callbacks as UTF-8.

### `CEFHost`
Manages the process-wide CEF lifecycle and keeps `ctypes.CFUNCTYPE` references alive so Python's garbage collector never frees active callbacks.

| Method | Description |
| --- | --- |
| `initialize(cache_path, locale="es-419", args=None) -> bool` | Creates `cache_path` if missing and initializes CEF once per process. |
| `register_scheme(scheme_name, handler, cors_origins="") -> bool` | Registers a custom `<scheme>://` protocol **before** `initialize()`. Uses async chunked streaming automatically. `handler(method, url, body)` returns `(status, mime, bytes\|str\|iterator\|file_like[, on_close])` or `None` (404). `cors_origins`: `""` (same-scheme), `"*"` (any origin), or CSV allowlist. |
| `set_scheme_cors(scheme_name, allowed_origins="")` | Updates allowed CORS origins for a custom scheme at runtime (`""`, `"*"`, or `"https://a.com,http://localhost:3000"`). |
| `pump()` | Calls `cefwrapper_do_message_loop_work()`. Call every ~10–16 ms on the UI thread. |
| `shutdown()` | Closes all open browsers cleanly, pumps until `OnBeforeClose` finishes, and shuts down CEF. |
| `get_version() -> str` | Returns the live CEF & Chromium version reported by `cef_wrapper.dll` (e.g. `"CEF 156.0.31 / Chromium 156.0.8078.152"`). |
| `set_subprocess_path(exe_path: str)` | Overrides the subprocess executable before `initialize()` (e.g. a renamed `MyAppHelper.exe` or `sys.executable` in a frozen `--onedir` app). |
| `execute_process(hinstance=0) -> int` | Delegates a subprocess entry directly to `cefwrapper_execute_process` (load `chrome_elf.dll` first). |
| `create_view(parent_hwnd, url="https://www.google.com", x=0, y=0, width=800, height=600) -> CEFBrowserView \| None` | Creates and attaches a child browser to `parent_hwnd`. |
| `set_download_dir(dir_path)` | Sets automatic download folder (`""` restores native Save As dialog). |
| `cancel_download(download_id)` | Cancels an active download by ID. |
| `on_popup(fn)` | `(browser_id, url_bytes)` — intercepted popups, `target="_blank"`, middle-click, Ctrl+click. |
| `on_title(fn)` | `(browser_id, title_bytes)` — page title changes. |
| `on_address(fn)` | `(browser_id, url_bytes)` — main-frame URL changes. |
| `on_loading(fn)` | `(browser_id, is_loading_int)` — loading state transitions. |
| `on_favicon(fn)` | `(browser_id, bgra_ptr, width, height)` — 32-bit premultiplied BGRA bitmap. |
| `on_fullscreen(fn)` | `(browser_id, is_fullscreen_int)` — HTML5 fullscreen toggle. |
| `on_key(fn)` | `(browser_id, windows_vk, cef_modifiers)` — intercepted keyboard shortcuts. |
| `on_context_menu(fn)` | `(browser_id, x, y, link_url, src_url, selection, is_editable, can_back, can_fwd)` — enables custom context menu. Pass `None` to restore native Alloy menu. |
| `on_download_start(fn)` | `(browser_id, download_id, url, suggested_name, total_bytes)` |
| `on_download_progress(fn)` | `(browser_id, download_id, full_path, received, total, percent, in_progress, complete, canceled)` |

### `CEFBrowserView`
Lightweight handle bound to a single `parent_hwnd`.

- **Navigation:** `load_url(url)`, `reload(bypass_cache=False)`, `stop()`, `back()`, `forward()`, `can_go_back() -> bool`, `can_go_forward() -> bool`, `get_navigation_entries() -> list[dict]`, `go_to_offset(delta: int)`, `is_loading() -> bool`, `get_title() -> str`, `get_url() -> str`
- **Windowing:** `resize(width, height)`, `set_focus(focused=True)`, `set_fullscreen(fullscreen)`, `is_fullscreen() -> bool`
- **Scripting & Editing:** `execute_js(script, frame_name="")`, `undo()`, `redo()`, `cut()`, `copy()`, `paste()`, `delete()`, `select_all()`, `view_source()`, `print_page()`
- **Teardown:** `destroy()`

### Example: Safe Event Queue Pattern
```python
import queue
import cef_bindings

host = cef_bindings.CEFHost()
events = queue.SimpleQueue()

host.initialize("./userdata", locale="en-US")
host.on_popup(lambda _bid, url: events.put(("popup", cef_bindings.decode_cstr(url))))
host.on_key(lambda bid, vk, mods: events.put(("key", int(bid), int(vk), int(mods))))

# Inside your 16 ms UI timer:
while not events.empty():
    kind, *payload = events.get_nowait()
    # Handle UI updates safely on the main thread
host.pump()
```

### Example: Custom Scheme with Live Subprocess Streaming (`ffmpeg` / CLI)
```python
import subprocess
import cef_bindings

host = cef_bindings.CEFHost()

def scheme_handler(method, url, body):
    if url.startswith("myapp://stream/video.webm"):
        proc = subprocess.Popen(
            ["ffmpeg", "-i", "movie.mp4", "-c:v", "libvpx", "-c:a", "libopus", "-f", "webm", "pipe:1"],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        )
        # Streams chunks asynchronously; `proc.terminate` runs automatically if the tab closes
        return 200, "video/webm", proc.stdout, proc.terminate
    if url.startswith("myapp://api/ping"):
        return 200, "application/json; charset=utf-8", '{"ok": true}'
    return None

host.register_scheme("myapp", scheme_handler)
host.initialize("./userdata", locale="en-US")
```

> **Single-Executable Frozen App Tip (PyInstaller `--onedir` / Nuitka):** Instead of shipping `cef_helper.exe`, a frozen `.exe` with a Windows 10/11 compatibility manifest can point `host.set_subprocess_path(sys.executable)` to itself and handle subprocesses at the very top of `main()` (before importing GUI frameworks):
> ```python
> if any(a.startswith("--type=") for a in sys.argv[1:]):
>     os.add_dll_directory(app_dir)
>     ctypes.WinDLL(os.path.join(app_dir, "chrome_elf.dll"))
>     sys.exit(cef_bindings.CEFHost().execute_process())
> ```
> *(For lower RAM usage—~11 MB saved per subprocess—keeping the 53 KB native `cef_helper.exe` is still recommended.)*

> **Windows Taskbar Icon Tip:** When running via `python`/`py`, call `ctypes.WinDLL("shell32").SetCurrentProcessExplicitAppUserModelID("your.app.id")` before creating windows so Windows displays your window's `WM_SETICON` (favicon) in the taskbar instead of the default Python icon.

---

## 2. `browser_widget.py` (PySide6 Adapter)

Thin `QWidget` wrapper over `cef_bindings.py`. All C callbacks push plain Python payloads into a thread-safe `queue.SimpleQueue()` (zero PySide6/Shiboken calls from CEF worker threads), and `pump()` / `drain_events()` dispatches Qt signals safely on the GUI thread.

### Module Functions
- `set_user_data_folder(folder_path)` — sets default cache folder if `BrowserWidget` initializes CEF lazily.
- `get_version() -> str` — returns the live CEF/Chromium version reported by `cef_wrapper.dll`.
- `pump()` — pumps `cefwrapper_do_message_loop_work()` and drains queued events into Qt widgets (recommended inside your 16 ms `QTimer`).
- `drain_events()` — drains queued CEF events on the Qt main thread.
- `register_scheme(scheme_name, handler, cors_origins="") -> bool` — registers a custom `<scheme>://` protocol (one-shot or streaming) before `cefwrapper_initialize`.
- `set_scheme_cors(scheme_name, allowed_origins="")` — updates allowed CORS origins (`""`, `"*"`, or CSV allowlist).
- `register_global_callbacks(enable_custom_context_menu=False)` — registers all global C callbacks (including fullscreen) after `cefwrapper_initialize`.
- `unregister_global_callbacks()` — detaches all C callbacks and clears queued events before `cefwrapper_shutdown()`.
- `set_custom_context_menu_enabled(enabled: bool)` — toggles custom context menu at runtime.

### `BrowserWidget` Signals
| Signal | Payload |
| --- | --- |
| `title_changed(str)` | Updated page title |
| `url_changed(str)` | Updated main-frame URL |
| `load_started()` / `load_finished(bool)` | Navigation start/end |
| `favicon_changed(QPixmap)` | Converted `QPixmap` from BGRA favicon |
| `fullscreenRequested(bool)` | HTML5 fullscreen request |
| `popup_requested(str)` | Intercepted popup/new-tab URL |
| `key_shortcut(int, int)` | `(windows_vk, cef_modifiers)` |
| `context_menu_requested(dict)` | Keys: `x`, `y`, `link_url`, `src_url`, `selection_text`, `is_editable`, `can_go_back`, `can_go_forward` |
| `download_started(dict)` | Keys: `download_id`, `url`, `suggested_name`, `total_bytes` |
| `download_updated(dict)` | Keys: `download_id`, `full_path`, `received_bytes`, `total_bytes`, `percent`, `is_in_progress`, `is_complete`, `is_canceled` |

### `BrowserWidget` Methods
`load_url(url)`, `reload(bypass_cache=False)`, `stop()`, `back()`, `forward()`, `can_go_back()`, `can_go_forward()`, `get_navigation_entries()`, `go_to_offset(delta)`, `set_focus(focused=True)`, `get_title()`, `get_url()`, `is_browser_alive()`, `undo()`, `redo()`, `cut()`, `copy()`, `paste()`, `delete()`, `select_all()`, `view_source()`, `print_page()`, `close_browser()`.

---

## 3. `cefsimple/app_config.py` (Electron-Style App Folder & Scheme Router)

Used by all `cefsimple/` demos (`win32`, `qt`, `wx`) to separate app configuration, custom pages, and optional modules from Chromium's `userdata/` cache:
- `make_app_scheme(app_name) -> str`: sanitizes `APP_NAME` into a clean scheme (e.g. `"Onda N-A"` -> `"ondana"`).
- `get_base_dir(anchor_file=None) -> Path`: resolves the `.exe` or `.py` directory.
- `load_app_config(base_dir, app_name="cefsimple") -> dict`: loads or creates `<base_dir>/<app_name>/app_config.json`, adds `<app_name>/` to `sys.path`, resolves `cache_dir` / `download_dir`, and populates `app_scheme` and `start_url_resolved`.
- `resolve_navigation_url(raw_input, cfg) -> str`: blocks direct `chrome://`, maps internal Chromium pages (`<scheme>://gpu`, `version`, `media`, `net`, `processes`, `webrtc`, `credits`), and resolves `<scheme>://newtab`, `history`, `downloads`, `settings`.
- `format_display_url(actual_url, cfg) -> str`: hides `<scheme>://newtab/` (clean URL bar) and rebrands `chrome://...` to `<scheme>://...`.
- `load_chromium_history(cfg, limit=250) -> list[dict]` / `load_chromium_downloads(cfg, limit=100) -> list[dict]`: safely reads Chromium's real `userdata/Default/History` SQLite via a temporary copy and merges live download speed (`speed_bps` / `speed_kbps`).
- `get_favicon_bytes(cfg, domain) -> tuple[bytes, str] | None`: serves cached PNGs from `<app_dir>/favicons/`, Chromium's `userdata/Default/Favicons` SQLite, or downloads once.
- `create_app_scheme_handler(cfg, on_cancel_download=None, on_download_dir_change=None, on_navigate=None)`: returns the ready-to-register handler for `host.register_scheme(cfg["app_scheme"], ...)`, including `/api/about` (queries `cefwrapper_get_version()`), `/api/history`, `/api/downloads`, `/api/settings`, `/api/navigate`, and `/assets/`.
- `load_optional_module(app_dir, module_name, fallback_dir=None)`: dynamically loads `<app_dir>/<module_name>.py` (`navbar.py`, `context_menu.py`) if present.
