"""
navbar.py (Win32) - Barra de navegación oscura opcional para cefsimple/win32.

Incluye:
- Botones Atrás (←), Adelante (→) y Recargar/Detener (↻ / ×) con hover suave (GDI+).
- Candado de seguridad según protocolo (HTTPS verde / HTTP gris).
- Barra de direcciones editable (Enter navega, Ctrl+L enfoca, búsqueda automática).

Si borras este archivo o desactivas `features.navbar` en `app_config.json`,
testCEF.py arranca sin barra de navegación.
"""
import ctypes
from ctypes import wintypes
import urllib.parse

# --- Tema editable ---
THEME = {
    "bg":          0x13161F,  # #13161f fondo de la barra
    "url_bg":      0x0D0F17,  # #0d0f17 fondo de la caja de URL
    "hover":       0x222738,  # #222738 hover de botones
    "border":      0x262B3D,  # #262b3d borde normal y separador inferior
    "accent":      0x79B8FF,  # #79b8ff borde al enfocar la URL
    "text":        0xE6EDF3,  # #e6edf3 texto principal
    "disabled":    0x434B60,  # #434b60 botones de navegación desactivados
    "muted":       0x7B849B,  # #7b849b candado HTTP / íconos secundarios
    "secure":      0x3FB950,  # #3fb950 candado HTTPS
    "font":        "Segoe UI",
    "height":      42,
}

# Instancias aisladas de DLLs para no chocar argtypes con otros módulos
user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
try:
    gdiplus = ctypes.WinDLL("gdiplus")
except OSError:
    gdiplus = None

LRESULT = ctypes.c_ssize_t
WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)

WS_CHILD = 0x40000000
WS_POPUP = 0x80000000
WS_VISIBLE = 0x10000000
WS_CLIPCHILDREN = 0x02000000
WS_EX_TOPMOST = 0x00000008
WS_EX_TOOLWINDOW = 0x00000080
ES_LEFT = 0x0000
ES_AUTOHSCROLL = 0x0080

WM_ACTIVATE = 0x0006
WM_PAINT = 0x000F
WM_ERASEBKGND = 0x0014
WM_SETFONT = 0x0030
WM_SETFOCUS = 0x0007
WM_KILLFOCUS = 0x0008
WM_KEYDOWN = 0x0100
WM_CHAR = 0x0102
WM_CTLCOLOREDIT = 0x0133
WM_MOUSEMOVE = 0x0200
WM_LBUTTONUP = 0x0202
WM_RBUTTONUP = 0x0205
WM_MOUSELEAVE = 0x02A3
WM_NCDESTROY = 0x0082
EM_SETSEL = 0x00B1

VK_RETURN = 0x0D
VK_ESCAPE = 0x1B
SW_SHOW = 5
SW_SHOWNOACTIVATE = 4
SW_HIDE = 0
IDC_ARROW = 32512
GWLP_WNDPROC = -4
SWP_NOZORDER = 0x0004
SWP_NOACTIVATE = 0x0010
TME_LEAVE = 0x00000002
TRANSPARENT = 1
CLEARTYPE_QUALITY = 5
DT_LEFT = 0x00000000
DT_RIGHT = 0x00000002
DT_CENTER = 0x00000001
DT_VCENTER = 0x00000004
DT_SINGLELINE = 0x00000020
DT_END_ELLIPSIS = 0x00008000
SRCCOPY = 0x00CC0020


def _rgb_to_colorref(rgb: int) -> int:
    return ((rgb & 0xFF) << 16) | (((rgb >> 8) & 0xFF) << 8) | ((rgb >> 16) & 0xFF)


def _argb(rgb: int, alpha: int = 255) -> int:
    return ((alpha & 0xFF) << 24) | (rgb & 0xFFFFFF)


def normalize_url(raw: str) -> str:
    text = (raw or "").strip()
    if not text or text.lower().startswith("chrome://"):
        return ""
    if text.startswith(("http://", "https://", "file://", "devtools://", "view-source:", "about:", "data:")):
        return text
    if " " not in text and ("." in text or text.startswith("localhost")):
        return "https://" + text
    return "https://www.google.com/search?q=" + urllib.parse.quote_plus(text)


class WNDCLASSEXW(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.UINT), ("style", wintypes.UINT), ("lpfnWndProc", WNDPROC),
        ("cbClsExtra", ctypes.c_int), ("cbWndExtra", ctypes.c_int), ("hInstance", wintypes.HINSTANCE),
        ("hIcon", wintypes.HICON), ("hCursor", wintypes.HANDLE), ("hbrBackground", wintypes.HBRUSH),
        ("lpszMenuName", wintypes.LPCWSTR), ("lpszClassName", wintypes.LPCWSTR), ("hIconSm", wintypes.HICON),
    ]


class PAINTSTRUCT(ctypes.Structure):
    _fields_ = [
        ("hdc", wintypes.HDC), ("fErase", wintypes.BOOL), ("rcPaint", wintypes.RECT),
        ("fRestore", wintypes.BOOL), ("fIncUpdate", wintypes.BOOL), ("rgbReserved", ctypes.c_byte * 32),
    ]


class TRACKMOUSEEVENT(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD), ("dwFlags", wintypes.DWORD),
        ("hwndTrack", wintypes.HWND), ("dwHoverTime", wintypes.DWORD),
    ]


class GdiplusStartupInput(ctypes.Structure):
    _fields_ = [
        ("GdiplusVersion", ctypes.c_uint32), ("DebugEventCallback", ctypes.c_void_p),
        ("SuppressBackgroundThread", wintypes.BOOL), ("SuppressExternalCodecs", wintypes.BOOL),
    ]


user32.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
user32.DefWindowProcW.restype = LRESULT
user32.CallWindowProcW.argtypes = [ctypes.c_void_p, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
user32.CallWindowProcW.restype = LRESULT
user32.SetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_void_p]
user32.SetWindowLongPtrW.restype = ctypes.c_void_p
user32.RegisterClassExW.argtypes = [ctypes.POINTER(WNDCLASSEXW)]
user32.RegisterClassExW.restype = wintypes.ATOM
user32.CreateWindowExW.argtypes = [
    wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
    ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
    wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, wintypes.LPVOID,
]
user32.CreateWindowExW.restype = wintypes.HWND
user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.UINT]
user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
user32.DestroyWindow.argtypes = [wintypes.HWND]
user32.ClientToScreen.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.POINT)]
user32.SetFocus.argtypes = [wintypes.HWND]
user32.GetFocus.restype = wintypes.HWND
user32.SendMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
user32.SendMessageW.restype = LRESULT
user32.SetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPCWSTR]
user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user32.InvalidateRect.argtypes = [wintypes.HWND, ctypes.c_void_p, wintypes.BOOL]
user32.BeginPaint.argtypes = [wintypes.HWND, ctypes.POINTER(PAINTSTRUCT)]
user32.BeginPaint.restype = wintypes.HDC
user32.EndPaint.argtypes = [wintypes.HWND, ctypes.POINTER(PAINTSTRUCT)]
user32.FillRect.argtypes = [wintypes.HDC, ctypes.POINTER(wintypes.RECT), wintypes.HBRUSH]
user32.DrawTextW.argtypes = [wintypes.HDC, wintypes.LPCWSTR, ctypes.c_int, ctypes.POINTER(wintypes.RECT), wintypes.UINT]
user32.TrackMouseEvent.argtypes = [ctypes.POINTER(TRACKMOUSEEVENT)]
user32.LoadCursorW.argtypes = [wintypes.HINSTANCE, ctypes.c_void_p]
user32.LoadCursorW.restype = wintypes.HANDLE
user32.GetKeyState.argtypes = [ctypes.c_int]
user32.GetKeyState.restype = ctypes.c_short
kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
kernel32.GetModuleHandleW.restype = wintypes.HMODULE

