"""
cef_bindings.py - Bindings universales (puro ctypes, sin dependencias GUI) para cef_wrapper.dll.

Sirve con cualquier framework en Windows que entregue un HWND entero:
- Win32 directo: hwnd
- PySide6 / PyQt6: int(widget.winId())
- wxPython: panel.GetHandle()
"""
import ctypes
import json
import os
import sys
import threading

# --- Callback ctypes prototypes ---
FullscreenCallback = ctypes.CFUNCTYPE(None, ctypes.c_uint64, ctypes.c_int)
FaviconCallback = ctypes.CFUNCTYPE(None, ctypes.c_uint64, ctypes.POINTER(ctypes.c_uint8), ctypes.c_int, ctypes.c_int)
LoadingStateCallback = ctypes.CFUNCTYPE(None, ctypes.c_uint64, ctypes.c_int)
PopupCallback = ctypes.CFUNCTYPE(None, ctypes.c_uint64, ctypes.c_char_p)
TitleCallback = ctypes.CFUNCTYPE(None, ctypes.c_uint64, ctypes.c_char_p)
AddressCallback = ctypes.CFUNCTYPE(None, ctypes.c_uint64, ctypes.c_char_p)
KeyEventCallback = ctypes.CFUNCTYPE(None, ctypes.c_uint64, ctypes.c_int, ctypes.c_int)
ContextMenuCallback = ctypes.CFUNCTYPE(
    None,
    ctypes.c_uint64,
    ctypes.c_int, ctypes.c_int,
    ctypes.c_char_p, ctypes.c_char_p, ctypes.c_char_p,
    ctypes.c_int, ctypes.c_int, ctypes.c_int,
)
DownloadStartCallback = ctypes.CFUNCTYPE(
    None,
    ctypes.c_uint64,
    ctypes.c_uint32,
    ctypes.c_char_p,
    ctypes.c_char_p,
    ctypes.c_int64,
)
DownloadProgressCallback = ctypes.CFUNCTYPE(
    None,
    ctypes.c_uint64,
    ctypes.c_uint32,
    ctypes.c_char_p,
    ctypes.c_int64,
    ctypes.c_int64,
    ctypes.c_int,
    ctypes.c_int,
    ctypes.c_int,
    ctypes.c_int,
)
SchemeResponseWriter = ctypes.CFUNCTYPE(
    None,
    ctypes.c_void_p,
    ctypes.c_int,
    ctypes.c_char_p,
    ctypes.POINTER(ctypes.c_uint8),
    ctypes.c_int,
)
SchemeRequestCallback = ctypes.CFUNCTYPE(
    ctypes.c_int,
    ctypes.c_char_p,
    ctypes.c_char_p,
    ctypes.POINTER(ctypes.c_uint8),
    ctypes.c_int,
    SchemeResponseWriter,
    ctypes.c_void_p,
)
SchemeStreamOpenCallback = ctypes.CFUNCTYPE(
    ctypes.c_void_p,
    ctypes.c_char_p,
    ctypes.c_char_p,
    ctypes.POINTER(ctypes.c_uint8),
    ctypes.c_int,
    ctypes.POINTER(ctypes.c_int),
    ctypes.c_void_p,
    ctypes.c_int,
    ctypes.POINTER(ctypes.c_int64),
)
SchemeStreamReadCallback = ctypes.CFUNCTYPE(
    ctypes.c_int,
    ctypes.c_void_p,
    ctypes.POINTER(ctypes.c_uint8),
    ctypes.c_int,
)
SchemeStreamCloseCallback = ctypes.CFUNCTYPE(
    None,
    ctypes.c_void_p,
)

