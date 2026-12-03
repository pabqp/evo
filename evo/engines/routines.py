"""
Motor de Automatización Visual y Planificador para Evo Autopilot Studio.
Permite crear, editar, generar por IA, ejecutar paso a paso (con progreso en vivo)
y programar rutinas persistentes encadenando cualquiera de las acciones reales de Evo.
"""

import json
import re
import threading
import time
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from openai import OpenAI

from evo import config
from evo.actions.core import ACTION_ALIASES, ACTION_REGISTRY, execute_action, get_actions_prompt_summary


DATA_DIR = config.DATA_DIR
ROUTINES_FILE = config.ROUTINES_FILE

_store_lock = threading.RLock()
_scheduler_stop = threading.Event()
_scheduler_thread: Optional[threading.Thread] = None


def _default_routines() -> List[Dict[str, Any]]:
    """Rutinas iniciales listas para usar como plantillas prácticas en Autopilot."""
    return [
        {
            "id": "briefing-matutino",
            "name": "Briefing Matutino",
            "icon": "🌅",
            "description": "Hora actual, previsión del tiempo, titulares del día y tareas pendientes del instituto.",
            "speak_summary": True,
            "notify": True,
            "schedule": {"enabled": False, "time": "08:30", "days": "weekdays"},
            "steps": [
                {"id": "st-1", "action": "util_datetime_now", "args": {}, "enabled": True},
                {"id": "st-2", "action": "weather_current", "args": {"city": config.DEFAULT_CITY}, "enabled": True},
                {"id": "st-3", "action": "news_get_headlines", "args": {"topic": "general"}, "enabled": True},
                {"id": "st-4", "action": "zenith_get_pending_tasks", "args": {}, "enabled": True},
            ],
            "last_run_at": None,
            "last_status": None,
        },
        {
            "id": "sesion-estudio-zenith",
            "name": "Sesión Estudio Zenith",
            "icon": "🎓",
            "description": "Consulta exámenes próximos, tareas pendientes y ajusta el volumen a nivel de concentración.",
            "speak_summary": False,
            "notify": True,
            "schedule": {"enabled": False, "time": "17:00", "days": "all"},
            "steps": [
                {"id": "st-1", "action": "zenith_get_upcoming_exams", "args": {}, "enabled": True},
                {"id": "st-2", "action": "zenith_get_pending_tasks", "args": {}, "enabled": True},
                {"id": "st-3", "action": "todo_list_tasks", "args": {}, "enabled": True},
                {"id": "st-4", "action": "audio_set_volume", "args": {"level": 35}, "enabled": True},
            ],
            "last_run_at": None,
            "last_status": None,
        },
        {
            "id": "mantenimiento-salud-pc",
            "name": "Mantenimiento y Salud PC",
            "icon": "🧹",
            "description": "Comprueba almacenamiento, limpia archivos temporales, verifica Wi-Fi y batería.",
            "speak_summary": False,
            "notify": True,
            "schedule": {"enabled": False, "time": "21:00", "days": "all"},
            "steps": [
                {"id": "st-1", "action": "sys_disk_usage", "args": {}, "enabled": True},
                {"id": "st-2", "action": "sys_clean_temp_files", "args": {}, "enabled": True},
                {"id": "st-3", "action": "net_wifi_current_profile", "args": {}, "enabled": True},
                {"id": "st-4", "action": "sys_battery_status", "args": {}, "enabled": True},
            ],
            "last_run_at": None,
            "last_status": None,
        },
        {
            "id": "radar-hardware-red",
            "name": "Radar Hardware y Red",
            "icon": "📊",
            "description": "Auditoría rápida de GPU, uso de CPU, tiempo encendido e IP pública.",
            "speak_summary": False,
            "notify": True,
            "schedule": {"enabled": False, "time": "12:00", "days": "all"},
            "steps": [
                {"id": "st-1", "action": "hw_get_gpu_info", "args": {}, "enabled": True},
                {"id": "st-2", "action": "sys_cpu_usage", "args": {}, "enabled": True},
                {"id": "st-3", "action": "sys_uptime", "args": {}, "enabled": True},
                {"id": "st-4", "action": "net_public_ip_and_location", "args": {}, "enabled": True},
            ],
            "last_run_at": None,
            "last_status": None,
        },
    ]