gdi32.CreateCompatibleDC.argtypes = [wintypes.HDC]
gdi32.CreateCompatibleDC.restype = wintypes.HDC
gdi32.CreateCompatibleBitmap.argtypes = [wintypes.HDC, ctypes.c_int, ctypes.c_int]
gdi32.CreateCompatibleBitmap.restype = wintypes.HBITMAP
gdi32.SelectObject.argtypes = [wintypes.HDC, wintypes.HGDIOBJ]
gdi32.SelectObject.restype = wintypes.HGDIOBJ
gdi32.DeleteObject.argtypes = [wintypes.HGDIOBJ]
gdi32.DeleteDC.argtypes = [wintypes.HDC]
gdi32.BitBlt.argtypes = [wintypes.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.HDC, ctypes.c_int, ctypes.c_int, wintypes.DWORD]
gdi32.CreateSolidBrush.argtypes = [wintypes.DWORD]
gdi32.CreateSolidBrush.restype = wintypes.HBRUSH
gdi32.SetBkMode.argtypes = [wintypes.HDC, ctypes.c_int]
gdi32.SetBkColor.argtypes = [wintypes.HDC, wintypes.DWORD]
gdi32.SetTextColor.argtypes = [wintypes.HDC, wintypes.DWORD]
gdi32.CreateFontW.argtypes = [
    ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
    wintypes.DWORD, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD,
    wintypes.DWORD, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD, wintypes.LPCWSTR,
]
gdi32.CreateFontW.restype = wintypes.HFONT

if gdiplus is not None:
    gdiplus.GdiplusStartup.argtypes = [ctypes.POINTER(ctypes.c_size_t), ctypes.POINTER(GdiplusStartupInput), ctypes.c_void_p]
    gdiplus.GdipCreateFromHDC.argtypes = [wintypes.HDC, ctypes.POINTER(ctypes.c_void_p)]
    gdiplus.GdipDeleteGraphics.argtypes = [ctypes.c_void_p]
    gdiplus.GdipSetSmoothingMode.argtypes = [ctypes.c_void_p, ctypes.c_int]
    gdiplus.GdipCreateSolidFill.argtypes = [ctypes.c_uint32, ctypes.POINTER(ctypes.c_void_p)]
    gdiplus.GdipDeleteBrush.argtypes = [ctypes.c_void_p]
    gdiplus.GdipCreatePen1.argtypes = [ctypes.c_uint32, ctypes.c_float, ctypes.c_int, ctypes.POINTER(ctypes.c_void_p)]
    gdiplus.GdipDeletePen.argtypes = [ctypes.c_void_p]
    gdiplus.GdipSetPenStartCap.argtypes = [ctypes.c_void_p, ctypes.c_int]
    gdiplus.GdipSetPenEndCap.argtypes = [ctypes.c_void_p, ctypes.c_int]
    gdiplus.GdipSetPenLineJoin.argtypes = [ctypes.c_void_p, ctypes.c_int]
    gdiplus.GdipDrawLine.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_float, ctypes.c_float, ctypes.c_float, ctypes.c_float]
    gdiplus.GdipDrawArc.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_float, ctypes.c_float, ctypes.c_float, ctypes.c_float, ctypes.c_float, ctypes.c_float]
    gdiplus.GdipDrawEllipse.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_float, ctypes.c_float, ctypes.c_float, ctypes.c_float]
    gdiplus.GdipFillEllipse.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_float, ctypes.c_float, ctypes.c_float, ctypes.c_float]
    gdiplus.GdipCreatePath.argtypes = [ctypes.c_int, ctypes.POINTER(ctypes.c_void_p)]
    gdiplus.GdipDeletePath.argtypes = [ctypes.c_void_p]
    gdiplus.GdipAddPathArc.argtypes = [ctypes.c_void_p, ctypes.c_float, ctypes.c_float, ctypes.c_float, ctypes.c_float, ctypes.c_float, ctypes.c_float]
    gdiplus.GdipClosePathFigure.argtypes = [ctypes.c_void_p]
    gdiplus.GdipFillPath.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p]
    gdiplus.GdipDrawPath.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p]


NAVBAR_CLASS = "CEFSimpleDarkNavBar"
DOWNLOADS_POPUP_CLASS = "CEFSimpleDownloadsOverlay"
_class_registered = False
_dl_popup_registered = False
_gdip_token = ctypes.c_size_t(0)
_bars_by_hwnd = {}
_edits_by_hwnd = {}
_dl_popups_by_hwnd = {}


def _ensure_init():
    global _class_registered, _dl_popup_registered
    if gdiplus is not None and _gdip_token.value == 0:
        si = GdiplusStartupInput(1, None, False, False)
        gdiplus.GdiplusStartup(ctypes.byref(_gdip_token), ctypes.byref(si), None)
    if not _class_registered:
        wc = WNDCLASSEXW()
        wc.cbSize = ctypes.sizeof(WNDCLASSEXW)
        wc.lpfnWndProc = _BAR_WNDPROC_REF
        wc.hInstance = kernel32.GetModuleHandleW(None)
        wc.hCursor = user32.LoadCursorW(None, ctypes.c_void_p(IDC_ARROW))
        wc.lpszClassName = NAVBAR_CLASS
        user32.RegisterClassExW(ctypes.byref(wc))
        _class_registered = True
    if not _dl_popup_registered:
        wc2 = WNDCLASSEXW()
        wc2.cbSize = ctypes.sizeof(WNDCLASSEXW)
        wc2.lpfnWndProc = _DL_POPUP_WNDPROC_REF
        wc2.hInstance = kernel32.GetModuleHandleW(None)
        wc2.hCursor = user32.LoadCursorW(None, ctypes.c_void_p(IDC_ARROW))
        wc2.lpszClassName = DOWNLOADS_POPUP_CLASS
        user32.RegisterClassExW(ctypes.byref(wc2))
        _dl_popup_registered = True


def _make_round_path(x: float, y: float, w: float, h: float, r: float):
    d = min(r * 2.0, w, h)
    path = ctypes.c_void_p()
    gdiplus.GdipCreatePath(0, ctypes.byref(path))
    gdiplus.GdipAddPathArc(path, x, y, d, d, 180.0, 90.0)
    gdiplus.GdipAddPathArc(path, x + w - d, y, d, d, 270.0, 90.0)
    gdiplus.GdipAddPathArc(path, x + w - d, y + h - d, d, d, 0.0, 90.0)
    gdiplus.GdipAddPathArc(path, x, y + h - d, d, d, 90.0, 90.0)
    gdiplus.GdipClosePathFigure(path)
    return path


