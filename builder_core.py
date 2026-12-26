"""
builder_core.py - Motor de compilación desacoplado de la interfaz para CEFBuilder.

Gestiona detección de toolchain (VS / Clang-cl / Ninja / CMake), descarga de builds
de CEF, compilación de libcef_dll_wrapper y cef_wrapper.dll, y sincronización de output/.
"""
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tarfile
import urllib.request
import zipfile
from pathlib import Path


DEFAULT_CEF_SOURCES = [
    {
        "id": "spotify_cdn",
        "name": "Spotify CDN (Oficial)",
        "type": "spotify_cdn",
        "url": "https://cef-builds.spotifycdn.com/index.json",
    },
    {
        "id": "magnetite_github",
        "name": "Magnetite CEF (GitHub · Codecs + Parches)",
        "type": "github_releases",
        "url": "magnetite-browser/magnetite-cef",
    },
]


DEFAULT_BUILD_PROFILE = {
    "output_dir": "output",
    "wrapper_source_dir": "cef_wrapper_source",
    "language": "python",       # python | cpp | ffi
    "toolkit": "win32",         # win32 | qt | wx | none
    "app_name": "cefsimple",
    "modules": {
        "include_demo": True,
        "navbar": True,
        "context_menu": True,
        "internal_pages": True,
        "copy_wrapper_source": False,
    },
}

_CPP_DEMO_MAIN = r'''// Ejemplo mínimo en C++ consumiendo cef_wrapper.dll + cef_wrapper.h
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include "cef_wrapper.h"

static HWND g_hwnd = nullptr;

static LRESULT CALLBACK WndProc(HWND hwnd, UINT msg, WPARAM wParam, LPARAM lParam) {
    switch (msg) {
        case WM_SIZE:
            cefwrapper_resize_browser(reinterpret_cast<cefw_uint64>(hwnd), LOWORD(lParam), HIWORD(lParam));
            return 0;
        case WM_SETFOCUS:
            cefwrapper_set_focus(reinterpret_cast<cefw_uint64>(hwnd), 1);
            return 0;
        case WM_CLOSE:
            cefwrapper_destroy_browser(reinterpret_cast<cefw_uint64>(hwnd));
            DestroyWindow(hwnd);
            return 0;
        case WM_DESTROY:
            PostQuitMessage(0);
            return 0;
    }
    return DefWindowProcW(hwnd, msg, wParam, lParam);
}

int WINAPI wWinMain(HINSTANCE hInstance, HINSTANCE, PWSTR, int nCmdShow) {
    const wchar_t* argv[] = { L"", nullptr };
    if (!cefwrapper_initialize(L"userdata", L"es-419", 1, argv)) return 1;

    WNDCLASSEXW wc = { sizeof(wc) };
    wc.lpfnWndProc = WndProc;
    wc.hInstance = hInstance;
    wc.hCursor = LoadCursor(nullptr, IDC_ARROW);
    wc.lpszClassName = L"CEFWrapperCppDemo";
    RegisterClassExW(&wc);

    g_hwnd = CreateWindowExW(
        0, wc.lpszClassName, L"CEF Wrapper C++ Demo",
        WS_OVERLAPPEDWINDOW | WS_CLIPCHILDREN,
        CW_USEDEFAULT, CW_USEDEFAULT, 1024, 768,
        nullptr, nullptr, hInstance, nullptr);
    ShowWindow(g_hwnd, nCmdShow);

    RECT rc{};
    GetClientRect(g_hwnd, &rc);
    cefwrapper_create_browser(
        reinterpret_cast<cefw_uint64>(g_hwnd),
        "https://www.google.com",
        rc.right - rc.left,
        rc.bottom - rc.top);

    UINT_PTR timer = SetTimer(nullptr, 0, 16, nullptr);
    MSG msg{};
    while (GetMessageW(&msg, nullptr, 0, 0) > 0) {
        if (msg.message == WM_TIMER && !msg.hwnd) {
            cefwrapper_do_message_loop_work();
        } else {
            TranslateMessage(&msg);
            DispatchMessageW(&msg);
        }
    }
    if (timer) KillTimer(nullptr, timer);
    cefwrapper_shutdown();
    return 0;
}
'''

_CPP_DEMO_CMAKE = r'''cmake_minimum_required(VERSION 3.20)
project(cef_wrapper_demo LANGUAGES CXX)
set(CMAKE_CXX_STANDARD 20)

add_executable(cef_demo WIN32 main.cpp)
target_include_directories(cef_demo PRIVATE "${CMAKE_CURRENT_SOURCE_DIR}")
target_link_libraries(cef_demo PRIVATE "${CMAKE_CURRENT_SOURCE_DIR}/cef_wrapper.lib" user32 gdi32)
'''