# --- Function signatures ---
_SIGNATURES = [
    ("cefwrapper_initialize", [ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_int, ctypes.POINTER(ctypes.c_wchar_p)], ctypes.c_int),
    ("cefwrapper_do_message_loop_work", [], None),
    ("cefwrapper_shutdown", [], None),
    ("cefwrapper_get_version", [], ctypes.c_char_p),
    ("cefwrapper_set_subprocess_path", [ctypes.c_wchar_p], None),
    ("cefwrapper_execute_process", [ctypes.c_void_p], ctypes.c_int),
    ("cefwrapper_create_browser", [ctypes.c_uint64, ctypes.c_char_p, ctypes.c_int, ctypes.c_int], ctypes.c_int),
    ("cefwrapper_create_browser_ex", [ctypes.c_uint64, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_char_p], ctypes.c_int),
    ("cefwrapper_destroy_browser", [ctypes.c_uint64], None),
    ("cefwrapper_get_browser_hwnd", [ctypes.c_uint64], ctypes.c_uint64),
    ("cefwrapper_resize_browser", [ctypes.c_uint64, ctypes.c_int, ctypes.c_int], ctypes.c_int),
    ("cefwrapper_set_fullscreen", [ctypes.c_uint64, ctypes.c_int], None),
    ("cefwrapper_set_focus", [ctypes.c_uint64, ctypes.c_int], None),
    ("cefwrapper_is_fullscreen", [ctypes.c_uint64], ctypes.c_int),
    ("cefwrapper_get_title", [ctypes.c_uint64], ctypes.c_char_p),
    ("cefwrapper_get_url", [ctypes.c_uint64], ctypes.c_char_p),
    ("cefwrapper_set_url", [ctypes.c_uint64, ctypes.c_char_p], None),
    ("cefwrapper_reload", [ctypes.c_uint64], None),
    ("cefwrapper_reload_ignore_cache", [ctypes.c_uint64], None),
    ("cefwrapper_stop_load", [ctypes.c_uint64], None),
    ("cefwrapper_GoBack", [ctypes.c_uint64], None),
    ("cefwrapper_GoForward", [ctypes.c_uint64], None),
    ("cefwrapper_can_go_back", [ctypes.c_uint64], ctypes.c_int),
    ("cefwrapper_can_go_forward", [ctypes.c_uint64], ctypes.c_int),
    ("cefwrapper_get_navigation_entries", [ctypes.c_uint64], ctypes.c_char_p),
    ("cefwrapper_is_loading", [ctypes.c_uint64], ctypes.c_int),
    ("cefwrapper_ExecuteJavaScript", [ctypes.c_uint64, ctypes.c_char_p, ctypes.c_char_p], None),
    ("cefwrapper_undo", [ctypes.c_uint64], None),
    ("cefwrapper_redo", [ctypes.c_uint64], None),
    ("cefwrapper_cut", [ctypes.c_uint64], None),
    ("cefwrapper_copy", [ctypes.c_uint64], None),
    ("cefwrapper_paste", [ctypes.c_uint64], None),
    ("cefwrapper_delete", [ctypes.c_uint64], None),
    ("cefwrapper_select_all", [ctypes.c_uint64], None),
    ("cefwrapper_view_source", [ctypes.c_uint64], None),
    ("cefwrapper_print", [ctypes.c_uint64], None),
    ("cefwrapper_set_download_dir", [ctypes.c_wchar_p], None),
    ("cefwrapper_cancel_download", [ctypes.c_uint32], None),
    ("cefwrapper_register_scheme", [ctypes.c_char_p, ctypes.c_void_p], ctypes.c_int),
    ("cefwrapper_register_scheme_stream", [ctypes.c_char_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p], ctypes.c_int),
    ("cefwrapper_set_scheme_cors", [ctypes.c_char_p, ctypes.c_char_p], None),
    ("cefwrapper_set_fullscreen_callback", [ctypes.c_void_p], None),
    ("cefwrapper_set_favicon_callback", [ctypes.c_void_p], None),
    ("cefwrapper_set_loading_callback", [ctypes.c_void_p], None),
    ("cefwrapper_set_popup_callback", [ctypes.c_void_p], None),
    ("cefwrapper_set_title_callback", [ctypes.c_void_p], None),
    ("cefwrapper_set_address_callback", [ctypes.c_void_p], None),
    ("cefwrapper_set_key_callback", [ctypes.c_void_p], None),
    ("cefwrapper_set_context_menu_callback", [ctypes.c_void_p], None),
    ("cefwrapper_set_download_start_callback", [ctypes.c_void_p], None),
    ("cefwrapper_set_download_progress_callback", [ctypes.c_void_p], None),
]


def default_dll_dir():
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.abspath(__file__))


def decode_cstr(ptr):
    if not ptr:
        return ""
    return ptr.decode("utf-8", errors="replace")


def map_exports(lib):
    if lib is None:
        return
    for name, argtypes, restype in _SIGNATURES:
        fn = getattr(lib, name, None)
        if fn is not None:
            fn.argtypes = argtypes
            fn.restype = restype