def _make_round_pen(rgb: int, width: float = 1.6):
    pen = ctypes.c_void_p()
    gdiplus.GdipCreatePen1(_argb(rgb), width, 2, ctypes.byref(pen))  # UnitPixel=2
    gdiplus.GdipSetPenStartCap(pen, 2)  # LineCapRound
    gdiplus.GdipSetPenEndCap(pen, 2)
    gdiplus.GdipSetPenLineJoin(pen, 2)  # LineJoinRound
    return pen


def _draw_arrow_icon(gfx, cx: float, cy: float, direction: int, rgb: int):
    pen = _make_round_pen(rgb, 1.6)
    s = 4.5 * direction
    gdiplus.GdipDrawLine(gfx, pen, cx - s, cy, cx + s, cy)
    gdiplus.GdipDrawLine(gfx, pen, cx + s, cy, cx + s - 3.8 * direction, cy - 3.8)
    gdiplus.GdipDrawLine(gfx, pen, cx + s, cy, cx + s - 3.8 * direction, cy + 3.8)
    gdiplus.GdipDeletePen(pen)


def _draw_reload_icon(gfx, cx: float, cy: float, rgb: int):
    pen = _make_round_pen(rgb, 1.6)
    r = 4.8
    gdiplus.GdipDrawArc(gfx, pen, cx - r, cy - r, r * 2.0, r * 2.0, -45.0, 295.0)
    # Punta de flecha en la parte superior derecha del arco
    ax, ay = cx + r * 0.72, cy - r * 0.72
    gdiplus.GdipDrawLine(gfx, pen, ax, ay, ax, ay - 3.4)
    gdiplus.GdipDrawLine(gfx, pen, ax, ay, ax - 3.4, ay)
    gdiplus.GdipDeletePen(pen)


def _draw_stop_icon(gfx, cx: float, cy: float, rgb: int):
    pen = _make_round_pen(rgb, 1.6)
    d = 4.2
    gdiplus.GdipDrawLine(gfx, pen, cx - d, cy - d, cx + d, cy + d)
    gdiplus.GdipDrawLine(gfx, pen, cx + d, cy - d, cx - d, cy + d)
    gdiplus.GdipDeletePen(pen)


def _draw_dots_icon(gfx, cx: float, cy: float, rgb: int):
    brush = ctypes.c_void_p()
    gdiplus.GdipCreateSolidFill(_argb(rgb), ctypes.byref(brush))
    r = 1.45
    for dy in (-4.4, 0.0, 4.4):
        gdiplus.GdipFillEllipse(gfx, brush, cx - r, cy + dy - r, r * 2.0, r * 2.0)
    gdiplus.GdipDeleteBrush(brush)


def _draw_download_icon(gfx, cx: float, cy: float, rgb: int, active: bool, percent: int, done_badge: bool):
    col = THEME["accent"] if active else rgb
    pen = _make_round_pen(col, 1.55)
    # Flecha hacia abajo
    gdiplus.GdipDrawLine(gfx, pen, cx, cy - 5.2, cx, cy + 2.2)
    gdiplus.GdipDrawLine(gfx, pen, cx, cy + 2.2, cx - 3.2, cy - 0.9)
    gdiplus.GdipDrawLine(gfx, pen, cx, cy + 2.2, cx + 3.2, cy - 0.9)
    # Bandeja inferior
    gdiplus.GdipDrawLine(gfx, pen, cx - 4.8, cy + 5.2, cx + 4.8, cy + 5.2)
    gdiplus.GdipDeletePen(pen)

    # Anillo de progreso circular alrededor del botón cuando descarga
    if active:
        r = 10.5
        bg_pen = _make_round_pen(THEME["border"], 1.8)
        gdiplus.GdipDrawEllipse(gfx, bg_pen, cx - r, cy - r, r * 2.0, r * 2.0)
        gdiplus.GdipDeletePen(bg_pen)
        sweep = max(18.0, min(360.0, float(percent) * 3.6))
        fg_pen = _make_round_pen(THEME["accent"], 1.8)
        gdiplus.GdipDrawArc(gfx, fg_pen, cx - r, cy - r, r * 2.0, r * 2.0, -90.0, sweep)
        gdiplus.GdipDeletePen(fg_pen)
    elif done_badge:
        brush = ctypes.c_void_p()
        gdiplus.GdipCreateSolidFill(_argb(THEME["secure"]), ctypes.byref(brush))
        gdiplus.GdipFillEllipse(gfx, brush, cx + 4.2, cy + 3.0, 5.2, 5.2)
        gdiplus.GdipDeleteBrush(brush)


def _draw_lock_icon(gfx, cx: float, cy: float, url: str):
    low = (url or "").lower()
    if not low:
        # Lupa sutil en Nueva pestaña (barra limpia)
        pen = _make_round_pen(THEME["muted"], 1.35)
        r = 3.7
        gdiplus.GdipDrawEllipse(gfx, pen, cx - r - 1.0, cy - r - 1.0, r * 2.0, r * 2.0)
        gdiplus.GdipDrawLine(gfx, pen, cx + 1.8, cy + 1.8, cx + 4.8, cy + 4.8)
        gdiplus.GdipDeletePen(pen)
    elif low.startswith("https://"):
        pen = _make_round_pen(THEME["secure"], 1.35)
        # Arco del candado
        gdiplus.GdipDrawArc(gfx, pen, cx - 2.6, cy - 5.4, 5.2, 5.2, 180.0, 180.0)
        gdiplus.GdipDrawLine(gfx, pen, cx - 2.6, cy - 2.8, cx - 2.6, cy - 1.2)
        gdiplus.GdipDrawLine(gfx, pen, cx + 2.6, cy - 2.8, cx + 2.6, cy - 1.2)
        # Cuerpo redondeado
        body = _make_round_path(cx - 4.2, cy - 1.2, 8.4, 6.2, 1.6)
        gdiplus.GdipDrawPath(gfx, pen, body)
        gdiplus.GdipDeletePath(body)
        gdiplus.GdipDeletePen(pen)
    elif "://" in low and not low.startswith(("http://", "file://", "data:")):
        # Página interna de la app (<scheme>://...)
        pen = _make_round_pen(THEME["accent"], 1.35)
        r = 5.0
        gdiplus.GdipDrawEllipse(gfx, pen, cx - r, cy - r, r * 2.0, r * 2.0)
        gdiplus.GdipDrawLine(gfx, pen, cx, cy - 0.3, cx, cy + 2.6)
        gdiplus.GdipDeletePen(pen)
        brush = ctypes.c_void_p()
        gdiplus.GdipCreateSolidFill(_argb(THEME["accent"]), ctypes.byref(brush))
        gdiplus.GdipFillEllipse(gfx, brush, cx - 0.85, cy - 3.1, 1.7, 1.7)
        gdiplus.GdipDeleteBrush(brush)
    else:
        pen = _make_round_pen(THEME["muted"], 1.35)
        r = 5.0
        gdiplus.GdipDrawEllipse(gfx, pen, cx - r, cy - r, r * 2.0, r * 2.0)
        gdiplus.GdipDrawLine(gfx, pen, cx, cy - 0.3, cx, cy + 2.6)
        gdiplus.GdipDeletePen(pen)
        brush = ctypes.c_void_p()
        gdiplus.GdipCreateSolidFill(_argb(THEME["muted"]), ctypes.byref(brush))
        gdiplus.GdipFillEllipse(gfx, brush, cx - 0.85, cy - 3.1, 1.7, 1.7)
        gdiplus.GdipDeleteBrush(brush)


