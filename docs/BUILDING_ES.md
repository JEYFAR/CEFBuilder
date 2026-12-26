# Compilación y Troubleshooting

**[English](BUILDING.md) | [Español](BUILDING_ES.md)** · [Volver al README](../README_ES.md)

---

## 1. Requisitos

- **SO:** Windows 10 / 11 (64 bits)
- **Python:** 3.10+
- **Visual Studio 2019 / 2022 / 2026** (o **BuildTools**) con:
  - *Desarrollo para el escritorio con C++*
  - *Herramientas de CMake de C++ para Windows*
  - *Windows 10/11 SDK*
- **Opcional (recomendado):**
  - `textual` (`pip install -r requirements.txt`) para la interfaz interactiva en terminal (`build.py` también funciona en modo CLI puro sin dependencias externas).
  - `clang-cl` (LLVM) y `ninja` (`CEFBuilder` detecta ambos automáticamente y descarga `ninja.exe` si no está instalado).

---

## 2. TUI Interactiva y CLI (`build.py`)

Abre la TUI oscura estilo OpenCode en terminal:
```bash
pip install -r requirements.txt
python build.py
```

### Atajos y funciones de la TUI
- **`1 · Descargar CEF`** — Selector de versión y plataforma (`windows64`, `linux64`, `macosarm64`, etc.) con alerta de versiones beta y soporte multi-fuente (`builder_sources.json`):
  - **Spotify CDN (Oficial):** builds `standard` ordenadas semánticamente por versión más reciente.
  - **Magnetite CEF (`magnetite-browser/magnetite-cef`):** binarios CEF precompilados con `proprietary_codecs=true` (H.264/AAC), soporte Widevine y parches de escritorio.
  - **`a · + Fuente`:** añade cualquier repo de GitHub Releases, CDN estilo Spotify o URL directa (`.tar.bz2`, `.tar.xz`, `.tar.gz`, `.zip`).
- **`w · Asistente` (Asistente de Proyecto)** — Guardado en `builder_profile.json`:
  - **Carpeta de salida personalizada** (relativa o absoluta, ej. `C:\MiApp\cef`).
  - **Carpeta de código fuente C++ del wrapper personalizada** (compila tu propio wrapper desde cualquier ruta).
  - **Lenguaje y framework destino:** `Python (win32 / qt / wx / solo bindings)`, `C / C++ (DLL + .lib + .h + CMakeLists.txt + main.cpp)` o `Solo binarios FFI (C#, Rust, Go)`.
  - **`APP_NAME` personalizado** (define carpeta `<APP_NAME>/` y esquema interno `<appname>://`).
  - **Módulos independientes:** ejemplo (`testCEF.py` / `main.cpp`), `navbar.py`, `context_menu.py`, páginas internas + assets (`newtab`, `history`, `downloads`, `settings`) y copia opcional de `wrapper_source/`. Desmarcar el ejemplo **mantiene** los módulos seleccionados exportados para enchufarlos a tu propio script.
- **`2 · Compilar`** — Selector dinámico `Release`/`Debug` (solo muestra los modos que realmente incluye la build de CEF seleccionada).
- **`3 · Ejecutar`** — Lanza `testCEF.py` en tu carpeta destino activa.
- **`4 · Carpeta`** — Abre la carpeta destino activa.
- **`5 · Limpiar`** — Modal de confirmación antes de borrar cachés / salida.

### Modo CLI / CI (sin interfaz)
```bash
python build.py --status
python build.py --download --source spotify_cdn --platform windows64
python build.py --compile --config Release --lang python --toolkit qt --output output --app-name cefsimple
python build.py --export-only --toolkit wx --no-demo --output C:\MiApp\cef
python build.py --compile --lang cpp --output C:\MiAppCpp\cef
python build.py --run
```

---

## 3. Pipeline Incremental con Ninja (`builder_core.py`)

