"""
build.py - Interfaz TUI moderna (Textual) y CLI multiplataforma para CEFBuilder.

Uso interactivo (TUI estilo OpenCode en terminal):
    python build.py

Uso en modo CLI / CI (sin interfaz):
    python build.py --status
    python build.py --download
    python build.py --compile [--config Release|Debug] [--cef <nombre_carpeta>]
    python build.py --run
    python build.py --clean
"""
import argparse
import subprocess
import sys
import threading
from datetime import datetime
from pathlib import Path

from builder_core import BuilderCore


def run_cli(args) -> int:
    core = BuilderCore()
    profile_updates = {}
    if args.output:
        profile_updates["output_dir"] = args.output
    if args.wrapper_src:
        profile_updates["wrapper_source_dir"] = args.wrapper_src
    if args.lang:
        profile_updates["language"] = args.lang
    if args.toolkit:
        profile_updates["toolkit"] = args.toolkit
    if args.app_name:
        profile_updates["app_name"] = args.app_name
    mod_updates = {}
    if args.no_demo:
        mod_updates["include_demo"] = False
    if args.copy_wrapper_src:
        mod_updates["copy_wrapper_source"] = True
    if mod_updates:
        profile_updates["modules"] = mod_updates
    if profile_updates:
        core.save_profile(profile_updates, persist=False)

    core.detect_environment()
    if args.cef:
        core.select_cef_build(args.cef)

    if args.status or not any((args.download, args.compile, args.run, args.clean, args.export_only)):
        print(f"Toolchain : {core.vs_label}")
        print(f"Compiler  : {core.compiler_label}")
        print(f"Ninja     : {core.ninja_exe or 'No (se descarga al compilar)'}")
        print(f"Perfil    : {core.profile_summary()}")
        print(f"WrapperC++: {core.source_dir}")
        print(f"Salida    : {core.output_dir}")
        print(f"CEF activo: {core.cef_dir.name if core.cef_dir else 'Ninguno'}")
        if len(core.cef_builds) > 1:
            print("Builds    :")
            for b in core.cef_builds:
                mark = "*" if b == core.cef_dir else " "
                print(f"  {mark} {b.name}")
        print("Fuentes   :")
        for s in core.sources:
            print(f"  - {s['id']}: {s['name']} [{s['type']}] -> {s['url']}")
        return 0

    try:
        if args.clean:
            core.clean_build()
        if args.download:
            core.download_cef(channel=args.channel, source_id=args.source)
        if args.compile:
            core.compile_all(build_type=args.config)
        elif args.export_only:
            core.export_project_files()
        if args.run:
            core.run_demo()
        return 0
    except subprocess.CalledProcessError as e:
        print(f"[ERR] Falló el comando ({e.returncode}): {e.cmd}", file=sys.stderr)
        return e.returncode or 1
    except Exception as e:
        print(f"[ERR] {e}", file=sys.stderr)
        return 1


