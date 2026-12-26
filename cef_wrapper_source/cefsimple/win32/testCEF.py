"""
testCEF.py - Demo minimalista en Win32 nativo (ctypes).

Usa la carpeta `<base_dir>/<APP_NAME>/` para `app_config.json` y módulos
opcionales como `context_menu.py` (separada de `userdata/`).
"""
import ctypes
from ctypes import wintypes
import os
from pathlib import Path
import queue
import subprocess
import sys
import traceback

# Cambia APP_NAME al nombre de tu proyecto (carpeta donde viven app_config.json y tus .py opcionales)
APP_NAME = "cefsimple"

# Permite correr tanto desde output/ como directo desde cefsimple/win32/
_HERE = Path(__file__).resolve().parent
for _cand in (_HERE, _HERE.parent, _HERE.parent.parent):
    _s = str(_cand)
    if _s not in sys.path:
        sys.path.insert(0, _s)

import app_config
import cef_bindings

_custom_menu = None
_navbar_mod = None

# --- Win32 constants ---
WS_OVERLAPPEDWINDOW = 0x00CF0000
WS_CHILD = 0x40000000
WS_CLIPCHILDREN = 0x02000000
WS_VISIBLE = 0x10000000
WS_POPUP = 0x80000000
CW_USEDEFAULT = 0x80000000

CS_HREDRAW = 0x0002
CS_VREDRAW = 0x0001
IDC_ARROW = 32512
SW_SHOW = 5

WM_SIZE = 0x0005
WM_SETFOCUS = 0x0007
WM_CLOSE = 0x0010
WM_SETICON = 0x0080
WM_TIMER = 0x0113

ICON_SMALL = 0
ICON_BIG = 1
IMAGE_ICON = 1
LR_LOADFROMFILE = 0x0010
LR_DEFAULTSIZE = 0x0040
DIB_RGB_COLORS = 0

EVENTFLAG_SHIFT_DOWN = 1 << 1
EVENTFLAG_CONTROL_DOWN = 1 << 2
EVENTFLAG_ALT_DOWN = 1 << 3
VK_LEFT = 0x25
VK_RIGHT = 0x27
VK_F5 = 0x74

GWL_STYLE = -16
SWP_NOZORDER = 0x0004
SWP_NOACTIVATE = 0x0010
SWP_FRAMECHANGED = 0x0020
SWP_SHOWWINDOW = 0x0040
MONITOR_DEFAULTTONEAREST = 2

# DWM attributes (Windows 10/11 dark chrome)
DWMWA_USE_IMMERSIVE_DARK_MODE = 20
DWMWA_WINDOW_CORNER_PREFERENCE = 33
DWMWA_BORDER_COLOR = 34
DWMWA_CAPTION_COLOR = 35
DWMWA_TEXT_COLOR = 36
DWMWCP_DONOTROUND = 1
DWMWCP_ROUND = 2
DWMWA_COLOR_NONE = 0xFFFFFFFE

# Paleta oscura (COLORREF = 0x00BBGGRR)
COLOR_BG = 0x00170F0D       # #0d0f17
COLOR_CAPTION = 0x001F1613  # #13161f
COLOR_BORDER = 0x003D2B26   # #262b3d
COLOR_TEXT = 0x00F3EDE6     # #e6edf3

# --- Win32 bindings (instancias aisladas para no chocar argtypes con otros módulos) ---
user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
shell32 = ctypes.WinDLL("shell32", use_last_error=True)
try:
    dwmapi = ctypes.WinDLL("dwmapi")
except OSError:
    dwmapi = None

LRESULT = ctypes.c_ssize_t
WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)


class WNDCLASSEXW(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.UINT),
        ("style", wintypes.UINT),
        ("lpfnWndProc", WNDPROC),
        ("cbClsExtra", ctypes.c_int),
        ("cbWndExtra", ctypes.c_int),
        ("hInstance", wintypes.HINSTANCE),
        ("hIcon", wintypes.HICON),
        ("hCursor", wintypes.HANDLE),
        ("hbrBackground", wintypes.HBRUSH),
        ("lpszMenuName", wintypes.LPCWSTR),
        ("lpszClassName", wintypes.LPCWSTR),
        ("hIconSm", wintypes.HICON),
    ]


