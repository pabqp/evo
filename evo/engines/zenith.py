"""
Script de integración y consulta con la API de Zenith / Base44 (Gestor de Tareas y Estudios del Instituto).
Permite:
1. Obtener ÚNICAMENTE las tareas pendientes (con asignatura, fecha límite, prioridad y descripción).
2. Ver estadísticas y datos generales (total tareas, completadas, pendientes, materias, próximos exámenes).
3. Consultar datos específicos de cualquier entidad (Exámenes, Asignaturas, Notas, Pomodoro, etc.).
4. Exportar todos los datos a JSON.
"""

import os
import sys
import json
import time
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, date
import requests
import urllib3

_ZENITH_CACHE = {}
_CACHE_TTL = 45.0

# Desactivar advertencias de SSL en Windows si no hay certificados locales instalados
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

from pathlib import Path
_ROOT_DIR = Path(__file__).resolve().parent.parent.parent
if str(_ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(_ROOT_DIR))

from evo import config

_CACHE_TTL = config.ZENITH_CACHE_TTL
ACCESS_TOKEN = config.ZENITH_TOKEN
BASE_URL = config.ZENITH_BASE_URL
ENTITIES = list(config.ZENITH_ENTITIES)

HEADERS = {
    "Authorization": f"Bearer {ACCESS_TOKEN}",
    "Content-Type": "application/json",
}


def _request_get(url, params=None, timeout=30):
    """Realiza una petición GET segura con soporte para entornos sin certificados SSL raíz."""
    try:
        return requests.get(url, headers=HEADERS, params=params, timeout=timeout)
    except requests.exceptions.SSLError:
        return requests.get(url, headers=HEADERS, params=params, timeout=timeout, verify=False)


def list_records(entity, limit=1000, use_cache=True):
    """Descarga registros de una entidad, con caché breve opcional para respuestas rápidas."""
    now_ts = time.time()
    cache_key = f"{entity}:{limit}"
    if use_cache and cache_key in _ZENITH_CACHE:
        ts, cached_val = _ZENITH_CACHE[cache_key]
        if (now_ts - ts) < _CACHE_TTL:
            return cached_val

    all_rows = []
    skip = 0
    while True:
        params = {"limit": limit, "skip": skip, "sort_by": "-created_date"}
        resp = _request_get(f"{BASE_URL}/entities/{entity}", params=params, timeout=15)
        resp.raise_for_status()
        batch = resp.json()
        if not batch or not isinstance(batch, list):
            break
        all_rows.extend(batch)
        if len(batch) < limit:
            break
        skip += limit
    _ZENITH_CACHE[cache_key] = (time.time(), all_rows)
    return all_rows


def invalidate_zenith_cache():
    _ZENITH_CACHE.clear()


def get_subjects_map():
    """Devuelve un diccionario {id: nombre_asignatura} para mapear IDs a nombres legibles."""
    try:
        subjects = list_records("Subject", limit=100)
        return {s["id"]: s.get("name", "General") for s in subjects if isinstance(s, dict) and "id" in s}
    except Exception:
        return {}


# ───────────────────────────────────────────────────────────────
# 1. FUNCIÓN: OBTENER SOLO TAREAS PENDIENTES
# ───────────────────────────────────────────────────────────────
def get_pending_tasks(print_output=True):
    """
    Obtiene ÚNICAMENTE las tareas que están pendientes de realización.
    Filtra automáticamente las tareas completadas ('done'), archivadas o en la papelera.
    
    Devuelve:
        list[dict]: Lista de tareas pendientes formateadas con asignatura, prioridad y fecha.
    """
    with ThreadPoolExecutor(max_workers=2) as pool:
        f_subj = pool.submit(get_subjects_map)
        f_tasks = pool.submit(list_records, "Task", 500)
        subj_map = f_subj.result()
        all_tasks = f_tasks.result()

    # Filtrar estrictamente tareas pendientes:
    # 1. status != 'done' y status en ('todo', 'in_progress')
    # 2. No archivadas
    # 3. No en papelera (trashed)
    pending_tasks = [
        t for t in all_tasks
        if isinstance(t, dict)
        and t.get("status") in ("todo", "in_progress")
        and not t.get("archived", False)
        and not t.get("trashed", False)
    ]

    # Ordenar por fecha límite (próximas primero) y prioridad
    prio_rank = {"urgent": 0, "high": 1, "medium": 2, "low": 3, "none": 4}
    pending_tasks.sort(key=lambda t: (
        t.get("due_date") or "9999-99-99",
        prio_rank.get(t.get("priority", "medium"), 2),
        t.get("due_time") or "23:59"
    ))

    formatted_list = []
    for t in pending_tasks:
        s_id = t.get("subject_id")
        subj_name = subj_map.get(s_id, "General") if s_id else "General"
        
        status_raw = t.get("status", "todo")
        status_label = "🟡 En progreso" if status_raw == "in_progress" else "⚪ Por hacer"
        
        prio_raw = t.get("priority", "medium")
        prio_icons = {"urgent": "🔴 Urgente", "high": "🟠 Alta", "medium": "🔵 Normal", "low": "🟢 Baja"}
        prio_label = prio_icons.get(prio_raw, prio_raw)

        due_date = t.get("due_date") or "Sin fecha límite"
        due_time = t.get("due_time")
        fecha_completa = f"{due_date} a las {due_time}" if due_time and due_date != "Sin fecha límite" else due_date

        item = {
            "id": t.get("id"),
            "titulo": t.get("title", "Sin título"),
            "asignatura": subj_name,
            "estado": status_label,
            "prioridad": prio_label,
            "fecha_limite": fecha_completa,
            "descripcion": (t.get("description") or "").strip()
        }
        formatted_list.append(item)

    if print_output:
        print("=" * 70)
        print(f"📋 TAREAS PENDIENTES DEL INSTITUTO ({len(formatted_list)} pendientes)")
        print("=" * 70)
        if not formatted_list:
            print(" ¡Enhorabuena! No tienes ninguna tarea pendiente.")
        else:
            for i, task in enumerate(formatted_list, 1):
                print(f"\n{i}. 📌 {task['titulo']}")
                print(f"   • Asignatura:   {task['asignatura']}")
                print(f"   • Estado:       {task['estado']}")
                print(f"   • Prioridad:    {task['prioridad']}")
                print(f"   • Fecha límite: ⏰ {task['fecha_limite']}")
                if task["descripcion"]:
                    print(f"   • Notas:        {task['descripcion']}")
        print("=" * 70 + "\n")

    return formatted_list


