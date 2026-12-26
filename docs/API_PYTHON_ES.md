# Referencia API Python (`cef_bindings.py` y `browser_widget.py`)

**[English](API_PYTHON.md) | [Español](API_PYTHON_ES.md)** · [Volver al README](../README_ES.md)

CEFBuilder ofrece dos capas en Python:
1. **`cef_bindings.py`** — Bindings universales en puro `ctypes` (`CEFHost` + `CEFBrowserView`), sin dependencias de GUI. Funciona con Win32, PySide6/PyQt, wxPython o cualquier toolkit que entregue un `HWND` entero.
2. **`browser_widget.py`** — Adaptador opcional `QWidget` para PySide6 construido sobre `cef_bindings.py`, encolando todos los callbacks C en una `queue.SimpleQueue()` thread-safe drenada en el hilo principal de Qt.

---

## 1. `cef_bindings.py` (Universal, sin dependencias GUI)

### Helpers del módulo
- `load_cef_dll(dll_path=None) -> CDLL | None`: carga `cef_wrapper.dll` (llamando `os.add_dll_directory` en Windows) y mapea las 51 firmas `argtypes`/`restype`.
- `cef`: instancia `CDLL` cargada automáticamente al importar (o `None` si falta `cef_wrapper.dll` junto al script/ejecutable).
- `decode_cstr(ptr) -> str`: decodifica `bytes | None` de callbacks C a UTF-8 de forma segura.

### `CEFHost`
Administra el ciclo de vida global de CEF y mantiene vivas las referencias `ctypes.CFUNCTYPE` para que el garbage collector nunca destruya los callbacks activos.

| Método | Descripción |
| --- | --- |
| `initialize(cache_path, locale="es-419", args=None) -> bool` | Crea `cache_path` si no existe e inicializa CEF una sola vez por proceso. |
| `register_scheme(scheme_name, handler, cors_origins="") -> bool` | Registra un protocolo propio `<scheme>://` **antes** de `initialize()`. Usa streaming asíncrono por chunks automáticamente. `handler(method, url, body)` devuelve `(status, mime, bytes\|str\|iterador\|archivo[, on_close])` o `None` (404). `cors_origins`: `""` (solo mismo esquema), `"*"` (abierto) o lista CSV. |
| `set_scheme_cors(scheme_name, allowed_origins="")` | Configura los orígenes CORS permitidos para un esquema propio en runtime (`""`, `"*"` o `"https://a.com,http://localhost:3000"`). |
| `pump()` | Llama `cefwrapper_do_message_loop_work()`. Invocar cada ~10–16 ms en el hilo UI. |
| `shutdown()` | Cierra todos los browsers abiertos, bombea hasta terminar `OnBeforeClose` y apaga CEF. |
| `get_version() -> str` | Devuelve la versión real de CEF y Chromium reportada por `cef_wrapper.dll` (ej. `"CEF 156.0.31 / Chromium 156.0.8078.152"`). |
| `set_subprocess_path(exe_path: str)` | Sobreescribe el ejecutable subproceso antes de `initialize()` (ej. un `MiAppHelper.exe` renombrado o `sys.executable` en una app congelada `--onedir`). |
| `execute_process(hinstance=0) -> int` | Delega la ejecución de un subproceso a `cefwrapper_execute_process` (carga `chrome_elf.dll` primero). |
| `create_view(parent_hwnd, url="https://www.google.com", x=0, y=0, width=800, height=600) -> CEFBrowserView \| None` | Crea y adjunta un browser hijo a `parent_hwnd`. |
| `set_download_dir(dir_path)` | Fija carpeta automática de descargas (`""` restaura el diálogo nativo "Guardar como"). |
| `cancel_download(download_id)` | Cancela una descarga activa por ID. |
| `on_popup(fn)` | `(browser_id, url_bytes)` — popups interceptados, `target="_blank"`, clic central, Ctrl+clic. |
| `on_title(fn)` | `(browser_id, title_bytes)` — cambios de título de página. |
| `on_address(fn)` | `(browser_id, url_bytes)` — cambios de URL del frame principal. |
| `on_loading(fn)` | `(browser_id, is_loading_int)` — inicio/fin de carga. |
| `on_favicon(fn)` | `(browser_id, bgra_ptr, width, height)` — bitmap BGRA 32-bit premultiplicado. |
| `on_fullscreen(fn)` | `(browser_id, is_fullscreen_int)` — cambio de pantalla completa HTML5. |
| `on_key(fn)` | `(browser_id, windows_vk, cef_modifiers)` — atajos de teclado interceptados. |
| `on_context_menu(fn)` | `(browser_id, x, y, link_url, src_url, selection, is_editable, can_back, can_fwd)` — activa menú contextual custom. Pasar `None` restaura el menú Alloy nativo. |
| `on_download_start(fn)` | `(browser_id, download_id, url, suggested_name, total_bytes)` |
| `on_download_progress(fn)` | `(browser_id, download_id, full_path, received, total, percent, in_progress, complete, canceled)` |