def _read_store() -> Dict[str, Any]:
    """Lee el almacén persistente de rutinas e historial creando defaults si no existe."""
    with _store_lock:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        if not ROUTINES_FILE.exists():
            init_data = {
                "routines": _default_routines(),
                "history": [],
                "notifications": [],
                "last_scheduled_marks": {},
            }
            ROUTINES_FILE.write_text(json.dumps(init_data, ensure_ascii=False, indent=2), encoding="utf-8")
            return init_data
        try:
            raw = json.loads(ROUTINES_FILE.read_text(encoding="utf-8"))
            if not isinstance(raw, dict):
                raise ValueError("Invalid store format")
            raw.setdefault("routines", [])
            raw.setdefault("history", [])
            raw.setdefault("notifications", [])
            raw.setdefault("last_scheduled_marks", {})
            return raw
        except Exception:
            fallback = {
                "routines": _default_routines(),
                "history": [],
                "notifications": [],
                "last_scheduled_marks": {},
            }
            ROUTINES_FILE.write_text(json.dumps(fallback, ensure_ascii=False, indent=2), encoding="utf-8")
            return fallback


def _write_store(data: Dict[str, Any]) -> None:
    with _store_lock:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        ROUTINES_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def _slugify(name: str) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", (name or "rutina").lower()).strip("-")
    return base[:42] or f"rutina-{uuid.uuid4().hex[:6]}"


def _normalize_routine(payload: Dict[str, Any], existing_id: Optional[str] = None) -> Dict[str, Any]:
    name = str(payload.get("name") or "Nueva Rutina").strip()[:80]
    rid = str(existing_id or payload.get("id") or "").strip() or f"{_slugify(name)}-{uuid.uuid4().hex[:4]}"
    icon = str(payload.get("icon") or "⚡").strip()[:6]
    description = str(payload.get("description") or "").strip()[:240]

    raw_sched = payload.get("schedule") if isinstance(payload.get("schedule"), dict) else {}
    sched_time = str(raw_sched.get("time") or "09:00").strip()
    if not re.match(r"^\d{2}:\d{2}$", sched_time):
        sched_time = "09:00"
    days = str(raw_sched.get("days") or "all").strip()
    if days not in ("all", "weekdays", "weekends"):
        days = "all"

    clean_steps: List[Dict[str, Any]] = []
    for idx, st in enumerate(payload.get("steps") or []):
        if not isinstance(st, dict):
            continue
        act_name = str(st.get("action") or "").strip()
        if not act_name:
            continue
        low = act_name.lower()
        if act_name not in ACTION_REGISTRY:
            if low in ACTION_ALIASES:
                act_name = ACTION_ALIASES[low]
            else:
                for reg_k in ACTION_REGISTRY:
                    if reg_k.lower() == low:
                        act_name = reg_k
                        break
        raw_args = st.get("args")
        clean_args = raw_args if isinstance(raw_args, dict) else {}
        clean_steps.append({
            "id": str(st.get("id") or f"st-{idx + 1}"),
            "action": act_name,
            "args": clean_args,
            "enabled": bool(st.get("enabled", True)),
        })

    ev_trigger = str(payload.get("event_trigger") or "none").strip().lower()
    if ev_trigger not in ("none", "ram_high", "cpu_high", "battery_low"):
        ev_trigger = "none"

    return {
        "id": rid,
        "name": name,
        "icon": icon,
        "description": description,
        "speak_summary": bool(payload.get("speak_summary", False)),
        "notify": bool(payload.get("notify", True)),
        "event_trigger": ev_trigger,
        "schedule": {
            "enabled": bool(raw_sched.get("enabled", False)),
            "time": sched_time,
            "days": days,
        },
        "steps": clean_steps,
        "last_run_at": payload.get("last_run_at"),
        "last_status": payload.get("last_status"),
    }