class NavBar:
    HEIGHT = THEME["height"]

    def __init__(
        self,
        parent_hwnd: int,
        width: int,
        initial_url: str,
        on_back,
        on_forward,
        on_reload,
        on_stop,
        on_navigate,
        on_menu=None,
        on_downloads=None,
        on_history_menu=None,
        url_resolver=None,
        url_formatter=None,
    ):
        _ensure_init()
        self.parent_hwnd = int(parent_hwnd)
        self.width = max(200, int(width))
        self.height = self.HEIGHT
        self.url = initial_url or ""
        self.is_loading = False
        self.can_go_back = False
        self.can_go_forward = False
        self.dl_active = False
        self.dl_percent = 0
        self.dl_done_badge = False
        self.url_focused = False
        self.hover_btn = -1  # 0=back, 1=forward, 2=reload/stop, 3=menu (⋮), 4=downloads (↓)
        self._tracking_mouse = False
        self.visible = True

        self._on_back = on_back
        self._on_forward = on_forward
        self._on_reload = on_reload
        self._on_stop = on_stop
        self._on_navigate = on_navigate
        self._on_menu = on_menu
        self._on_downloads = on_downloads
        self._on_history_menu = on_history_menu
        self._url_resolver = url_resolver
        self._url_formatter = url_formatter

        self.bg_brush = gdi32.CreateSolidBrush(_rgb_to_colorref(THEME["bg"]))
        self.url_brush = gdi32.CreateSolidBrush(_rgb_to_colorref(THEME["url_bg"]))
        self.border_brush = gdi32.CreateSolidBrush(_rgb_to_colorref(THEME["border"]))
        self.btn_font = gdi32.CreateFontW(-16, 0, 0, 0, 400, 0, 0, 0, 1, 0, 0, CLEARTYPE_QUALITY, 0, THEME["font"])
        self.url_font = gdi32.CreateFontW(-14, 0, 0, 0, 400, 0, 0, 0, 1, 0, 0, CLEARTYPE_QUALITY, 0, THEME["font"])
        self.lock_font = gdi32.CreateFontW(-13, 0, 0, 0, 600, 0, 0, 0, 1, 0, 0, CLEARTYPE_QUALITY, 0, "Segoe UI Symbol")

        hinst = kernel32.GetModuleHandleW(None)
        self.hwnd = user32.CreateWindowExW(
            0, NAVBAR_CLASS, "", WS_CHILD | WS_VISIBLE | WS_CLIPCHILDREN,
            0, 0, self.width, self.height,
            self.parent_hwnd, None, hinst, None,
        )
        _bars_by_hwnd[int(self.hwnd)] = self

        # Input nativo EDIT dentro de la píldora de URL
        self.edit_hwnd = user32.CreateWindowExW(
            0, "EDIT", self.url, WS_CHILD | WS_VISIBLE | ES_LEFT | ES_AUTOHSCROLL,
            0, 0, 100, 20,
            self.hwnd, None, hinst, None,
        )
        user32.SendMessageW(self.edit_hwnd, WM_SETFONT, self.url_font, 1)
        self._old_edit_proc = user32.SetWindowLongPtrW(self.edit_hwnd, GWLP_WNDPROC, _EDIT_WNDPROC_REF)
        _edits_by_hwnd[int(self.edit_hwnd)] = self

        self._btn_rects = []
        self._pill_rect = (0, 0, 0, 0)
        self._lock_rect = (0, 0, 0, 0)
        self._layout()

    def _layout(self):
        bx = 8
        by = (self.height - 28) // 2
        menu_x = max(bx + 212, self.width - 36)
        dl_x = menu_x - 32
        self._btn_rects = [
            (bx, by, bx + 28, by + 28),
            (bx + 32, by, bx + 60, by + 28),
            (bx + 64, by, bx + 92, by + 28),
            (menu_x, by, menu_x + 28, by + 28),
            (dl_x, by, dl_x + 28, by + 28),
        ]
        pill_x = bx + 102
        pill_y = 6
        pill_r = max(pill_x + 80, dl_x - 8)
        pill_b = self.height - 7
        self._pill_rect = (pill_x, pill_y, pill_r, pill_b)
        self._lock_rect = (pill_x + 8, pill_y, pill_x + 28, pill_b)

        edit_x = pill_x + 30
        edit_w = max(40, pill_r - edit_x - 10)
        edit_h = 18
        edit_y = pill_y + (pill_b - pill_y - edit_h) // 2 + 1
        user32.SetWindowPos(self.edit_hwnd, None, edit_x, edit_y, edit_w, edit_h, SWP_NOZORDER | SWP_NOACTIVATE)

    def resize(self, width: int):
        self.width = max(200, int(width))
        user32.SetWindowPos(self.hwnd, None, 0, 0, self.width, self.height, SWP_NOZORDER | SWP_NOACTIVATE)
        self._layout()
        user32.InvalidateRect(self.hwnd, None, False)

    def set_visible(self, visible: bool):
        self.visible = bool(visible)
        user32.ShowWindow(self.hwnd, SW_SHOW if self.visible else SW_HIDE)

    def set_url(self, url: str):
        self.url = url or ""
        if not self.url_focused:
            user32.SetWindowTextW(self.edit_hwnd, self.url)
        user32.InvalidateRect(self.hwnd, None, False)

    def set_loading(self, loading: bool):
        loading = bool(loading)
        if loading != self.is_loading:
            self.is_loading = loading
            user32.InvalidateRect(self.hwnd, None, False)

    def set_nav_state(self, can_back: bool, can_fwd: bool):
        cb, cf = bool(can_back), bool(can_fwd)
        if cb != self.can_go_back or cf != self.can_go_forward:
            self.can_go_back = cb
            self.can_go_forward = cf
            user32.InvalidateRect(self.hwnd, None, False)

    def set_download_state(self, active: bool, percent: int = 0, done_badge: bool = False):
        a, p, d = bool(active), max(0, min(100, int(percent or 0))), bool(done_badge)
        if (a, p, d) != (self.dl_active, self.dl_percent, self.dl_done_badge):
            self.dl_active = a
            self.dl_percent = p
            self.dl_done_badge = d
            user32.InvalidateRect(self.hwnd, None, False)

    def get_downloads_anchor(self) -> tuple[int, int]:
        if len(self._btn_rects) >= 5:
            _x0, _y0, x1, y1 = self._btn_rects[4]
            return x1, y1 + 4
        return self.width - 40, self.height

    def _is_btn_enabled(self, idx: int) -> bool:
        if idx == 0:
            return self.can_go_back
        if idx == 1:
            return self.can_go_forward
        return True

    def focus_url(self):
        user32.SetFocus(self.edit_hwnd)
        user32.SendMessageW(self.edit_hwnd, EM_SETSEL, 0, -1)

    def _submit_url(self):
        length = user32.GetWindowTextLengthW(self.edit_hwnd)
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(self.edit_hwnd, buf, length + 1)
        target = self._url_resolver(buf.value) if self._url_resolver else normalize_url(buf.value)
        if target:
            display = self._url_formatter(target) if self._url_formatter else target
            self.url = display
            user32.SetWindowTextW(self.edit_hwnd, display)
            user32.SetFocus(self.parent_hwnd)
            if self._on_navigate:
                self._on_navigate(target)
        else:
            user32.SetWindowTextW(self.edit_hwnd, self.url)
            user32.SetFocus(self.parent_hwnd)

    def _hit_btn(self, mx: int, my: int) -> int:
        for i, (x0, y0, x1, y1) in enumerate(self._btn_rects):
            if x0 <= mx < x1 and y0 <= my < y1:
                return i
        return -1

    def _paint(self):
        ps = PAINTSTRUCT()
        hdc = user32.BeginPaint(self.hwnd, ctypes.byref(ps))
        mem_dc = gdi32.CreateCompatibleDC(hdc)
        mem_bmp = gdi32.CreateCompatibleBitmap(hdc, self.width, self.height)
        old_bmp = gdi32.SelectObject(mem_dc, mem_bmp)
        old_font = gdi32.SelectObject(mem_dc, self.btn_font)

        try:
            full = wintypes.RECT(0, 0, self.width, self.height)
            user32.FillRect(mem_dc, ctypes.byref(full), self.bg_brush)

            # Línea divisora inferior de 1 px
            bot = wintypes.RECT(0, self.height - 1, self.width, self.height)
            user32.FillRect(mem_dc, ctypes.byref(bot), self.border_brush)

            # Dibujar píldora de URL, hover y todos los íconos vectoriales con GDI+
            if gdiplus is not None:
                gfx = ctypes.c_void_p()
                gdiplus.GdipCreateFromHDC(mem_dc, ctypes.byref(gfx))
                gdiplus.GdipSetSmoothingMode(gfx, 4)

                if self.hover_btn >= 0 and self._is_btn_enabled(self.hover_btn):
                    x0, y0, x1, y1 = self._btn_rects[self.hover_btn]
                    p = _make_round_path(float(x0), float(y0), float(x1 - x0), float(y1 - y0), 6.0)
                    b = ctypes.c_void_p()
                    gdiplus.GdipCreateSolidFill(_argb(THEME["hover"]), ctypes.byref(b))
                    gdiplus.GdipFillPath(gfx, b, p)
                    gdiplus.GdipDeleteBrush(b)
                    gdiplus.GdipDeletePath(p)

                px0, py0, px1, py1 = self._pill_rect
                pp = _make_round_path(float(px0), float(py0), float(px1 - px0), float(py1 - py0), 7.0)
                pb = ctypes.c_void_p()
                gdiplus.GdipCreateSolidFill(_argb(THEME["url_bg"]), ctypes.byref(pb))
                gdiplus.GdipFillPath(gfx, pb, pp)
                gdiplus.GdipDeleteBrush(pb)

                pen = ctypes.c_void_p()
                bcol = THEME["accent"] if self.url_focused else THEME["border"]
                gdiplus.GdipCreatePen1(_argb(bcol), 1.0, 2, ctypes.byref(pen))
                gdiplus.GdipDrawPath(gfx, pen, pp)
                gdiplus.GdipDeletePen(pen)
                gdiplus.GdipDeletePath(pp)

                # Íconos vectoriales nítidos (estilo Lucide/Fluent)
                for i, (x0, y0, x1, y1) in enumerate(self._btn_rects):
                    cx, cy = (x0 + x1) * 0.5, (y0 + y1) * 0.5
                    icon_col = THEME["text"] if self._is_btn_enabled(i) else THEME["disabled"]
                    if i == 0:
                        _draw_arrow_icon(gfx, cx, cy, -1, icon_col)
                    elif i == 1:
                        _draw_arrow_icon(gfx, cx, cy, 1, icon_col)
                    elif i == 2:
                        if self.is_loading:
                            _draw_stop_icon(gfx, cx, cy, icon_col)
                        else:
                            _draw_reload_icon(gfx, cx, cy, icon_col)
                    elif i == 3:
                        _draw_dots_icon(gfx, cx, cy, icon_col)
                    elif i == 4:
                        _draw_download_icon(gfx, cx, cy, icon_col, self.dl_active, self.dl_percent, self.dl_done_badge)

                lx0, ly0, lx1, ly1 = self._lock_rect
                _draw_lock_icon(gfx, (lx0 + lx1) * 0.5, (ly0 + ly1) * 0.5, self.url)
                gdiplus.GdipDeleteGraphics(gfx)

            gdi32.BitBlt(hdc, 0, 0, self.width, self.height, mem_dc, 0, 0, SRCCOPY)
        finally:
            gdi32.SelectObject(mem_dc, old_font)
            gdi32.SelectObject(mem_dc, old_bmp)
            gdi32.DeleteObject(mem_bmp)
            gdi32.DeleteDC(mem_dc)
            user32.EndPaint(self.hwnd, ctypes.byref(ps))

    def _cleanup(self):
        _bars_by_hwnd.pop(int(self.hwnd), None)
        _edits_by_hwnd.pop(int(self.edit_hwnd), None)
        for obj in (self.bg_brush, self.url_brush, self.border_brush, self.btn_font, self.url_font, self.lock_font):
            if obj:
                gdi32.DeleteObject(obj)


