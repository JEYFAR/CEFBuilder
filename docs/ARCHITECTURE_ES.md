# Arquitectura y Extensibilidad

**[English](ARCHITECTURE.md) | [Español](ARCHITECTURE_ES.md)** · [Volver al README](../README_ES.md)

---

## 1. Modelo de procesos

Chromium es multiproceso. Como el host es Python (`python.exe` o un ejecutable empaquetado), CEF necesita un ejecutable Win32 ligero para sus subprocesos renderer/GPU/utility. CEFBuilder compila su propio **`cef_helper.exe` nativo de ~53 KB** (reemplazando el `bootstrap.exe` de 4.1 MB de CEF manteniendo 100% aceleración GPU Direct3D 11 por hardware):

```
┌───────────────────────────────────────────────────────┐
│  Proceso Principal (python.exe / TuApp.exe)           │
│   ├─ Ventana GUI (Win32 / PySide6 / wxPython) -> HWND │
│   ├─ cef_bindings.py (ctypes)                         │
│   └─ cef_wrapper.dll  ──► libcef.dll (Browser Process)│
└──────────────────┬────────────────────────────────────┘
                   │ lanza (browser_subprocess_path)
                   ▼
┌───────────────────────────────────────────────────────┐
│  cef_helper.exe (~53 KB helper C++ propio)            │
│   ├─ Manifiesto Win10/11 + PerMonitorV2 + stack 8 MB  │
│   ├─ carga chrome_elf.dll PRIMERO (hooks GPU hardware)│
│   └─ carga cef_wrapper.dll -> cefwrapper_execute_process()
│      ├─ --type=renderer                               │
│      ├─ --type=gpu-process (Direct3D 11 / ANGLE)      │
│      └─ --type=utility / network                      │
└───────────────────────────────────────────────────────┘
```

- **Por qué `cef_helper.exe` mantiene la GPU por hardware sin `bootstrap.exe`:** embebe manifiesto de compatibilidad Windows 10/11 (`supportedOS` + `maxversiontested 10.0.18362.0`), carga `chrome_elf.dll` antes que `cef_wrapper.dll`/`libcef.dll`, enlaza con `/STACK:8388608`, exporta `NvOptimusEnablement` / `AmdPowerXpressRequestHighPerformance` e invoca `CefExecuteProcess` con `new SimpleApp()` (conservando los esquemas URL propios). Puedes personalizar libremente su ícono, versión, nombre (`host.set_subprocess_path(...)`), o incluso embeber `python313.dll` dentro de un único lanzador `.exe` propio que salga en C++ al detectar `--type=`.

- **Un solo Browser Process y bloqueo de relanzamiento:** `cefwrapper_initialize()` se llama una única vez. Abrir pestañas o ventanas nuevas crea más vistas `CefBrowser` dentro del **mismo** proceso (compartiendo `root_cache_path`, cookies, GPU y red). Si se lanza por accidente una segunda instancia contra la misma carpeta de caché, `SimpleApp::OnAlreadyRunningAppRelaunch` intercepta el relanzamiento de `ProcessSingleton`, restaura/enfoca la ventana existente y devuelve `true` para que Chromium nunca abra una ventana suelta de Chrome UI.
- **Estilo Alloy:** cada browser hijo fija `window_info.runtime_style = CEF_RUNTIME_STYLE_ALLOY` para evitar que CEF 154+ inyecte UI de Chrome o comandos de menú propios de Chrome (*"Abrir en nueva ventana"*, *"Incógnito"*).

---

## 2. Módulos C++ (`cef_wrapper_source/`)

| Archivo | Responsabilidad |
| --- | --- |
| `cef_wrapper.h` | ABI pública C: todos los `typedef`s de callbacks y los 51 exports `CEF_API` (incluyendo `cefwrapper_get_version`, `cefwrapper_set_subprocess_path`, `cefwrapper_execute_process`, esquemas propios, streaming y CORS). |
| `wrapper_state.h/.cpp` | Estado interno (`g_map`, `g_map_mutex`, contadores atómicos, punteros atómicos a callbacks, descargas activas, switches CLI extra, `RunOnUI`, `RunFrameAction`). |
| `cef_handlers.h/.cpp` | `SimpleApp` (`OnBeforeCommandLineProcessing`, `OnRegisterCustomSchemes`, `OnBeforeChildProcessLaunch` propagando `--cef-custom-schemes`, `OnContextInitialized`, `OnAlreadyRunningAppRelaunch`), `CustomSchemeResourceHandler`, `StreamSchemeResourceHandler` (`std::thread` dedicado por stream + protección anti-CSRF por `Origin`), `SimpleLifeSpanHandler`, `SimpleDisplayHandler`, `SimpleLoadHandler`, `SimpleKeyboardHandler`, `SimpleRequestHandler`, `SimpleContextMenuHandler`, `SimpleDownloadHandler`, `SimpleClient`. |
| `cef_window.cpp` | Ventanas Win32 (`cefwrapper_resize_browser`, `cefwrapper_set_fullscreen`, `cefwrapper_set_focus`, `cefwrapper_is_fullscreen`). |
| `cef_exports.cpp` | Exports `extern "C"` de ciclo de vida/versión/subprocesos/navegación/edición/descargas, `RunWinMain` (respaldo bootstrap) y `DllMain`. |
| `helper/cef_helper.cpp` + `.rc` + `.manifest` | Helper de subprocesos propio de ~53 KB (precarga `chrome_elf.dll`, manifiesto Win10/11 + PerMonitorV2, ícono y versión propios, llama `cefwrapper_execute_process`). |
| `thisdll.h` / `version.rc` | Recurso de metadatos y versión de la DLL (parcheado automáticamente desde `include/cef_version.h` por `builder_core.py`). |

