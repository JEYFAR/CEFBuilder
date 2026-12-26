"""
navbar.py (wxPython) - Barra de navegación oscura vectorial para cefsimple/wx.
"""
import math
import urllib.parse
import wx

THEME = {
    "bg":       wx.Colour(0x13, 0x16, 0x1F),
    "url_bg":   wx.Colour(0x0D, 0x0F, 0x17),
    "hover":    wx.Colour(0x22, 0x27, 0x38),
    "pressed":  wx.Colour(0x2C, 0x33, 0x4A),
    "border":   wx.Colour(0x26, 0x2B, 0x3D),
    "accent":   wx.Colour(0x79, 0xB8, 0xFF),
    "text":     wx.Colour(0xE6, 0xED, 0xF3),
    "disabled": wx.Colour(0x43, 0x4B, 0x60),
    "muted":    wx.Colour(0x7B, 0x84, 0x9B),
    "secure":   wx.Colour(0x3F, 0xB9, 0x50),
    "height":   42,
}


def normalize_url(raw: str) -> str:
    text = (raw or "").strip()
    if not text or text.lower().startswith("chrome://"):
        return ""
    if text.startswith(("http://", "https://", "file://", "devtools://", "view-source:", "about:", "data:")):
        return text
    if " " not in text and ("." in text or text.startswith("localhost")):
        return "https://" + text
    return "https://www.google.com/search?q=" + urllib.parse.quote_plus(text)