class MONITORINFO(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("rcMonitor", wintypes.RECT),
        ("rcWork", wintypes.RECT),
        ("dwFlags", wintypes.DWORD),
    ]


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize", wintypes.DWORD),
        ("biWidth", wintypes.LONG),
        ("biHeight", wintypes.LONG),
        ("biPlanes", wintypes.WORD),
        ("biBitCount", wintypes.WORD),
        ("biCompression", wintypes.DWORD),
        ("biSizeImage", wintypes.DWORD),
        ("biXPelsPerMeter", wintypes.LONG),
        ("biYPelsPerMeter", wintypes.LONG),
        ("biClrUsed", wintypes.DWORD),
        ("biClrImportant", wintypes.DWORD),
    ]


class ICONINFO(ctypes.Structure):
    _fields_ = [
        ("fIcon", wintypes.BOOL),
        ("xHotspot", wintypes.DWORD),
        ("yHotspot", wintypes.DWORD),
        ("hbmMask", wintypes.HBITMAP),
        ("hbmColor", wintypes.HBITMAP),
    ]


user32.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
user32.DefWindowProcW.restype = LRESULT
user32.RegisterClassExW.argtypes = [ctypes.POINTER(WNDCLASSEXW)]
user32.RegisterClassExW.restype = wintypes.ATOM
user32.CreateWindowExW.argtypes = [
    wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
    ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
    wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, wintypes.LPVOID,
]
user32.CreateWindowExW.restype = wintypes.HWND
user32.GetClientRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
user32.GetWindowLongW.restype = wintypes.LONG
user32.SetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.LONG]
user32.SetWindowLongW.restype = wintypes.LONG
user32.SetWindowPos.argtypes = [
    wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.UINT
]
user32.SetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPCWSTR]
user32.LoadCursorW.argtypes = [wintypes.HINSTANCE, ctypes.c_void_p]
user32.LoadCursorW.restype = wintypes.HANDLE
user32.LoadImageW.argtypes = [wintypes.HINSTANCE, wintypes.LPCWSTR, wintypes.UINT, ctypes.c_int, ctypes.c_int, wintypes.UINT]
user32.LoadImageW.restype = wintypes.HANDLE
user32.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
user32.MonitorFromWindow.restype = wintypes.HANDLE
user32.GetMonitorInfoW.argtypes = [wintypes.HANDLE, ctypes.POINTER(MONITORINFO)]
user32.SetTimer.argtypes = [wintypes.HWND, ctypes.c_size_t, wintypes.UINT, ctypes.c_void_p]
user32.SetTimer.restype = ctypes.c_size_t
user32.KillTimer.argtypes = [wintypes.HWND, ctypes.c_size_t]
user32.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]
user32.TranslateMessage.argtypes = [ctypes.POINTER(wintypes.MSG)]
user32.DispatchMessageW.argtypes = [ctypes.POINTER(wintypes.MSG)]
user32.DestroyWindow.argtypes = [wintypes.HWND]
user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
user32.UpdateWindow.argtypes = [wintypes.HWND]
user32.SendMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
user32.SendMessageW.restype = LRESULT
user32.CreateIconIndirect.argtypes = [ctypes.POINTER(ICONINFO)]
user32.CreateIconIndirect.restype = wintypes.HICON
user32.DestroyIcon.argtypes = [wintypes.HICON]
kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
kernel32.GetModuleHandleW.restype = wintypes.HMODULE
gdi32.CreateSolidBrush.argtypes = [wintypes.DWORD]
gdi32.CreateSolidBrush.restype = wintypes.HBRUSH
gdi32.CreateDIBSection.argtypes = [wintypes.HDC, ctypes.c_void_p, wintypes.UINT, ctypes.POINTER(ctypes.c_void_p), wintypes.HANDLE, wintypes.DWORD]
gdi32.CreateDIBSection.restype = wintypes.HBITMAP
gdi32.CreateBitmap.argtypes = [ctypes.c_int, ctypes.c_int, wintypes.UINT, wintypes.UINT, ctypes.c_void_p]
gdi32.CreateBitmap.restype = wintypes.HBITMAP
gdi32.DeleteObject.argtypes = [wintypes.HGDIOBJ]


