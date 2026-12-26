"""
context_menu.py (Win32) - Menú contextual oscuro custom con GDI+ (antialiasing),
lerp deslizante en el hover (60 fps), fade-in y armado dinámico según contexto.

Edita `THEME` o `build_menu_items()` abajo para personalizar colores y opciones.
Si borras este archivo, testCEF.py cae automáticamente al menú nativo Alloy.
"""
import ctypes
from ctypes import wintypes

# --- Tema y medidas (edita esto para personalizar el look al instante) ---
THEME = {
    "bg":         0x13161F,  # #13161f fondo del menú
    "hover":      0x222738,  # #222738 píldora de hover
    "accent":     0x79B8FF,  # #79b8ff barrita lateral azul
    "border":     0x262B3D,  # #262b3d borde y separadores
    "text":       0xE6EDF3,  # #e6edf3 texto normal
    "shortcut":   0x7B849B,  # #7b849b atajos a la derecha
    "disabled":   0x4F5666,  # #4f5666 ítems deshabilitados
    "font":       "Segoe UI",
    "font_size":  15,
    "width":      272,
    "item_h":     32,
    "sep_h":      9,
    "pad_x":      6,
    "pad_y":      6,
    "pill_r":     6.0,
}

# --- Win32 / GDI32 / GDI+ / DWM (instancias aisladas para no pisar argtypes globales) ---
user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
try:
    dwmapi = ctypes.WinDLL("dwmapi")
except OSError:
    dwmapi = None
try:
    gdiplus = ctypes.WinDLL("gdiplus")
except OSError:
    gdiplus = None

LRESULT = ctypes.c_ssize_t
WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)

CS_DROPSHADOW = 0x00020000
WS_POPUP = 0x80000000
WS_CLIPSIBLINGS = 0x04000000
WS_EX_TOPMOST = 0x00000008
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_LAYERED = 0x00080000
LWA_ALPHA = 0x00000002
SW_SHOW = 5
IDC_ARROW = 32512

WM_ACTIVATE = 0x0006
WM_PAINT = 0x000F
WM_ERASEBKGND = 0x0014
WM_KEYDOWN = 0x0100
WM_TIMER = 0x0113
WM_MOUSEMOVE = 0x0200
WM_LBUTTONUP = 0x0202
WM_RBUTTONUP = 0x0205
WM_MOUSELEAVE = 0x02A3
WM_NCDESTROY = 0x0082
WA_INACTIVE = 0

VK_ESCAPE = 0x1B
VK_RETURN = 0x0D
VK_UP = 0x26
VK_DOWN = 0x28

TRANSPARENT = 1
CLEARTYPE_QUALITY = 5
DT_LEFT = 0x00000000
DT_RIGHT = 0x00000002
DT_VCENTER = 0x00000004
DT_SINGLELINE = 0x00000020
SRCCOPY = 0x00CC0020
TME_LEAVE = 0x00000002
MONITOR_DEFAULTTONEAREST = 2
CF_UNICODETEXT = 13
GMEM_MOVEABLE = 0x0002

DWMWA_USE_IMMERSIVE_DARK_MODE = 20
DWMWA_WINDOW_CORNER_PREFERENCE = 33
DWMWA_BORDER_COLOR = 34
DWMWCP_ROUND = 2


def _rgb_to_colorref(rgb: int) -> int:
    r = (rgb >> 16) & 0xFF
    g = (rgb >> 8) & 0xFF
    b = rgb & 0xFF
    return (b << 16) | (g << 8) | r


def _argb(rgb: int, alpha: int = 255) -> int:
    return ((max(0, min(255, int(alpha))) & 0xFF) << 24) | (rgb & 0xFFFFFF)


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


class MONITORINFO(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT),
        ("rcWork", wintypes.RECT), ("dwFlags", wintypes.DWORD),
    ]


class GdiplusStartupInput(ctypes.Structure):
    _fields_ = [
        ("GdiplusVersion", ctypes.c_uint32),
        ("DebugEventCallback", ctypes.c_void_p),
        ("SuppressBackgroundThread", wintypes.BOOL),
        ("SuppressExternalCodecs", wintypes.BOOL),
    ]


