"""Cargador y validador unificado de configuración desde `config.json`."""

import copy
import json
import os
import threading
from pathlib import Path
from typing import Any, Dict, List

BASE_DIR = Path(__file__).resolve().parent.parent
CONFIG_FILE = BASE_DIR / "config.json"

_RAW_CONFIG: Dict[str, Any] = {}
_CONFIG_LOCK = threading.RLock()

REQUIRED_CONFIG_SPECS: List[Dict[str, Any]] = [
    {
        "key": "api_providers.openrouter.api_key",
        "label": "API Key de OpenRouter",
        "section": "Proveedores IA",
        "type": "password",
        "placeholder": "sk-or-v1-...",
        "hint": "Necesaria para usar modelos gratuitos y de respaldo en OpenRouter.",
        "suggested": "",
    },
    {
        "key": "api_providers.google_ai.api_key",
        "label": "API Key de Google AI Studio",
        "section": "Proveedores IA",
        "type": "password",
        "placeholder": "AQ.... o AIza...",
        "hint": "Necesaria para Gemini Flash Lite, Vision Studio y jurado de debates.",
        "suggested": "",
    },
    {
        "key": "api_providers.zenith.access_token",
        "label": "Token de Zenith / Base44",
        "section": "Integraciones",
        "type": "password",
        "placeholder": "b44u_...",
        "hint": "Token para consultar tareas pendientes y exámenes en Focus & Zenith.",
        "suggested": "",
    },
    {
        "key": "ai_models.default_model",
        "label": "Modelo IA predeterminado",
        "section": "Inteligencia Artificial",
        "type": "select",
        "placeholder": "google-ai/gemini-3.5-flash-lite",
        "hint": "Modelo principal utilizado al iniciar conversaciones.",
        "suggested": "google-ai/gemini-3.5-flash-lite",
    },
    {
        "key": "server.port",
        "label": "Puerto del servidor web",
        "section": "Servidor Web",
        "type": "number",
        "placeholder": "8000",
        "hint": "Puerto HTTP local en el que se ejecuta la interfaz (1 - 65535).",
        "suggested": 8000,
    },
    {
        "key": "suites.default_city",
        "label": "Ciudad predeterminada",
        "section": "Suites & Briefing",
        "type": "text",
        "placeholder": "Madrid",
        "hint": "Ciudad base para meteorología y Briefing Matutino.",
        "suggested": "Madrid",
    },
]

_DEFAULT_COUNCIL_SEATS = [
    {
        "id": "gemini-analyst",
        "model": "google-ai/gemini-3.5-flash-lite",
        "label": "Gemini 3.5",
        "role": "Arquitecto Analítico",
        "icon": "◆",
        "system": "Eres el Arquitecto Analítico. Estructura tu respuesta con precisión lógica, datos claros y enfoque práctico en español (máximo 180 palabras).",
    },
    {
        "id": "gemini-strategist",
        "model": "google-ai/gemini-flash-lite-latest",
        "label": "Gemini Latest",
        "role": "Estratega Práctico",
        "icon": "◈",
        "system": "Eres el Estratega Práctico. Detecta pasos accionables, casos límite y rigor técnico o argumental en español (máximo 180 palabras).",
    },
    {
        "id": "nemotron-super",
        "model": "nvidia/nemotron-3.5-super-vl:free",
        "label": "Nemotron 3.5",
        "role": "Comunicador Didáctico",
        "icon": "◇",
        "system": "Eres el Comunicador Didáctico. Explica la cuestión con ejemplos memorables, claridad y enfoque humano en español (máximo 180 palabras).",
    },
    {
        "id": "nemotron-challenger",
        "model": "nvidia/nemotron-3-ultra-550b-a55b:free",
        "label": "Nemotron 550B",
        "role": "Abogado del Diablo",
        "icon": "△",
        "system": "Eres el Abogado del Diablo. Cuestiona supuestos obvios, plantea objeciones inteligentes y perspectivas alternativas en español (máximo 180 palabras).",
    },
]