def create_hicon_from_bgra(bgra_bytes: bytes, width: int, height: int):
    """Convierte un bitmap BGRA 32-bit (favicon de CEF) en un HICON nativo."""
    if not bgra_bytes or width <= 0 or height <= 0:
        return None
    bmi = BITMAPINFOHEADER()
    bmi.biSize = ctypes.sizeof(BITMAPINFOHEADER)
    bmi.biWidth = width
    bmi.biHeight = -height  # top-down DIB
    bmi.biPlanes = 1
    bmi.biBitCount = 32

    bits = ctypes.c_void_p()
    hbm_color = gdi32.CreateDIBSection(None, ctypes.byref(bmi), DIB_RGB_COLORS, ctypes.byref(bits), None, 0)
    if not hbm_color or not bits.value:
        return None
    hbm_mask = gdi32.CreateBitmap(width, height, 1, 1, None)
    try:
        expected = width * height * 4
        ctypes.memmove(bits.value, bgra_bytes, min(len(bgra_bytes), expected))
        ii = ICONINFO(True, 0, 0, hbm_mask, hbm_color)
        return user32.CreateIconIndirect(ctypes.byref(ii))
    finally:
        if hbm_color:
            gdi32.DeleteObject(hbm_color)
        if hbm_mask:
            gdi32.DeleteObject(hbm_mask)


def enable_dpi_awareness():
    try:
        user32.SetProcessDpiAwarenessContext.argtypes = [ctypes.c_void_p]
        user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    except Exception:
        try:
            user32.SetProcessDPIAware()
        except Exception:
            pass


def apply_dark_chrome(hwnd: int):
    if dwmapi is None:
        return
    dwmapi.DwmSetWindowAttribute.argtypes = [wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]
    for attr, val in (
        (DWMWA_USE_IMMERSIVE_DARK_MODE, 1),
        (DWMWA_WINDOW_CORNER_PREFERENCE, DWMWCP_ROUND),
        (DWMWA_CAPTION_COLOR, COLOR_CAPTION),
        (DWMWA_BORDER_COLOR, COLOR_BORDER),
        (DWMWA_TEXT_COLOR, COLOR_TEXT),
    ):
        v = ctypes.c_int(val)
        dwmapi.DwmSetWindowAttribute(hwnd, attr, ctypes.byref(v), ctypes.sizeof(v))


# --- App state ---
CLASS_NAME = "CEFSimpleWin32Window"
host = cef_bindings.CEFHost()
ui_queue = queue.SimpleQueue()
windows_by_hwnd = {}
windows_by_browser_id = {}
_hinstance = None
_bg_brush = None
_cfg = {}
_default_logo_hicon = None
_blank_page_hicon = None


def _load_ico(path: Path):
    if path.is_file():
        return user32.LoadImageW(None, str(path), IMAGE_ICON, 0, 0, LR_LOADFROMFILE | LR_DEFAULTSIZE)
    return None


