"""
testCEF.py - Demo minimalista en wxPython usando cef_bindings.py y app_config.py.

Usa la carpeta `<base_dir>/<APP_NAME>/` para `app_config.json` y módulos
opcionales como `context_menu.py` y `navbar.py` (separada de `userdata/`).
"""
import ctypes
import os
from pathlib import Path
import queue
import subprocess
import sys
import traceback
import wx

APP_NAME = "cefsimple"

_HERE = Path(__file__).resolve().parent
for _cand in (_HERE, _HERE.parent, _HERE.parent.parent):
    _s = str(_cand)
    if _s not in sys.path:
        sys.path.insert(0, _s)

import app_config
import cef_bindings

_custom_menu = None
_navbar_mod = None
host = cef_bindings.CEFHost()
ui_queue = queue.SimpleQueue()
frames_by_hwnd = {}

EVENTFLAG_SHIFT_DOWN = 1 << 1
EVENTFLAG_CONTROL_DOWN = 1 << 2
EVENTFLAG_ALT_DOWN = 1 << 3
VK_LEFT = 0x25
VK_RIGHT = 0x27
VK_F5 = 0x74
VK_F11 = 0x7A


def _apply_windows_dark_chrome(hwnd: int, fullscreen: bool = False):
    """Aplica barra de título, borde y esquinas oscuras en Windows 10/11 (DWM)."""
    if os.name != "nt" or not hwnd:
        return
    try:
        dwmapi = ctypes.WinDLL("dwmapi")
    except OSError:
        return
    dark = ctypes.c_int(1)
    caption = ctypes.c_uint32(0x001F1613)   # #13161f (COLORREF BBGGRR)
    text_col = ctypes.c_uint32(0x00F3EDE6)  # #e6edf3
    border = ctypes.c_uint32(0xFFFFFFFE if fullscreen else 0x003D2B26)  # none / #262b3d
    corner = ctypes.c_int(1 if fullscreen else 2)  # DWMWCP_DONOTROUND / DWMWCP_ROUND
    for attr, val in (
        (20, dark),      # DWMWA_USE_IMMERSIVE_DARK_MODE
        (35, caption),   # DWMWA_CAPTION_COLOR
        (36, text_col),  # DWMWA_TEXT_COLOR
        (34, border),    # DWMWA_BORDER_COLOR
        (33, corner),    # DWMWA_WINDOW_CORNER_PREFERENCE
    ):
        try:
            dwmapi.DwmSetWindowAttribute(
                ctypes.c_void_p(hwnd),
                ctypes.c_uint(attr),
                ctypes.byref(val),
                ctypes.sizeof(val),
            )
        except Exception:
            pass


def _bgra_to_wx_icon(width: int, height: int, bgra: bytes):
    """Convierte el buffer BGRA de CEF (on_favicon) a un wx.Icon."""
    if width <= 0 or height <= 0 or len(bgra) < width * height * 4:
        return None
    try:
        n = width * height
        rgb = bytearray(n * 3)
        alpha = bytearray(n)
        for i in range(n):
            j = i * 4
            k = i * 3
            rgb[k] = bgra[j + 2]      # R
            rgb[k + 1] = bgra[j + 1]  # G
            rgb[k + 2] = bgra[j]      # B
            alpha[i] = bgra[j + 3]    # A
        img = wx.Image(width, height, bytes(rgb), bytes(alpha))
        bmp = wx.Bitmap(img)
        icon = wx.Icon()
        icon.CopyFromBitmap(bmp)
        return icon if icon.IsOk() else None
    except Exception:
        return None


def _load_ico(path: Path):
    if path.is_file():
        icon = wx.Icon(str(path), wx.BITMAP_TYPE_ICO)
        if icon.IsOk():
            return icon
    return None


