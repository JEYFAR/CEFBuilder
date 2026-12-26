"""
app_config.py - Carga la carpeta de aplicación `<base_dir>/<app_name>/` y enruta
el esquema propio `<app_scheme>://` (estilo Brave/Edge/Opera).

Layout tipo Electron (flexible y separado de la caché de Chromium):
    <base_dir>/
    ├── testCEF.py (o tu .exe)
    ├── userdata/                # Caché de Chromium (borrable sin perder config)
    └── <app_name>/              # Carpeta de tu proyecto (renombrable en APP_NAME)
        ├── app_config.json      # Configuración de la app
        ├── newtab.html          # Página de inicio (<scheme>://newtab)
        ├── navbar.py            # Barra de navegación opcional
        └── context_menu.py      # Menú contextual opcional
"""
import importlib.util
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
import urllib.request
from pathlib import Path

# Páginas internas de Chromium disponibles en CEF 154 Alloy, rebrandeadas a <scheme>://
INTERNAL_CHROME_PAGES = {
    "gpu": "chrome://gpu",
    "version": "chrome://version",
    "media": "chrome://media-internals",
    "media-internals": "chrome://media-internals",
    "net": "chrome://net-internals",
    "net-internals": "chrome://net-internals",
    "processes": "chrome://process-internals",
    "process-internals": "chrome://process-internals",
    "webrtc": "chrome://webrtc-internals",
    "webrtc-internals": "chrome://webrtc-internals",
    "credits": "chrome://credits",
}

_CHROME_TO_ALIAS = {
    "gpu": "gpu",
    "version": "version",
    "media-internals": "media",
    "net-internals": "net",
    "process-internals": "processes",
    "webrtc-internals": "webrtc",
    "credits": "credits",
}

SEARCH_ENGINES = {
    "google":     ("Google",       "https://www.google.com/search?q={q}"),
    "duckduckgo": ("DuckDuckGo",   "https://duckduckgo.com/?q={q}"),
    "bing":       ("Bing",         "https://www.bing.com/search?q={q}"),
    "brave":      ("Brave Search", "https://search.brave.com/search?q={q}"),
    "ecosia":     ("Ecosia",       "https://www.ecosia.org/search?q={q}"),
}

DEFAULT_CONFIG = {
    "start_url": "cefsimple://newtab",
    "window_title": "CEF Simple",
    "width": 1024,
    "height": 768,
    "locale": "es-419",
    "cache_dir": "userdata",
    "download_dir": "",
    "ask_download_location": True,
    "search_engine": "google",
    "custom_search_url": "",
    "hardware_acceleration": True,
    "features": {
        "popups": True,
        "custom_context_menu": False,
        "navbar": False,
        "fullscreen": True,
        "downloads_log": True,
    },
}


def make_app_scheme(app_name: str) -> str:
    """Convierte APP_NAME a un esquema limpio sin espacios ni símbolos (ej. 'Onda N-A' -> 'onda')."""
    cleaned = re.sub(r"[^a-zA-Z0-9]+", "", (app_name or "")).lower()
    return cleaned or "app"