Qué hace **`2 · Compilar`** automáticamente:
1. **Parchea `cmake/cef_variables.cmake` de CEF:** cambia `"/MT"` por `"/MD"` para coincidir con el CRT dinámico de Python, desactiva `/WX` y agrega supresiones de warnings para `clang-cl`.
2. **Compila `libcef_dll_wrapper.lib` (Ninja incremental):** evita re-configurar CMake cuando `build.ninja` y `CMakeCache.txt` ya coinciden con el compilador y tipo de build activos.
3. **Parchea automáticamente `thisdll.h`:** lee `CEF_VERSION_MAJOR/MINOR/PATCH` desde `include/cef_version.h` del CEF activo para que `version.rc` y `cef_wrapper.dll` lleven siempre la versión exacta.
4. **Compila `cef_wrapper.dll` + `cef_helper.exe` propio (~53 KB) en paralelo e incremental con Ninja:**
   - Genera `<cef_dir>/build/cef_wrapper_<config>/build.ninja` con `deps = msvc` (`/showIncludes`) para compilar todos los `*.cpp`, `version.rc` y `helper/cef_helper.cpp` + `helper/cef_helper.rc` (con manifiesto Win10/11 + `logo.ico` + `/STACK:8388608`) en paralelo y detectar cambios en headers automáticamente.
   - Los archivos intermedios (`.obj`, `.res`, `.exp`, `.ninja_deps`) quedan aislados por versión de CEF y config dentro de `<cef_dir>/build/`, manteniendo limpia tu carpeta `output/`.
   - Recompilaciones sin cambios tardan ~2 s (`ninja: no work to do.`).
5. **Sincronización diferencial de runtime y módulos:** copia solo los binarios que cambiaron (`libcef.dll`, `chrome_elf.dll`, `snapshot_blob.bin` / `v8_context_snapshot.bin`, `.pak`, `locales/`), usa tu `cef_helper.exe` propio en lugar del `bootstrap.exe` de 4.1 MB, elimina archivos obsoletos de otras versiones y exporta los bindings, módulos y demo configurados.

---

## 4. Errores comunes y soluciones

| Síntoma | Causa | Solución |
| --- | --- | --- |
| Crash `0x80000003` → `0xc000001d` (`int 3; ud2`) al cerrar con **CEF M160** | Bug upstream de Chromium/CEF ([chromiumembedded/cef#4408](https://github.com/chromiumembedded/cef/issues/4408), milestone M162): `SandboxWin::ShutdownBrokerServices()` dispara `CHECK_IS_TEST()` en Windows con `no_sandbox = true`. | Usa **CEF 158 (última estable)** o **Magnetite CEF 156** (cierre limpio con código `0`), o espera un build M160/M162 con el parche `#4408`. |
| `LINK : fatal error LNK1104` en `cef_wrapper.dll` | Una instancia de `testCEF.py` o un depurador (WinDbg) mantiene bloqueada `cef_wrapper.dll`. | Cierra la app/depurador y vuelve a ejecutar `2 · Compilar`. |
| `ContentMainRun failed with exit code 21` | Otra instancia tiene bloqueado el `ProcessSingleton` en `root_cache_path`. | Cierra la instancia abierta (al relanzar ahora enfoca la ventana existente sin abrir la UI de Chrome) o usa otro `cache_dir` en `app_config.json`. |
| `LNK2038: mismatch detected for 'RuntimeLibrary'` | `libcef_dll_wrapper.lib` quedó compilado con `/MT` en vez de `/MD`. | Borra `cef_build/<cef_dir>/build` y vuelve a compilar con `build.py`. |
| Sale el ícono de Python en la barra de tareas en vez del favicon | Windows agrupa las ventanas de `py`/`python.exe` bajo el AppUserModelID de Python. | Llama `shell32.SetCurrentProcessExplicitAppUserModelID("tu.app.id")` antes de crear ventanas (ya incluido en los 3 demos `cefsimple`). |
| `ctypes.ArgumentError: expected LP_WNDCLASSEXW` | Dos módulos modificaron el singleton global `ctypes.windll.user32` con clases `Structure` distintas. | Usa instancias aisladas `ctypes.WinDLL("user32", use_last_error=True)` por módulo. |
| Crash o congelamiento al llamar APIs GUI dentro de un callback | Invocar el toolkit directamente dentro de un callback C puede re-entrar al loop o romper reglas de GIL/hilos. | Encola datos primitivos en `queue.SimpleQueue()` y procésalos en el hilo principal (usado en `win32`, `wx` y `browser_widget.py`). |
| Crash al arrancar tras actualizar CEF | `cef_wrapper.dll` y `libcef.dll` / `cef_wrapper.exe` en `output/` son de versiones distintas de CEF. | Vuelve a ejecutar `2 · Compilar` en `build.py` para sincronizar `thisdll.h`, `cef_wrapper.dll` y los binarios del mismo `cef_binary_*`. |