class NativeCEFWindow:
    def __init__(self, url="https://www.google.com", width=1024, height=768, title="CEF Simple (Win32)"):
        self.url = url
        self.current_url = url
        self.view = None
        self.navbar = None
        self.browser_host_hwnd = None
        self._dl_popup = None
        self.last_size = (0, 0)
        self.is_fullscreen = False
        self._saved_style = 0
        self._saved_rect = None
        self._hicon = None

        self.hwnd = user32.CreateWindowExW(
            0,
            CLASS_NAME,
            title,
            WS_OVERLAPPEDWINDOW | WS_CLIPCHILDREN,
            CW_USEDEFAULT, CW_USEDEFAULT,
            int(width), int(height),
            None, None, _hinstance, None,
        )
        if not self.hwnd:
            raise RuntimeError("CreateWindowExW failed")

        apply_dark_chrome(self.hwnd)
        self.apply_default_icon(self.url)
        windows_by_hwnd[int(self.hwnd)] = self

        user32.ShowWindow(self.hwnd, SW_SHOW)
        user32.UpdateWindow(self.hwnd)

        rc = wintypes.RECT()
        user32.GetClientRect(self.hwnd, ctypes.byref(rc))
        w = max(1, rc.right - rc.left)
        h = max(1, rc.bottom - rc.top)

        # Barra de navegación modular (solo si features.navbar=true y navbar.py existe)
        nav_h = 0
        if _cfg.get("features", {}).get("navbar", False) and _navbar_mod is not None:
            self.navbar = _navbar_mod.NavBar(
                parent_hwnd=int(self.hwnd),
                width=w,
                initial_url=app_config.format_display_url(self.url, _cfg),
                on_back=lambda: self.view and self.view.back(),
                on_forward=lambda: self.view and self.view.forward(),
                on_reload=lambda: self.view and self.view.reload(),
                on_stop=lambda: self.view and self.view.stop(),
                on_navigate=lambda u: self.view and self.view.load_url(u),
                on_menu=self.open_app_menu,
                on_downloads=self.toggle_downloads_overlay,
                on_history_menu=self.open_history_menu,
                url_resolver=lambda raw: app_config.resolve_navigation_url(raw, _cfg),
                url_formatter=lambda u: app_config.format_display_url(u, _cfg),
            )
            nav_h = self.navbar.HEIGHT

        # Contenedor hijo dedicado para el browser (debajo de la navbar si existe)
        bh = max(1, h - nav_h)
        self.browser_host_hwnd = user32.CreateWindowExW(
            0, "STATIC", "", WS_CHILD | WS_VISIBLE | WS_CLIPCHILDREN,
            0, nav_h, w, bh,
            self.hwnd, None, _hinstance, None,
        )
        self.browser_id = int(self.browser_host_hwnd)
        windows_by_browser_id[self.browser_id] = self

        self.last_size = (w, h)
        self.view = host.create_view(self.browser_id, self.url, 0, 0, w, bh)

    def _layout_children(self, w: int, h: int):
        nav_h = self.navbar.HEIGHT if (self.navbar and self.navbar.visible) else 0
        if self.navbar and self.navbar.visible:
            self.navbar.resize(w)
        bh = max(1, h - nav_h)
        if self.browser_host_hwnd:
            user32.SetWindowPos(self.browser_host_hwnd, None, 0, nav_h, w, bh, SWP_NOZORDER | SWP_NOACTIVATE)
        if self.view:
            self.view.resize(w, bh)

    def on_size(self, w: int, h: int):
        if w > 0 and h > 0 and (w, h) != self.last_size:
            self.last_size = (w, h)
            self._layout_children(w, h)

    def set_fullscreen(self, enable: bool):
        if enable == self.is_fullscreen:
            return
        self.is_fullscreen = enable
        if self.navbar:
            self.navbar.set_visible(not enable)
        if enable:
            self._saved_style = user32.GetWindowLongW(self.hwnd, GWL_STYLE)
            rc = wintypes.RECT()
            user32.GetWindowRect(self.hwnd, ctypes.byref(rc))
            self._saved_rect = rc

            mon = user32.MonitorFromWindow(self.hwnd, MONITOR_DEFAULTTONEAREST)
            mi = MONITORINFO()
            mi.cbSize = ctypes.sizeof(MONITORINFO)
            user32.GetMonitorInfoW(mon, ctypes.byref(mi))
            mr = mi.rcMonitor

            if dwmapi is not None:
                for attr, val in (
                    (DWMWA_WINDOW_CORNER_PREFERENCE, DWMWCP_DONOTROUND),
                    (DWMWA_BORDER_COLOR, DWMWA_COLOR_NONE),
                ):
                    v = ctypes.c_uint32(val)
                    dwmapi.DwmSetWindowAttribute(self.hwnd, attr, ctypes.byref(v), ctypes.sizeof(v))

            user32.SetWindowLongW(self.hwnd, GWL_STYLE, (self._saved_style & ~WS_OVERLAPPEDWINDOW) | WS_POPUP | WS_VISIBLE)
            user32.SetWindowPos(
                self.hwnd, None, mr.left, mr.top, mr.right - mr.left, mr.bottom - mr.top,
                SWP_NOZORDER | SWP_FRAMECHANGED | SWP_SHOWWINDOW,
            )
        else:
            if dwmapi is not None:
                for attr, val in (
                    (DWMWA_WINDOW_CORNER_PREFERENCE, DWMWCP_ROUND),
                    (DWMWA_BORDER_COLOR, COLOR_BORDER),
                ):
                    v = ctypes.c_uint32(val)
                    dwmapi.DwmSetWindowAttribute(self.hwnd, attr, ctypes.byref(v), ctypes.sizeof(v))

            style = self._saved_style or (WS_OVERLAPPEDWINDOW | WS_CLIPCHILDREN | WS_VISIBLE)
            user32.SetWindowLongW(self.hwnd, GWL_STYLE, style)
            if self._saved_rect:
                sr = self._saved_rect
                user32.SetWindowPos(
                    self.hwnd, None, sr.left, sr.top, sr.right - sr.left, sr.bottom - sr.top,
                    SWP_NOZORDER | SWP_FRAMECHANGED | SWP_SHOWWINDOW,
                )
        rc = wintypes.RECT()
        user32.GetClientRect(self.hwnd, ctypes.byref(rc))
        self._layout_children(max(1, rc.right - rc.left), max(1, rc.bottom - rc.top))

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

    def show_downloads_overlay(self, anchor_x: int = None, anchor_y: int = None, activate: bool = True):
        if _navbar_mod is None or not hasattr(_navbar_mod, "DownloadsPopup") or not self.navbar:
            return
        if anchor_x is None or anchor_y is None:
            anchor_x, anchor_y = self.navbar.get_downloads_anchor()
        items = app_config.load_chromium_downloads(_cfg, limit=4)
        if self._dl_popup is not None and not self._dl_popup._closed:
            self._dl_popup.update_items(items)
            return
        self._dl_popup = _navbar_mod.DownloadsPopup(
            parent_hwnd=self.hwnd,
            anchor_x=anchor_x,
            anchor_y=anchor_y,
            items=items,
            on_open_all=lambda: self.open_internal_page("downloads"),
            on_cancel=host.cancel_download,
            on_open_folder=self._open_download_folder,
            on_open_file=self._open_download_file,
            activate=activate,
        )

    def toggle_downloads_overlay(self, anchor_x: int, anchor_y: int):
        if self._dl_popup is not None and not self._dl_popup._closed:
            self._dl_popup.close()
            self._dl_popup = None
            return
        self.show_downloads_overlay(anchor_x, anchor_y, activate=True)

    def sync_downloads_ui(self, just_started: bool = False, just_completed: bool = False):
        has_active, avg_pct, _live = app_config.get_downloads_summary()
        if self.navbar:
            self.navbar.set_download_state(has_active, avg_pct, done_badge=(just_completed and not has_active))
        if just_started:
            self.show_downloads_overlay(activate=False)
        elif self._dl_popup is not None and not self._dl_popup._closed:
            self._dl_popup.update_items(app_config.load_chromium_downloads(_cfg, limit=4))

    def open_internal_page(self, page: str):
        target = app_config.resolve_navigation_url(f"{_cfg.get('app_scheme', 'cefsimple')}://{page}", _cfg)
        if target and self.view:
            self.view.load_url(target)

    def open_history_page(self):
        self.open_internal_page("history")

    def open_history_menu(self, direction: str, anchor_x: int, anchor_y: int):
        """Despliega la pila real de navegación (atrás/adelante) de la pestaña al dar clic derecho en ← o →."""
        if not self.view or _custom_menu is None or not hasattr(_custom_menu, "DarkPopupMenu"):
            return
        entries = self.view.get_navigation_entries()
        if not entries:
            return
        cur_idx = next((e["index"] for e in entries if e.get("current")), -1)
        if cur_idx < 0:
            return

        if direction == "back":
            branch = [e for e in entries if e["index"] < cur_idx]
            branch.reverse()  # Más reciente arriba
        else:
            branch = [e for e in entries if e["index"] > cur_idx]

        if not branch:
            return

        _custom_menu._ensure_init()
        if _custom_menu._current_menu is not None:
            _custom_menu._current_menu.close()

        items = []
        for entry in branch[:12]:
            display = app_config.format_display_url(entry.get("url", ""), _cfg)
            label = (entry.get("title") or display or entry.get("url") or "Sin título").strip()
            if len(label) > 34:
                label = label[:33] + "…"
            delta = entry["index"] - cur_idx
            items.append({
                "label": label,
                "shortcut": "",
                "enabled": True,
                "action": lambda d=delta: self.view and self.view.go_to_offset(d),
            })
        items.append(None)
        items.append({
            "label": "Mostrar todo el historial",
            "shortcut": "Ctrl+H",
            "enabled": True,
            "action": self.open_history_page,
        })
        pt = wintypes.POINT(int(anchor_x), int(anchor_y))
        _custom_menu.user32.ClientToScreen(self.hwnd, ctypes.byref(pt))
        _custom_menu._current_menu = _custom_menu.DarkPopupMenu(self.hwnd, pt.x, pt.y, items)

    def open_app_menu(self, anchor_x: int, anchor_y: int):
        """Despliega el menú del botón ⋮ usando el DarkPopupMenu de context_menu.py."""
        if _custom_menu is None or not hasattr(_custom_menu, "DarkPopupMenu"):
            return
        _custom_menu._ensure_init()
        if _custom_menu._current_menu is not None:
            _custom_menu._current_menu.close()

        items = [
            {"label": "Nueva ventana", "shortcut": "Ctrl+N", "enabled": True,
             "action": lambda: open_popup(_cfg.get("start_url_resolved", "https://www.google.com"))},
            {"label": "Historial", "shortcut": "Ctrl+H", "enabled": True,
             "action": lambda: self.open_internal_page("history")},
            {"label": "Descargas", "shortcut": "Ctrl+J", "enabled": True,
             "action": lambda: self.open_internal_page("downloads")},
            {"label": "Configuración", "shortcut": "", "enabled": True,
             "action": lambda: self.open_internal_page("settings")},
            None,
            {"label": "Recargar sin caché", "shortcut": "Ctrl+Shift+R", "enabled": True,
             "action": lambda: self.view and self.view.reload(bypass_cache=True)},
            {"label": "Pantalla completa", "shortcut": "F11", "enabled": True,
             "action": lambda: self.set_fullscreen(not self.is_fullscreen)},
            None,
            {"label": "Imprimir...", "shortcut": "Ctrl+P", "enabled": True,
             "action": lambda: self.view and self.view.print_page()},
            {"label": "Ver código fuente", "shortcut": "Ctrl+U", "enabled": True,
             "action": lambda: self.view and self.view.view_source()},
            None,
            {"label": "Abrir carpeta de config", "shortcut": "", "enabled": True,
             "action": lambda: os.startfile(_cfg["_app_dir"]) if _cfg.get("_app_dir") else None},
            {"label": "Salir", "shortcut": "Alt+F4", "enabled": True,
             "action": self.close},
        ]
        pt = wintypes.POINT(int(anchor_x), int(anchor_y))
        _custom_menu.user32.ClientToScreen(self.hwnd, ctypes.byref(pt))
        menu_x = pt.x - _custom_menu.THEME["width"]
        _custom_menu._current_menu = _custom_menu.DarkPopupMenu(self.hwnd, menu_x, pt.y, items)

    def apply_default_icon(self, url: str = ""):
        """Aplica el logo de la app en páginas internas o el ícono de página en blanco si no hay favicon."""
        scheme = _cfg.get("app_scheme", "cefsimple")
        is_internal = (url or "").lower().startswith(f"{scheme}://")
        icon = _default_logo_hicon if is_internal else (_blank_page_hicon or _default_logo_hicon)
        if not icon:
            return
        old = self._hicon
        self._hicon = None
        user32.SendMessageW(self.hwnd, WM_SETICON, ICON_SMALL, icon)
        user32.SendMessageW(self.hwnd, WM_SETICON, ICON_BIG, icon)
        if old:
            user32.DestroyIcon(old)

    def set_favicon(self, bgra_bytes: bytes, width: int, height: int):
        hicon = create_hicon_from_bgra(bgra_bytes, width, height)
        if not hicon:
            return
        old = self._hicon
        self._hicon = hicon
        user32.SendMessageW(self.hwnd, WM_SETICON, ICON_SMALL, hicon)
        user32.SendMessageW(self.hwnd, WM_SETICON, ICON_BIG, hicon)
        if old:
            user32.DestroyIcon(old)

    def close(self):
        if self._dl_popup is not None and not self._dl_popup._closed:
            self._dl_popup.close()
            self._dl_popup = None
        if self.view:
            self.view.destroy()
            self.view = None
        if self._hicon:
            user32.DestroyIcon(self._hicon)
            self._hicon = None
        windows_by_browser_id.pop(getattr(self, "browser_id", 0), None)
        windows_by_hwnd.pop(int(self.hwnd), None)
        user32.DestroyWindow(self.hwnd)
        if not windows_by_hwnd:
            user32.PostQuitMessage(0)


