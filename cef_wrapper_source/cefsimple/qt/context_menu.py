"""
context_menu.py (Qt / PySide6) - QMenu oscuro dinámico para cefsimple/qt.

Edita `THEME` o `build_menu_items()` abajo para personalizar colores y opciones.
Si borras este archivo, testCEF.py cae automáticamente al menú nativo Alloy.
"""
from PySide6.QtCore import QPoint
from PySide6.QtWidgets import QApplication, QMenu

THEME = {
    "bg":       "#13161f",
    "hover":    "#222738",
    "accent":   "#79b8ff",
    "border":   "#262b3d",
    "text":     "#e6edf3",
    "disabled": "#4f5666",
}


def _build_qss() -> str:
    return f"""
    QMenu {{
        background-color: {THEME['bg']};
        color: {THEME['text']};
        border: 1px solid {THEME['border']};
        border-radius: 8px;
        padding: 6px;
        font-family: "Segoe UI";
        font-size: 13px;
    }}
    QMenu::item {{
        padding: 6px 24px 6px 14px;
        border-radius: 5px;
        border-left: 3px solid transparent;
    }}
    QMenu::item:selected {{
        background-color: {THEME['hover']};
        border-left: 3px solid {THEME['accent']};
    }}
    QMenu::item:disabled {{
        color: {THEME['disabled']};
    }}
    QMenu::separator {{
        height: 1px;
        background: {THEME['border']};
        margin: 5px 10px;
    }}
    """


def _copy_text(text: str):
    cb = QApplication.clipboard()
    if cb and text:
        cb.setText(text)


def build_menu_items(browser, info: dict, open_popup_fn) -> list:
    items = []
    link_url = info.get("link_url", "")
    src_url = info.get("src_url", "")
    is_editable = bool(info.get("is_editable", False))
    has_selection = bool(info.get("selection_text", ""))

    def sep():
        if items and items[-1] is not None:
            items.append(None)

    def add(label, shortcut="", enabled=True, action=None):
        text = f"{label}\t{shortcut}" if shortcut else label
        items.append((text, enabled, action))

    if link_url:
        add("Abrir en nueva ventana", "", True, lambda u=link_url: open_popup_fn(u))
        add("Copiar dirección del enlace", "", True, lambda u=link_url: _copy_text(u))
        sep()

    if src_url and src_url != link_url:
        add("Abrir imagen en nueva ventana", "", True, lambda u=src_url: open_popup_fn(u))
        add("Copiar dirección de imagen", "", True, lambda u=src_url: _copy_text(u))
        sep()

    add("Atrás", "Alt+←", bool(info.get("can_go_back")), browser.back)
    add("Adelante", "Alt+→", bool(info.get("can_go_forward")), browser.forward)
    add("Recargar", "Ctrl+R", True, browser.reload)
    sep()

    if is_editable:
        add("Cortar", "Ctrl+X", has_selection, browser.cut)
        add("Copiar", "Ctrl+C", has_selection, browser.copy)
        add("Pegar", "Ctrl+V", True, browser.paste)
        add("Seleccionar todo", "Ctrl+A", True, browser.select_all)
        sep()
    elif has_selection:
        add("Copiar", "Ctrl+C", True, browser.copy)
        sep()

    add("Imprimir...", "Ctrl+P", True, browser.print_page)
    add("Ver código fuente", "Ctrl+U", True, browser.view_source)

    if items and items[-1] is None:
        items.pop()
    return items


def show_context_menu(browser, info: dict, open_popup_fn):
    if not browser or getattr(browser, "_closed", False) or getattr(browser, "cef_container", None) is None:
        return
    items = build_menu_items(browser, info, open_popup_fn)
    if not items:
        return

    menu = QMenu(browser)
    menu.setStyleSheet(_build_qss())
    for entry in items:
        if entry is None:
            menu.addSeparator()
        else:
            text, enabled, action = entry
            act = menu.addAction(text)
            act.setEnabled(enabled)
            if action:
                act.triggered.connect(action)

    global_pos = browser.cef_container.mapToGlobal(QPoint(int(info.get("x", 0)), int(info.get("y", 0))))
    menu.exec(global_pos)
