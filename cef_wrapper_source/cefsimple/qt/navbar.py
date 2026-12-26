"""
navbar.py (Qt / PySide6) - Barra de navegación oscura vectorial para cefsimple/qt.
"""
import ctypes
import math
import os
import urllib.parse
from PySide6.QtCore import QPoint, QPointF, QRectF, QTimer, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

_user32 = None
if os.name == "nt":
    try:
        _user32 = ctypes.WinDLL("user32", use_last_error=True)
        _user32.GetFocus.restype = ctypes.c_void_p
        _user32.SetFocus.argtypes = [ctypes.c_void_p]
        _user32.SetFocus.restype = ctypes.c_void_p
    except OSError:
        _user32 = None

THEME = {
    "bg":       QColor("#13161f"),
    "url_bg":   QColor("#0d0f17"),
    "hover":    QColor("#222738"),
    "pressed":  QColor("#2c334a"),
    "border":   QColor("#262b3d"),
    "accent":   QColor("#79b8ff"),
    "text":     QColor("#e6edf3"),
    "disabled": QColor("#434b60"),
    "muted":    QColor("#7b849b"),
    "secure":   QColor("#3fb950"),
    "height":   42,
}

_QSS_BAR = """
QWidget#NavBar {
    background-color: #13161f;
    border-bottom: 1px solid #262b3d;
}
QWidget#UrlPill {
    background-color: #0d0f17;
    border: 1px solid #262b3d;
    border-radius: 7px;
}
QWidget#UrlPill[focused="true"] {
    border: 1px solid #79b8ff;
}
QLineEdit {
    background: transparent;
    color: #e6edf3;
    selection-background-color: #2b4c7e;
    selection-color: #ffffff;
    border: none;
    font-family: "Segoe UI";
    font-size: 13px;
}
"""


def normalize_url(raw: str) -> str:
    text = (raw or "").strip()
    if not text or text.lower().startswith("chrome://"):
        return ""
    if text.startswith(("http://", "https://", "file://", "devtools://", "view-source:", "about:", "data:")):
        return text
    if " " not in text and ("." in text or text.startswith("localhost")):
        return "https://" + text
    return "https://www.google.com/search?q=" + urllib.parse.quote_plus(text)