def _bar_wndproc(hwnd, msg, wparam, lparam):
    bar = _bars_by_hwnd.get(int(hwnd))
    if bar is not None:
        if msg == WM_ERASEBKGND:
            return 1
        if msg == WM_PAINT:
            bar._paint()
            return 0
        if msg == WM_CTLCOLOREDIT:
            gdi32.SetTextColor(wparam, _rgb_to_colorref(THEME["text"]))
            gdi32.SetBkColor(wparam, _rgb_to_colorref(THEME["url_bg"]))
            return bar.url_brush
        if msg == WM_MOUSEMOVE:
            if not bar._tracking_mouse:
                tme = TRACKMOUSEEVENT(ctypes.sizeof(TRACKMOUSEEVENT), TME_LEAVE, hwnd, 0)
                user32.TrackMouseEvent(ctypes.byref(tme))
                bar._tracking_mouse = True
            mx = ctypes.c_short(lparam & 0xFFFF).value
            my = ctypes.c_short((lparam >> 16) & 0xFFFF).value
            hit = bar._hit_btn(mx, my)
            if hit != bar.hover_btn:
                bar.hover_btn = hit
                user32.InvalidateRect(hwnd, None, False)
            return 0
        if msg == WM_MOUSELEAVE:
            bar._tracking_mouse = False
            if bar.hover_btn != -1:
                bar.hover_btn = -1
                user32.InvalidateRect(hwnd, None, False)
            return 0
        if msg == WM_LBUTTONUP:
            mx = ctypes.c_short(lparam & 0xFFFF).value
            my = ctypes.c_short((lparam >> 16) & 0xFFFF).value
            hit = bar._hit_btn(mx, my)
            if hit == 0 and bar.can_go_back and bar._on_back:
                bar._on_back()
            elif hit == 1 and bar.can_go_forward and bar._on_forward:
                bar._on_forward()
            elif hit == 2:
                if bar.is_loading and bar._on_stop:
                    bar._on_stop()
                elif bar._on_reload:
                    bar._on_reload()
            elif hit == 3 and bar._on_menu:
                x0, _y0, x1, y1 = bar._btn_rects[3]
                bar._on_menu(x1, y1 + 4)
            elif hit == 4 and bar._on_downloads:
                bar.dl_done_badge = False
                user32.InvalidateRect(hwnd, None, False)
                x0, _y0, x1, y1 = bar._btn_rects[4]
                bar._on_downloads(x1, y1 + 4)
            return 0
        if msg == WM_RBUTTONUP:
            mx = ctypes.c_short(lparam & 0xFFFF).value
            my = ctypes.c_short((lparam >> 16) & 0xFFFF).value
            hit = bar._hit_btn(mx, my)
            if hit in (0, 1) and bar._is_btn_enabled(hit) and bar._on_history_menu:
                x0, _y0, _x1, y1 = bar._btn_rects[hit]
                bar._on_history_menu("back" if hit == 0 else "forward", x0, y1 + 4)
            return 0
        if msg == WM_NCDESTROY:
            bar._cleanup()
            return 0
    return user32.DefWindowProcW(hwnd, msg, wparam, lparam)