# Signatures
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
user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
user32.DestroyWindow.argtypes = [wintypes.HWND]
user32.SetForegroundWindow.argtypes = [wintypes.HWND]
user32.SetLayeredWindowAttributes.argtypes = [wintypes.HWND, wintypes.DWORD, ctypes.c_ubyte, wintypes.DWORD]
user32.InvalidateRect.argtypes = [wintypes.HWND, ctypes.c_void_p, wintypes.BOOL]
user32.BeginPaint.argtypes = [wintypes.HWND, ctypes.POINTER(PAINTSTRUCT)]
user32.BeginPaint.restype = wintypes.HDC
user32.EndPaint.argtypes = [wintypes.HWND, ctypes.POINTER(PAINTSTRUCT)]
user32.FillRect.argtypes = [wintypes.HDC, ctypes.POINTER(wintypes.RECT), wintypes.HBRUSH]
user32.DrawTextW.argtypes = [wintypes.HDC, wintypes.LPCWSTR, ctypes.c_int, ctypes.POINTER(wintypes.RECT), wintypes.UINT]
user32.ClientToScreen.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.POINT)]
user32.SetTimer.argtypes = [wintypes.HWND, ctypes.c_size_t, wintypes.UINT, ctypes.c_void_p]
user32.SetTimer.restype = ctypes.c_size_t
user32.KillTimer.argtypes = [wintypes.HWND, ctypes.c_size_t]
user32.TrackMouseEvent.argtypes = [ctypes.POINTER(TRACKMOUSEEVENT)]
user32.LoadCursorW.argtypes = [wintypes.HINSTANCE, ctypes.c_void_p]
user32.LoadCursorW.restype = wintypes.HANDLE
user32.MonitorFromPoint.argtypes = [wintypes.POINT, wintypes.DWORD]
user32.MonitorFromPoint.restype = wintypes.HANDLE
user32.GetMonitorInfoW.argtypes = [wintypes.HANDLE, ctypes.POINTER(MONITORINFO)]
user32.OpenClipboard.argtypes = [wintypes.HWND]
user32.SetClipboardData.argtypes = [wintypes.UINT, wintypes.HANDLE]
user32.SetClipboardData.restype = wintypes.HANDLE

kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
kernel32.GetModuleHandleW.restype = wintypes.HMODULE
kernel32.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
kernel32.GlobalAlloc.restype = wintypes.HGLOBAL
kernel32.GlobalLock.argtypes = [wintypes.HGLOBAL]
kernel32.GlobalLock.restype = ctypes.c_void_p
kernel32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]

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
    gdiplus.GdipCreatePath.argtypes = [ctypes.c_int, ctypes.POINTER(ctypes.c_void_p)]
    gdiplus.GdipDeletePath.argtypes = [ctypes.c_void_p]
    gdiplus.GdipAddPathArc.argtypes = [ctypes.c_void_p, ctypes.c_float, ctypes.c_float, ctypes.c_float, ctypes.c_float, ctypes.c_float, ctypes.c_float]
    gdiplus.GdipClosePathFigure.argtypes = [ctypes.c_void_p]
    gdiplus.GdipFillPath.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p]
    gdiplus.GdipFillRectangle.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_float, ctypes.c_float, ctypes.c_float, ctypes.c_float]


def copy_to_clipboard(text: str):
    if not text:
        return
    data = (text + "\0").encode("utf-16-le")
    if not user32.OpenClipboard(None):
        return
    try:
        user32.EmptyClipboard()
        hmem = kernel32.GlobalAlloc(GMEM_MOVEABLE, len(data))
        if hmem:
            ptr = kernel32.GlobalLock(hmem)
            if ptr:
                ctypes.memmove(ptr, data, len(data))
                kernel32.GlobalUnlock(hmem)
                user32.SetClipboardData(CF_UNICODETEXT, hmem)
    finally:
        user32.CloseClipboard()