def list_state() -> Dict[str, Any]:
    store = _read_store()
    return {
        "status": "ok",
        "routines": store.get("routines", []),
        "history": store.get("history", [])[:25],
    }


def find_routine(identifier: str) -> Optional[Dict[str, Any]]:
    needle = (identifier or "").strip().lower()
    if not needle:
        return None
    store = _read_store()
    routines = store.get("routines", [])
    for r in routines:
        if r.get("id", "").lower() == needle or r.get("name", "").lower() == needle:
            return r
    for r in routines:
        if needle in r.get("name", "").lower() or needle in r.get("id", "").lower():
            return r
    return None


def save_routine(payload: Dict[str, Any]) -> Dict[str, Any]:
    with _store_lock:
        store = _read_store()
        routines = store.get("routines", [])
        incoming_id = str(payload.get("id") or "").strip()

        existing_idx = next((i for i, r in enumerate(routines) if r.get("id") == incoming_id), -1)
        if existing_idx >= 0:
            merged = dict(routines[existing_idx])
            merged.update(payload)
            saved = _normalize_routine(merged, existing_id=incoming_id)
            routines[existing_idx] = saved
        else:
            existing_ids = {r.get("id") for r in routines}
            candidate = _normalize_routine(payload)
            while candidate["id"] in existing_ids:
                candidate["id"] = f"{_slugify(candidate['name'])}-{uuid.uuid4().hex[:4]}"
            saved = candidate
            routines.insert(0, saved)

        store["routines"] = routines
        _write_store(store)
        return {"status": "ok", "routine": saved}


def duplicate_routine(routine_id: str) -> Dict[str, Any]:
    with _store_lock:
        orig = find_routine(routine_id)
        if not orig:
            return {"status": "error", "message": f"Rutina '{routine_id}' no encontrada."}
        copy_payload = json.loads(json.dumps(orig))
        copy_payload.pop("id", None)
        copy_payload["name"] = f"{orig['name']} (Copia)"
        copy_payload["schedule"] = dict(orig.get("schedule", {}), enabled=False)
        copy_payload["last_run_at"] = None
        copy_payload["last_status"] = None
        return save_routine(copy_payload)


def delete_routine(routine_id: str) -> Dict[str, Any]:
    with _store_lock:
        store = _read_store()
        routines = store.get("routines", [])
        new_routines = [r for r in routines if r.get("id") != routine_id]
        if len(new_routines) == len(routines):
            return {"status": "error", "message": f"Rutina '{routine_id}' no encontrada."}
        store["routines"] = new_routines
        _write_store(store)
        return {"status": "ok", "message": "Rutina eliminada correctamente."}