def load_cef_dll(dll_path=None):
    """Carga cef_wrapper.dll y mapea sus exports. Devuelve CDLL o None si falla."""
    path = dll_path or os.path.join(default_dll_dir(), "cef_wrapper.dll")
    if not os.path.exists(path):
        print(f"Error: {path} not found. CEF browser will not work.")
        return None
    if os.name == "nt" and hasattr(os, "add_dll_directory"):
        os.add_dll_directory(os.path.dirname(path))
    try:
        lib = ctypes.CDLL(path)
        map_exports(lib)
        return lib
    except Exception as e:
        print(f"Error loading CEF DLL: {e}")
        return None


# Instancia global por defecto (mantiene compatibilidad directa)
current_dir = default_dll_dir()
cef = load_cef_dll()


class CEFBrowserView:
    """Handle ligero sobre un browser nativo asociado a un HWND (cualquier framework)."""

    def __init__(self, lib, parent_hwnd: int):
        self.lib = lib
        self.parent_hwnd = int(parent_hwnd)

    def _call(self, name, *args, default=None):
        if not self.lib or not self.parent_hwnd:
            return default
        fn = getattr(self.lib, name, None)
        if fn is None:
            return default
        return fn(ctypes.c_uint64(self.parent_hwnd), *args)

    def create(self, url="https://www.google.com", x=0, y=0, width=800, height=600) -> bool:
        encoded = (url or "about:blank").encode("utf-8")
        return bool(self._call("cefwrapper_create_browser_ex", x, y, max(1, int(width)), max(1, int(height)), encoded, default=0))

    def resize(self, width: int, height: int):
        if width > 0 and height > 0:
            self._call("cefwrapper_resize_browser", int(width), int(height))

    def set_focus(self, focused: bool = True):
        self._call("cefwrapper_set_focus", 1 if focused else 0)

    def set_fullscreen(self, fullscreen: bool):
        self._call("cefwrapper_set_fullscreen", 1 if fullscreen else 0)

    def is_fullscreen(self) -> bool:
        return bool(self._call("cefwrapper_is_fullscreen", default=0))

    def load_url(self, url: str):
        self._call("cefwrapper_set_url", url.encode("utf-8"))

    def reload(self, bypass_cache: bool = False):
        self._call("cefwrapper_reload_ignore_cache" if bypass_cache else "cefwrapper_reload")

    def stop(self):
        self._call("cefwrapper_stop_load")

    def back(self):
        self._call("cefwrapper_GoBack")

    def forward(self):
        self._call("cefwrapper_GoForward")

    def can_go_back(self) -> bool:
        return bool(self._call("cefwrapper_can_go_back", default=0))

    def can_go_forward(self) -> bool:
        return bool(self._call("cefwrapper_can_go_forward", default=0))

    def get_navigation_entries(self) -> list:
        raw = decode_cstr(self._call("cefwrapper_get_navigation_entries"))
        if not raw:
            return []
        try:
            data = json.loads(raw)
            return data if isinstance(data, list) else []
        except Exception:
            return []

    def go_to_offset(self, delta: int):
        delta = int(delta)
        if delta == 0:
            return
        if delta == -1:
            self.back()
        elif delta == 1:
            self.forward()
        else:
            self.execute_js(f"window.history.go({delta});")

    def is_loading(self) -> bool:
        return bool(self._call("cefwrapper_is_loading", default=0))

    def get_title(self) -> str:
        return decode_cstr(self._call("cefwrapper_get_title"))

    def get_url(self) -> str:
        return decode_cstr(self._call("cefwrapper_get_url"))

    def execute_js(self, script: str, frame_name: str = ""):
        frame_bytes = frame_name.encode("utf-8") if frame_name else None
        self._call("cefwrapper_ExecuteJavaScript", script.encode("utf-8"), frame_bytes)

    def undo(self): self._call("cefwrapper_undo")
    def redo(self): self._call("cefwrapper_redo")
    def cut(self): self._call("cefwrapper_cut")
    def copy(self): self._call("cefwrapper_copy")
    def paste(self): self._call("cefwrapper_paste")
    def delete(self): self._call("cefwrapper_delete")
    def select_all(self): self._call("cefwrapper_select_all")
    def view_source(self): self._call("cefwrapper_view_source")
    def print_page(self): self._call("cefwrapper_print")

    def destroy(self):
        self._call("cefwrapper_destroy_browser")