# --- Armador dinámico de ítems según contexto ---
def build_menu_items(win, info: dict, open_popup_fn) -> list:
    """Construye los ítems del menú según dónde ocurrió el clic derecho."""
    items = []
    link_url = info.get("link_url", "")
    src_url = info.get("src_url", "")
    is_editable = bool(info.get("is_editable", False))
    has_selection = bool(info.get("selection_text", ""))

    def sep():
        if items and items[-1] is not None:
            items.append(None)

    def add(label, shortcut="", enabled=True, action=None):
        items.append({"label": label, "shortcut": shortcut, "enabled": enabled, "action": action})

    if link_url:
        add("Abrir en nueva ventana", "", True, lambda u=link_url: open_popup_fn(u))
        add("Copiar dirección del enlace", "", True, lambda u=link_url: copy_to_clipboard(u))
        sep()

    if src_url and src_url != link_url:
        add("Abrir imagen en nueva ventana", "", True, lambda u=src_url: open_popup_fn(u))
        add("Copiar dirección de imagen", "", True, lambda u=src_url: copy_to_clipboard(u))
        sep()

    add("Atrás", "Alt+←", bool(info.get("can_go_back")), win.view.back)
    add("Adelante", "Alt+→", bool(info.get("can_go_forward")), win.view.forward)
    add("Recargar", "Ctrl+R", True, win.view.reload)
    sep()

    if is_editable:
        add("Cortar", "Ctrl+X", has_selection, win.view.cut)
        add("Copiar", "Ctrl+C", has_selection, win.view.copy)
        add("Pegar", "Ctrl+V", True, win.view.paste)
        add("Seleccionar todo", "Ctrl+A", True, win.view.select_all)
        sep()
    elif has_selection:
        add("Copiar", "Ctrl+C", True, win.view.copy)
        sep()

    add("Imprimir...", "Ctrl+P", True, win.view.print_page)
    add("Ver código fuente", "Ctrl+U", True, win.view.view_source)

    if items and items[-1] is None:
        items.pop()
    return items


# --- Renderer Win32 + GDI+ con lerp y fade-in ---
MENU_CLASS = "CEFSimpleDarkPopupMenu"
_class_registered = False
_gdip_token = ctypes.c_size_t(0)
_active_menus = {}
_current_menu = None


def _ensure_init():
    global _class_registered
    if gdiplus is not None and _gdip_token.value == 0:
        si = GdiplusStartupInput(1, None, False, False)
        gdiplus.GdiplusStartup(ctypes.byref(_gdip_token), ctypes.byref(si), None)
    if not _class_registered:
        wc = WNDCLASSEXW()
        wc.cbSize = ctypes.sizeof(WNDCLASSEXW)
        wc.style = CS_DROPSHADOW
        wc.lpfnWndProc = _MENU_WNDPROC_REF
        wc.hInstance = kernel32.GetModuleHandleW(None)
        wc.hCursor = user32.LoadCursorW(None, ctypes.c_void_p(IDC_ARROW))
        wc.lpszClassName = MENU_CLASS
        user32.RegisterClassExW(ctypes.byref(wc))
        _class_registered = True


def _fill_rounded_rect(gfx, argb: int, x: float, y: float, w: float, h: float, r: float):
    if gdiplus is None or w <= 0 or h <= 0:
        return
    d = min(r * 2.0, w, h)
    path = ctypes.c_void_p()
    brush = ctypes.c_void_p()
    gdiplus.GdipCreatePath(0, ctypes.byref(path))
    gdiplus.GdipAddPathArc(path, x, y, d, d, 180.0, 90.0)
    gdiplus.GdipAddPathArc(path, x + w - d, y, d, d, 270.0, 90.0)
    gdiplus.GdipAddPathArc(path, x + w - d, y + h - d, d, d, 0.0, 90.0)
    gdiplus.GdipAddPathArc(path, x, y + h - d, d, d, 90.0, 90.0)
    gdiplus.GdipClosePathFigure(path)
    gdiplus.GdipCreateSolidFill(argb, ctypes.byref(brush))
    gdiplus.GdipFillPath(gfx, brush, path)
    gdiplus.GdipDeleteBrush(brush)
    gdiplus.GdipDeletePath(path)