def _pen(color: QColor, width: float = 1.65) -> QPen:
    pen = QPen(color, width, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
    return pen


class _NavIconButton(QPushButton):
    """Botón plano con ícono vectorial dibujado con QPainter anti-aliased."""

    def __init__(self, kind: str, parent=None):
        super().__init__(parent)
        self._kind = kind
        self._hovered = False
        self._pressed = False
        self._loading = False
        self._dl_active = False
        self._dl_percent = 0
        self._dl_done_badge = False
        self.setFixedSize(28, 28)
        self.setFlat(True)
        self.setFocusPolicy(Qt.NoFocus)
        self.setCursor(Qt.PointingHandCursor)

    def set_loading(self, loading: bool):
        self._loading = bool(loading)
        self.update()

    def set_download_state(self, active: bool, percent: int = 0, done_badge: bool = False):
        self._dl_active = bool(active)
        self._dl_percent = max(0, min(100, int(percent)))
        if active:
            self._dl_done_badge = False
        elif done_badge:
            self._dl_done_badge = True
        self.update()

    def clear_done_badge(self):
        if self._dl_done_badge:
            self._dl_done_badge = False
            self.update()

    def enterEvent(self, event):
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._hovered = False
        self._pressed = False
        self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton and self.isEnabled():
            fw = QApplication.focusWidget()
            if isinstance(fw, QLineEdit):
                fw.clearFocus()
            self._pressed = True
            self.update()
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        self._pressed = False
        self.update()
        super().mouseReleaseEvent(event)

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        w, h = self.width(), self.height()
        enabled = self.isEnabled()

        if enabled and (self._pressed or self._hovered):
            fill = THEME["pressed"] if self._pressed else THEME["hover"]
            p.setPen(Qt.NoPen)
            p.setBrush(fill)
            p.drawRoundedRect(QRectF(0.0, 0.0, w, h), 6.0, 6.0)

        cx = w / 2.0
        cy = h / 2.0
        col = THEME["text"] if enabled else THEME["disabled"]

        if self._kind == "back":
            self._draw_arrow(p, cx, cy, col, left=True)
        elif self._kind == "fwd":
            self._draw_arrow(p, cx, cy, col, left=False)
        elif self._kind == "reload":
            if self._loading:
                self._draw_stop(p, cx, cy, col)
            else:
                self._draw_reload(p, cx, cy, col)
        elif self._kind == "downloads":
            self._draw_downloads(p, cx, cy, col)
        elif self._kind == "menu":
            self._draw_menu_dots(p, cx, cy, col)

        p.end()

    def _draw_arrow(self, p: QPainter, cx: float, cy: float, col: QColor, left: bool):
        p.setPen(_pen(col, 1.65))
        s = -1.0 if left else 1.0
        p.drawLine(QPointF(cx - 5.2, cy), QPointF(cx + 5.2, cy))
        path = QPainterPath()
        path.moveTo(cx + s * 0.8, cy - 4.4)
        path.lineTo(cx + s * 5.2, cy)
        path.lineTo(cx + s * 0.8, cy + 4.4)
        p.drawPath(path)

    def _draw_reload(self, p: QPainter, cx: float, cy: float, col: QColor):
        p.setPen(_pen(col, 1.6))
        p.setBrush(Qt.NoBrush)
        r = 5.2
        rect = QRectF(cx - r, cy - r, r * 2.0, r * 2.0)
        # Qt angles: 0° = 3 o'clock, counter-clockwise, in 1/16th degrees
        p.drawArc(rect, int(50 * 16), int(-290 * 16))
        # Punta de flecha arriba a la derecha (~50° en coordenadas matemáticas -> -50° en pantalla)
        ax = cx + r * math.cos(math.radians(-50))
        ay = cy + r * math.sin(math.radians(-50))
        tip = QPainterPath()
        tip.moveTo(ax - 3.6, ay - 0.6)
        tip.lineTo(ax + 0.4, ay + 0.2)
        tip.lineTo(ax - 0.2, ay - 3.8)
        p.drawPath(tip)

    def _draw_stop(self, p: QPainter, cx: float, cy: float, col: QColor):
        p.setPen(_pen(col, 1.7))
        d = 4.3
        p.drawLine(QPointF(cx - d, cy - d), QPointF(cx + d, cy + d))
        p.drawLine(QPointF(cx + d, cy - d), QPointF(cx - d, cy + d))

    def _draw_downloads(self, p: QPainter, cx: float, cy: float, col: QColor):
        icon_col = THEME["accent"] if self._dl_active else (THEME["secure"] if self._dl_done_badge else col)
        p.setPen(_pen(icon_col, 1.6))
        p.setBrush(Qt.NoBrush)
        p.drawLine(QPointF(cx, cy - 5.2), QPointF(cx, cy + 2.2))
        path = QPainterPath()
        path.moveTo(cx - 3.4, cy - 1.0)
        path.lineTo(cx, cy + 2.4)
        path.lineTo(cx + 3.4, cy - 1.0)
        p.drawPath(path)
        p.drawLine(QPointF(cx - 4.6, cy + 5.0), QPointF(cx + 4.6, cy + 5.0))

        if self._dl_active:
            r = 10.5
            rect = QRectF(cx - r, cy - r, r * 2.0, r * 2.0)
            p.setPen(_pen(THEME["border"], 1.8))
            p.drawEllipse(rect)
            sweep = max(0.08, self._dl_percent / 100.0) * 360.0
            p.setPen(_pen(THEME["accent"], 1.9))
            p.drawArc(rect, int(90 * 16), int(-sweep * 16))
        elif self._dl_done_badge:
            p.setPen(Qt.NoPen)
            p.setBrush(THEME["secure"])
            p.drawEllipse(QRectF(cx + 4.0, cy - 9.0, 5.0, 5.0))

    def _draw_menu_dots(self, p: QPainter, cx: float, cy: float, col: QColor):
        p.setPen(Qt.NoPen)
        p.setBrush(col)
        for dy in (-4.6, 0.0, 4.6):
            p.drawEllipse(QRectF(cx - 1.35, cy + dy - 1.35, 2.7, 2.7))


class _LockIcon(QWidget):
    """Ícono vectorial de protocolo/seguridad dentro de la pill de URL."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._kind = "search"
        self.setFixedSize(18, 18)

    def set_kind(self, kind: str):
        if kind != self._kind:
            self._kind = kind
            self.update()

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        cx = self.width() / 2.0
        cy = self.height() / 2.0

        if self._kind == "secure":
            p.setPen(_pen(THEME["secure"], 1.4))
            p.setBrush(Qt.NoBrush)
            p.drawArc(QRectF(cx - 2.8, cy - 4.2, 5.6, 5.6), 0, 180 * 16)
            p.drawRoundedRect(QRectF(cx - 4.0, cy - 1.2, 8.0, 6.2), 1.5, 1.5)
        elif self._kind == "internal":
            p.setPen(Qt.NoPen)
            p.setBrush(THEME["accent"])
            path = QPainterPath()
            path.moveTo(cx, cy - 5.2)
            path.lineTo(cx + 1.6, cy - 1.6)
            path.lineTo(cx + 5.2, cy)
            path.lineTo(cx + 1.6, cy + 1.6)
            path.lineTo(cx, cy + 5.2)
            path.lineTo(cx - 1.6, cy + 1.6)
            path.lineTo(cx - 5.2, cy)
            path.lineTo(cx - 1.6, cy - 1.6)
            path.closeSubpath()
            p.drawPath(path)
        elif self._kind == "search":
            p.setPen(_pen(THEME["muted"], 1.45))
            p.setBrush(Qt.NoBrush)
            p.drawEllipse(QRectF(cx - 4.4, cy - 4.4, 7.2, 7.2))
            p.drawLine(QPointF(cx + 1.8, cy + 1.8), QPointF(cx + 4.8, cy + 4.8))
        else:
            p.setPen(_pen(THEME["muted"], 1.35))
            p.setBrush(Qt.NoBrush)
            p.drawEllipse(QRectF(cx - 4.8, cy - 4.8, 9.6, 9.6))
            p.drawLine(QPointF(cx, cy - 0.5), QPointF(cx, cy + 2.6))
            p.setPen(Qt.NoPen)
            p.setBrush(THEME["muted"])
            p.drawEllipse(QRectF(cx - 0.85, cy - 3.2, 1.7, 1.7))

        p.end()


class _UrlLineEdit(QLineEdit):
    focus_changed = Signal(bool)
    escape_pressed = Signal()

    def focusInEvent(self, event):
        super().focusInEvent(event)
        self.focus_changed.emit(True)

    def focusOutEvent(self, event):
        super().focusOutEvent(event)
        self.focus_changed.emit(False)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape:
            self.escape_pressed.emit()
            return
        super().keyPressEvent(event)


class NavBar(QWidget):
    def __init__(
        self,
        initial_url: str,
        on_back,
        on_forward,
        on_reload,
        on_stop,
        on_navigate,
        on_menu=None,
        on_downloads=None,
        on_history_menu=None,
        on_focus_browser=None,
        url_resolver=None,
        url_formatter=None,
        parent=None,
    ):
        super().__init__(parent)
        self.setObjectName("NavBar")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setFixedHeight(THEME["height"])
        self.setStyleSheet(_QSS_BAR)

        self._url = initial_url or ""
        self._is_loading = False
        self._on_reload = on_reload
        self._on_stop = on_stop
        self._on_navigate = on_navigate
        self._on_menu = on_menu
        self._on_downloads = on_downloads
        self._on_focus_browser = on_focus_browser
        self._url_resolver = url_resolver
        self._url_formatter = url_formatter

        # En Windows, un clic dentro del HWND hijo de CEF mueve el foco nativo sin avisar a Qt;
        # este timer solo corre mientras url_edit tiene foco para soltarlo al instante.
        self._focus_watch = QTimer(self)
        self._focus_watch.setInterval(40)
        self._focus_watch.timeout.connect(self._check_native_focus)

        row = QHBoxLayout(self)
        row.setContentsMargins(8, 6, 8, 6)
        row.setSpacing(3)

        self.btn_back = _NavIconButton("back", self)
        self.btn_fwd = _NavIconButton("fwd", self)
        self.btn_reload = _NavIconButton("reload", self)
        self.btn_back.setToolTip("Atrás (Alt+←)")
        self.btn_fwd.setToolTip("Adelante (Alt+→)")
        self.btn_reload.setToolTip("Recargar (Ctrl+R)")
        self.btn_back.setEnabled(False)
        self.btn_fwd.setEnabled(False)
        self.btn_back.clicked.connect(on_back)
        self.btn_fwd.clicked.connect(on_forward)
        self.btn_reload.clicked.connect(self._handle_reload_stop)

        if on_history_menu:
            self.btn_back.setContextMenuPolicy(Qt.CustomContextMenu)
            self.btn_fwd.setContextMenuPolicy(Qt.CustomContextMenu)
            self.btn_back.customContextMenuRequested.connect(lambda _p: on_history_menu("back", self.btn_back))
            self.btn_fwd.customContextMenuRequested.connect(lambda _p: on_history_menu("forward", self.btn_fwd))

        self.pill = QWidget(self)
        self.pill.setObjectName("UrlPill")
        self.pill.setProperty("focused", False)
        self.pill.setFixedHeight(28)
        pill_row = QHBoxLayout(self.pill)
        pill_row.setContentsMargins(8, 0, 8, 0)
        pill_row.setSpacing(6)

        self.lock_icon = _LockIcon(self.pill)
        self.url_edit = _UrlLineEdit(self._url, self.pill)
        self.url_edit.returnPressed.connect(self._submit)
        self.url_edit.focus_changed.connect(self._on_url_focus_changed)
        self.url_edit.escape_pressed.connect(self._on_url_escape)
        pill_row.addWidget(self.lock_icon)
        pill_row.addWidget(self.url_edit, 1)

        self.btn_downloads = _NavIconButton("downloads", self)
        self.btn_downloads.setToolTip("Descargas (Ctrl+J)")
        if on_downloads:
            self.btn_downloads.clicked.connect(self._handle_downloads_click)
        else:
            self.btn_downloads.hide()

        self.btn_menu = _NavIconButton("menu", self)
        self.btn_menu.setToolTip("Menú")
        if on_menu:
            self.btn_menu.clicked.connect(lambda: on_menu(self.btn_menu))
        else:
            self.btn_menu.hide()

        row.addWidget(self.btn_back)
        row.addWidget(self.btn_fwd)
        row.addWidget(self.btn_reload)
        row.addSpacing(5)
        row.addWidget(self.pill, 1)
        row.addSpacing(5)
        row.addWidget(self.btn_downloads)
        row.addWidget(self.btn_menu)

        self._update_lock(self._url)

    def _check_native_focus(self):
        if not self.url_edit.hasFocus():
            self._focus_watch.stop()
            return
        if _user32 is None:
            return
        if QApplication.activePopupWidget() is not None:
            return
        try:
            focused_hwnd = int(_user32.GetFocus() or 0)
            top = self.window()
            top_hwnd = int(top.winId()) if top is not None else 0
            edit_hwnd = int(self.url_edit.winId()) if self.url_edit.testAttribute(Qt.WA_WState_Created) else 0
            if focused_hwnd == 0 or (focused_hwnd != top_hwnd and focused_hwnd != edit_hwnd):
                self.url_edit.clearFocus()
        except Exception:
            pass

    def mousePressEvent(self, event):
        if self.url_edit.hasFocus() and not self.pill.geometry().contains(event.position().toPoint()):
            self.url_edit.clearFocus()
        super().mousePressEvent(event)

    def _on_url_focus_changed(self, focused: bool):
        self.pill.setProperty("focused", bool(focused))
        self.pill.style().unpolish(self.pill)
        self.pill.style().polish(self.pill)
        if focused:
            QTimer.singleShot(0, self.url_edit.selectAll)
            if os.name == "nt":
                self._focus_watch.start()
        else:
            self._focus_watch.stop()
            self.url_edit.deselect()
            if self.url_edit.text() != self._url:
                self.url_edit.setText(self._url)

    def _on_url_escape(self):
        self.url_edit.setText(self._url)
        self.url_edit.clearFocus()
        if self._on_focus_browser:
            self._on_focus_browser()

    def _handle_reload_stop(self):
        if self._is_loading:
            self._on_stop()
        else:
            self._on_reload()

    def _handle_downloads_click(self):
        self.btn_downloads.clear_done_badge()
        if self._on_downloads:
            self._on_downloads(self.btn_downloads)

    def _update_lock(self, url: str):
        low = (url or "").lower()
        if not low:
            self.lock_icon.set_kind("search")
        elif low.startswith("https://"):
            self.lock_icon.set_kind("secure")
        elif "://" in low and not low.startswith(("http://", "file://", "data:")):
            self.lock_icon.set_kind("internal")
        else:
            self.lock_icon.set_kind("info")

    def _submit(self):
        raw = self.url_edit.text()
        target = self._url_resolver(raw) if self._url_resolver else normalize_url(raw)
        if target:
            display = self._url_formatter(target) if self._url_formatter else target
            self._url = display
            self.url_edit.setText(display)
            self._update_lock(display)
            self.url_edit.clearFocus()
            if self._on_focus_browser:
                self._on_focus_browser()
            self._on_navigate(target)
        else:
            self.url_edit.setText(self._url)
            self.url_edit.clearFocus()
            if self._on_focus_browser:
                self._on_focus_browser()

    def set_url(self, url: str):
        self._url = url or ""
        if not self.url_edit.hasFocus():
            self.url_edit.setText(self._url)
        self._update_lock(self._url)

    def set_loading(self, loading: bool):
        self._is_loading = bool(loading)
        self.btn_reload.set_loading(self._is_loading)
        self.btn_reload.setToolTip("Detener" if self._is_loading else "Recargar (Ctrl+R)")

    def set_nav_state(self, can_back: bool, can_fwd: bool):
        self.btn_back.setEnabled(bool(can_back))
        self.btn_fwd.setEnabled(bool(can_fwd))

    def set_download_state(self, active: bool, percent: int = 0, done_badge: bool = False):
        self.btn_downloads.set_download_state(active, percent, done_badge)
        if active:
            self.btn_downloads.setToolTip(f"Descargando ({percent}%)")
        elif done_badge:
            self.btn_downloads.setToolTip("Descarga completada")
        else:
            self.btn_downloads.setToolTip("Descargas (Ctrl+J)")

    def focus_url(self):
        if _user32 is not None:
            try:
                top = self.window()
                if top is not None:
                    _user32.SetFocus(ctypes.c_void_p(int(top.winId())))
            except Exception:
                pass
        self.url_edit.setFocus(Qt.ShortcutFocusReason)
        self.url_edit.selectAll()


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


_QSS_DL_POPUP = """
QFrame#DownloadsPopup {
    background-color: #13161f;
    border: 1px solid #262b3d;
    border-radius: 10px;
}
QLabel#DlHeaderTitle {
    color: #e6edf3;
    font-family: "Segoe UI";
    font-size: 13px;
    font-weight: 600;
    background: transparent;
}
QPushButton#DlHeaderLink {
    color: #79b8ff;
    background: transparent;
    border: none;
    font-family: "Segoe UI";
    font-size: 12px;
    padding: 2px 6px;
    border-radius: 5px;
}
QPushButton#DlHeaderLink:hover {
    background-color: #222738;
}
QPushButton#DlHeaderClose {
    color: #7b849b;
    background: transparent;
    border: none;
    font-family: "Segoe UI";
    font-size: 14px;
    min-width: 22px;
    min-height: 22px;
    border-radius: 5px;
}
QPushButton#DlHeaderClose:hover {
    background-color: #222738;
    color: #e6edf3;
}
QFrame#DlItemCard {
    background-color: #181c28;
    border: 1px solid #222738;
    border-radius: 8px;
}
QFrame#DlItemCard:hover {
    background-color: #1d2231;
    border-color: #2c334a;
}
QLabel#DlItemName {
    color: #e6edf3;
    font-family: "Segoe UI";
    font-size: 12px;
    font-weight: 500;
    background: transparent;
}
QLabel#DlItemMeta {
    color: #7b849b;
    font-family: "Segoe UI";
    font-size: 11px;
    background: transparent;
}
QLabel#DlEmpty {
    color: #7b849b;
    font-family: "Segoe UI";
    font-size: 12px;
    padding: 16px 8px;
    background: transparent;
}
QPushButton#DlActionBtn {
    background-color: #222738;
    color: #e6edf3;
    border: 1px solid #2c334a;
    border-radius: 5px;
    font-family: "Segoe UI";
    font-size: 11px;
    padding: 3px 9px;
}
QPushButton#DlActionBtn:hover {
    background-color: #2d354c;
    border-color: #79b8ff;
}
QPushButton#DlCancelBtn {
    background-color: #2a1d24;
    color: #f85149;
    border: 1px solid #4d262b;
    border-radius: 5px;
    font-family: "Segoe UI";
    font-size: 11px;
    padding: 3px 9px;
}
QPushButton#DlCancelBtn:hover {
    background-color: #3d2228;
    border-color: #f85149;
}
QProgressBar#DlProgress {
    background-color: #0d0f17;
    border: none;
    border-radius: 2px;
    max-height: 4px;
    min-height: 4px;
}
QProgressBar#DlProgress::chunk {
    background-color: #79b8ff;
    border-radius: 2px;
}
"""


class DownloadsPopup(QFrame):
    """Overlay flotante de descargas recientes con progreso en vivo, velocidad y acciones."""

    def __init__(
        self,
        parent,
        on_open_all,
        on_cancel,
        on_open_folder,
        on_open_file,
    ):
        super().__init__(parent, Qt.Popup | Qt.FramelessWindowHint)
        self.setObjectName("DownloadsPopup")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setFixedWidth(360)
        self.setStyleSheet(_QSS_DL_POPUP)

        self._on_open_all = on_open_all
        self._on_cancel = on_cancel
        self._on_open_folder = on_open_folder
        self._on_open_file = on_open_file

        root = QVBoxLayout(self)
        root.setContentsMargins(12, 10, 12, 12)
        root.setSpacing(8)

        hdr = QHBoxLayout()
        hdr.setContentsMargins(2, 0, 0, 2)
        hdr.setSpacing(6)
        title = QLabel("Descargas", self)
        title.setObjectName("DlHeaderTitle")
        btn_all = QPushButton("Ver todas", self)
        btn_all.setObjectName("DlHeaderLink")
        btn_all.setCursor(Qt.PointingHandCursor)
        btn_all.clicked.connect(self._handle_open_all)
        btn_close = QPushButton("×", self)
        btn_close.setObjectName("DlHeaderClose")
        btn_close.setCursor(Qt.PointingHandCursor)
        btn_close.clicked.connect(self.hide)
        hdr.addWidget(title)
        hdr.addStretch(1)
        hdr.addWidget(btn_all)
        hdr.addWidget(btn_close)
        root.addLayout(hdr)

        sep = QFrame(self)
        sep.setFixedHeight(1)
        sep.setStyleSheet("background-color: #262b3d; border: none;")
        root.addWidget(sep)

        self._list_box = QVBoxLayout()
        self._list_box.setContentsMargins(0, 0, 0, 0)
        self._list_box.setSpacing(6)
        root.addLayout(self._list_box)

    def _handle_open_all(self):
        self.hide()
        if self._on_open_all:
            self._on_open_all()

    def _clear_list(self):
        while self._list_box.count():
            item = self._list_box.takeAt(0)
            w = item.widget()
            if w is not None:
                w.setParent(None)
                w.deleteLater()

    def update_items(self, items: list):
        self._clear_list()
        if not items:
            empty = QLabel("Sin descargas recientes", self)
            empty.setObjectName("DlEmpty")
            empty.setAlignment(Qt.AlignCenter)
            self._list_box.addWidget(empty)
            self.adjustSize()
            return

        for d in items[:4]:
            card = QFrame(self)
            card.setObjectName("DlItemCard")
            card.setAttribute(Qt.WA_StyledBackground, True)
            cl = QVBoxLayout(card)
            cl.setContentsMargins(10, 8, 10, 8)
            cl.setSpacing(5)

            name_txt = (d.get("name") or "descarga").strip()
            if len(name_txt) > 38:
                name_txt = name_txt[:35] + "..."
            name_lbl = QLabel(name_txt, card)
            name_lbl.setObjectName("DlItemName")
            name_lbl.setToolTip(d.get("full_path") or d.get("name") or "")
            cl.addWidget(name_lbl)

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
                meta_txt = " · ".join(parts)
                meta_col = "#79b8ff"
            elif state == "complete":
                size_str = _fmt_bytes(total or recv)
                meta_txt = f"Completado · {size_str}" if (total or recv) else "Completado"
                meta_col = "#3fb950"
            elif state == "canceled":
                meta_txt = "Cancelado"
                meta_col = "#f85149"
            else:
                meta_txt = "Interrumpido"
                meta_col = "#d29922"

            row_meta = QHBoxLayout()
            row_meta.setContentsMargins(0, 0, 0, 0)
            row_meta.setSpacing(6)
            meta_lbl = QLabel(meta_txt, card)
            meta_lbl.setObjectName("DlItemMeta")
            meta_lbl.setStyleSheet(f"color: {meta_col}; background: transparent;")
            row_meta.addWidget(meta_lbl, 1)

            dl_id = int(d.get("id") or 0)
            full_path = d.get("full_path") or ""
            exists = bool(d.get("exists", False))

            if state == "in_progress":
                btn_c = QPushButton("Cancelar", card)
                btn_c.setObjectName("DlCancelBtn")
                btn_c.setCursor(Qt.PointingHandCursor)
                btn_c.clicked.connect(lambda _c=False, i=dl_id: self._on_cancel and self._on_cancel(i))
                row_meta.addWidget(btn_c)
            elif state == "complete" and exists and full_path:
                btn_open = QPushButton("Abrir", card)
                btn_open.setObjectName("DlActionBtn")
                btn_open.setCursor(Qt.PointingHandCursor)
                btn_open.clicked.connect(lambda _c=False, p=full_path: (self.hide(), self._on_open_file and self._on_open_file(p)))
                btn_dir = QPushButton("Carpeta", card)
                btn_dir.setObjectName("DlActionBtn")
                btn_dir.setCursor(Qt.PointingHandCursor)
                btn_dir.clicked.connect(lambda _c=False, p=full_path: (self.hide(), self._on_open_folder and self._on_open_folder(p)))
                row_meta.addWidget(btn_open)
                row_meta.addWidget(btn_dir)

            cl.addLayout(row_meta)

            if state == "in_progress":
                bar = QProgressBar(card)
                bar.setObjectName("DlProgress")
                bar.setTextVisible(False)
                bar.setRange(0, 100)
                bar.setValue(pct)
                cl.addWidget(bar)

            self._list_box.addWidget(card)

        self.adjustSize()

    def show_anchored(self, anchor_btn: QWidget, activate: bool = True):
        self.adjustSize()
        br = anchor_btn.mapToGlobal(anchor_btn.rect().bottomRight())
        x = br.x() - self.width() + 4
        y = br.y() + 6
        screen = QApplication.screenAt(br) or QApplication.primaryScreen()
        if screen is not None:
            geo = screen.availableGeometry()
            x = max(geo.left() + 8, min(x, geo.right() - self.width() - 8))
            y = max(geo.top() + 8, min(y, geo.bottom() - self.height() - 8))
        self.move(QPoint(x, y))
        self.setAttribute(Qt.WA_ShowWithoutActivating, not activate)
        self.show()
        if activate:
            self.raise_()
            self.activateWindow()