def _build_routine_report(routine: Dict[str, Any], step_logs: List[Dict[str, Any]]) -> Dict[str, str]:
    """Construye un resumen corto para notificación y el informe Markdown completo de la rutina."""
    try:
        from evo.agent import DesktopAgent
    except Exception:
        DesktopAgent = None

    short_parts: List[str] = []
    md_sections: List[str] = []

    for st in step_logs:
        act = st["action"]
        args = st.get("args") or {}
        res = st.get("result") or {}
        if not isinstance(res, dict) or res.get("status") != "ok":
            err_m = res.get("message", "Error") if isinstance(res, dict) else "Error"
            md_sections.append(f"⚠️ **`{act}`**: {err_m}")
            continue

        # Extraer highlights breves para el texto de notificación
        if act == "weather_current":
            c = str(res.get("ciudad", args.get("city", "")) or "").strip()
            t = str(res.get("temperatura_actual_c", res.get("temperatura_c", "")) or "").strip()
            desc = str(res.get("estado", res.get("descripcion", "")) or "").strip()
            if c or t:
                short_parts.append(f"{c} {t} {desc}".strip())
        elif act == "news_get_headlines":
            cnt = len(res.get("titulares", res.get("noticias", res.get("articles", []))))
            if cnt:
                short_parts.append(f"{cnt} titulares")
        elif act == "zenith_get_pending_tasks":
            tp = res.get("total_pendientes")
            if tp is not None:
                short_parts.append(f"{tp} tareas pendientes")
        elif act == "todo_list_tasks":
            tp = res.get("total_pending")
            if tp is not None:
                short_parts.append(f"{tp} tareas personales")
        elif act == "util_datetime_now":
            hr = res.get("hora", "")
            if hr:
                short_parts.append(f"{hr}")
        elif act == "sys_cpu_usage":
            cpu = res.get("uso_cpu_total", "")
            if cpu:
                short_parts.append(f"CPU {cpu}")

        formatted = None
        if DesktopAgent is not None:
            try:
                formatted = DesktopAgent._format_action_result(act, args, res, conversation_mode=False)
            except Exception:
                formatted = None

        if formatted:
            md_sections.append(formatted)
        elif res.get("message"):
            md_sections.append(f"• **`{act}`**: {res['message']}")

    ok_steps = sum(1 for s in step_logs if s.get("status") == "ok")
    if not short_parts:
        short_parts.append(f"{ok_steps}/{len(step_logs)} pasos listos")
    summary_short = " · ".join(short_parts[:4]) + " — Haz clic para abrir el informe completo"

    header = f"## {routine.get('icon', '⚡')} {routine.get('name', 'Rutina')} — Informe Autopilot\n"
    body = "\n\n---\n\n".join(md_sections) if md_sections else "Rutina completada sin contenido adicional."
    return {
        "summary_short": summary_short[:260],
        "report_markdown": f"{header}\n{body}",
    }


def _compact_step_result(res: Any) -> Any:
    """Limita listas o cadenas gigantes para mantener routines.json ágil sin perder datos clave."""
    if not isinstance(res, dict):
        return res
    out = {}
    for k, v in res.items():
        if isinstance(v, str) and len(v) > 2500:
            out[k] = v[:2500] + "..."
        elif isinstance(v, list) and len(v) > 20:
            out[k] = v[:20]
        else:
            out[k] = v
    return out


def get_notifications(unseen_only: bool = False) -> Dict[str, Any]:
    store = _read_store()
    notifs = store.get("notifications", [])
    unseen = [n for n in notifs if not n.get("seen")]
    items = unseen if unseen_only else notifs
    return {"status": "ok", "unseen_count": len(unseen), "notifications": items[:20]}


def mark_notifications_seen(notif_id: Optional[str] = None, run_id: Optional[str] = None, mark_all: bool = False) -> Dict[str, Any]:
    with _store_lock:
        store = _read_store()
        notifs = store.get("notifications", [])
        changed = False
        for n in notifs:
            if mark_all or (notif_id and n.get("id") == notif_id) or (run_id and n.get("run_id") == run_id):
                if not n.get("seen"):
                    n["seen"] = True
                    changed = True
        if changed:
            store["notifications"] = notifs
            _write_store(store)
        unseen_cnt = sum(1 for n in notifs if not n.get("seen"))
        return {"status": "ok", "unseen_count": unseen_cnt}


def get_run_detail(run_id: str) -> Dict[str, Any]:
    store = _read_store()
    for item in store.get("history", []):
        if item.get("run_id") == run_id:
            return {"status": "ok", "run": item}
    return {"status": "error", "message": f"No se encontró la ejecución '{run_id}'."}


