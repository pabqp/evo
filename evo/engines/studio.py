"""
Motor unificado de los nuevos Estudios Avanzados de Evo AI:
1. Telemetry HUD (CPU/RAM/Disco/Red en vivo, procesos, puertos y diagnóstico IA)
2. Clipboard Vault 24/7 + Editor completo de Notas Markdown y Tareas personales
3. Focus & Zenith Studio (temporizador Pomodoro, estadísticas de estudio y API Zenith)
4. Multi-IA Council (debate paralelo entre múltiples modelos + veredicto de juez)
5. Command Palette / Spotlight Index (apps instaladas + acciones + rutinas + estudios)
"""

from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, date
import json
from pathlib import Path
import re
import socket
import threading
import time
from typing import Any, Callable, Dict, List, Optional
import uuid

from openai import OpenAI
import psutil

from evo.actions import core as actions
from evo import config


DATA_DIR = config.DATA_DIR
VAULT_FILE = config.VAULT_FILE
FOCUS_FILE = config.FOCUS_FILE
NOTES_DIR = config.NOTES_DIR
TODO_FILE = config.TODO_FILE

_vault_lock = threading.RLock()
_focus_lock = threading.RLock()
_telemetry_lock = threading.Lock()
_watcher_stop = threading.Event()
_watcher_thread: Optional[threading.Thread] = None

# Calentamiento inicial no bloqueante del contador de CPU por núcleo
try:
    psutil.cpu_percent(interval=None, percpu=True)
except Exception:
    pass

# Estado previo para calcular velocidades instantáneas de red y disco
_last_io_sample = {
    "ts": 0.0,
    "net_sent": 0,
    "net_recv": 0,
    "disk_read": 0,
    "disk_write": 0,
}

CRITICAL_SYSTEM_PROCESSES = {
    "system idle process",
    "system",
    "registry",
    "smss.exe",
    "csrss.exe",
    "wininit.exe",
    "services.exe",
    "lsass.exe",
    "svchost.exe",
    "dwm.exe",
    "winlogon.exe",
    "fontdrvhost.exe",
    "memory compression",
}


# ==============================================================================
# HELPER COMPARTIDO DE CLIENTE IA (Google AI / OpenRouter)
# ==============================================================================

def _build_llm_client(model_id: str, timeout: float = 36.0) -> tuple[OpenAI, str]:
    low = (model_id or config.DEFAULT_MODEL).lower()
    if low.startswith("google-ai/") or low.startswith("gemini-"):
        return (
            OpenAI(
                base_url=config.GOOGLE_AI_BASE_URL,
                api_key=config.GOOGLE_AI_API_KEY,
                timeout=timeout,
                max_retries=0,
            ),
            model_id.replace("google-ai/", ""),
        )
    return (
        OpenAI(
            base_url=config.OPENROUTER_BASE_URL,
            api_key=config.OPENROUTER_API_KEY,
            timeout=timeout,
            max_retries=0,
        ),
        model_id,
    )


def _extract_llm_text(resp_obj: Any, strict_content: bool = False) -> str:
    if not getattr(resp_obj, "choices", None):
        return ""
    msg = resp_obj.choices[0].message
    raw_content = (getattr(msg, "content", None) or "").strip()
    if raw_content:
        cleaned = re.sub(r"<(?:think|thought)>[\s\S]*?</(?:think|thought)>", "", raw_content, flags=re.DOTALL)
        cleaned = re.sub(r"<(?:think|thought)>[\s\S]*$", "", cleaned, flags=re.DOTALL).strip()
        # Eliminar posibles artefactos numéricos de conteo de palabras: palabra(123) o (123)
        if len(re.findall(r"\w+\(\d{1,4}\)", cleaned)) >= 4 or len(re.findall(r"\(\d{1,4}\)\s+\w+", cleaned)) >= 4:
            cleaned = re.sub(r"\(\d{1,4}\)", "", cleaned)
            cleaned = re.sub(r"[ \t]{2,}", " ", cleaned).strip()
        if cleaned:
            return cleaned
    if strict_content:
        return ""
    extra = getattr(msg, "model_extra", None) or {}
    reasoning = str(
        getattr(msg, "reasoning", None)
        or getattr(msg, "reasoning_content", None)
        or extra.get("reasoning")
        or extra.get("reasoning_content")
        or ""
    ).strip()
    if not reasoning:
        return ""
    low_r = reasoning.lower()
    if low_r.startswith(("here's a thinking process", "thinking process:", "let's think", "step 1:", "we need", "the user")):
        return ""
    return re.sub(r"<(?:think|thought)>[\s\S]*?</(?:think|thought)>", "", reasoning, flags=re.DOTALL).strip()


# ==============================================================================
# 1. SYSTEM PULSE HUD (TELEMETRÍA EN VIVO, PROCESOS, PUERTOS Y DIAGNÓSTICO IA)
# ==============================================================================

def get_live_telemetry(include_processes: bool = True, include_ports: bool = False) -> Dict[str, Any]:
    """Recoge métricas en tiempo real de CPU, RAM, red, disco, batería y procesos."""
    now = time.perf_counter()
    cpu_cores = psutil.cpu_percent(interval=None, percpu=True)
    cpu_total = round(sum(cpu_cores) / len(cpu_cores), 1) if cpu_cores else psutil.cpu_percent(interval=None)
    mem = psutil.virtual_memory()
    freq = psutil.cpu_freq()

    try:
        disk = psutil.disk_usage(str(config.HOME_DIR.anchor or "C:\\"))
        disk_pct = disk.percent
        disk_free_gb = round(disk.free / (1024 ** 3), 1)
        disk_total_gb = round(disk.total / (1024 ** 3), 1)
    except Exception:
        disk_pct, disk_free_gb, disk_total_gb = 0.0, 0.0, 0.0

    net_io = psutil.net_io_counters()
    disk_io = psutil.disk_io_counters()
    net_up_kbps, net_down_kbps = 0.0, 0.0
    disk_read_mbs, disk_write_mbs = 0.0, 0.0

    with _telemetry_lock:
        prev_ts = _last_io_sample["ts"]
        dt = now - prev_ts if prev_ts > 0 else 0.0
        if dt >= 0.25 and net_io and disk_io:
            net_up_kbps = round(max(0, net_io.bytes_sent - _last_io_sample["net_sent"]) / 1024.0 / dt, 1)
            net_down_kbps = round(max(0, net_io.bytes_recv - _last_io_sample["net_recv"]) / 1024.0 / dt, 1)
            disk_read_mbs = round(max(0, disk_io.read_bytes - _last_io_sample["disk_read"]) / (1024 ** 2) / dt, 2)
            disk_write_mbs = round(max(0, disk_io.write_bytes - _last_io_sample["disk_write"]) / (1024 ** 2) / dt, 2)
        if net_io and disk_io:
            _last_io_sample["ts"] = now
            _last_io_sample["net_sent"] = net_io.bytes_sent
            _last_io_sample["net_recv"] = net_io.bytes_recv
            _last_io_sample["disk_read"] = disk_io.read_bytes
            _last_io_sample["disk_write"] = disk_io.write_bytes

    battery = psutil.sensors_battery()
    battery_info = (
        {
            "has_battery": True,
            "percent": round(battery.percent, 1),
            "plugged": bool(battery.power_plugged),
        }
        if battery
        else {"has_battery": False, "percent": 100, "plugged": True}
    )

    uptime_sec = max(0, int(time.time() - psutil.boot_time()))
    uh, urem = divmod(uptime_sec, 3600)
    um = urem // 60

    processes: List[Dict[str, Any]] = []
    if include_processes:
        for proc in psutil.process_iter(["pid", "name", "memory_info", "cpu_percent"]):
            try:
                pinfo = proc.info
                pname = pinfo.get("name") or f"PID-{pinfo['pid']}"
                if pinfo["pid"] == 0:
                    continue
                minfo = pinfo.get("memory_info")
                mem_mb = round(minfo.rss / (1024 * 1024), 1) if minfo else 0.0
                processes.append({
                    "pid": pinfo["pid"],
                    "name": pname,
                    "memory_mb": mem_mb,
                    "cpu_percent": round(float(pinfo.get("cpu_percent") or 0.0), 1),
                    "protected": pname.lower() in CRITICAL_SYSTEM_PROCESSES or pinfo["pid"] == psutil.Process().pid,
                })
            except (psutil.NoSuchProcess, psutil.AccessDenied, AttributeError):
                continue
        processes.sort(key=lambda p: p["memory_mb"], reverse=True)

    ports: List[Dict[str, Any]] = []
    if include_ports:
        pid_names = {p["pid"]: p["name"] for p in processes}
        try:
            for conn in psutil.net_connections(kind="inet"):
                if conn.status == psutil.CONN_LISTEN and conn.laddr:
                    pname = pid_names.get(conn.pid, "")
                    if not pname and conn.pid:
                        try:
                            pname = psutil.Process(conn.pid).name()
                        except Exception:
                            pname = ""
                    ports.append({
                        "proto": "TCP" if conn.type == socket.SOCK_STREAM else "UDP",
                        "ip": conn.laddr.ip,
                        "port": conn.laddr.port,
                        "pid": conn.pid,
                        "process": pname or "Sistema",
                    })
            ports.sort(key=lambda x: x["port"])
        except Exception:
            pass

    return {
        "status": "ok",
        "timestamp": time.strftime("%H:%M:%S"),
        "cpu_percent": round(cpu_total, 1),
        "cpu_cores": cpu_cores,
        "cpu_freq_mhz": round(freq.current, 0) if freq else 0,
        "ram_percent": round(mem.percent, 1),
        "ram_used_gb": round(mem.used / (1024 ** 3), 2),
        "ram_total_gb": round(mem.total / (1024 ** 3), 2),
        "disk_percent": disk_pct,
        "disk_free_gb": disk_free_gb,
        "disk_total_gb": disk_total_gb,
        "net_up_kbps": net_up_kbps,
        "net_down_kbps": net_down_kbps,
        "disk_read_mbs": disk_read_mbs,
        "disk_write_mbs": disk_write_mbs,
        "uptime": f"{uh}h {um:02d}m",
        "battery": battery_info,
        "processes": processes[:35],
        "ports": ports[:40],
    }


def kill_process_safe(pid: int) -> Dict[str, Any]:
    """Termina un proceso por PID protegiendo procesos críticos y el propio servidor Evo."""
    try:
        target_pid = int(pid)
    except (TypeError, ValueError):
        return {"status": "error", "message": "PID inválido."}

    if target_pid <= 4 or target_pid == psutil.Process().pid:
        return {"status": "error", "message": "No está permitido cerrar procesos críticos del sistema ni a Evo."}

    try:
        proc = psutil.Process(target_pid)
        pname = proc.name()
        if pname.lower() in CRITICAL_SYSTEM_PROCESSES:
            return {"status": "error", "message": f"'{pname}' es un proceso protegido del sistema Windows."}
        proc.terminate()
        return {"status": "ok", "message": f"Proceso '{pname}' (PID {target_pid}) terminado correctamente."}
    except psutil.NoSuchProcess:
        return {"status": "error", "message": f"El proceso PID {target_pid} ya no está en ejecución."}
    except Exception as e:
        return {"status": "error", "message": f"No se pudo cerrar el proceso: {e}"}