def _wndproc(hwnd, msg, wparam, lparam):
    win = windows_by_hwnd.get(int(hwnd))
    if win is not None:
        if msg == WM_SIZE:
            win.on_size(lparam & 0xFFFF, (lparam >> 16) & 0xFFFF)
            return 0
        if msg == WM_SETFOCUS:
            if win.view:
                win.view.set_focus(True)
            return 0
        if msg == WM_CLOSE:
            win.close()
            return 0
    return user32.DefWindowProcW(hwnd, msg, wparam, lparam)


_WNDPROC_REF = WNDPROC(_wndproc)


def open_popup(url: str):
    if not url:
        return
    print(f"[CEF] Abriendo popup en nueva ventana Win32: {url}", flush=True)
    NativeCEFWindow(url=url, width=_cfg.get("width", 1024), height=_cfg.get("height", 768))


def drain_events():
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
                win = windows_by_browser_id.get(ev[1])
                if win and ev[2]:
                    user32.SetWindowTextW(win.hwnd, ev[2])
            elif kind == "address":
                win = windows_by_browser_id.get(ev[1])
                if win and ev[2] is not None:
                    win.current_url = ev[2]
                    win.apply_default_icon(ev[2])
                    if win.navbar:
                        win.navbar.set_url(app_config.format_display_url(ev[2], _cfg))
                        if win.view:
                            win.navbar.set_nav_state(win.view.can_go_back(), win.view.can_go_forward())
            elif kind == "loading":
                win = windows_by_browser_id.get(ev[1])
                if win and win.navbar:
                    win.navbar.set_loading(ev[2])
                    if win.view:
                        win.navbar.set_nav_state(win.view.can_go_back(), win.view.can_go_forward())
            elif kind == "fullscreen":
                win = windows_by_browser_id.get(ev[1])
                if win:
                    win.set_fullscreen(ev[2])
            elif kind == "favicon":
                win = windows_by_browser_id.get(ev[1])
                if win:
                    win.set_favicon(ev[2], ev[3], ev[4])
            elif kind == "key":
                win = windows_by_browser_id.get(ev[1])
                if win and win.view:
                    vk, mods = ev[2], ev[3]
                    ctrl = (mods & EVENTFLAG_CONTROL_DOWN) != 0
                    alt = (mods & EVENTFLAG_ALT_DOWN) != 0
                    shift = (mods & EVENTFLAG_SHIFT_DOWN) != 0
                    if alt and not ctrl and vk == VK_LEFT:
                        win.view.back()
                    elif alt and not ctrl and vk == VK_RIGHT:
                        win.view.forward()
                    elif ctrl and not alt and vk == ord("L") and win.navbar:
                        win.navbar.focus_url()
                    elif ctrl and not alt and vk == ord("H"):
                        win.open_internal_page("history")
                    elif ctrl and not alt and vk == ord("J"):
                        win.open_internal_page("downloads")
                    elif vk == VK_F5 or (ctrl and vk == ord("R")):
                        win.view.reload(bypass_cache=shift)
                    elif ctrl and vk == ord("P"):
                        win.view.print_page()
                    elif ctrl and vk == ord("U"):
                        win.view.view_source()
            elif kind == "context_menu" and _custom_menu is not None:
                win = windows_by_browser_id.get(ev[1])
                if win:
                    # Ajustar coordenadas Y si la navbar está visible
                    info = dict(ev[2])
                    if win.navbar and win.navbar.visible:
                        info["y"] = int(info.get("y", 0)) + win.navbar.HEIGHT
                    _custom_menu.show_context_menu(win, info, open_popup)
            elif kind == "download":
                app_config.track_download_start(ev[1], ev[2], ev[3], ev[4])
                print(f"[CEF] Descarga iniciada #{ev[1]}: {ev[3]} ({ev[4]} bytes)", flush=True)
                for win in windows_by_hwnd.values():
                    win.sync_downloads_ui(just_started=True)
            elif kind == "download_progress":
                app_config.track_download_progress(ev[1], ev[2], ev[3], ev[4], ev[5], ev[6], ev[7], ev[8])
                for win in windows_by_hwnd.values():
                    win.sync_downloads_ui(just_completed=bool(ev[7]))
            elif kind == "navigate_active":
                target_url = ev[1]
                for win in windows_by_hwnd.values():
                    if win.view:
                        win.view.load_url(target_url)
                        break
        except Exception:
            traceback.print_exc()