def _edit_wndproc(hwnd, msg, wparam, lparam):
    bar = _edits_by_hwnd.get(int(hwnd))
    if bar is not None:
        if msg == WM_SETFOCUS:
            bar.url_focused = True
            user32.InvalidateRect(bar.hwnd, None, False)
        elif msg == WM_KILLFOCUS:
            bar.url_focused = False
            user32.SetWindowTextW(bar.edit_hwnd, bar.url)
            user32.InvalidateRect(bar.hwnd, None, False)
        elif msg == WM_KEYDOWN:
            if wparam == VK_RETURN:
                bar._submit_url()
                return 0
            if wparam == VK_ESCAPE:
                user32.SetWindowTextW(bar.edit_hwnd, bar.url)
                user32.SetFocus(bar.parent_hwnd)
                return 0
            if wparam == ord("A") and (user32.GetKeyState(0x11) & 0x8000):  # Ctrl+A
                user32.SendMessageW(hwnd, EM_SETSEL, 0, -1)
                return 0
        elif msg == WM_CHAR and wparam in (VK_RETURN, VK_ESCAPE):
            return 0  # Evita el beep de Windows al presionar Enter/Esc
        return user32.CallWindowProcW(bar._old_edit_proc, hwnd, msg, wparam, lparam)
    return user32.DefWindowProcW(hwnd, msg, wparam, lparam)


def _fmt_bytes(n: int) -> str:
    if not n or n <= 0:
        return "0 B"
    v = float(n)
    for unit in ("B", "KB", "MB", "GB"):
        if v < 1024.0 or unit == "GB":
            return f"{int(v)} {unit}" if unit == "B" else f"{v:.1f} {unit}"
        v /= 1024.0
    return f"{v:.1f} GB"


def _fmt_speed_kbps(kbps: float) -> str:
    if not kbps or kbps <= 0:
        return ""
    if kbps >= 1000.0:
        return f"{kbps / 1000.0:.1f} Mbps"
    return f"{int(round(kbps))} Kbps"


