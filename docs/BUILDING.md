# Building & Troubleshooting

**[English](BUILDING.md) | [Español](BUILDING_ES.md)** · [Back to README](../README.md)

---

## 1. Requirements

- **OS:** Windows 10 / 11 (64-bit)
- **Python:** 3.10+
- **Visual Studio 2019 / 2022 / 2026** (or **BuildTools**) with:
  - *Desktop development with C++*
  - *C++ CMake tools for Windows*
  - *Windows 10/11 SDK*
- **Optional (recommended):**
  - `textual` (`pip install -r requirements.txt`) for the interactive terminal UI (`build.py` also works in pure CLI mode without pip dependencies).
  - `clang-cl` (LLVM) and `ninja` (`CEFBuilder` auto-detects both and downloads `ninja.exe` automatically if missing).

---

## 2. Interactive TUI & CLI (`build.py`)

Launch the OpenCode-style Textual TUI:
```bash
pip install -r requirements.txt
python build.py
```

### TUI Shortcuts & Features
- **`1 · Descargar CEF`** — Opens the version & platform picker (`windows64`, `linux64`, `macosarm64`, etc.) with beta alerts and multi-source support (`builder_sources.json`):
  - **Spotify CDN (Official):** standard builds sorted semantically by newest version.
  - **Magnetite CEF (`magnetite-browser/magnetite-cef`):** prebuilt CEF binaries with `proprietary_codecs=true` (H.264/AAC), Widevine support, and extra desktop patches.
  - **`a · + Fuente`:** add any custom GitHub Releases repo, Spotify-compatible CDN, or direct archive URL (`.tar.bz2`, `.tar.xz`, `.tar.gz`, `.zip`).
- **`w · Asistente` (Project Wizard)** — Persisted in `builder_profile.json`:
  - Custom **output workspace path** (relative or absolute, e.g. `C:\MyApp\cef`).
  - Custom **C++ wrapper source directory** (compile your own wrapper from anywhere).
  - Target **language & framework**: `Python (win32 / qt / wx / bindings only)`, `C / C++ (DLL + .lib + .h + CMakeLists.txt + main.cpp)`, or `FFI binaries (C#, Rust, Go)`.
  - Custom **`APP_NAME`** (sets config folder `<APP_NAME>/` and internal scheme `<appname>://`).
  - Independent **module checkboxes**: `testCEF.py` / `main.cpp` demo, `navbar.py`, `context_menu.py`, internal pages + assets (`newtab`, `history`, `downloads`, `settings`), and optional copy of `wrapper_source/`. Unchecking the demo **keeps** the selected modules exported for your own main script.
- **`2 · Compilar`** — Dynamic `Release`/`Debug` selector (only exposes configs actually shipped by the selected CEF build).
- **`3 · Ejecutar`** — Launches `testCEF.py` in your active output directory.
- **`4 · Carpeta`** — Opens your active output directory.
- **`5 · Limpiar`** — Confirmation modal before wiping build caches / output.

### Headless / CI CLI Flags
```bash
python build.py --status
python build.py --download --source spotify_cdn --platform windows64
python build.py --compile --config Release --lang python --toolkit qt --output output --app-name cefsimple
python build.py --export-only --toolkit wx --no-demo --output C:\MyApp\cef
python build.py --compile --lang cpp --output C:\MyCppApp\cef
python build.py --run
```

---

## 3. Incremental Build Pipeline (`builder_core.py`)

