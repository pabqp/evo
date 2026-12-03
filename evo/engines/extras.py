"""
Motor modular de capacidades avanzadas para Evo AI:
1. Control remoto PC Pro (Trackpad, Tap-to-Click, Teclado en vivo, AirDrop local).
2. Escenas de un toque, Mezclador de volumen por app (COM-safe) y Energía segura.
3. Asistente contextual de ventana activa, Memoria persistente y Wake-word opt-in ("Oye Evo").
4. Seguridad PIN LAN opt-in y Registro de Auditoría (Audit Log).
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import io
import json
import os
import re
import secrets
import threading
import time
import uuid
import webbrowser
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from evo import config


# ==============================================================================
# HELPERS DE ALMACENAMIENTO SEGURO
# ==============================================================================

_FILE_LOCK = threading.RLock()

SCENES_FILE = config.DATA_DIR / "scenes.json"
MEMORY_FILE = config.DATA_DIR / "user_memory.json"
AUDIT_FILE = config.DATA_DIR / "audit_log.json"
SECURITY_FILE = config.DATA_DIR / "remote_security.json"


def _read_json(path: Path, default: Any) -> Any:
    with _FILE_LOCK:
        config.DATA_DIR.mkdir(parents=True, exist_ok=True)
        if not path.exists():
            return json.loads(json.dumps(default))
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            return data if isinstance(data, type(default)) else json.loads(json.dumps(default))
        except Exception:
            return json.loads(json.dumps(default))


def _write_json(path: Path, data: Any) -> None:
    with _FILE_LOCK:
        config.DATA_DIR.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


# ==============================================================================
# BLOQUE 4B: AUDITORÍA DE ÓRDENES & SEGURIDAD PIN LAN (OPT-IN)
# ==============================================================================

def _default_security_state() -> Dict[str, Any]:
    return {
        "pin_enabled": False,
        "pin_hash": "",
        "pin_salt": "",
        "session_secret": secrets.token_hex(32),
        "updated_at": None,
    }


def _load_security_state() -> Dict[str, Any]:
    state = _read_json(SECURITY_FILE, _default_security_state())
    if not state.get("session_secret"):
        state["session_secret"] = secrets.token_hex(32)
        _write_json(SECURITY_FILE, state)
    return state


def _hash_pin(pin: str, salt: str) -> str:
    dk = hashlib.pbkdf2_hmac("sha256", pin.encode("utf-8"), salt.encode("utf-8"), 120_000)
    return dk.hex()


def is_local_client_host(host: Optional[str]) -> bool:
    if not host:
        return True
    clean = str(host).strip().lower()
    if clean.startswith("::ffff:"):
        clean = clean[7:]
    return clean in ("127.0.0.1", "::1", "localhost")


def _sign_token(secret_hex: str, exp_ts: int) -> str:
    msg = f"evo-lan:{exp_ts}".encode("utf-8")
    sig = hmac.new(secret_hex.encode("utf-8"), msg, hashlib.sha256).hexdigest()
    return f"{exp_ts}.{sig}"


def verify_remote_token(token: Optional[str]) -> bool:
    if not token or "." not in token:
        return False
    state = _load_security_state()
    if not state.get("pin_enabled"):
        return True
    try:
        exp_str, sig = token.strip().split(".", 1)
        exp_ts = int(exp_str)
        if exp_ts < int(time.time()):
            return False
        expected = _sign_token(state["session_secret"], exp_ts).split(".", 1)[1]
        return hmac.compare_digest(sig, expected)
    except Exception:
        return False


def get_security_public_status(client_host: Optional[str] = None, token: Optional[str] = None) -> Dict[str, Any]:
    state = _load_security_state()
    enabled = bool(state.get("pin_enabled") and state.get("pin_hash"))
    is_local = is_local_client_host(client_host)
    unlocked = (not enabled) or is_local or verify_remote_token(token)
    return {
        "status": "ok",
        "pin_enabled": enabled,
        "has_pin": bool(state.get("pin_hash")),
        "is_local": is_local,
        "unlocked": unlocked,
        "client_host": str(client_host or "localhost"),
        "updated_at": state.get("updated_at"),
    }


def configure_remote_pin(pin_enabled: bool, new_pin: Optional[str] = None, rotate_sessions: bool = False) -> Dict[str, Any]:
    state = _load_security_state()
    clean_pin = str(new_pin or "").strip()

    if clean_pin:
        if not re.fullmatch(r"\d{4,6}", clean_pin):
            return {"status": "error", "message": "El PIN debe contener entre 4 y 6 dígitos numéricos."}
        salt = secrets.token_hex(16)
        state["pin_salt"] = salt
        state["pin_hash"] = _hash_pin(clean_pin, salt)

    if pin_enabled and not state.get("pin_hash"):
        return {"status": "error", "message": "Define un PIN numérico de 4 a 6 dígitos antes de activar el bloqueo LAN."}

    state["pin_enabled"] = bool(pin_enabled)
    if rotate_sessions or not pin_enabled:
        state["session_secret"] = secrets.token_hex(32)
    state["updated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    _write_json(SECURITY_FILE, state)
    record_audit(
        source="security",
        action="pin_config",
        detail=f"PIN remoto {'activado' if state['pin_enabled'] else 'desactivado'}",
        ip="local",
    )
    return {
        "status": "ok",
        "pin_enabled": state["pin_enabled"],
        "has_pin": bool(state["pin_hash"]),
        "updated_at": state["updated_at"],
    }


def unlock_remote_with_pin(pin: str, client_host: Optional[str] = None) -> Dict[str, Any]:
    state = _load_security_state()
    if not state.get("pin_enabled") or not state.get("pin_hash"):
        exp_ts = int(time.time()) + 12 * 3600
        return {"status": "ok", "token": _sign_token(state["session_secret"], exp_ts), "unlocked": True}

    clean_pin = str(pin or "").strip()
    if not clean_pin:
        return {"status": "error", "message": "Introduce el PIN de acceso."}

    candidate = _hash_pin(clean_pin, state.get("pin_salt", ""))
    if not hmac.compare_digest(candidate, state["pin_hash"]):
        record_audit("security", "pin_failed", "Intento fallido de acceso LAN", str(client_host or ""), "error")
        return {"status": "error", "message": "PIN incorrecto."}

    exp_ts = int(time.time()) + 12 * 3600
    token = _sign_token(state["session_secret"], exp_ts)
    record_audit("security", "pin_unlocked", "Dispositivo remoto autenticado", str(client_host or ""))
    return {"status": "ok", "token": token, "expires_at": exp_ts, "unlocked": True}


def record_audit(
    source: str,
    action: str,
    detail: str = "",
    ip: str = "127.0.0.1",
    status: str = "ok",
) -> None:
    try:
        items = _read_json(AUDIT_FILE, [])
        items.insert(
            0,
            {
                "id": uuid.uuid4().hex[:10],
                "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "source": str(source)[:32],
                "action": str(action)[:64],
                "detail": str(detail)[:220],
                "ip": str(ip or "127.0.0.1")[:48],
                "status": str(status)[:16],
            },
        )
        _write_json(AUDIT_FILE, items[:250])
    except Exception:
        pass


def list_audit_log(limit: int = 80) -> List[Dict[str, Any]]:
    items = _read_json(AUDIT_FILE, [])
    return items[: max(1, min(int(limit or 80), 250))]


def clear_audit_log() -> Dict[str, Any]:
    _write_json(AUDIT_FILE, [])
    return {"status": "ok", "cleared": True}


# ==============================================================================
# BLOQUE 1: CONTROL REMOTO PRO (TRACKPAD, TAP-TO-CLICK, TECLADO, AIRDROP)
# ==============================================================================

_SPECIAL_KEYS = {
    "enter": "enter",
    "return": "enter",
    "esc": "esc",
    "escape": "esc",
    "tab": "tab",
    "space": "space",
    "backspace": "backspace",
    "delete": "delete",
    "supr": "delete",
    "up": "up",
    "down": "down",
    "left": "left",
    "right": "right",
    "home": "home",
    "end": "end",
    "win": "win",
    "vol_up": "volumeup",
    "vol_down": "volumedown",
    "vol_mute": "volumemute",
    "play_pause": "playpause",
}


def remote_mouse_move(dx: float, dy: float) -> Dict[str, Any]:
    from evo.actions.input import run_on_user_desktop
    import pyautogui

    ix = max(-600, min(600, int(round(float(dx or 0)))))
    iy = max(-600, min(600, int(round(float(dy or 0)))))
    if ix == 0 and iy == 0:
        return {"status": "ok", "moved": False}

    def _impl():
        pyautogui.moveRel(ix, iy, duration=0)
        pos = pyautogui.position()
        return pos.x, pos.y

    try:
        x, y = run_on_user_desktop(_impl)
        return {"status": "ok", "x": x, "y": y}
    except Exception as exc:
        return {"status": "error", "message": f"Error moviendo cursor remoto: {exc}"}


def remote_mouse_click(button: str = "left", clicks: int = 1) -> Dict[str, Any]:
    from evo.actions.input import run_on_user_desktop
    import pyautogui

    btn = button if button in ("left", "right", "middle") else "left"
    cnt = max(1, min(3, int(clicks or 1)))

    def _impl():
        pyautogui.click(button=btn, clicks=cnt)
        pos = pyautogui.position()
        return pos.x, pos.y

    try:
        x, y = run_on_user_desktop(_impl)
        return {"status": "ok", "button": btn, "clicks": cnt, "x": x, "y": y}
    except Exception as exc:
        return {"status": "error", "message": f"Error en clic remoto: {exc}"}


def remote_mouse_scroll(dy: int) -> Dict[str, Any]:
    from evo.actions.input import run_on_user_desktop
    import pyautogui

    amount = max(-2400, min(2400, int(dy or 0)))

    def _impl():
        pyautogui.scroll(amount)

    try:
        run_on_user_desktop(_impl)
        return {"status": "ok", "scroll": amount}
    except Exception as exc:
        return {"status": "error", "message": f"Error en scroll remoto: {exc}"}


def remote_tap_screen(norm_x: float, norm_y: float, button: str = "left", clicks: int = 1) -> Dict[str, Any]:
    from evo.actions.input import run_on_user_desktop
    import pyautogui

    nx = max(0.0, min(1.0, float(norm_x)))
    ny = max(0.0, min(1.0, float(norm_y)))
    btn = button if button in ("left", "right", "middle") else "left"
    cnt = max(1, min(3, int(clicks or 1)))

    def _impl():
        sw, sh = pyautogui.size()
        tx = max(0, min(sw - 1, int(round(nx * sw))))
        ty = max(0, min(sh - 1, int(round(ny * sh))))
        pyautogui.click(x=tx, y=ty, button=btn, clicks=cnt)
        return tx, ty, sw, sh

    try:
        tx, ty, sw, sh = run_on_user_desktop(_impl)
        return {
            "status": "ok",
            "x": tx,
            "y": ty,
            "screen_width": sw,
            "screen_height": sh,
            "button": btn,
            "clicks": cnt,
        }
    except Exception as exc:
        return {"status": "error", "message": f"Error en tap remoto: {exc}"}


def remote_keyboard_input(text: Optional[str] = None, key: Optional[str] = None, hotkey: Optional[str] = None) -> Dict[str, Any]:
    from evo.actions.input import keyboard_type_text, keyboard_press_key, keyboard_hotkey

    if hotkey:
        return keyboard_hotkey(keys=str(hotkey))
    if key:
        norm = _SPECIAL_KEYS.get(str(key).strip().lower(), str(key).strip().lower())
        return keyboard_press_key(key=norm, presses=1)
    if text is not None and str(text) != "":
        return keyboard_type_text(text=str(text), press_enter=False, mode="auto")
    return {"status": "error", "message": "Especifica texto, tecla o combinación."}


def capture_remote_screen_preview(max_width: int = 960, quality: int = 62) -> Dict[str, Any]:
    """Captura instantánea ligera de la pantalla PC optimizada para Tap-to-Click en móvil."""
    from evo.actions.input import run_on_user_desktop
    from PIL import Image
    import mss
    import pyautogui

    def _grab():
        with mss.mss() as sct:
            mon = sct.monitors[1] if len(sct.monitors) > 1 else sct.monitors[0]
            raw = sct.grab(mon)
            img = Image.frombytes("RGB", raw.size, raw.bgra, "raw", "BGRX")
            sw, sh = img.size
            cx, cy = pyautogui.position()
            return img, sw, sh, cx, cy

    try:
        img, sw, sh, cx, cy = run_on_user_desktop(_grab)
        target_w = max(320, min(1920, int(max_width or 960)))
        if sw > target_w:
            ratio = target_w / float(sw)
            img = img.resize((target_w, max(180, int(round(sh * ratio)))), Image.Resampling.LANCZOS)
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=max(35, min(90, int(quality or 62))), optimize=True)
        b64 = base64.b64encode(buf.getvalue()).decode("ascii")
        return {
            "status": "ok",
            "data_url": f"data:image/jpeg;base64,{b64}",
            "width": sw,
            "height": sh,
            "cursor_x": cx,
            "cursor_y": cy,
        }
    except Exception as exc:
        return {"status": "error", "message": f"No se pudo capturar pantalla remota: {exc}"}


def _transfer_roots() -> Dict[str, Path]:
    return {
        "downloads": config.DOWNLOADS_DIR,
        "desktop": config.DESKTOP_DIR,
        "documents": config.DOCUMENTS_DIR,
        "screenshots": config.SCREENSHOTS_DIR,
    }


def _safe_resolve_file(root_key: str, rel_name: str) -> Optional[Path]:
    roots = _transfer_roots()
    base = roots.get((root_key or "downloads").lower())
    if base is None:
        return None
    base_resolved = base.resolve()
    clean_rel = str(rel_name or "").replace("\\", "/").lstrip("/")
    if not clean_rel or ".." in clean_rel.split("/"):
        return None
    candidate = (base_resolved / clean_rel).resolve()
    try:
        if not candidate.is_relative_to(base_resolved):
            return None
    except AttributeError:
        if str(base_resolved).lower() not in str(candidate).lower():
            return None
    return candidate


def list_transfer_files(root_key: str = "downloads", limit: int = 35) -> Dict[str, Any]:
    roots = _transfer_roots()
    rk = (root_key or "downloads").lower()
    base = roots.get(rk)
    if base is None:
        return {"status": "error", "message": f"Carpeta no permitida: {root_key}"}
    base.mkdir(parents=True, exist_ok=True)
    entries = []
    try:
        for p in base.iterdir():
            if not p.is_file() or p.name.startswith("."):
                continue
            try:
                st = p.stat()
                entries.append(
                    {
                        "name": p.name,
                        "root": rk,
                        "size_bytes": st.st_size,
                        "modified_ts": int(st.st_mtime),
                        "modified": datetime.fromtimestamp(st.st_mtime).strftime("%d/%m %H:%M"),
                    }
                )
            except Exception:
                continue
        entries.sort(key=lambda x: x["modified_ts"], reverse=True)
        return {
            "status": "ok",
            "root": rk,
            "roots": list(roots.keys()),
            "files": entries[: max(1, min(int(limit or 35), 100))],
        }
    except Exception as exc:
        return {"status": "error", "message": f"Error listando archivos: {exc}"}


def save_uploaded_transfer_file(root_key: str, filename: str, raw_bytes: bytes) -> Dict[str, Any]:
    roots = _transfer_roots()
    rk = (root_key or "downloads").lower()
    base = roots.get(rk) or config.DOWNLOADS_DIR
    base.mkdir(parents=True, exist_ok=True)

    orig = Path(str(filename or "archivo_movil.bin")).name
    safe_name = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "_", orig).strip(" .") or f"archivo_{int(time.time())}.bin"
    dest = base / safe_name
    if dest.exists():
        stem, suf = dest.stem, dest.suffix
        dest = base / f"{stem}_{datetime.now().strftime('%H%M%S')}{suf}"
    dest.write_bytes(raw_bytes)
    return {
        "status": "ok",
        "filename": dest.name,
        "root": rk,
        "path": str(dest),
        "size_bytes": len(raw_bytes),
        "message": f"Archivo guardado en {rk.title()}: {dest.name}",
    }


def resolve_download_transfer_file(root_key: str, filename: str) -> Optional[Path]:
    p = _safe_resolve_file(root_key, filename)
    if p and p.exists() and p.is_file():
        return p
    return None


def open_remote_url_on_pc(url: str) -> Dict[str, Any]:
    clean = str(url or "").strip()
    if not re.match(r"^https?://", clean, re.IGNORECASE):
        if "." in clean and " " not in clean:
            clean = "https://" + clean
        else:
            return {"status": "error", "message": "La URL debe comenzar por http:// o https://."}
    webbrowser.open(clean)
    return {"status": "ok", "url": clean, "message": f"URL abierta en el navegador del PC: {clean}"}


# ==============================================================================
# BLOQUE 2: MEZCLADOR DE AUDIO POR APP (COM THREAD-SAFE), ESCENAS Y ENERGÍA
# ==============================================================================

_APP_AUDIO_LOCK = threading.Lock()
_APP_AUDIO_EXECUTOR: Optional[ThreadPoolExecutor] = None
_APP_AUDIO_COM_READY = False


def _run_app_audio_task(fn: Callable[[], Any]) -> Any:
    global _APP_AUDIO_EXECUTOR
    with _APP_AUDIO_LOCK:
        if _APP_AUDIO_EXECUTOR is None:
            _APP_AUDIO_EXECUTOR = ThreadPoolExecutor(max_workers=1, thread_name_prefix="EvoAppAudioMixer")

    def _wrapped():
        global _APP_AUDIO_COM_READY
        import comtypes

        if not _APP_AUDIO_COM_READY:
            comtypes.CoInitialize()
            _APP_AUDIO_COM_READY = True
        return fn()

    return _APP_AUDIO_EXECUTOR.submit(_wrapped).result(timeout=3.5)


def list_app_audio_sessions() -> Dict[str, Any]:
    """Lista las sesiones de audio activas por aplicación en Windows usando pycaw."""
    def _impl():
        from pycaw.pycaw import AudioUtilities

        sessions = AudioUtilities.GetAllSessions()
        by_app: Dict[str, Dict[str, Any]] = {}
        for sess in sessions:
            try:
                proc = getattr(sess, "Process", None)
                if not proc:
                    continue
                name = proc.name()
                if not name:
                    continue
                ctl = sess.SimpleAudioVolume
                if ctl is None:
                    continue
                vol = int(round(float(ctl.GetMasterVolume()) * 100))
                muted = bool(ctl.GetMute())
                key = name.lower()
                if key not in by_app:
                    by_app[key] = {
                        "app": name,
                        "display_name": re.sub(r"\.exe$", "", name, flags=re.IGNORECASE).title(),
                        "pids": [proc.pid],
                        "volume": vol,
                        "muted": muted,
                        "state": int(getattr(sess, "State", 0) or 0),
                    }
                else:
                    by_app[key]["pids"].append(proc.pid)
                    by_app[key]["volume"] = max(by_app[key]["volume"], vol)
            except Exception:
                continue

        items = sorted(by_app.values(), key=lambda x: (x["state"] != 1, x["display_name"].lower()))
        return {"status": "ok", "sessions": items}

    try:
        return _run_app_audio_task(_impl)
    except Exception as exc:
        return {"status": "error", "message": f"No se pudieron leer las sesiones de audio: {exc}", "sessions": []}


def set_app_audio_volume(app_name: str, volume: Optional[int] = None, muted: Optional[bool] = None) -> Dict[str, Any]:
    """Ajusta el volumen (0-100) y/o silencio de una aplicación concreta en Windows."""
    needle = re.sub(r"\.exe$", "", str(app_name or "").strip().lower())
    if not needle:
        return {"status": "error", "message": "Especifica el nombre de la aplicación."}

    def _impl():
        from pycaw.pycaw import AudioUtilities

        matched = 0
        out_vol = None
        out_mute = None
        for sess in AudioUtilities.GetAllSessions():
            try:
                proc = getattr(sess, "Process", None)
                if not proc:
                    continue
                pname = (proc.name() or "").lower()
                clean = re.sub(r"\.exe$", "", pname)
                if needle != clean and needle not in clean and needle not in pname:
                    continue
                ctl = sess.SimpleAudioVolume
                if ctl is None:
                    continue
                if volume is not None:
                    lvl = max(0, min(100, int(volume)))
                    ctl.SetMasterVolume(lvl / 100.0, None)
                    out_vol = lvl
                if muted is not None:
                    ctl.SetMute(1 if muted else 0, None)
                    out_mute = bool(muted)
                matched += 1
            except Exception:
                continue
        if matched == 0:
            return {"status": "error", "message": f"No hay sesión de audio activa para '{app_name}'."}
        return {
            "status": "ok",
            "app": app_name,
            "matched_sessions": matched,
            "volume": out_vol,
            "muted": out_mute,
        }

    try:
        return _run_app_audio_task(_impl)
    except Exception as exc:
        return {"status": "error", "message": f"Error ajustando audio de '{app_name}': {exc}"}


# --- ESCENAS DE UN TOQUE ---

def _default_scenes() -> List[Dict[str, Any]]:
    return [
        {
            "id": "modo-estudio",
            "name": "Modo Estudio",
            "subtitle": "Enfoque académico, volumen moderado y resumen de pendientes",
            "icon": "📚",
            "steps": [
                {"action": "audio_set_volume", "args": {"level": 28}},
                {"action": "win_minimize_all", "args": {}},
                {"action": "todo_list_tasks", "args": {}},
            ],
        },
        {
            "id": "modo-noche",
            "name": "Modo Noche",
            "subtitle": "Volumen bajo, minimiza distracciones y prepara descanso",
            "icon": "🌙",
            "steps": [
                {"action": "audio_set_volume", "args": {"level": 12}},
                {"action": "win_minimize_all", "args": {}},
            ],
        },
        {
            "id": "modo-cine",
            "name": "Modo Sofá / Cine",
            "subtitle": "Subida de audio multimedia y apertura de reproducción",
            "icon": "🎬",
            "steps": [
                {"action": "audio_set_volume", "args": {"level": 68}},
                {"action": "win_minimize_all", "args": {}},
            ],
        },
    ]


def list_scenes() -> Dict[str, Any]:
    scenes = _read_json(SCENES_FILE, [])
    if not scenes:
        scenes = _default_scenes()
        _write_json(SCENES_FILE, scenes)
    else:
        changed = False
        for sc in scenes:
            for st in sc.get("steps") or []:
                if st.get("action") == "media_volume_set":
                    st["action"] = "audio_set_volume"
                    changed = True
                elif st.get("action") == "sys_memory_status":
                    st["action"] = "sys_memory_usage"
                    changed = True
        if changed:
            _write_json(SCENES_FILE, scenes)
    return {"status": "ok", "scenes": scenes}


def save_scene(payload: Dict[str, Any]) -> Dict[str, Any]:
    scenes = list_scenes().get("scenes", [])
    name = str(payload.get("name") or "Escena Personalizada").strip()[:60]
    subtitle = str(payload.get("subtitle") or "Escena rápida multi-acción").strip()[:160]
    icon = str(payload.get("icon") or "✦").strip()[:6] or "✦"
    sid = str(payload.get("id") or "").strip() or re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or f"escena-{uuid.uuid4().hex[:4]}"

    clean_steps = []
    for st in payload.get("steps") or []:
        if isinstance(st, dict) and str(st.get("action") or "").strip():
            clean_steps.append(
                {
                    "action": str(st["action"]).strip(),
                    "args": st.get("args") if isinstance(st.get("args"), dict) else {},
                }
            )
    if not clean_steps:
        return {"status": "error", "message": "Una escena requiere al menos un paso válido."}

    entry = {"id": sid, "name": name, "subtitle": subtitle, "icon": icon, "steps": clean_steps}
    idx = next((i for i, s in enumerate(scenes) if s.get("id") == sid), -1)
    if idx >= 0:
        scenes[idx] = entry
    else:
        scenes.insert(0, entry)
    _write_json(SCENES_FILE, scenes)
    return {"status": "ok", "scene": entry}


def delete_scene(scene_id: str) -> Dict[str, Any]:
    scenes = list_scenes().get("scenes", [])
    filtered = [s for s in scenes if s.get("id") != scene_id]
    if len(filtered) == len(scenes):
        return {"status": "error", "message": "Escena no encontrada."}
    _write_json(SCENES_FILE, filtered)
    return {"status": "ok", "deleted": scene_id}


def execute_scene(scene_id: str) -> Dict[str, Any]:
    from evo.actions.core import execute_action

    scenes = list_scenes().get("scenes", [])
    scene = next((s for s in scenes if s.get("id") == scene_id), None)
    if not scene:
        return {"status": "error", "message": f"Escena '{scene_id}' no encontrada."}

    results = []
    ok_count = 0
    for st in scene.get("steps") or []:
        act = str(st.get("action") or "")
        args = st.get("args") if isinstance(st.get("args"), dict) else {}
        res = execute_action(act, args)
        ok = isinstance(res, dict) and res.get("status") == "ok"
        if ok:
            ok_count += 1
        results.append({"action": act, "status": res.get("status") if isinstance(res, dict) else "unknown", "result": res})

    return {
        "status": "ok" if ok_count > 0 else "error",
        "scene": scene["name"],
        "icon": scene.get("icon", "✦"),
        "ok_steps": ok_count,
        "total_steps": len(results),
        "steps": results,
        "message": f"Escena '{scene['name']}' ejecutada ({ok_count}/{len(results)} pasos).",
    }


# --- ENERGÍA SEGURA & TEMPORIZADOR CANCELABLE ---

_POWER_LOCK = threading.Lock()
_POWER_STATE: Dict[str, Any] = {
    "active": False,
    "mode": "",
    "execute_at": 0.0,
    "timer": None,
}


def monitor_display_off() -> Dict[str, Any]:
    """Apaga la señal del monitor sin cerrar sesión ni suspender aplicaciones."""
    from evo.actions.input import run_on_user_desktop
    import ctypes

    def _impl():
        HWND_BROADCAST = 0xFFFF
        WM_SYSCOMMAND = 0x0112
        SC_MONITORPOWER = 0xF170
        ctypes.windll.user32.SendMessageW(HWND_BROADCAST, WM_SYSCOMMAND, SC_MONITORPOWER, 2)

    try:
        run_on_user_desktop(_impl)
        return {"status": "ok", "message": "Señal de apagado enviada al monitor."}
    except Exception as exc:
        return {"status": "error", "message": f"No se pudo apagar el monitor: {exc}"}


def cancel_power_timer() -> Dict[str, Any]:
    with _POWER_LOCK:
        tmr = _POWER_STATE.get("timer")
        if tmr is not None:
            try:
                tmr.cancel()
            except Exception:
                pass
        was_active = bool(_POWER_STATE.get("active"))
        prev_mode = str(_POWER_STATE.get("mode") or "")
        _POWER_STATE.update({"active": False, "mode": "", "execute_at": 0.0, "timer": None})
    if prev_mode == "shutdown" or not was_active:
        try:
            import subprocess
            subprocess.run(["shutdown", "/a"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
        except Exception:
            pass
    return {"status": "ok", "was_active": was_active, "message": "Temporizador de energía cancelado."}


def get_power_timer_status() -> Dict[str, Any]:
    with _POWER_LOCK:
        active = bool(_POWER_STATE.get("active"))
        rem = max(0, int(round(_POWER_STATE.get("execute_at", 0.0) - time.time()))) if active else 0
        return {
            "status": "ok",
            "active": active and rem > 0,
            "mode": _POWER_STATE.get("mode", "") if active else "",
            "remaining_seconds": rem,
        }


def trigger_power_action(mode: str, delay_seconds: int = 0) -> Dict[str, Any]:
    from evo.actions.core import sys_lock_workstation, sys_sleep, sys_shutdown

    clean = str(mode or "").strip().lower()
    if clean == "lock":
        return sys_lock_workstation()
    if clean == "monitor_off":
        return monitor_display_off()

    if clean not in ("sleep", "shutdown"):
        return {"status": "error", "message": f"Acción de energía no soportada: {mode}"}

    delay = max(10, min(3600, int(delay_seconds or 30)))

    with _POWER_LOCK:
        old_tmr = _POWER_STATE.get("timer")
        if old_tmr is not None:
            try:
                old_tmr.cancel()
            except Exception:
                pass

        def _fire():
            with _POWER_LOCK:
                _POWER_STATE.update({"active": False, "mode": "", "execute_at": 0.0, "timer": None})
            if clean == "sleep":
                sys_sleep()
            else:
                sys_shutdown(delay_seconds=5)

        tmr = threading.Timer(float(delay), _fire)
        tmr.daemon = True
        tmr.start()
        _POWER_STATE.update(
            {
                "active": True,
                "mode": clean,
                "execute_at": time.time() + delay,
                "timer": tmr,
            }
        )

    label = "suspensión" if clean == "sleep" else "apagado"
    return {
        "status": "ok",
        "mode": clean,
        "delay_seconds": delay,
        "message": f"Temporizador de {label} programado en {delay}s (cancelable).",
    }


# ==============================================================================
# BLOQUE 3: MEMORIA PERSISTENTE, ASISTENTE CONTEXTUAL & WAKE WORD ("OYE EVO")
# ==============================================================================

def list_user_memory() -> Dict[str, Any]:
    items = _read_json(MEMORY_FILE, [])
    return {"status": "ok", "items": items}


def set_user_memory(key: str, value: str, category: str = "preferencia") -> Dict[str, Any]:
    k = str(key or "").strip()[:64]
    v = str(value or "").strip()[:400]
    cat = str(category or "preferencia").strip()[:32] or "preferencia"
    if not k or not v:
        return {"status": "error", "message": "Clave y valor son obligatorios para guardar en memoria."}

    items = _read_json(MEMORY_FILE, [])
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M")
    idx = next((i for i, it in enumerate(items) if str(it.get("key", "")).lower() == k.lower()), -1)
    entry = {"key": k, "value": v, "category": cat, "updated_at": now_str}
    if idx >= 0:
        items[idx] = entry
    else:
        items.insert(0, entry)
    _write_json(MEMORY_FILE, items[:100])
    return {"status": "ok", "item": entry, "items": items[:100], "message": f"Recordado: {k} = {v}"}


def delete_user_memory(key: str) -> Dict[str, Any]:
    k = str(key or "").strip().lower()
    items = _read_json(MEMORY_FILE, [])
    new_items = [it for it in items if str(it.get("key", "")).lower() != k]
    if len(new_items) == len(items):
        return {"status": "error", "message": f"No existe '{key}' en la memoria."}
    _write_json(MEMORY_FILE, new_items)
    return {"status": "ok", "items": new_items, "message": f"Elemento '{key}' eliminado de memoria."}


def get_memory_prompt_block() -> str:
    items = _read_json(MEMORY_FILE, [])
    if not items:
        return ""
    lines = [f"- [{it.get('category', 'nota')}] {it.get('key')}: {it.get('value')}" for it in items[:25]]
    return (
        "MEMORIA PERSISTENTE DEL USUARIO (alias, rutas, rutinas o preferencias guardadas):\n"
        + "\n".join(lines)
    )


def assist_active_window(question: str = "") -> Dict[str, Any]:
    """Combina título/proceso de la ventana activa + captura de pantalla + Vision AI para asistir al usuario."""
    from evo.actions.web_tools import win_get_active_window
    from evo.engines import vision as vision_engine

    win_info = win_get_active_window()
    title = str(win_info.get("title") or "Ventana activa desconocida")
    proc = str(win_info.get("process_name") or "Desconocido")

    shot = vision_engine.capture_pc_screen(ephemeral=True)
    if shot.get("status") != "ok" or not shot.get("data_url"):
        return {"status": "error", "message": shot.get("message") or "No se pudo capturar la ventana actual."}

    user_q = str(question or "").strip()
    prompt = (
        f"Contexto del sistema: el usuario tiene enfocada la aplicación '{proc}' con título '{title}'.\n"
        + (f"Petición del usuario: {user_q}\n" if user_q else "Explica qué está viendo/haciendo el usuario, detecta posibles errores o cuellos de botella, y propón los siguientes pasos más útiles de forma clara y directa en español.")
    )
    analysis = vision_engine.analyze_image(
        image_data_url=shot["data_url"],
        prompt=prompt,
        mode="explain",
    )
    if analysis.get("status") != "ok":
        return analysis
    return {
        "status": "ok",
        "window_title": title,
        "process_name": proc,
        "analysis": analysis.get("reply") or analysis.get("analysis") or "",
        "model": analysis.get("model", ""),
    }


# --- PALABRA DE ACTIVACIÓN LOCAL ("OYE EVO", OPT-IN Y OFF POR DEFECTO) ---

_WAKE_LOCK = threading.Lock()
_WAKE_STATE: Dict[str, Any] = {
    "enabled": False,
    "running": False,
    "seq": 0,
    "last_phrase": "",
    "last_triggered_at": None,
    "last_error": "",
}
_WAKE_STOP = threading.Event()
_WAKE_THREAD: Optional[threading.Thread] = None
_WAKE_PHRASES = ("oye evo", "hey evo", "hola evo", "ok evo", "oye, evo")


def _wake_loop() -> None:
    try:
        import numpy as np
        import sounddevice as sd
        import speech_recognition as sr
        import wave
    except Exception as exc:
        with _WAKE_LOCK:
            _WAKE_STATE["enabled"] = False
            _WAKE_STATE["running"] = False
            _WAKE_STATE["last_error"] = f"Dependencia de audio no disponible: {exc}"
        return

    sr_engine = sr.Recognizer()
    sample_rate = 16000
    chunk_sec = 2.0

    with _WAKE_LOCK:
        _WAKE_STATE["running"] = True
        _WAKE_STATE["last_error"] = ""

    while not _WAKE_STOP.is_set():
        try:
            rec = sd.rec(int(sample_rate * chunk_sec), samplerate=sample_rate, channels=1, dtype="int16")
            sd.wait()
            if _WAKE_STOP.is_set():
                break
            rms = float(np.sqrt(np.mean(np.square(rec.astype(np.float32))))) / 32768.0
            if rms < 0.018:
                continue

            wav_buf = io.BytesIO()
            with wave.open(wav_buf, "wb") as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(sample_rate)
                wf.writeframes(rec.tobytes())
            wav_buf.seek(0)

            with sr.AudioFile(wav_buf) as src:
                audio = sr_engine.record(src)
            text = ""
            try:
                text = sr_engine.recognize_google(audio, language="es-ES").lower().strip()
            except Exception:
                continue

            if any(ph in text for ph in _WAKE_PHRASES):
                with _WAKE_LOCK:
                    _WAKE_STATE["seq"] += 1
                    _WAKE_STATE["last_phrase"] = text
                    _WAKE_STATE["last_triggered_at"] = datetime.now().strftime("%H:%M:%S")
                time.sleep(2.5)
        except Exception as exc:
            with _WAKE_LOCK:
                _WAKE_STATE["last_error"] = str(exc)
            _WAKE_STOP.wait(2.0)

    with _WAKE_LOCK:
        _WAKE_STATE["running"] = False


def get_wakeword_status(since_seq: Optional[int] = None) -> Dict[str, Any]:
    with _WAKE_LOCK:
        seq = int(_WAKE_STATE["seq"])
        triggered = since_seq is not None and seq > int(since_seq)
        return {
            "status": "ok",
            "enabled": bool(_WAKE_STATE["enabled"]),
            "running": bool(_WAKE_STATE["running"]),
            "seq": seq,
            "triggered": triggered,
            "last_phrase": _WAKE_STATE["last_phrase"],
            "last_triggered_at": _WAKE_STATE["last_triggered_at"],
            "last_error": _WAKE_STATE["last_error"],
        }


def toggle_wakeword(enabled: bool) -> Dict[str, Any]:
    global _WAKE_THREAD
    want = bool(enabled)
    with _WAKE_LOCK:
        if want:
            _WAKE_STATE["enabled"] = True
            _WAKE_STOP.clear()
            if _WAKE_THREAD is None or not _WAKE_THREAD.is_alive():
                _WAKE_THREAD = threading.Thread(target=_wake_loop, name="EvoWakeWordListener", daemon=True)
                _WAKE_THREAD.start()
        else:
            _WAKE_STATE["enabled"] = False
            _WAKE_STOP.set()
    return get_wakeword_status()