class WxCEFFrame(wx.Frame):
    def __init__(self, cfg: dict, url: str = None):
        super().__init__(
            None,
            title=cfg.get("window_title", "CEF Simple (wxPython)"),
            size=(int(cfg.get("width", 1024)), int(cfg.get("height", 768))),
        )
        self.cfg = cfg
        self.SetBackgroundColour(wx.Colour(0x0D, 0x0F, 0x17))

        assets_dir = Path(cfg["_app_dir"]) / "assets"
        self._logo_icon = _load_ico(assets_dir / "logo.ico")
        self._blank_icon = _load_ico(assets_dir / "blank_page.ico") or self._logo_icon

        start_url = url or cfg.get("start_url_resolved", "https://www.google.com")
        self.current_url = start_url
        self.view = None
        self.navbar = None
        self._dl_popup = None

        self._apply_default_icon(start_url)
        _apply_windows_dark_chrome(int(self.GetHandle()), fullscreen=False)

        sizer = wx.BoxSizer(wx.VERTICAL)
        if cfg.get("features", {}).get("navbar", False) and _navbar_mod is not None:
            self.navbar = _navbar_mod.NavBar(
                self,
                initial_url=app_config.format_display_url(start_url, cfg),
                on_back=lambda: self.view and self.view.back(),
                on_forward=lambda: self.view and self.view.forward(),
                on_reload=lambda: self.view and self.view.reload(),
                on_stop=lambda: self.view and self.view.stop(),
                on_navigate=lambda u: self.view and self.view.load_url(u),
                on_menu=self._open_app_menu,
                on_downloads=self._toggle_downloads_overlay,
                on_history_menu=self._open_history_menu,
                url_resolver=lambda raw: app_config.resolve_navigation_url(raw, cfg),
                url_formatter=lambda u: app_config.format_display_url(u, cfg),
            )
            sizer.Add(self.navbar, 0, wx.EXPAND)

        self.panel = wx.Panel(self)
        self.panel.SetBackgroundColour(wx.Colour(0x0D, 0x0F, 0x17))
        sizer.Add(self.panel, 1, wx.EXPAND)
        self.SetSizer(sizer)
        self.Show()

        w, h = self.panel.GetClientSize()
        self.hwnd = int(self.panel.GetHandle())
        self.last_size = (max(1, w), max(1, h))
        frames_by_hwnd[self.hwnd] = self
        self.view = host.create_view(self.hwnd, start_url, 0, 0, self.last_size[0], self.last_size[1])

        self.panel.Bind(wx.EVT_SIZE, self._on_size)
        self.Bind(wx.EVT_SET_FOCUS, self._on_focus)
        self.Bind(wx.EVT_CLOSE, self._on_close)

    def _apply_default_icon(self, url: str):
        scheme = self.cfg.get("app_scheme", "cefsimple")
        icon = self._logo_icon if (url or "").lower().startswith(f"{scheme}://") else self._blank_icon
        if icon is not None:
            self.SetIcon(icon)

    def _set_fullscreen(self, enable: bool):
        if self.navbar:
            self.navbar.Show(not enable)
            self.Layout()
        _apply_windows_dark_chrome(int(self.GetHandle()), fullscreen=enable)
        self.ShowFullScreen(enable)

    def _on_size(self, event):
        w, h = self.panel.GetClientSize()
        if self.view and w > 0 and h > 0 and (w, h) != self.last_size:
            self.last_size = (w, h)
            self.view.resize(w, h)
        event.Skip()

    def _on_focus(self, event):
        if self.view:
            self.view.set_focus(True)
        event.Skip()

    def _open_internal(self, page: str):
        target = app_config.resolve_navigation_url(f"{self.cfg.get('app_scheme', 'cefsimple')}://{page}", self.cfg)
        if target and self.view:
            self.view.load_url(target)

    def _open_history(self):
        self._open_internal("history")

    def _resolve_anchor(self, anchor):
        if isinstance(anchor, tuple) and len(anchor) == 2:
            return anchor
        if hasattr(anchor, "GetPosition") and hasattr(anchor, "GetSize"):
            pos = anchor.GetPosition()
            return (pos.x, pos.y + anchor.GetSize().height)
        return (8, 42)

    def _open_history_menu(self, direction: str, anchor):
        if not self.view:
            return
        entries = self.view.get_navigation_entries()
        cur_idx = next((e["index"] for e in entries if e.get("current")), -1)
        if cur_idx < 0:
            return
        branch = [e for e in entries if (e["index"] < cur_idx if direction == "back" else e["index"] > cur_idx)]
        if direction == "back":
            branch.reverse()
        if not branch:
            return
        menu = wx.Menu()
        for entry in branch[:12]:
            label = (entry.get("title") or app_config.format_display_url(entry.get("url", ""), self.cfg) or "Sin título").strip()
            delta = entry["index"] - cur_idx
            it = menu.Append(wx.ID_ANY, label[:40])
            self.Bind(wx.EVT_MENU, lambda _e, d=delta: self.view and self.view.go_to_offset(d), it)
        menu.AppendSeparator()
        it_all = menu.Append(wx.ID_ANY, "Mostrar todo el historial\tCtrl+H")
        self.Bind(wx.EVT_MENU, lambda _e: self._open_history(), it_all)
        self.navbar.PopupMenu(menu, self._resolve_anchor(anchor))
        menu.Destroy()

    def _open_app_menu(self, anchor):
        menu = wx.Menu()
        def _add(label, fn):
            it = menu.Append(wx.ID_ANY, label)
            self.Bind(wx.EVT_MENU, lambda _e: fn(), it)
        _add("Nueva ventana\tCtrl+N", lambda: WxCEFFrame(self.cfg, url=self.cfg.get("start_url_resolved", "https://www.google.com")))
        _add("Historial\tCtrl+H", lambda: self._open_internal("history"))
        _add("Descargas\tCtrl+J", lambda: self._open_internal("downloads"))
        _add("Configuración", lambda: self._open_internal("settings"))
        menu.AppendSeparator()
        _add("Recargar sin caché\tCtrl+Shift+R", lambda: self.view and self.view.reload(bypass_cache=True))
        _add("Pantalla completa\tF11", lambda: self._set_fullscreen(not self.IsFullScreen()))
        menu.AppendSeparator()
        _add("Imprimir...\tCtrl+P", lambda: self.view and self.view.print_page())
        _add("Ver código fuente\tCtrl+U", lambda: self.view and self.view.view_source())
        menu.AppendSeparator()
        _add("Abrir carpeta de config", lambda: os.startfile(self.cfg["_app_dir"]) if self.cfg.get("_app_dir") else None)
        _add("Salir", self.Close)
        self.navbar.PopupMenu(menu, self._resolve_anchor(anchor))
        menu.Destroy()

    def _on_key_shortcut(self, vk: int, mods: int):
        ctrl = bool(mods & EVENTFLAG_CONTROL_DOWN)
        shift = bool(mods & EVENTFLAG_SHIFT_DOWN)
        alt = bool(mods & EVENTFLAG_ALT_DOWN)
        if ctrl and vk == ord("L") and self.navbar:
            self.navbar.focus_url()
        elif ctrl and vk == ord("H"):
            self._open_internal("history")
        elif ctrl and vk == ord("J"):
            self._open_internal("downloads")
        elif ctrl and vk == ord("N"):
            WxCEFFrame(self.cfg, url=self.cfg.get("start_url_resolved", "https://www.google.com"))
        elif (ctrl and vk == ord("R")) or vk == VK_F5:
            if self.view:
                self.view.reload(bypass_cache=shift)
        elif vk == VK_F11:
            self._set_fullscreen(not self.IsFullScreen())
        elif alt and vk == VK_LEFT and self.view:
            self.view.back()
        elif alt and vk == VK_RIGHT and self.view:
            self.view.forward()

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
        if ext in web_exts and self.view:
            self.view.load_url(p.as_uri())
        elif ext in unsafe_exts:
            subprocess.Popen(["explorer", f"/select,{os.path.normpath(str(p))}"])
        else:
            os.startfile(str(p))

    def _ensure_downloads_popup(self):
        if self._dl_popup is None and _navbar_mod is not None and hasattr(_navbar_mod, "DownloadsPopup"):
            self._dl_popup = _navbar_mod.DownloadsPopup(
                parent=self,
                on_open_all=lambda: self._open_internal("downloads"),
                on_cancel=host.cancel_download,
                on_open_folder=self._open_download_folder,
                on_open_file=self._open_download_file,
            )
        return self._dl_popup

    def _show_downloads_overlay(self, anchor=None, activate: bool = True):
        popup = self._ensure_downloads_popup()
        if popup is None or not self.navbar:
            self._open_internal("downloads")
            return
        pos = self._resolve_anchor(anchor) if anchor is not None else self.navbar._anchor_pos("downloads")
        popup.update_items(app_config.load_chromium_downloads(self.cfg, limit=4))
        popup.show_anchored(self.navbar, pos, activate=activate)

    def _toggle_downloads_overlay(self, anchor):
        if self._dl_popup is not None and self._dl_popup.IsShown():
            self._dl_popup.Hide()
            return
        self._show_downloads_overlay(anchor, activate=True)

    def sync_downloads_ui(self, just_started: bool = False, just_completed: bool = False):
        has_active, avg_pct, _ = app_config.get_downloads_summary()
        if self.navbar:
            self.navbar.set_download_state(has_active, avg_pct, done_badge=(just_completed and not has_active))
        if just_started:
            self._show_downloads_overlay(activate=False)
        elif self._dl_popup is not None and self._dl_popup.IsShown():
            self._dl_popup.update_items(app_config.load_chromium_downloads(self.cfg, limit=4))

    def _on_close(self, event):
        if self._dl_popup is not None:
            self._dl_popup.Destroy()
            self._dl_popup = None
        if self.view:
            self.view.destroy()
            self.view = None
        frames_by_hwnd.pop(self.hwnd, None)
        event.Skip()