class CEFHost:
    """Controlador universal del ciclo de vida y callbacks de cef_wrapper.dll.

    Nota: No llames directamente a APIs del GUI dentro de los callbacks C -> Python.
    Encola los datos en una queue.SimpleQueue (o señal en cola de Qt) y procésalos
    en tu loop principal de eventos.
    """

    def __init__(self, lib=None):
        self.lib = lib if lib is not None else cef
        self.initialized = False
        self._cb_refs = {}

    def initialize(self, cache_path: str, locale: str = "es-419", args=None) -> bool:
        if self.initialized:
            return True
        if not self.lib:
            return False
        os.makedirs(cache_path, exist_ok=True)
        app_args = list(args) if args else [""]
        argc = len(app_args)
        argv = (ctypes.c_wchar_p * (argc + 1))()
        for i, arg in enumerate(app_args):
            argv[i] = arg
        argv[argc] = None
        ok = bool(self.lib.cefwrapper_initialize(cache_path, locale, argc, argv))
        self.initialized = ok
        return ok

    def pump(self):
        if self.initialized and self.lib:
            self.lib.cefwrapper_do_message_loop_work()

    def shutdown(self):
        if self.initialized and self.lib:
            self.lib.cefwrapper_shutdown()
            self.initialized = False

    def get_version(self) -> str:
        if self.lib and hasattr(self.lib, "cefwrapper_get_version"):
            return decode_cstr(self.lib.cefwrapper_get_version())
        return ""

    def set_subprocess_path(self, exe_path: str):
        """Fija un ejecutable subproceso personalizado (llamar antes de initialize())."""
        if self.lib and hasattr(self.lib, "cefwrapper_set_subprocess_path"):
            self.lib.cefwrapper_set_subprocess_path(exe_path or "")

    def execute_process(self, hinstance: int = 0) -> int:
        if self.lib and hasattr(self.lib, "cefwrapper_execute_process"):
            return int(self.lib.cefwrapper_execute_process(ctypes.c_void_p(int(hinstance or 0))))
        return -1

    def set_download_dir(self, dir_path: str):
        if self.lib and hasattr(self.lib, "cefwrapper_set_download_dir"):
            self.lib.cefwrapper_set_download_dir(dir_path or "")

    def cancel_download(self, download_id: int):
        if self.lib and hasattr(self.lib, "cefwrapper_cancel_download"):
            self.lib.cefwrapper_cancel_download(ctypes.c_uint32(int(download_id)))

    def set_scheme_cors(self, scheme_name: str, allowed_origins: str = ""):
        """Configura orígenes CORS permitidos para un esquema propio.

        - `""` (por defecto): solo el propio esquema `<scheme>://`.
        - `"*"`: permite cualquier origen (`https://`, `http://localhost:...`, etc.).
        - Lista separada por comas: ej. `"https://miweb.com,http://localhost:3000"`.
        """
        if self.lib and hasattr(self.lib, "cefwrapper_set_scheme_cors") and scheme_name:
            scheme_b = scheme_name.strip().lower().encode("utf-8")
            origins_b = allowed_origins.encode("utf-8") if allowed_origins else None
            self.lib.cefwrapper_set_scheme_cors(scheme_b, origins_b)

    def register_scheme(self, scheme_name: str, handler, cors_origins: str = "") -> bool:
        """Registra un esquema propio (ej. 'cefsimple') antes de initialize().

        `handler(method: str, url: str, body: bytes)` puede devolver:
          - `(status, mime_type, bytes | str)` -> respuesta completa en memoria.
          - `(status, mime_type, iterator_o_file)` -> streaming asíncrono por chunks
            (ej. generador de Python o `proc.stdout` de `ffmpeg`/PowerShell).
          - `(status, mime_type, iterator_o_file, on_close)` -> streaming con cleanup
            garantizado al terminar o cancelar (ej. `proc.terminate`).
          - `None` -> 404 Not Found.
        `cors_origins`: `""` (solo el mismo esquema), `"*"` (abierto) o lista separada por comas.
        Nota: corre en hilos worker/IO de CEF (no llames APIs GUI dentro del handler).
        """
        if not self.lib or not scheme_name or handler is None:
            return False
        scheme_clean = scheme_name.strip().lower()
        if cors_origins:
            self.set_scheme_cors(scheme_clean, cors_origins)

        # Usar el pipeline asíncrono por chunks si la DLL lo expone (soporta bytes + streaming)
        if hasattr(self.lib, "cefwrapper_register_scheme_stream"):
            streams = {}
            streams_lock = threading.Lock()
            next_id = [1]

            class _StreamState:
                __slots__ = ("source", "on_close", "pending", "closed")
                def __init__(self, source, on_close=None):
                    self.source = source
                    self.on_close = on_close
                    self.pending = bytearray()
                    self.closed = False

                def read_chunk(self, max_bytes: int) -> bytes:
                    if self.closed or max_bytes <= 0:
                        return b""
                    if self.pending:
                        out = bytes(self.pending[:max_bytes])
                        del self.pending[:max_bytes]
                        return out
                    src = self.source
                    if src is None:
                        return b""
                    if isinstance(src, (bytes, bytearray, memoryview)):
                        if not src:
                            self.source = None
                            return b""
                        out = bytes(src[:max_bytes])
                        self.source = src[max_bytes:] if len(src) > max_bytes else None
                        return out
                    if hasattr(src, "read"):
                        chunk = src.read(max_bytes)
                        if isinstance(chunk, str):
                            chunk = chunk.encode("utf-8")
                        return bytes(chunk) if chunk else b""
                    # Iterador / generador
                    while True:
                        try:
                            chunk = next(src)
                        except StopIteration:
                            self.source = None
                            return b""
                        if not chunk:
                            continue
                        if isinstance(chunk, str):
                            chunk = chunk.encode("utf-8")
                        chunk = bytes(chunk)
                        if len(chunk) <= max_bytes:
                            return chunk
                        self.pending.extend(chunk[max_bytes:])
                        return chunk[:max_bytes]

                def close(self):
                    if self.closed:
                        return
                    self.closed = True
                    src = self.source
                    self.source = None
                    if src is not None and hasattr(src, "close"):
                        try:
                            src.close()
                        except Exception:
                            pass
                    if self.on_close is not None:
                        try:
                            self.on_close()
                        except Exception:
                            pass

            def _on_open(method_ptr, url_ptr, post_ptr, post_len, out_status, out_mime, mime_buf_len, out_len):
                try:
                    method = decode_cstr(method_ptr) or "GET"
                    url = decode_cstr(url_ptr)
                    body = ctypes.string_at(post_ptr, int(post_len)) if (post_ptr and post_len > 0) else b""
                    res = handler(method, url, body)
                    if res is None:
                        return 0
                    if len(res) == 4:
                        status, mime, payload, on_close = res
                    else:
                        status, mime, payload = res
                        on_close = None

                    if isinstance(payload, str):
                        payload = payload.encode("utf-8")
                    if isinstance(payload, (bytes, bytearray, memoryview)):
                        source = bytes(payload)
                        content_length = len(source)
                    elif hasattr(payload, "read"):
                        source = payload
                        content_length = -1
                    else:
                        source = iter(payload)
                        content_length = -1

                    out_status[0] = int(status)
                    mime_b = (mime or "application/octet-stream").encode("utf-8")[: max(1, int(mime_buf_len) - 1)]
                    ctypes.memmove(out_mime, mime_b, len(mime_b))
                    ctypes.cast(out_mime, ctypes.POINTER(ctypes.c_char))[len(mime_b)] = b"\x00"
                    out_len[0] = int(content_length)

                    with streams_lock:
                        sid = next_id[0]
                        next_id[0] += 1
                        streams[sid] = _StreamState(source, on_close=on_close)
                    return sid
                except Exception as e:
                    err = f"Scheme handler error: {e}".encode("utf-8", errors="replace")
                    out_status[0] = 500
                    mime_b = b"text/plain; charset=utf-8"
                    ctypes.memmove(out_mime, mime_b, len(mime_b))
                    ctypes.cast(out_mime, ctypes.POINTER(ctypes.c_char))[len(mime_b)] = b"\x00"
                    out_len[0] = len(err)
                    with streams_lock:
                        sid = next_id[0]
                        next_id[0] += 1
                        streams[sid] = _StreamState(err)
                    return sid

            def _on_read(handle_ptr, out_buf, max_bytes):
                sid = int(handle_ptr or 0)
                with streams_lock:
                    st = streams.get(sid)
                if st is None:
                    return 0
                try:
                    chunk = st.read_chunk(int(max_bytes))
                    if not chunk:
                        return 0
                    ctypes.memmove(out_buf, chunk, len(chunk))
                    return len(chunk)
                except Exception:
                    return -1

            def _on_close(handle_ptr):
                sid = int(handle_ptr or 0)
                with streams_lock:
                    st = streams.pop(sid, None)
                if st is not None:
                    st.close()

            cb_open = SchemeStreamOpenCallback(_on_open)
            cb_read = SchemeStreamReadCallback(_on_read)
            cb_close = SchemeStreamCloseCallback(_on_close)
            self._cb_refs[f"scheme_stream:{scheme_clean}"] = (cb_open, cb_read, cb_close, streams)
            return bool(self.lib.cefwrapper_register_scheme_stream(scheme_clean.encode("utf-8"), cb_open, cb_read, cb_close))

        if not hasattr(self.lib, "cefwrapper_register_scheme"):
            return False

        def _trampoline(method_ptr, url_ptr, post_ptr, post_len, writer, ctx):
            try:
                method = decode_cstr(method_ptr) or "GET"
                url = decode_cstr(url_ptr)
                body = ctypes.string_at(post_ptr, int(post_len)) if (post_ptr and post_len > 0) else b""
                res = handler(method, url, body)
                if res is None:
                    return 0
                status, mime, data = res[:3]
                if isinstance(data, str):
                    data = data.encode("utf-8")
                data = bytes(data or b"")
                mime_b = (mime or "application/octet-stream").encode("utf-8")
                if data:
                    buf = (ctypes.c_uint8 * len(data)).from_buffer_copy(data)
                    writer(ctx, int(status), mime_b, buf, len(data))
                else:
                    writer(ctx, int(status), mime_b, None, 0)
                return 1
            except Exception as e:
                err = f"Scheme handler error: {e}".encode("utf-8", errors="replace")
                buf = (ctypes.c_uint8 * len(err)).from_buffer_copy(err)
                writer(ctx, 500, b"text/plain; charset=utf-8", buf, len(err))
                return 1

        cb = SchemeRequestCallback(_trampoline)
        self._cb_refs[f"scheme:{scheme_clean}"] = cb
        return bool(self.lib.cefwrapper_register_scheme(scheme_clean.encode("utf-8"), cb))

    def _set_cb(self, key, setter_name, proto, fn):
        if not self.lib:
            return
        setter = getattr(self.lib, setter_name, None)
        if setter is None:
            return
        if fn is None:
            self._cb_refs.pop(key, None)
            setter(None)
        else:
            cb = proto(fn)
            self._cb_refs[key] = cb
            setter(cb)

    def on_fullscreen(self, fn):        self._set_cb("fullscreen", "cefwrapper_set_fullscreen_callback", FullscreenCallback, fn)
    def on_favicon(self, fn):           self._set_cb("favicon", "cefwrapper_set_favicon_callback", FaviconCallback, fn)
    def on_loading(self, fn):           self._set_cb("loading", "cefwrapper_set_loading_callback", LoadingStateCallback, fn)
    def on_popup(self, fn):             self._set_cb("popup", "cefwrapper_set_popup_callback", PopupCallback, fn)
    def on_title(self, fn):             self._set_cb("title", "cefwrapper_set_title_callback", TitleCallback, fn)
    def on_address(self, fn):           self._set_cb("address", "cefwrapper_set_address_callback", AddressCallback, fn)
    def on_key(self, fn):               self._set_cb("key", "cefwrapper_set_key_callback", KeyEventCallback, fn)
    def on_context_menu(self, fn):      self._set_cb("context_menu", "cefwrapper_set_context_menu_callback", ContextMenuCallback, fn)
    def on_download_start(self, fn):    self._set_cb("dl_start", "cefwrapper_set_download_start_callback", DownloadStartCallback, fn)
    def on_download_progress(self, fn): self._set_cb("dl_progress", "cefwrapper_set_download_progress_callback", DownloadProgressCallback, fn)

    def create_view(self, parent_hwnd: int, url="https://www.google.com", x=0, y=0, width=800, height=600):
        view = CEFBrowserView(self.lib, parent_hwnd)
        return view if view.create(url=url, x=x, y=y, width=width, height=height) else None
