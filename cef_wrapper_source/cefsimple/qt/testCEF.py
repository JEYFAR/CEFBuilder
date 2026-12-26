"""
testCEF.py - Demo minimalista en PySide6 (Qt) usando browser_widget.py y app_config.py.

Usa la carpeta `<base_dir>/<APP_NAME>/` para `app_config.json` y módulos
opcionales como `context_menu.py` (separada de `userdata/`).
"""
import ctypes
import os
from pathlib import Path
import subprocess
import sys
from PySide6.QtCore import QTimer
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication, QVBoxLayout, QWidget

APP_NAME = "cefsimple"

_HERE = Path(__file__).resolve().parent
for _cand in (_HERE, _HERE.parent, _HERE.parent.parent):
    _s = str(_cand)
    if _s not in sys.path:
        sys.path.insert(0, _s)

import app_config
import browser_widget

_custom_menu = None
_navbar_mod = None
open_windows = []


def _apply_windows_dark_chrome(hwnd: int, fullscreen: bool = False):
    """Aplica barra de título y bordes oscuros en Windows 10/11 (DWM)."""
    if os.name != "nt" or not hwnd:
        return
    try:
        dwmapi = ctypes.WinDLL("dwmapi")
    except OSError:
        return
    dark = ctypes.c_int(1)
    caption = ctypes.c_uint32(0x001F1613)
    text_col = ctypes.c_uint32(0x00F3EDE6)
    border = ctypes.c_uint32(0xFFFFFFFE if fullscreen else 0x003D2B26)
    corner = ctypes.c_int(1 if fullscreen else 2)
    for attr, val in ((20, dark), (35, caption), (36, text_col), (34, border), (33, corner)):
        try:
            dwmapi.DwmSetWindowAttribute(ctypes.c_void_p(hwnd), ctypes.c_uint(attr), ctypes.byref(val), ctypes.sizeof(val))
        except Exception:
            pass


