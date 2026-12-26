"""
context_menu.py (wxPython) - wx.Menu opcional para cefsimple/wx.

Si este archivo existe y `features.custom_context_menu` está en `true` en
`config/app_config.json`, testCEF.py lo carga automáticamente.
"""
import wx


def show_context_menu(frame, info: dict, open_popup_fn):
    if not frame or not frame.view:
        return

    menu = wx.Menu()
    link_url = info.get("link_url", "")
    is_editable = bool(info.get("is_editable", False))
    has_selection = bool(info.get("selection_text", ""))

    def _add(label, handler, enabled=True):
        item = menu.Append(wx.ID_ANY, label)
        item.Enable(enabled)
        frame.Bind(wx.EVT_MENU, lambda _e: handler(), item)

    if link_url:
        _add("Abrir enlace en nueva ventana", lambda u=link_url: open_popup_fn(u))
        menu.AppendSeparator()

    _add("Atrás", frame.view.back, bool(info.get("can_go_back")))
    _add("Adelante", frame.view.forward, bool(info.get("can_go_forward")))
    _add("Recargar", frame.view.reload)
    menu.AppendSeparator()

    if is_editable:
        _add("Cortar", frame.view.cut, has_selection)
        _add("Copiar", frame.view.copy, has_selection)
        _add("Pegar", frame.view.paste)
        _add("Seleccionar todo", frame.view.select_all)
        menu.AppendSeparator()
    elif has_selection:
        _add("Copiar", frame.view.copy)
        menu.AppendSeparator()

    _add("Imprimir...", frame.view.print_page)
    _add("Ver código fuente", frame.view.view_source)

    frame.panel.PopupMenu(menu, (int(info.get("x", 0)), int(info.get("y", 0))))
    menu.Destroy()