### `CEFBrowserView`
Handle ligero asociado a un `parent_hwnd`.

- **Navegación:** `load_url(url)`, `reload(bypass_cache=False)`, `stop()`, `back()`, `forward()`, `can_go_back() -> bool`, `can_go_forward() -> bool`, `get_navigation_entries() -> list[dict]`, `go_to_offset(delta: int)`, `is_loading() -> bool`, `get_title() -> str`, `get_url() -> str`
- **Ventana:** `resize(width, height)`, `set_focus(focused=True)`, `set_fullscreen(fullscreen)`, `is_fullscreen() -> bool`
- **Scripting y edición:** `execute_js(script, frame_name="")`, `undo()`, `redo()`, `cut()`, `copy()`, `paste()`, `delete()`, `select_all()`, `view_source()`, `print_page()`
- **Cierre:** `destroy()`

### Ejemplo: Patrón seguro con cola de eventos
```python
import queue
import cef_bindings

host = cef_bindings.CEFHost()
events = queue.SimpleQueue()

host.initialize("./userdata", locale="es-419")
host.on_popup(lambda _bid, url: events.put(("popup", cef_bindings.decode_cstr(url))))
host.on_key(lambda bid, vk, mods: events.put(("key", int(bid), int(vk), int(mods))))

# Dentro de tu timer de ~16 ms:
while not events.empty():
    kind, *payload = events.get_nowait()
    # Actualiza tu UI de forma segura en el hilo principal
host.pump()
```

### Ejemplo: Esquema propio con streaming en vivo desde un subproceso (`ffmpeg` / CLI)
```python
import subprocess
import cef_bindings

host = cef_bindings.CEFHost()

def scheme_handler(method, url, body):
    if url.startswith("miapp://stream/video.webm"):
        proc = subprocess.Popen(
            ["ffmpeg", "-i", "pelicula.mp4", "-c:v", "libvpx", "-c:a", "libopus", "-f", "webm", "pipe:1"],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        )
        # Entrega chunks de forma asíncrona; `proc.terminate` corre solo si se cierra la pestaña
        return 200, "video/webm", proc.stdout, proc.terminate
    if url.startswith("miapp://api/ping"):
        return 200, "application/json; charset=utf-8", '{"ok": true}'
    return None

host.register_scheme("miapp", scheme_handler)
host.initialize("./userdata", locale="es-419")
```

> **Tip para apps congeladas en un solo `.exe` (PyInstaller `--onedir` / Nuitka):** En lugar de distribuir `cef_helper.exe`, un `.exe` congelado con manifiesto Win10/11 puede apuntar `host.set_subprocess_path(sys.executable)` a sí mismo y atender subprocesos al puro inicio de `main()` (antes de importar Qt/wx):
> ```python
> if any(a.startswith("--type=") for a in sys.argv[1:]):
>     os.add_dll_directory(app_dir)
>     ctypes.WinDLL(os.path.join(app_dir, "chrome_elf.dll"))
>     sys.exit(cef_bindings.CEFHost().execute_process())
> ```
> *(Para menor consumo de RAM —~11 MB ahorrados por subproceso— sigue siendo recomendable conservar `cef_helper.exe` nativo de 53 KB.)*

> **Tip para el ícono de la barra de tareas en Windows:** Al ejecutar con `python`/`py`, llama `ctypes.WinDLL("shell32").SetCurrentProcessExplicitAppUserModelID("tu.app.id")` antes de crear ventanas para que Windows muestre tu `WM_SETICON` (favicon) en la barra de tareas en lugar del ícono genérico de Python.

---

## 2. `browser_widget.py` (Adaptador PySide6)

Wrapper `QWidget` delgado sobre `cef_bindings.py`. Todos los callbacks C encolan datos primitivos en una `queue.SimpleQueue()` thread-safe (cero llamadas a PySide6/Shiboken desde hilos worker de CEF), y `pump()` / `drain_events()` despacha las señales Qt en el hilo principal.