def create_tui_app():
    from textual.app import App, ComposeResult
    from textual.binding import Binding
    from textual.containers import Horizontal, Vertical, VerticalScroll
    from textual.screen import ModalScreen
    from textual.widgets import Button, Checkbox, Footer, Input, OptionList, ProgressBar, RichLog, Select, Static
    from textual.widgets.option_list import Option

    class ConfirmCleanModal(ModalScreen[bool]):
        CSS = """
        ConfirmCleanModal {
            align: center middle;
            background: rgba(5, 7, 12, 0.75);
        }
        #modal-box {
            width: 62;
            height: auto;
            background: #13161f;
            border: round #ff7b72;
            padding: 1 2;
        }
        #modal-title {
            color: #ff7b72;
            text-style: bold;
            margin-bottom: 1;
        }
        #modal-desc {
            color: #e6edf3;
            margin-bottom: 1;
        }
        #modal-actions {
            height: 3;
            align: right middle;
        }
        #btn-confirm-clean {
            background: #3d1a1f;
            color: #ff7b72;
            border: tall #ff7b72;
        }
        """
        BINDINGS = [Binding("escape", "cancel", "Cancelar")]

        def __init__(self, cef_name: str):
            super().__init__()
            self._cef_name = cef_name

        def compose(self) -> ComposeResult:
            with Vertical(id="modal-box"):
                yield Static("⚠ Confirmar limpieza", id="modal-title")
                yield Static(
                    f"Se borrarán los temporales de compilación de [bold]{self._cef_name}[/bold] "
                    "y los binarios en [bold]output/[/bold].\n\n"
                    "[#7b849b]Tu código en cef_wrapper_source/, output/userdata/ y output/cefsimple/ NO se borran.[/]",
                    id="modal-desc",
                )
                with Horizontal(id="modal-actions"):
                    yield Button("Cancelar", id="btn-cancel-clean")
                    yield Button("Sí, limpiar", id="btn-confirm-clean")

        def on_mount(self):
            self.query_one("#btn-cancel-clean", Button).focus()

        def action_cancel(self):
            self.dismiss(False)

        def on_button_pressed(self, event: Button.Pressed):
            self.dismiss(event.button.id == "btn-confirm-clean")

    class AddSourceModal(ModalScreen[tuple | None]):
        CSS = """
        AddSourceModal {
            align: center middle;
            background: rgba(5, 7, 12, 0.75);
        }
        #src-box {
            width: 68;
            height: auto;
            background: #13161f;
            border: round #79b8ff;
            padding: 1 2;
        }
        #src-title {
            color: #79b8ff;
            text-style: bold;
            margin-bottom: 1;
        }
        .src-lbl {
            color: #7b849b;
            margin-top: 1;
        }
        #src-actions {
            height: 3;
            margin-top: 1;
            align: right middle;
        }
        #btn-src-save {
            background: #1b3252;
            color: #79b8ff;
            border: tall #79b8ff;
        }
        """
        BINDINGS = [Binding("escape", "cancel", "Cancelar")]

        def compose(self) -> ComposeResult:
            with Vertical(id="src-box"):
                yield Static("◆ Añadir fuente de descarga de CEF", id="src-title")
                yield Static("Nombre visible:", classes="src-lbl")
                yield Input(placeholder="Ej. Mi repo CEF con codecs", id="src-name")
                yield Static("Tipo de fuente:", classes="src-lbl")
                yield Select(
                    [
                        ("GitHub Releases (owner/repo o URL)", "github_releases"),
                        ("URL directa (.tar.bz2 / .tar.gz / .zip)", "direct_url"),
                        ("Spotify CDN JSON (index.json)", "spotify_cdn"),
                    ],
                    value="github_releases",
                    allow_blank=False,
                    id="src-type",
                )
                yield Static("URL o repositorio (owner/repo):", classes="src-lbl")
                yield Input(placeholder="Ej. Magnetite-CEF/magnetite o https://.../cef.tar.bz2", id="src-url")
                with Horizontal(id="src-actions"):
                    yield Button("Cancelar", id="btn-src-cancel")
                    yield Button("Guardar fuente", id="btn-src-save")

        def on_mount(self):
            self.query_one("#src-name", Input).focus()

        def action_cancel(self):
            self.dismiss(None)

        def on_button_pressed(self, event: Button.Pressed):
            if event.button.id != "btn-src-save":
                self.dismiss(None)
                return
            name = self.query_one("#src-name", Input).value.strip()
            stype = str(self.query_one("#src-type", Select).value or "github_releases")
            url = self.query_one("#src-url", Input).value.strip()
            if not name or not url:
                return
            self.dismiss((name, stype, url))

    class SelectVersionModal(ModalScreen[dict | None]):
        CSS = """
        SelectVersionModal {
            align: center middle;
            background: rgba(5, 7, 12, 0.75);
        }
        #ver-box {
            width: 88;
            max-width: 94%;
            height: auto;
            background: #13161f;
            border: round #79b8ff;
            padding: 1 2;
        }
        #ver-title {
            color: #79b8ff;
            text-style: bold;
            margin-bottom: 1;
        }
        #ver-pickers {
            height: 3;
            margin-bottom: 1;
        }
        #ver-select {
            width: 2fr;
            margin-right: 1;
        }
        #plat-select {
            width: 1fr;
        }
        #ver-banner {
            height: auto;
            padding: 0 1;
            margin-bottom: 1;
            border: round #262b3d;
            background: #0d0f17;
        }
        #ver-banner.beta {
            border: round #e3b341;
            background: #241e10;
            color: #e3b341;
        }
        #ver-banner.stable {
            border: round #3fb950;
            background: #102418;
            color: #3fb950;
        }
        #ver-details {
            height: auto;
            padding: 1 2;
            margin-bottom: 1;
            background: #0d0f17;
            border: round #262b3d;
            color: #e6edf3;
        }
        #ver-actions {
            height: 3;
            align: right middle;
        }
        #btn-ver-dl {
            background: #1b3252;
            color: #79b8ff;
            border: tall #79b8ff;
        }
        """
        BINDINGS = [Binding("escape", "cancel", "Cancelar")]

        def __init__(self, core: BuilderCore, source_id: str, source_name: str, initial_platform: str, versions: list):
            super().__init__()
            self._core = core
            self._source_id = source_id
            self._source_name = source_name
            self._platform = initial_platform
            self._versions = list(versions)
            self._loading = False

        def compose(self) -> ComposeResult:
            ver_opts = [(v["label"], str(i)) for i, v in enumerate(self._versions)] or [("Sin versiones disponibles", "-1")]
            with Vertical(id="ver-box"):
                yield Static(f"◆ Descargar CEF — {self._source_name}", id="ver-title")
                with Horizontal(id="ver-pickers"):
                    yield Select(ver_opts, value=ver_opts[0][1], allow_blank=False, id="ver-select")
                    yield Select(BuilderCore.ALL_PLATFORMS, value=self._platform, allow_blank=False, id="plat-select")
                yield Static("", id="ver-banner")
                yield Static("", id="ver-details")
                with Horizontal(id="ver-actions"):
                    yield Button("Cancelar", id="btn-ver-cancel")
                    yield Button("Descargar seleccionada", id="btn-ver-dl")

        def on_mount(self):
            self._update_details(0 if self._versions else -1)
            self.query_one("#ver-select", Select).focus()

        def _update_details(self, idx: int):
            banner = self.query_one("#ver-banner", Static)
            details = self.query_one("#ver-details", Static)
            btn_dl = self.query_one("#btn-ver-dl", Button)
            banner.remove_class("beta", "stable")

            if idx < 0 or idx >= len(self._versions):
                banner.update("⚠ No hay builds disponibles para esta plataforma en la fuente seleccionada.")
                banner.add_class("beta")
                details.update("[#7b849b]Prueba eligiendo otra plataforma o cambiando la fuente de descarga.[/]")
                btn_dl.disabled = True
                return

            v = self._versions[idx]
            btn_dl.disabled = False
            if v.get("is_beta"):
                banner.update(f"⚠ ATENCIÓN: Versión BETA / {v.get('channel', 'beta').upper()} — puede contener cambios experimentales.")
                banner.add_class("beta")
            else:
                banner.update(f"✓ Versión estable ({v.get('channel', 'stable')}) lista para descargar.")
                banner.add_class("stable")

            sz = f"{v['size_mb']} MB" if v.get("size_mb") else "Desconocido"
            cross_note = ""
            if v.get("platform") and v["platform"] != self._core._spotify_platform_key():
                cross_note = f"\n[#e3b341]Nota:[/] Plataforma distinta a la actual ({self._core._spotify_platform_key()}) — modo compilación cruzada."
            details.update(
                f"[#7b849b]Versión    :[/] [bold]{v.get('version', '')}[/bold]\n"
                f"[#7b849b]Archivo    :[/] {v.get('filename', '')}\n"
                f"[#7b849b]Paquete    :[/] {v.get('file_type', 'standard')} · {v.get('platform', self._platform)}\n"
                f"[#7b849b]Tamaño     :[/] {sz}\n"
                f"[#7b849b]URL        :[/] [#79b8ff]{v.get('url', '')}[/]"
                f"{cross_note}"
            )

        def _reload_for_platform(self, plat: str):
            if self._loading:
                return
            self._loading = True
            self._platform = plat
            self.query_one("#ver-banner", Static).update(f"Consultando {self._source_name} para {plat}...")
            self.query_one("#btn-ver-dl", Button).disabled = True

            def _worker():
                try:
                    new_vers = self._core.fetch_available_versions(self._source_id, platform_key=plat, limit=40)
                except Exception:
                    new_vers = []
                def _apply():
                    self._loading = False
                    self._versions = new_vers
                    sel = self.query_one("#ver-select", Select)
                    opts = [(v["label"], str(i)) for i, v in enumerate(new_vers)] or [("Sin versiones disponibles", "-1")]
                    sel.set_options(opts)
                    sel.value = opts[0][1]
                    self._update_details(0 if new_vers else -1)
                self.app.call_from_thread(_apply)

            threading.Thread(target=_worker, daemon=True).start()

        def on_select_changed(self, event: Select.Changed):
            if event.select.id == "ver-select":
                try:
                    idx = int(str(event.value))
                except ValueError:
                    idx = -1
                self._update_details(idx)
            elif event.select.id == "plat-select" and event.value:
                plat = str(event.value)
                if plat != self._platform:
                    self._reload_for_platform(plat)

        def action_cancel(self):
            self.dismiss(None)

        def on_button_pressed(self, event: Button.Pressed):
            if event.button.id != "btn-ver-dl":
                self.dismiss(None)
                return
            try:
                idx = int(str(self.query_one("#ver-select", Select).value))
            except ValueError:
                idx = -1
            if 0 <= idx < len(self._versions):
                self.dismiss(self._versions[idx])
            else:
                self.dismiss(None)

    class ProjectWizardModal(ModalScreen[tuple | None]):
        """Asistente para configurar carpeta de salida, wrapper C++ custom, lenguaje, toolkit y módulos."""

        CSS = """
        ProjectWizardModal {
            align: center middle;
            background: rgba(5, 7, 12, 0.78);
        }
        #wiz-box {
            width: 86;
            max-width: 94%;
            height: 90%;
            max-height: 36;
            background: #13161f;
            border: round #79b8ff;
            padding: 1 2;
        }
        #wiz-title {
            color: #79b8ff;
            text-style: bold;
            margin-bottom: 1;
        }
        #wiz-scroll {
            height: 1fr;
            padding-right: 1;
        }
        .wiz-sec {
            color: #79b8ff;
            text-style: bold;
            margin-top: 1;
        }
        .wiz-lbl {
            color: #7b849b;
            margin-top: 1;
        }
        #wiz-lang-row {
            height: 3;
            margin-top: 1;
        }
        #wiz-lang {
            width: 1fr;
            margin-right: 1;
        }
        #wiz-toolkit {
            width: 1fr;
        }
        Checkbox {
            background: transparent;
            border: none;
            padding: 0;
            margin-top: 0;
        }
        #wiz-actions {
            height: 3;
            margin-top: 1;
            align: right middle;
        }
        #btn-wiz-save {
            background: #1c2030;
            color: #e6edf3;
            border: tall #262b3d;
        }
        #btn-wiz-export {
            background: #163322;
            color: #3fb950;
            border: tall #3fb950;
        }
        #btn-wiz-build {
            background: #1b3252;
            color: #79b8ff;
            border: tall #79b8ff;
            text-style: bold;
            margin-right: 0;
        }
        """
        BINDINGS = [Binding("escape", "cancel", "Cancelar")]

        def __init__(self, profile: dict):
            super().__init__()
            self._profile = profile

        def compose(self) -> ComposeResult:
            p = self._profile
            mods = p.get("modules", {})
            with Vertical(id="wiz-box"):
                yield Static("◆ Asistente de Proyecto & Exportación", id="wiz-title")
                with VerticalScroll(id="wiz-scroll"):
                    yield Static("1 · Rutas del espacio de trabajo", classes="wiz-sec")
                    yield Static("Carpeta de salida (relativa o absoluta, ej. C:\\MiApp\\cef):", classes="wiz-lbl")
                    yield Input(value=p.get("output_dir", "output"), id="wiz-out")
                    yield Static("Código fuente del wrapper C++ (puedes apuntar a tu propio wrapper):", classes="wiz-lbl")
                    yield Input(value=p.get("wrapper_source_dir", "cef_wrapper_source"), id="wiz-src")
                    yield Static("Nombre de la aplicación (carpeta de config y esquema <app>://):", classes="wiz-lbl")
                    yield Input(value=p.get("app_name", "cefsimple"), id="wiz-app")

                    yield Static("2 · Lenguaje y framework destino", classes="wiz-sec")
                    with Horizontal(id="wiz-lang-row"):
                        yield Select(
                            [
                                ("Python (ctypes / PySide6 / wx)", "python"),
                                ("C / C++ (DLL + .lib + .h)", "cpp"),
                                ("Solo binarios / FFI (C#, Rust, Go)", "ffi"),
                            ],
                            value=p.get("language", "python"),
                            allow_blank=False,
                            id="wiz-lang",
                        )
                        yield Select(
                            [
                                ("Win32 nativo", "win32"),
                                ("PySide6 (Qt)", "qt"),
                                ("wxPython", "wx"),
                                ("Solo bindings (sin demo)", "none"),
                            ],
                            value=p.get("toolkit", "win32"),
                            allow_blank=False,
                            id="wiz-toolkit",
                        )

                    yield Static("3 · Módulos y plantilla a exportar", classes="wiz-sec")
                    yield Checkbox("Incluir ejemplo / test en el lenguaje elegido (testCEF.py o main.cpp)", value=bool(mods.get("include_demo", True)), id="chk-demo")
                    yield Checkbox("Barra de navegación oscura (navbar.py)", value=bool(mods.get("navbar", True)), id="chk-navbar")
                    yield Checkbox("Menú contextual oscuro (context_menu.py)", value=bool(mods.get("context_menu", True)), id="chk-menu")
                    yield Checkbox("Páginas internas + iconos (newtab, history, downloads, settings)", value=bool(mods.get("internal_pages", True)), id="chk-pages")
                    yield Checkbox("Copiar código fuente C++ del wrapper al destino (wrapper_source/)", value=bool(mods.get("copy_wrapper_source", False)), id="chk-copysrc")

                with Horizontal(id="wiz-actions"):
                    yield Button("Cancelar", id="btn-wiz-cancel")
                    yield Button("Guardar perfil", id="btn-wiz-save")
                    yield Button("Solo exportar", id="btn-wiz-export")
                    yield Button("Guardar y Compilar", id="btn-wiz-build")

        def on_mount(self):
            self._sync_enabled()
            self.query_one("#wiz-out", Input).focus()

        def _sync_enabled(self):
            lang = str(self.query_one("#wiz-lang", Select).value or "python")
            tk = str(self.query_one("#wiz-toolkit", Select).value or "win32")
            is_py = lang == "python"
            is_ffi = lang == "ffi"
            py_has_tk = is_py and tk in ("win32", "qt", "wx")

            self.query_one("#wiz-toolkit", Select).disabled = not is_py
            self.query_one("#wiz-app", Input).disabled = not is_py
            self.query_one("#chk-demo", Checkbox).disabled = is_ffi or (is_py and not py_has_tk)
            self.query_one("#chk-navbar", Checkbox).disabled = not py_has_tk
            self.query_one("#chk-menu", Checkbox).disabled = not py_has_tk
            self.query_one("#chk-pages", Checkbox).disabled = not is_py

        def on_select_changed(self, _event: Select.Changed):
            self._sync_enabled()

        def on_checkbox_changed(self, _event: Checkbox.Changed):
            self._sync_enabled()

        def _collect(self) -> dict:
            return {
                "output_dir": self.query_one("#wiz-out", Input).value.strip() or "output",
                "wrapper_source_dir": self.query_one("#wiz-src", Input).value.strip() or "cef_wrapper_source",
                "app_name": self.query_one("#wiz-app", Input).value.strip() or "cefsimple",
                "language": str(self.query_one("#wiz-lang", Select).value or "python"),
                "toolkit": str(self.query_one("#wiz-toolkit", Select).value or "win32"),
                "modules": {
                    "include_demo": self.query_one("#chk-demo", Checkbox).value,
                    "navbar": self.query_one("#chk-navbar", Checkbox).value,
                    "context_menu": self.query_one("#chk-menu", Checkbox).value,
                    "internal_pages": self.query_one("#chk-pages", Checkbox).value,
                    "copy_wrapper_source": self.query_one("#chk-copysrc", Checkbox).value,
                },
            }

        def action_cancel(self):
            self.dismiss(None)

        def on_button_pressed(self, event: Button.Pressed):
            bid = event.button.id
            if bid == "btn-wiz-cancel":
                self.dismiss(None)
            elif bid == "btn-wiz-save":
                self.dismiss(("save", self._collect()))
            elif bid == "btn-wiz-export":
                self.dismiss(("export", self._collect()))
            elif bid == "btn-wiz-build":
                self.dismiss(("build", self._collect()))

    class CEFBuilderTUI(App):
        TITLE = "CEFBuilder"
        CSS = """
        Screen {
            background: #0d0f17;
            color: #e6edf3;
            layout: vertical;
        }

        #topbar {
            height: 1;
            background: #13161f;
            padding: 0 2;
            align: left middle;
        }
        #brand {
            width: 1fr;
            color: #e6edf3;
            text-style: bold;
        }
        #status-pill {
            width: auto;
            color: #79b8ff;
            text-style: bold;
        }

        #body {
            padding: 0 1;
            height: 1fr;
        }

        #metrics {
            height: 3;
            margin-bottom: 0;
        }
        .metric-card {
            width: 1fr;
            height: 3;
            background: #13161f;
            border: round #262b3d;
            padding: 0 1;
            margin-right: 1;
            content-align: left middle;
        }
        .metric-card:last-of-type {
            margin-right: 0;
        }

        #controls {
            height: auto;
            background: #13161f;
            border: round #262b3d;
            padding: 0 1;
            margin-bottom: 0;
        }
        #source-row {
            height: 3;
            margin-bottom: 0;
            align: left middle;
        }
        #source-select {
            width: 1fr;
            margin-right: 1;
        }
        #btn-add-source {
            min-width: 16;
            margin-right: 0;
        }
        #selectors {
            height: 3;
            margin-bottom: 0;
            align: left middle;
        }
        #cef-select {
            width: 1fr;
            margin-right: 1;
        }
        #cfg-select {
            width: 18;
        }

        #actions {
            height: 3;
            align: left middle;
        }
        Button {
            margin-right: 1;
            min-width: 14;
            background: #1c2030;
            color: #e6edf3;
            border: tall #262b3d;
        }
        Button:hover {
            background: #252b40;
            border: tall #79b8ff;
        }
        #btn-compile {
            background: #1b3252;
            color: #79b8ff;
            border: tall #79b8ff;
            text-style: bold;
        }
        #btn-compile:hover {
            background: #244572;
        }
        #btn-run {
            background: #163322;
            color: #3fb950;
            border: tall #3fb950;
        }
        #btn-clean {
            background: #2e191c;
            color: #ff7b72;
            border: tall #ff7b72;
            margin-right: 0;
        }
        #btn-wizard {
            background: #221d38;
            color: #d2a8ff;
            border: tall #d2a8ff;
        }
        #profile-strip {
            height: 1;
            padding: 0 1;
            color: #7b849b;
        }

        #progress-wrap {
            height: 1;
            margin-bottom: 0;
            padding: 0 1;
            align: left middle;
        }
        #progress-bar {
            width: 1fr;
        }

        #log-box {
            height: 1fr;
            min-height: 6;
            background: #0a0c12;
            border: round #262b3d;
            padding: 0 1;
        }

        Footer {
            background: #13161f;
            color: #7b849b;
        }
        """

        BINDINGS = [
            Binding("1", "download", "Descargar CEF"),
            Binding("2", "compile", "Compilar"),
            Binding("w", "wizard", "Asistente"),
            Binding("3", "run_demo", "Ejecutar"),
            Binding("4", "open_folder", "Carpeta"),
            Binding("5", "clean", "Limpiar"),
            Binding("a", "add_source", "+ Fuente"),
            Binding("r", "refresh", "Refrescar"),
            Binding("q", "quit", "Salir"),
        ]

        def __init__(self):
            super().__init__()
            self._busy = False
            self._main_tid = threading.get_ident()
            self.core = BuilderCore(
                on_log=self._thread_log,
                on_progress=self._thread_progress,
                on_status=self._thread_status,
            )

        def compose(self) -> ComposeResult:
            with Horizontal(id="topbar"):
                yield Static("[#79b8ff]◆[/] CEFBuilder  [#7b849b]· C++20 / Python CEF Toolchain[/]", id="brand")
                yield Static("Iniciando...", id="status-pill")

            with Vertical(id="body"):
                with Horizontal(id="metrics"):
                    yield Static("[#7b849b]CEF:[/] Detectando...", id="val-cef", classes="metric-card")
                    yield Static("[#7b849b]VS:[/] Detectando...", id="val-vs", classes="metric-card")
                    yield Static("[#7b849b]Comp:[/] Detectando...", id="val-comp", classes="metric-card")
                    yield Static("[#7b849b]Ninja:[/] Detectando...", id="val-ninja", classes="metric-card")

                with Vertical(id="controls"):
                    with Horizontal(id="source-row"):
                        yield Select(
                            [(s["name"], s["id"]) for s in self.core.sources],
                            value=self.core.sources[0]["id"] if self.core.sources else "spotify_cdn",
                            allow_blank=False,
                            id="source-select",
                        )
                        yield Button("+ Añadir fuente", id="btn-add-source")
                    with Horizontal(id="selectors"):
                        yield Select([("Sin builds en cef_build/", "")], value="", allow_blank=False, id="cef-select")
                        yield Select([("Release", "Release"), ("Debug", "Debug")], value="Release", allow_blank=False, id="cfg-select")
                    with Horizontal(id="actions"):
                        yield Button("1 · Descargar", id="btn-download")
                        yield Button("2 · Compilar", id="btn-compile")
                        yield Button("w · Asistente", id="btn-wizard")
                        yield Button("3 · Ejecutar", id="btn-run")
                        yield Button("4 · Carpeta", id="btn-folder")
                        yield Button("5 · Limpiar", id="btn-clean")
                    yield Static("", id="profile-strip")

                with Horizontal(id="progress-wrap"):
                    yield ProgressBar(total=100, show_eta=False, id="progress-bar")

                yield RichLog(id="log-box", highlight=True, markup=True, wrap=True)

            yield Footer()

        def on_mount(self):
            self._append_log("[#79b8ff]CEFBuilder listo.[/] Detectando entorno local...")
            self._run_bg(self._do_detect)

        # ---------- Thread-safe UI updaters ----------
        def _thread_log(self, msg: str):
            if threading.get_ident() == self._main_tid:
                self._append_log(msg)
            else:
                self.call_from_thread(self._append_log, msg)

        def _thread_progress(self, frac: float):
            if threading.get_ident() == self._main_tid:
                self._set_progress(frac)
            else:
                self.call_from_thread(self._set_progress, frac)

        def _thread_status(self, text: str):
            if threading.get_ident() == self._main_tid:
                self._set_status(text)
            else:
                self.call_from_thread(self._set_status, text)

        def _append_log(self, msg: str):
            ts = datetime.now().strftime("%H:%M:%S")
            log = self.query_one("#log-box", RichLog)
            safe = msg.replace("[", r"\[") if not msg.startswith("[#") else msg
            if msg.startswith("[OK]"):
                line = f"[#7b849b]{ts}[/] [#3fb950]{safe}[/]"
            elif msg.startswith("[WARN]"):
                line = f"[#7b849b]{ts}[/] [#e3b341]{safe}[/]"
            elif msg.startswith("[ERR]"):
                line = f"[#7b849b]{ts}[/] [#ff7b72]{safe}[/]"
            elif msg.startswith(("[BUILD]", "[DL]", "[EXTRACT]", "[RUN]")):
                line = f"[#7b849b]{ts}[/] [#79b8ff]{safe}[/]"
            else:
                line = f"[#7b849b]{ts}[/] {safe}"
            log.write(line)

        def _set_progress(self, frac: float):
            bar = self.query_one("#progress-bar", ProgressBar)
            bar.update(progress=round(frac * 100.0, 1))

        def _set_status(self, text: str):
            self.query_one("#status-pill", Static).update(text)

        def _sync_cards(self):
            cef_txt = self.core.cef_dir.name if self.core.cef_dir else "Ninguno"
            if cef_txt.startswith("cef_binary_"):
                cef_txt = cef_txt[len("cef_binary_"):]
            cef_txt = cef_txt.split("+", 1)[0]
            if len(cef_txt) > 14:
                cef_txt = cef_txt[:13] + "…"
            vs_short = self.core.vs_label.replace("VS ", "", 1).split(" (", 1)[0]
            self.query_one("#val-cef", Static).update(f"[#7b849b]CEF:[/] [bold]{cef_txt}[/bold]")
            self.query_one("#val-vs", Static).update(f"[#7b849b]VS:[/] [bold]{vs_short}[/bold]")
            self.query_one("#val-comp", Static).update(f"[#7b849b]Comp:[/] [bold]{self.core.compiler_label}[/bold]")
            ninja_txt = "[#3fb950]OK[/]" if self.core.ninja_exe else "[#e3b341]Auto[/]"
            self.query_one("#val-ninja", Static).update(f"[#7b849b]Ninja:[/] [bold]{ninja_txt}[/bold]")
            self.query_one("#profile-strip", Static).update(
                f"[#d2a8ff]Proyecto:[/] {self.core.profile_summary()}   [#7b849b]· Wrapper: {self.core.profile.get('wrapper_source_dir', 'cef_wrapper_source')}[/]"
            )

            sel = self.query_one("#cef-select", Select)
            opts = [(d.name, d.name) for d in self.core.cef_builds] if self.core.cef_builds else [("Sin builds en cef_build/", "")]
            target_val = self.core.cef_dir.name if self.core.cef_dir else ""
            with sel.prevent(Select.Changed):
                if opts != getattr(self, "_last_cef_opts", None):
                    self._last_cef_opts = opts
                    sel.set_options(opts)
                if str(sel.value) != target_val:
                    sel.value = target_val

            cfg_sel = self.query_one("#cfg-select", Select)
            avail_cfgs = self.core.get_available_build_types()
            cfg_opts = [(c, c) for c in avail_cfgs]
            cur_cfg = str(cfg_sel.value or "")
            with cfg_sel.prevent(Select.Changed):
                if cfg_opts != getattr(self, "_last_cfg_opts", None):
                    self._last_cfg_opts = cfg_opts
                    cfg_sel.set_options(cfg_opts)
                cfg_sel.value = cur_cfg if cur_cfg in avail_cfgs else avail_cfgs[0]

        def _set_busy(self, busy: bool):
            self._busy = busy
            for bid in ("#btn-download", "#btn-compile", "#btn-clean"):
                self.query_one(bid, Button).disabled = busy

        def _run_bg(self, fn):
            if self._busy:
                self._append_log("[WARN] Ya hay una operación en curso.")
                return
            self._set_busy(True)
            def _worker():
                try:
                    fn()
                except subprocess.CalledProcessError as e:
                    self._thread_log(f"[ERR] Falló comando ({e.returncode}): {e.cmd}")
                    self._thread_status("Error")
                except Exception as e:
                    self._thread_log(f"[ERR] {e}")
                    self._thread_status("Error")
                finally:
                    self.call_from_thread(self._sync_cards)
                    self.call_from_thread(self._set_busy, False)
            threading.Thread(target=_worker, daemon=True).start()

        def _do_detect(self):
            self.core.detect_environment()

        # ---------- Events & actions ----------
        def on_select_changed(self, event: Select.Changed):
            if event.select.id == "cef-select" and event.value:
                chosen = str(event.value)
                cur = self.core.cef_dir.name if self.core.cef_dir else ""
                if chosen == cur:
                    return
                self.core.select_cef_build(chosen)
                self._sync_cards()
                self._append_log(f"[OK] CEF seleccionado: {chosen}")

        def on_button_pressed(self, event: Button.Pressed):
            mapping = {
                "btn-add-source": self.action_add_source,
                "btn-download": self.action_download,
                "btn-compile": self.action_compile,
                "btn-wizard": self.action_wizard,
                "btn-run": self.action_run_demo,
                "btn-folder": self.action_open_folder,
                "btn-clean": self.action_clean,
            }
            fn = mapping.get(event.button.id)
            if fn:
                fn()

        def action_wizard(self):
            if self._busy:
                self._append_log("[WARN] Ya hay una operación en curso.")
                return
            def _on_done(result):
                if not result:
                    return
                action, updates = result
                self.core.save_profile(updates, persist=True)
                self._sync_cards()
                self._append_log(f"[OK] Perfil actualizado: {self.core.profile_summary()}")
                if action == "export":
                    self._run_bg(self.core.export_project_files)
                elif action == "build":
                    cfg = str(self.query_one("#cfg-select", Select).value or "Release")
                    self._run_bg(lambda: self.core.compile_all(build_type=cfg))
            self.push_screen(ProjectWizardModal(self.core.profile), _on_done)

        def _refresh_sources_select(self, select_id: str = None):
            sel = self.query_one("#source-select", Select)
            opts = [(s["name"], s["id"]) for s in self.core.sources]
            sel.set_options(opts)
            if select_id:
                sel.value = select_id

        def action_add_source(self):
            def _on_added(result):
                if not result:
                    return
                name, stype, url = result
                try:
                    entry = self.core.add_source(name, stype, url)
                    self._refresh_sources_select(select_id=entry["id"])
                except Exception as e:
                    self._append_log(f"[ERR] {e}")
            self.push_screen(AddSourceModal(), _on_added)

        def action_download(self):
            if self._busy:
                self._append_log("[WARN] Ya hay una operación en curso.")
                return
            src_id = str(self.query_one("#source-select", Select).value or "spotify_cdn")
            src = self.core.get_source(src_id)
            self._set_busy(True)
            self._set_status(f"Consultando {src['name']}...")
            self._append_log(f"[INFO] Consultando versiones disponibles en {src['name']}...")

            def _fetch():
                try:
                    plat = self.core._spotify_platform_key()
                    versions = self.core.fetch_available_versions(source_id=src_id, platform_key=plat, limit=40)
                    def _show_picker():
                        self._set_busy(False)
                        self._set_status("Listo")
                        def _on_pick(chosen):
                            if chosen:
                                self._run_bg(lambda: self.core.download_version_entry(chosen))
                            else:
                                self._append_log("[INFO] Descarga cancelada.")
                        self.push_screen(
                            SelectVersionModal(self.core, src_id, src["name"], plat, versions),
                            _on_pick,
                        )
                    self.call_from_thread(_show_picker)
                except Exception as e:
                    self._thread_log(f"[ERR] Error consultando {src['name']}: {e}")
                    self._thread_status("Error")
                    self.call_from_thread(self._set_busy, False)

            threading.Thread(target=_fetch, daemon=True).start()

        def action_compile(self):
            cfg = str(self.query_one("#cfg-select", Select).value or "Release")
            self._run_bg(lambda: self.core.compile_all(build_type=cfg))

        def action_run_demo(self):
            self.core.run_demo()

        def action_open_folder(self):
            self.core.open_output_dir()

        def action_clean(self):
            if self._busy:
                self._append_log("[WARN] Ya hay una operación en curso.")
                return
            cef_name = self.core.cef_dir.name if self.core.cef_dir else "output/"
            def _on_confirm(confirmed: bool):
                if confirmed:
                    self._run_bg(self.core.clean_build)
                else:
                    self._append_log("[INFO] Limpieza cancelada.")
            self.push_screen(ConfirmCleanModal(cef_name), _on_confirm)

        def action_refresh(self):
            self._run_bg(self._do_detect)

    return CEFBuilderTUI()