---

## 3. Contrato de cierre limpio (`Shutdown`)

CEF exige que **todos** los browsers completen `OnBeforeClose` antes de llamar `CefShutdown()` (si no, `libcef.dll` dispara un breakpoint `0x80000003` o deja subprocesos zombi):
1. `CreateBrowserOnUI` inserta el `BrowserEntry` en `g_map` **antes** de `CefBrowserHost::CreateBrowser` e incrementa `g_pending_creates`.
2. `OnAfterCreated` incrementa `g_alive_browsers`, decrementa `g_pending_creates` y verifica `entry.closing` (llamando inmediatamente `CloseBrowser(true)` si se destruyó antes de terminar la creación).
3. `cefwrapper_destroy_browser` marca `closing = true` y postea `host->CloseBrowser(true)` **sin** borrar `g_map`.
4. `OnBeforeClose` elimina la entrada de `g_map` y decrementa `g_alive_browsers`.
5. `cefwrapper_shutdown` desconecta callbacks, cancela descargas activas, cierra todos los browsers restantes, bombea `CefDoMessageLoopWork()` hasta que ambos contadores lleguen a `0` (timeout de seguridad de 5 s), drena 5 iteraciones finales, libera `g_app` y llama `CefShutdown()`.

---

## 4. Carpeta de app estilo Electron (`cefsimple/`)

Todos los demos (`cefsimple/win32/`, `cefsimple/qt/`, `cefsimple/wx/`) separan configuración y módulos opcionales de la caché de Chromium:

```
output/
├── cef_wrapper.dll / cef_helper.exe / libcef.dll / *.pak / locales/
├── cef_bindings.py
├── browser_widget.py           # Exportado cuando usas PySide6 (Qt)
├── app_config.py
├── testCEF.py                  # Demo opcional — define APP_NAME = "cefsimple"
├── userdata/                   # Caché de Chromium (se puede borrar sin perder config)
└── <APP_NAME>/                 # Carpeta de tu aplicación
    ├── app_config.json         # Se crea automáticamente con defaults si no existe
    ├── newtab.html             # Página de inicio servida en <scheme>://newtab/
    ├── history.html            # Historial en vivo (<scheme>://history/)
    ├── downloads.html          # Gestor de descargas en vivo (<scheme>://downloads/)
    ├── settings.html           # Configuración estilo Chromium (<scheme>://settings/)
    ├── assets/                 # Íconos embebidos logo y blank_page (.svg/.png/.ico)
    ├── favicons/               # Caché local de favicons PNG servidos en <scheme>://favicon/<dominio>
    ├── navbar.py               # Módulo opcional de barra vectorial oscura + DownloadsPopup
    └── context_menu.py         # Módulo opcional oscuro (si se borra, usa menú Alloy nativo)
```

`app_config.json` por defecto:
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

## 5. Cómo agregar un nuevo handler o callback en C++

1. **Declara la firma C** en `cef_wrapper.h` (`typedef` + setter/export `CEF_API`).
2. **Agrega el puntero atómico** en `wrapper_state.h/.cpp` y límpialo en `ClearAllCallbacks()`.
3. **Implementa el handler** en `cef_handlers.h/.cpp` y regístralo en `SimpleClient`. Suelta siempre `g_map_mutex` **antes** de invocar cualquier callback C.
4. **Exporta el setter/función** en `cef_exports.cpp`.
5. **Mapea la firma** en `cef_bindings.py` (`_SIGNATURES` + método en `CEFHost`/`CEFBrowserView`) y opcionalmente agrega señal en cola en `browser_widget.py`.
6. Recompila con `python build.py` — compila automáticamente todos los `*.cpp` dentro de `cef_wrapper_source/`.