def main():
    global _hinstance, _bg_brush, _cfg, _custom_menu, _navbar_mod, _default_logo_hicon, _blank_page_hicon

    if not host.lib:
        print("Error: cef_wrapper.dll no encontrada.", flush=True)
        return 1

    base_dir = app_config.get_base_dir(__file__)
    _cfg = app_config.load_app_config(base_dir, APP_NAME)
    _custom_menu = app_config.load_optional_module(Path(_cfg["_app_dir"]), "context_menu", fallback_dir=_HERE)
    _navbar_mod = app_config.load_optional_module(Path(_cfg["_app_dir"]), "navbar", fallback_dir=_HERE)
    features = _cfg.get("features", {})

    # Separa la app del AppUserModelID de python.exe para que Windows muestre
    # nuestro WM_SETICON (favicon) en la barra de tareas en lugar del ícono de Python.
    try:
        shell32.SetCurrentProcessExplicitAppUserModelID.argtypes = [wintypes.LPCWSTR]
        shell32.SetCurrentProcessExplicitAppUserModelID(f"cefbuilder.{APP_NAME}")
    except Exception:
        pass

    enable_dpi_awareness()
    _hinstance = kernel32.GetModuleHandleW(None)
    _bg_brush = gdi32.CreateSolidBrush(COLOR_BG)
    assets_dir = Path(_cfg["_app_dir"]) / "assets"
    _default_logo_hicon = _load_ico(assets_dir / "logo.ico")
    _blank_page_hicon = _load_ico(assets_dir / "blank_page.ico")

    wc = WNDCLASSEXW()
    wc.cbSize = ctypes.sizeof(WNDCLASSEXW)
    wc.style = CS_HREDRAW | CS_VREDRAW
    wc.lpfnWndProc = _WNDPROC_REF
    wc.hInstance = _hinstance
    wc.hCursor = user32.LoadCursorW(None, ctypes.c_void_p(IDC_ARROW))
    wc.hbrBackground = _bg_brush
    wc.lpszClassName = CLASS_NAME
    if not user32.RegisterClassExW(ctypes.byref(wc)):
        raise RuntimeError("RegisterClassExW failed")

    # Registrar el esquema propio (<app_scheme>://) ANTES de inicializar CEF
    host.register_scheme(
        _cfg["app_scheme"],
        app_config.create_app_scheme_handler(
            _cfg,
            on_cancel_download=host.cancel_download,
            on_download_dir_change=host.set_download_dir,
            on_navigate=lambda u: ui_queue.put(("navigate_active", u)),
        ),
    )

    cef_args = [""] if _cfg.get("hardware_acceleration", True) else ["", "--disable-gpu", "--disable-gpu-compositing"]
    cache_path = _cfg["cache_dir_resolved"]
    print(f"Initializing CEF (config={_cfg['_config_path']})...", flush=True)
    if not host.initialize(cache_path, locale=_cfg.get("locale", "es-419"), args=cef_args):
        print("Failed to initialize CEF.", flush=True)
        return 1
    print("CEF Initialized.", flush=True)

    if _cfg["download_dir_resolved"]:
        os.makedirs(_cfg["download_dir_resolved"], exist_ok=True)
        host.set_download_dir(_cfg["download_dir_resolved"])

    host.on_title(lambda bid, title_ptr: ui_queue.put(("title", int(bid), cef_bindings.decode_cstr(title_ptr))))
    host.on_address(lambda bid, url_ptr: ui_queue.put(("address", int(bid), cef_bindings.decode_cstr(url_ptr))))
    host.on_loading(lambda bid, loading: ui_queue.put(("loading", int(bid), bool(loading))))
    host.on_favicon(
        lambda bid, data_ptr, w, h: ui_queue.put(
            ("favicon", int(bid), bytes(ctypes.string_at(data_ptr, int(w) * int(h) * 4)), int(w), int(h))
        ) if (data_ptr and w > 0 and h > 0) else None
    )
    host.on_key(lambda bid, vk, mods: ui_queue.put(("key", int(bid), int(vk), int(mods))))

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

    # Menú custom modular: solo si está activo en config Y context_menu.py existe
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

    NativeCEFWindow(
        url=_cfg.get("start_url_resolved", "https://www.google.com"),
        width=_cfg.get("width", 1024),
        height=_cfg.get("height", 768),
        title=_cfg.get("window_title", "CEF Simple (Win32)"),
    )

    timer_id = user32.SetTimer(None, 0, 16, None)
    msg = wintypes.MSG()
    try:
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            if msg.message == WM_TIMER and not msg.hWnd:
                drain_events()
                host.pump()
                drain_events()
            else:
                user32.TranslateMessage(ctypes.byref(msg))
                user32.DispatchMessageW(ctypes.byref(msg))
    finally:
        if timer_id:
            user32.KillTimer(None, timer_id)
        for win in list(windows_by_hwnd.values()):
            win.close()
        print("Shutting down CEF...", flush=True)
        host.shutdown()
        if _bg_brush:
            gdi32.DeleteObject(_bg_brush)

    return 0


if __name__ == "__main__":
    sys.exit(main())