class QtCEFWindow(QWidget):
    def __init__(self, cfg: dict, url: str = None):
        super().__init__()
        self.cfg = cfg
        features = cfg.get("features", {})

        self.setObjectName("QtCEFWindow")
        self.setWindowTitle(cfg.get("window_title", "CEF Simple (Qt)"))
        self.resize(int(cfg.get("width", 1024)), int(cfg.get("height", 768)))
        self.setStyleSheet("#QtCEFWindow { background-color: #0d0f17; }")
        self._chrome_applied = False
        self._allow_close = False
        self._close_poll_timer = None
        self._close_deadline = 0.0
        self._dl_popup = None
        assets_dir = Path(cfg["_app_dir"]) / "assets"
        self._logo_icon = QIcon(str(assets_dir / "logo.ico")) if (assets_dir / "logo.ico").is_file() else QIcon()
        self._blank_icon = QIcon(str(assets_dir / "blank_page.ico")) if (assets_dir / "blank_page.ico").is_file() else self._logo_icon

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        start_url = url or cfg.get("start_url_resolved", "https://www.google.com")
        self._current_url = start_url
        self._apply_default_icon(start_url)
        self.browser = browser_widget.BrowserWidget(initial_url=start_url)

        self.navbar = None
        if features.get("navbar", False) and _navbar_mod is not None:
            self.navbar = _navbar_mod.NavBar(
                initial_url=app_config.format_display_url(start_url, cfg),
                on_back=self.browser.back,
                on_forward=self.browser.forward,
                on_reload=self.browser.reload,
                on_stop=self.browser.stop,
                on_navigate=self.browser.load_url,
                on_menu=self._open_app_menu,
                on_downloads=self._toggle_downloads_overlay,
                on_history_menu=self._open_history_menu,
                on_focus_browser=lambda: self.browser.set_focus(True),
                url_resolver=lambda raw: app_config.resolve_navigation_url(raw, cfg),
                url_formatter=lambda u: app_config.format_display_url(u, cfg),
                parent=self,
            )
            layout.addWidget(self.navbar)
            self.browser.load_started.connect(self._on_load_started)
            self.browser.load_finished.connect(self._on_load_finished)

        layout.addWidget(self.browser, 1)

        self.browser.url_changed.connect(self._on_url_changed)
        self.browser.title_changed.connect(self._on_title_changed)
        self.browser.key_shortcut.connect(self._on_key_shortcut)
        self.browser.favicon_changed.connect(lambda pix: self.setWindowIcon(QIcon(pix)))
        if features.get("popups", True):
            self.browser.popup_requested.connect(self._open_popup)
        if features.get("fullscreen", True):
            self.browser.fullscreenRequested.connect(self._on_fullscreen)
        if features.get("custom_context_menu", False) and _custom_menu is not None:
            self.browser.context_menu_requested.connect(
                lambda info: _custom_menu.show_context_menu(self.browser, info, self._open_popup)
            )
        if features.get("downloads_log", True):
            self.browser.download_started.connect(self._on_download_started)
            self.browser.download_updated.connect(self._on_download_updated)

    def _open_popup(self, url: str):
        if not url:
            return
        print(f"[CEF] Abriendo popup en nueva ventana Qt: {url}", flush=True)
        win = QtCEFWindow(self.cfg, url=url)
        open_windows.append(win)
        win.show()

    def _sync_nav_state(self):
        if self.navbar:
            self.navbar.set_nav_state(self.browser.can_go_back(), self.browser.can_go_forward())

    def _apply_default_icon(self, url: str):
        scheme = self.cfg.get("app_scheme", "cefsimple")
        icon = self._logo_icon if (url or "").lower().startswith(f"{scheme}://") else self._blank_icon
        if not icon.isNull():
            self.setWindowIcon(icon)

    def _on_url_changed(self, url: str):
        self._current_url = url
        self._apply_default_icon(url)
        if self.navbar:
            self.navbar.set_url(app_config.format_display_url(url, self.cfg))
            self._sync_nav_state()

    def _on_title_changed(self, title: str):
        self.setWindowTitle(title)

    def _on_load_started(self):
        if self.navbar:
            self.navbar.set_loading(True)
            self._sync_nav_state()

    def _on_load_finished(self, _ok: bool):
        if self.navbar:
            self.navbar.set_loading(False)
            self._sync_nav_state()

    def _on_key_shortcut(self, vk: int, mods: int):
        ctrl = bool(mods & (1 << 2))
        shift = bool(mods & (1 << 1))
        alt = bool(mods & (1 << 3))
        if ctrl and vk == ord("L") and self.navbar:
            self.navbar.focus_url()
        elif ctrl and vk == ord("H"):
            self._open_internal("history")
        elif ctrl and vk == ord("J"):
            self._open_internal("downloads")
        elif ctrl and vk == ord("N"):
            self._open_popup(self.cfg.get("start_url_resolved", "https://www.google.com"))
        elif (ctrl and vk == ord("R")) or vk == 0x74:  # F5
            self.browser.reload(bypass_cache=shift)
        elif vk == 0x7A:  # F11
            self._on_fullscreen(not self.isFullScreen())
        elif alt and vk == 0x25:  # Alt+Left
            self.browser.back()
        elif alt and vk == 0x27:  # Alt+Right
            self.browser.forward()

    def _open_internal(self, page: str):
        target = app_config.resolve_navigation_url(f"{self.cfg.get('app_scheme', 'cefsimple')}://{page}", self.cfg)
        if target:
            self.browser.load_url(target)

    def _open_history(self):
        self._open_internal("history")

    def _open_download_folder(self, full_path: str):
        if full_path and os.path.exists(full_path):
            subprocess.Popen(["explorer", f"/select,{os.path.normpath(full_path)}"])

    def _open_download_file(self, full_path: str):
        if not full_path or not os.path.exists(full_path):
            return
        p = Path(full_path).resolve()
        ext = p.suffix.lower()
        web_exts = {".pdf", ".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".html", ".htm", ".txt", ".json", ".xml", ".webm", ".mp3", ".wav", ".ogg"}
        unsafe_exts = {".exe", ".bat", ".cmd", ".ps1", ".vbs", ".vbe", ".js", ".jse", ".msi", ".msp", ".scr", ".com", ".pif", ".hta", ".lnk", ".reg", ".wsf", ".wsh", ".dll", ".cpl"}
        if ext in web_exts:
            self.browser.load_url(p.as_uri())
        elif ext in unsafe_exts:
            subprocess.Popen(["explorer", f"/select,{os.path.normpath(str(p))}"])
        else:
            os.startfile(str(p))

    def _ensure_downloads_popup(self):
        if self._dl_popup is None and _navbar_mod is not None and hasattr(_navbar_mod, "DownloadsPopup"):
            self._dl_popup = _navbar_mod.DownloadsPopup(
                parent=self,
                on_open_all=lambda: self._open_internal("downloads"),
                on_cancel=lambda did: browser_widget.cef and browser_widget.cef.cefwrapper_cancel_download(int(did)),
                on_open_folder=self._open_download_folder,
                on_open_file=self._open_download_file,
            )
        return self._dl_popup

    def _show_downloads_overlay(self, anchor_btn=None, activate: bool = True):
        popup = self._ensure_downloads_popup()
        if popup is None or not self.navbar:
            self._open_internal("downloads")
            return
        popup.update_items(app_config.load_chromium_downloads(self.cfg, limit=4))
        popup.show_anchored(anchor_btn or self.navbar.btn_downloads, activate=activate)

    def _toggle_downloads_overlay(self, anchor_btn):
        if self._dl_popup is not None and self._dl_popup.isVisible():
            self._dl_popup.hide()
            return
        self._show_downloads_overlay(anchor_btn, activate=True)

    def _sync_downloads_ui(self, just_started: bool = False, just_completed: bool = False):
        has_active, avg_pct, _ = app_config.get_downloads_summary()
        if self.navbar:
            self.navbar.set_download_state(has_active, avg_pct, done_badge=(just_completed and not has_active))
        if just_started:
            self._show_downloads_overlay(activate=False)
        elif self._dl_popup is not None and self._dl_popup.isVisible():
            self._dl_popup.update_items(app_config.load_chromium_downloads(self.cfg, limit=4))

    def _on_download_started(self, d: dict):
        app_config.track_download_start(d["download_id"], d["url"], d["suggested_name"], d["total_bytes"])
        print(f"[CEF] Descarga iniciada #{d['download_id']}: {d['suggested_name']} ({d['total_bytes']} bytes)", flush=True)
        self._sync_downloads_ui(just_started=True)

    def _on_download_updated(self, d: dict):
        app_config.track_download_progress(
            d["download_id"], d["full_path"], d["received_bytes"], d["total_bytes"],
            d["percent"], d["is_in_progress"], d["is_complete"], d["is_canceled"],
        )
        self._sync_downloads_ui(just_completed=bool(d["is_complete"]))

    def _open_history_menu(self, direction: str, anchor_btn):
        entries = self.browser.get_navigation_entries()
        cur_idx = next((e["index"] for e in entries if e.get("current")), -1)
        if cur_idx < 0:
            return
        branch = [e for e in entries if (e["index"] < cur_idx if direction == "back" else e["index"] > cur_idx)]
        if direction == "back":
            branch.reverse()
        if not branch:
            return
        from PySide6.QtWidgets import QMenu
        menu = QMenu(self)
        if _custom_menu is not None and hasattr(_custom_menu, "_build_qss"):
            menu.setStyleSheet(_custom_menu._build_qss())
        for entry in branch[:12]:
            label = (entry.get("title") or app_config.format_display_url(entry.get("url", ""), self.cfg) or "Sin título").strip()
            delta = entry["index"] - cur_idx
            menu.addAction(label[:40], lambda d=delta: self.browser.go_to_offset(d))
        menu.addSeparator()
        menu.addAction("Mostrar todo el historial\tCtrl+H", self._open_history)
        menu.exec(anchor_btn.mapToGlobal(anchor_btn.rect().bottomLeft()))

    def _open_app_menu(self, anchor_btn):
        from PySide6.QtWidgets import QMenu
        menu = QMenu(self)
        if _custom_menu is not None and hasattr(_custom_menu, "_build_qss"):
            menu.setStyleSheet(_custom_menu._build_qss())
        menu.addAction("Nueva ventana\tCtrl+N", lambda: self._open_popup(self.cfg.get("start_url_resolved", "https://www.google.com")))
        menu.addAction("Historial\tCtrl+H", lambda: self._open_internal("history"))
        menu.addAction("Descargas\tCtrl+J", lambda: self._open_internal("downloads"))
        menu.addAction("Configuración", lambda: self._open_internal("settings"))
        menu.addSeparator()
        menu.addAction("Recargar sin caché\tCtrl+Shift+R", lambda: self.browser.reload(bypass_cache=True))
        menu.addAction("Pantalla completa\tF11", lambda: self._on_fullscreen(not self.isFullScreen()))
        menu.addSeparator()
        menu.addAction("Imprimir...\tCtrl+P", self.browser.print_page)
        menu.addAction("Ver código fuente\tCtrl+U", self.browser.view_source)
        menu.addSeparator()
        menu.addAction("Abrir carpeta de config", lambda: os.startfile(self.cfg["_app_dir"]) if self.cfg.get("_app_dir") else None)
        menu.addAction("Salir", self.close)
        menu.exec(anchor_btn.mapToGlobal(anchor_btn.rect().bottomRight()))

    def showEvent(self, event):
        super().showEvent(event)
        if not self._chrome_applied:
            self._chrome_applied = True
            _apply_windows_dark_chrome(int(self.winId()), fullscreen=self.isFullScreen())

    def _on_fullscreen(self, enable: bool):
        if self.navbar:
            self.navbar.setVisible(not enable)
        self.showFullScreen() if enable else self.showNormal()
        QTimer.singleShot(0, lambda: _apply_windows_dark_chrome(int(self.winId()), fullscreen=enable))

    def _poll_cef_close(self):
        import time
        if not self.browser.is_browser_alive() or time.monotonic() >= self._close_deadline:
            if self._close_poll_timer is not None:
                self._close_poll_timer.stop()
                self._close_poll_timer = None
            self._allow_close = True
            self.close()

    def closeEvent(self, event):
        if not self._allow_close and self.browser.is_browser_alive():
            import time
            self.hide()
            self.browser.close_browser()
            self._close_deadline = time.monotonic() + 2.0
            if self._close_poll_timer is None:
                self._close_poll_timer = QTimer(self)
                self._close_poll_timer.setInterval(15)
                self._close_poll_timer.timeout.connect(self._poll_cef_close)
                self._close_poll_timer.start()
            event.ignore()
            return
        self.browser.close_browser()
        if self in open_windows:
            open_windows.remove(self)
        event.accept()
        if not open_windows:
            QApplication.quit()


def main():
    global _custom_menu, _navbar_mod
    if not browser_widget.cef:
        print("Error: cef_wrapper.dll no encontrada.", flush=True)
        return 1

    base_dir = app_config.get_base_dir(__file__)
    cfg = app_config.load_app_config(base_dir, APP_NAME)
    _custom_menu = app_config.load_optional_module(Path(cfg["_app_dir"]), "context_menu", fallback_dir=_HERE)
    _navbar_mod = app_config.load_optional_module(Path(cfg["_app_dir"]), "navbar", fallback_dir=_HERE)
    features = cfg.get("features", {})

    if os.name == "nt":
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(f"cefbuilder.{APP_NAME}")
        except Exception:
            pass

    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    browser_widget.set_user_data_folder(cfg["cache_dir_resolved"])
    os.makedirs(cfg["cache_dir_resolved"], exist_ok=True)

    browser_widget.register_scheme(
        cfg["app_scheme"],
        app_config.create_app_scheme_handler(
            cfg,
            on_cancel_download=lambda did: browser_widget.cef.cefwrapper_cancel_download(did),
            on_download_dir_change=lambda d: browser_widget.cef.cefwrapper_set_download_dir(d or ""),
            on_navigate=lambda u: QTimer.singleShot(0, lambda: open_windows[0].browser.load_url(u) if open_windows else None),
        ),
    )

    cef_args = [""] if cfg.get("hardware_acceleration", True) else ["", "--disable-gpu", "--disable-gpu-compositing"]
    argv = (ctypes.c_wchar_p * (len(cef_args) + 1))(*cef_args, None)
    if not browser_widget.cef.cefwrapper_initialize(cfg["cache_dir_resolved"], cfg.get("locale", "es-419"), len(cef_args), argv):
        print("Failed to initialize CEF.", flush=True)
        return 1

    browser_widget.CEF_INITIALIZED = True
    use_custom_menu = bool(features.get("custom_context_menu", False) and _custom_menu is not None)
    browser_widget.register_global_callbacks(enable_custom_context_menu=use_custom_menu)

    if cfg["download_dir_resolved"]:
        os.makedirs(cfg["download_dir_resolved"], exist_ok=True)
        browser_widget.cef.cefwrapper_set_download_dir(cfg["download_dir_resolved"])

    timer = QTimer()
    timer.timeout.connect(browser_widget.pump)
    timer.start(16)

    win = QtCEFWindow(cfg)
    open_windows.append(win)
    win.show()

    code = app.exec()
    timer.stop()
    browser_widget.unregister_global_callbacks()
    for w in list(open_windows):
        w.browser.close_browser()
        w.deleteLater()
    open_windows.clear()
    win.deleteLater()
    del win
    app.processEvents()
    browser_widget.cef.cefwrapper_shutdown()
    return code


if __name__ == "__main__":
    sys.exit(main())