class DownloadsPopup:
    """Overlay oscuro flotante de descargas (se abre al iniciar descarga o clic en ↓)."""

    WIDTH = 368
    HEADER_H = 40
    ROW_H = 62
    PAD = 8

    def __init__(self, parent_hwnd: int, anchor_x: int, anchor_y: int, items: list,
                 on_open_all, on_cancel, on_open_folder, on_open_file=None, activate: bool = False):
        _ensure_init()
        self.parent_hwnd = int(parent_hwnd)
        self.items = list(items[:4])
        self._on_open_all = on_open_all
        self._on_cancel = on_cancel
        self._on_open_folder = on_open_folder
        self._on_open_file = on_open_file
        self._closed = False
        self._hover_key = None  # "all" | ("row", idx) | ("btn", idx, kind)
        self._tracking_mouse = False
        self._all_rect = (0, 0, 0, 0)
        self._row_rects = []
        self._action_rects = []

        self.bg_brush = gdi32.CreateSolidBrush(_rgb_to_colorref(THEME["bg"]))
        self.title_font = gdi32.CreateFontW(-14, 0, 0, 0, 600, 0, 0, 0, 1, 0, 0, CLEARTYPE_QUALITY, 0, THEME["font"])
        self.name_font = gdi32.CreateFontW(-13, 0, 0, 0, 500, 0, 0, 0, 1, 0, 0, CLEARTYPE_QUALITY, 0, THEME["font"])
        self.sub_font = gdi32.CreateFontW(-12, 0, 0, 0, 400, 0, 0, 0, 1, 0, 0, CLEARTYPE_QUALITY, 0, THEME["font"])
        self.btn_small_font = gdi32.CreateFontW(-11, 0, 0, 0, 600, 0, 0, 0, 1, 0, 0, CLEARTYPE_QUALITY, 0, THEME["font"])

        self.height = self._calc_height()
        pt = wintypes.POINT(int(anchor_x), int(anchor_y))
        user32.ClientToScreen(self.parent_hwnd, ctypes.byref(pt))
        self.x = max(8, pt.x - self.WIDTH)
        self.y = pt.y

        hinst = kernel32.GetModuleHandleW(None)
        self.hwnd = user32.CreateWindowExW(
            WS_EX_TOPMOST | WS_EX_TOOLWINDOW,
            DOWNLOADS_POPUP_CLASS, "",
            WS_POPUP | WS_VISIBLE,
            self.x, self.y, self.WIDTH, self.height,
            self.parent_hwnd, None, hinst, None,
        )
        _dl_popups_by_hwnd[int(self.hwnd)] = self
        user32.ShowWindow(self.hwnd, SW_SHOW if activate else SW_SHOWNOACTIVATE)
        user32.InvalidateRect(self.hwnd, None, False)

    def _calc_height(self) -> int:
        rows = max(1, len(self.items))
        return self.HEADER_H + rows * self.ROW_H + self.PAD

    def update_items(self, items: list):
        if self._closed:
            return
        self.items = list(items[:4])
        new_h = self._calc_height()
        if new_h != self.height:
            self.height = new_h
            user32.SetWindowPos(self.hwnd, None, self.x, self.y, self.WIDTH, self.height, SWP_NOZORDER | SWP_NOACTIVATE)
        user32.InvalidateRect(self.hwnd, None, False)

    def close(self):
        if self._closed:
            return
        self._closed = True
        hwnd = self.hwnd
        _dl_popups_by_hwnd.pop(int(hwnd), None)
        user32.DestroyWindow(hwnd)

    def _hit_test(self, mx: int, my: int):
        ax0, ay0, ax1, ay1 = self._all_rect
        if ax0 <= mx <= ax1 and ay0 <= my <= ay1:
            return "all"
        for rect, idx, kind, _val in self._action_rects:
            rx0, ry0, rx1, ry1 = rect
            if rx0 <= mx <= rx1 and ry0 <= my <= ry1:
                return ("btn", idx, kind)
        for rect, idx, _val in self._row_rects:
            rx0, ry0, rx1, ry1 = rect
            if rx0 <= mx <= rx1 and ry0 <= my <= ry1:
                return ("row", idx)
        return None

    def _draw_pill_btn(self, gfx, rect, fill_rgb: int, border_rgb: int, radius: float = 6.0):
        x0, y0, x1, y1 = rect
        p = _make_round_path(float(x0), float(y0), float(x1 - x0), float(y1 - y0), radius)
        b = ctypes.c_void_p()
        gdiplus.GdipCreateSolidFill(_argb(fill_rgb), ctypes.byref(b))
        gdiplus.GdipFillPath(gfx, b, p)
        gdiplus.GdipDeleteBrush(b)
        pen = ctypes.c_void_p()
        gdiplus.GdipCreatePen1(_argb(border_rgb), 1.0, 2, ctypes.byref(pen))
        gdiplus.GdipDrawPath(gfx, pen, p)
        gdiplus.GdipDeletePen(pen)
        gdiplus.GdipDeletePath(p)

    def _paint(self):
        ps = PAINTSTRUCT()
        hdc = user32.BeginPaint(self.hwnd, ctypes.byref(ps))
        mem_dc = gdi32.CreateCompatibleDC(hdc)
        mem_bmp = gdi32.CreateCompatibleBitmap(hdc, self.WIDTH, self.height)
        old_bmp = gdi32.SelectObject(mem_dc, mem_bmp)
        old_font = gdi32.SelectObject(mem_dc, self.title_font)

        try:
            full = wintypes.RECT(0, 0, self.WIDTH, self.height)
            user32.FillRect(mem_dc, ctypes.byref(full), self.bg_brush)

            self._all_rect = (self.WIDTH - 90, 8, self.WIDTH - 12, self.HEADER_H - 8)
            self._row_rects = []
            self._action_rects = []

            # Precalcular geometría de filas y botones
            row_metas = []
            for idx, d in enumerate(self.items):
                ry = self.HEADER_H + idx * self.ROW_H
                st = d.get("state", "")
                can_open = bool(d.get("full_path") and d.get("exists") and st == "complete")
                row_rect = (6, ry + 3, self.WIDTH - 6, ry + self.ROW_H - 2)
                if can_open:
                    self._row_rects.append((row_rect, idx, d.get("full_path", "")))
                btns = []
                if st == "in_progress" and d.get("live"):
                    r_cancel = (self.WIDTH - 76, ry + 11, self.WIDTH - 14, ry + 33)
                    btns.append((r_cancel, "cancel", "Cancelar", 0xFF7B72, d.get("id", 0)))
                    self._action_rects.append((r_cancel, idx, "cancel", d.get("id", 0)))
                    text_right = self.WIDTH - 84
                elif can_open:
                    r_dir = (self.WIDTH - 68, ry + 11, self.WIDTH - 14, ry + 33)
                    r_open = (self.WIDTH - 122, ry + 11, self.WIDTH - 74, ry + 33)
                    btns.append((r_open, "launch", "Abrir", THEME["accent"], d.get("full_path", "")))
                    btns.append((r_dir, "open", "Carpeta", THEME["text"], d.get("full_path", "")))
                    self._action_rects.append((r_open, idx, "launch", d.get("full_path", "")))
                    self._action_rects.append((r_dir, idx, "open", d.get("full_path", "")))
                    text_right = self.WIDTH - 130
                else:
                    text_right = self.WIDTH - 16
                row_metas.append((idx, d, ry, row_rect, btns, text_right, can_open))

            if gdiplus is not None:
                gfx = ctypes.c_void_p()
                gdiplus.GdipCreateFromHDC(mem_dc, ctypes.byref(gfx))
                gdiplus.GdipSetSmoothingMode(gfx, 4)

                # Borde exterior 1px
                p = _make_round_path(0.5, 0.5, float(self.WIDTH - 1), float(self.height - 1), 8.0)
                pen = ctypes.c_void_p()
                gdiplus.GdipCreatePen1(_argb(THEME["border"]), 1.0, 2, ctypes.byref(pen))
                gdiplus.GdipDrawPath(gfx, pen, p)
                gdiplus.GdipDeletePen(pen)
                gdiplus.GdipDeletePath(p)

                # Botón "Ver todo ›" en header
                all_hov = (self._hover_key == "all")
                self._draw_pill_btn(gfx, self._all_rect, THEME["hover"] if all_hov else THEME["bg"], THEME["accent"] if all_hov else THEME["border"], 6.0)

                # Separador header
                sep_pen = ctypes.c_void_p()
                gdiplus.GdipCreatePen1(_argb(THEME["border"]), 1.0, 2, ctypes.byref(sep_pen))
                gdiplus.GdipDrawLine(gfx, sep_pen, 10.0, float(self.HEADER_H), float(self.WIDTH - 10), float(self.HEADER_H))
                gdiplus.GdipDeletePen(sep_pen)

                # Filas, botones reales y barras de progreso
                for idx, d, ry, row_rect, btns, _tr, can_open in row_metas:
                    if can_open and self._hover_key == ("row", idx):
                        rx0, ry0, rx1, ry1 = row_rect
                        rp = _make_round_path(float(rx0), float(ry0), float(rx1 - rx0), float(ry1 - ry0), 7.0)
                        rb = ctypes.c_void_p()
                        gdiplus.GdipCreateSolidFill(_argb(0x161A26), ctypes.byref(rb))
                        gdiplus.GdipFillPath(gfx, rb, rp)
                        gdiplus.GdipDeleteBrush(rb)
                        gdiplus.GdipDeletePath(rp)

                    for brect, bkind, _blbl, bcol, _bval in btns:
                        is_hov = (self._hover_key == ("btn", idx, bkind))
                        fill = THEME["hover"] if is_hov else 0x161A26
                        bdr = bcol if is_hov else THEME["border"]
                        self._draw_pill_btn(gfx, brect, fill, bdr, 6.0)

                    bx0, by0, bw, bh = 14.0, float(ry + self.ROW_H - 11), float(self.WIDTH - 28), 4.0
                    bg_p = _make_round_path(bx0, by0, bw, bh, 2.0)
                    bg_b = ctypes.c_void_p()
                    gdiplus.GdipCreateSolidFill(_argb(THEME["url_bg"]), ctypes.byref(bg_b))
                    gdiplus.GdipFillPath(gfx, bg_b, bg_p)
                    gdiplus.GdipDeleteBrush(bg_b)
                    gdiplus.GdipDeletePath(bg_p)

                    st = d.get("state", "")
                    pct = max(0, min(100, int(d.get("percent", 0))))
                    fill_w = bw * (pct / 100.0)
                    if fill_w >= 2.0:
                        fcol = THEME["secure"] if st == "complete" else (THEME["accent"] if st == "in_progress" else THEME["muted"])
                        fg_p = _make_round_path(bx0, by0, fill_w, bh, 2.0)
                        fg_b = ctypes.c_void_p()
                        gdiplus.GdipCreateSolidFill(_argb(fcol), ctypes.byref(fg_b))
                        gdiplus.GdipFillPath(gfx, fg_b, fg_p)
                        gdiplus.GdipDeleteBrush(fg_b)
                        gdiplus.GdipDeletePath(fg_p)

                gdiplus.GdipDeleteGraphics(gfx)

            gdi32.SetBkMode(mem_dc, TRANSPARENT)
            # Header
            gdi32.SelectObject(mem_dc, self.title_font)
            gdi32.SetTextColor(mem_dc, _rgb_to_colorref(THEME["text"]))
            r_hdr = wintypes.RECT(14, 0, self.WIDTH - 100, self.HEADER_H)
            user32.DrawTextW(mem_dc, "Descargas", -1, ctypes.byref(r_hdr), DT_LEFT | DT_VCENTER | DT_SINGLELINE)

            gdi32.SelectObject(mem_dc, self.btn_small_font)
            gdi32.SetTextColor(mem_dc, _rgb_to_colorref(THEME["accent"]))
            r_all = wintypes.RECT(*self._all_rect)
            user32.DrawTextW(mem_dc, "Ver todo ›", -1, ctypes.byref(r_all), DT_CENTER | DT_VCENTER | DT_SINGLELINE)

            if not self.items:
                gdi32.SelectObject(mem_dc, self.sub_font)
                gdi32.SetTextColor(mem_dc, _rgb_to_colorref(THEME["muted"]))
                r_empty = wintypes.RECT(14, self.HEADER_H, self.WIDTH - 14, self.height - self.PAD)
                user32.DrawTextW(mem_dc, "Sin descargas recientes", -1, ctypes.byref(r_empty), DT_CENTER | DT_VCENTER | DT_SINGLELINE)
            else:
                for idx, d, ry, _row_rect, btns, text_right, _can_open in row_metas:
                    gdi32.SelectObject(mem_dc, self.name_font)
                    gdi32.SetTextColor(mem_dc, _rgb_to_colorref(THEME["text"]))
                    r_name = wintypes.RECT(14, ry + 8, text_right, ry + 26)
                    user32.DrawTextW(mem_dc, d.get("name", "Archivo"), -1, ctypes.byref(r_name),
                                     DT_LEFT | DT_VCENTER | DT_SINGLELINE | DT_END_ELLIPSIS)

                    st = d.get("state", "")
                    if st == "in_progress":
                        spd = _fmt_speed_kbps(float(d.get("speed_kbps", 0.0)))
                        tot = int(d.get("total_bytes", 0))
                        recv = int(d.get("received_bytes", 0))
                        sz = f"{_fmt_bytes(recv)} / {_fmt_bytes(tot)}" if tot > 0 else _fmt_bytes(recv)
                        parts = [f"{d.get('percent', 0)}%"]
                        if spd:
                            parts.append(spd)
                        parts.append(sz)
                        sub = " · ".join(parts)
                        sub_col = THEME["accent"]
                    elif st == "complete":
                        sub = f"Completada · {_fmt_bytes(int(d.get('total_bytes', 0) or d.get('received_bytes', 0)))}"
                        sub_col = THEME["secure"]
                    else:
                        sub = "Cancelada" if st == "canceled" else "Interrumpida"
                        sub_col = THEME["muted"]

                    gdi32.SelectObject(mem_dc, self.sub_font)
                    gdi32.SetTextColor(mem_dc, _rgb_to_colorref(sub_col))
                    r_sub = wintypes.RECT(14, ry + 27, text_right, ry + 44)
                    user32.DrawTextW(mem_dc, sub, -1, ctypes.byref(r_sub),
                                     DT_LEFT | DT_VCENTER | DT_SINGLELINE | DT_END_ELLIPSIS)

                    gdi32.SelectObject(mem_dc, self.btn_small_font)
                    for brect, _bkind, blbl, bcol, _bval in btns:
                        gdi32.SetTextColor(mem_dc, _rgb_to_colorref(bcol))
                        r_btn = wintypes.RECT(*brect)
                        user32.DrawTextW(mem_dc, blbl, -1, ctypes.byref(r_btn), DT_CENTER | DT_VCENTER | DT_SINGLELINE)

            gdi32.BitBlt(hdc, 0, 0, self.WIDTH, self.height, mem_dc, 0, 0, SRCCOPY)
        finally:
            gdi32.SelectObject(mem_dc, old_font)
            gdi32.SelectObject(mem_dc, old_bmp)
            gdi32.DeleteObject(mem_bmp)
            gdi32.DeleteDC(mem_dc)
            user32.EndPaint(self.hwnd, ctypes.byref(ps))

    def _cleanup(self):
        _dl_popups_by_hwnd.pop(int(self.hwnd), None)
        for obj in (self.bg_brush, self.title_font, self.name_font, self.sub_font, self.btn_small_font):
            if obj:
                gdi32.DeleteObject(obj)