class DarkPopupMenu:
    ANIM_TIMER_ID = 1

    def __init__(self, owner_hwnd: int, screen_x: int, screen_y: int, items: list):
        self.items = items
        self.width = THEME["width"]
        self.rects = []
        self.hover_idx = -1
        self.hover_y = None
        self.hover_alpha = 0.0
        self.win_alpha = 0.0
        self._tracking_mouse = False
        self._closed = False

        # Calcular layout vertical dinámico
        y = THEME["pad_y"]
        for it in self.items:
            h = THEME["sep_h"] if it is None else THEME["item_h"]
            self.rects.append((y, y + h))
            y += h
        self.height = y + THEME["pad_y"]

        # Ajustar posición dentro del área visible del monitor
        pt = wintypes.POINT(screen_x, screen_y)
        mon = user32.MonitorFromPoint(pt, MONITOR_DEFAULTTONEAREST)
        mi = MONITORINFO()
        mi.cbSize = ctypes.sizeof(MONITORINFO)
        if user32.GetMonitorInfoW(mon, ctypes.byref(mi)):
            wa = mi.rcWork
            if screen_x + self.width > wa.right:
                screen_x = max(wa.left, screen_x - self.width)
            if screen_y + self.height > wa.bottom:
                screen_y = max(wa.top, screen_y - self.height)

        self.font = gdi32.CreateFontW(
            -THEME["font_size"], 0, 0, 0, 400, 0, 0, 0, 1, 0, 0, CLEARTYPE_QUALITY, 0, THEME["font"]
        )
        self.bg_brush = gdi32.CreateSolidBrush(_rgb_to_colorref(THEME["bg"]))
        self.sep_brush = gdi32.CreateSolidBrush(_rgb_to_colorref(THEME["border"]))

        self.hwnd = user32.CreateWindowExW(
            WS_EX_TOPMOST | WS_EX_TOOLWINDOW | WS_EX_LAYERED,
            MENU_CLASS, "", WS_POPUP | WS_CLIPSIBLINGS,
            screen_x, screen_y, self.width, self.height,
            owner_hwnd, None, kernel32.GetModuleHandleW(None), None,
        )
        _active_menus[int(self.hwnd)] = self

        if dwmapi is not None:
            dwmapi.DwmSetWindowAttribute.argtypes = [wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]
            for attr, val in (
                (DWMWA_USE_IMMERSIVE_DARK_MODE, 1),
                (DWMWA_WINDOW_CORNER_PREFERENCE, DWMWCP_ROUND),
                (DWMWA_BORDER_COLOR, _rgb_to_colorref(THEME["border"])),
            ):
                v = ctypes.c_int(val)
                dwmapi.DwmSetWindowAttribute(self.hwnd, attr, ctypes.byref(v), ctypes.sizeof(v))

        user32.SetLayeredWindowAttributes(self.hwnd, 0, 0, LWA_ALPHA)
        user32.ShowWindow(self.hwnd, SW_SHOW)
        user32.SetForegroundWindow(self.hwnd)
        user32.SetTimer(self.hwnd, self.ANIM_TIMER_ID, 16, None)

    def _hit_test(self, my: int) -> int:
        for i, (y0, y1) in enumerate(self.rects):
            if y0 <= my < y1:
                it = self.items[i]
                return i if (it is not None and it["enabled"]) else -1
        return -1

    def _step_anim(self):
        dirty = False
        if self.win_alpha < 254.5:
            self.win_alpha += (255.0 - self.win_alpha) * 0.42
            if self.win_alpha > 253.5:
                self.win_alpha = 255.0
            user32.SetLayeredWindowAttributes(self.hwnd, 0, int(self.win_alpha), LWA_ALPHA)

        target_alpha = 255.0 if self.hover_idx >= 0 else 0.0
        if abs(target_alpha - self.hover_alpha) > 1.0:
            self.hover_alpha += (target_alpha - self.hover_alpha) * 0.35
            dirty = True
        elif self.hover_alpha != target_alpha:
            self.hover_alpha = target_alpha
            dirty = True

        if self.hover_idx >= 0:
            target_y = float(self.rects[self.hover_idx][0])
            if self.hover_y is None:
                self.hover_y = target_y
                dirty = True
            elif abs(target_y - self.hover_y) > 0.35:
                self.hover_y += (target_y - self.hover_y) * 0.38
                dirty = True
            elif self.hover_y != target_y:
                self.hover_y = target_y
                dirty = True

        if dirty:
            user32.InvalidateRect(self.hwnd, None, False)

    def _paint(self):
        ps = PAINTSTRUCT()
        hdc = user32.BeginPaint(self.hwnd, ctypes.byref(ps))
        mem_dc = gdi32.CreateCompatibleDC(hdc)
        mem_bmp = gdi32.CreateCompatibleBitmap(hdc, self.width, self.height)
        old_bmp = gdi32.SelectObject(mem_dc, mem_bmp)
        old_font = gdi32.SelectObject(mem_dc, self.font)

        try:
            full = wintypes.RECT(0, 0, self.width, self.height)
            user32.FillRect(mem_dc, ctypes.byref(full), self.bg_brush)

            # Hover deslizante con antialiasing GDI+ + barrita lateral azul
            if gdiplus is not None and self.hover_y is not None and self.hover_alpha > 1.0:
                gfx = ctypes.c_void_p()
                gdiplus.GdipCreateFromHDC(mem_dc, ctypes.byref(gfx))
                gdiplus.GdipSetSmoothingMode(gfx, 4)  # SmoothingModeAntiAlias
                px = float(THEME["pad_x"])
                pw = float(self.width - THEME["pad_x"] * 2)
                ph = float(THEME["item_h"] - 2)
                py = self.hover_y + 1.0
                _fill_rounded_rect(gfx, _argb(THEME["hover"], self.hover_alpha), px, py, pw, ph, THEME["pill_r"])
                _fill_rounded_rect(gfx, _argb(THEME["accent"], self.hover_alpha), px + 2.0, py + 5.0, 3.0, ph - 10.0, 1.5)
                gdiplus.GdipDeleteGraphics(gfx)

            gdi32.SetBkMode(mem_dc, TRANSPARENT)
            for i, it in enumerate(self.items):
                y0, y1 = self.rects[i]
                if it is None:
                    sy = (y0 + y1) // 2
                    srect = wintypes.RECT(THEME["pad_x"] + 8, sy, self.width - THEME["pad_x"] - 8, sy + 1)
                    user32.FillRect(mem_dc, ctypes.byref(srect), self.sep_brush)
                    continue

                trect = wintypes.RECT(THEME["pad_x"] + 14, y0, self.width - THEME["pad_x"] - 14, y1)
                color = THEME["text"] if it["enabled"] else THEME["disabled"]
                gdi32.SetTextColor(mem_dc, _rgb_to_colorref(color))
                user32.DrawTextW(mem_dc, it["label"], -1, ctypes.byref(trect), DT_LEFT | DT_VCENTER | DT_SINGLELINE)

                if it["shortcut"]:
                    sc_color = THEME["shortcut"] if it["enabled"] else THEME["disabled"]
                    gdi32.SetTextColor(mem_dc, _rgb_to_colorref(sc_color))
                    user32.DrawTextW(mem_dc, it["shortcut"], -1, ctypes.byref(trect), DT_RIGHT | DT_VCENTER | DT_SINGLELINE)

            gdi32.BitBlt(hdc, 0, 0, self.width, self.height, mem_dc, 0, 0, SRCCOPY)
        finally:
            gdi32.SelectObject(mem_dc, old_font)
            gdi32.SelectObject(mem_dc, old_bmp)
            gdi32.DeleteObject(mem_bmp)
            gdi32.DeleteDC(mem_dc)
            user32.EndPaint(self.hwnd, ctypes.byref(ps))

    def _move_selection(self, delta: int):
        enabled = [i for i, it in enumerate(self.items) if it is not None and it["enabled"]]
        if not enabled:
            return
        if self.hover_idx not in enabled:
            self.hover_idx = enabled[0] if delta > 0 else enabled[-1]
        else:
            pos = enabled.index(self.hover_idx)
            self.hover_idx = enabled[(pos + delta) % len(enabled)]
        user32.InvalidateRect(self.hwnd, None, False)

    def _trigger(self, idx: int):
        action = None
        if 0 <= idx < len(self.items):
            it = self.items[idx]
            if it is not None and it["enabled"]:
                action = it["action"]
        self.close()
        if action:
            action()

    def close(self):
        global _current_menu
        if self._closed:
            return
        self._closed = True
        if _current_menu is self:
            _current_menu = None
        user32.KillTimer(self.hwnd, self.ANIM_TIMER_ID)
        user32.DestroyWindow(self.hwnd)

    def _cleanup(self):
        _active_menus.pop(int(self.hwnd), None)
        if self.font:
            gdi32.DeleteObject(self.font)
            self.font = None
        if self.bg_brush:
            gdi32.DeleteObject(self.bg_brush)
            self.bg_brush = None
        if self.sep_brush:
            gdi32.DeleteObject(self.sep_brush)
            self.sep_brush = None


