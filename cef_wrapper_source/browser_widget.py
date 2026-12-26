"""
Browser Widget - Adaptador opcional PySide6 sobre cef_bindings.py (universal).
"""
import ctypes
import os
import queue
import time
from PySide6.QtCore import Signal, QTimer, Qt
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import QWidget, QVBoxLayout, QSizePolicy

import cef_bindings as _bindings

# Re-exports para compatibilidad con hosts existentes
current_dir = _bindings.current_dir
cef = _bindings.cef
USER_DATA_FOLDER = None
CEF_INITIALIZED = False

_browser_instances = {}
_event_queue = queue.SimpleQueue()
_drain_timer = None


def set_user_data_folder(folder_path):
    """Establece el user data folder (compatibilidad)."""
    global USER_DATA_FOLDER
    USER_DATA_FOLDER = folder_path


def get_version() -> str:
    """Devuelve la versión real de CEF y Chromium reportada por cef_wrapper.dll."""
    if cef and hasattr(cef, "cefwrapper_get_version"):
        return _bindings.decode_cstr(cef.cefwrapper_get_version())
    return ""


def _enqueue(browser_id, kind, *args):
    _event_queue.put((int(browser_id), kind, args))


def _on_favicon_received(browser_id, data_ptr, width, height):
    if not data_ptr or width <= 0 or height <= 0:
        return
    try:
        buf = bytes(ctypes.string_at(data_ptr, int(width) * int(height) * 4))
        _enqueue(browser_id, "favicon", buf, int(width), int(height))
    except Exception:
        pass


def _on_loading_state_change(browser_id, is_loading):
    _enqueue(browser_id, "loading", bool(is_loading))


def _on_title_change(browser_id, title_ptr):
    _enqueue(browser_id, "title", _bindings.decode_cstr(title_ptr))


def _on_address_change(browser_id, url_ptr):
    _enqueue(browser_id, "address", _bindings.decode_cstr(url_ptr))


def _on_popup_request(browser_id, url_ptr):
    url = _bindings.decode_cstr(url_ptr)
    if url:
        _enqueue(browser_id, "popup", url)


def _on_key_event(browser_id, vk_code, modifiers):
    _enqueue(browser_id, "key", int(vk_code), int(modifiers))


def _on_fullscreen_change(browser_id, is_fullscreen):
    _enqueue(browser_id, "fullscreen", bool(is_fullscreen))


def _on_context_menu(browser_id, x, y, link_url, src_url, selection_text, is_editable, can_go_back, can_go_forward):
    _enqueue(browser_id, "context_menu", {
        "x": int(x),
        "y": int(y),
        "link_url": _bindings.decode_cstr(link_url),
        "src_url": _bindings.decode_cstr(src_url),
        "selection_text": _bindings.decode_cstr(selection_text),
        "is_editable": bool(is_editable),
        "can_go_back": bool(can_go_back),
        "can_go_forward": bool(can_go_forward),
    })


def _on_download_start(browser_id, download_id, url_ptr, suggested_name_ptr, total_bytes):
    _enqueue(browser_id, "download_started", {
        "download_id": int(download_id),
        "url": _bindings.decode_cstr(url_ptr),
        "suggested_name": _bindings.decode_cstr(suggested_name_ptr),
        "total_bytes": int(total_bytes),
    })


def _on_download_progress(browser_id, download_id, full_path_ptr, received_bytes, total_bytes,
                          percent, is_in_progress, is_complete, is_canceled):
    _enqueue(browser_id, "download_progress", {
        "download_id": int(download_id),
        "full_path": _bindings.decode_cstr(full_path_ptr),
        "received_bytes": int(received_bytes),
        "total_bytes": int(total_bytes),
        "percent": int(percent),
        "is_in_progress": bool(is_in_progress),
        "is_complete": bool(is_complete),
        "is_canceled": bool(is_canceled),
    })


# Referencias globales (evita GC de trampolines ctypes)
_favicon_cb = _bindings.FaviconCallback(_on_favicon_received)
_loading_cb = _bindings.LoadingStateCallback(_on_loading_state_change)
_title_cb = _bindings.TitleCallback(_on_title_change)
_address_cb = _bindings.AddressCallback(_on_address_change)
_popup_cb = _bindings.PopupCallback(_on_popup_request)
_key_cb = _bindings.KeyEventCallback(_on_key_event)
_fullscreen_cb = _bindings.FullscreenCallback(_on_fullscreen_change)
_context_menu_cb = _bindings.ContextMenuCallback(_on_context_menu)
_download_start_cb = _bindings.DownloadStartCallback(_on_download_start)
_download_progress_cb = _bindings.DownloadProgressCallback(_on_download_progress)


