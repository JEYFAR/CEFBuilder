# Referencia ABI C (`cef_wrapper.h`)

**[English](API_C.md) | [Español](API_C_ES.md)** · [Volver al README](../README_ES.md)

`cef_wrapper.dll` expone una ABI C plana (`extern "C"`, `__declspec(dllexport)`) definida en [`cef_wrapper_source/cef_wrapper.h`](../cef_wrapper_source/cef_wrapper.h). Puede consumirse desde Python (`ctypes`), C/C++, C#, Rust, Go o cualquier lenguaje con FFI C.

> **Convención de ID:** `cefw_uint64` (`unsigned long long`) identifica cada browser mediante el **`HWND` del contenedor padre** (`parent_win_id`). Las búsquedas también aceptan el `browser_hwnd` hijo como respaldo, pero se recomienda usar siempre `parent_win_id`.

---

## 1. Ciclo de vida

| Función | Firma | Descripción |
| --- | --- | --- |
| `cefwrapper_initialize` | `int (const wchar_t* cache_path, const wchar_t* locale, int argc, const wchar_t** argv)` | Inicializa CEF una sola vez por proceso. Asigna tanto `cache_path` como `root_cache_path`, reenvía switches extra de `argv[1..argc-1]` en `OnBeforeCommandLineProcessing` (ej. `--disable-gpu`), apunta `browser_subprocess_path` a la ruta definida con `cefwrapper_set_subprocess_path` (o `<dll_dir>\cef_helper.exe`, con respaldo en `<dll_dir>\cef_wrapper.exe`) y activa `no_sandbox = true`. Devuelve `1` si tuvo éxito, `0` si falló. |
| `cefwrapper_do_message_loop_work` | `void (void)` | Ejecuta una iteración del loop de mensajes de CEF. Debe llamarse en el hilo UI cada ~10–16 ms. |
| `cefwrapper_shutdown` | `void (void)` | Limpia todos los callbacks, cancela descargas activas, llama `CloseBrowser(true)` en todos los browsers abiertos, bombea `CefDoMessageLoopWork()` hasta que `g_alive_browsers == 0` y `g_pending_creates == 0` (timeout de seguridad de 5 s), libera `g_app` y ejecuta `CefShutdown()`. |
| `cefwrapper_get_version` | `const char* (void)` | Consulta a `libcef.dll` en tiempo de ejecución vía `cef_version_info(0..7)` y devuelve una cadena UTF-8 estática como `"CEF 156.0.31 / Chromium 156.0.8078.152"`. |
| `cefwrapper_set_subprocess_path` | `void (const wchar_t* exe_path)` | Sobreescribe `browser_subprocess_path` antes de `cefwrapper_initialize()` (ej. un helper renombrado como `MiAppHelper.exe` o tu ejecutable único). Pasar `NULL`/`L""` restaura la autodetección (`cef_helper.exe`). |
| `cefwrapper_execute_process` | `int (void* hinstance)` | Ejecuta `CefExecuteProcess(CefMainArgs(hinstance), new SimpleApp(), nullptr)` para subprocesos propios (como `cef_helper.exe` o apps de un solo ejecutable) sin depender de `bootstrap.exe`. Asegúrate de cargar `chrome_elf.dll` primero en el subproceso. |

---

## 2. Gestión de browsers

| Función | Firma | Descripción |
| --- | --- | --- |
| `cefwrapper_create_browser` | `int (cefw_uint64 parent_win_id, const char* url, int w, int h)` | Atajo para `cefwrapper_create_browser_ex(parent_win_id, 0, 0, w, h, url)`. |
| `cefwrapper_create_browser_ex` | `int (cefw_uint64 parent_win_id, int x, int y, int w, int h, const char* url)` | Crea un browser hijo (`CEF_RUNTIME_STYLE_ALLOY`, `SetAsChild`) sobre `parent_win_id`. Asegura `WS_CLIPCHILDREN` en el padre. Devuelve `1` si se encoló, `0` si CEF no está listo o está cerrando. |
| `cefwrapper_destroy_browser` | `void (cefw_uint64 browser_or_parent_winid)` | Solicita `host->CloseBrowser(true)` en `TID_UI` (idempotente). La entrada del mapa se elimina después en `OnBeforeClose`. |
| `cefwrapper_get_browser_hwnd` | `cefw_uint64 (cefw_uint64 parent_win_id)` | Devuelve el `HWND` nativo de `CefBrowserWindow`, o `0` si aún no se crea. |

---

## 3. Ventana y foco