_DEFAULT_DEBATE_LENGTH_SPECS = {
    "estandar": {
        "label": "Estándar",
        "guide": "Desarrolla 2-3 párrafos claros y bien rematados (~200-270 palabras orientativas). NUNCA cuentes palabras ni dejes frases sin terminar.",
        "max_tokens": 2400,
    },
    "amplia": {
        "label": "Amplia",
        "guide": "Desarrolla una intervención amplia, profunda y completa en 3-5 párrafos (~300-440 palabras orientativas). Tienes espacio amplio: argumenta con todo detalle, desarrolla ejemplos y concluye siempre con una frase final cerrada. NUNCA cuentes palabras.",
        "max_tokens": 3400,
    },
    "profunda": {
        "label": "Profunda",
        "guide": "Desarrolla un alegato exhaustivo de máxima profundidad en 4-6 párrafos (~460-650 palabras orientativas), cubriendo mecanismos causales, evidencia y refutación completa sin recortar ninguna idea. NUNCA cuentes palabras y concluye siempre el texto.",
        "max_tokens": 4600,
    },
}

_DEFAULT_DEBATE_STYLE_SPECS = {
    "parlamentario": {
        "label": "Parlamentario Riguroso",
        "desc": "Equilibrio entre lógica formal, casos reales verificables y contrainterrogatorio directo.",
    },
    "combate": {
        "label": "Combate Dialéctico",
        "desc": "Presión dialéctica máxima: caza implacable de falacias, contradicciones y refutación frontal sin concesiones.",
    },
    "academico": {
        "label": "Simposio Académico",
        "desc": "Rigor teórico y empírico, análisis metodológico, matices estructurales y contraste de causalidad.",
    },
    "ejecutivo": {
        "label": "Comité Ejecutivo",
        "desc": "Enfoque pragmático de decisión: viabilidad operativa, impacto económico, riesgos de ejecución y precedentes reales.",
    },
}


def _resolve_project_path(rel_or_abs: str, default_rel: str) -> Path:
    raw = str(rel_or_abs or default_rel).strip()
    p = Path(raw)
    return p if p.is_absolute() else (BASE_DIR / p)


def _mask_secret(value: str) -> str:
    s = str(value or "").strip()
    if len(s) <= 10:
        return "***" if s else ""
    return f"{s[:6]}...{s[-4:]}"


def _get_dotted(obj: Dict[str, Any], dotted_key: str) -> Any:
    cur: Any = obj
    for part in dotted_key.split("."):
        if not isinstance(cur, dict) or part not in cur:
            return None
        cur = cur[part]
    return cur


def _set_dotted(obj: Dict[str, Any], dotted_key: str, value: Any) -> None:
    parts = dotted_key.split(".")
    cur: Dict[str, Any] = obj
    for part in parts[:-1]:
        nxt = cur.get(part)
        if not isinstance(nxt, dict):
            nxt = {}
            cur[part] = nxt
        cur = nxt
    cur[parts[-1]] = value