def main():
    global _custom_menu, _navbar_mod
    if not host.lib:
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

    host.register_scheme(
        cfg["app_scheme"],
        app_config.create_app_scheme_handler(
            cfg,
            on_cancel_download=host.cancel_download,
            on_download_dir_change=host.set_download_dir,
            on_navigate=lambda u: ui_queue.put(("navigate_active", u)),
        ),
    )

    cef_args = [""] if cfg.get("hardware_acceleration", True) else ["", "--disable-gpu", "--disable-gpu-compositing"]
    app = wx.App(False)
    if not host.initialize(cfg["cache_dir_resolved"], locale=cfg.get("locale", "es-419"), args=cef_args):
        print("Failed to initialize CEF.", flush=True)
        return 1

    if cfg["download_dir_resolved"]:
        os.makedirs(cfg["download_dir_resolved"], exist_ok=True)
        host.set_download_dir(cfg["download_dir_resolved"])

    def open_popup(url: str):
        if url:
            print(f"[CEF] Abriendo popup en nueva ventana wxPython: {url}", flush=True)
            WxCEFFrame(cfg, url=url)

    host.on_title(lambda bid, title_ptr: ui_queue.put(("title", int(bid), cef_bindings.decode_cstr(title_ptr))))
    host.on_address(lambda bid, url_ptr: ui_queue.put(("address", int(bid), cef_bindings.decode_cstr(url_ptr))))
    host.on_loading(lambda bid, loading: ui_queue.put(("loading", int(bid), bool(loading))))
    host.on_key(lambda bid, vk, mods: ui_queue.put(("key", int(bid), int(vk), int(mods))))
    host.on_favicon(
        lambda bid, buf, w, h: ui_queue.put(
            ("favicon", int(bid), int(w), int(h), ctypes.string_at(buf, int(w) * int(h) * 4) if buf and int(w) > 0 and int(h) > 0 else b"")
        )
    )
    if features.get("popups", True):
        host.on_popup(lambda _bid, url_ptr: ui_queue.put(("popup", cef_bindings.decode_cstr(url_ptr))))
    if features.get("fullscreen", True):
        host.on_fullscreen(lambda bid, fs: ui_queue.put(("fullscreen", int(bid), bool(fs))))
    if features.get("downloads_log", True):
        host.on_download_start(
            lambda _bid, dl_id, url_ptr, name_ptr, total: ui_queue.put(
                ("download", int(dl_id), cef_bindings.decode_cstr(url_ptr), cef_bindings.decode_cstr(name_ptr), int(total))
            )
        )
        host.on_download_progress(
            lambda _bid, dl_id, path_ptr, recv, total, pct, in_prog, comp, canc: ui_queue.put(
                ("download_progress", int(dl_id), cef_bindings.decode_cstr(path_ptr), int(recv), int(total), int(pct), bool(in_prog), bool(comp), bool(canc))
            )
        )
    if features.get("custom_context_menu", False) and _custom_menu is not None:
        host.on_context_menu(
            lambda bid, x, y, link, src, sel, ed, back, fwd: ui_queue.put((
                "context_menu",
                int(bid),
                {
                    "x": int(x),
                    "y": int(y),
                    "link_url": cef_bindings.decode_cstr(link),
                    "src_url": cef_bindings.decode_cstr(src),
                    "selection_text": cef_bindings.decode_cstr(sel),
                    "is_editable": bool(ed),
                    "can_go_back": bool(back),
                    "can_go_forward": bool(fwd),
                },
            ))
        )

    main_frame = WxCEFFrame(cfg)

    def on_timer(_evt):
        while True:
            try:
                ev = ui_queue.get_nowait()
            except queue.Empty:
                break
            kind = ev[0]
            try:
                if kind == "popup":
                    open_popup(ev[1])
                elif kind == "title":
                    fr = frames_by_hwnd.get(ev[1])
                    if fr and ev[2]:
                        fr.SetTitle(ev[2])
                elif kind == "address":
                    fr = frames_by_hwnd.get(ev[1])
                    if fr and ev[2] is not None:
                        fr.current_url = ev[2]
                        fr._apply_default_icon(ev[2])
                        if fr.navbar:
                            fr.navbar.set_url(app_config.format_display_url(ev[2], cfg))
                            if fr.view:
                                fr.navbar.set_nav_state(fr.view.can_go_back(), fr.view.can_go_forward())
                elif kind == "loading":
                    fr = frames_by_hwnd.get(ev[1])
                    if fr and fr.navbar:
                        fr.navbar.set_loading(ev[2])
                        if fr.view:
                            fr.navbar.set_nav_state(fr.view.can_go_back(), fr.view.can_go_forward())
                elif kind == "favicon":
                    fr = frames_by_hwnd.get(ev[1])
                    if fr and ev[4]:
                        icon = _bgra_to_wx_icon(ev[2], ev[3], ev[4])
                        if icon is not None:
                            fr.SetIcon(icon)
                elif kind == "key":
                    fr = frames_by_hwnd.get(ev[1])
                    if fr:
                        fr._on_key_shortcut(ev[2], ev[3])
                elif kind == "fullscreen":
                    fr = frames_by_hwnd.get(ev[1])
                    if fr:
                        fr._set_fullscreen(ev[2])
                elif kind == "context_menu" and _custom_menu is not None:
                    fr = frames_by_hwnd.get(ev[1])
                    if fr:
                        _custom_menu.show_context_menu(fr, ev[2], open_popup)
                elif kind == "download":
                    app_config.track_download_start(ev[1], ev[2], ev[3], ev[4])
                    print(f"[CEF] Descarga iniciada #{ev[1]}: {ev[3]} ({ev[4]} bytes)", flush=True)
                    for fr in frames_by_hwnd.values():
                        fr.sync_downloads_ui(just_started=True)
                elif kind == "download_progress":
                    app_config.track_download_progress(ev[1], ev[2], ev[3], ev[4], ev[5], ev[6], ev[7], ev[8])
                    for fr in frames_by_hwnd.values():
                        fr.sync_downloads_ui(just_completed=bool(ev[7]))
                elif kind == "navigate_active":
                    for fr in frames_by_hwnd.values():
                        if fr.view:
                            fr.view.load_url(ev[1])
                            break
            except Exception:
                traceback.print_exc()
        host.pump()

    timer = wx.Timer(main_frame)
    main_frame.Bind(wx.EVT_TIMER, on_timer, timer)
    timer.Start(16)

    app.MainLoop()
    timer.Stop()
    host.shutdown()
    return 0


if __name__ == "__main__":
    sys.exit(main())