| Función | Firma | Descripción |
| --- | --- | --- |
| `cefwrapper_resize_browser` | `int (cefw_uint64 browser_or_parent_winid, int w, int h)` | Ajusta el tamaño del browser hijo usando `GetClientRect(parent)` (o `w×h` si no es hijo). Si `OnAfterCreated` aún no corrió, guarda el tamaño y retorna sin mover el padre. |
| `cefwrapper_set_fullscreen` | `void (cefw_uint64 browser_or_parent, int fullscreen)` | Notifica a `FullscreenCallback` si está registrado (el host maneja su ventana). Si no, alterna `WS_CHILD`/`WS_POPUP` directamente sobre el `HWND` del browser. |
| `cefwrapper_set_focus` | `void (cefw_uint64 browser_hwnd_or_parent, int focus)` | Llama `host->SetFocus(focus != 0)` en `TID_UI`. Úsalo al cambiar de pestaña o en `WM_SETFOCUS`. |
| `cefwrapper_is_fullscreen` | `int (cefw_uint64 browser_hwnd_or_parent)` | Devuelve `1` si está en pantalla completa, `0` si no. |

---

## 4. Navegación y estado

| Función | Firma | Descripción |
| --- | --- | --- |
| `cefwrapper_get_title` | `const char* (cefw_uint64 id)` | Devuelve el último título UTF-8 cacheado (buffer `thread_local`). |
| `cefwrapper_get_url` | `const char* (cefw_uint64 id)` | Devuelve la última URL UTF-8 del frame principal (buffer `thread_local`), o `NULL` si está vacía. |
| `cefwrapper_set_url` | `void (cefw_uint64 id, const char* url)` | Carga `url` en el frame principal (`frame->LoadURL`). |
| `cefwrapper_reload` | `void (cefw_uint64 id)` | `browser->Reload()` nativo. |
| `cefwrapper_reload_ignore_cache` | `void (cefw_uint64 id)` | `browser->ReloadIgnoreCache()` nativo. |
| `cefwrapper_stop_load` | `void (cefw_uint64 id)` | Detiene la carga actual (`browser->StopLoad()`). |
| `cefwrapper_GoBack` | `void (cefw_uint64 id)` | Navega atrás si `browser->CanGoBack()`. |
| `cefwrapper_GoForward` | `void (cefw_uint64 id)` | Navega adelante si `browser->CanGoForward()`. |
| `cefwrapper_can_go_back` | `int (cefw_uint64 id)` | Devuelve `1` si puede ir atrás, `0` si no (actualizado en `OnLoadingStateChange`). |
| `cefwrapper_can_go_forward` | `int (cefw_uint64 id)` | Devuelve `1` si puede ir adelante, `0` si no. |
| `cefwrapper_get_navigation_entries` | `const char* (cefw_uint64 id)` | Obtiene de forma síncrona la pila de navegación real de la pestaña vía `GetNavigationEntries` en `TID_UI` y devuelve un arreglo JSON UTF-8 (`[{"index", "current", "title", "url"}, ...]`) en buffer `thread_local`. |
| `cefwrapper_is_loading` | `int (cefw_uint64 id)` | Devuelve `1` mientras está cargando, `0` en caso contrario. |

---

## 5. Scripting y acciones de edición

Todas las acciones de frame se ejecutan en `TID_UI` sobre `browser->GetFocusedFrame()` (con respaldo en `GetMainFrame()`).

| Función | Firma | Acción |
| --- | --- | --- |
| `cefwrapper_ExecuteJavaScript` | `void (cefw_uint64 id, const char* script, const char* frame_name)` | Ejecuta JS UTF-8 en `frame_name` (o en el frame principal si es `NULL`/vacío). |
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

## 6. Descargas

| Función | Firma | Descripción |
| --- | --- | --- |
| `cefwrapper_set_download_dir` | `void (const wchar_t* dir_path)` | Fija una carpeta de descarga automática (guarda directo en `dir_path\<suggested_name>` sin diálogo). Pasar `NULL` o `L""` muestra el diálogo nativo "Guardar como". |
| `cefwrapper_cancel_download` | `void (uint32_t download_id)` | Cancela una descarga activa por ID en `TID_UI`. |

---

## 7. Esquemas URL propios y streaming asíncrono por chunks

Registra protocolos propios de tu app (ej. `miapp://newtab`, `miapp://api/...`, `miapp://stream/...`) **antes** de `cefwrapper_initialize()` para que `SimpleApp::OnRegisterCustomSchemes` los registre tanto en el proceso principal como en todos los subprocesos (`--cef-custom-schemes`) con `STANDARD | SECURE | CORS_ENABLED | FETCH_ENABLED`.

- **MIME y charset:** `"text/html; charset=utf-8"` se separa automáticamente en `SetMimeType("text/html")` + `SetCharset("utf-8")`.
- **Protección anti-CSRF por `Origin`:** Antes de tocar tu handler Python/C, C++ valida `IsRequestOriginAuthorized`: todo `POST`/`PUT`/`PATCH`/`DELETE` **debe** incluir un header `Origin` explícito que coincida con `<scheme>://` o la lista blanca CORS; en caso contrario CEF responde inmediatamente `403 Forbidden` (bloqueando ataques CSRF desde webs externas). Los `GET`/`HEAD` con `Origin` no autorizado también reciben `403`.
- **Política CORS y preflight `OPTIONS`:** Por defecto solo responde `Access-Control-Allow-Origin` para orígenes `<scheme>://`. Llama `cefwrapper_set_scheme_cors(scheme, origins)` con `"*"` (permite cualquier página `https://` / `localhost`) o una lista separada por comas (`"https://miapp.com,http://localhost:3000"`). Las peticiones preflight `OPTIONS` responden `204 No Content` automáticamente. Para **quemar** la política dentro del binario de la DLL (impidiendo cambiarla en runtime), edita `kBakedCorsOrigins` en `cef_handlers.cpp` antes de compilar.

