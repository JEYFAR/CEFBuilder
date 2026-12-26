# CEFBuilder

**[English](README.md) | [Español](README_ES.md)**

**Alternativa moderna a CEFPython para incrustar Chromium (CEF 154+) en aplicaciones Python de escritorio en Windows.**

CEFBuilder automatiza la descarga de builds oficiales de CEF, el parcheo de CMake (`/MD`), la compilación de `libcef_dll_wrapper` y un wrapper modular en C++20 (`cef_wrapper.dll`) con ABI C documentada (`cef_wrapper.h`) y bindings en Python puro (`cef_bindings.py`) sin dependencias de GUI que funcionan con cualquier framework que entregue un `HWND` Win32.

---

## Documentación

| Guía | Español | English |
| --- | --- | --- |
| **Referencia ABI C** (`cef_wrapper.h`, 49 exports, 10 callbacks + esquemas propios) | [docs/API_C_ES.md](docs/API_C_ES.md) | [docs/API_C.md](docs/API_C.md) |
| **Referencia API Python** (`cef_bindings.py` y `browser_widget.py`) | [docs/API_PYTHON_ES.md](docs/API_PYTHON_ES.md) | [docs/API_PYTHON.md](docs/API_PYTHON.md) |
| **Arquitectura y Extensibilidad** (subprocesos, Alloy, `cefsimple`) | [docs/ARCHITECTURE_ES.md](docs/ARCHITECTURE_ES.md) | [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) |
| **Compilación y Troubleshooting** (`build.py`, Ninja/Clang, errores) | [docs/BUILDING_ES.md](docs/BUILDING_ES.md) | [docs/BUILDING.md](docs/BUILDING.md) |

---

## Soporte de frameworks (Windows)

| Framework | Estado | Notas |
| --- | --- | --- |
| **Win32 nativo (`HWND`)** | Soportado | Ejemplo completo en `cefsimple/win32/` con barra oscura (`dwmapi`), navbar vectorial GDI+, `DownloadsPopup` flotante, favicon en barra de tareas, esquema propio `<app>://` (`newtab`, `history`, `downloads`, `settings`, favicons cacheados) y menú contextual GDI+ animado. |
| **Qt (PySide6 / PyQt)** | Soportado | Incluye adaptador `browser_widget.py` (thread-safe con cola) y ejemplo en `cefsimple/qt/` con barra oscura `dwmapi`, navbar vectorial `QPainter`, `DownloadsPopup` flotante y `QMenu` oscuro. |
| **wxWidgets (wxPython)** | Soportado | Ejemplo completo en `cefsimple/wx/` usando `panel.GetHandle()` + `cef_bindings.py`, barra oscura `dwmapi`, navbar vectorial `wx.GraphicsContext` y `DownloadsPopup` flotante. |
| **Tkinter** | No soportado | En Windows el `TkChild` interno roba `WM_CAPTURECHANGED` durante `SC_MOVE` (rompiendo el arrastre de ventanas incluso sin CEF) y `_tkinter` + Python 3.13 falla con `PyEval_RestoreThread` al invocarse desde callbacks C. |

---

## Inicio rápido

1. Instala la dependencia opcional de la TUI y abre el compilador interactivo en terminal:
   ```bash
   pip install -r requirements.txt
   python build.py
   ```
   *(Modo CLI / CI sin dependencias externas: `python build.py --status`, `--download`, `--compile`, `--run`.)*
2. En la TUI:
   - Pulsa **`1`** (**Descargar**) para elegir versión y plataforma desde Spotify CDN, Magnetite CEF o cualquier fuente personalizada (`a` para añadir fuentes).
   - Pulsa **`w`** (**Asistente**) para configurar tu carpeta de trabajo destino, ruta personalizada del wrapper C++, lenguaje (**Python [Win32 / Qt / wx / solo bindings]**, **C/C++**, o **solo binarios FFI**), `APP_NAME` y módulos opcionales (`navbar`, `context_menu`, páginas internas, demo, fuente del wrapper).
   - Pulsa **`2`** (**Compilar**) para compilar `libcef_dll_wrapper`, generar `cef_wrapper.dll` y exportar todo directo a tu carpeta destino.
3. Pulsa **`3`** (**Ejecutar**) o abre el demo desde tu carpeta destino:
   ```bash
   cd output
   py testCEF.py
   ```

---

## Ejemplo mínimo en Python

```python
import queue
import cef_bindings

host = cef_bindings.CEFHost()
events = queue.SimpleQueue()

host.initialize("./userdata", locale="es-419")
host.on_popup(lambda _bid, url: events.put(("popup", cef_bindings.decode_cstr(url))))
host.on_title(lambda bid, title: events.put(("title", int(bid), cef_bindings.decode_cstr(title))))

# Pasa el HWND entero de cualquier ventana nativa (Win32, PySide6 winId(), wx GetHandle(), etc.)
view = host.create_view(parent_hwnd, "https://www.google.com", 0, 0, 1024, 768)

# En tu timer (~16 ms): drena `events` y llama host.pump()
# Al salir: view.destroy() y host.shutdown()
```

---

## Licencia

MIT © 2026 Jeyfar