def execute_routine(
    identifier: str,
    trigger: str = "manual",
    event_cb: Optional[Callable[[Dict[str, Any]], None]] = None,
) -> Dict[str, Any]:
    """Ejecuta los pasos activos de una rutina en orden y guarda su registro e informe completo."""
    routine = find_routine(identifier)
    if not routine:
        return {"status": "error", "message": f"No se encontró ninguna rutina llamada '{identifier}'."}

    active_steps = [s for s in routine.get("steps", []) if s.get("enabled", True)]
    if not active_steps:
        return {"status": "error", "message": f"La rutina '{routine['name']}' no tiene pasos activos."}

    t_start = time.perf_counter()
    step_logs: List[Dict[str, Any]] = []
    ok_count = 0
    err_count = 0

    if event_cb:
        event_cb({
            "event": "routine_start",
            "routine_id": routine["id"],
            "routine_name": routine["name"],
            "total_steps": len(active_steps),
        })

    for idx, step in enumerate(active_steps):
        act_name = step["action"]
        act_args = step.get("args") or {}

        if event_cb:
            event_cb({
                "event": "step_start",
                "index": idx,
                "total_steps": len(active_steps),
                "action": act_name,
                "args": act_args,
            })

        st0 = time.perf_counter()
        if act_name not in ACTION_REGISTRY:
            res = {"status": "error", "message": f"La acción '{act_name}' no existe en el catálogo."}
        else:
            try:
                res = execute_action(act_name, **act_args)
            except Exception as exc:
                res = {"status": "error", "message": str(exc)}
        step_ms = int((time.perf_counter() - st0) * 1000)

        step_status = "ok" if isinstance(res, dict) and res.get("status") == "ok" else "error"
        if step_status == "ok":
            ok_count += 1
        else:
            err_count += 1

        entry = {
            "index": idx,
            "action": act_name,
            "args": act_args,
            "status": step_status,
            "duration_ms": step_ms,
            "result": res,
        }
        step_logs.append(entry)

        if event_cb:
            event_cb({"event": "step_done", "total_steps": len(active_steps), **entry})

    total_ms = int((time.perf_counter() - t_start) * 1000)
    overall_status = "ok" if err_count == 0 else ("partial" if ok_count > 0 else "error")
    ran_at = time.strftime("%Y-%m-%d %H:%M:%S")
    run_id = uuid.uuid4().hex[:8]
    report_info = _build_routine_report(routine, step_logs)

    with _store_lock:
        store = _read_store()
        for r in store.get("routines", []):
            if r.get("id") == routine["id"]:
                r["last_run_at"] = ran_at
                r["last_status"] = overall_status
                break

        history_entry = {
            "run_id": run_id,
            "routine_id": routine["id"],
            "routine_name": routine["name"],
            "icon": routine.get("icon", "⚡"),
            "trigger": trigger,
            "ran_at": ran_at,
            "status": overall_status,
            "ok_steps": ok_count,
            "error_steps": err_count,
            "total_ms": total_ms,
            "summary_short": report_info["summary_short"],
            "report_markdown": report_info["report_markdown"],
            "steps": [
                {
                    "action": s["action"],
                    "args": s["args"],
                    "status": s["status"],
                    "duration_ms": s["duration_ms"],
                    "result": _compact_step_result(s["result"]),
                }
                for s in step_logs
            ],
            "steps_summary": [
                {
                    "action": s["action"],
                    "status": s["status"],
                    "duration_ms": s["duration_ms"],
                    "message": (s["result"].get("message", "") if isinstance(s["result"], dict) else "")[:120],
                }
                for s in step_logs
            ],
        }
        store["history"] = [history_entry] + store.get("history", [])[:39]

        if routine.get("notify"):
            notif_entry = {
                "id": f"nt-{run_id}",
                "run_id": run_id,
                "routine_id": routine["id"],
                "routine_name": routine["name"],
                "icon": routine.get("icon", "⚡"),
                "trigger": trigger,
                "title": f"{routine.get('icon', '⚡')} {routine['name']} listo",
                "summary_short": report_info["summary_short"],
                "created_at": ran_at,
                "seen": False,
            }
            store["notifications"] = [notif_entry] + store.get("notifications", [])[:29]

        _write_store(store)

    if routine.get("notify") and "sys_notify" in ACTION_REGISTRY:
        try:
            srv_port = getattr(config, "SERVER_PORT", 8000) or 8000
            execute_action(
                "sys_notify",
                title=f"{routine.get('icon', '⚡')} {routine['name']} listo",
                message=report_info["summary_short"],
                url=f"http://127.0.0.1:{srv_port}/?autopilot_run={run_id}",
            )
        except Exception:
            pass

    payload = {
        "status": "ok" if overall_status != "error" else "error",
        "overall_status": overall_status,
        "run_id": run_id,
        "routine_id": routine["id"],
        "routine_name": routine["name"],
        "icon": routine.get("icon", "⚡"),
        "speak_summary": routine.get("speak_summary", False),
        "notify": bool(routine.get("notify", True)),
        "ok_steps": ok_count,
        "error_steps": err_count,
        "total_steps": len(active_steps),
        "total_ms": total_ms,
        "ran_at": ran_at,
        "summary_short": report_info["summary_short"],
        "report_markdown": report_info["report_markdown"],
        "steps": step_logs,
        "message": f"Rutina '{routine['name']}' completada ({ok_count}/{len(active_steps)} pasos con éxito).",
    }

    if event_cb:
        event_cb({"event": "routine_complete", **payload})

    return payload