class BuilderCore:
    def __init__(self, builder_dir: Path = None, on_log=None, on_progress=None, on_status=None):
        self.builder_dir = Path(builder_dir).resolve() if builder_dir else Path(__file__).resolve().parent
        self.cef_download_dir = self.builder_dir / "cef_build"
        self.builtin_source_dir = self.builder_dir / "cef_wrapper_source"
        self.sources_file = self.builder_dir / "builder_sources.json"
        self.profile_file = self.builder_dir / "builder_profile.json"

        self._on_log = on_log or (lambda msg: print(msg, flush=True))
        self._on_progress = on_progress or (lambda _v: None)
        self._on_status = on_status or (lambda _s: None)

        self.profile = self.load_profile()
        self.output_dir = self._resolve_dir(self.profile.get("output_dir", "output"))
        self.source_dir = self._resolve_dir(self.profile.get("wrapper_source_dir", "cef_wrapper_source"))
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.sources = self.load_sources()

        # Toolchain state
        self.vs_base = None
        self.vs_version = None
        self.vs_label = "No encontrado"
        self.msbuild_exe = None
        self.cl_exe = None
        self.clang_cl_exe = None
        self.link_exe = None
        self.rc_exe = None
        self.cmake_exe = None
        self.ninja_exe = None
        self.compiler_label = "No encontrado"
        self.env = os.environ.copy()

        # CEF state
        self.cef_builds = []
        self.cef_dir = None

    def log(self, msg: str):
        self._on_log(msg)

    def set_progress(self, value: float):
        self._on_progress(max(0.0, min(1.0, float(value))))

    def set_status(self, text: str):
        self._on_status(text)

    # ---------- Build Profile (Project Wizard) ----------
    def _resolve_dir(self, raw: str) -> Path:
        p = Path((raw or "").strip() or "output")
        if p.is_absolute():
            return p.resolve()
        return (self.builder_dir / p).resolve()

    def load_profile(self) -> dict:
        merged = {
            **DEFAULT_BUILD_PROFILE,
            "modules": dict(DEFAULT_BUILD_PROFILE["modules"]),
        }
        if self.profile_file.is_file():
            try:
                loaded = json.loads(self.profile_file.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    for k, v in loaded.items():
                        if k == "modules" and isinstance(v, dict):
                            merged["modules"].update(v)
                        elif k in merged:
                            merged[k] = v
            except Exception:
                pass
        return merged

    def save_profile(self, updates: dict, persist: bool = True) -> dict:
        for k in ("output_dir", "wrapper_source_dir", "language", "toolkit", "app_name"):
            if k in updates and isinstance(updates[k], str):
                self.profile[k] = updates[k].strip()
        if isinstance(updates.get("modules"), dict):
            self.profile.setdefault("modules", {}).update(
                {mk: bool(mv) for mk, mv in updates["modules"].items()}
            )
        if not self.profile.get("output_dir"):
            self.profile["output_dir"] = "output"
        if not self.profile.get("wrapper_source_dir"):
            self.profile["wrapper_source_dir"] = "cef_wrapper_source"
        if not self.profile.get("app_name"):
            self.profile["app_name"] = "cefsimple"

        self.output_dir = self._resolve_dir(self.profile["output_dir"])
        self.source_dir = self._resolve_dir(self.profile["wrapper_source_dir"])
        self.output_dir.mkdir(parents=True, exist_ok=True)
        if persist:
            try:
                self.profile_file.write_text(
                    json.dumps(self.profile, indent=2, ensure_ascii=False) + "\n",
                    encoding="utf-8",
                )
            except OSError:
                pass
        return self.profile

    def profile_summary(self) -> str:
        lang = self.profile.get("language", "python")
        tk = self.profile.get("toolkit", "win32")
        lang_txt = f"Python ({tk})" if lang == "python" else ("C/C++" if lang == "cpp" else "FFI / Binarios")
        out_txt = self.profile.get("output_dir", "output")
        return f"{lang_txt}  →  {out_txt}"

    # ---------- Detection ----------
    def detect_environment(self):
        self.set_status("Detectando toolchain...")
        if sys.platform == "win32":
            self._detect_windows_toolchain()
        else:
            self._detect_unix_toolchain()

        self.ninja_exe = self.get_or_download_ninja(allow_download=False)
        self.refresh_cef_builds()
        self.set_status("Listo")

    def _detect_windows_toolchain(self):
        vs_versions = [
            ("2026 (v18)", "18", "Visual Studio 18 2026"),
            ("2022 (v17)", "17", "Visual Studio 17 2022"),
            ("2022", "2022", "Visual Studio 17 2022"),
            ("2019", "2019", "Visual Studio 16 2019"),
        ]
        editions = ["BuildTools", "Community", "Professional", "Enterprise"]
        roots = [
            os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"),
            os.environ.get("ProgramFiles", r"C:\Program Files"),
        ]

        for label, ver_dir, generator in vs_versions:
            for root in roots:
                for ed in editions:
                    vs_base = Path(root) / "Microsoft Visual Studio" / ver_dir / ed
                    if not vs_base.is_dir():
                        continue
                    vc_tools = vs_base / "VC" / "Tools" / "MSVC"
                    if not vc_tools.is_dir():
                        continue
                    vers = sorted([d for d in vc_tools.iterdir() if d.is_dir()], reverse=True)
                    if not vers:
                        continue
                    bin_dir = vers[0] / "bin" / "Hostx64" / "x64"
                    cl_exe = bin_dir / "cl.exe"
                    link_exe = bin_dir / "link.exe"
                    if not cl_exe.is_file() or not link_exe.is_file():
                        continue

                    self.vs_base = str(vs_base)
                    self.vs_version = generator
                    self.vs_label = f"VS {label} ({ed})"
                    self.cl_exe = str(cl_exe)
                    self.link_exe = str(link_exe)

                    ms = vs_base / "MSBuild" / "Current" / "Bin" / "MSBuild.exe"
                    self.msbuild_exe = str(ms) if ms.is_file() else None

                    cm = vs_base / "Common7" / "IDE" / "CommonExtensions" / "Microsoft" / "CMake" / "CMake" / "bin" / "cmake.exe"
                    self.cmake_exe = str(cm) if cm.is_file() else shutil.which("cmake")

                    # Windows SDK rc.exe
                    sdk_base = Path(r"C:\Program Files (x86)\Windows Kits\10\bin")
                    if sdk_base.is_dir():
                        for sdk_ver in sorted([d for d in sdk_base.iterdir() if d.is_dir()], reverse=True):
                            cand = sdk_ver / "x64" / "rc.exe"
                            if cand.is_file():
                                self.rc_exe = str(cand)
                                break

                    # Clang-cl
                    clang = shutil.which("clang-cl")
                    if not clang:
                        c2 = vs_base / "VC" / "Tools" / "Llvm" / "x64" / "bin" / "clang-cl.exe"
                        if c2.is_file():
                            clang = str(c2)
                    self.clang_cl_exe = clang
                    self.compiler_label = "clang-cl" if clang else "MSVC cl.exe"

                    self._load_vcvars()
                    self.log(f"[OK] Toolchain listo: {self.vs_label} · {self.compiler_label}")
                    return

        self.vs_label = "No encontrado"
        self.compiler_label = "No encontrado"
        self.log("[WARN] No se detectó Visual Studio / BuildTools en el sistema.")

    def _detect_unix_toolchain(self):
        self.cmake_exe = shutil.which("cmake")
        cxx = shutil.which("clang++") or shutil.which("g++")
        self.clang_cl_exe = cxx
        self.vs_label = f"{platform.system()} ({platform.machine()})"
        self.compiler_label = Path(cxx).name if cxx else "No encontrado"
        self.log(f"[OK] Entorno {self.vs_label} · compilador: {self.compiler_label}")

    def _load_vcvars(self):
        if not self.vs_base:
            return
        vcvars = Path(self.vs_base) / "VC" / "Auxiliary" / "Build" / "vcvars64.bat"
        if not vcvars.is_file():
            return
        try:
            out = subprocess.check_output(f'"{vcvars}" && set', shell=True, text=True)
            for line in out.splitlines():
                if "=" in line:
                    k, v = line.split("=", 1)
                    self.env[k] = v
                    os.environ[k] = v
        except Exception as e:
            self.log(f"[WARN] No se pudo cargar vcvars64.bat: {e}")

    def get_or_download_ninja(self, allow_download: bool = True):
        found = shutil.which("ninja")
        if found:
            return str(Path(found).resolve())
        ninja_name = "ninja.exe" if sys.platform == "win32" else "ninja"
        local = self.builder_dir / ninja_name
        if local.is_file():
            return str(local.resolve())
        if not allow_download:
            return None

        self.log("[INFO] Descargando Ninja desde GitHub Releases...")
        if sys.platform == "win32":
            zname = "ninja-win.zip"
        elif sys.platform == "darwin":
            zname = "ninja-mac.zip"
        else:
            zname = "ninja-linux.zip"
        zip_path = self.builder_dir / zname
        url = f"https://github.com/ninja-build/ninja/releases/latest/download/{zname}"
        urllib.request.urlretrieve(url, zip_path)
        with zipfile.ZipFile(zip_path, "r") as zf:
            zf.extractall(self.builder_dir)
        zip_path.unlink(missing_ok=True)
        if sys.platform != "win32" and local.exists():
            os.chmod(local, 0o755)
        self.log(f"[OK] Ninja descargado en {local}")
        return str(local.resolve())

    def refresh_cef_builds(self) -> list:
        if not self.cef_download_dir.is_dir():
            self.cef_builds = []
            self.cef_dir = None
            return []
        self.cef_builds = sorted(
            [d for d in self.cef_download_dir.iterdir() if d.is_dir() and d.name.startswith("cef_binary")],
            key=lambda p: p.name,
            reverse=True,
        )
        if self.cef_builds:
            if self.cef_dir not in self.cef_builds:
                self.cef_dir = self.cef_builds[0]
        else:
            self.cef_dir = None
        return self.cef_builds

    def select_cef_build(self, name_or_path: str):
        for d in self.cef_builds:
            if d.name == name_or_path or str(d) == name_or_path:
                self.cef_dir = d
                return d
        return self.cef_dir

    def get_available_build_types(self, cef_dir: Path = None) -> list:
        """Devuelve ['Release'], ['Debug'] o ['Release', 'Debug'] según lo que realmente incluya la build."""
        target = cef_dir or self.cef_dir
        if not target or not target.is_dir():
            return ["Release"]
        found = []
        for cfg in ("Release", "Debug"):
            cfg_dir = target / cfg
            if not cfg_dir.is_dir():
                continue
            if sys.platform == "win32":
                if (cfg_dir / "libcef.lib").is_file():
                    found.append(cfg)
            else:
                if any(cfg_dir.iterdir()):
                    found.append(cfg)
        return found or ["Release"]

    # ---------- CEF Sources ----------
    def load_sources(self) -> list:
        if self.sources_file.is_file():
            try:
                data = json.loads(self.sources_file.read_text(encoding="utf-8"))
                if isinstance(data, list) and data:
                    changed = False
                    for s in data:
                        if s.get("id") == "magnetite_github" and s.get("url") == "Magnetite-CEF/magnetite":
                            s["url"] = "magnetite-browser/magnetite-cef"
                            changed = True
                    if changed:
                        self._save_sources(data)
                    return data
            except Exception:
                pass
        defaults = [dict(s) for s in DEFAULT_CEF_SOURCES]
        self._save_sources(defaults)
        return defaults

    def _save_sources(self, sources: list):
        try:
            self.sources_file.write_text(
                json.dumps(sources, indent=2, ensure_ascii=False) + "\n",
                encoding="utf-8",
            )
        except OSError:
            pass

    def add_source(self, name: str, source_type: str, url: str) -> dict:
        name = (name or "").strip()
        url = (url or "").strip()
        source_type = (source_type or "direct_url").strip().lower()
        if not name or not url:
            raise ValueError("Debes indicar un nombre y una URL o repositorio.")
        if source_type not in ("spotify_cdn", "github_releases", "direct_url"):
            raise ValueError(f"Tipo de fuente no válido: {source_type}")
        slug = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_") or "custom"
        existing_ids = {s.get("id") for s in self.sources}
        sid = slug
        i = 2
        while sid in existing_ids:
            sid = f"{slug}_{i}"
            i += 1
        entry = {"id": sid, "name": name, "type": source_type, "url": url}
        self.sources.append(entry)
        self._save_sources(self.sources)
        self.log(f"[OK] Fuente añadida: {name} ({source_type})")
        return entry

    def get_source(self, source_id: str) -> dict:
        for s in self.sources:
            if s.get("id") == source_id:
                return s
        return self.sources[0] if self.sources else dict(DEFAULT_CEF_SOURCES[0])

    # ---------- Download CEF ----------
    def _spotify_platform_key(self) -> str:
        if sys.platform == "win32":
            return "windows64"
        if sys.platform == "darwin":
            return "macosarm64" if platform.machine().lower() in ("arm64", "aarch64") else "macosx64"
        return "linux64"

    def _download_with_progress(self, url: str, dest: Path, label: str):
        self.log(f"[DL] Descargando {label}...")
        self.set_status(f"Descargando {label}...")
        req = urllib.request.Request(url, headers={"User-Agent": "CEFBuilder/1.0"})
        with urllib.request.urlopen(req, timeout=30) as resp:
            total = int(resp.headers.get("Content-Length") or 0)
            done = 0
            with open(dest, "wb") as f:
                while True:
                    chunk = resp.read(262144)
                    if not chunk:
                        break
                    f.write(chunk)
                    done += len(chunk)
                    if total > 0:
                        self.set_progress(min(0.85, (done / total) * 0.85))

    def _extract_archive(self, archive_path: Path):
        self.log(f"[EXTRACT] Extrayendo {archive_path.name}...")
        self.set_status(f"Extrayendo {archive_path.name}...")
        self.set_progress(0.9)
        low = archive_path.name.lower()
        if low.endswith(".zip"):
            with zipfile.ZipFile(archive_path, "r") as zf:
                zf.extractall(self.cef_download_dir)
        elif low.endswith((".tar.bz2", ".tbz2")):
            with tarfile.open(archive_path, "r:bz2") as tar:
                tar.extractall(self.cef_download_dir)
        elif low.endswith((".tar.gz", ".tgz")):
            with tarfile.open(archive_path, "r:gz") as tar:
                tar.extractall(self.cef_download_dir)
        elif low.endswith(".tar.xz"):
            with tarfile.open(archive_path, "r:xz") as tar:
                tar.extractall(self.cef_download_dir)
        else:
            raise RuntimeError(f"Formato de archivo no soportado: {archive_path.name}")

    ALL_PLATFORMS = [
        ("Windows x64 (windows64)", "windows64"),
        ("Windows ARM64 (windowsarm64)", "windowsarm64"),
        ("Windows x86 (windows32)", "windows32"),
        ("Linux x64 (linux64)", "linux64"),
        ("Linux ARM64 (linuxarm64)", "linuxarm64"),
        ("macOS Apple Silicon (macosarm64)", "macosarm64"),
        ("macOS Intel (macosx64)", "macosx64"),
    ]

    def _parse_version_tuple(self, ver_str: str) -> tuple:
        nums = re.findall(r"\d+", ver_str or "")
        return tuple(int(x) for x in nums[:4])

    def fetch_available_versions(self, source_id: str = "spotify_cdn", platform_key: str = None, limit: int = 40) -> list:
        """Consulta la fuente y devuelve lista de versiones disponibles para `platform_key`.

        Cada item es un dict: `{label, filename, url, size_mb, channel, version, file_type, platform}`.
        - Spotify CDN: solo archivos `type == 'standard'`, deduplicados y ordenados por versión más reciente.
        - GitHub Releases: todos los assets comprimidos que coincidan con `platform_key`.
        - URL directa: devuelve una única entrada lista para descargar.
        """
        src = self.get_source(source_id)
        stype = src.get("type", "spotify_cdn")
        surl = src.get("url", "")
        plat = platform_key or self._spotify_platform_key()

        if stype == "spotify_cdn":
            base_url = surl.rsplit("/", 1)[0]
            req = urllib.request.Request(surl, headers={"User-Agent": "CEFBuilder/1.0"})
            with urllib.request.urlopen(req, timeout=20) as r:
                data = json.loads(r.read().decode("utf-8"))
            versions = data.get(plat, {}).get("versions", [])
            items = []
            seen_vers = set()
            for v in versions:
                std = [f for f in (v.get("files") or []) if f.get("type") == "standard"]
                if not std:
                    continue
                finfo = std[0]
                fname = finfo["name"]
                chan = (v.get("channel") or "unknown").lower()
                ver = v.get("cef_version") or fname
                if ver in seen_vers:
                    continue
                seen_vers.add(ver)
                sz_mb = round((finfo.get("size") or 0) / (1024 * 1024), 1)
                tag = "BETA" if chan != "stable" else "STABLE"
                items.append({
                    "version": ver,
                    "channel": chan,
                    "is_beta": chan != "stable",
                    "file_type": "standard",
                    "platform": plat,
                    "filename": fname,
                    "url": f"{base_url}/{fname}",
                    "size_mb": sz_mb,
                    "label": f"{ver} ({tag}) · {sz_mb} MB" if sz_mb else f"{ver} ({tag})",
                    "_sort": self._parse_version_tuple(ver),
                })
            items.sort(key=lambda x: x["_sort"], reverse=True)
            for it in items:
                it.pop("_sort", None)
            return items[:limit]

        if stype == "github_releases":
            raw = surl.strip().rstrip("/")
            if raw.startswith(("http://", "https://")):
                if "api.github.com/repos/" in raw:
                    api_url = raw if raw.endswith("/releases") else f"{raw}/releases"
                else:
                    m = re.search(r"github\.com/([^/]+/[^/]+)", raw)
                    if not m:
                        raise RuntimeError(f"URL de GitHub no reconocida: {raw}")
                    api_url = f"https://api.github.com/repos/{m.group(1)}/releases"
            else:
                api_url = f"https://api.github.com/repos/{raw}/releases"

            req = urllib.request.Request(api_url, headers={"User-Agent": "CEFBuilder/1.0", "Accept": "application/vnd.github+json"})
            with urllib.request.urlopen(req, timeout=20) as r:
                releases = json.loads(r.read().decode("utf-8"))
            if isinstance(releases, dict):
                releases = [releases]

            plat_tokens = {
                "windows64": ("windows64", "win64", "win_x64"),
                "windows32": ("windows32", "win32", "win_x86"),
                "windowsarm64": ("windowsarm64", "winarm64", "win_arm64"),
                "linux64": ("linux64", "linux_x64"),
                "linuxarm64": ("linuxarm64", "linux_arm64"),
                "macosx64": ("macosx64", "mac_x64"),
                "macosarm64": ("macosarm64", "mac_arm64"),
            }.get(plat, (plat,))

            items = []
            for rel in releases:
                if rel.get("draft"):
                    continue
                tag = rel.get("tag_name") or rel.get("name") or ""
                is_pre = bool(rel.get("prerelease")) or ("beta" in tag.lower()) or ("rc" in tag.lower())
                chan = "pre-release" if is_pre else "release"
                for a in (rel.get("assets") or []):
                    aname = a.get("name") or ""
                    low = aname.lower()
                    if not low.endswith((".tar.bz2", ".tar.gz", ".tar.xz", ".zip")):
                        continue
                    if not any(tok in low for tok in plat_tokens):
                        continue
                    sz_mb = round((a.get("size") or 0) / (1024 * 1024), 1)
                    ftype = "minimal" if "minimal" in low else ("standard" if "standard" in low else "archive")
                    badge = "BETA" if is_pre else "RELEASE"
                    items.append({
                        "version": tag or aname,
                        "channel": chan,
                        "is_beta": is_pre,
                        "file_type": ftype,
                        "platform": plat,
                        "filename": aname,
                        "url": a["browser_download_url"],
                        "size_mb": sz_mb,
                        "label": f"{aname} ({badge}) · {sz_mb} MB" if sz_mb else f"{aname} ({badge})",
                    })
                    if len(items) >= limit:
                        return items
            return items

        if stype == "direct_url":
            fname = Path(surl.split("?", 1)[0]).name or "cef_custom.tar.bz2"
            return [{
                "version": fname,
                "channel": "direct",
                "is_beta": False,
                "file_type": "direct",
                "platform": plat,
                "filename": fname,
                "url": surl,
                "size_mb": 0,
                "label": f"{fname} (URL directa)",
            }]

        raise RuntimeError(f"Tipo de fuente desconocido: {stype}")

    def download_version_entry(self, entry: dict):
        """Descarga y extrae una entrada específica devuelta por `fetch_available_versions`."""
        filename = entry["filename"]
        url = entry["url"]
        self.cef_download_dir.mkdir(exist_ok=True)
        archive_path = self.cef_download_dir / filename
        if not archive_path.exists():
            self._download_with_progress(url, archive_path, filename)
        else:
            self.log(f"[INFO] Archivo ya descargado: {filename}")
        self._extract_archive(archive_path)
        self.refresh_cef_builds()
        self.set_progress(1.0)
        self.set_status("Descarga completa")
        self.log(f"[OK] CEF listo: {self.cef_dir.name if self.cef_dir else filename}")

    def download_cef(self, channel: str = "stable", source_id: str = "spotify_cdn"):
        src = self.get_source(source_id)
        self.set_status(f"Consultando {src.get('name', source_id)}...")
        self.set_progress(0.02)
        versions = self.fetch_available_versions(source_id=source_id, limit=30)
        if not versions:
            raise RuntimeError(f"No se encontraron versiones compatibles en {src.get('name', source_id)}")
        if src.get("type") == "spotify_cdn" and channel:
            preferred = [v for v in versions if v.get("channel") == channel]
            chosen = preferred[0] if preferred else versions[0]
        else:
            chosen = versions[0]
        self.download_version_entry(chosen)

    # ---------- Compilation ----------
    def _run_streamed(self, cmd, cwd=None, prog_start=None, prog_end=None, show_lines=True):
        proc = subprocess.Popen(
            cmd, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, encoding="utf-8", errors="replace", env=self.env,
        )
        ninja_re = re.compile(r"\[(\d+)/(\d+)\]")
        for raw in proc.stdout:
            line = raw.rstrip()
            if not line:
                continue
            if prog_start is not None and prog_end is not None:
                m = ninja_re.search(line)
                if m:
                    done, total = int(m.group(1)), int(m.group(2))
                    if total > 0:
                        self.set_progress(prog_start + (done / total) * (prog_end - prog_start))
                        self.set_status(f"Compilando libcef_dll_wrapper [{done}/{total}]")
            if show_lines:
                self.log(line)
        proc.wait()
        if proc.returncode != 0:
            raise subprocess.CalledProcessError(proc.returncode, cmd)

    def patch_cef_cmake(self, cef_dir: Path) -> bool:
        cmake_file = cef_dir / "cmake" / "cef_variables.cmake"
        if not cmake_file.is_file():
            return False
        content = cmake_file.read_text(encoding="utf-8")
        modified = False
        if "/MP" in content and "# /MP" not in content:
            content = content.replace("    /MP", "    # /MP")
            modified = True
        if "/WX" in content and "# /WX" not in content:
            content = content.replace("    /WX", "    # /WX")
            modified = True
        for flag in ("-Qunused-arguments", "-Wno-missing-field-initializers", "-Wno-unused-variable", "-Wno-unused-command-line-argument"):
            if flag not in content:
                content = content.replace("list(APPEND CEF_COMPILER_FLAGS\n", f"list(APPEND CEF_COMPILER_FLAGS\n    {flag}\n")
                modified = True
        if '"/MT"' in content:
            content = content.replace('"/MT"', '"/MD"')
            modified = True
        if modified:
            cmake_file.write_text(content, encoding="utf-8")
            self.log("[OK] cef_variables.cmake parcheado (/MD + flags Clang)")
        return modified

    def compile_all(self, build_type: str = "Release"):
        if not self.cef_dir or not self.cef_dir.is_dir():
            raise RuntimeError("No hay ningún CEF en cef_build/. Descarga uno primero.")
        avail = self.get_available_build_types(self.cef_dir)
        if build_type not in avail:
            raise RuntimeError(f"Esta build de CEF no incluye '{build_type}' (disponible: {', '.join(avail)}).")
        if sys.platform != "win32":
            raise RuntimeError("La compilación automática de cef_wrapper.dll está configurada para Windows x64.")
        if not self.cmake_exe or not (self.clang_cl_exe or self.cl_exe) or not self.link_exe:
            raise RuntimeError("Falta Visual Studio / CMake / compilador C++.")

        if not self.ninja_exe:
            self.ninja_exe = self.get_or_download_ninja(allow_download=True)

        self.set_progress(0.05)
        self.log(f"[BUILD] Usando CEF: {self.cef_dir.name} ({build_type})")
        libcef_wrapper_lib = self._compile_libcef_wrapper(build_type, prog_start=0.05, prog_end=0.55)
        self._compile_cef_wrapper_dll(build_type, libcef_wrapper_lib)
        self.set_progress(0.85)
        self.copy_runtime_and_demo(build_type)
        self.set_progress(1.0)
        self.set_status("Compilación completada")
        self.log(f"[OK] Todo listo en {self.output_dir}")

    def _compile_libcef_wrapper(self, config: str, prog_start=0.05, prog_end=0.65):
        build_dir = self.cef_dir / "build"
        patched = self.patch_cef_cmake(self.cef_dir)
        active_comp = self.clang_cl_exe or self.cl_exe

        cmake_cache = build_dir / "CMakeCache.txt"
        if patched and cmake_cache.exists():
            cmake_cache.unlink()
        build_dir.mkdir(parents=True, exist_ok=True)

        if self.ninja_exe:
            need_configure = patched or not (build_dir / "build.ninja").is_file() or not cmake_cache.is_file()
            if not need_configure:
                try:
                    cache_txt = cmake_cache.read_text(encoding="utf-8", errors="ignore")
                    norm_comp = str(active_comp).replace("\\", "/")
                    if f"CMAKE_BUILD_TYPE:STRING={config}" not in cache_txt or norm_comp.lower() not in cache_txt.lower():
                        need_configure = True
                except OSError:
                    need_configure = True

            if need_configure:
                self.set_status("Configurando CMake + Ninja...")
                cmd = [
                    self.cmake_exe, "-G", "Ninja",
                    f"-DCMAKE_MAKE_PROGRAM={self.ninja_exe}",
                    f"-DCMAKE_C_COMPILER={active_comp}",
                    f"-DCMAKE_CXX_COMPILER={active_comp}",
                    f"-DCMAKE_BUILD_TYPE={config}",
                    "..",
                ]
                self._run_streamed(cmd, cwd=build_dir, show_lines=False)
            self.log("[BUILD] Verificando libcef_dll_wrapper (Ninja)...")
            self._run_streamed(
                [self.ninja_exe, "libcef_dll_wrapper"],
                cwd=build_dir, prog_start=prog_start, prog_end=prog_end,
            )
        else:
            cmd = [self.cmake_exe, "-G", self.vs_version, "-A", "x64", f"-DCMAKE_BUILD_TYPE={config}", ".."]
            self._run_streamed(cmd, cwd=build_dir, show_lines=False)
            self._run_streamed(
                [self.msbuild_exe, "libcef_dll_wrapper/libcef_dll_wrapper.vcxproj", f"/p:Configuration={config}", "/p:Platform=x64"],
                cwd=build_dir,
            )

        lib_name = "libcef_dll_wrapper.lib"
        for cand in (build_dir / "libcef_dll_wrapper" / lib_name, build_dir / "libcef_dll_wrapper" / config / lib_name):
            if cand.is_file():
                self.log("[OK] libcef_dll_wrapper.lib lista")
                return cand
        raise RuntimeError("No se encontró libcef_dll_wrapper.lib tras compilar.")

    def _read_cef_version_info(self, cef_dir: Path = None) -> dict:
        """Lee la versión real de CEF y Chromium desde `include/cef_version.h` (con fallback al nombre de carpeta)."""
        target = cef_dir or self.cef_dir
        info = {"major": 0, "minor": 0, "patch": 0, "cef_str": "", "chrome_str": ""}
        if not target:
            return info
        vh = target / "include" / "cef_version.h"
        if vh.is_file():
            try:
                txt = vh.read_text(encoding="utf-8", errors="ignore")
                def _grab(name: str):
                    m = re.search(rf"^\s*#define\s+{name}\s+(\d+)", txt, flags=re.MULTILINE)
                    return int(m.group(1)) if m else None
                maj, mn, pat = _grab("CEF_VERSION_MAJOR"), _grab("CEF_VERSION_MINOR"), _grab("CEF_VERSION_PATCH")
                if maj is not None:
                    info["major"] = maj
                    info["minor"] = mn or 0
                    info["patch"] = pat or 0
                    info["cef_str"] = f"{info['major']}.{info['minor']}.{info['patch']}"
                cmaj = _grab("CHROME_VERSION_MAJOR")
                cmin = _grab("CHROME_VERSION_MINOR")
                cbld = _grab("CHROME_VERSION_BUILD")
                cpat = _grab("CHROME_VERSION_PATCH")
                if cmaj is not None and cbld is not None:
                    info["chrome_str"] = f"{cmaj}.{cmin or 0}.{cbld}.{cpat or 0}"
            except OSError:
                pass
        if info["major"] == 0:
            m = re.search(r"cef_binary_(\d+)\.(\d+)\.(\d+)", target.name)
            if m:
                info["major"], info["minor"], info["patch"] = int(m.group(1)), int(m.group(2)), int(m.group(3))
                info["cef_str"] = f"{info['major']}.{info['minor']}.{info['patch']}"
            mc = re.search(r"chromium-(\d+\.\d+\.\d+\.\d+)", target.name)
            if mc:
                info["chrome_str"] = mc.group(1)
        return info

    def _sync_wrapper_version_header(self):
        """Actualiza `thisdll.h` en `self.source_dir` con la versión real del CEF activo antes de compilar."""
        ver = self._read_cef_version_info(self.cef_dir)
        if ver["major"] <= 0:
            return ver
        hdr = self.source_dir / "thisdll.h"
        if not hdr.is_file() and not (self.source_dir / "version.rc").is_file():
            return ver
        content = (
            "#pragma once\n\n"
            f"#define CEF_VERSION_MAJOR {ver['major']}\n"
            f"#define CEF_VERSION_MINOR {ver['minor']}\n"
            f"#define CEF_VERSION_PATCH {ver['patch']}\n\n"
            "#define STRINGIFY2(x) #x\n"
            "#define STRINGIFY(x) STRINGIFY2(x)\n\n"
            "#define CEF_VERSION_STR \\\n"
            '    STRINGIFY(CEF_VERSION_MAJOR) "." \\\n'
            '    STRINGIFY(CEF_VERSION_MINOR) "." \\\n'
            "    STRINGIFY(CEF_VERSION_PATCH)\n"
        )
        try:
            old = hdr.read_text(encoding="utf-8") if hdr.is_file() else ""
            if old.replace("\r\n", "\n") != content:
                hdr.write_text(content, encoding="utf-8")
                extra = f" (Chromium {ver['chrome_str']})" if ver["chrome_str"] else ""
                self.log(f"[VERSION] thisdll.h actualizado a CEF {ver['cef_str']}{extra}")
        except OSError as e:
            self.log(f"[WARN] No se pudo actualizar {hdr}: {e}")
        return ver

    @staticmethod
    def _ninja_escape_path(p) -> str:
        s = str(p).replace("$", "$$").replace(" ", "$ ").replace(":", "$:")
        return s

    @staticmethod
    def _ninja_quote(p) -> str:
        s = str(p).replace("$", "$$")
        return f'"{s}"'

    @staticmethod
    def _copy_if_changed(src: Path, dst: Path):
        if dst.is_file():
            try:
                st_s, st_d = src.stat(), dst.stat()
                if st_s.st_size == st_d.st_size and int(st_s.st_mtime) == int(st_d.st_mtime):
                    return False
            except OSError:
                pass
        shutil.copy2(src, dst)
        return True

    def _compile_cef_wrapper_dll(self, config: str, libcef_wrapper_lib: Path = None):
        is_debug = config == "Debug"
        active_comp = self.clang_cl_exe or self.cl_exe
        if not self.source_dir.is_dir():
            raise RuntimeError(f"La carpeta del wrapper C++ no existe: {self.source_dir}")
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self._sync_wrapper_version_header()

        cpp_sources = sorted(self.source_dir.glob("*.cpp"))
        if not cpp_sources:
            raise RuntimeError(f"No hay archivos .cpp en {self.source_dir}")

        if libcef_wrapper_lib is None or not libcef_wrapper_lib.is_file():
            for cand in (
                self.cef_dir / "build" / "libcef_dll_wrapper" / "libcef_dll_wrapper.lib",
                self.cef_dir / "build" / "libcef_dll_wrapper" / config / "libcef_dll_wrapper.lib",
                self.output_dir / "libcef_dll_wrapper.lib",
            ):
                if cand.is_file():
                    libcef_wrapper_lib = cand
                    break
        if libcef_wrapper_lib is None or not libcef_wrapper_lib.is_file():
            raise RuntimeError("No se encontró libcef_dll_wrapper.lib para enlazar cef_wrapper.dll.")

        source_rc = self.source_dir / "version.rc"
        helper_dir = self.source_dir / "helper"
        helper_cpp = helper_dir / "cef_helper.cpp"
        helper_rc = helper_dir / "cef_helper.rc"
        has_helper = helper_cpp.is_file()

        libcef_lib = self.cef_dir / config / "libcef.lib"
        dll_out = self.output_dir / "cef_wrapper.dll"
        lib_out = self.output_dir / "cef_wrapper.lib"
        helper_out = self.output_dir / "cef_helper.exe"

        # Carpeta de caché incremental aislada por versión de CEF + config (no ensucia output/)
        cache_dir = self.cef_dir / "build" / f"cef_wrapper_{config.lower()}"
        cache_dir.mkdir(parents=True, exist_ok=True)
        staged_dll = cache_dir / "cef_wrapper.dll"
        staged_lib = cache_dir / "cef_wrapper.lib"
        staged_helper = cache_dir / "cef_helper.exe"

        if self.ninja_exe:
            self.set_status(f"Compilando {len(cpp_sources)} módulos C++ (Ninja incremental)...")
            use_clang_cl = "clang-cl" in Path(active_comp).name.lower()
            crt_flag = "/MDd" if is_debug else "/MD"
            opt_flag = "/Od /Zi" if is_debug else "/O2"
            def_dbg = "/D_DEBUG" if is_debug else "/DNDEBUG"

            cxx_cmd = (
                f"{self._ninja_quote(active_comp)} /nologo /showIncludes /std:c++20 "
                f"{crt_flag} {opt_flag} /EHsc /DWIN32 /D_WINDOWS /D_USRDLL "
                f"/DCEF_USE_BOOTSTRAP /DUNICODE /D_UNICODE {def_dbg} "
                f"/I{self._ninja_quote(self.cef_dir)} /I{self._ninja_quote(self.source_dir)} "
                f"/c $in /Fo$out"
            )
            link_cmd = (
                f"{self._ninja_quote(self.link_exe)} /NOLOGO /DLL /MACHINE:X64 "
                f"/IMPLIB:{self._ninja_quote(staged_lib)} /OUT:$out $in "
                f"{self._ninja_quote(libcef_wrapper_lib)} {self._ninja_quote(libcef_lib)} "
                f"kernel32.lib user32.lib gdi32.lib shell32.lib ole32.lib advapi32.lib"
            )

            lines = [
                "ninja_required_version = 1.5",
                # clang-cl siempre emite 'Note: including file:' en inglés; con MSVC en otros idiomas
                # Ninja usa el prefijo por defecto si no se especifica (o el detectado).
                "msvc_deps_prefix = Note: including file:" if use_clang_cl else "",
                "",
                "rule cxx",
                f"  command = {cxx_cmd}",
                "  deps = msvc",
                "  description = CXX $out",
                "",
            ]
            if (source_rc.is_file() or (has_helper and helper_rc.is_file())) and self.rc_exe:
                rc_cmd = (
                    f"{self._ninja_quote(self.rc_exe)} /nologo "
                    f"/I{self._ninja_quote(self.source_dir)} /I{self._ninja_quote(helper_dir)} /I{self._ninja_quote(self.cef_dir)} "
                    f"/fo $out $in"
                )
                lines += [
                    "rule rc",
                    f"  command = {rc_cmd}",
                    "  description = RC $out",
                    "",
                ]
            lines += [
                "rule link",
                f"  command = {link_cmd}",
                "  description = LINK $out",
                "",
            ]
            if has_helper:
                cxx_exe_cmd = (
                    f"{self._ninja_quote(active_comp)} /nologo /showIncludes /std:c++20 "
                    f"{crt_flag} {opt_flag} /EHsc /DWIN32 /D_WINDOWS /DUNICODE /D_UNICODE {def_dbg} "
                    f"/I{self._ninja_quote(self.source_dir)} /c $in /Fo$out"
                )
                link_exe_cmd = (
                    f"{self._ninja_quote(self.link_exe)} /NOLOGO /SUBSYSTEM:WINDOWS /MACHINE:X64 "
                    f"/STACK:8388608 /MANIFEST:NO /OUT:$out $in kernel32.lib user32.lib"
                )
                lines += [
                    "rule cxx_exe",
                    f"  command = {cxx_exe_cmd}",
                    "  deps = msvc",
                    "  description = CXX $out",
                    "",
                    "rule link_exe",
                    f"  command = {link_exe_cmd}",
                    "  description = LINK $out",
                    "",
                ]

            link_inputs = []
            for src in cpp_sources:
                obj_name = f"{src.stem}.obj"
                lines.append(f"build {obj_name}: cxx {self._ninja_escape_path(src)}")
                link_inputs.append(obj_name)

            if source_rc.is_file() and self.rc_exe:
                rc_deps = [self._ninja_escape_path(h) for h in sorted(self.source_dir.glob("*.h"))]
                implicit = (" | " + " ".join(rc_deps)) if rc_deps else ""
                lines.append(f"build cef_wrapper.res: rc {self._ninja_escape_path(source_rc)}{implicit}")
                link_inputs.append("cef_wrapper.res")

            implicit_libs = f" | {self._ninja_escape_path(libcef_wrapper_lib)} {self._ninja_escape_path(libcef_lib)}"
            lines.append(f"build cef_wrapper.dll: link {' '.join(link_inputs)}{implicit_libs}")

            targets = ["cef_wrapper.dll"]
            if has_helper:
                lines.append(f"build cef_helper.obj: cxx_exe {self._ninja_escape_path(helper_cpp)}")
                helper_inputs = ["cef_helper.obj"]
                if helper_rc.is_file() and self.rc_exe:
                    h_deps = [self._ninja_escape_path(p) for p in (self.source_dir / "thisdll.h", helper_dir / "cef_helper.manifest") if p.is_file()]
                    h_imp = (" | " + " ".join(h_deps)) if h_deps else ""
                    lines.append(f"build cef_helper.res: rc {self._ninja_escape_path(helper_rc)}{h_imp}")
                    helper_inputs.append("cef_helper.res")
                lines.append(f"build cef_helper.exe: link_exe {' '.join(helper_inputs)}")
                targets.append("cef_helper.exe")

            lines.append(f"default {' '.join(targets)}")
            lines.append("")

            ninja_text = "\n".join(l for l in lines if l is not None)
            ninja_file = cache_dir / "build.ninja"
            old_ninja = ninja_file.read_text(encoding="utf-8") if ninja_file.is_file() else ""
            if old_ninja != ninja_text:
                ninja_file.write_text(ninja_text, encoding="utf-8")

            self.log(f"[BUILD] Compilando {' + '.join(targets)} con Ninja ({len(cpp_sources)} fuentes)...")
            self._run_streamed([self.ninja_exe, *targets], cwd=cache_dir, prog_start=0.55, prog_end=0.82)
        else:
            # Fallback secuencial sin Ninja
            res_file = cache_dir / "cef_wrapper.res"
            if source_rc.is_file() and self.rc_exe:
                self.set_status("Compilando recursos (.rc)...")
                subprocess.run(
                    [self.rc_exe, f"/I{self.source_dir}", f"/I{self.cef_dir}", "/fo", str(res_file), str(source_rc)],
                    check=True, capture_output=True, text=True, env=self.env,
                )
            self.set_status(f"Compilando {len(cpp_sources)} módulos C++ desde {self.source_dir.name}...")
            base_flags = [
                active_comp, "/std:c++20",
                "/MDd" if is_debug else "/MD",
                "/O2" if not is_debug else "/Od",
                "/EHsc", "/DWIN32", "/D_WINDOWS", "/D_USRDLL",
                "/DCEF_USE_BOOTSTRAP", "/DUNICODE", "/D_UNICODE",
                "/DNDEBUG" if not is_debug else "/D_DEBUG",
                f"/I{self.cef_dir}", f"/I{self.source_dir}",
            ]
            if is_debug:
                base_flags.insert(4, "/Zi")
            obj_files = []
            for idx, src in enumerate(cpp_sources, 1):
                obj = cache_dir / f"{src.stem}.obj"
                res = subprocess.run(base_flags + ["/c", str(src), f"/Fo{obj}"], capture_output=True, text=True, env=self.env)
                if res.returncode != 0:
                    self.log(res.stdout + "\n" + res.stderr)
                    res.check_returncode()
                obj_files.append(obj)
                self.set_progress(0.55 + (idx / len(cpp_sources)) * 0.25)
                self.log(f"  [OK] {src.name}")
            l_flags = [
                self.link_exe, "/DLL", "/MACHINE:X64", f"/IMPLIB:{staged_lib}", f"/OUT:{staged_dll}",
                *[str(o) for o in obj_files],
                str(libcef_wrapper_lib), str(libcef_lib),
                "kernel32.lib", "user32.lib", "gdi32.lib", "shell32.lib", "ole32.lib", "advapi32.lib",
            ]
            if res_file.is_file():
                l_flags.append(str(res_file))
            res = subprocess.run(l_flags, capture_output=True, text=True, env=self.env)
            if res.returncode != 0:
                self.log(res.stdout + "\n" + res.stderr)
                res.check_returncode()
            if has_helper:
                h_obj = cache_dir / "cef_helper.obj"
                h_res = cache_dir / "cef_helper.res"
                if helper_rc.is_file() and self.rc_exe:
                    subprocess.run([self.rc_exe, f"/I{self.source_dir}", f"/I{helper_dir}", "/fo", str(h_res), str(helper_rc)], check=True, capture_output=True, text=True, env=self.env)
                subprocess.run([active_comp, "/std:c++20", "/MDd" if is_debug else "/MD", "/O2" if not is_debug else "/Od", "/EHsc", "/DWIN32", "/D_WINDOWS", "/DUNICODE", "/D_UNICODE", "/c", str(helper_cpp), f"/Fo{h_obj}"], check=True, capture_output=True, text=True, env=self.env)
                hl = [self.link_exe, "/NOLOGO", "/SUBSYSTEM:WINDOWS", "/MACHINE:X64", "/STACK:8388608", "/MANIFEST:NO", f"/OUT:{staged_helper}", str(h_obj), "kernel32.lib", "user32.lib"]
                if h_res.is_file():
                    hl.append(str(h_res))
                subprocess.run(hl, check=True, capture_output=True, text=True, env=self.env)

        # Copiar solo los binarios finales al output_dir (sin ensuciar con .obj/.res/.exp)
        if not staged_dll.is_file():
            raise RuntimeError(f"No se generó {staged_dll}")
        self._copy_if_changed(staged_dll, dll_out)
        if has_helper and staged_helper.is_file():
            self._copy_if_changed(staged_helper, helper_out)
            # Quitar el bootstrap.exe viejo renombrado si existe
            old_boot = self.output_dir / "cef_wrapper.exe"
            if old_boot.is_file():
                try:
                    old_boot.unlink()
                except OSError:
                    pass
            self.log(f"[OK] Helper propio: {helper_out} ({helper_out.stat().st_size // 1024} KB)")
        if self.profile.get("language", "python") in ("cpp", "ffi") and staged_lib.is_file():
            self._copy_if_changed(staged_lib, lib_out)
        # Limpiar residuos intermedios viejos si quedaron en output_dir de builds anteriores
        for stale_pat in ("*.obj", "*.res", "*.exp", "libcef_dll_wrapper.lib"):
            for p in self.output_dir.glob(stale_pat):
                try:
                    p.unlink()
                except OSError:
                    pass
        self.log(f"[OK] Lista: {dll_out}")

    def export_project_files(self):
        """Exporta bindings, cabeceras, módulos y demo según el perfil activo en `self.output_dir`."""
        self.output_dir.mkdir(parents=True, exist_ok=True)
        lang = self.profile.get("language", "python")
        toolkit = self.profile.get("toolkit", "win32")
        app_name = self.profile.get("app_name", "cefsimple") or "cefsimple"
        mods = self.profile.get("modules", {})
        builtin = self.builtin_source_dir

        # Cabecera C pública siempre disponible para C/C++ y FFI
        hdr_src = self.source_dir / "cef_wrapper.h"
        if not hdr_src.is_file():
            hdr_src = builtin / "cef_wrapper.h"
        if lang in ("cpp", "ffi") and hdr_src.is_file():
            shutil.copy2(hdr_src, self.output_dir / "cef_wrapper.h")
            self.log("[OK] Copiado cef_wrapper.h")

        # Opcional: copiar fuente C++ del wrapper al área de trabajo
        if mods.get("copy_wrapper_source", False) and self.source_dir.is_dir():
            dst_src = self.output_dir / "wrapper_source"
            dst_src.mkdir(exist_ok=True)
            for p in self.source_dir.iterdir():
                if p.is_file() and p.suffix.lower() in (".h", ".hpp", ".cpp", ".rc"):
                    shutil.copy2(p, dst_src / p.name)
            helper_src = self.source_dir / "helper"
            if helper_src.is_dir():
                dst_helper = dst_src / "helper"
                dst_helper.mkdir(exist_ok=True)
                for p in helper_src.iterdir():
                    if p.is_file():
                        shutil.copy2(p, dst_helper / p.name)
            self.log(f"[OK] Código fuente del wrapper copiado en {dst_src}")

        if lang == "python":
            if (builtin / "cef_bindings.py").is_file():
                shutil.copy2(builtin / "cef_bindings.py", self.output_dir / "cef_bindings.py")
            if toolkit == "qt" and (builtin / "browser_widget.py").is_file():
                shutil.copy2(builtin / "browser_widget.py", self.output_dir / "browser_widget.py")

            has_tk = toolkit in ("win32", "qt", "wx")
            want_demo = has_tk and bool(mods.get("include_demo", True))
            want_navbar = has_tk and bool(mods.get("navbar", True))
            want_menu = has_tk and bool(mods.get("context_menu", True))
            want_pages = bool(mods.get("internal_pages", True))

            if want_demo or want_navbar or want_menu or want_pages:
                cefsimple_src = builtin / "cefsimple"
                if (cefsimple_src / "app_config.py").is_file():
                    shutil.copy2(cefsimple_src / "app_config.py", self.output_dir / "app_config.py")

                if want_demo:
                    demo_src = cefsimple_src / toolkit / "testCEF.py"
                    if demo_src.is_file():
                        code = demo_src.read_text(encoding="utf-8")
                        code = re.sub(r'^APP_NAME\s*=\s*"[^"]*"', f'APP_NAME = "{app_name}"', code, flags=re.MULTILINE)
                        (self.output_dir / "testCEF.py").write_text(code, encoding="utf-8")

                app_dir = self.output_dir / app_name
                app_dir.mkdir(exist_ok=True)

                exported_mods = []
                if want_demo:
                    exported_mods.append("testCEF.py")
                if want_navbar and (cefsimple_src / toolkit / "navbar.py").is_file():
                    shutil.copy2(cefsimple_src / toolkit / "navbar.py", app_dir / "navbar.py")
                    exported_mods.append("navbar.py")
                if want_menu and (cefsimple_src / toolkit / "context_menu.py").is_file():
                    shutil.copy2(cefsimple_src / toolkit / "context_menu.py", app_dir / "context_menu.py")
                    exported_mods.append("context_menu.py")

                if want_pages:
                    for html_name in ("newtab.html", "history.html", "downloads.html", "settings.html"):
                        hsrc = cefsimple_src / html_name
                        if hsrc.is_file():
                            shutil.copy2(hsrc, app_dir / html_name)
                    src_assets = cefsimple_src / "assets"
                    if src_assets.is_dir():
                        dst_assets = app_dir / "assets"
                        if dst_assets.exists():
                            shutil.rmtree(dst_assets)
                        shutil.copytree(src_assets, dst_assets)
                    exported_mods.append("páginas+assets")

                # Crear o actualizar app_config.json acorde a los módulos elegidos
                cfg_path = app_dir / "app_config.json"
                scheme = re.sub(r"[^a-zA-Z0-9]+", "", app_name).lower() or "app"
                existing = {}
                if cfg_path.is_file():
                    try:
                        existing = json.loads(cfg_path.read_text(encoding="utf-8"))
                    except Exception:
                        existing = {}
                feats = existing.get("features", {}) if isinstance(existing.get("features"), dict) else {}
                feats["navbar"] = want_navbar
                feats["custom_context_menu"] = want_menu
                feats.setdefault("popups", True)
                feats.setdefault("fullscreen", True)
                feats.setdefault("downloads_log", True)
                existing.setdefault("start_url", f"{scheme}://newtab" if want_pages else "https://www.google.com")
                existing.setdefault("window_title", app_name)
                existing.setdefault("width", 1024)
                existing.setdefault("height", 768)
                existing.setdefault("locale", "es-419")
                existing.setdefault("cache_dir", "userdata")
                existing.setdefault("download_dir", "")
                existing["features"] = feats
                cfg_path.write_text(json.dumps(existing, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
                summary = ", ".join(exported_mods) if exported_mods else "solo config"
                self.log(f"[OK] Proyecto Python ({toolkit}) exportado en {self.output_dir} (app={app_name} · {summary})")
            else:
                self.log(f"[OK] Bindings Python exportados en {self.output_dir} (sin demo ni módulos)")

        elif lang == "cpp":
            if mods.get("include_demo", True):
                (self.output_dir / "main.cpp").write_text(_CPP_DEMO_MAIN, encoding="utf-8")
                (self.output_dir / "CMakeLists.txt").write_text(_CPP_DEMO_CMAKE, encoding="utf-8")
                self.log(f"[OK] Proyecto C++ (main.cpp + CMakeLists.txt + cef_wrapper.h/lib) exportado en {self.output_dir}")
            else:
                self.log(f"[OK] SDK C/C++ (cef_wrapper.dll + .lib + .h) exportado en {self.output_dir}")
        else:
            self.log(f"[OK] Binarios FFI (cef_wrapper.dll + cef_wrapper.h + runtime CEF) exportados en {self.output_dir}")

    def copy_runtime_and_demo(self, config: str = "Release"):
        self.set_status(f"Sincronizando runtime CEF a {self.output_dir}...")
        cef_bin = self.cef_dir / config
        cef_res = self.cef_dir / "Resources"

        # Quitar archivos incompatibles entre versiones (ej. v8_context_snapshot vs snapshot_blob)
        for stale in ("v8_context_snapshot.bin", "snapshot_blob.bin", "libEGL.dll", "libGLESv2.dll", "dxil.dll"):
            if not (cef_bin / stale).exists() and (self.output_dir / stale).exists():
                (self.output_dir / stale).unlink(missing_ok=True)

        for fname in (
            "chrome_elf.dll", "d3dcompiler_47.dll", "dxcompiler.dll", "dxil.dll",
            "libcef.dll", "libEGL.dll", "libGLESv2.dll", "v8_context_snapshot.bin",
            "snapshot_blob.bin", "vk_swiftshader.dll", "vk_swiftshader_icd.json", "vulkan-1.dll",
        ):
            src = cef_bin / fname
            if src.is_file():
                self._copy_if_changed(src, self.output_dir / fname)

        # Solo copiar bootstrap.exe si no compilamos nuestro propio cef_helper.exe
        if not (self.output_dir / "cef_helper.exe").is_file() and (cef_bin / "bootstrap.exe").is_file():
            self._copy_if_changed(cef_bin / "bootstrap.exe", self.output_dir / "cef_wrapper.exe")

        if cef_res.is_dir():
            for fname in ("chrome_100_percent.pak", "chrome_200_percent.pak", "icudtl.dat", "resources.pak"):
                src = cef_res / fname
                if src.is_file():
                    self._copy_if_changed(src, self.output_dir / fname)
            if (cef_res / "locales").is_dir():
                dst_loc = self.output_dir / "locales"
                dst_loc.mkdir(exist_ok=True)
                for loc in (cef_res / "locales").iterdir():
                    if loc.is_file():
                        self._copy_if_changed(loc, dst_loc / loc.name)

        # Exportar bindings, cabeceras, módulos y ejemplo según el perfil activo
        self.export_project_files()

        # Limpieza de temporales (conserva cef_wrapper.lib si el destino es C/C++ o FFI)
        keep_lib = self.profile.get("language", "python") in ("cpp", "ffi")
        trash = ["cef_wrapper.exp", "cef_wrapper.res", "libcef_dll_wrapper.lib"]
        if not keep_lib:
            trash.append("cef_wrapper.lib")
        for tmp in trash:
            (self.output_dir / tmp).unlink(missing_ok=True)
        for o in self.output_dir.glob("*.obj"):
            o.unlink(missing_ok=True)
        self.log(f"[OK] Runtime y proyecto sincronizados en {self.output_dir}")

    # ---------- Utility actions ----------
    def run_demo(self):
        test_py = self.output_dir / "testCEF.py"
        test_exe = self.output_dir / "testCEF.exe"
        if test_py.is_file():
            self.log("[RUN] Lanzando output/testCEF.py...")
            subprocess.Popen([sys.executable, str(test_py)], cwd=self.output_dir)
            return True
        if test_exe.is_file():
            self.log("[RUN] Lanzando output/testCEF.exe...")
            subprocess.Popen([str(test_exe)], cwd=self.output_dir)
            return True
        self.log("[WARN] No se encontró testCEF.py en output/. Compila primero.")
        return False

    def open_output_dir(self):
        if not self.output_dir.exists():
            return
        if sys.platform == "win32":
            os.startfile(str(self.output_dir))
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(self.output_dir)])
        else:
            subprocess.Popen(["xdg-open", str(self.output_dir)])

    def clean_build(self):
        if self.cef_dir and (self.cef_dir / "build").is_dir():
            shutil.rmtree(self.cef_dir / "build", ignore_errors=True)
            self.log(f"[CLEAN] Eliminado {self.cef_dir.name}/build")
        app_name = self.profile.get("app_name", "cefsimple")
        for item in self.output_dir.iterdir():
            if item.name in ("userdata", "cefsimple", app_name):
                continue  # Preservar perfil y config del usuario
            try:
                if item.is_file():
                    item.unlink()
                elif item.is_dir():
                    shutil.rmtree(item)
            except OSError as e:
                self.log(f"[WARN] No se pudo borrar {item.name}: {e}")
        self.log(f"[OK] Limpieza completada en {self.output_dir} (se conservaron userdata/ y {app_name}/)")