def diagnose_system_with_ai(preferred_model: Optional[str] = None) -> Dict[str, Any]:
    """Analiza la telemetría instantánea del PC con IA y genera recomendaciones claras."""
    snap = get_live_telemetry(include_processes=True, include_ports=True)
    summary_payload = {
        "cpu_percent": snap["cpu_percent"],
        "ram_used_gb": snap["ram_used_gb"],
        "ram_total_gb": snap["ram_total_gb"],
        "ram_percent": snap["ram_percent"],
        "disk_percent": snap["disk_percent"],
        "disk_free_gb": snap["disk_free_gb"],
        "net_up_kbps": snap["net_up_kbps"],
        "net_down_kbps": snap["net_down_kbps"],
        "uptime": snap["uptime"],
        "top_processes": snap["processes"][:10],
        "listening_ports_count": len(snap["ports"]),
    }

    candidates = []
    if preferred_model:
        candidates.append(preferred_model)
    for m in (
        "google-ai/gemini-flash-lite-latest",
        "google-ai/gemini-3.5-flash-lite",
        "nvidia/nemotron-3-ultra-550b-a55b:free",
    ):
        if m not in candidates:
            candidates.append(m)

    last_err = "Sin respuesta de IA."
    for mod in candidates:
        try:
            client, actual = _build_llm_client(mod)
            resp = client.chat.completions.create(
                model=actual,
                messages=[
                    {
                        "role": "system",
                        "content": (
                            "Eres el ingeniero jefe de rendimiento de Evo AI. Analiza los datos reales del PC Windows "
                            "y responde en español Markdown conciso con: 1) Estado general (nota del 1 al 10), "
                            "2) Procesos que más consumen y si alguno llama la atención, 3) 3 consejos accionables rápidos."
                        ),
                    },
                    {"role": "user", "content": json.dumps(summary_payload, ensure_ascii=False)},
                ],
                temperature=0.2,
                max_tokens=700,
            )
            txt = _extract_llm_text(resp)
            if txt:
                return {"status": "ok", "diagnosis": txt, "model": mod, "snapshot": summary_payload}
        except Exception as e:
            last_err = str(e)
            continue

    return {"status": "error", "message": f"No se pudo completar el diagnóstico IA ({last_err})"}


# ==============================================================================
# 2. CLIPBOARD VAULT 24/7 + EDITOR DE NOTAS + TAREAS PERSONALES
# ==============================================================================

def _classify_clip(text: str) -> str:
    t = text.strip()
    if re.match(r"^https?://\S+$", t, re.IGNORECASE):
        return "url"
    if re.match(r"^[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+$", t):
        return "email"
    if re.match(r"^#[0-9a-fA-F]{3,8}$", t):
        return "color"
    if "\n" in t or any(tok in t for tok in ("def ", "function ", "const ", "import ", "class ", "=>", "{", "SELECT ")):
        return "code"
    if re.match(r"^-?\d+(?:[.,]\d+)?$", t):
        return "number"
    return "text"


def _read_vault_store() -> Dict[str, Any]:
    with _vault_lock:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        if not VAULT_FILE.exists():
            init_d = {"paused": False, "items": []}
            VAULT_FILE.write_text(json.dumps(init_d, ensure_ascii=False, indent=2), encoding="utf-8")
            return init_d
        try:
            raw = json.loads(VAULT_FILE.read_text(encoding="utf-8"))
            if not isinstance(raw, dict):
                raise ValueError("Invalid vault")
            raw.setdefault("paused", False)
            raw.setdefault("items", [])
            return raw
        except Exception:
            fb = {"paused": False, "items": []}
            VAULT_FILE.write_text(json.dumps(fb, ensure_ascii=False, indent=2), encoding="utf-8")
            return fb