def get_base_dir(anchor_file=None) -> Path:
    """Devuelve el directorio del .exe (si está empaquetado) o del .py principal."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    if anchor_file:
        return Path(anchor_file).resolve().parent
    return Path(sys.argv[0]).resolve().parent


def resolve_app_path(base_dir: Path, raw_path: str) -> str:
    """Resuelve una ruta relativa a base_dir (o la deja igual si ya es absoluta)."""
    if not raw_path:
        return ""
    p = Path(raw_path)
    if p.is_absolute():
        return str(p)
    return str((base_dir / p).resolve())


def _deep_merge(defaults: dict, overrides: dict) -> dict:
    merged = dict(defaults)
    for k, v in overrides.items():
        if isinstance(v, dict) and isinstance(merged.get(k), dict):
            merged[k] = _deep_merge(merged[k], v)
        else:
            merged[k] = v
    return merged


def _find_app_html(cfg: dict, page_name: str) -> Path | None:
    app_dir = Path(cfg["_app_dir"])
    cand = app_dir / f"{page_name}.html"
    if cand.is_file():
        return cand
    return None


def resolve_navigation_url(raw_input: str, cfg: dict) -> str:
    """Resuelve una entrada de la navbar o config a una URL real para CEF.

    - Bloquea `chrome://` escrito directamente (devuelve "").
    - Traduce `<scheme>://gpu`, `<scheme>://version`, etc. a su `chrome://` interno.
    - Traduce `<scheme>://newtab` (o `<scheme>://<archivo>`) a `<app_dir>/<archivo>.html`.
    - Normaliza dominios y búsquedas de texto normal.
    """
    text = (raw_input or "").strip()
    if not text:
        return ""

    low = text.lower()
    # Invalidar chrome:// directo
    if low.startswith("chrome://"):
        print(f"[CEF] Esquema bloqueado: {text} (usa {cfg['app_scheme']}://...)", flush=True)
        return ""

    scheme = cfg.get("app_scheme", "cefsimple")
    prefix = f"{scheme}://"
    if low.startswith(prefix):
        rest = text[len(prefix):]
        # Separar host del resto (path / query / hash)
        m = re.match(r"^([^/?#]+)(.*)$", rest)
        host = (m.group(1) if m else "").lower()
        suffix = m.group(2) if m else ""

        if host in ("", "newtab", "home"):
            return f"{scheme}://newtab/" if _find_app_html(cfg, "newtab") else "about:blank"

        if host in INTERNAL_CHROME_PAGES:
            return INTERNAL_CHROME_PAGES[host] + suffix

        if host in ("api", "favicon", "assets"):
            return f"{scheme}://{host}{suffix}"

        if _find_app_html(cfg, host):
            return f"{scheme}://{host}{suffix or '/'}"

        print(f"[CEF] Página interna desconocida: {text}", flush=True)
        return ""

    if low.startswith(("http://", "https://", "file://", "devtools://", "view-source:", "about:", "data:")):
        return text
    if " " not in text and ("." in text or low.startswith("localhost")):
        return "https://" + text
    engine = (cfg.get("search_engine") or "google").lower()
    if engine == "custom" and cfg.get("custom_search_url"):
        tpl = cfg["custom_search_url"]
        q = urllib.parse.quote_plus(text)
        return tpl.replace("{q}", q) if "{q}" in tpl else (tpl + q)
    tpl = SEARCH_ENGINES.get(engine, SEARCH_ENGINES["google"])[1]
    return tpl.replace("{q}", urllib.parse.quote_plus(text))


def format_display_url(actual_url: str, cfg: dict) -> str:
    """Convierte la URL real de CEF a lo que se muestra en la barra de direcciones.

    - `newtab.html` -> "" (barra limpia como Firefox/Chrome en Nueva pestaña).
    - `chrome://gpu/` -> `<scheme>://gpu`.
    - `<app_dir>/<page>.html` -> `<scheme>://<page>`.
    """
    if not actual_url:
        return ""

    scheme = cfg.get("app_scheme", "cefsimple")
    low = actual_url.lower()

    if low.startswith(f"{scheme}://"):
        rest = actual_url[len(f"{scheme}://"):]
        m = re.match(r"^([^/?#]+)(.*)$", rest)
        host = (m.group(1) if m else "").lower()
        suffix = m.group(2) if m else ""
        if host in ("", "newtab", "home") and suffix in ("", "/"):
            return ""
        clean_suffix = "" if suffix == "/" else suffix
        return f"{scheme}://{host}{clean_suffix}"

    if low.startswith("chrome://"):
        rest = actual_url[len("chrome://"):]
        m = re.match(r"^([^/?#]+)(.*)$", rest)
        host = (m.group(1) if m else "").lower()
        suffix = m.group(2) if m else ""
        alias = _CHROME_TO_ALIAS.get(host, host)
        clean_suffix = "" if suffix == "/" else suffix
        return f"{scheme}://{alias}{clean_suffix}"

    if low.startswith("file://"):
        try:
            parsed = urllib.parse.urlparse(actual_url)
            local_path = Path(urllib.request.url2pathname(parsed.path)).resolve() if hasattr(urllib, "request") else None
        except Exception:
            local_path = None
        if local_path is None:
            try:
                from urllib.request import url2pathname
                parsed = urllib.parse.urlparse(actual_url)
                local_path = Path(url2pathname(parsed.path)).resolve()
            except Exception:
                local_path = None
        if local_path is not None:
            app_dir = Path(cfg["_app_dir"]).resolve()
            try:
                rel = local_path.relative_to(app_dir)
                if len(rel.parts) == 1 and rel.suffix.lower() == ".html":
                    stem = rel.stem.lower()
                    return "" if stem == "newtab" else f"{scheme}://{stem}"
            except ValueError:
                pass

    return actual_url


def load_app_config(base_dir: Path, app_name: str = "cefsimple") -> dict:
    """Carga `<base_dir>/<app_name>/app_config.json` (lo crea si no existe) y agrega `<app_name>/` a sys.path."""
    app_dir = base_dir / app_name
    config_path = app_dir / "app_config.json"
    scheme = make_app_scheme(app_name)

    app_dir_str = str(app_dir)
    if app_dir.exists() and app_dir_str not in sys.path:
        sys.path.insert(0, app_dir_str)

    defaults = _deep_merge(DEFAULT_CONFIG, {"start_url": f"{scheme}://newtab"})

    user_cfg = {}
    if config_path.exists():
        try:
            with open(config_path, "r", encoding="utf-8") as f:
                loaded = json.load(f)
            if isinstance(loaded, dict):
                user_cfg = loaded
        except Exception as e:
            print(f"[CEF Config] Error leyendo {config_path}, usando defaults: {e}", flush=True)
    else:
        try:
            app_dir.mkdir(parents=True, exist_ok=True)
            with open(config_path, "w", encoding="utf-8") as f:
                json.dump(defaults, f, indent=2, ensure_ascii=False)
                f.write("\n")
            if app_dir_str not in sys.path:
                sys.path.insert(0, app_dir_str)
        except Exception as e:
            print(f"[CEF Config] No se pudo crear {config_path}: {e}", flush=True)

    cfg = _deep_merge(defaults, user_cfg)
    cfg["_base_dir"] = str(base_dir)
    cfg["_app_name"] = app_name
    cfg["app_scheme"] = scheme
    cfg["_app_dir"] = str(app_dir)
    cfg["_config_path"] = str(config_path)
    cfg["cache_dir_resolved"] = resolve_app_path(base_dir, cfg.get("cache_dir", "userdata"))
    effective_dl = "" if cfg.get("ask_download_location", not bool(cfg.get("download_dir"))) else cfg.get("download_dir", "")
    cfg["download_dir_resolved"] = resolve_app_path(base_dir, effective_dl)
    resolved_start = resolve_navigation_url(cfg.get("start_url", f"{scheme}://newtab"), cfg)
    cfg["start_url_resolved"] = resolved_start or "https://www.google.com"
    return cfg


MAX_HISTORY_ENTRIES = 250
_WEBKIT_EPOCH_OFFSET = 11644473600


def load_chromium_history(cfg: dict, limit: int = MAX_HISTORY_ENTRIES) -> list:
    """Lee el historial real de Chromium (`<cache_dir>/Default/History` SQLite).

    Copia el archivo a un temporal para evitar el lock de escritura de Chromium.
    """
    cache_dir = Path(cfg.get("cache_dir_resolved", ""))
    candidates = [cache_dir / "Default" / "History", cache_dir / "History"]
    history_db = next((p for p in candidates if p.is_file()), None)
    if history_db is None:
        return []

    tmp_path = None
    try:
        fd, tmp_path = tempfile.mkstemp(prefix="cef_hist_", suffix=".db")
        os.close(fd)
        shutil.copy2(str(history_db), tmp_path)

        con = sqlite3.connect(tmp_path)
        try:
            rows = con.execute(
                "SELECT url, title, last_visit_time FROM urls "
                "WHERE hidden = 0 AND visit_count > 0 "
                "ORDER BY last_visit_time DESC LIMIT ?",
                (int(limit) * 2,),
            ).fetchall()
        finally:
            con.close()
    except Exception as e:
        print(f"[CEF History] No se pudo leer {history_db}: {e}", flush=True)
        return []
    finally:
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except OSError:
                pass

    scheme = cfg.get("app_scheme", "cefsimple")
    skip_prefixes = (f"{scheme}://history", f"{scheme}://newtab")
    entries = []
    for url, title, last_visit_time in rows:
        if not url:
            continue
        low = url.lower()
        if low.startswith(("about:", "data:", "devtools:")):
            continue
        display = format_display_url(url, cfg)
        if not display or display.lower().startswith(skip_prefixes):
            continue
        ts = int(last_visit_time / 1_000_000 - _WEBKIT_EPOCH_OFFSET) if last_visit_time else 0
        entries.append({
            "url": url,
            "display_url": display,
            "title": (title or "").strip() or display,
            "ts": ts,
        })
        if len(entries) >= limit:
            break
    return entries


_downloads_lock = threading.Lock()
_live_downloads = {}  # download_id -> dict


def track_download_start(download_id: int, url: str, suggested_name: str, total_bytes: int):
    """Registra el inicio de una descarga en memoria para `<scheme>://downloads`."""
    did = int(download_id)
    now_mono = time.monotonic()
    with _downloads_lock:
        _live_downloads[did] = {
            "id": did,
            "url": url or "",
            "name": suggested_name or Path(url or "archivo").name,
            "full_path": "",
            "received_bytes": 0,
            "total_bytes": int(total_bytes or 0),
            "percent": 0,
            "speed_bps": 0.0,
            "speed_kbps": 0.0,
            "state": "in_progress",
            "ts": int(time.time()),
            "live": True,
            "_last_bytes": 0,
            "_last_mono": now_mono,
        }


def track_download_progress(
    download_id: int,
    full_path: str,
    received_bytes: int,
    total_bytes: int,
    percent: int,
    is_in_progress: bool,
    is_complete: bool,
    is_canceled: bool,
):
    """Actualiza el progreso y velocidad (bytes/s y Kbps) en vivo de una descarga."""
    did = int(download_id)
    recv = int(received_bytes or 0)
    tot = int(total_bytes or 0)
    now_mono = time.monotonic()
    state = "complete" if is_complete else ("canceled" if is_canceled else ("in_progress" if is_in_progress else "interrupted"))
    with _downloads_lock:
        entry = _live_downloads.get(did) or {
            "id": did,
            "url": "",
            "name": Path(full_path).name if full_path else f"descarga-{did}",
            "ts": int(time.time()),
            "live": True,
            "speed_bps": 0.0,
            "speed_kbps": 0.0,
            "_last_bytes": recv,
            "_last_mono": now_mono,
        }
        if full_path:
            entry["full_path"] = full_path
            entry["name"] = Path(full_path).name

        dt = now_mono - float(entry.get("_last_mono", now_mono))
        dbytes = recv - int(entry.get("_last_bytes", 0))
        if state == "in_progress" and dt >= 0.15 and dbytes >= 0:
            inst_bps = dbytes / dt
            prev_bps = float(entry.get("speed_bps", 0.0))
            smooth_bps = inst_bps if prev_bps <= 0 else (0.45 * inst_bps + 0.55 * prev_bps)
            entry["speed_bps"] = round(smooth_bps, 1)
            entry["speed_kbps"] = round(smooth_bps * 8.0 / 1000.0, 1)
            entry["_last_bytes"] = recv
            entry["_last_mono"] = now_mono
        elif state != "in_progress":
            entry["speed_bps"] = 0.0
            entry["speed_kbps"] = 0.0

        entry["received_bytes"] = recv
        entry["total_bytes"] = tot
        entry["percent"] = 100 if is_complete else max(0, int(percent or 0))
        entry["state"] = state
        _live_downloads[did] = entry


def get_downloads_summary() -> tuple[bool, int, list]:
    """Devuelve `(has_active, avg_percent, live_list_sanitized)` para el botón y overlay de la navbar."""
    with _downloads_lock:
        items = [
            {k: v for k, v in d.items() if not k.startswith("_")}
            for d in _live_downloads.values()
        ]
    items.sort(key=lambda d: d.get("ts", 0), reverse=True)
    active = [d for d in items if d.get("state") == "in_progress"]
    if active:
        avg_pct = int(sum(d.get("percent", 0) for d in active) / len(active))
        return True, max(0, min(100, avg_pct)), items
    return False, 0, items


def load_chromium_downloads(cfg: dict, limit: int = 100) -> list:
    """Combina descargas en vivo con el historial real de `downloads` en `userdata/Default/History`."""
    with _downloads_lock:
        live = [{k: v for k, v in v.items() if not k.startswith("_")} for v in _live_downloads.values()]
    live.sort(key=lambda d: d.get("ts", 0), reverse=True)
    seen_paths = {d["full_path"].lower() for d in live if d.get("full_path")}

    cache_dir = Path(cfg.get("cache_dir_resolved", ""))
    candidates = [cache_dir / "Default" / "History", cache_dir / "History"]
    history_db = next((p for p in candidates if p.is_file()), None)
    db_items = []
    if history_db is not None:
        tmp_path = None
        try:
            fd, tmp_path = tempfile.mkstemp(prefix="cef_dl_", suffix=".db")
            os.close(fd)
            shutil.copy2(str(history_db), tmp_path)
            con = sqlite3.connect(tmp_path)
            try:
                rows = con.execute(
                    "SELECT id, target_path, start_time, received_bytes, total_bytes, state, tab_url "
                    "FROM downloads ORDER BY start_time DESC LIMIT ?",
                    (int(limit),),
                ).fetchall()
            finally:
                con.close()
            state_map = {0: "in_progress", 1: "complete", 2: "canceled", 3: "interrupted"}
            for row_id, target_path, start_time, recv, total, st_code, tab_url in rows:
                tpath = target_path or ""
                if tpath and tpath.lower() in seen_paths:
                    continue
                ts = int(start_time / 1_000_000 - _WEBKIT_EPOCH_OFFSET) if start_time else 0
                pct = 100 if st_code == 1 else (int(recv * 100 / total) if total and total > 0 else 0)
                db_items.append({
                    "id": int(row_id),
                    "url": tab_url or "",
                    "name": Path(tpath).name if tpath else f"descarga-{row_id}",
                    "full_path": tpath,
                    "received_bytes": int(recv or 0),
                    "total_bytes": int(total or 0),
                    "percent": pct,
                    "state": state_map.get(st_code, "complete"),
                    "ts": ts,
                    "live": False,
                    "exists": bool(tpath and os.path.exists(tpath)),
                })
        except Exception:
            pass
        finally:
            if tmp_path and os.path.exists(tmp_path):
                try:
                    os.remove(tmp_path)
                except OSError:
                    pass

    for d in live:
        d["exists"] = bool(d.get("full_path") and os.path.exists(d["full_path"]))
    return (live + db_items)[:limit]


def _public_settings(cfg: dict) -> dict:
    return {
        "start_url": cfg.get("start_url", f"{cfg.get('app_scheme', 'cefsimple')}://newtab"),
        "window_title": cfg.get("window_title", "CEF Simple"),
        "width": int(cfg.get("width", 1024)),
        "height": int(cfg.get("height", 768)),
        "locale": cfg.get("locale", "es-419"),
        "cache_dir": cfg.get("cache_dir", "userdata"),
        "download_dir": cfg.get("download_dir", ""),
        "ask_download_location": bool(cfg.get("ask_download_location", not bool(cfg.get("download_dir")))),
        "search_engine": cfg.get("search_engine", "google"),
        "custom_search_url": cfg.get("custom_search_url", ""),
        "hardware_acceleration": bool(cfg.get("hardware_acceleration", True)),
        "features": {
            "popups": bool(cfg.get("features", {}).get("popups", True)),
            "custom_context_menu": bool(cfg.get("features", {}).get("custom_context_menu", False)),
            "navbar": bool(cfg.get("features", {}).get("navbar", False)),
            "fullscreen": bool(cfg.get("features", {}).get("fullscreen", True)),
            "downloads_log": bool(cfg.get("features", {}).get("downloads_log", True)),
        },
        "app_scheme": cfg.get("app_scheme", "cefsimple"),
        "app_name": cfg.get("_app_name", "cefsimple"),
        "config_path": cfg.get("_config_path", ""),
        "cache_dir_resolved": cfg.get("cache_dir_resolved", ""),
        "search_engines": {k: v[0] for k, v in SEARCH_ENGINES.items()},
    }


def save_app_config(cfg: dict, updates: dict) -> dict:
    """Actualiza `app_config.json` con los campos editables desde `<scheme>://settings`."""
    if not isinstance(updates, dict):
        return _public_settings(cfg)

    for key in ("start_url", "window_title", "locale", "cache_dir", "download_dir", "search_engine", "custom_search_url"):
        if key in updates and isinstance(updates[key], str):
            cfg[key] = updates[key].strip()
    for key in ("ask_download_location", "hardware_acceleration"):
        if key in updates:
            cfg[key] = bool(updates[key])
    for key, lo, hi in (("width", 320, 7680), ("height", 240, 4320)):
        if key in updates:
            try:
                cfg[key] = max(lo, min(hi, int(updates[key])))
            except (TypeError, ValueError):
                pass
    if isinstance(updates.get("features"), dict):
        feats = cfg.setdefault("features", {})
        for fkey in ("popups", "custom_context_menu", "navbar", "fullscreen", "downloads_log"):
            if fkey in updates["features"]:
                feats[fkey] = bool(updates["features"][fkey])

    base_dir = Path(cfg["_base_dir"])
    cfg["cache_dir_resolved"] = resolve_app_path(base_dir, cfg.get("cache_dir", "userdata"))
    effective_dl = "" if cfg.get("ask_download_location", False) else cfg.get("download_dir", "")
    cfg["download_dir_resolved"] = resolve_app_path(base_dir, effective_dl)
    resolved_start = resolve_navigation_url(cfg.get("start_url", f"{cfg['app_scheme']}://newtab"), cfg)
    cfg["start_url_resolved"] = resolved_start or "https://www.google.com"

    meta_keys = ("app_scheme", "app_name", "config_path", "cache_dir_resolved", "search_engines")
    disk_data = {k: v for k, v in _public_settings(cfg).items() if k not in meta_keys}
    config_path = Path(cfg["_config_path"])
    config_path.parent.mkdir(parents=True, exist_ok=True)
    with open(config_path, "w", encoding="utf-8") as f:
        json.dump(disk_data, f, indent=2, ensure_ascii=False)
        f.write("\n")
    return _public_settings(cfg)


def reset_app_config(cfg: dict) -> dict:
    """Restablece `app_config.json` a sus valores predeterminados."""
    scheme = cfg.get("app_scheme", "cefsimple")
    defaults = _deep_merge(DEFAULT_CONFIG, {"start_url": f"{scheme}://newtab"})
    return save_app_config(cfg, defaults)


def clear_browsing_data(cfg: dict, options: dict) -> dict:
    """Limpia caché local de favicons y carpetas de caché de Chromium que no estén bloqueadas."""
    removed = []
    if options.get("favicons"):
        fav_dir = Path(cfg["_app_dir"]) / "favicons"
        if fav_dir.is_dir():
            for p in fav_dir.glob("*"):
                try:
                    p.unlink()
                    removed.append(p.name)
                except OSError:
                    pass
    if options.get("cache"):
        cache_root = Path(cfg.get("cache_dir_resolved", "")) / "Default"
        for sub in ("Cache", "Code Cache", "GPUCache"):
            target = cache_root / sub
            if target.is_dir():
                shutil.rmtree(target, ignore_errors=True)
                removed.append(sub)
    return {"ok": True, "removed_count": len(removed)}


def _read_chromium_favicon(cfg: dict, domain: str) -> bytes | None:
    """Busca un favicon PNG ya cacheado en `userdata/Default/Favicons` de Chromium."""
    cache_dir = Path(cfg.get("cache_dir_resolved", ""))
    candidates = [cache_dir / "Default" / "Favicons", cache_dir / "Favicons"]
    fav_db = next((p for p in candidates if p.is_file()), None)
    if fav_db is None:
        return None

    tmp_path = None
    try:
        fd, tmp_path = tempfile.mkstemp(prefix="cef_fav_", suffix=".db")
        os.close(fd)
        shutil.copy2(str(fav_db), tmp_path)
        con = sqlite3.connect(tmp_path)
        try:
            like_a = f"https://{domain}/%"
            like_b = f"https://www.{domain}/%"
            like_c = f"http://{domain}/%"
            row = con.execute(
                "SELECT fb.image_data FROM icon_mapping im "
                "JOIN favicon_bitmaps fb ON im.icon_id = fb.icon_id "
                "WHERE (im.page_url LIKE ? OR im.page_url LIKE ? OR im.page_url LIKE ?) "
                "AND fb.image_data IS NOT NULL AND length(fb.image_data) > 0 "
                "ORDER BY fb.width DESC LIMIT 1",
                (like_a, like_b, like_c),
            ).fetchone()
            if row and row[0]:
                return bytes(row[0])
        finally:
            con.close()
    except Exception:
        return None
    finally:
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except OSError:
                pass
    return None


def get_favicon_bytes(cfg: dict, domain: str) -> tuple[bytes, str] | None:
    """Obtiene el favicon de `domain` con caché persistente en `<app_dir>/favicons/`:
    1) Caché local en disco (0 ms, offline).
    2) SQLite real de Chromium (`userdata/Default/Favicons`).
    3) Descarga única desde Google s2/favicons o DuckDuckGo y lo guarda en disco.
    """
    domain = (domain or "").strip().lower()
    if not domain or ".." in domain or not re.fullmatch(r"[a-z0-9.-]{1,253}", domain):
        return None

    fav_dir = Path(cfg["_app_dir"]) / "favicons"
    cached_png = fav_dir / f"{domain}.png"
    if cached_png.is_file() and cached_png.stat().st_size > 0:
        return cached_png.read_bytes(), "image/png"

    data = _read_chromium_favicon(cfg, domain)
    mime = "image/png"
    if not data:
        h = urllib.parse.quote(domain, safe="")
        urls = [
            f"https://www.google.com/s2/favicons?domain={h}&sz=64",
            f"https://icons.duckduckgo.com/ip3/{h}.ico",
        ]
        for u in urls:
            try:
                req = urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0"})
                with urllib.request.urlopen(req, timeout=4) as resp:
                    if resp.status == 200:
                        raw = resp.read()
                        if raw:
                            data = raw
                            ct = (resp.headers.get("Content-Type") or "").split(";")[0].strip().lower()
                            mime = ct if ct.startswith("image/") else "image/png"
                            break
            except Exception:
                continue

    if data:
        try:
            fav_dir.mkdir(parents=True, exist_ok=True)
            cached_png.write_bytes(data)
        except OSError:
            pass
        return data, mime
    return None


def _read_win_file_version(dll_path: Path) -> str:
    """Fallback: lee FileVersion desde el recurso VS_FIXEDFILEINFO de una DLL en Windows."""
    if os.name != "nt" or not dll_path.is_file():
        return ""
    try:
        import ctypes
        from ctypes import wintypes

        class _VS_FIXEDFILEINFO(ctypes.Structure):
            _fields_ = [
                ("dwSignature", wintypes.DWORD),
                ("dwStrucVersion", wintypes.DWORD),
                ("dwFileVersionMS", wintypes.DWORD),
                ("dwFileVersionLS", wintypes.DWORD),
                ("dwProductVersionMS", wintypes.DWORD),
                ("dwProductVersionLS", wintypes.DWORD),
                ("dwFileFlagsMask", wintypes.DWORD),
                ("dwFileFlags", wintypes.DWORD),
                ("dwFileOS", wintypes.DWORD),
                ("dwFileType", wintypes.DWORD),
                ("dwFileSubtype", wintypes.DWORD),
                ("dwFileDateMS", wintypes.DWORD),
                ("dwFileDateLS", wintypes.DWORD),
            ]

        ver = ctypes.WinDLL("version", use_last_error=True)
        ver.GetFileVersionInfoSizeW.argtypes = [wintypes.LPCWSTR, ctypes.POINTER(wintypes.DWORD)]
        ver.GetFileVersionInfoSizeW.restype = wintypes.DWORD
        ver.GetFileVersionInfoW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p]
        ver.GetFileVersionInfoW.restype = wintypes.BOOL
        ver.VerQueryValueW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR, ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(wintypes.UINT)]
        ver.VerQueryValueW.restype = wintypes.BOOL

        dummy = wintypes.DWORD(0)
        sz = ver.GetFileVersionInfoSizeW(str(dll_path), ctypes.byref(dummy))
        if not sz:
            return ""
        buf = ctypes.create_string_buffer(sz)
        if not ver.GetFileVersionInfoW(str(dll_path), 0, sz, buf):
            return ""
        ptr = ctypes.c_void_p()
        length = wintypes.UINT(0)
        if not ver.VerQueryValueW(buf, "\\", ctypes.byref(ptr), ctypes.byref(length)) or not ptr.value:
            return ""
        fi = ctypes.cast(ptr, ctypes.POINTER(_VS_FIXEDFILEINFO)).contents
        a = (fi.dwFileVersionMS >> 16) & 0xFFFF
        b = fi.dwFileVersionMS & 0xFFFF
        c = (fi.dwFileVersionLS >> 16) & 0xFFFF
        d = fi.dwFileVersionLS & 0xFFFF
        return f"{a}.{b}.{c}" if d == 0 else f"{a}.{b}.{c}.{d}"
    except Exception:
        return ""


def _detect_runtime_cef_version(cfg: dict) -> str:
    """Consulta la versión real de CEF/Chromium directamente a cef_wrapper.dll (con fallback a DLL)."""
    arch = "64 bits" if sys.maxsize > 2**32 else "32 bits"
    try:
        import cef_bindings
        if cef_bindings.cef and hasattr(cef_bindings.cef, "cefwrapper_get_version"):
            v = cef_bindings.decode_cstr(cef_bindings.cef.cefwrapper_get_version())
            if v:
                return f"{v} ({arch})"
    except Exception:
        pass
    base = Path(cfg.get("_base_dir", "."))
    cef_ver = _read_win_file_version(base / "cef_wrapper.dll")
    libcef_ver = _read_win_file_version(base / "libcef.dll")
    if cef_ver and libcef_ver:
        return f"CEF {cef_ver} / libcef {libcef_ver} ({arch})"
    if libcef_ver:
        return f"CEF / libcef {libcef_ver} ({arch})"
    if cef_ver:
        return f"CEF {cef_ver} ({arch})"
    return f"CEF ({arch})"


def create_app_scheme_handler(cfg: dict, on_cancel_download=None, on_download_dir_change=None, on_navigate=None):
    """Crea el handler para `cefwrapper_register_scheme(cfg['app_scheme'], handler)`.

    Rutas seguras (sin acceso arbitrario al sistema de archivos):
    - `<scheme>://newtab/`, `history/`, `downloads/`, `settings/` -> `<app_dir>/<pagina>.html`
    - `<scheme>://api/history` -> JSON leído del SQLite real de Chromium
    - `<scheme>://api/downloads` (+ `POST /cancel`, `POST /open`) -> descargas en vivo + SQLite
    - `<scheme>://api/settings` (`GET`/`POST`) -> lectura y guardado de `app_config.json`
    - `<scheme>://api/info` -> metadatos básicos de la app
    - `<scheme>://favicon/<dominio>` -> PNG cacheado en disco / Chromium SQLite
    """
    app_dir = Path(cfg["_app_dir"]).resolve()
    scheme = cfg.get("app_scheme", "cefsimple")

    def _json_resp(obj, status=200):
        return status, "application/json; charset=utf-8", json.dumps(obj, ensure_ascii=False).encode("utf-8")

    def _handler(method: str, url: str, body: bytes):
        parsed = urllib.parse.urlparse(url)
        host = (parsed.hostname or "").lower()
        path = (parsed.path or "/").rstrip("/") or "/"
        meth = (method or "GET").upper()

        if host == "api":
            if path == "/history":
                return _json_resp(load_chromium_history(cfg))
            if path == "/downloads":
                return _json_resp(load_chromium_downloads(cfg))
            if path == "/downloads/cancel" and meth == "POST":
                try:
                    data = json.loads(body.decode("utf-8") or "{}")
                    did = int(data.get("id", 0))
                    if did and on_cancel_download:
                        on_cancel_download(did)
                    return _json_resp({"ok": True})
                except Exception as e:
                    return _json_resp({"ok": False, "error": str(e)}, status=400)
            if path == "/downloads/open" and meth == "POST":
                try:
                    data = json.loads(body.decode("utf-8") or "{}")
                    req_path = str(data.get("path", ""))
                    known = {d.get("full_path", "").lower() for d in load_chromium_downloads(cfg) if d.get("full_path")}
                    if req_path and req_path.lower() in known and os.path.exists(req_path):
                        if os.name == "nt":
                            subprocess.Popen(["explorer", f"/select,{os.path.normpath(req_path)}"])
                        return _json_resp({"ok": True})
                    return _json_resp({"ok": False, "error": "Archivo no encontrado"}, status=404)
                except Exception as e:
                    return _json_resp({"ok": False, "error": str(e)}, status=400)
            if path == "/downloads/launch" and meth == "POST":
                try:
                    data = json.loads(body.decode("utf-8") or "{}")
                    req_path = str(data.get("path", ""))
                    known = {d.get("full_path", "").lower() for d in load_chromium_downloads(cfg) if d.get("full_path")}
                    if req_path and req_path.lower() in known and os.path.exists(req_path):
                        p = Path(req_path).resolve()
                        ext = p.suffix.lower()
                        web_exts = {".pdf", ".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".html", ".htm", ".txt", ".json", ".xml", ".webm", ".mp3", ".wav", ".ogg"}
                        unsafe_exts = {".exe", ".bat", ".cmd", ".ps1", ".vbs", ".vbe", ".js", ".jse", ".msi", ".msp", ".scr", ".com", ".pif", ".hta", ".lnk", ".reg", ".wsf", ".wsh", ".dll", ".cpl"}
                        if ext in web_exts and on_navigate is not None:
                            on_navigate(p.as_uri())
                        elif ext in unsafe_exts:
                            if os.name == "nt":
                                subprocess.Popen(["explorer", f"/select,{os.path.normpath(str(p))}"])
                        elif os.name == "nt":
                            os.startfile(str(p))
                        return _json_resp({"ok": True})
                    return _json_resp({"ok": False, "error": "Archivo no encontrado"}, status=404)
                except Exception as e:
                    return _json_resp({"ok": False, "error": str(e)}, status=400)
            if path == "/settings":
                if meth == "POST":
                    try:
                        updates = json.loads(body.decode("utf-8") or "{}")
                        saved = save_app_config(cfg, updates)
                        if on_download_dir_change is not None:
                            dl_dir = cfg.get("download_dir_resolved", "")
                            if dl_dir:
                                os.makedirs(dl_dir, exist_ok=True)
                            on_download_dir_change(dl_dir)
                        return _json_resp({"ok": True, "settings": saved})
                    except Exception as e:
                        return _json_resp({"ok": False, "error": str(e)}, status=400)
                return _json_resp(_public_settings(cfg))
            if path == "/settings/reset" and meth == "POST":
                saved = reset_app_config(cfg)
                if on_download_dir_change is not None:
                    on_download_dir_change(cfg.get("download_dir_resolved", ""))
                return _json_resp({"ok": True, "settings": saved})
            if path == "/settings/clear-data" and meth == "POST":
                try:
                    opts = json.loads(body.decode("utf-8") or "{}")
                except Exception:
                    opts = {}
                return _json_resp(clear_browsing_data(cfg, opts))
            if path == "/settings/open-proxy" and meth == "POST":
                if os.name == "nt":
                    try:
                        os.startfile("ms-settings:network-proxy")
                    except OSError:
                        pass
                return _json_resp({"ok": True})
            if path == "/settings/open-config-dir" and meth == "POST":
                if os.name == "nt" and cfg.get("_app_dir"):
                    try:
                        os.startfile(cfg["_app_dir"])
                    except OSError:
                        pass
                return _json_resp({"ok": True})
            if path == "/navigate" and meth == "POST":
                try:
                    data = json.loads(body.decode("utf-8") or "{}")
                    raw_target = str(data.get("url", ""))
                    resolved = resolve_navigation_url(raw_target, cfg)
                    if resolved and on_navigate is not None:
                        on_navigate(resolved)
                        return _json_resp({"ok": True, "url": resolved})
                    return _json_resp({"ok": False}, status=400)
                except Exception as e:
                    return _json_resp({"ok": False, "error": str(e)}, status=400)
            if path == "/about":
                import platform
                return _json_resp({
                    "app_name": cfg.get("_app_name", "cefsimple"),
                    "window_title": cfg.get("window_title", "CEF Simple"),
                    "scheme": scheme,
                    "cef_version": _detect_runtime_cef_version(cfg),
                    "python_version": platform.python_version(),
                    "os": f"{platform.system()} {platform.release()}",
                    "config_path": cfg.get("_config_path", ""),
                })
            if path == "/info":
                return _json_resp({"app_name": cfg.get("_app_name", "cefsimple"), "scheme": scheme})
            return None

        if host == "favicon":
            domain = path.strip("/").lower()
            res = get_favicon_bytes(cfg, domain)
            if res is None:
                return None
            data, mime = res
            return 200, mime, data

        if host == "assets" or path.startswith("/assets/"):
            fname = path[len("/assets/"):].strip("/") if path.startswith("/assets/") else path.strip("/")
            if not re.fullmatch(r"[a-zA-Z0-9_-]+\.(svg|png|ico)", fname):
                return None
            assets_dir = (app_dir / "assets").resolve()
            cand = (assets_dir / fname).resolve()
            if cand.parent != assets_dir or not cand.is_file():
                return None
            ext = cand.suffix.lower()
            mime = {".svg": "image/svg+xml", ".png": "image/png", ".ico": "image/x-icon"}[ext]
            return 200, mime, cand.read_bytes()

        page = "newtab" if host in ("", "newtab", "home") else host
        if not re.fullmatch(r"[a-z0-9_-]{1,64}", page):
            return None
        cand = (app_dir / f"{page}.html").resolve()
        if cand.parent != app_dir or not cand.is_file():
            return None
        return 200, "text/html; charset=utf-8", cand.read_bytes()

    return _handler


def load_optional_module(app_dir: Path, module_name: str, fallback_dir: Path = None):
    """Carga `<app_dir>/<module_name>.py` si existe (o de fallback_dir). Devuelve el módulo o None."""
    search_dirs = [Path(app_dir)]
    if fallback_dir is not None:
        search_dirs.append(Path(fallback_dir))

    for d in search_dirs:
        mod_path = d / f"{module_name}.py"
        if mod_path.is_file():
            try:
                spec = importlib.util.spec_from_file_location(module_name, str(mod_path))
                if spec and spec.loader:
                    mod = importlib.util.module_from_spec(spec)
                    spec.loader.exec_module(mod)
                    return mod
            except Exception as e:
                print(f"[CEF] Error cargando módulo opcional {mod_path}: {e}", flush=True)
                return None
    return None