def _dl_popup_wndproc(hwnd, msg, wparam, lparam):
    pop = _dl_popups_by_hwnd.get(int(hwnd))
    if pop is not None:
        if msg == WM_ERASEBKGND:
            return 1
        if msg == WM_PAINT:
            pop._paint()
            return 0
        if msg == WM_ACTIVATE and (wparam & 0xFFFF) == 0:
            pop.close()
            return 0
        if msg == WM_KEYDOWN and wparam == VK_ESCAPE:
            pop.close()
            return 0
        if msg == WM_MOUSEMOVE:
            if not pop._tracking_mouse:
                tme = TRACKMOUSEEVENT(ctypes.sizeof(TRACKMOUSEEVENT), TME_LEAVE, hwnd, 0)
                user32.TrackMouseEvent(ctypes.byref(tme))
                pop._tracking_mouse = True
            mx = ctypes.c_short(lparam & 0xFFFF).value
            my = ctypes.c_short((lparam >> 16) & 0xFFFF).value
            hit = pop._hit_test(mx, my)
            if hit != pop._hover_key:
                pop._hover_key = hit
                user32.InvalidateRect(hwnd, None, False)
            return 0
        if msg == WM_MOUSELEAVE:
            pop._tracking_mouse = False
            if pop._hover_key is not None:
                pop._hover_key = None
                user32.InvalidateRect(hwnd, None, False)
            return 0
        if msg == WM_LBUTTONUP:
            mx = ctypes.c_short(lparam & 0xFFFF).value
            my = ctypes.c_short((lparam >> 16) & 0xFFFF).value
            ax0, ay0, ax1, ay1 = pop._all_rect
            if ax0 <= mx <= ax1 and ay0 <= my <= ay1:
                pop.close()
                if pop._on_open_all:
                    pop._on_open_all()
                return 0
            for (rx0, ry0, rx1, ry1), _idx, kind, val in pop._action_rects:
                if rx0 <= mx <= rx1 and ry0 <= my <= ry1:
                    if kind == "cancel" and pop._on_cancel:
                        pop._on_cancel(val)
                    elif kind == "open" and pop._on_open_folder:
                        pop.close()
                        pop._on_open_folder(val)
                    elif kind == "launch" and pop._on_open_file:
                        pop.close()
                        pop._on_open_file(val)
                    return 0
            for (rx0, ry0, rx1, ry1), _idx, val in pop._row_rects:
                if rx0 <= mx <= rx1 and ry0 <= my <= ry1:
                    pop.close()
                    if pop._on_open_file:
                        pop._on_open_file(val)
                    return 0
            return 0
        if msg == WM_NCDESTROY:
            pop._cleanup()
            return 0
    return user32.DefWindowProcW(hwnd, msg, wparam, lparam)


_BAR_WNDPROC_REF = WNDPROC(_bar_wndproc)
_EDIT_WNDPROC_REF = WNDPROC(_edit_wndproc)
_DL_POPUP_WNDPROC_REF = WNDPROC(_dl_popup_wndproc)