def _menu_wndproc(hwnd, msg, wparam, lparam):
    menu = _active_menus.get(int(hwnd))
    if menu is not None:
        if msg == WM_ERASEBKGND:
            return 1
        if msg == WM_PAINT:
            menu._paint()
            return 0
        if msg == WM_TIMER and wparam == DarkPopupMenu.ANIM_TIMER_ID:
            menu._step_anim()
            return 0
        if msg == WM_MOUSEMOVE:
            if not menu._tracking_mouse:
                tme = TRACKMOUSEEVENT(ctypes.sizeof(TRACKMOUSEEVENT), TME_LEAVE, hwnd, 0)
                user32.TrackMouseEvent(ctypes.byref(tme))
                menu._tracking_mouse = True
            my = ctypes.c_short((lparam >> 16) & 0xFFFF).value
            idx = menu._hit_test(my)
            if idx != menu.hover_idx:
                menu.hover_idx = idx
                user32.InvalidateRect(hwnd, None, False)
            return 0
        if msg == WM_MOUSELEAVE:
            menu._tracking_mouse = False
            if menu.hover_idx != -1:
                menu.hover_idx = -1
                user32.InvalidateRect(hwnd, None, False)
            return 0
        if msg in (WM_LBUTTONUP, WM_RBUTTONUP):
            my = ctypes.c_short((lparam >> 16) & 0xFFFF).value
            menu._trigger(menu._hit_test(my))
            return 0
        if msg == WM_KEYDOWN:
            if wparam == VK_ESCAPE:
                menu.close()
            elif wparam == VK_UP:
                menu._move_selection(-1)
            elif wparam == VK_DOWN:
                menu._move_selection(1)
            elif wparam == VK_RETURN and menu.hover_idx >= 0:
                menu._trigger(menu.hover_idx)
            return 0
        if msg == WM_ACTIVATE and (wparam & 0xFFFF) == WA_INACTIVE:
            menu.close()
            return 0
        if msg == WM_NCDESTROY:
            menu._cleanup()
            return 0
    return user32.DefWindowProcW(hwnd, msg, wparam, lparam)


_MENU_WNDPROC_REF = WNDPROC(_menu_wndproc)


def show_context_menu(win, info: dict, open_popup_fn):
    """Punto de entrada llamado por cefsimple/win32/testCEF.py."""
    global _current_menu
    if not win or not win.view:
        return
    _ensure_init()
    if _current_menu is not None:
        _current_menu.close()

    items = build_menu_items(win, info, open_popup_fn)
    if not items:
        return

    pt = wintypes.POINT(int(info.get("x", 0)), int(info.get("y", 0)))
    user32.ClientToScreen(win.hwnd, ctypes.byref(pt))
    _current_menu = DarkPopupMenu(win.hwnd, pt.x, pt.y, items)