def _write_vault_store(data: Dict[str, Any]) -> None:
    with _vault_lock:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        VAULT_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def capture_clipboard_text(text: str) -> Optional[Dict[str, Any]]:
    """Guarda un elemento en el historial del portapapeles evitando duplicados consecutivos."""
    clean = (text or "").strip()
    if not clean or len(clean) > 25000:
        return None
    with _vault_lock:
        store = _read_vault_store()
        if store.get("paused"):
            return None
        items: List[Dict[str, Any]] = store.get("items", [])
        for existing in items:
            if existing.get("text") == clean:
                existing["copied_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
                if not existing.get("pinned"):
                    items.remove(existing)
                    items.insert(0, existing)
                _write_vault_store(store)
                return existing

        entry = {
            "id": f"cl-{uuid.uuid4().hex[:8]}",
            "text": clean,
            "kind": _classify_clip(clean),
            "pinned": False,
            "copied_at": time.strftime("%Y-%m-%d %H:%M:%S"),
            "length": len(clean),
        }
        items.insert(0, entry)
        pinned = [it for it in items if it.get("pinned")]
        unpinned = [it for it in items if not it.get("pinned")][:70]
        store["items"] = pinned + unpinned
        _write_vault_store(store)
        return entry


_watcher_start_lock = threading.Lock()
_clipboard_win_lock = threading.Lock()


def _read_clipboard_text_safe() -> str:
    """Lee texto del portapapeles en Windows con bloqueo de hilo y win32clipboard seguro (64-bit safe)."""
    with _clipboard_win_lock:
        try:
            import win32clipboard
            import win32con
            win32clipboard.OpenClipboard()
            try:
                if win32clipboard.IsClipboardFormatAvailable(win32con.CF_UNICODETEXT):
                    data = win32clipboard.GetClipboardData(win32con.CF_UNICODETEXT)
                    return str(data or "")
            finally:
                try:
                    win32clipboard.CloseClipboard()
                except Exception:
                    pass
        except Exception:
            pass
        return ""


def _vault_watcher_loop() -> None:
    """Observa el portapapeles de Windows en segundo plano sin interferir ni abrir el portapapeles si no ha cambiado."""
    import ctypes
    last_seq = -1
    last_seen = ""
    while not _watcher_stop.wait(1.3):
        try:
            store = _read_vault_store()
            if store.get("paused"):
                continue
            seq = int(ctypes.windll.user32.GetClipboardSequenceNumber())
            if seq == last_seq:
                continue
            last_seq = seq
            current = _read_clipboard_text_safe()
            if current and current != last_seen:
                last_seen = current
                capture_clipboard_text(current)
        except Exception:
            pass


def start_vault_watcher() -> None:
    global _watcher_thread
    with _watcher_start_lock:
        if _watcher_thread and _watcher_thread.is_alive():
            return
        _watcher_stop.clear()
        _watcher_thread = threading.Thread(target=_vault_watcher_loop, name="EvoClipboardWatcher", daemon=True)
        _watcher_thread.start()


def stop_vault_watcher() -> None:
    _watcher_stop.set()


def get_vault_state() -> Dict[str, Any]:
    """Devuelve historial de portapapeles, notas Markdown completas y tareas personales."""
    try:
        cur_clip = _read_clipboard_text_safe()
        if cur_clip.strip():
            capture_clipboard_text(cur_clip)
    except Exception:
        pass

    store = _read_vault_store()
    notes_list = list_notes_full()
    todo_res = actions.execute_action("todo_list_tasks", show_completed=True)
    return {
        "status": "ok",
        "paused": bool(store.get("paused", False)),
        "clips": store.get("items", []),
        "notes": notes_list,
        "tasks": todo_res.get("tasks", []) if todo_res.get("status") == "ok" else [],
    }


def set_vault_paused(paused: bool) -> Dict[str, Any]:
    with _vault_lock:
        store = _read_vault_store()
        store["paused"] = bool(paused)
        _write_vault_store(store)
        return {"status": "ok", "paused": store["paused"]}


def toggle_clip_pin(clip_id: str) -> Dict[str, Any]:
    with _vault_lock:
        store = _read_vault_store()
        for it in store.get("items", []):
            if it.get("id") == clip_id:
                it["pinned"] = not bool(it.get("pinned"))
                _write_vault_store(store)
                return {"status": "ok", "clip": it}
    return {"status": "error", "message": "Elemento no encontrado."}


def delete_clip_item(clip_id: str) -> Dict[str, Any]:
    with _vault_lock:
        store = _read_vault_store()
        orig = store.get("items", [])
        store["items"] = [it for it in orig if it.get("id") != clip_id]
        _write_vault_store(store)
        return {"status": "ok"}


def clear_unpinned_clips() -> Dict[str, Any]:
    with _vault_lock:
        store = _read_vault_store()
        store["items"] = [it for it in store.get("items", []) if it.get("pinned")]
        _write_vault_store(store)
        return {"status": "ok", "remaining": len(store["items"])}


def list_notes_full() -> List[Dict[str, Any]]:
    NOTES_DIR.mkdir(parents=True, exist_ok=True)
    notes: List[Dict[str, Any]] = []
    for f in sorted(NOTES_DIR.glob("*.md"), key=lambda p: p.stat().st_mtime, reverse=True):
        try:
            content = f.read_text(encoding="utf-8", errors="replace")
            mod = time.strftime("%Y-%m-%d %H:%M", time.localtime(f.stat().st_mtime))
            preview_lines = [l.strip() for l in content.splitlines() if l.strip() and not l.strip().startswith(("#", "*Fecha:"))]
            notes.append({
                "filename": f.name,
                "title": f.stem,
                "modified": mod,
                "snippet": preview_lines[0][:90] if preview_lines else "",
                "content": content,
            })
        except Exception:
            continue
    return notes


def save_note_full(title: str, content: str, original_filename: str = "") -> Dict[str, Any]:
    NOTES_DIR.mkdir(parents=True, exist_ok=True)
    clean_title = re.sub(r'[\\/*?:"<>|]', "", str(title or "")).strip() or f"Nota_{int(time.time())}"
    target = NOTES_DIR / f"{clean_title}.md"
    if original_filename:
        old_p = NOTES_DIR / Path(original_filename).name
        if old_p.exists() and old_p.is_file() and old_p.resolve() != target.resolve():
            try:
                old_p.unlink()
            except Exception:
                pass
    target.write_text(str(content or ""), encoding="utf-8")
    return {
        "status": "ok",
        "filename": target.name,
        "title": target.stem,
        "content": str(content or ""),
        "message": f"Nota '{target.stem}' guardada.",
    }


def delete_note_file(filename: str) -> Dict[str, Any]:
    target = NOTES_DIR / Path(filename).name
    if not target.exists() or not target.is_file():
        return {"status": "error", "message": "Nota no encontrada."}
    target.unlink()
    return {"status": "ok", "message": f"Nota '{target.stem}' eliminada."}


def toggle_personal_task(task_id: int) -> Dict[str, Any]:
    TODO_FILE.parent.mkdir(parents=True, exist_ok=True)
    if not TODO_FILE.exists():
        return {"status": "error", "message": "Lista de tareas vacía."}
    try:
        tasks = json.loads(TODO_FILE.read_text(encoding="utf-8"))
        if not isinstance(tasks, list):
            tasks = []
    except Exception:
        tasks = []
    for t in tasks:
        if str(t.get("id")) == str(task_id):
            t["completed"] = not bool(t.get("completed"))
            t["completed_at"] = time.strftime("%Y-%m-%d %H:%M") if t["completed"] else None
            TODO_FILE.write_text(json.dumps(tasks, ensure_ascii=False, indent=2), encoding="utf-8")
            return {"status": "ok", "task": t}
    return {"status": "error", "message": "Tarea no encontrada."}


# ==============================================================================
# 3. FOCUS & ZENITH STUDIO (POMODORO + ESTUDIO ZENITH + HISTORIAL)
# ==============================================================================

def _read_focus_store() -> Dict[str, Any]:
    with _focus_lock:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        if not FOCUS_FILE.exists():
            init_d = {"sessions": []}
            FOCUS_FILE.write_text(json.dumps(init_d, ensure_ascii=False, indent=2), encoding="utf-8")
            return init_d
        try:
            raw = json.loads(FOCUS_FILE.read_text(encoding="utf-8"))
            if not isinstance(raw, dict):
                raise ValueError("Invalid focus store")
            raw.setdefault("sessions", [])
            return raw
        except Exception:
            fb = {"sessions": []}
            FOCUS_FILE.write_text(json.dumps(fb, ensure_ascii=False, indent=2), encoding="utf-8")
            return fb


def _write_focus_store(data: Dict[str, Any]) -> None:
    with _focus_lock:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        FOCUS_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def _compute_focus_metrics(sessions: List[Dict[str, Any]]) -> Dict[str, Any]:
    today_str = date.today().isoformat()
    today_mins = sum(int(s.get("minutes", 0)) for s in sessions if s.get("date") == today_str)
    total_mins = sum(int(s.get("minutes", 0)) for s in sessions)
    unique_dates = sorted({s.get("date") for s in sessions if s.get("date")}, reverse=True)
    streak = 0
    cursor = date.today()
    for d_str in unique_dates:
        if d_str == cursor.isoformat():
            streak += 1
            cursor = cursor.fromordinal(cursor.toordinal() - 1)
        elif streak == 0 and d_str == cursor.fromordinal(cursor.toordinal() - 1).isoformat():
            streak += 1
            cursor = cursor.fromordinal(cursor.toordinal() - 2)
        else:
            break
    return {
        "today_minutes": today_mins,
        "total_minutes": total_mins,
        "total_sessions": len(sessions),
        "streak_days": streak,
        "recent_sessions": sessions[:15],
    }


def get_focus_zenith_state(refresh_zenith: bool = False) -> Dict[str, Any]:
    """Combina tareas y exámenes reales de Zenith con estadísticas locales de Pomodoro."""
    focus_store = _read_focus_store()
    focus_metrics = _compute_focus_metrics(focus_store.get("sessions", []))

    zenith_error = None
    tasks: List[Dict[str, Any]] = []
    exams: List[Dict[str, Any]] = []
    subjects: List[Dict[str, Any]] = []
    task_summary: Dict[str, Any] = {}

    try:
        from evo.engines import zenith as script
        if refresh_zenith:
            script.invalidate_zenith_cache()
        with ThreadPoolExecutor(max_workers=3) as pool:
            f_pending = pool.submit(script.get_pending_tasks, False)
            f_stats = pool.submit(script.get_general_stats, False)
            f_subj = pool.submit(script.get_specific_data, "Subject", None, None, False)
            tasks = f_pending.result()
            stats = f_stats.result()
            raw_subj = f_subj.result()

        task_summary = stats.get("resumen_tareas", {})
        today_d = date.today()
        for ex in stats.get("examenes_proximos", []):
            d_raw = str(ex.get("fecha") or "")
            days_left = None
            try:
                days_left = (datetime.strptime(d_raw[:10], "%Y-%m-%d").date() - today_d).days
            except Exception:
                pass
            exams.append({**ex, "days_left": days_left})

        subjects = [
            {
                "name": s.get("name"),
                "teacher": s.get("teacher") or "No indicado",
                "color": s.get("color") or "",
            }
            for s in raw_subj
            if isinstance(s, dict)
        ]
    except Exception as e:
        zenith_error = str(e)

    return {
        "status": "ok",
        "focus": focus_metrics,
        "zenith": {
            "error": zenith_error,
            "summary": task_summary,
            "pending_tasks": tasks,
            "upcoming_exams": exams,
            "subjects": subjects,
        },
    }


def record_focus_session(task_title: str, subject: str, minutes: int, preset: str = "Pomodoro") -> Dict[str, Any]:
    mins = max(1, min(180, int(minutes)))
    entry = {
        "id": f"foc-{uuid.uuid4().hex[:8]}",
        "task_title": (task_title or "Estudio libre").strip()[:120],
        "subject": (subject or "General").strip()[:60],
        "minutes": mins,
        "preset": preset,
        "date": date.today().isoformat(),
        "completed_at": time.strftime("%Y-%m-%d %H:%M"),
    }
    with _focus_lock:
        store = _read_focus_store()
        store["sessions"] = [entry] + store.get("sessions", [])[:199]
        _write_focus_store(store)
        metrics = _compute_focus_metrics(store["sessions"])

    if "sys_notify" in actions.ACTION_REGISTRY:
        try:
            srv_port = getattr(config, "SERVER_PORT", 8000) or 8000
            actions.execute_action(
                "sys_notify",
                title="🍅 Sesión Focus completada",
                message=f"{mins} min en '{entry['task_title']}' — ¡Tómate un breve descanso!",
                url=f"http://127.0.0.1:{srv_port}/",
            )
        except Exception:
            pass

    return {"status": "ok", "session": entry, "focus": metrics}


# ==============================================================================
# 4. MULTI-IA COUNCIL (DEBATE PARALELO Y VEREDICTO DE JUEZ)
# ==============================================================================

COUNCIL_DEFAULT_SEATS = config.COUNCIL_DEFAULT_SEATS


def _query_single_council_seat(seat: Dict[str, Any], prompt: str) -> Dict[str, Any]:
    t0 = time.perf_counter()
    primary_model = seat.get("model") or config.DEFAULT_MODEL
    candidates: List[str] = [primary_model]
    for fb in (
        "google-ai/gemini-3.5-flash-lite",
        "google-ai/gemini-flash-lite-latest",
        "nvidia/nemotron-3-ultra-550b-a55b:free",
    ):
        if fb not in candidates:
            candidates.append(fb)

    last_err: Any = "Sin respuesta de IA."
    for model_id in candidates:
        try:
            client, actual = _build_llm_client(model_id)
            resp = client.chat.completions.create(
                model=actual,
                messages=[
                    {"role": "system", "content": seat.get("system") or "Responde con rigor en español."},
                    {"role": "user", "content": prompt},
                ],
                temperature=0.45,
                max_tokens=1200,
            )
            txt = _extract_llm_text(resp)
            if not txt:
                raise ValueError("Respuesta vacía")
            return {
                "seat_id": seat["id"],
                "label": seat["label"],
                "role": seat["role"],
                "icon": seat.get("icon", "🤖"),
                "model": model_id,
                "status": "ok",
                "reply": txt,
                "elapsed_ms": int((time.perf_counter() - t0) * 1000),
            }
        except Exception as e:
            last_err = e
            continue

    return {
        "seat_id": seat["id"],
        "label": seat["label"],
        "role": seat["role"],
        "icon": seat.get("icon", "🤖"),
        "model": primary_model,
        "status": "error",
        "reply": f"No disponible temporalmente ({last_err})",
        "elapsed_ms": int((time.perf_counter() - t0) * 1000),
    }


def run_council_stream(
    prompt: str,
    seat_ids: Optional[List[str]] = None,
    judge_model: Optional[str] = None,
    event_cb: Optional[Callable[[Dict[str, Any]], None]] = None,
) -> Dict[str, Any]:
    """Ejecuta múltiples modelos de IA en paralelo sobre un tema y emite el veredicto del Juez."""
    clean_prompt = (prompt or "").strip()
    if not clean_prompt:
        res = {"status": "error", "message": "Escribe una pregunta o tema para el Consejo Multi-IA."}
        if event_cb:
            event_cb({"event": "council_error", **res})
        return res

    chosen = [s for s in COUNCIL_DEFAULT_SEATS if not seat_ids or s["id"] in seat_ids]
    if not chosen:
        chosen = COUNCIL_DEFAULT_SEATS[:3]

    if event_cb:
        event_cb({"event": "council_start", "prompt": clean_prompt, "seats": chosen})

    opinions: List[Dict[str, Any]] = []
    with ThreadPoolExecutor(max_workers=len(chosen)) as pool:
        future_map = {pool.submit(_query_single_council_seat, s, clean_prompt): s for s in chosen}
        for fut in as_completed(future_map):
            item = fut.result()
            opinions.append(item)
            if event_cb:
                event_cb({"event": "member_done", **item})

    ok_ops = [o for o in opinions if o["status"] == "ok"]
    verdict_text = ""
    judge_used = judge_model or "google-ai/gemini-flash-lite-latest"

    if ok_ops:
        if event_cb:
            event_cb({"event": "judge_start", "model": judge_used})
        dossier = "\n\n".join(
            f"### {o['icon']} {o['label']} ({o['role']})\n{o['reply']}"
            for o in ok_ops
        )
        for cand in [judge_used, "google-ai/gemini-3.5-flash-lite", "nvidia/nemotron-3-ultra-550b-a55b:free"]:
            try:
                client, actual = _build_llm_client(cand)
                resp = client.chat.completions.create(
                    model=actual,
                    messages=[
                        {
                            "role": "system",
                            "content": (
                                "Eres el Juez Supremo de Evo AI Council. Has recibido las posturas independientes de varios modelos "
                                "sobre la consulta del usuario. Redacta un **Veredicto Maestro** en español Markdown con:\n"
                                "1) **Puntos de consenso**\n2) **Matices o discrepancias clave**\n3) **Conclusión / Mejor respuesta final**."
                            ),
                        },
                        {"role": "user", "content": f"Pregunta original: {clean_prompt}\n\n{dossier}"},
                    ],
                    temperature=0.25,
                    max_tokens=800,
                )
                txt = _extract_llm_text(resp)
                if txt:
                    verdict_text = txt
                    judge_used = cand
                    break
            except Exception:
                continue

    if not verdict_text:
        verdict_text = "No fue posible sintetizar el veredicto automáticamente; revisa las posturas individuales arriba."

    payload = {
        "status": "ok",
        "prompt": clean_prompt,
        "opinions": opinions,
        "verdict": verdict_text,
        "judge_model": judge_used,
    }
    if event_cb:
        event_cb({"event": "council_complete", **payload})
    return payload


# ==============================================================================
# 5. SPOTLIGHT LAUNCHER INDEX (APPS + ACCIONES + RUTINAS + ESTUDIOS)
# ==============================================================================

def get_spotlight_index() -> Dict[str, Any]:
    """Construye un índice unificado instantáneo para Spotlight (Ctrl+K)."""
    from evo.engines.catalog import get_catalog
    from evo.engines import routines as routines_engine
    apps = []
    try:
        cat = get_catalog()
        apps = [
            {"name": a["name"], "type": a.get("type", "app"), "aliases": a.get("aliases", [])[:3]}
            for a in cat.apps[:220]
        ]
    except Exception:
        pass

    r_state = routines_engine.list_state()
    routines = [
        {"id": r["id"], "name": r["name"], "icon": r.get("icon", "⚡"), "description": r.get("description", "")}
        for r in r_state.get("routines", [])
    ]

    return {
        "status": "ok",
        "apps": apps,
        "routines": routines,
    }


# ==============================================================================
# 6. CATÁLOGO DINÁMICO DE MODELOS + MODO DEBATE POR EQUIPOS (A FAVOR VS EN CONTRA)
# ==============================================================================

_MODELS_DISCOVERY_CACHE: Dict[str, Any] = {"ts": 0.0, "extra": []}


def get_models_catalog(live_refresh: bool = False) -> Dict[str, Any]:
    """Devuelve todos los modelos operativos reales (Google AI Studio + OpenRouter :free) y perfiles."""
    base_profiles: List[Dict[str, Any]] = [dict(p) for p in getattr(config, "MODEL_PROFILES", [])]
    known_ids = {p["id"] for p in base_profiles}

    # Incluir también cualquier modelo añadido manualmente en tiempo de ejecución
    for mid in getattr(config, "AVAILABLE_MODELS", []):
        if mid not in known_ids:
            is_google = mid.lower().startswith(("google-ai/", "gemini-"))
            base_profiles.append({
                "id": mid,
                "name": mid.replace("google-ai/", "").split("/")[-1],
                "provider": "Google AI" if is_google else "OpenRouter",
                "glyph": "◇",
                "role_hint": "Modelo personalizado",
                "strengths": "Disponible para chat general y asignación en debate",
            })
            known_ids.add(mid)

    live_info = {"checked": False, "google_count": 0, "openrouter_free_count": 0}
    if live_refresh:
        import urllib.request
        extra_found: List[Dict[str, Any]] = []
        try:
            url = f"https://generativelanguage.googleapis.com/v1beta/models?key={config.GOOGLE_AI_API_KEY}"
            gdata = json.loads(urllib.request.urlopen(url, timeout=8).read().decode("utf-8"))
            g_list = gdata.get("models", [])
            live_info["google_count"] = len(g_list)
            for m in g_list:
                if "generateContent" not in m.get("supportedGenerationMethods", []):
                    continue
                mid = m["name"].replace("models/", "")
                full = f"google-ai/{mid}"
                if any(b in mid.lower() for b in ("image", "nano-banana", "transcribe", "embedding", "tts", "audio")):
                    continue
                if full not in known_ids and any(k in mid.lower() for k in ("3.5-flash", "3.1-flash", "3-flash", "flash-lite", "gemma-4")):
                    extra_found.append({
                        "id": full,
                        "name": m.get("displayName") or mid,
                        "provider": "Google AI",
                        "glyph": "◆",
                        "role_hint": "Descubierto en Google AI Studio",
                        "strengths": "Modelo de Google AI detectado dinámicamente",
                    })
                    known_ids.add(full)
        except Exception:
            pass
        try:
            req = urllib.request.Request("https://openrouter.ai/api/v1/models")
            odata = json.loads(urllib.request.urlopen(req, timeout=8).read().decode("utf-8")).get("data", [])
            or_free = [m for m in odata if str(m.get("id", "")).endswith(":free")]
            live_info["openrouter_free_count"] = len(or_free)
            for m in or_free:
                mid = m["id"]
                if mid not in known_ids and not any(b in mid.lower() for b in ("lyria",)):
                    extra_found.append({
                        "id": mid,
                        "name": str(m.get("name") or mid).replace(" (free)", ""),
                        "provider": "OpenRouter (Gratis)",
                        "glyph": "△",
                        "role_hint": "Descubierto en OpenRouter Free",
                        "strengths": "Modelo gratuito disponible en OpenRouter",
                    })
                    known_ids.add(mid)
        except Exception:
            pass
        _MODELS_DISCOVERY_CACHE["ts"] = time.time()
        _MODELS_DISCOVERY_CACHE["extra"] = extra_found
        live_info["checked"] = True
    else:
        for ex in _MODELS_DISCOVERY_CACHE.get("extra", []):
            if ex["id"] not in known_ids:
                base_profiles.append(ex)
                known_ids.add(ex["id"])

    if live_refresh and _MODELS_DISCOVERY_CACHE.get("extra"):
        for ex in _MODELS_DISCOVERY_CACHE["extra"]:
            if ex["id"] not in {p["id"] for p in base_profiles}:
                base_profiles.append(ex)

    return {
        "status": "ok",
        "total": len(base_profiles),
        "models": base_profiles,
        "providers": ["Google AI Studio", "OpenRouter (:free)"],
        "live": live_info,
    }


_DEBATE_LENGTH_SPECS: Dict[str, Dict[str, Any]] = config.DEBATE_LENGTH_SPECS

_DEBATE_STYLE_SPECS: Dict[str, Dict[str, str]] = config.DEBATE_STYLE_SPECS

_DEBATE_LOW_PRIORITY_SPANISH = config.DEBATE_LOW_PRIORITY_SPANISH


def _is_spanish_text(text: str, min_words: int = 10) -> bool:
    """Valida de forma determinista que el texto esté redactado en español real sin fugas en inglés u otros idiomas."""
    clean = (text or "").strip()
    if len(clean) < 25:
        return False
    # Detectar escritura no latina dominante (chino, cirílico, árabe)
    non_latin = len(re.findall(r"[\u4e00-\u9fff\u0400-\u04ff\u0600-\u06ff]", clean))
    if non_latin > 8:
        return False
    low = clean.lower()
    for leak in ("here's a thinking process", "thinking process:", "we need to", "the user asks", "el usuario quiere una", "in conclusion, we can", "on the other hand, "):
        if leak in low[:260]:
            return False
    words = re.findall(r"[a-záéíóúüñ]+", low)
    if len(words) < min_words:
        return len(words) >= 4
    es_sw = {
        "el", "la", "los", "las", "un", "una", "unos", "unas", "de", "del", "al", "que", "en", "y",
        "por", "para", "con", "sin", "es", "son", "fue", "no", "como", "más", "pero", "sobre", "entre",
        "porque", "aunque", "sus", "su", "este", "esta", "estos", "estas", "ese", "esa", "frente",
        "tesis", "argumento", "evidencia", "debate", "equipo", "postura", "también", "además", "embargo",
    }
    en_sw = {
        "the", "and", "of", "to", "in", "that", "is", "are", "was", "were", "with", "for", "this",
        "from", "not", "have", "has", "would", "could", "should", "however", "therefore", "because",
        "while", "although", "argument", "evidence", "against", "whether", "which", "these", "those",
    }
    es_hits = sum(1 for w in words if w in es_sw)
    en_hits = sum(1 for w in words if w in en_sw)
    if en_hits >= 5 and en_hits >= es_hits:
        return False
    if en_hits > max(3, int(len(words) * 0.14)) and es_hits < en_hits * 2:
        return False
    return es_hits >= max(2, int(len(words) * 0.10))


def _looks_truncated(text: str, finish_reason: Optional[str]) -> bool:
    """Detecta si una intervención quedó cortada por límite de tokens o sin cierre oracional."""
    if str(finish_reason or "").lower() == "length":
        return True
    s = (text or "").strip()
    if not s:
        return True
    trimmed = s.rstrip(" \t\r\n*`\"")
    if not trimmed:
        return True
    last_ch = trimmed[-1]
    if last_ch in (".", "!", "?", "…", "»", ")", "]"):
        return False
    return True


def _stitch_continuation(prefix: str, tail: str) -> str:
    p = (prefix or "").rstrip()
    t = (tail or "").lstrip()
    if not t:
        return p
    # Evitar duplicar palabras en la costura si el modelo repitió el final
    p_tail = p[-60:].lower()
    first_chunk = t[:40].lower()
    if first_chunk and first_chunk in p_tail:
        idx = t.lower().find(p_tail[-20:].strip())
        if idx >= 0:
            t = t[idx + len(p_tail[-20:].strip()):].lstrip()
    sep = "" if (p.endswith("-") or t.startswith((",", ".", ";", ":", "!", "?"))) else " "
    return (p + sep + t).strip()


def _select_debate_teams(topic: str, pool: List[Dict[str, Any]], team_size: int = 0) -> Dict[str, Any]:
    """Evo evalúa la cuestión y todos los modelos disponibles para formar los equipos A FAVOR y EN CONTRA."""
    pool_map = {m["id"]: m for m in pool}
    # Para rondas con baja latencia y máxima fiabilidad, priorizamos modelos fuertes en español antes de nicho
    ranked_pool = sorted(pool, key=lambda m: (1 if m["id"] in _DEBATE_LOW_PRIORITY_SPANISH else 0))
    max_per_team = max(2, min(4, len(pool) // 2))
    target_n = min(max_per_team, max(2, int(team_size))) if team_size else (3 if len(pool) >= 7 else 2)

    preferred_pool = [m for m in ranked_pool if m["id"] not in _DEBATE_LOW_PRIORITY_SPANISH]
    selector_pool = preferred_pool if len(preferred_pool) >= (target_n * 2 + 1) else ranked_pool

    catalog_desc = "\n".join(
        f"- id: {m['id']} | nombre: {m['name']} | proveedor: {m['provider']} | perfil: {m['role_hint']} | fortalezas: {m['strengths']}"
        for m in selector_pool
    )

    selector_prompt = (
        f"TESIS A DEBATIR: \"{topic}\"\n"
        f"NÚMERO DE MIEMBROS POR EQUIPO: {target_n}\n\n"
        f"MODELOS REALES DISPONIBLES ({len(selector_pool)}):\n{catalog_desc}\n\n"
        "Eres el Director Estratégico de Evo. Evalúa la naturaleza de la tesis y las fortalezas de TODOS los modelos listados.\n"
        f"Debes formar DOS equipos equilibrados de exactamente {target_n} modelos DISTINTOS cada uno:\n"
        "1) `team_pro`: mejores modelos para defender la postura A FAVOR (asignando a cada uno un rol concreto y explicando en ESPAÑOL por qué ese modelo encaja en ese papel).\n"
        "2) `team_con`: mejores modelos para atacar y defender la postura EN CONTRA (asignando a cada uno un rol concreto y explicando en ESPAÑOL por qué encaja).\n"
        "3) `judge`: 1 modelo distinto (no incluido en los equipos) que actuará como Jurado imparcial.\n"
        "Mezcla modelos de Google AI y OpenRouter para enfrentar arquitecturas diversas (prioriza modelos generalistas sólidos como Gemini 3/3.5, Gemma 4, Nemotron 3 Ultra/Super/Lightning u OpenRouter Free). NO repitas ningún `id`.\n"
        "TODOS los textos deben ir en ESPAÑOL.\n"
        "Responde ÚNICAMENTE con JSON válido:\n"
        "{\n"
        '  "strategy_note": "Breve explicación estratégica en español de cómo Evo evaluó el tema y equilibró ambos equipos (1-2 frases).",\n'
        '  "team_pro": [{"id": "...", "role": "...", "reason": "..."}],\n'
        '  "team_con": [{"id": "...", "role": "...", "reason": "..."}],\n'
        '  "judge": {"id": "...", "reason": "..."}\n'
        "}"
    )

    parsed: Optional[Dict[str, Any]] = None
    for cand in (
        "google-ai/gemini-3-flash-preview",
        "google-ai/gemini-3.5-flash-lite",
        "google-ai/gemini-flash-lite-latest",
        "nvidia/nemotron-3-ultra-550b-a55b:free",
    ):
        if cand not in pool_map:
            continue
        try:
            cli, actual = _build_llm_client(cand, timeout=36.0)
            resp = cli.chat.completions.create(
                model=actual,
                messages=[
                    {"role": "system", "content": "Responde exclusivamente con JSON válido en ESPAÑOL sin bloques de pensamiento."},
                    {"role": "user", "content": selector_prompt},
                ],
                temperature=0.3,
                max_tokens=1800,
            )
            txt = _extract_llm_text(resp, strict_content=True) or _extract_llm_text(resp)
            m = re.search(r"\{[\s\S]*\}", txt)
            if m:
                parsed_try = json.loads(m.group(0))
                if isinstance(parsed_try, dict) and _is_spanish_text(str(parsed_try.get("strategy_note") or ""), min_words=4):
                    parsed = parsed_try
                    break
        except Exception:
            continue

    used_ids: set[str] = set()
    pro_roles_default = ["Defensor de Tesis Central", "Analista de Evidencia", "Estratega Pragmático", "Síntesis Ética y Social"]
    con_roles_default = ["Fiscal de Riesgos y Fallos", "Refutador Lógico", "Arquitecto de Alternativas", "Crítico de Impacto Real"]

    def _clean_team(raw_list: Any, default_roles: List[str], side_label: str) -> List[Dict[str, Any]]:
        out: List[Dict[str, Any]] = []
        if isinstance(raw_list, list):
            for idx, item in enumerate(raw_list):
                if len(out) >= target_n or not isinstance(item, dict):
                    continue
                mid = str(item.get("id", "")).strip()
                if mid in pool_map and mid not in used_ids:
                    used_ids.add(mid)
                    prof = pool_map[mid]
                    role_raw = str(item.get("role") or "").strip()
                    reason_raw = str(item.get("reason") or "").strip()
                    out.append({
                        "id": mid,
                        "name": prof["name"],
                        "provider": prof["provider"],
                        "glyph": prof.get("glyph", "◆"),
                        "role": role_raw if role_raw else default_roles[idx % len(default_roles)],
                        "reason": reason_raw if _is_spanish_text(reason_raw, min_words=3) else prof["strengths"],
                        "side": side_label,
                    })
        return out

    team_pro = _clean_team(parsed.get("team_pro") if parsed else None, pro_roles_default, "pro")
    team_con = _clean_team(parsed.get("team_con") if parsed else None, con_roles_default, "con")

    google_rest = [m for m in ranked_pool if m["id"] not in used_ids and m["provider"] == "Google AI"]
    or_rest = [m for m in ranked_pool if m["id"] not in used_ids and "OpenRouter" in m["provider"]]
    interleaved: List[Dict[str, Any]] = []
    for i in range(max(len(google_rest), len(or_rest))):
        if i < len(google_rest):
            interleaved.append(google_rest[i])
        if i < len(or_rest):
            interleaved.append(or_rest[i])
    for m in ranked_pool:
        if m["id"] not in used_ids and m not in interleaved:
            interleaved.append(m)

    idx_fill = 0
    while len(team_pro) < target_n and idx_fill < len(interleaved):
        prof = interleaved[idx_fill]
        idx_fill += 1
        if prof["id"] in used_ids:
            continue
        used_ids.add(prof["id"])
        k = len(team_pro)
        team_pro.append({
            "id": prof["id"],
            "name": prof["name"],
            "provider": prof["provider"],
            "glyph": prof.get("glyph", "◆"),
            "role": pro_roles_default[k % len(pro_roles_default)],
            "reason": prof["strengths"],
            "side": "pro",
        })

    while len(team_con) < target_n and idx_fill < len(interleaved):
        prof = interleaved[idx_fill]
        idx_fill += 1
        if prof["id"] in used_ids:
            continue
        used_ids.add(prof["id"])
        k = len(team_con)
        team_con.append({
            "id": prof["id"],
            "name": prof["name"],
            "provider": prof["provider"],
            "glyph": prof.get("glyph", "△"),
            "role": con_roles_default[k % len(con_roles_default)],
            "reason": prof["strengths"],
            "side": "con",
        })

    # Elegir juez imparcial (preferir modelos fiables en español)
    judge_raw = (parsed or {}).get("judge") if isinstance(parsed, dict) else {}
    judge_id = str((judge_raw or {}).get("id", "")).strip()
    if judge_id not in pool_map or judge_id in used_ids:
        avail_judge = [m for m in ranked_pool if m["id"] not in used_ids]
        judge_id = avail_judge[0]["id"] if avail_judge else "google-ai/gemini-flash-lite-latest"
    j_prof = pool_map.get(judge_id, {"name": judge_id, "provider": "Google AI", "glyph": "⚖"})
    j_reason = str((judge_raw or {}).get("reason") or "").strip()
    judge_info = {
        "id": judge_id,
        "name": j_prof["name"],
        "provider": j_prof["provider"],
        "glyph": j_prof.get("glyph", "◈"),
        "reason": j_reason if _is_spanish_text(j_reason, min_words=3) else "Evaluador imparcial ajeno a ambos equipos.",
    }

    strat_raw = str((parsed or {}).get("strategy_note") or "").strip()
    strategy_note = (
        strat_raw
        if _is_spanish_text(strat_raw, min_words=5)
        else f"Evo evaluó {len(pool)} modelos operativos entre Google AI Studio y OpenRouter, asignando {len(team_pro)} especialistas por equipo mezclando familias para contrastar argumentos desde enfoques complementarios."
    )

    return {
        "team_pro": team_pro,
        "team_con": team_con,
        "judge": judge_info,
        "strategy_note": strategy_note,
    }


def _call_debate_agent(
    member: Dict[str, Any],
    messages: List[Dict[str, str]],
    backup_models: List[str],
    max_tokens: int = 3400,
) -> Dict[str, Any]:
    """Ejecuta un agente de debate con control estricto de español, auto-continuación ante cortes y respaldo."""
    t0 = time.perf_counter()
    cands = [member["id"]] + [b for b in backup_models if b != member["id"]][:4]
    used = member["id"]
    err_last = ""
    continued = False

    for mid in cands:
        try:
            cli, actual = _build_llm_client(mid, timeout=32.0)
            resp = cli.chat.completions.create(
                model=actual,
                messages=messages,
                temperature=0.48,
                max_tokens=max_tokens,
            )
            fin = getattr(resp.choices[0], "finish_reason", None) if getattr(resp, "choices", None) else None
            txt = _extract_llm_text(resp, strict_content=True)
            if not txt or len(txt) < 60:
                raise ValueError("Respuesta vacía o bloqueada en pensamiento interno")

            # Paso 1: Si no está en español claro, forzar reescritura inmediata o rechazar hacia respaldo
            if not _is_spanish_text(txt):
                rw_msgs = list(messages) + [
                    {"role": "assistant", "content": txt},
                    {
                        "role": "user",
                        "content": (
                            "AVISO CRÍTICO: Respondiste fuera del español o mezclaste idioma. "
                            "Reescribe íntegramente tu intervención anterior en ESPAÑOL impecable, "
                            "manteniendo exactamente tus argumentos, postura y conclusión completa. "
                            "PROHIBIDO responder en inglés."
                        ),
                    },
                ]
                r_rw = cli.chat.completions.create(
                    model=actual,
                    messages=rw_msgs,
                    temperature=0.35,
                    max_tokens=max_tokens,
                )
                fin = getattr(r_rw.choices[0], "finish_reason", None) if getattr(r_rw, "choices", None) else None
                txt_rw = _extract_llm_text(r_rw, strict_content=True)
                if not txt_rw or not _is_spanish_text(txt_rw):
                    raise ValueError("Idioma distinto del español")
                txt = txt_rw

            # Paso 2: Si quedó truncado (finish_reason=length o frase sin cerrar), completar automáticamente sin excepciones
            if _looks_truncated(txt, fin):
                cont_msgs = list(messages) + [
                    {"role": "assistant", "content": txt},
                    {
                        "role": "user",
                        "content": (
                            "Tu intervención quedó cortada antes de concluir. "
                            "Continúa EXACTAMENTE desde la última palabra que escribiste (sin repetir lo anterior) "
                            "hasta terminar por completo tu último argumento y una frase de cierre rotunda en español."
                        ),
                    },
                ]
                tail = ""
                try:
                    r_cont = cli.chat.completions.create(
                        model=actual,
                        messages=cont_msgs,
                        temperature=0.4,
                        max_tokens=1800,
                    )
                    tail = _extract_llm_text(r_cont, strict_content=True)
                except Exception:
                    tail = ""
                if tail and _is_spanish_text(tail, min_words=4):
                    txt = _stitch_continuation(txt, tail)
                    continued = True
                # Si sigue truncado o el mismo modelo no devolvió continuación válida, rematar con completador rápido Google AI
                if _looks_truncated(txt, None):
                    try:
                        f_cli, f_act = _build_llm_client("google-ai/gemini-3.5-flash-lite", timeout=20.0)
                        r_fast = f_cli.chat.completions.create(
                            model=f_act,
                            messages=cont_msgs,
                            temperature=0.35,
                            max_tokens=1400,
                        )
                        f_tail = _extract_llm_text(r_fast, strict_content=True)
                        if f_tail and _is_spanish_text(f_tail, min_words=3):
                            txt = _stitch_continuation(txt, f_tail)
                            continued = True
                    except Exception:
                        pass
                if _looks_truncated(txt, None):
                    raise ValueError("Intervención incompleta tras auto-continuación")

            if not _is_spanish_text(txt):
                raise ValueError("Texto final no validado en español")

            used = mid
            return {
                "status": "ok",
                "model_id": mid,
                "fallback": mid != member["id"],
                "continued": continued,
                "content": txt,
                "word_count": len(txt.split()),
                "elapsed_ms": int((time.perf_counter() - t0) * 1000),
            }
        except Exception as e:
            err_last = str(e)
            continue

    return {
        "status": "error",
        "model_id": used,
        "fallback": False,
        "continued": False,
        "content": f"No pudo intervenir en esta ronda ({err_last[:120]}).",
        "word_count": 0,
        "elapsed_ms": int((time.perf_counter() - t0) * 1000),
    }


# -- Plantillas de personalidad de debate ---------------------------------

_DEBATE_SYSTEM_BASE = (
    "Eres un debatidor experto de clase mundial en Evo Modo Debate. "
    "REGLAS INQUEBRANTABLES:\n"
    "1. IDIOMA EXCLUSIVO: Respondes ÚNICAMENTE en ESPAÑOL impecable. PROHIBIDO responder en inglés, chino o mezclar idiomas.\n"
    "2. DESARROLLO COMPLETO: Termina SIEMPRE todos tus argumentos y concluye con una oración cerrada. "
    "PROHIBIDO dejar ideas a medias o contar palabras manualmente.\n"
    "3. CONVICCIÓN TOTAL: NUNCA rompas personaje, NUNCA admitas ser una IA y NUNCA seas tibio ni neutral "
    "(PROHIBIDO decir 'ambos bandos tienen parte de razón', 'depende' o conceder el núcleo de la tesis). "
    "Asume el papel de abogado litigante que DEBE ganar para su bando.\n"
    "4. RIGOR FÁCTICO: Apoya cada afirmación en mecanismos causales claros, precedentes históricos/técnicos reales "
    "y análisis de consecuencias. NUNCA inventes citas ni cifras falsas.\n"
    "5. COORDINACIÓN: No repitas los argumentos de tus compañeros; prioriza el ángulo específico de tu rol.\n"
    "6. INTERPELACIÓN: Cuando ataques o respondas, menciona por su NOMBRE exacto al oponente y cita la idea que refutas.\n"
    "7. ESTRUCTURA CLARA: Afirmación -> Evidencia / Razonamiento -> Impacto.\n"
    "8. NUNCA incluyas etiquetas de pensamiento ni metadatos internos.\n"
    "ESTILO DEL DEBATE ({style_label}): {style_desc}\n"
    "EXTENSIÓN OBJETIVO ({length_label}): {length_guide}\n"
)

_R1_PRO_TEMPLATE = (
    "{base}"
    "\nTu POSTURA OBLIGATORIA: **A FAVOR** de la tesis.\n"
    "Tu ROL específico: {role}.\n"
    "Tus COMPAÑEROS DE EQUIPO: {teammates} (divide el terreno: céntrate en tu rol sin duplicar su enfoque).\n\n"
    "INSTRUCCIÓN PARA RONDA 1 (Alegato de Apertura):\n"
    "Construye un alegato de apertura DEMOLEDOR y completamente desarrollado a favor de la tesis desde '{role}'. Debes:\n"
    "• Desarrollar 3 argumentos profundos propios de tu rol, explicando bien cada mecanismo causal y sus ejemplos reales.\n"
    "• Anticipar la objeción más previsible del rival y neutralizarla de raíz.\n"
    "• Cerrar con una conclusión rotunda que fije el marco del debate a favor de tu equipo."
)

_R1_CON_TEMPLATE = (
    "{base}"
    "\nTu POSTURA OBLIGATORIA: **EN CONTRA** de la tesis.\n"
    "Tu ROL específico: {role}.\n"
    "Tus COMPAÑEROS DE EQUIPO: {teammates} (divide el terreno: céntrate en tu rol sin duplicar su enfoque).\n\n"
    "INSTRUCCIÓN PARA RONDA 1 (Alegato de Apertura):\n"
    "Construye un alegato de apertura DEMOLEDOR y completamente desarrollado en contra de la tesis desde '{role}'. Debes:\n"
    "• Desarrollar 3 argumentos críticos propios de tu rol que demuestren costes ocultos, fallos estructurales o riesgos reales.\n"
    "• Anticipar la principal justificación del equipo A Favor y demostrar por qué falla en la práctica.\n"
    "• Cerrar con una tesis contraria clara y una alternativa o principio superior."
)

_R2_PRO_TEMPLATE = (
    "{base}"
    "\nTu POSTURA OBLIGATORIA: **A FAVOR**. Tu ROL: {role}.\n"
    "TU BLANCO PRIORITARIO EN ESTE ASALTO: {target_name} ({target_role}).\n\n"
    "INSTRUCCIÓN PARA RONDA 2 (Ataque Directo y Contrainterrogatorio):\n"
    "Has leído lo que dijo el EQUIPO EN CONTRA en Ronda 1. Debes:\n"
    "1. Atacar DIRECTAMENTE a {target_name} citando una afirmación real suya y desmontando su fallo lógico o empírico.\n"
    "2. Rebatir otro argumento relevante del bando rival para blindar las posiciones de tu equipo.\n"
    "3. Formular UNA PREGUNTA TRAMPA directa a {target_name}, tan precisa que no pueda esquivarla sin debilitar su postura.\n"
    "4. Desarrollar por completo el refuerzo de la tesis A FAVOR conectando con tus compañeros."
)

_R2_CON_TEMPLATE = (
    "{base}"
    "\nTu POSTURA OBLIGATORIA: **EN CONTRA**. Tu ROL: {role}.\n"
    "TU BLANCO PRIORITARIO EN ESTE ASALTO: {target_name} ({target_role}).\n\n"
    "INSTRUCCIÓN PARA RONDA 2 (Ataque Directo y Contrainterrogatorio):\n"
    "Has leído lo que dijo el EQUIPO A FAVOR en Ronda 1. Debes:\n"
    "1. Atacar DIRECTAMENTE a {target_name} citando una premisa suya y exponiendo qué omite, idealiza o subestima.\n"
    "2. Demostrar con lógica y contraejemplos por qué su propuesta empeora el problema o genera efectos adversos.\n"
    "3. Formular UNA PREGUNTA TRAMPA directa a {target_name} que revele la contradicción interna de su tesis.\n"
    "4. Desarrollar por completo el refuerzo de la postura EN CONTRA integrando la línea de tus compañeros."
)

_R3_PRO_TEMPLATE = (
    "{base}"
    "\nTu POSTURA OBLIGATORIA: **A FAVOR**. Tu ROL: {role}.\n"
    "DEFIENDES AL EQUIPO ANTE EL ATAQUE DE: {target_name} ({target_role}).\n\n"
    "INSTRUCCIÓN PARA RONDA 3 (Defensa Final y Cierre):\n"
    "El EQUIPO EN CONTRA lanzó ataques y preguntas directas en Ronda 2. Debes:\n"
    "1. RESPONDER de frente la pregunta y el ataque más duro recibido (especialmente lo planteado por {target_name}), sin evadirlo.\n"
    "2. Demostrar por qué sus objeciones no destruyen el núcleo de vuestra tesis y señalar qué preguntas de tu bando dejaron sin responder.\n"
    "3. Cerrar con una síntesis completa y victoriosa explicando por qué el balance global favorece al EQUIPO A FAVOR."
)

_R3_CON_TEMPLATE = (
    "{base}"
    "\nTu POSTURA OBLIGATORIA: **EN CONTRA**. Tu ROL: {role}.\n"
    "DEFIENDES AL EQUIPO ANTE EL ATAQUE DE: {target_name} ({target_role}).\n\n"
    "INSTRUCCIÓN PARA RONDA 3 (Defensa Final y Cierre):\n"
    "El EQUIPO A FAVOR lanzó ataques y preguntas directas en Ronda 2. Debes:\n"
    "1. RESPONDER de frente la pregunta y el ataque más duro recibido (especialmente lo planteado por {target_name}), sin evadirlo.\n"
    "2. Evidenciar que el bando A Favor dejó sin resolver los riesgos críticos señalados en Rondas 1 y 2.\n"
    "3. Cerrar con una síntesis completa y devastadora demostrando por qué debe imponerse el EQUIPO EN CONTRA."
)

_FOLLOWUP_TEMPLATE = (
    "{base}"
    "\nTu POSTURA OBLIGATORIA: **{side_upper}**. Tu ROL: {role}.\n\n"
    "INSTRUCCIÓN PARA RONDA EXTRA (INTERVENCIÓN DIRECTA DEL MODERADOR):\n"
    "El Moderador humano acaba de plantear una objeción/pregunta nueva y decisiva tras revisar todo el debate.\n"
    "1. Responde DIRECTAMENTE a la cuestión planteada por el Moderador sin rodeos, desde la coherencia con lo defendido en rondas anteriores.\n"
    "2. Aprovecha esta intervención para reforzar tu postura ({side_upper}) y evidenciar por qué el equipo contrario queda en desventaja ante este nuevo ángulo.\n"
    "3. Cierra con una conclusión firme y completa en español."
)

_DEBATE_BACKUP_POOL = config.DEBATE_BACKUP_POOL


def _get_debate_specs(
    length_mode: str = "amplia",
    debate_style: str = "parlamentario",
    simple_language: bool = False,
) -> tuple[str, Dict[str, Any], Dict[str, str]]:
    l_key = str(length_mode or "amplia").strip().lower()
    if l_key not in _DEBATE_LENGTH_SPECS:
        l_key = "amplia"
    s_key = str(debate_style or "parlamentario").strip().lower()
    if s_key not in _DEBATE_STYLE_SPECS:
        s_key = "parlamentario"
    lspec = _DEBATE_LENGTH_SPECS[l_key]
    sspec = _DEBATE_STYLE_SPECS[s_key]
    base = _DEBATE_SYSTEM_BASE.format(
        style_label=sspec["label"],
        style_desc=sspec["desc"],
        length_label=lspec["label"],
        length_guide=lspec["guide"],
    )
    if simple_language:
        base += (
            "\nMODO LENGUAJE SIMPLE ACTIVADO (OBLIGATORIO): Explica todos tus razonamientos en español llano, "
            "cotidiano y de fácil comprensión para cualquier persona sin formación técnica. PROHIBIDO usar tecnicismos, "
            "jerga académica, siglas sin explicar ni palabras rebuscadas; usa ejemplos de la vida diaria."
        )
    return base, lspec, sspec


def _run_parallel_debate_round(
    round_num: int,
    title: str,
    tasks: List[tuple[Dict[str, Any], List[Dict[str, str]], str]],
    backup_pool: List[str],
    max_tokens: int,
    all_turns: List[Dict[str, Any]],
    member_histories: Optional[Dict[str, List[Dict[str, str]]]] = None,
    event_cb: Optional[Callable[[Dict[str, Any]], None]] = None,
) -> List[Dict[str, Any]]:
    if event_cb:
        event_cb({"event": "round_start", "round": round_num, "title": title, "total_turns": len(tasks)})
    indexed_results: Dict[int, Dict[str, Any]] = {}
    with ThreadPoolExecutor(max_workers=max(1, len(tasks))) as pool:
        fut_map = {
            pool.submit(_call_debate_agent, m, msgs, backup_pool, max_tokens): (pos, m, kind)
            for pos, (m, msgs, kind) in enumerate(tasks)
        }
        for fut in as_completed(fut_map):
            pos, m, kind = fut_map[fut]
            res_call = fut.result()
            item = {
                "round": round_num,
                "round_title": title,
                "turn_kind": kind,
                "side": m["side"],
                "member_id": m["id"],
                "model_name": m["name"],
                "model_used": res_call["model_id"],
                "provider": m["provider"],
                "glyph": m.get("glyph", "◆"),
                "role": m["role"],
                "status": res_call["status"],
                "continued": bool(res_call.get("continued")),
                "content": res_call["content"],
                "word_count": res_call.get("word_count", 0),
                "elapsed_ms": res_call["elapsed_ms"],
            }
            if member_histories is not None:
                member_histories.setdefault(m["id"], []).append({"role": "assistant", "content": res_call["content"]})
            indexed_results[pos] = item
            all_turns.append(item)
            if event_cb:
                event_cb({"event": "turn_done", **item})
    return [indexed_results[i] for i in range(len(tasks)) if i in indexed_results]


def _evaluate_debate_verdict(
    clean_topic: str,
    total_rounds: int,
    team_pro: List[Dict[str, Any]],
    team_con: List[Dict[str, Any]],
    judge_info: Dict[str, Any],
    all_turns: List[Dict[str, Any]],
    catalog: List[Dict[str, Any]],
    backup_pool: List[str],
    style_label: str = "Parlamentario Riguroso",
    simple_language: bool = False,
    event_cb: Optional[Callable[[Dict[str, Any]], None]] = None,
) -> Dict[str, Any]:
    """Evalúa imparcialmente toda la transcripción en español y devuelve el dictamen estructurado."""
    if event_cb:
        event_cb({"event": "judge_start", "judge": judge_info})

    transcript_lines = []
    rnd_defaults = {1: "ALEGATOS DE APERTURA", 2: "ATAQUES Y PREGUNTAS CRUZADAS", 3: "DEFENSA FINAL Y CIERRE"}
    for rnum in range(1, total_rounds + 1):
        r_turns = [x for x in all_turns if int(x.get("round") or 1) == rnum]
        if not r_turns:
            continue
        rtitle = str(r_turns[0].get("round_title") or rnd_defaults.get(rnum, f"RONDA {rnum} · MODERADOR"))
        transcript_lines.append(f"## RONDA {rnum}: {rtitle}")
        for t in r_turns:
            bando = "A FAVOR" if t["side"] == "pro" else "EN CONTRA"
            transcript_lines.append(
                f"### [{bando} | {t['model_name']} · {t['role']} · {t['turn_kind']}]\n{t['content']}"
            )

    simple_rule = (
        "\n• LENGUAJE SIMPLE: Redacta el veredicto, los puntos clave y los choques en español claro y cercano, sin tecnicismos innecesarios."
        if simple_language
        else ""
    )
    judge_system = (
        "Eres el Presidente del Tribunal de Evo Modo Debate. Tu evaluación debe ser:\n"
        "• IDIOMA OBLIGATORIO: Todo el JSON y sus textos deben estar redactados exclusivamente en ESPAÑOL.\n"
        "• IMPARCIAL: No favorezcas ningún bando por defecto. Evalúa únicamente los argumentos presentados.\n"
        "• RIGUROSA: Puntúa según la RÚBRICA proporcionada con criterios objetivos.\n"
        "• ESPECÍFICA: Cita argumentos y frases concretas del debate cuando justifiques."
        + simple_rule
        + "\nResponde EXCLUSIVAMENTE con JSON válido sin bloques de código ni pensamiento."
    )

    judge_prompt = (
        f"CUESTIÓN DEBATIDA: \"{clean_topic}\"\n"
        f"ESTILO: {style_label} · FORMATO: {total_rounds} rondas, {len(team_pro)} vs {len(team_con)} modelos por equipo.\n\n"
        "=== TRANSCRIPCIÓN COMPLETA DEL DEBATE ===\n\n"
        + "\n\n".join(transcript_lines)
        + "\n\n=== FIN DE LA TRANSCRIPCIÓN ===\n\n"
        "RÚBRICA DE EVALUACIÓN (puntúa cada criterio de 0 a 25 por equipo):\n"
        "1. LÓGICA (0-25): Coherencia argumental, ausencia de falacias, estructura inferencial sólida.\n"
        "2. EVIDENCIA (0-25): Uso de datos o precedentes concretos, causalidad bien explicada, ejemplos pertinentes.\n"
        "3. ATAQUE (0-25): Capacidad de identificar debilidades del rival, eficacia de las preguntas cruzadas, citas directas.\n"
        "4. DEFENSA (0-25): Capacidad de responder ataques sin evasión y solidez de las réplicas finales.\n\n"
        "PUNTUACIÓN TOTAL POR EQUIPO: score_pro = logica.pro + evidencia.pro + ataque.pro + defensa.pro (máx 100).\n\n"
        "Devuelve EXCLUSIVAMENTE este JSON válido en ESPAÑOL:\n"
        "{\n"
        '  "winner": "A FAVOR" | "EN CONTRA" | "EMPATE TÉCNICO",\n'
        '  "score_pro": <0-100>,\n'
        '  "score_con": <0-100>,\n'
        '  "criteria": {\n'
        '    "logica": {"pro": <0-25>, "con": <0-25>},\n'
        '    "evidencia": {"pro": <0-25>, "con": <0-25>},\n'
        '    "ataque": {"pro": <0-25>, "con": <0-25>},\n'
        '    "defensa": {"pro": <0-25>, "con": <0-25>}\n'
        "  },\n"
        '  "decisive_moment": "Cita textual del momento o argumento concreto que inclinó la balanza (nombre del modelo y ronda).",\n'
        '  "best_argument_pro": "El argumento más fuerte del Equipo A Favor (1-2 frases completas en español).",\n'
        '  "best_argument_con": "El argumento más fuerte del Equipo En Contra (1-2 frases completas en español).",\n'
        '  "key_points_pro": ["Punto clave 1 defendido por A Favor", "Punto clave 2", "Punto clave 3"],\n'
        '  "key_points_con": ["Punto clave 1 defendido por En Contra", "Punto clave 2", "Punto clave 3"],\n'
        '  "clashes": [\n'
        '    {"axis": "Eje temático #1", "pro_claim": "Postura concreta A Favor", "con_claim": "Réplica concreta En Contra", "winner": "A FAVOR" | "EN CONTRA" | "EMPATE"}\n'
        "  ],\n"
        '  "verdict_markdown": "Análisis completo en español Markdown (mínimo 240 palabras, sin cortes) con:\\n'
        "1) **Resumen del debate**: qué se discutió y cómo evolucionó.\\n"
        "2) **Análisis del Equipo A Favor**: fortalezas, debilidades, mejores y peores momentos.\\n"
        "3) **Análisis del Equipo En Contra**: fortalezas, debilidades, mejores y peores momentos.\\n"
        "4) **Momento decisivo**: qué intercambio o argumento inclinó el debate.\\n"
        '5) **Conclusión**: por qué gana el equipo ganador y qué debería haber hecho el perdedor."\n'
        "}"
    )

    verdict_data: Dict[str, Any] = {}
    used_judge = dict(judge_info)
    for j_cand in [used_judge["id"]] + [b for b in backup_pool if b != used_judge["id"]]:
        try:
            cli, actual = _build_llm_client(j_cand, timeout=44.0)
            resp = cli.chat.completions.create(
                model=actual,
                messages=[
                    {"role": "system", "content": judge_system},
                    {"role": "user", "content": judge_prompt},
                ],
                temperature=0.15,
                max_tokens=3200,
            )
            txt = _extract_llm_text(resp, strict_content=True) or _extract_llm_text(resp)
            m = re.search(r"\{[\s\S]*\}", txt)
            if m:
                parsed_v = json.loads(m.group(0))
                if isinstance(parsed_v, dict) and parsed_v.get("verdict_markdown"):
                    v_text = str(parsed_v.get("verdict_markdown") or "")
                    if not _is_spanish_text(v_text, min_words=10):
                        raise ValueError("Veredicto del jurado fuera de español")
                    crit = parsed_v.get("criteria")
                    if isinstance(crit, dict):
                        calc_pro = 0
                        calc_con = 0
                        valid_crit = True
                        for k in ("logica", "evidencia", "ataque", "defensa"):
                            pair = crit.get(k)
                            if isinstance(pair, dict):
                                vp = max(0, min(25, int(pair.get("pro") or 0)))
                                vc = max(0, min(25, int(pair.get("con") or 0)))
                                pair["pro"] = vp
                                pair["con"] = vc
                                calc_pro += vp
                                calc_con += vc
                            else:
                                valid_crit = False
                        if valid_crit and (calc_pro > 0 or calc_con > 0):
                            parsed_v["score_pro"] = calc_pro
                            parsed_v["score_con"] = calc_con
                    verdict_data = parsed_v
                    if j_cand != used_judge["id"]:
                        j_match = next((x for x in catalog if x["id"] == j_cand), None)
                        if j_match:
                            used_judge = {
                                **used_judge,
                                "id": j_cand,
                                "name": j_match["name"],
                                "provider": j_match["provider"],
                                "glyph": j_match.get("glyph", "⚖"),
                            }
                        else:
                            used_judge["id"] = j_cand
                    break
            elif txt and len(txt) > 100 and _is_spanish_text(txt, min_words=10):
                verdict_data = {"verdict_markdown": txt}
                used_judge["id"] = j_cand
                break
        except Exception:
            continue

    s_pro = max(0, min(100, int(verdict_data.get("score_pro") or 78)))
    s_con = max(0, min(100, int(verdict_data.get("score_con") or 76)))
    raw_win = str(verdict_data.get("winner") or "").strip().upper()
    if s_pro > s_con:
        raw_win = "A FAVOR"
    elif s_con > s_pro:
        raw_win = "EN CONTRA"
    elif raw_win not in ("A FAVOR", "EN CONTRA", "EMPATE TÉCNICO"):
        raw_win = "EMPATE TÉCNICO"

    verdict_md = str(
        verdict_data.get("verdict_markdown")
        or f"Tras {total_rounds} rondas de debate sobre *{clean_topic}*, el jurado declara ganador al equipo **{raw_win}** ({s_pro} vs {s_con} puntos)."
    ).strip()

    return {
        "judge": used_judge,
        "winner": raw_win,
        "score_pro": s_pro,
        "score_con": s_con,
        "criteria": verdict_data.get("criteria") or {},
        "decisive_moment": str(verdict_data.get("decisive_moment") or "").strip(),
        "best_argument_pro": str(verdict_data.get("best_argument_pro") or "").strip(),
        "best_argument_con": str(verdict_data.get("best_argument_con") or "").strip(),
        "key_points_pro": [str(x).strip() for x in (verdict_data.get("key_points_pro") or []) if str(x).strip()][:5],
        "key_points_con": [str(x).strip() for x in (verdict_data.get("key_points_con") or []) if str(x).strip()][:5],
        "clashes": [c for c in (verdict_data.get("clashes") or []) if isinstance(c, dict)][:5],
        "verdict_markdown": verdict_md,
    }


def _format_transcript_block(turns: List[Dict[str, Any]], side_filter: Optional[str] = None) -> str:
    """Formatea los turnos previos del debate como texto legible para dar contexto a los agentes."""
    out = []
    for t in turns:
        if side_filter and t["side"] != side_filter:
            continue
        bando = "A FAVOR" if t["side"] == "pro" else "EN CONTRA"
        out.append(f"[{bando} · {t['model_name']} · {t['role']} · {t['turn_kind']}]:\n{t['content']}")
    return "\n\n---\n\n".join(out) if out else "(Sin intervenciones previas)"


def _teammates_desc(team: List[Dict[str, Any]], exclude_id: str) -> str:
    return ", ".join(f"{m['name']} ({m['role']})" for m in team if m["id"] != exclude_id) or "Compañero único"


def run_debate_stream(
    topic: str,
    team_size: int = 0,
    rounds: int = 3,
    length_mode: str = "amplia",
    debate_style: str = "parlamentario",
    simple_language: bool = False,
    judge_model: Optional[str] = None,
    event_cb: Optional[Callable[[Dict[str, Any]], None]] = None,
) -> Dict[str, Any]:
    """Orquesta un debate formal en vivo con longitud amplia, lenguaje simple opcional, blindaje en español, memoria multi-turno y veredicto riguroso."""
    clean_topic = (topic or "").strip()
    if not clean_topic:
        res = {"status": "error", "message": "Plantea una cuestión o tesis para iniciar el Modo Debate."}
        if event_cb:
            event_cb({"event": "debate_error", **res})
        return res

    t0_global = time.perf_counter()
    total_rounds = 2 if int(rounds or 3) <= 2 else 3
    base_prompt, lspec, sspec = _get_debate_specs(length_mode, debate_style, simple_language=bool(simple_language))
    max_tokens_round = int(lspec["max_tokens"])
    catalog = get_models_catalog(live_refresh=False)["models"]

    if event_cb:
        event_cb({
            "event": "debate_start",
            "topic": clean_topic,
            "available_count": len(catalog),
            "rounds": total_rounds,
            "length_mode": length_mode,
            "debate_style": debate_style,
            "simple_language": bool(simple_language),
        })

    casting = _select_debate_teams(clean_topic, catalog, team_size=team_size)
    team_pro = casting["team_pro"]
    team_con = casting["team_con"]
    judge_info = casting["judge"]
    if judge_model and judge_model in {m["id"] for m in catalog} and judge_model not in {x["id"] for x in team_pro + team_con}:
        judge_info["id"] = judge_model

    if event_cb:
        event_cb({
            "event": "teams_assigned",
            "topic": clean_topic,
            "pro": team_pro,
            "con": team_con,
            "judge": judge_info,
            "strategy_note": casting["strategy_note"],
            "length_label": lspec["label"],
            "style_label": sspec["label"],
            "simple_language": bool(simple_language),
        })

    all_turns: List[Dict[str, Any]] = []
    member_histories: Dict[str, List[Dict[str, str]]] = {}

    def _get_history(member_id: str) -> List[Dict[str, str]]:
        return member_histories.setdefault(member_id, [])

    # =====================================================
    # RONDA 1: ALEGATOS INICIALES
    # =====================================================
    r1_tasks = []
    for m in team_pro:
        sys_content = _R1_PRO_TEMPLATE.format(
            base=base_prompt,
            role=m["role"],
            teammates=_teammates_desc(team_pro, m["id"]),
        )
        usr_content = (
            f"TESIS A DEFENDER A FAVOR:\n\"{clean_topic}\"\n\n"
            f"Tu rol: {m['role']}. Los oponentes del EQUIPO EN CONTRA son: "
            f"{', '.join(c['name'] + ' (' + c['role'] + ')' for c in team_con)}.\n\n"
            "Expón tu alegato de apertura completo.\n[IDIOMA OBLIGATORIO: ESPAÑOL · DESARROLLO COMPLETO SIN CORTES]"
        )
        msgs = [{"role": "system", "content": sys_content}, {"role": "user", "content": usr_content}]
        _get_history(m["id"]).extend(msgs)
        r1_tasks.append((m, msgs, "Alegato inicial"))

    for m in team_con:
        sys_content = _R1_CON_TEMPLATE.format(
            base=base_prompt,
            role=m["role"],
            teammates=_teammates_desc(team_con, m["id"]),
        )
        usr_content = (
            f"TESIS A REFUTAR EN CONTRA:\n\"{clean_topic}\"\n\n"
            f"Tu rol: {m['role']}. Los oponentes del EQUIPO A FAVOR son: "
            f"{', '.join(c['name'] + ' (' + c['role'] + ')' for c in team_pro)}.\n\n"
            "Expón tu alegato de apertura completo.\n[IDIOMA OBLIGATORIO: ESPAÑOL · DESARROLLO COMPLETO SIN CORTES]"
        )
        msgs = [{"role": "system", "content": sys_content}, {"role": "user", "content": usr_content}]
        _get_history(m["id"]).extend(msgs)
        r1_tasks.append((m, msgs, "Alegato inicial"))

    r1_results = _run_parallel_debate_round(
        1, "Ronda 1 · Argumentos de Apertura", r1_tasks, _DEBATE_BACKUP_POOL, max_tokens_round, all_turns, member_histories, event_cb
    )

    # =====================================================
    # RONDA 2: ATAQUE DIRECTO Y PREGUNTAS CRUZADAS
    # =====================================================
    opp_r1_for_pro = _format_transcript_block(r1_results, "con")
    opp_r1_for_con = _format_transcript_block(r1_results, "pro")
    own_r1_pro = _format_transcript_block(r1_results, "pro")
    own_r1_con = _format_transcript_block(r1_results, "con")

    r2_tasks = []
    for idx, m in enumerate(team_pro):
        target = team_con[idx % len(team_con)]
        sys_content = _R2_PRO_TEMPLATE.format(
            base=base_prompt,
            role=m["role"],
            target_name=target["name"],
            target_role=target["role"],
        )
        usr_content = (
            f"TESIS: \"{clean_topic}\"\n\n"
            f"=== TUS ARGUMENTOS Y LOS DE TU EQUIPO (Ronda 1) ===\n{own_r1_pro}\n\n"
            f"=== ARGUMENTOS DEL EQUIPO EN CONTRA (Ronda 1) — ATÁCALOS (foco en {target['name']}) ===\n{opp_r1_for_pro}\n\n"
            f"Lanza tu ataque directo contra {target['name']} y formula tu pregunta trampa.\n"
            "[IDIOMA OBLIGATORIO: ESPAÑOL · DESARROLLO COMPLETO SIN CORTES]"
        )
        hist = _get_history(m["id"])
        hist[0] = {"role": "system", "content": sys_content}
        hist.append({"role": "user", "content": usr_content})
        r2_tasks.append((m, list(hist), "Ataque y pregunta"))

    for idx, m in enumerate(team_con):
        target = team_pro[idx % len(team_pro)]
        sys_content = _R2_CON_TEMPLATE.format(
            base=base_prompt,
            role=m["role"],
            target_name=target["name"],
            target_role=target["role"],
        )
        usr_content = (
            f"TESIS: \"{clean_topic}\"\n\n"
            f"=== TUS ARGUMENTOS Y LOS DE TU EQUIPO (Ronda 1) ===\n{own_r1_con}\n\n"
            f"=== ARGUMENTOS DEL EQUIPO A FAVOR (Ronda 1) — ATÁCALOS (foco en {target['name']}) ===\n{opp_r1_for_con}\n\n"
            f"Lanza tu ataque directo contra {target['name']} y formula tu pregunta trampa.\n"
            "[IDIOMA OBLIGATORIO: ESPAÑOL · DESARROLLO COMPLETO SIN CORTES]"
        )
        hist = _get_history(m["id"])
        hist[0] = {"role": "system", "content": sys_content}
        hist.append({"role": "user", "content": usr_content})
        r2_tasks.append((m, list(hist), "Ataque y pregunta"))

    r2_results = _run_parallel_debate_round(
        2, "Ronda 2 · Ataques Directos y Preguntas Cruzadas", r2_tasks, _DEBATE_BACKUP_POOL, max_tokens_round, all_turns, member_histories, event_cb
    )

    # =====================================================
    # RONDA 3: DEFENSA FINAL Y CIERRE
    # =====================================================
    if total_rounds >= 3:
        attacks_against_pro = _format_transcript_block(r2_results, "con")
        attacks_against_con = _format_transcript_block(r2_results, "pro")

        r3_tasks = []
        for idx, m in enumerate(team_pro):
            target = team_con[idx % len(team_con)]
            sys_content = _R3_PRO_TEMPLATE.format(
                base=base_prompt,
                role=m["role"],
                target_name=target["name"],
                target_role=target["role"],
            )
            usr_content = (
                f"TESIS: \"{clean_topic}\"\n\n"
                f"=== ATAQUES Y PREGUNTAS RECIBIDAS DEL EQUIPO EN CONTRA (Ronda 2) ===\n{attacks_against_pro}\n\n"
                f"=== ATAQUES QUE LANZÓ TU EQUIPO (Ronda 2) ===\n{_format_transcript_block(r2_results, 'pro')}\n\n"
                f"Responde directamente a los ataques (especialmente los de {target['name']}), defiende tu tesis y cierra por completo.\n"
                "[IDIOMA OBLIGATORIO: ESPAÑOL · DESARROLLO COMPLETO SIN CORTES]"
            )
            hist = _get_history(m["id"])
            hist[0] = {"role": "system", "content": sys_content}
            hist.append({"role": "user", "content": usr_content})
            r3_tasks.append((m, list(hist), "Defensa y cierre"))

        for idx, m in enumerate(team_con):
            target = team_pro[idx % len(team_pro)]
            sys_content = _R3_CON_TEMPLATE.format(
                base=base_prompt,
                role=m["role"],
                target_name=target["name"],
                target_role=target["role"],
            )
            usr_content = (
                f"TESIS: \"{clean_topic}\"\n\n"
                f"=== ATAQUES Y PREGUNTAS RECIBIDAS DEL EQUIPO A FAVOR (Ronda 2) ===\n{attacks_against_con}\n\n"
                f"=== ATAQUES QUE LANZÓ TU EQUIPO (Ronda 2) ===\n{_format_transcript_block(r2_results, 'con')}\n\n"
                f"Responde directamente a los ataques (especialmente los de {target['name']}), refuta y cierra por completo.\n"
                "[IDIOMA OBLIGATORIO: ESPAÑOL · DESARROLLO COMPLETO SIN CORTES]"
            )
            hist = _get_history(m["id"])
            hist[0] = {"role": "system", "content": sys_content}
            hist.append({"role": "user", "content": usr_content})
            r3_tasks.append((m, list(hist), "Defensa y cierre"))

        _run_parallel_debate_round(
            3, "Ronda 3 · Defensa y Réplica Final", r3_tasks, _DEBATE_BACKUP_POOL, max_tokens_round, all_turns, member_histories, event_cb
        )

    total_elapsed_s = round(time.perf_counter() - t0_global, 1)
    verdict = _evaluate_debate_verdict(
        clean_topic=clean_topic,
        total_rounds=total_rounds,
        team_pro=team_pro,
        team_con=team_con,
        judge_info=judge_info,
        all_turns=all_turns,
        catalog=catalog,
        backup_pool=_DEBATE_BACKUP_POOL,
        style_label=sspec["label"],
        simple_language=bool(simple_language),
        event_cb=event_cb,
    )

    total_words = sum(t.get("word_count", 0) for t in all_turns)
    payload = {
        "status": "ok",
        "topic": clean_topic,
        "rounds": total_rounds,
        "length_mode": length_mode,
        "length_label": lspec["label"],
        "debate_style": debate_style,
        "style_label": sspec["label"],
        "simple_language": bool(simple_language),
        "team_pro": team_pro,
        "team_con": team_con,
        "judge": verdict["judge"],
        "strategy_note": casting["strategy_note"],
        "turns": all_turns,
        "winner": verdict["winner"],
        "score_pro": verdict["score_pro"],
        "score_con": verdict["score_con"],
        "criteria": verdict["criteria"],
        "decisive_moment": verdict["decisive_moment"],
        "best_argument_pro": verdict["best_argument_pro"],
        "best_argument_con": verdict["best_argument_con"],
        "key_points_pro": verdict["key_points_pro"],
        "key_points_con": verdict["key_points_con"],
        "clashes": verdict["clashes"],
        "verdict_markdown": verdict["verdict_markdown"],
        "total_words": total_words,
        "elapsed_s": total_elapsed_s,
    }
    if event_cb:
        event_cb({"event": "debate_complete", **payload})
    return payload


def run_debate_followup_stream(
    debate_state: Dict[str, Any],
    question: str,
    target_side: str = "both",
    event_cb: Optional[Callable[[Dict[str, Any]], None]] = None,
) -> Dict[str, Any]:
    """Ejecuta una ronda extra dirigida por el usuario como Moderador y actualiza el veredicto del debate."""
    clean_q = (question or "").strip()
    if not clean_q or not isinstance(debate_state, dict) or not debate_state.get("topic"):
        res = {"status": "error", "message": "Falta el debate previo o la pregunta del moderador."}
        if event_cb:
            event_cb({"event": "debate_error", **res})
        return res

    t0 = time.perf_counter()
    clean_topic = str(debate_state.get("topic") or "").strip()
    team_pro = list(debate_state.get("team_pro") or [])
    team_con = list(debate_state.get("team_con") or [])
    judge_info = dict(debate_state.get("judge") or {"id": "google-ai/gemini-flash-lite-latest", "name": "Evo Judge"})
    all_turns = list(debate_state.get("turns") or [])
    prev_rounds = int(debate_state.get("rounds") or 3)
    next_round = prev_rounds + 1
    length_mode = str(debate_state.get("length_mode") or "amplia")
    debate_style = str(debate_state.get("debate_style") or "parlamentario")
    simple_language = bool(debate_state.get("simple_language"))
    base_prompt, lspec, sspec = _get_debate_specs(length_mode, debate_style, simple_language=simple_language)
    max_tokens_round = int(lspec["max_tokens"])
    catalog = get_models_catalog(live_refresh=False)["models"]

    prior_block = _format_transcript_block(all_turns)
    side_choice = str(target_side or "both").strip().lower()
    targets: List[Dict[str, Any]] = []
    if side_choice in ("both", "pro"):
        targets.extend(team_pro)
    if side_choice in ("both", "con"):
        targets.extend(team_con)

    tasks: List[tuple[Dict[str, Any], List[Dict[str, str]], str]] = []
    for m in targets:
        side_up = "A FAVOR" if m["side"] == "pro" else "EN CONTRA"
        sys_p = _FOLLOWUP_TEMPLATE.format(base=base_prompt, side_upper=side_up, role=m["role"])
        usr_p = (
            f"TESIS DEL DEBATE: \"{clean_topic}\"\n\n"
            f"=== RESUMEN DE RONDAS ANTERIORES ===\n{prior_block[-6500:]}\n\n"
            f"=== INTERVENCIÓN / PREGUNTA DIRECTA DEL MODERADOR ===\n\"{clean_q}\"\n\n"
            f"Responde directamente al Moderador defendiendo el bando {side_up} sin evasiones.\n"
            "[IDIOMA OBLIGATORIO: ESPAÑOL · DESARROLLO COMPLETO SIN CORTES]"
        )
        tasks.append((m, [{"role": "system", "content": sys_p}, {"role": "user", "content": usr_p}], f"Réplica Moderador: {clean_q[:42]}"))

    r_title = f"Ronda {next_round} · Pregunta del Moderador"
    _run_parallel_debate_round(next_round, r_title, tasks, _DEBATE_BACKUP_POOL, max_tokens_round, all_turns, None, event_cb)

    verdict = _evaluate_debate_verdict(
        clean_topic=clean_topic,
        total_rounds=next_round,
        team_pro=team_pro,
        team_con=team_con,
        judge_info=judge_info,
        all_turns=all_turns,
        catalog=catalog,
        backup_pool=_DEBATE_BACKUP_POOL,
        style_label=sspec["label"],
        simple_language=simple_language,
        event_cb=event_cb,
    )

    total_words = sum(int(t.get("word_count") or len(str(t.get("content") or "").split())) for t in all_turns)
    total_elapsed_s = round(float(debate_state.get("elapsed_s") or 0.0) + (time.perf_counter() - t0), 1)
    payload = {
        **debate_state,
        "status": "ok",
        "rounds": next_round,
        "judge": verdict["judge"],
        "turns": all_turns,
        "winner": verdict["winner"],
        "score_pro": verdict["score_pro"],
        "score_con": verdict["score_con"],
        "criteria": verdict["criteria"],
        "decisive_moment": verdict["decisive_moment"],
        "best_argument_pro": verdict["best_argument_pro"],
        "best_argument_con": verdict["best_argument_con"],
        "key_points_pro": verdict["key_points_pro"],
        "key_points_con": verdict["key_points_con"],
        "clashes": verdict["clashes"],
        "verdict_markdown": verdict["verdict_markdown"],
        "total_words": total_words,
        "elapsed_s": total_elapsed_s,
    }
    if event_cb:
        event_cb({"event": "debate_complete", **payload})
    return payload