class NavBar(wx.Panel):
    """Barra de navegación owner-drawn con iconos vectoriales anti-aliased."""

    def __init__(
        self,
        parent,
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
        super().__init__(parent, size=(-1, THEME["height"]), style=wx.NO_BORDER)
        self.SetMinSize((-1, THEME["height"]))
        self.SetBackgroundStyle(wx.BG_STYLE_PAINT)
        self.SetBackgroundColour(THEME["bg"])

        self._url = initial_url or ""
        self._is_loading = False
        self._can_back = False
        self._can_fwd = False
        self._dl_active = False
        self._dl_percent = 0
        self._dl_done_badge = False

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

        self._hover_btn = None
        self._pressed_btn = None
        self._url_focused = False
        self._btn_rects = {}
        self._pill_rect = wx.Rect(0, 0, 0, 0)
        self._lock_kind = "search"

        self.url_edit = wx.TextCtrl(
            self,
            value=self._url,
            style=wx.TE_PROCESS_ENTER | wx.BORDER_NONE,
        )
        self.url_edit.SetBackgroundColour(THEME["url_bg"])
        self.url_edit.SetForegroundColour(THEME["text"])
        font = wx.Font(
            10,
            wx.FONTFAMILY_SWISS,
            wx.FONTSTYLE_NORMAL,
            wx.FONTWEIGHT_NORMAL,
            False,
            "Segoe UI",
        )
        self.url_edit.SetFont(font)

        self.url_edit.Bind(wx.EVT_TEXT_ENTER, self._submit)
        self.url_edit.Bind(wx.EVT_SET_FOCUS, self._on_url_focus)
        self.url_edit.Bind(wx.EVT_KILL_FOCUS, self._on_url_blur)
        self.url_edit.Bind(wx.EVT_KEY_DOWN, self._on_url_key)

        self.Bind(wx.EVT_SIZE, self._on_size)
        self.Bind(wx.EVT_PAINT, self._on_paint)
        self.Bind(wx.EVT_MOTION, self._on_mouse_move)
        self.Bind(wx.EVT_LEAVE_WINDOW, self._on_mouse_leave)
        self.Bind(wx.EVT_LEFT_DOWN, self._on_left_down)
        self.Bind(wx.EVT_LEFT_UP, self._on_left_up)
        self.Bind(wx.EVT_RIGHT_UP, self._on_right_up)

        self._update_lock(self._url)
        self._layout_controls()

    # --- Layout ---

    def _layout_controls(self):
        w, h = self.GetClientSize()
        if w <= 0 or h <= 0:
            return
        btn_s = 28
        btn_y = (h - btn_s) // 2
        gap = 3
        x = 8
        self._btn_rects = {}
        for name in ("back", "fwd", "reload"):
            self._btn_rects[name] = wx.Rect(x, btn_y, btn_s, btn_s)
            x += btn_s + gap

        right_x = w - 8
        if self._on_menu:
            right_x -= btn_s
            self._btn_rects["menu"] = wx.Rect(right_x, btn_y, btn_s, btn_s)
            right_x -= gap
        if self._on_downloads:
            right_x -= btn_s
            self._btn_rects["downloads"] = wx.Rect(right_x, btn_y, btn_s, btn_s)
            right_x -= gap

        pill_x = x + 6
        pill_r = max(pill_x + 40, right_x - 6)
        pill_h = 28
        pill_y = (h - pill_h) // 2
        self._pill_rect = wx.Rect(pill_x, pill_y, max(40, pill_r - pill_x), pill_h)

        # Centrar el TextCtrl sin borde dentro de la pill (dejando hueco al ícono de candado)
        edit_x = self._pill_rect.x + 28
        edit_w = max(20, self._pill_rect.width - 38)
        edit_h = self.url_edit.GetBestSize().height
        if edit_h <= 0 or edit_h > pill_h - 4:
            edit_h = 18
        edit_y = pill_y + max(2, (pill_h - edit_h) // 2)
        self.url_edit.SetPosition((edit_x, edit_y))
        self.url_edit.SetSize((edit_w, edit_h))

    def _on_size(self, event):
        self._layout_controls()
        self.Refresh(False)
        event.Skip()

    # --- Hit-testing & mouse ---

    def _hit_button(self, pt: wx.Point):
        for name, rect in self._btn_rects.items():
            if rect.Contains(pt):
                return name
        return None

    def _is_enabled(self, name: str) -> bool:
        if name == "back":
            return self._can_back
        if name == "fwd":
            return self._can_fwd
        return True

    def _anchor_pos(self, name: str):
        rect = self._btn_rects.get(name)
        if not rect:
            return (8, THEME["height"])
        return (rect.x, rect.y + rect.height + 2)

    def _on_mouse_move(self, event):
        pt = event.GetPosition()
        hit = self._hit_button(pt)
        if hit and not self._is_enabled(hit):
            hit = None
        if hit != self._hover_btn:
            self._hover_btn = hit
            self.SetCursor(wx.Cursor(wx.CURSOR_HAND if hit else wx.CURSOR_ARROW))
            self.Refresh(False)
        elif self._pill_rect.Contains(pt) and not hit:
            self.SetCursor(wx.Cursor(wx.CURSOR_IBEAM))
        elif not hit:
            self.SetCursor(wx.Cursor(wx.CURSOR_ARROW))
        event.Skip()

    def _on_mouse_leave(self, event):
        if self._hover_btn is not None or self._pressed_btn is not None:
            self._hover_btn = None
            self._pressed_btn = None
            self.SetCursor(wx.Cursor(wx.CURSOR_ARROW))
            self.Refresh(False)
        event.Skip()

    def _on_left_down(self, event):
        pt = event.GetPosition()
        hit = self._hit_button(pt)
        if hit and self._is_enabled(hit):
            self._pressed_btn = hit
            self.Refresh(False)
        elif self._pill_rect.Contains(pt):
            self.url_edit.SetFocus()
        event.Skip()

    def _on_left_up(self, event):
        pt = event.GetPosition()
        hit = self._hit_button(pt)
        was_pressed = self._pressed_btn
        self._pressed_btn = None
        self.Refresh(False)

        if not hit or hit != was_pressed or not self._is_enabled(hit):
            event.Skip()
            return

        if hit == "back":
            self._on_back()
        elif hit == "fwd":
            self._on_forward()
        elif hit == "reload":
            if self._is_loading:
                self._on_stop()
            else:
                self._on_reload()
        elif hit == "downloads" and self._on_downloads:
            self._dl_done_badge = False
            self.Refresh(False)
            self._on_downloads(self._anchor_pos("downloads"))
        elif hit == "menu" and self._on_menu:
            self._on_menu(self._anchor_pos("menu"))
        event.Skip()

    def _on_right_up(self, event):
        pt = event.GetPosition()
        hit = self._hit_button(pt)
        if hit in ("back", "fwd") and self._on_history_menu and self._is_enabled(hit):
            direction = "back" if hit == "back" else "forward"
            self._on_history_menu(direction, self._anchor_pos(hit))
            return
        event.Skip()

    # --- URL input ---

    def _on_url_focus(self, event):
        self._url_focused = True
        wx.CallAfter(self.url_edit.SelectAll)
        self.Refresh(False)
        event.Skip()

    def _on_url_blur(self, event):
        self._url_focused = False
        self.Refresh(False)
        event.Skip()

    def _on_url_key(self, event):
        if event.GetKeyCode() == wx.WXK_ESCAPE:
            self.url_edit.SetValue(self._url)
            self.SetFocus()
            return
        event.Skip()

    def _update_lock(self, url: str):
        low = (url or "").lower()
        if not low:
            self._lock_kind = "search"
        elif low.startswith("https://"):
            self._lock_kind = "secure"
        elif "://" in low and not low.startswith(("http://", "file://", "data:")):
            self._lock_kind = "internal"
        else:
            self._lock_kind = "info"

    def _submit(self, _evt):
        raw = self.url_edit.GetValue()
        target = self._url_resolver(raw) if self._url_resolver else normalize_url(raw)
        if target:
            display = self._url_formatter(target) if self._url_formatter else target
            self._url = display
            self.url_edit.SetValue(display)
            self._update_lock(display)
            self.SetFocus()
            self.Refresh(False)
            self._on_navigate(target)
        else:
            self.url_edit.SetValue(self._url)
            self.SetFocus()

    # --- Public API ---

    def set_url(self, url: str):
        self._url = url or ""
        if self.FindFocus() is not self.url_edit:
            self.url_edit.SetValue(self._url)
        self._update_lock(self._url)
        self.Refresh(False)

    def set_loading(self, loading: bool):
        self._is_loading = bool(loading)
        self.Refresh(False)

    def set_nav_state(self, can_back: bool, can_fwd: bool):
        self._can_back = bool(can_back)
        self._can_fwd = bool(can_fwd)
        if self._hover_btn and not self._is_enabled(self._hover_btn):
            self._hover_btn = None
        self.Refresh(False)

    def set_download_state(self, active: bool, percent: int = 0, done_badge: bool = False):
        self._dl_active = bool(active)
        self._dl_percent = max(0, min(100, int(percent)))
        if active:
            self._dl_done_badge = False
        elif done_badge:
            self._dl_done_badge = True
        self.Refresh(False)

    def focus_url(self):
        self.url_edit.SetFocus()
        self.url_edit.SelectAll()

    # --- Painting (wx.GraphicsContext) ---

    def _make_pen(self, gc: wx.GraphicsContext, colour: wx.Colour, width: float = 1.6):
        pen = wx.Pen(colour, 1, wx.PENSTYLE_SOLID)
        pen.SetCap(wx.CAP_ROUND)
        pen.SetJoin(wx.JOIN_ROUND)
        return gc.CreatePen(wx.GraphicsPenInfo(colour).Width(width).Cap(wx.CAP_ROUND).Join(wx.JOIN_ROUND))

    def _on_paint(self, _event):
        dc = wx.AutoBufferedPaintDC(self)
        w, h = self.GetClientSize()
        if w <= 0 or h <= 0:
            return

        dc.SetBrush(wx.Brush(THEME["bg"]))
        dc.SetPen(wx.TRANSPARENT_PEN)
        dc.DrawRectangle(0, 0, w, h)

        gc = wx.GraphicsContext.Create(dc)
        if gc is None:
            return

        # Separador inferior 1px
        gc.SetPen(self._make_pen(gc, THEME["border"], 1.0))
        gc.StrokeLine(0, h - 0.5, w, h - 0.5)

        # Pill de URL
        pr = self._pill_rect
        if pr.width > 0 and pr.height > 0:
            gc.SetBrush(gc.CreateBrush(wx.Brush(THEME["url_bg"])))
            border_col = THEME["accent"] if self._url_focused else THEME["border"]
            gc.SetPen(self._make_pen(gc, border_col, 1.2 if self._url_focused else 1.0))
            gc.DrawRoundedRectangle(pr.x + 0.5, pr.y + 0.5, pr.width - 1.0, pr.height - 1.0, 7.0)
            self._draw_lock_icon(gc, pr.x + 14.0, pr.y + pr.height / 2.0)

        # Botones
        for name, rect in self._btn_rects.items():
            enabled = self._is_enabled(name)
            if enabled and (name == self._pressed_btn or name == self._hover_btn):
                fill = THEME["pressed"] if name == self._pressed_btn else THEME["hover"]
                gc.SetBrush(gc.CreateBrush(wx.Brush(fill)))
                gc.SetPen(wx.NullGraphicsPen)
                gc.DrawRoundedRectangle(rect.x, rect.y, rect.width, rect.height, 6.0)

            cx = rect.x + rect.width / 2.0
            cy = rect.y + rect.height / 2.0
            col = THEME["text"] if enabled else THEME["disabled"]

            if name == "back":
                self._draw_arrow(gc, cx, cy, col, left=True)
            elif name == "fwd":
                self._draw_arrow(gc, cx, cy, col, left=False)
            elif name == "reload":
                if self._is_loading:
                    self._draw_stop(gc, cx, cy, col)
                else:
                    self._draw_reload(gc, cx, cy, col)
            elif name == "downloads":
                self._draw_downloads(gc, cx, cy, col)
            elif name == "menu":
                self._draw_menu_dots(gc, cx, cy, col)

    def _draw_arrow(self, gc: wx.GraphicsContext, cx: float, cy: float, col: wx.Colour, left: bool):
        gc.SetPen(self._make_pen(gc, col, 1.65))
        s = -1.0 if left else 1.0
        gc.StrokeLine(cx - 5.2, cy, cx + 5.2, cy)
        path = gc.CreatePath()
        path.MoveToPoint(cx + s * 0.8, cy - 4.4)
        path.AddLineToPoint(cx + s * 5.2, cy)
        path.AddLineToPoint(cx + s * 0.8, cy + 4.4)
        gc.StrokePath(path)

    def _draw_reload(self, gc: wx.GraphicsContext, cx: float, cy: float, col: wx.Colour):
        gc.SetPen(self._make_pen(gc, col, 1.6))
        r = 5.2
        path = gc.CreatePath()
        path.AddArc(cx, cy, r, math.radians(-50), math.radians(240), True)
        gc.StrokePath(path)
        # Punta de flecha arriba a la derecha
        ax = cx + r * math.cos(math.radians(-50))
        ay = cy + r * math.sin(math.radians(-50))
        tip = gc.CreatePath()
        tip.MoveToPoint(ax - 3.6, ay - 0.6)
        tip.AddLineToPoint(ax + 0.4, ay + 0.2)
        tip.AddLineToPoint(ax - 0.2, ay - 3.8)
        gc.StrokePath(tip)

    def _draw_stop(self, gc: wx.GraphicsContext, cx: float, cy: float, col: wx.Colour):
        gc.SetPen(self._make_pen(gc, col, 1.7))
        d = 4.3
        gc.StrokeLine(cx - d, cy - d, cx + d, cy + d)
        gc.StrokeLine(cx + d, cy - d, cx - d, cy + d)

    def _draw_downloads(self, gc: wx.GraphicsContext, cx: float, cy: float, col: wx.Colour):
        icon_col = THEME["accent"] if self._dl_active else (THEME["secure"] if self._dl_done_badge else col)
        gc.SetPen(self._make_pen(gc, icon_col, 1.6))
        # Flecha hacia abajo
        gc.StrokeLine(cx, cy - 5.2, cx, cy + 2.2)
        p = gc.CreatePath()
        p.MoveToPoint(cx - 3.4, cy - 1.0)
        p.AddLineToPoint(cx, cy + 2.4)
        p.AddLineToPoint(cx + 3.4, cy - 1.0)
        gc.StrokePath(p)
        # Base bandeja
        gc.StrokeLine(cx - 4.6, cy + 5.0, cx + 4.6, cy + 5.0)

        if self._dl_active:
            r = 10.5
            gc.SetPen(self._make_pen(gc, THEME["border"], 1.8))
            bg_arc = gc.CreatePath()
            bg_arc.AddCircle(cx, cy, r)
            gc.StrokePath(bg_arc)
            sweep = max(0.08, self._dl_percent / 100.0) * 2.0 * math.pi
            gc.SetPen(self._make_pen(gc, THEME["accent"], 1.9))
            fg_arc = gc.CreatePath()
            fg_arc.AddArc(cx, cy, r, -math.pi / 2.0, -math.pi / 2.0 + sweep, True)
            gc.StrokePath(fg_arc)
        elif self._dl_done_badge:
            gc.SetBrush(gc.CreateBrush(wx.Brush(THEME["secure"])))
            gc.SetPen(wx.NullGraphicsPen)
            gc.DrawEllipse(cx + 4.0, cy - 9.0, 5.0, 5.0)

    def _draw_menu_dots(self, gc: wx.GraphicsContext, cx: float, cy: float, col: wx.Colour):
        gc.SetBrush(gc.CreateBrush(wx.Brush(col)))
        gc.SetPen(wx.NullGraphicsPen)
        for dy in (-4.6, 0.0, 4.6):
            gc.DrawEllipse(cx - 1.35, cy + dy - 1.35, 2.7, 2.7)

    def _draw_lock_icon(self, gc: wx.GraphicsContext, cx: float, cy: float):
        if self._lock_kind == "secure":
            gc.SetPen(self._make_pen(gc, THEME["secure"], 1.4))
            gc.SetBrush(wx.NullGraphicsBrush)
            # Arco del candado
            arch = gc.CreatePath()
            arch.AddArc(cx, cy - 1.4, 2.8, math.pi, 0.0, True)
            gc.StrokePath(arch)
            # Cuerpo del candado
            gc.DrawRoundedRectangle(cx - 4.0, cy - 1.2, 8.0, 6.2, 1.5)
        elif self._lock_kind == "internal":
            # Estrella/rombo azul para esquema interno
            gc.SetBrush(gc.CreateBrush(wx.Brush(THEME["accent"])))
            gc.SetPen(wx.NullGraphicsPen)
            p = gc.CreatePath()
            p.MoveToPoint(cx, cy - 5.2)
            p.AddLineToPoint(cx + 1.6, cy - 1.6)
            p.AddLineToPoint(cx + 5.2, cy)
            p.AddLineToPoint(cx + 1.6, cy + 1.6)
            p.AddLineToPoint(cx, cy + 5.2)
            p.AddLineToPoint(cx - 1.6, cy + 1.6)
            p.AddLineToPoint(cx - 5.2, cy)
            p.AddLineToPoint(cx - 1.6, cy - 1.6)
            p.CloseSubpath()
            gc.FillPath(p)
        elif self._lock_kind == "search":
            gc.SetPen(self._make_pen(gc, THEME["muted"], 1.45))
            gc.SetBrush(wx.NullGraphicsBrush)
            gc.DrawEllipse(cx - 4.4, cy - 4.4, 7.2, 7.2)
            gc.StrokeLine(cx + 1.8, cy + 1.8, cx + 4.8, cy + 4.8)
        else:
            gc.SetPen(self._make_pen(gc, THEME["muted"], 1.35))
            gc.SetBrush(wx.NullGraphicsBrush)
            gc.DrawEllipse(cx - 4.8, cy - 4.8, 9.6, 9.6)
            gc.StrokeLine(cx, cy - 0.5, cx, cy + 2.6)
            gc.SetBrush(gc.CreateBrush(wx.Brush(THEME["muted"])))
            gc.SetPen(wx.NullGraphicsPen)
            gc.DrawEllipse(cx - 0.85, cy - 3.2, 1.7, 1.7)


def _fmt_bytes(n: int) -> str:
    n = max(0, int(n or 0))
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024.0
    return f"{n:.1f} GB"


def _fmt_speed(kbps: float) -> str:
    kbps = float(kbps or 0.0)
    if kbps <= 0.1:
        return ""
    if kbps >= 1000.0:
        return f"{kbps / 1000.0:.2f} Mbps"
    return f"{kbps:.0f} Kbps"


class DownloadsPopup(wx.Frame):
    """Overlay flotante oscuro de descargas recientes (owner-drawn con wx.GraphicsContext)."""

    WIDTH = 360
    HEADER_H = 38
    ROW_H = 62
    PAD = 10

    def __init__(self, parent, on_open_all, on_cancel, on_open_folder, on_open_file):
        super().__init__(
            parent,
            style=wx.FRAME_NO_TASKBAR | wx.FRAME_FLOAT_ON_PARENT | wx.BORDER_NONE,
        )
        self.SetBackgroundStyle(wx.BG_STYLE_PAINT)
        self._on_open_all = on_open_all
        self._on_cancel = on_cancel
        self._on_open_folder = on_open_folder
        self._on_open_file = on_open_file
        self._items = []
        self._hit_targets = []  # [(wx.Rect, kind, payload)]
        self._hover_idx = -1

        self._font_title = wx.Font(10, wx.FONTFAMILY_SWISS, wx.FONTSTYLE_NORMAL, wx.FONTWEIGHT_SEMIBOLD, False, "Segoe UI")
        self._font_name = wx.Font(9, wx.FONTFAMILY_SWISS, wx.FONTSTYLE_NORMAL, wx.FONTWEIGHT_MEDIUM, False, "Segoe UI")
        self._font_small = wx.Font(8, wx.FONTFAMILY_SWISS, wx.FONTSTYLE_NORMAL, wx.FONTWEIGHT_NORMAL, False, "Segoe UI")

        self.Bind(wx.EVT_PAINT, self._on_paint)
        self.Bind(wx.EVT_MOTION, self._on_motion)
        self.Bind(wx.EVT_LEAVE_WINDOW, self._on_leave)
        self.Bind(wx.EVT_LEFT_UP, self._on_click)
        self.Bind(wx.EVT_ACTIVATE, self._on_activate)
        self.Bind(wx.EVT_KEY_DOWN, self._on_key)

    def _compute_height(self) -> int:
        count = min(4, len(self._items))
        if count == 0:
            return self.HEADER_H + 56
        return self.HEADER_H + self.PAD + count * (self.ROW_H + 6) + self.PAD - 6

    def update_items(self, items: list):
        self._items = list(items[:4]) if items else []
        self.SetSize((self.WIDTH, self._compute_height()))
        self._rebuild_hits()
        self.Refresh(False)

    def show_anchored(self, navbar: wx.Window, anchor_pos: tuple, activate: bool = True):
        self.SetSize((self.WIDTH, self._compute_height()))
        self._rebuild_hits()
        scr = navbar.ClientToScreen(wx.Point(int(anchor_pos[0]), int(anchor_pos[1])))
        x = scr.x - self.WIDTH + 30
        y = scr.y + 4
        disp_idx = wx.Display.GetFromPoint(scr)
        disp = wx.Display(disp_idx if disp_idx != wx.NOT_FOUND else 0)
        area = disp.GetClientArea()
        x = max(area.x + 8, min(x, area.x + area.width - self.WIDTH - 8))
        y = max(area.y + 8, min(y, area.y + area.height - self.GetSize().height - 8))
        self.SetPosition((x, y))
        if activate:
            self.Show()
            self.Raise()
        else:
            self.ShowWithoutActivating() if hasattr(self, "ShowWithoutActivating") else self.Show()
        self.Refresh(False)

    def _rebuild_hits(self):
        self._hit_targets = []
        w = self.WIDTH
        self._hit_targets.append((wx.Rect(w - 102, 8, 66, 22), "open_all", None))
        self._hit_targets.append((wx.Rect(w - 32, 8, 22, 22), "close", None))

        y = self.HEADER_H + self.PAD
        for d in self._items[:4]:
            state = d.get("state", "complete")
            exists = bool(d.get("exists", False))
            full_path = d.get("full_path") or ""
            dl_id = int(d.get("id") or 0)
            btn_y = y + 32
            if state == "in_progress":
                self._hit_targets.append((wx.Rect(w - self.PAD - 68, btn_y, 60, 22), "cancel", dl_id))
            elif state == "complete" and exists and full_path:
                self._hit_targets.append((wx.Rect(w - self.PAD - 122, btn_y, 52, 22), "open_file", full_path))
                self._hit_targets.append((wx.Rect(w - self.PAD - 66, btn_y, 58, 22), "open_folder", full_path))
            y += self.ROW_H + 6

    def _on_activate(self, event):
        if not event.GetActive():
            self.Hide()
        event.Skip()

    def _on_key(self, event):
        if event.GetKeyCode() == wx.WXK_ESCAPE:
            self.Hide()
            return
        event.Skip()

    def _on_motion(self, event):
        pt = event.GetPosition()
        hit = -1
        for i, (rc, _kind, _payload) in enumerate(self._hit_targets):
            if rc.Contains(pt):
                hit = i
                break
        if hit != self._hover_idx:
            self._hover_idx = hit
            self.SetCursor(wx.Cursor(wx.CURSOR_HAND if hit >= 0 else wx.CURSOR_ARROW))
            self.Refresh(False)
        event.Skip()

    def _on_leave(self, event):
        if self._hover_idx != -1:
            self._hover_idx = -1
            self.SetCursor(wx.Cursor(wx.CURSOR_ARROW))
            self.Refresh(False)
        event.Skip()

    def _on_click(self, event):
        pt = event.GetPosition()
        for rc, kind, payload in self._hit_targets:
            if rc.Contains(pt):
                if kind == "close":
                    self.Hide()
                elif kind == "open_all":
                    self.Hide()
                    if self._on_open_all:
                        self._on_open_all()
                elif kind == "cancel" and self._on_cancel:
                    self._on_cancel(payload)
                elif kind == "open_file":
                    self.Hide()
                    if self._on_open_file:
                        self._on_open_file(payload)
                elif kind == "open_folder":
                    self.Hide()
                    if self._on_open_folder:
                        self._on_open_folder(payload)
                return
        event.Skip()

    def _on_paint(self, _event):
        dc = wx.AutoBufferedPaintDC(self)
        w, h = self.GetClientSize()
        dc.SetBrush(wx.Brush(THEME["bg"]))
        dc.SetPen(wx.Pen(THEME["border"], 1))
        dc.DrawRectangle(0, 0, w, h)

        gc = wx.GraphicsContext.Create(dc)
        if gc is None:
            return

        # Separador bajo cabecera
        gc.SetPen(gc.CreatePen(wx.GraphicsPenInfo(THEME["border"]).Width(1.0)))
        gc.StrokeLine(1, self.HEADER_H, w - 1, self.HEADER_H)

        # Título
        gc.SetFont(self._font_title, THEME["text"])
        gc.DrawText("Descargas", 12, 10)

        # Botones de cabecera
        for idx in (0, 1):
            if idx < len(self._hit_targets):
                rc, kind, _ = self._hit_targets[idx]
                if self._hover_idx == idx:
                    gc.SetBrush(gc.CreateBrush(wx.Brush(THEME["hover"])))
                    gc.SetPen(wx.NullGraphicsPen)
                    gc.DrawRoundedRectangle(rc.x, rc.y, rc.width, rc.height, 5.0)
                if kind == "open_all":
                    gc.SetFont(self._font_small, THEME["accent"])
                    gc.DrawText("Ver todas", rc.x + 8, rc.y + 4)
                else:
                    gc.SetFont(self._font_title, THEME["text"] if self._hover_idx == idx else THEME["muted"])
                    gc.DrawText("×", rc.x + 6, rc.y + 1)

        if not self._items:
            gc.SetFont(self._font_small, THEME["muted"])
            tw, th = gc.GetTextExtent("Sin descargas recientes")
            gc.DrawText("Sin descargas recientes", (w - tw) / 2.0, self.HEADER_H + (h - self.HEADER_H - th) / 2.0)
            return

        card_bg = wx.Colour(0x18, 0x1C, 0x28)
        card_border = wx.Colour(0x22, 0x27, 0x38)
        btn_bg = wx.Colour(0x22, 0x27, 0x38)
        btn_hover = wx.Colour(0x2D, 0x35, 0x4C)
        cancel_bg = wx.Colour(0x2A, 0x1D, 0x24)
        cancel_fg = wx.Colour(0xF8, 0x51, 0x49)
        warn_fg = wx.Colour(0xD2, 0x99, 0x22)

        y = self.HEADER_H + self.PAD
        hit_cursor = 2
        for d in self._items[:4]:
            cx, cy, cw, ch = self.PAD, y, w - self.PAD * 2, self.ROW_H
            gc.SetBrush(gc.CreateBrush(wx.Brush(card_bg)))
            gc.SetPen(gc.CreatePen(wx.GraphicsPenInfo(card_border).Width(1.0)))
            gc.DrawRoundedRectangle(cx, cy, cw, ch, 7.0)

            name = (d.get("name") or "descarga").strip()
            if len(name) > 38:
                name = name[:35] + "..."
            gc.SetFont(self._font_name, THEME["text"])
            gc.DrawText(name, cx + 10, cy + 7)

            state = d.get("state", "complete")
            recv = int(d.get("received_bytes") or 0)
            total = int(d.get("total_bytes") or 0)
            pct = max(0, min(100, int(d.get("percent") or 0)))
            speed = _fmt_speed(d.get("speed_kbps", 0.0))

            if state == "in_progress":
                parts = [f"{pct}%"]
                if total > 0:
                    parts.append(f"{_fmt_bytes(recv)} / {_fmt_bytes(total)}")
                elif recv > 0:
                    parts.append(_fmt_bytes(recv))
                if speed:
                    parts.append(speed)
                meta = " · ".join(parts)
                meta_col = THEME["accent"]
            elif state == "complete":
                sz = _fmt_bytes(total or recv)
                meta = f"Completado · {sz}" if (total or recv) else "Completado"
                meta_col = THEME["secure"]
            elif state == "canceled":
                meta = "Cancelado"
                meta_col = cancel_fg
            else:
                meta = "Interrumpido"
                meta_col = warn_fg

            gc.SetFont(self._font_small, meta_col)
            gc.DrawText(meta, cx + 10, cy + 35)

            if state == "in_progress":
                bar_x, bar_y, bar_w = cx + 10, cy + 27, cw - 20
                gc.SetBrush(gc.CreateBrush(wx.Brush(THEME["url_bg"])))
                gc.SetPen(wx.NullGraphicsPen)
                gc.DrawRoundedRectangle(bar_x, bar_y, bar_w, 4.0, 2.0)
                fill_w = max(4.0, bar_w * (pct / 100.0))
                gc.SetBrush(gc.CreateBrush(wx.Brush(THEME["accent"])))
                gc.DrawRoundedRectangle(bar_x, bar_y, fill_w, 4.0, 2.0)

            # Pintar botones pill de esta fila
            n_btns = 1 if state == "in_progress" else (2 if (state == "complete" and d.get("exists") and d.get("full_path")) else 0)
            for _ in range(n_btns):
                if hit_cursor < len(self._hit_targets):
                    rc, kind, _ = self._hit_targets[hit_cursor]
                    hovered = (self._hover_idx == hit_cursor)
                    if kind == "cancel":
                        gc.SetBrush(gc.CreateBrush(wx.Brush(wx.Colour(0x3D, 0x22, 0x28) if hovered else cancel_bg)))
                        gc.SetPen(gc.CreatePen(wx.GraphicsPenInfo(cancel_fg if hovered else wx.Colour(0x4D, 0x26, 0x2B)).Width(1.0)))
                        gc.DrawRoundedRectangle(rc.x, rc.y, rc.width, rc.height, 5.0)
                        gc.SetFont(self._font_small, cancel_fg)
                        lbl = "Cancelar"
                    else:
                        gc.SetBrush(gc.CreateBrush(wx.Brush(btn_hover if hovered else btn_bg)))
                        gc.SetPen(gc.CreatePen(wx.GraphicsPenInfo(THEME["accent"] if hovered else THEME["pressed"]).Width(1.0)))
                        gc.DrawRoundedRectangle(rc.x, rc.y, rc.width, rc.height, 5.0)
                        gc.SetFont(self._font_small, THEME["text"])
                        lbl = "Abrir" if kind == "open_file" else "Carpeta"
                    tw, th = gc.GetTextExtent(lbl)
                    gc.DrawText(lbl, rc.x + (rc.width - tw) / 2.0, rc.y + (rc.height - th) / 2.0)
                    hit_cursor += 1

            y += self.ROW_H + 6