def generate_routine_with_ai(prompt_text: str, preferred_model: Optional[str] = None) -> Dict[str, Any]:
    """Convierte una descripción en lenguaje natural en un flujo editable de pasos reales."""
    desc = (prompt_text or "").strip()
    if not desc:
        return {"status": "error", "message": "Describe primero qué quieres que haga la rutina."}

    catalog_snippet = get_actions_prompt_summary(desc)
    sys_msg = (
        "Eres el arquitecto de flujos de Evo Autopilot Studio. "
        "Dado lo que pide el usuario, diseña una rutina automatizada usando EXCLUSIVAMENTE acciones válidas del catálogo.\n"
        "Responde SOLO con un JSON válido con esta forma:\n"
        '{"name": "Nombre corto", "icon": "⚡", "description": "Descripción breve", '
        '"steps": [{"action": "nombre_accion", "args": {"param": "valor"}}]}\n\n'
        f"CATÁLOGO DISPONIBLE:\n{catalog_snippet}"
    )

    candidates = []
    if preferred_model:
        candidates.append(preferred_model)
    for m in (
        "google-ai/gemini-flash-lite-latest",
        "google-ai/gemini-3.5-flash-lite",
        "google-ai/gemini-3-flash-preview",
        "nvidia/nemotron-3-ultra-550b-a55b:free",
        "openrouter/free",
    ):
        if m not in candidates:
            candidates.append(m)

    last_err = "No se pudo conectar con los modelos de IA."
    for model_id in candidates[:5]:
        low = model_id.lower()
        try:
            if low.startswith("google-ai/") or low.startswith("gemini-"):
                client = OpenAI(
                    base_url=config.GOOGLE_AI_BASE_URL,
                    api_key=config.GOOGLE_AI_API_KEY,
                    timeout=20.0,
                    max_retries=0,
                )
                actual = model_id.replace("google-ai/", "")
            else:
                client = OpenAI(
                    base_url=config.OPENROUTER_BASE_URL,
                    api_key=config.OPENROUTER_API_KEY,
                    timeout=20.0,
                    max_retries=0,
                )
                actual = model_id

            resp = client.chat.completions.create(
                model=actual,
                messages=[
                    {"role": "system", "content": sys_msg},
                    {"role": "user", "content": desc},
                ],
                temperature=0.15,
                max_tokens=1000,
            )
            if not getattr(resp, "choices", None):
                last_err = f"Respuesta vacía del modelo ({model_id})."
                continue
            msg_obj = resp.choices[0].message
            raw = (getattr(msg_obj, "content", None) or "").strip()
            if not raw:
                extra = getattr(msg_obj, "model_extra", None) or {}
                raw = str(getattr(msg_obj, "reasoning", None) or extra.get("reasoning") or "").strip()
            raw = re.sub(r"<(?:think|thought)>[\s\S]*?</(?:think|thought)>", "", raw, flags=re.DOTALL).strip()
            match = re.search(r"\{[\s\S]*\}", raw)
            if not match:
                last_err = f"Respuesta sin JSON válido ({model_id})."
                continue
            parsed = json.loads(match.group(0))
            draft = _normalize_routine(parsed)
            draft["steps"] = [s for s in draft["steps"] if s["action"] in ACTION_REGISTRY]
            if not draft["steps"]:
                last_err = "No se pudieron mapear acciones válidas para esa descripción."
                continue
            return {"status": "ok", "routine": draft, "model": model_id}
        except Exception as e:
            last_err = str(e)
            continue

    return {"status": "error", "message": f"No se pudo generar la rutina: {last_err}"}