def _build_default_config_skeleton() -> Dict[str, Any]:
    return {
        "app": {
            "title": "Evo AI — Desktop Assistant",
            "version": "2.0",
            "language": "es",
            "ui_theme": "silo-dark",
            "desktop_gui": {
                "theme": "dark",
                "window_width": 860,
                "window_height": 650,
                "accent_color": "#3B82F6",
                "bg_card": "#1E222A",
            },
        },
        "server": {
            "host": "0.0.0.0",
            "port": 8000,
            "https_port": 8443,
            "auto_open_browser": True,
            "ssl_cert_file": "web/certs/cert.pem",
            "ssl_key_file": "web/certs/key.pem",
            "templates_dir": "web/templates",
        },
        "api_providers": {
            "openrouter": {
                "api_key": "",
                "base_url": "https://openrouter.ai/api/v1",
                "timeout_sec": 20.0,
                "max_retries": 0,
            },
            "google_ai": {
                "api_key": "",
                "base_url": "https://generativelanguage.googleapis.com/v1beta/openai/",
                "timeout_sec": 20.0,
                "max_retries": 0,
            },
            "zenith": {
                "access_token": "",
                "base_url": "https://todo-21.base44.app/api",
                "cache_ttl_sec": 45.0,
                "entities": [
                    "Task", "Project", "Category", "Subject", "ScheduleSlot", "Routine",
                    "Exam", "Note", "FocusSession", "UserStats", "PlanningSpace",
                    "PlanningItem", "PlanningConnection",
                ],
            },
        },
        "ai_models": {
            "default_model": "google-ai/gemini-3.5-flash-lite",
            "openrouter_fallback_model": "openai/gpt-4o-mini",
            "discovery_cache_ttl_sec": 300.0,
            "profiles": copy.deepcopy(MODEL_PROFILES) if "MODEL_PROFILES" in globals() else [],
        },
        "paths": {
            "data_dir": "data",
            "routines_file": "data/routines.json",
            "clipboard_vault_file": "data/clipboard_vault.json",
            "focus_sessions_file": "data/focus_sessions.json",
            "notes_folder_name": "Asistente_Notas",
            "todo_file_name": "Asistente_Tareas.json",
            "screenshots_subpath": "Pictures/Screenshots",
        },
        "suites": {
            "default_city": "Madrid",
            "catalog_cache_ttl_sec": 300.0,
            "vision": {
                "timeout_sec": 25.0,
                "max_image_edge": 1600,
                "capture_max_edge": 1920,
                "jpeg_quality": 86,
                "max_tokens": 1400,
                "preferred_models": [
                    "google-ai/gemini-flash-lite-latest",
                    "google-ai/gemini-3.5-flash-lite",
                    "google-ai/gemini-3.1-flash-lite",
                    "google-ai/gemini-3-flash-preview",
                    "nvidia/nemotron-3.5-super-vl:free",
                ],
            },
            "council": {"default_seats": copy.deepcopy(_DEFAULT_COUNCIL_SEATS)},
            "debate": {
                "default_length": "amplia",
                "default_style": "parlamentario",
                "max_export_cache": 12,
                "low_priority_spanish": [
                    "google-ai/gemini-robotics-er-2-preview",
                    "liquid/lfm-3-1.7b:free",
                    "nvidia/nemotron-3-nano-omni-30b-a3b-reasoning:free",
                    "recursive/flint-v1.0:free",
                ],
                "backup_pool": [
                    "google-ai/gemini-3.5-flash-lite",
                    "google-ai/gemini-3-flash-preview",
                    "google-ai/gemini-flash-lite-latest",
                    "google-ai/gemini-3.1-flash-lite",
                    "nvidia/nemotron-3-ultra-550b-a55b:free",
                ],
                "length_specs": copy.deepcopy(_DEFAULT_DEBATE_LENGTH_SPECS),
                "style_specs": copy.deepcopy(_DEFAULT_DEBATE_STYLE_SPECS),
            },
            "music": {
                "default_visualizer": "vinyl",
                "state_poll_ms": 2200,
                "peak_poll_ms": 140,
                "thumb_cache_max": 24,
                "smtc_wait_iters": 15,
            },
        },
    }


def _read_raw_config_file() -> Dict[str, Any]:
    if not CONFIG_FILE.exists():
        return {}
    try:
        loaded = json.loads(CONFIG_FILE.read_text(encoding="utf-8-sig"))
        return loaded if isinstance(loaded, dict) else {}
    except Exception:
        return {}


def _is_missing_field_value(spec: Dict[str, Any], val: Any) -> bool:
    if val is None:
        return True
    ftype = spec.get("type", "text")
    if ftype == "number":
        try:
            num = int(val)
            return num < 1 or num > 65535
        except Exception:
            return True
    s = str(val).strip()
    if not s:
        return True
    upper = s.upper()
    if upper.startswith(("TU_", "YOUR_", "REPLACE_", "API_KEY", "PON_AQUI", "INSERT_")):
        return True
    return False


def validate_config() -> Dict[str, Any]:
    """Comprueba si `config.json` existe y contiene todos los campos esenciales."""
    with _CONFIG_LOCK:
        exists = CONFIG_FILE.exists()
        raw = _read_raw_config_file()
        missing: List[Dict[str, Any]] = []
        for spec in REQUIRED_CONFIG_SPECS:
            val = _get_dotted(raw, spec["key"]) if exists else None
            if _is_missing_field_value(spec, val):
                missing.append({
                    "key": spec["key"],
                    "label": spec["label"],
                    "section": spec["section"],
                    "type": spec["type"],
                    "placeholder": spec.get("placeholder", ""),
                    "hint": spec.get("hint", ""),
                    "suggested": spec.get("suggested", ""),
                })
        return {
            "complete": exists and len(missing) == 0,
            "config_exists": exists,
            "missing_fields": missing,
        }