| Función | Firma | Descripción |
| --- | --- | --- |
| `cefwrapper_register_scheme` | `int (const char* scheme_name, SchemeRequestCallback callback)` | Handler de una sola pieza: `callback(method, url, post_data, post_len, write_response, ctx)` entrega status, MIME y bytes completos mediante `write_response`. |
| `cefwrapper_register_scheme_stream` | `int (const char* scheme_name, SchemeStreamOpenCallback on_open, SchemeStreamReadCallback on_read, SchemeStreamCloseCallback on_close)` | Handler de **streaming asíncrono por chunks** ejecutando cada lectura en un `std::thread` dedicado (un stream lento como `ffmpeg` nunca bloquea otras peticiones ni los hilos UI/IO), con cancelación sin carreras (`in_flight_`/`close_pending_`). `on_open` devuelve un handle opaco (`NULL` = 404) y fija `*out_content_length` (`-1` para streams de longitud desconocida). `on_read(handle, out_buf, max_bytes)` devuelve `>0` bytes leídos, `0` para EOF o `<0` para error. `on_close(handle)` se ejecuta exactamente una vez al terminar, fallar o cancelar la pestaña (ideal para terminar pipes de `ffmpeg` / subprocesos). |
| `cefwrapper_set_scheme_cors` | `void (const char* scheme_name, const char* allowed_origins)` | Configura los orígenes CORS permitidos para `scheme_name`: `NULL`/`""` (solo el mismo esquema), `"*"` (abierto a cualquier página) o lista CSV (ej. `"https://miapp.com,http://localhost:3000"`). |

---

## 8. Callbacks

Todos los punteros se guardan en `std::atomic` y se invocan **sin ningún mutex tomado**. Pasa `NULL` a cualquier setter para desregistrarlo.

| Setter | Firma del callback | Cuándo se dispara |
| --- | --- | --- |
| `cefwrapper_set_fullscreen_callback` | `void (cefw_uint64 browser_id, int is_fullscreen)` | Al entrar/salir de fullscreen HTML5. Si está registrado, el host controla la ventana. |
| `cefwrapper_set_favicon_callback` | `void (cefw_uint64 browser_id, const uint8_t* bgra_data, int width, int height)` | Entrega un bitmap BGRA 32-bit premultiplicado (hasta 32×32 px). Copia el buffer antes de retornar. |
| `cefwrapper_set_loading_callback` | `void (cefw_uint64 browser_id, int is_loading)` | En `OnLoadingStateChange`. |
| `cefwrapper_set_popup_callback` | `void (cefw_uint64 browser_id, const char* url)` | En `OnBeforePopup`, `OnOpenURLFromTab` (clic central / Ctrl+clic) y opción *"Abrir enlace en una pestaña nueva"* del menú Alloy. Siempre cancela ventanas sueltas. |
| `cefwrapper_set_title_callback` | `void (cefw_uint64 browser_id, const char* title)` | En `OnTitleChange` (UTF-8). |
| `cefwrapper_set_address_callback` | `void (cefw_uint64 browser_id, const char* url)` | En `OnAddressChange` solo del frame principal (UTF-8). |
| `cefwrapper_set_key_callback` | `void (cefw_uint64 browser_id, int windows_key_code, int modifiers)` | En `KEYEVENT_RAWKEYDOWN` para atajos interceptados (`F5`, `Alt+←/→`, `Ctrl+T/W/L/R/H/J/P/U/Tab`). `modifiers` usa la máscara `EVENTFLAG_*` de CEF. |
| `cefwrapper_set_context_menu_callback` | `void (cefw_uint64 browser_id, int x, int y, const char* link_url, const char* src_url, const char* selection_text, int is_editable, int can_go_back, int can_go_forward)` | Si está registrado, suprime el menú nativo Alloy y delega el dibujo al host. `x, y` son coordenadas cliente. |
| `cefwrapper_set_download_start_callback` | `void (cefw_uint64 browser_id, uint32_t download_id, const char* url, const char* suggested_name, int64_t total_bytes)` | En `OnBeforeDownload`. |
| `cefwrapper_set_download_progress_callback` | `void (cefw_uint64 browser_id, uint32_t download_id, const char* full_path, int64_t received_bytes, int64_t total_bytes, int percent, int is_in_progress, int is_complete, int is_canceled)` | En cada `OnDownloadUpdated`. |

### Reglas de hilos y reentrada
- Los punteros `const char*` y `bgra_data` **solo son válidos durante la llamada del callback** — cópialos de inmediato.
- **Nunca** abras diálogos bloqueantes ni re-entres al loop de tu GUI dentro de un callback. Encola los datos al hilo principal (`queue.SimpleQueue` o `Qt.QueuedConnection`).