_scheme_refs = {}


def drain_events():
    """Despacha todos los eventos CEF encolados de forma segura en el hilo GUI de Qt."""
    while True:
        try:
            browser_id, kind, args = _event_queue.get_nowait()
        except queue.Empty:
            break
        widget = _browser_instances.get(browser_id)
        if widget is None or widget._closed:
            continue
        try:
            if kind == "loading":
                widget._handle_loading_callback(args[0])
            elif kind == "title":
                widget._on_title_main_thread(args[0])
            elif kind == "address":
                widget._on_address_main_thread(args[0])
            elif kind == "favicon":
                widget._on_favicon_main_thread(args[0], args[1], args[2])
            elif kind == "popup":
                widget._on_popup_main_thread(args[0])
            elif kind == "key":
                widget._on_key_main_thread(args[0], args[1])
            elif kind == "fullscreen":
                widget.handle_fullscreen_change(args[0])
            elif kind == "context_menu":
                widget._on_context_menu_main_thread(args[0])
            elif kind == "download_started":
                widget.download_started.emit(args[0])
            elif kind == "download_progress":
                widget.download_updated.emit(args[0])
        except RuntimeError:
            _browser_instances.pop(browser_id, None)
        except Exception as e:
            print(f"[CEF] Error dispatching event '{kind}': {e}", flush=True)


def pump():
    """Bombea el loop de CEF y vacía la cola de eventos hacia los widgets Qt."""
    if cef and CEF_INITIALIZED:
        cef.cefwrapper_do_message_loop_work()
    drain_events()


def _ensure_drain_timer():
    """Asegura un QTimer de drenado para hosts que llaman directo a cefwrapper_do_message_loop_work."""
    global _drain_timer
    if _drain_timer is None:
        _drain_timer = QTimer()
        _drain_timer.setInterval(16)
        _drain_timer.timeout.connect(drain_events)
        _drain_timer.start()


def register_scheme(scheme_name: str, handler, cors_origins: str = "") -> bool:
    """Registra un esquema propio antes de cefwrapper_initialize."""
    if not cef or not hasattr(cef, "cefwrapper_register_scheme"):
        return False
    host = _bindings.CEFHost(cef)
    ok = host.register_scheme(scheme_name, handler, cors_origins=cors_origins)
    if ok:
        _scheme_refs[scheme_name.strip().lower()] = host
    return ok


def set_scheme_cors(scheme_name: str, allowed_origins: str = ""):
    """Configura orígenes CORS permitidos para un esquema propio (`""`, `"*"` o lista CSV)."""
    if cef and hasattr(cef, "cefwrapper_set_scheme_cors"):
        _bindings.CEFHost(cef).set_scheme_cors(scheme_name, allowed_origins)


def register_global_callbacks(enable_custom_context_menu=False):
    """Registra los callbacks globales en cef_wrapper.dll (idempotente)."""
    if not cef:
        return
    pairs = [
        ("cefwrapper_set_favicon_callback", _favicon_cb),
        ("cefwrapper_set_loading_callback", _loading_cb),
        ("cefwrapper_set_title_callback", _title_cb),
        ("cefwrapper_set_address_callback", _address_cb),
        ("cefwrapper_set_popup_callback", _popup_cb),
        ("cefwrapper_set_key_callback", _key_cb),
        ("cefwrapper_set_fullscreen_callback", _fullscreen_cb),
        ("cefwrapper_set_download_start_callback", _download_start_cb),
        ("cefwrapper_set_download_progress_callback", _download_progress_cb),
    ]
    if enable_custom_context_menu:
        pairs.append(("cefwrapper_set_context_menu_callback", _context_menu_cb))
    for setter_name, cb in pairs:
        setter = getattr(cef, setter_name, None)
        if setter is not None:
            setter(cb)
    _ensure_drain_timer()


def unregister_global_callbacks():
    """Limpia los callbacks globales y detiene el drenador antes de cefwrapper_shutdown()."""
    global _drain_timer
    if _drain_timer is not None:
        _drain_timer.stop()
        _drain_timer = None
    _browser_instances.clear()
    while True:
        try:
            _event_queue.get_nowait()
        except queue.Empty:
            break
    if not cef:
        return
    for setter_name in (
        "cefwrapper_set_favicon_callback",
        "cefwrapper_set_loading_callback",
        "cefwrapper_set_title_callback",
        "cefwrapper_set_address_callback",
        "cefwrapper_set_popup_callback",
        "cefwrapper_set_key_callback",
        "cefwrapper_set_fullscreen_callback",
        "cefwrapper_set_context_menu_callback",
        "cefwrapper_set_download_start_callback",
        "cefwrapper_set_download_progress_callback",
    ):
        setter = getattr(cef, setter_name, None)
        if setter is not None:
            setter(None)