def save_config_updates(updates: Dict[str, Any]) -> Dict[str, Any]:
    """Guarda automáticamente los parámetros proporcionados en `config.json` y recarga la configuración."""
    if not isinstance(updates, dict) or not updates:
        raise ValueError("No se han recibido datos de configuración para guardar.")

    spec_map = {s["key"]: s for s in REQUIRED_CONFIG_SPECS}
    with _CONFIG_LOCK:
        base = _read_raw_config_file()
        if not base:
            base = _build_default_config_skeleton()
        else:
            skel = _build_default_config_skeleton()
            for top_k, top_v in skel.items():
                if top_k not in base or not isinstance(base[top_k], dict):
                    base[top_k] = copy.deepcopy(top_v)

        for key, raw_val in updates.items():
            clean_key = str(key or "").strip()
            if not clean_key:
                continue
            spec = spec_map.get(clean_key)
            if spec and spec.get("type") == "number":
                try:
                    num = int(str(raw_val).strip())
                except Exception as exc:
                    raise ValueError(f"El campo '{spec['label']}' debe ser un número entero válido.") from exc
                if num < 1 or num > 65535:
                    raise ValueError(f"El campo '{spec['label']}' debe estar entre 1 y 65535.")
                val_to_write: Any = num
            else:
                val_to_write = str(raw_val or "").strip()
                if spec and _is_missing_field_value(spec, val_to_write):
                    raise ValueError(f"El campo obligatorio '{spec['label']}' no puede estar vacío.")
            _set_dotted(base, clean_key, val_to_write)

        tmp_file = CONFIG_FILE.with_suffix(".json.tmp")
        tmp_file.write_text(json.dumps(base, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        tmp_file.replace(CONFIG_FILE)
        reload_config()
        return validate_config()


def reload_config() -> Dict[str, Any]:
    """Recarga `config.json` y actualiza las constantes globales exportadas del módulo."""
    global _RAW_CONFIG
    global OPENROUTER_API_KEY, OPENROUTER_BASE_URL, GOOGLE_AI_API_KEY, GOOGLE_AI_BASE_URL
    global LLM_TIMEOUT_SEC, LLM_MAX_RETRIES
    global ZENITH_TOKEN, ZENITH_BASE_URL, ZENITH_CACHE_TTL, ZENITH_ENTITIES
    global DEFAULT_MODEL, OPENROUTER_FALLBACK_MODEL, MODEL_DISCOVERY_CACHE_TTL
    global MODEL_PROFILES, AVAILABLE_MODELS
    global HOME_DIR, DESKTOP_DIR, DOWNLOADS_DIR, DOCUMENTS_DIR, PICTURES_DIR, SCREENSHOTS_DIR
    global DATA_DIR, ROUTINES_FILE, VAULT_FILE, FOCUS_FILE, NOTES_DIR, TODO_FILE
    global SSL_CERT_FILE, SSL_KEY_FILE, TEMPLATES_DIR
    global APP_TITLE, APP_VERSION, DEFAULT_LANGUAGE, UI_THEME
    global WINDOW_WIDTH, WINDOW_HEIGHT, THEME, ACCENT_COLOR, BG_CARD
    global SERVER_HOST, SERVER_PORT, HTTPS_PORT, AUTO_OPEN_BROWSER
    global DEFAULT_CITY, CATALOG_CACHE_TTL
    global VISION_CONFIG, COUNCIL_DEFAULT_SEATS
    global DEBATE_DEFAULT_LENGTH, DEBATE_DEFAULT_STYLE, DEBATE_EXPORT_CACHE_MAX
    global DEBATE_LOW_PRIORITY_SPANISH, DEBATE_BACKUP_POOL, DEBATE_LENGTH_SPECS, DEBATE_STYLE_SPECS
    global MUSIC_CONFIG

    with _CONFIG_LOCK:
        data = _read_raw_config_file()
    _RAW_CONFIG = data

    app_cfg = data.get("app") or {}
    gui_cfg = app_cfg.get("desktop_gui") or {}
    srv_cfg = data.get("server") or {}
    prov_cfg = data.get("api_providers") or {}
    or_cfg = prov_cfg.get("openrouter") or {}
    gai_cfg = prov_cfg.get("google_ai") or {}
    zen_cfg = prov_cfg.get("zenith") or {}
    models_cfg = data.get("ai_models") or {}
    paths_cfg = data.get("paths") or {}
    suites_cfg = data.get("suites") or {}

    OPENROUTER_API_KEY = (
        os.environ.get("OPENROUTER_API_KEY")
        or str(or_cfg.get("api_key") or "").strip()
    )
    OPENROUTER_BASE_URL = str(or_cfg.get("base_url") or "https://openrouter.ai/api/v1").strip()

    GOOGLE_AI_API_KEY = (
        os.environ.get("GOOGLE_AI_API_KEY")
        or str(gai_cfg.get("api_key") or "").strip()
    )
    GOOGLE_AI_BASE_URL = str(
        gai_cfg.get("base_url") or "https://generativelanguage.googleapis.com/v1beta/openai/"
    ).strip()

    LLM_TIMEOUT_SEC = float(gai_cfg.get("timeout_sec") or or_cfg.get("timeout_sec") or 20.0)
    LLM_MAX_RETRIES = int(gai_cfg.get("max_retries") or or_cfg.get("max_retries") or 0)

    ZENITH_TOKEN = (
        os.environ.get("ZENITH_TOKEN")
        or str(zen_cfg.get("access_token") or "").strip()
    )
    ZENITH_BASE_URL = str(zen_cfg.get("base_url") or "https://todo-21.base44.app/api").strip()
    ZENITH_CACHE_TTL = float(zen_cfg.get("cache_ttl_sec") or 45.0)
    ZENITH_ENTITIES = list(zen_cfg.get("entities") or [
        "Task", "Project", "Category", "Subject", "ScheduleSlot", "Routine",
        "Exam", "Note", "FocusSession", "UserStats", "PlanningSpace",
        "PlanningItem", "PlanningConnection",
    ])

    DEFAULT_MODEL = str(models_cfg.get("default_model") or "google-ai/gemini-3.5-flash-lite").strip()
    OPENROUTER_FALLBACK_MODEL = str(models_cfg.get("openrouter_fallback_model") or "openai/gpt-4o-mini").strip()
    MODEL_DISCOVERY_CACHE_TTL = float(models_cfg.get("discovery_cache_ttl_sec") or 300.0)

    MODEL_PROFILES = [dict(p) for p in (models_cfg.get("profiles") or []) if isinstance(p, dict) and p.get("id")]
    if not MODEL_PROFILES:
        MODEL_PROFILES = [{
            "id": DEFAULT_MODEL,
            "name": "Gemini 3.5 Flash Lite",
            "provider": "Google AI",
            "glyph": "◆",
            "role_hint": "Modelo principal",
            "strengths": "Respuestas ágiles y ejecución precisa",
        }]
    AVAILABLE_MODELS = [m["id"] for m in MODEL_PROFILES]

    HOME_DIR = Path.home()
    DESKTOP_DIR = HOME_DIR / "Desktop"
    DOWNLOADS_DIR = HOME_DIR / "Downloads"
    DOCUMENTS_DIR = HOME_DIR / "Documents"
    PICTURES_DIR = HOME_DIR / "Pictures"

    ss_rel = str(paths_cfg.get("screenshots_subpath") or "Pictures/Screenshots").replace("\\", "/")
    SCREENSHOTS_DIR = Path(ss_rel) if Path(ss_rel).is_absolute() else (HOME_DIR / ss_rel)
    SCREENSHOTS_DIR.mkdir(parents=True, exist_ok=True)

    DATA_DIR = _resolve_project_path(paths_cfg.get("data_dir", "data"), "data")
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    ROUTINES_FILE = _resolve_project_path(paths_cfg.get("routines_file", "data/routines.json"), "data/routines.json")
    VAULT_FILE = _resolve_project_path(paths_cfg.get("clipboard_vault_file", "data/clipboard_vault.json"), "data/clipboard_vault.json")
    FOCUS_FILE = _resolve_project_path(paths_cfg.get("focus_sessions_file", "data/focus_sessions.json"), "data/focus_sessions.json")
    NOTES_DIR = DOCUMENTS_DIR / str(paths_cfg.get("notes_folder_name") or "Asistente_Notas")
    TODO_FILE = DOCUMENTS_DIR / str(paths_cfg.get("todo_file_name") or "Asistente_Tareas.json")

    SSL_CERT_FILE = _resolve_project_path(srv_cfg.get("ssl_cert_file", "web/certs/cert.pem"), "web/certs/cert.pem")
    SSL_KEY_FILE = _resolve_project_path(srv_cfg.get("ssl_key_file", "web/certs/key.pem"), "web/certs/key.pem")
    TEMPLATES_DIR = _resolve_project_path(srv_cfg.get("templates_dir", "web/templates"), "web/templates")

    APP_TITLE = str(app_cfg.get("title") or "Evo AI — Desktop Assistant")
    APP_VERSION = str(app_cfg.get("version") or "2.0")
    DEFAULT_LANGUAGE = str(app_cfg.get("language") or "es")
    UI_THEME = str(app_cfg.get("ui_theme") or "silo-dark")

    WINDOW_WIDTH = int(gui_cfg.get("window_width") or 860)
    WINDOW_HEIGHT = int(gui_cfg.get("window_height") or 650)
    THEME = str(gui_cfg.get("theme") or "dark")
    ACCENT_COLOR = str(gui_cfg.get("accent_color") or "#3B82F6")
    BG_CARD = str(gui_cfg.get("bg_card") or "#1E222A")

    SERVER_HOST = str(srv_cfg.get("host") or "0.0.0.0")
    SERVER_PORT = int(os.environ.get("EVO_SERVER_PORT") or srv_cfg.get("port") or 8000)
    HTTPS_PORT = int(srv_cfg.get("https_port") or 8443)
    AUTO_OPEN_BROWSER = bool(srv_cfg.get("auto_open_browser", True))

    DEFAULT_CITY = str(suites_cfg.get("default_city") or "Madrid")
    CATALOG_CACHE_TTL = float(suites_cfg.get("catalog_cache_ttl_sec") or 300.0)

    VISION_CONFIG = dict(suites_cfg.get("vision") or {})
    COUNCIL_DEFAULT_SEATS = [dict(s) for s in ((suites_cfg.get("council") or {}).get("default_seats") or _DEFAULT_COUNCIL_SEATS)]

    debate_cfg = suites_cfg.get("debate") or {}
    DEBATE_DEFAULT_LENGTH = str(debate_cfg.get("default_length") or "amplia")
    DEBATE_DEFAULT_STYLE = str(debate_cfg.get("default_style") or "parlamentario")
    DEBATE_EXPORT_CACHE_MAX = int(debate_cfg.get("max_export_cache") or 12)
    DEBATE_LOW_PRIORITY_SPANISH = set(debate_cfg.get("low_priority_spanish") or [])
    DEBATE_BACKUP_POOL = list(debate_cfg.get("backup_pool") or ["google-ai/gemini-3.5-flash-lite"])
    DEBATE_LENGTH_SPECS = copy.deepcopy(debate_cfg.get("length_specs") or _DEFAULT_DEBATE_LENGTH_SPECS)
    DEBATE_STYLE_SPECS = copy.deepcopy(debate_cfg.get("style_specs") or _DEFAULT_DEBATE_STYLE_SPECS)

    MUSIC_CONFIG = dict(suites_cfg.get("music") or {})
    return _RAW_CONFIG


def get_public_config() -> Dict[str, Any]:
    """Devuelve la configuración completa desde `config.json` con las claves API enmascaradas."""
    snapshot = copy.deepcopy(_RAW_CONFIG)
    prov = snapshot.get("api_providers")
    if isinstance(prov, dict):
        if isinstance(prov.get("openrouter"), dict):
            prov["openrouter"]["api_key"] = _mask_secret(OPENROUTER_API_KEY)
        if isinstance(prov.get("google_ai"), dict):
            prov["google_ai"]["api_key"] = _mask_secret(GOOGLE_AI_API_KEY)
        if isinstance(prov.get("zenith"), dict):
            prov["zenith"]["access_token"] = _mask_secret(ZENITH_TOKEN)
    snapshot["config_file"] = str(CONFIG_FILE)
    return snapshot


reload_config()