# ───────────────────────────────────────────────────────────────
# 2. FUNCIÓN: DATOS GENERALES Y ESTADÍSTICAS
# ───────────────────────────────────────────────────────────────
def get_general_stats(print_output=True):
    """
    Proporciona un resumen global y estadísticas de estudio del usuario:
    - Total de tareas, completadas, porcentaje de éxito y pendientes.
    - Total de asignaturas y materias.
    - Próximos exámenes programados.
    - Notas y apuntes registrados.
    """
    with ThreadPoolExecutor(max_workers=5) as pool:
        f_t = pool.submit(list_records, "Task", 500)
        f_e = pool.submit(list_records, "Exam", 100)
        f_s = pool.submit(list_records, "Subject", 100)
        f_n = pool.submit(list_records, "Note", 100)
        f_f = pool.submit(list_records, "FocusSession", 100)
        tasks = f_t.result()
        exams = f_e.result()
        subjects = f_s.result()
        notes = f_n.result()
        focus = f_f.result()

    total_tasks = len(tasks)
    done_tasks = [t for t in tasks if t.get("status") == "done"]
    pending_tasks = [
        t for t in tasks
        if t.get("status") in ("todo", "in_progress")
        and not t.get("archived", False)
        and not t.get("trashed", False)
    ]
    pct = round((len(done_tasks) / total_tasks * 100), 1) if total_tasks > 0 else 0.0

    subj_map = {s["id"]: s.get("name", "General") for s in subjects if isinstance(s, dict) and "id" in s}

    # Próximos exámenes (desde hoy en adelante)
    today_str = datetime.now().strftime("%Y-%m-%d")
    upcoming_exams = [
        e for e in exams
        if isinstance(e, dict) and (e.get("exam_date") or "") >= today_str
    ]
    upcoming_exams.sort(key=lambda e: e.get("exam_date") or "")

    stats = {
        "resumen_tareas": {
            "total": total_tasks,
            "completadas": len(done_tasks),
            "pendientes": len(pending_tasks),
            "tasa_cumplimiento": f"{pct}%"
        },
        "total_asignaturas": len(subjects),
        "total_examenes_registrados": len(exams),
        "examenes_proximos": [
            {
                "titulo": e.get("title"),
                "fecha": e.get("exam_date"),
                "asignatura": subj_map.get(e.get("subject_id"), "General"),
                "aula": e.get("room") or "No asignada"
            }
            for e in upcoming_exams
        ],
        "total_notas": len(notes),
        "sesiones_estudio_focus": len(focus)
    }

    if print_output:
        print("=" * 70)
        print("📊 RESUMEN GENERAL Y ESTADÍSTICAS DE ESTUDIO")
        print("=" * 70)
        print(f"• Tareas Totales:        {stats['resumen_tareas']['total']}")
        print(f"• Tareas Completadas:    {stats['resumen_tareas']['completadas']} ({stats['resumen_tareas']['tasa_cumplimiento']})")
        print(f"• Tareas Pendientes:     {stats['resumen_tareas']['pendientes']}")
        print(f"• Asignaturas activas:   {stats['total_asignaturas']}")
        print(f"• Notas guardadas:       {stats['total_notas']}")
        print(f"• Sesiones de enfoque:   {stats['sesiones_estudio_focus']}")
        
        print("\n📅 PRÓXIMOS EXÁMENES:")
        if not stats["examenes_proximos"]:
            print("  (No hay exámenes próximos registrados a partir de hoy)")
        else:
            for ex in stats["examenes_proximos"]:
                print(f"  • [{ex['fecha']}] 📝 {ex['titulo']} ({ex['asignatura']}) - Aula: {ex['aula']}")
        print("=" * 70 + "\n")

    return stats