def _scheduler_loop() -> None:
    """Bucle ligero en segundo plano que dispara rutinas con horario programado activo."""
    while not _scheduler_stop.wait(20.0):
        try:
            now = datetime.now()
            hhmm = now.strftime("%H:%M")
            day_mark = now.strftime("%Y-%m-%d %H:%M")
            is_weekend = now.weekday() >= 5

            to_run: List[tuple] = []
            now_ts = time.time()
            # Métricas ligeras sólo si alguna rutina tiene event_trigger configurado
            sys_metrics: Optional[Dict[str, Any]] = None

            with _store_lock:
                store = _read_store()
                marks = store.setdefault("last_scheduled_marks", {})
                ev_marks = store.setdefault("last_event_marks", {})
                dirty = False
                routines_list = store.get("routines", [])
                has_ev = any((r.get("event_trigger") or "none") != "none" for r in routines_list)
                if has_ev:
                    try:
                        import psutil
                        bat = psutil.sensors_battery()
                        sys_metrics = {
                            "ram": float(psutil.virtual_memory().percent),
                            "cpu": float(psutil.cpu_percent(interval=None)),
                            "bat_pct": float(bat.percent) if bat is not None else 100.0,
                            "plugged": bool(bat.power_plugged) if bat is not None else True,
                        }
                    except Exception:
                        sys_metrics = None

                for r in routines_list:
                    rid = r["id"]
                    sched = r.get("schedule") or {}
                    if sched.get("enabled") and sched.get("time") == hhmm:
                        days_rule = sched.get("days", "all")
                        day_ok = not ((days_rule == "weekdays" and is_weekend) or (days_rule == "weekends" and not is_weekend))
                        if day_ok and marks.get(rid) != day_mark:
                            marks[rid] = day_mark
                            dirty = True
                            to_run.append((rid, "schedule"))

                    ev_trig = str(r.get("event_trigger") or "none")
                    if ev_trig != "none" and sys_metrics is not None:
                        last_ev_ts = float(ev_marks.get(rid) or 0.0)
                        if (now_ts - last_ev_ts) >= 600.0:
                            fired = False
                            if ev_trig == "ram_high" and sys_metrics["ram"] >= 85.0:
                                fired = True
                            elif ev_trig == "cpu_high" and sys_metrics["cpu"] >= 85.0:
                                fired = True
                            elif ev_trig == "battery_low" and (not sys_metrics["plugged"]) and sys_metrics["bat_pct"] <= 20.0:
                                fired = True
                            if fired:
                                ev_marks[rid] = now_ts
                                dirty = True
                                to_run.append((rid, f"event:{ev_trig}"))

                if dirty:
                    _write_store(store)

            for rid, trig in to_run:
                try:
                    execute_routine(rid, trigger=trig)
                except Exception as exc:
                    print(f"[Autopilot Scheduler] Error ejecutando {rid} ({trig}): {exc}")
        except Exception as e:
            print(f"[Autopilot Scheduler] Error en ciclo: {e}")


_scheduler_start_lock = threading.Lock()


def start_scheduler() -> None:
    global _scheduler_thread
    with _scheduler_start_lock:
        if _scheduler_thread and _scheduler_thread.is_alive():
            return
        _scheduler_stop.clear()
        _scheduler_thread = threading.Thread(target=_scheduler_loop, name="EvoAutopilotScheduler", daemon=True)
        _scheduler_thread.start()


def stop_scheduler() -> None:
    _scheduler_stop.set()
