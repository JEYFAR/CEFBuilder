# CEFBuilder

**[English](README.md) | [Español](README_ES.md)**

**A modern alternative to CEFPython for embedding Chromium (CEF 154+) in Python desktop apps on Windows.**

CEFBuilder automates downloading official CEF builds, patching CMake (`/MD`), compiling `libcef_dll_wrapper`, and building a modular C++20 wrapper (`cef_wrapper.dll`) with a clean C ABI (`cef_wrapper.h`) and zero-dependency Python bindings (`cef_bindings.py`) that work with any GUI toolkit providing a Win32 `HWND`.

---

## Documentation

| Guide | English | Español |
| --- | --- | --- |
| **C ABI Reference** (`cef_wrapper.h`, 49 exports, 10 callbacks + custom schemes) | [docs/API_C.md](docs/API_C.md) | [docs/API_C_ES.md](docs/API_C_ES.md) |
| **Python API Reference** (`cef_bindings.py` & `browser_widget.py`) | [docs/API_PYTHON.md](docs/API_PYTHON.md) | [docs/API_PYTHON_ES.md](docs/API_PYTHON_ES.md) |
| **Architecture & Extensibility** (subprocesses, Alloy, `cefsimple`) | [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | [docs/ARCHITECTURE_ES.md](docs/ARCHITECTURE_ES.md) |
| **Building & Troubleshooting** (`build.py`, Ninja/Clang, errors) | [docs/BUILDING.md](docs/BUILDING.md) | [docs/BUILDING_ES.md](docs/BUILDING_ES.md) |

---

## Framework Support (Windows)

| Framework | Status | Notes |
| --- | --- | --- |
| **Native Win32 (`HWND`)** | Supported | Full example in `cefsimple/win32/` with dark `dwmapi` chrome, GDI+ vector navbar, floating `DownloadsPopup`, taskbar favicon, custom `<app>://` scheme (`newtab`, `history`, `downloads`, `settings`, cached favicons), and animated GDI+ context menu. |
| **Qt (PySide6 / PyQt)** | Supported | Includes `browser_widget.py` (queue-safe adapter) and `cefsimple/qt/` demo with dark `dwmapi` chrome, `QPainter` vector navbar, floating `DownloadsPopup`, and dark `QMenu`. |
| **wxWidgets (wxPython)** | Supported | Full example in `cefsimple/wx/` using `panel.GetHandle()` + `cef_bindings.py`, dark `dwmapi` chrome, `wx.GraphicsContext` owner-drawn vector navbar, and floating `DownloadsPopup`. |
| **Tkinter** | Not supported | On Windows, Tkinter's internal `TkChild` steals `WM_CAPTURECHANGED` during `SC_MOVE` (breaking window dragging even without CEF), and `_tkinter` + Python 3.13 fails with `PyEval_RestoreThread` when invoked from C callbacks. |

---

## Quick Start

1. Install the optional TUI dependency and launch the interactive terminal builder:
   ```bash
   pip install -r requirements.txt
   python build.py
   ```
   *(Headless / CI mode with zero pip dependencies: `python build.py --status`, `--download`, `--compile`, `--run`.)*
2. In the TUI:
   - Press **`1`** (**Descargar**) to pick a CEF version and target platform from Spotify CDN, Magnetite CEF, or any custom source (`a` to add sources).
   - Press **`w`** (**Asistente**) to configure your target workspace folder, custom C++ wrapper path, language (**Python [Win32 / Qt / wx / bindings only]**, **C/C++**, or **FFI binaries**), `APP_NAME`, and optional modules (`navbar`, `context_menu`, internal pages, demo, wrapper source).
   - Press **`2`** (**Compilar**) to build `libcef_dll_wrapper`, compile `cef_wrapper.dll`, and export everything directly into your chosen output directory.
3. Press **`3`** (**Ejecutar**) or launch the demo from your output directory:
   ```bash
   cd output
   py testCEF.py
   ```

---

## Minimal Python Example

```python
import queue
import cef_bindings

host = cef_bindings.CEFHost()
events = queue.SimpleQueue()

host.initialize("./userdata", locale="en-US")
host.on_popup(lambda _bid, url: events.put(("popup", cef_bindings.decode_cstr(url))))
host.on_title(lambda bid, title: events.put(("title", int(bid), cef_bindings.decode_cstr(title))))

# Pass the integer HWND of any native window (Win32, PySide6 winId(), wx GetHandle(), etc.)
view = host.create_view(parent_hwnd, "https://www.google.com", 0, 0, 1024, 768)

# In your ~16 ms timer: drain `events` and call host.pump()
# On exit: view.destroy() and host.shutdown()
```

---

## License

MIT © 2026 Jeyfar