def run_tui() -> int:
    try:
        app = create_tui_app()
    except ImportError:
        print("Textual no está instalado. Instálalo con:  pip install textual", flush=True)
        print("También puedes usar el modo CLI:          python build.py --status | --compile", flush=True)
        return 1
    app.run()
    return 0


def main():
    parser = argparse.ArgumentParser(description="CEFBuilder - TUI y CLI para compilar CEF y cef_wrapper.dll")
    parser.add_argument("--cli", action="store_true", help="Fuerza modo CLI sin interfaz TUI")
    parser.add_argument("--status", action="store_true", help="Muestra toolchain y builds detectadas")
    parser.add_argument("--download", action="store_true", help="Descarga última build de CEF desde la fuente elegida")
    parser.add_argument("--source", default="spotify_cdn", help="ID de fuente en builder_sources.json (ej. spotify_cdn, magnetite_github)")
    parser.add_argument("--channel", default="stable", choices=["stable", "beta"], help="Canal de CEF en Spotify CDN")
    parser.add_argument("--compile", action="store_true", help="Compila libcef_dll_wrapper y cef_wrapper.dll")
    parser.add_argument("--export-only", action="store_true", help="Solo exporta bindings/módulos/demo a la carpeta de salida")
    parser.add_argument("--config", default="Release", choices=["Release", "Debug"], help="Tipo de compilación")
    parser.add_argument("--cef", default="", help="Nombre de carpeta cef_binary_* en cef_build/")
    parser.add_argument("--output", default="", help="Carpeta de salida personalizada (ej. C:\\MiProyecto\\cef)")
    parser.add_argument("--wrapper-src", default="", help="Carpeta personalizada con código C++ del wrapper")
    parser.add_argument("--lang", default="", choices=["", "python", "cpp", "ffi"], help="Lenguaje destino")
    parser.add_argument("--toolkit", default="", choices=["", "win32", "qt", "wx", "none"], help="Toolkit Python")
    parser.add_argument("--app-name", default="", help="Nombre de la app y esquema <app>:// (Python)")
    parser.add_argument("--no-demo", action="store_true", help="Omitir archivos demo (testCEF.py / main.cpp)")
    parser.add_argument("--copy-wrapper-src", action="store_true", help="Copiar código fuente C++ del wrapper al destino")
    parser.add_argument("--run", action="store_true", help="Ejecuta output/testCEF.py")
    parser.add_argument("--clean", action="store_true", help="Limpia temporales de compilación")
    args = parser.parse_args()

    if args.cli or any((args.status, args.download, args.compile, args.export_only, args.run, args.clean)):
        return run_cli(args)
    return run_tui()


if __name__ == "__main__":
    sys.exit(main())