### Funciones del módulo
- `set_user_data_folder(folder_path)` — establece la carpeta de caché por defecto si `BrowserWidget` inicializa CEF bajo demanda.
- `get_version() -> str` — devuelve la versión real de CEF/Chromium reportada por `cef_wrapper.dll`.
- `pump()` — bombea `cefwrapper_do_message_loop_work()` y drena los eventos encolados hacia los widgets Qt (recomendado en tu `QTimer` de 16 ms).
- `drain_events()` — drena los eventos CEF pendientes en el hilo principal de Qt.
- `register_scheme(scheme_name, handler, cors_origins="") -> bool` — registra un protocolo propio `<scheme>://` (normal o en streaming) antes de `cefwrapper_initialize`.
- `set_scheme_cors(scheme_name, allowed_origins="")` — configura orígenes CORS permitidos (`""`, `"*"` o lista CSV).
- `register_global_callbacks(enable_custom_context_menu=False)` — registra todos los callbacks globales (incluyendo fullscreen) tras `cefwrapper_initialize`.
- `unregister_global_callbacks()` — desregistra todos los callbacks C y limpia la cola antes de `cefwrapper_shutdown()`.
- `set_custom_context_menu_enabled(enabled: bool)` — activa o desactiva el menú contextual custom en tiempo de ejecución.

### Señales de `BrowserWidget`
| Señal | Contenido |
| --- | --- |
| `title_changed(str)` | Título actualizado de la página |
| `url_changed(str)` | URL actualizada del frame principal |
| `load_started()` / `load_finished(bool)` | Inicio y fin de carga |
| `favicon_changed(QPixmap)` | `QPixmap` convertido desde el favicon BGRA |
| `fullscreenRequested(bool)` | Solicitud de fullscreen HTML5 |
| `popup_requested(str)` | URL de popup / nueva pestaña interceptada |
| `key_shortcut(int, int)` | `(windows_vk, cef_modifiers)` |
| `context_menu_requested(dict)` | Llaves: `x`, `y`, `link_url`, `src_url`, `selection_text`, `is_editable`, `can_go_back`, `can_go_forward` |
| `download_started(dict)` | Llaves: `download_id`, `url`, `suggested_name`, `total_bytes` |
| `download_updated(dict)` | Llaves: `download_id`, `full_path`, `received_bytes`, `total_bytes`, `percent`, `is_in_progress`, `is_complete`, `is_canceled` |

### Métodos de `BrowserWidget`
`load_url(url)`, `reload(bypass_cache=False)`, `stop()`, `back()`, `forward()`, `can_go_back()`, `can_go_forward()`, `get_navigation_entries()`, `go_to_offset(delta)`, `set_focus(focused=True)`, `get_title()`, `get_url()`, `is_browser_alive()`, `undo()`, `redo()`, `cut()`, `copy()`, `paste()`, `delete()`, `select_all()`, `view_source()`, `print_page()`, `close_browser()`.

---

## 3. `cefsimple/app_config.py` (Carpeta de app y router `<scheme>://`)

Usado por todos los demos de `cefsimple/` (`win32`, `qt`, `wx`) para separar configuración, páginas propias y módulos opcionales de la caché `userdata/` de Chromium:
- `make_app_scheme(app_name) -> str`: limpia `APP_NAME` a un esquema sin espacios ni símbolos (ej. `"Onda N-A"` -> `"ondana"`).
- `get_base_dir(anchor_file=None) -> Path`: resuelve la carpeta del `.exe` o del `.py`.
- `load_app_config(base_dir, app_name="cefsimple") -> dict`: carga o crea `<base_dir>/<app_name>/app_config.json`, agrega `<app_name>/` a `sys.path`, resuelve `cache_dir` / `download_dir` y calcula `app_scheme` y `start_url_resolved`.
- `resolve_navigation_url(raw_input, cfg) -> str`: bloquea `chrome://` directo, redirige páginas internas válidas (`<scheme>://gpu`, `version`, `media`, `net`, `processes`, `webrtc`, `credits`) y resuelve `<scheme>://newtab`, `history`, `downloads`, `settings`.
- `format_display_url(actual_url, cfg) -> str`: deja limpia la barra en `<scheme>://newtab/` y rebrandea `chrome://...` a `<scheme>://...`.
- `load_chromium_history(cfg, limit=250) -> list[dict]` / `load_chromium_downloads(cfg, limit=100) -> list[dict]`: lee el SQLite real `userdata/Default/History` de Chromium mediante copia temporal y combina velocidad en vivo (`speed_bps` / `speed_kbps`).
- `get_favicon_bytes(cfg, domain) -> tuple[bytes, str] | None`: sirve PNGs desde `<app_dir>/favicons/`, el SQLite `userdata/Default/Favicons` de Chromium, o los descarga una única vez.
- `create_app_scheme_handler(cfg, on_cancel_download=None, on_download_dir_change=None, on_navigate=None)`: devuelve el handler listo para `host.register_scheme(cfg["app_scheme"], ...)`, incluyendo `/api/about` (consulta `cefwrapper_get_version()`), `/api/history`, `/api/downloads`, `/api/settings`, `/api/navigate` y `/assets/`.
- `load_optional_module(app_dir, module_name, fallback_dir=None)`: carga `<app_dir>/<module_name>.py` (`navbar.py`, `context_menu.py`) si existe.