def set_custom_context_menu_enabled(enabled: bool):
    """Activa o desactiva el menú contextual custom en tiempo de ejecución."""
    if not cef:
        return
    setter = getattr(cef, "cefwrapper_set_context_menu_callback", None)
    if setter is not None:
        setter(_context_menu_cb if enabled else None)


class BrowserWidget(QWidget):
    """Widget PySide6 que envuelve un CEFBrowserView nativo."""

    # Señales públicas
    title_changed = Signal(str)
    url_changed = Signal(str)
    load_progress = Signal(int)
    load_started = Signal()
    load_finished = Signal(bool)
    fullscreenRequested = Signal(bool)
    fullscreen_changed = Signal(bool)
    favicon_changed = Signal(QPixmap)
    popup_requested = Signal(str)
    key_shortcut = Signal(int, int)
    context_menu_requested = Signal(dict)
    download_started = Signal(dict)
    download_updated = Signal(dict)

    def __init__(self, initial_url="https://www.google.com", parent=None, bridge=None, tab_id=None):
        super().__init__(parent)
        self.initial_url = initial_url
        self.browser_initialized = False
        self._init_in_progress = False
        self._closed = False
        self._parent_win_id = 0
        self._view = None
        self._is_loading = False
        self._nav_start_time = 0.0
        self._last_emitted_title = ""
        self._last_emitted_url = ""

        self.resize_timer = QTimer(self)
        self.resize_timer.setSingleShot(True)
        self.resize_timer.timeout.connect(self._resize_browser)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self.cef_container = QWidget(self)
        self.cef_container.setAttribute(Qt.WA_NativeWindow, True)
        self.cef_container.setStyleSheet("background: #0d0f17;")
        self.cef_container.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        layout.addWidget(self.cef_container)

    def showEvent(self, event):
        super().showEvent(event)
        if not self.browser_initialized and not self._init_in_progress and not self._closed and cef:
            self._init_in_progress = True
            QTimer.singleShot(0, self._init_cef_browser)

    def _init_cef_browser(self):
        global CEF_INITIALIZED

        if self.browser_initialized or self._closed or not cef:
            self._init_in_progress = False
            return

        self._init_in_progress = True
        try:
            if not CEF_INITIALIZED:
                cache_path = USER_DATA_FOLDER or os.path.join(current_dir, "userdata")
                os.makedirs(cache_path, exist_ok=True)
                app_args = [""]
                argc = len(app_args)
                argv = (ctypes.c_wchar_p * (argc + 1))()
                argv[0] = ""
                argv[argc] = None
                if cef.cefwrapper_initialize(cache_path, "es-419", argc, argv):
                    print("[CEF] Initialized successfully")
                    CEF_INITIALIZED = True
                    register_global_callbacks()
                else:
                    print("[CEF] Failed to initialize")
                    return

            win_id_parent = int(self.cef_container.winId())
            self._parent_win_id = win_id_parent
            _browser_instances[win_id_parent] = self
            self.destroyed.connect(lambda _obj=None, wid=win_id_parent: _browser_instances.pop(wid, None))

            w = max(1, self.cef_container.width())
            h = max(1, self.cef_container.height())
            view = _bindings.CEFBrowserView(cef, win_id_parent)
            if not view.create(self.initial_url, 0, 0, w, h):
                _browser_instances.pop(win_id_parent, None)
                print("[CEF] cefwrapper_create_browser_ex returned 0")
                return

            self._view = view
            self.browser_initialized = True
            self.resize_timer.start(50)

            self._nav_start_time = time.time()
            self.url_changed.emit(self.initial_url)
        except Exception as e:
            print(f"[CEF] Error creating browser: {e}")
        finally:
            self._init_in_progress = False

    def _handle_loading_callback(self, is_loading):
        is_loading = bool(is_loading)
        if is_loading:
            if not self._is_loading:
                self._is_loading = True
                self._nav_start_time = time.time()
                self.load_started.emit()
        else:
            if self._is_loading:
                self._is_loading = False
                self.load_finished.emit(True)
            # Re-sincronizar título real al terminar carga (evita quedar desincronizado tras reload)
            if self._view and not self._closed:
                real_title = self._view.get_title()
                if real_title and real_title != self._last_emitted_title:
                    self._last_emitted_title = real_title
                    self.title_changed.emit(real_title)

    def _on_title_main_thread(self, title: str):
        if title and title != self._last_emitted_title:
            self._last_emitted_title = title
            self.title_changed.emit(title)

    def _on_address_main_thread(self, url: str):
        if url and url != "about:blank" and url != self._last_emitted_url:
            self._last_emitted_url = url
            self.url_changed.emit(url)

    def _on_popup_main_thread(self, url: str):
        self.popup_requested.emit(url)

    def _on_key_main_thread(self, vk_code: int, modifiers: int):
        self.key_shortcut.emit(vk_code, modifiers)

    def _on_context_menu_main_thread(self, info: dict):
        self.context_menu_requested.emit(info)

    def _on_favicon_main_thread(self, buffer: bytes, width: int, height: int):
        try:
            img = QImage(buffer, width, height, QImage.Format_ARGB32_Premultiplied).copy()
            self.favicon_changed.emit(QPixmap.fromImage(img))
        except Exception as e:
            print(f"[CEF] Error rendering favicon: {e}")

    def _resize_browser(self):
        if self._view and not self._closed and self.cef_container is not None:
            w = max(1, self.cef_container.width())
            h = max(1, self.cef_container.height())
            self._view.resize(w, h)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self.browser_initialized and not self._closed:
            self.resize_timer.start(10)

    def handle_fullscreen_change(self, is_fullscreen):
        self.fullscreenRequested.emit(bool(is_fullscreen))
        self.fullscreen_changed.emit(bool(is_fullscreen))

    def set_focus(self, focused=True):
        if self._view and not self._closed:
            self._view.set_focus(bool(focused))

    def load_url(self, url):
        if "://" not in url and not url.startswith(('about:', 'view-source:', 'data:')):
            url = 'https://' + url
        self.initial_url = url
        if self._view and not self._closed:
            self._nav_start_time = time.time()
            self._view.load_url(url)
            self.url_changed.emit(url)
        elif not self._init_in_progress and not self._closed:
            self._init_cef_browser()

    def reload(self, bypass_cache=False):
        if self._view and not self._closed:
            self._nav_start_time = time.time()
            self._view.reload(bypass_cache=bypass_cache)

    def stop(self):           self._view and not self._closed and self._view.stop()
    def back(self):           self._view and not self._closed and self._view.back()
    def forward(self):        self._view and not self._closed and self._view.forward()
    def can_go_back(self):    return bool(self._view and not self._closed and self._view.can_go_back())
    def can_go_forward(self): return bool(self._view and not self._closed and self._view.can_go_forward())
    def get_navigation_entries(self):
        return self._view.get_navigation_entries() if (self._view and not self._closed) else []
    def go_to_offset(self, delta: int):
        if self._view and not self._closed:
            self._view.go_to_offset(delta)
    def undo(self):        self._view and not self._closed and self._view.undo()
    def redo(self):        self._view and not self._closed and self._view.redo()
    def cut(self):         self._view and not self._closed and self._view.cut()
    def copy(self):        self._view and not self._closed and self._view.copy()
    def paste(self):       self._view and not self._closed and self._view.paste()
    def delete(self):      self._view and not self._closed and self._view.delete()
    def select_all(self):  self._view and not self._closed and self._view.select_all()
    def view_source(self): self._view and not self._closed and self._view.view_source()
    def print_page(self):  self._view and not self._closed and self._view.print_page()

    def get_title(self):
        if self._view and not self._closed:
            t = self._view.get_title()
            if t:
                return t
        return self._last_emitted_title or "Browser"

    def get_url(self):
        if self._view and not self._closed:
            u = self._view.get_url()
            if u:
                return u
        return self._last_emitted_url or self.initial_url

    def is_browser_alive(self) -> bool:
        """Devuelve True mientras CEF todavía no haya completado OnBeforeClose para este widget."""
        if not cef or not self._parent_win_id:
            return False
        try:
            return bool(cef.cefwrapper_get_browser_hwnd(ctypes.c_uint64(self._parent_win_id)))
        except Exception:
            return False

    def close_browser(self):
        if self._closed:
            return
        self._closed = True
        self.resize_timer.stop()
        if self._parent_win_id:
            _browser_instances.pop(self._parent_win_id, None)
        if self._view:
            self._view.destroy()
            self._view = None
        if self.cef_container is not None:
            try:
                self.cef_container.hide()
                self.cef_container.setParent(None)
                self.cef_container.deleteLater()
            except RuntimeError:
                pass
            self.cef_container = None