# ───────────────────────────────────────────────────────────────
# 3. FUNCIÓN: CONSULTA DE DATOS ESPECÍFICOS
# ───────────────────────────────────────────────────────────────
def get_specific_data(entity="Exam", filter_key=None, filter_val=None, print_output=True):
    """
    Consulta datos específicos de cualquier entidad de la API (Exam, Subject, Note, FocusSession, etc.)
    con opción de filtrado.
    
    Ejemplos:
      get_specific_data("Exam") -> Lista todos los exámenes
      get_specific_data("Subject") -> Lista asignaturas con sus profesores
      get_specific_data("Note") -> Lista notas y apuntes
    """
    records = list_records(entity, limit=200)
    subj_map = get_subjects_map()

    if filter_key and filter_val is not None:
        records = [r for r in records if str(r.get(filter_key, "")).lower() == str(filter_val).lower()]

    if print_output:
        print("=" * 70)
        print(f"🔍 DATOS ESPECÍFICOS: ENTIDAD '{entity.upper()}' ({len(records)} registros)")
        print("=" * 70)
        
        if entity == "Exam":
            records_sorted = sorted(records, key=lambda x: x.get("exam_date") or "")
            for e in records_sorted:
                s_name = subj_map.get(e.get("subject_id"), "General")
                print(f"• [{e.get('exam_date', 'Sin fecha')}] {e.get('title')} | Materia: {s_name} | Aula: {e.get('room', 'N/A')}")
        elif entity == "Subject":
            for s in records:
                print(f"• {s.get('name')} | Profesor: {s.get('teacher', 'No indicado')} | Color: {s.get('color', '')}")
        elif entity == "Note":
            for n in records:
                s_name = subj_map.get(n.get("subject_id"), "General")
                print(f"• 📝 {n.get('title')} ({s_name}): {n.get('content', '')[:80]}")
        else:
            for r in records[:15]:
                print(f"• ID: {r.get('id')} | {json.dumps(r, ensure_ascii=False)[:100]}...")
        print("=" * 70 + "\n")

    return records


# ───────────────────────────────────────────────────────────────
# 4. FUNCIÓN ORIGINAL: EXPORTACIÓN COMPLETA
# ───────────────────────────────────────────────────────────────
def export_all():
    """Descarga y exporta todas las entidades a un archivo JSON."""
    data = {}
    print("Descargando todas las entidades...\n")
    for entity in ENTITIES:
        try:
            rows = list_records(entity)
            data[entity] = rows
            print(f"  {entity:20} {len(rows)} registros")
        except requests.HTTPError as e:
            status = e.response.status_code if e.response is not None else "?"
            print(f"  {entity:20} ERROR {status}")
            data[entity] = {"error": str(e)}
        except Exception as ex:
            print(f"  {entity:20} ERROR {ex}")
            data[entity] = {"error": str(ex)}

    out_path = "zenith_data.json"
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

    total = sum(len(v) for v in data.values() if isinstance(v, list))
    print(f"\nTotal: {total} registros guardados en {out_path}")
    return data


def main():
    parser = argparse.ArgumentParser(description="Gestor de tareas y datos de estudio de la API del instituto.")
    parser.add_argument("--pending", action="store_true", help="Muestra SOLO las tareas pendientes.")
    parser.add_argument("--stats", action="store_true", help="Muestra el resumen general y estadísticas de estudio.")
    parser.add_argument("--exams", action="store_true", help="Muestra los exámenes registrados.")
    parser.add_argument("--subjects", action="store_true", help="Muestra las asignaturas y profesores.")
    parser.add_argument("--export", action="store_true", help="Exporta todos los datos a zenith_data.json.")
    parser.add_argument("--entity", type=str, help="Consulta una entidad específica (ej: Note, FocusSession, Exam).")

    args = parser.parse_args()

    if args.pending:
        get_pending_tasks()
    elif args.stats:
        get_general_stats()
    elif args.exams:
        get_specific_data("Exam")
    elif args.subjects:
        get_specific_data("Subject")
    elif args.export:
        export_all()
    elif args.entity:
        get_specific_data(args.entity)
    else:
        # Por defecto muestra tareas pendientes y resumen de estadísticas
        get_pending_tasks()
        get_general_stats()


if __name__ == "__main__":
    main()
