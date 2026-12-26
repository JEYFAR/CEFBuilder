# Architecture & Extensibility

**[English](ARCHITECTURE.md) | [Español](ARCHITECTURE_ES.md)** · [Back to README](../README.md)

---

## 1. Process Model

Chromium uses a multi-process architecture. Because the host process is Python (`python.exe` or a frozen executable), CEF needs a lightweight Win32 helper executable for renderer/GPU/utility subprocesses. CEFBuilder compiles its own **53 KB native `cef_helper.exe`** (replacing CEF's 4.1 MB `bootstrap.exe` while preserving full Direct3D 11 hardware GPU acceleration):

```
┌───────────────────────────────────────────────────────┐
│  Host Process (python.exe / YourApp.exe)              │
│   ├─ GUI Window (Win32 / PySide6 / wxPython) -> HWND  │
│   ├─ cef_bindings.py (ctypes)                         │
│   └─ cef_wrapper.dll  ──► libcef.dll (Browser Process)│
└──────────────────┬────────────────────────────────────┘
                   │ spawns (browser_subprocess_path)
                   ▼
┌───────────────────────────────────────────────────────┐
│  cef_helper.exe (~53 KB custom C++ helper)            │
│   ├─ Windows 10/11 + PerMonitorV2 manifest + 8MB stack│
│   ├─ loads chrome_elf.dll FIRST (hardware GPU hooks)  │
│   └─ loads cef_wrapper.dll -> cefwrapper_execute_process()
│      ├─ --type=renderer                               │
│      ├─ --type=gpu-process (Direct3D 11 / ANGLE)      │
│      └─ --type=utility / network                      │
└───────────────────────────────────────────────────────┘
```

- **Why `cef_helper.exe` keeps Hardware GPU alive without `bootstrap.exe`:** It embeds a Windows 10/11 compatibility manifest (`supportedOS` + `maxversiontested 10.0.18362.0`), loads `chrome_elf.dll` before `cef_wrapper.dll`/`libcef.dll`, uses `/STACK:8388608`, exports `NvOptimusEnablement` / `AmdPowerXpressRequestHighPerformance`, and invokes `CefExecuteProcess` with `new SimpleApp()` (preserving custom URL schemes). You can freely customize its icon, version info, name (`host.set_subprocess_path(...)`), or even embed `python313.dll` directly in a single custom launcher `.exe` that exits early in C++ on `--type=`.

- **Single Browser Process & Relaunch Guard:** Call `cefwrapper_initialize()` once. Opening new tabs or windows creates additional `CefBrowser` views inside the **same** process (sharing `root_cache_path`, cookies, GPU, and network). If a second instance is accidentally launched against the same cache folder, `SimpleApp::OnAlreadyRunningAppRelaunch` intercepts the `ProcessSingleton` relaunch, restores/focuses the existing app window, and returns `true` so Chromium never opens a stray full Chrome UI window.
- **Alloy Runtime Style:** Every child browser sets `window_info.runtime_style = CEF_RUNTIME_STYLE_ALLOY` so CEF 154+ does not inject Chrome's own window chrome, tab strip, or Chrome-only context menu actions (*"Open in new window"*, *"Incognito"*).

---

## 2. C++ Module Layout (`cef_wrapper_source/`)

| File | Responsibility |
| --- | --- |
| `cef_wrapper.h` | Public C ABI: all callback `typedef`s and 51 `CEF_API` exports (including `cefwrapper_get_version`, `cefwrapper_set_subprocess_path`, `cefwrapper_execute_process`, custom scheme, streaming & CORS APIs). |
| `wrapper_state.h/.cpp` | Shared state (`g_map`, `g_map_mutex`, atomic browser counters, atomic callback pointers, active downloads map, extra CLI switches, `RunOnUI`, `RunFrameAction`). |
| `cef_handlers.h/.cpp` | `SimpleApp` (`OnBeforeCommandLineProcessing`, `OnRegisterCustomSchemes`, `OnBeforeChildProcessLaunch` propagating `--cef-custom-schemes`, `OnContextInitialized`, `OnAlreadyRunningAppRelaunch`), `CustomSchemeResourceHandler`, `StreamSchemeResourceHandler` (dedicated `std::thread` per stream + Origin anti-CSRF guard), `SimpleLifeSpanHandler`, `SimpleDisplayHandler`, `SimpleLoadHandler`, `SimpleKeyboardHandler`, `SimpleRequestHandler`, `SimpleContextMenuHandler`, `SimpleDownloadHandler`, `SimpleClient`. |
| `cef_window.cpp` | Win32 windowing (`cefwrapper_resize_browser`, `cefwrapper_set_fullscreen`, `cefwrapper_set_focus`, `cefwrapper_is_fullscreen`). |
| `cef_exports.cpp` | `extern "C"` lifecycle/version/subprocess/navigation/edit/download exports, `RunWinMain` (bootstrap fallback), and `DllMain`. |
| `helper/cef_helper.cpp` + `.rc` + `.manifest` | Custom ~53 KB subprocess helper (`chrome_elf.dll` preload, Win10/11 + PerMonitorV2 manifest, custom icon & version metadata, calls `cefwrapper_execute_process`). |
| `thisdll.h` / `version.rc` | DLL version metadata resource (auto-patched from CEF's `include/cef_version.h` by `builder_core.py`). |

---

## 3. Clean Shutdown Contract

CEF enforces that **all** browsers finish `OnBeforeClose` before `CefShutdown()` runs (otherwise `libcef.dll` triggers a debug breakpoint `0x80000003` or leaks subprocesses):
1. `CreateBrowserOnUI` inserts the `BrowserEntry` into `g_map` **before** calling `CefBrowserHost::CreateBrowser` and increments `g_pending_creates`.
2. `OnAfterCreated` increments `g_alive_browsers`, decrements `g_pending_creates`, and checks `entry.closing` (immediately calling `CloseBrowser(true)` if destroyed before creation finished).
3. `cefwrapper_destroy_browser` marks `closing = true` and posts `host->CloseBrowser(true)` **without** erasing `g_map`.
4. `OnBeforeClose` erases the entry from `g_map` and decrements `g_alive_browsers`.
5. `cefwrapper_shutdown` clears all callbacks, cancels active downloads, closes every remaining browser, pumps `CefDoMessageLoopWork()` until both counters reach `0` (5 s safety timeout), drains 5 final iterations, resets `g_app`, and calls `CefShutdown()`.

---

## 4. Electron-Style App Folder (`cefsimple/`)

All demos (`cefsimple/win32/`, `cefsimple/qt/`, `cefsimple/wx/`) separate app configuration and optional modules from Chromium's cache:

```
output/
├── cef_wrapper.dll / cef_helper.exe / libcef.dll / *.pak / locales/
├── cef_bindings.py
├── browser_widget.py           # Exported when using PySide6 (Qt)
├── app_config.py
├── testCEF.py                  # Optional demo — sets APP_NAME = "cefsimple"
├── userdata/                   # Chromium cache (safe to delete anytime)
└── <APP_NAME>/                 # Your app folder
    ├── app_config.json         # Auto-created with defaults if missing
    ├── newtab.html             # Start page served at <scheme>://newtab/
    ├── history.html            # Live history page (<scheme>://history/)
    ├── downloads.html          # Live downloads manager (<scheme>://downloads/)
    ├── settings.html           # Chromium-style settings UI (<scheme>://settings/)
    ├── assets/                 # Embedded logo & blank_page (.svg/.png/.ico)
    ├── favicons/               # Cached PNG favicons served at <scheme>://favicon/<domain>
    ├── navbar.py               # Optional dark vector navbar + DownloadsPopup
    └── context_menu.py         # Optional dark context menu (falls back to native Alloy if deleted)
```

Default `app_config.json`:
```json
{
  "start_url": "cefsimple://newtab",
  "window_title": "CEF Simple",
  "width": 1024,
  "height": 768,
  "locale": "es-419",
  "cache_dir": "userdata",
  "download_dir": "",
  "ask_download_location": true,
  "search_engine": "google",
  "custom_search_url": "",
  "hardware_acceleration": true,
  "features": {
    "popups": true,
    "custom_context_menu": true,
    "navbar": true,
    "fullscreen": true,
    "downloads_log": true
  }
}
```

---

## 5. Adding a New CEF Handler or Callback

1. **Declare the C signature** in `cef_wrapper.h` (`typedef` + `CEF_API` setter/export).
2. **Add the atomic pointer** in `wrapper_state.h/.cpp` and reset it inside `ClearAllCallbacks()`.
3. **Implement the CEF handler** in `cef_handlers.h/.cpp` and wire it in `SimpleClient`. Always copy data and release `g_map_mutex` **before** invoking any C callback.
4. **Export the setter/function** in `cef_exports.cpp`.
5. **Map the signature** in `cef_bindings.py` (`_SIGNATURES` + `CEFHost`/`CEFBrowserView` method) and optionally add a queued signal in `browser_widget.py`.
6. Recompile via `python build.py` — `build.py` automatically compiles every `*.cpp` file in `cef_wrapper_source/`.