What **`2 · Compilar`** does automatically:
1. **Patches CEF's `cmake/cef_variables.cmake`:** switches `"/MT"` to `"/MD"` to match Python's dynamic CRT, disables `/WX`, and adds `clang-cl` warning suppressions.
2. **Builds `libcef_dll_wrapper.lib` (incremental Ninja):** skips CMake reconfiguration whenever `build.ninja` and `CMakeCache.txt` already match the compiler and build config.
3. **Auto-patches `thisdll.h`:** reads `CEF_VERSION_MAJOR/MINOR/PATCH` from the selected CEF's `include/cef_version.h` so `version.rc` and `cef_wrapper.dll` always embed the exact CEF version.
4. **Builds `cef_wrapper.dll` + custom `cef_helper.exe` (~53 KB) with parallel incremental Ninja:**
   - Generates `<cef_dir>/build/cef_wrapper_<config>/build.ninja` with `deps = msvc` (`/showIncludes`) so all `*.cpp` files, `version.rc`, and `helper/cef_helper.cpp` + `helper/cef_helper.rc` (with Win10/11 manifest + `logo.ico` + `/STACK:8388608`) compile in parallel and track header changes automatically.
   - Intermediate files (`.obj`, `.res`, `.exp`, `.ninja_deps`) stay isolated per CEF version & config inside `<cef_dir>/build/` — never cluttering your `output/` directory.
   - Rebuilds with no changes finish in ~2 s (`ninja: no work to do.`).
5. **Differential runtime & module sync:** copies only changed runtime binaries (`libcef.dll`, `chrome_elf.dll`, `snapshot_blob.bin` / `v8_context_snapshot.bin`, `.pak`, `locales/`), uses your custom `cef_helper.exe` instead of CEF's 4.1 MB `bootstrap.exe`, removes stale cross-version artifacts, and exports your selected bindings, modules, and demo.

---

## 4. Common Issues & Fixes

| Symptom | Cause | Fix |
| --- | --- | --- |
| Crash `0x80000003` → `0xc000001d` (`int 3; ud2`) on exit with **CEF M160** | Upstream Chromium/CEF bug ([chromiumembedded/cef#4408](https://github.com/chromiumembedded/cef/issues/4408), milestone M162): `SandboxWin::ShutdownBrokerServices()` hits `CHECK_IS_TEST()` on Windows when `no_sandbox = true`. | Use **CEF 158 (latest stable)** or **Magnetite CEF 156** (clean exit code `0`), or wait for an M160/M162 build with the `#4408` patch. |
| `LINK : fatal error LNK1104` on `cef_wrapper.dll` | A running `testCEF.py` or debugger (WinDbg) still holds `cef_wrapper.dll` open. | Close the running app/debugger and re-run `2 · Compilar`. |
| `ContentMainRun failed with exit code 21` | Another instance holds the `ProcessSingleton` lock on `root_cache_path`. | Close the running instance (relaunching now focuses the existing window without opening Chrome UI) or use a separate `cache_dir` in `app_config.json`. |
| `LNK2038: mismatch detected for 'RuntimeLibrary'` | `libcef_dll_wrapper.lib` was compiled with `/MT` instead of `/MD`. | Delete `cef_build/<cef_dir>/build` and recompile with `build.py`. |
| Python taskbar icon shows instead of favicon | Windows groups `py`/`python.exe` windows under Python's default AppUserModelID. | Call `shell32.SetCurrentProcessExplicitAppUserModelID("your.app.id")` before creating windows (already wired in all `cefsimple` demos). |
| `ctypes.ArgumentError: expected LP_WNDCLASSEXW` | Two modules mutated the shared `ctypes.windll.user32` singleton with different `Structure` classes. | Use isolated `ctypes.WinDLL("user32", use_last_error=True)` instances per module. |
| Crash or freeze when calling GUI APIs in a callback | Calling GUI toolkit methods directly inside a C callback can re-enter the event loop or violate GIL/thread rules. | Push primitive data into `queue.SimpleQueue()` and drain it on the UI thread (used by `win32`, `wx`, and `browser_widget.py`). |
| Browser version mismatch / crash on startup | `cef_wrapper.dll` and `libcef.dll` / `cef_wrapper.exe` in `output/` came from different CEF versions. | Re-run `2 · Compilar` in `build.py` so `thisdll.h`, `cef_wrapper.dll`, and the runtime binaries are synced from the same `cef_binary_*` folder. |
