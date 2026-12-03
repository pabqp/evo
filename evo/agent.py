"""
Agente inteligente que interpreta lenguaje natural y orquesta las +100 acciones usando OpenRouter.
Incluye Fast Local Intent Matching (0ms, 0 tokens) para acciones comunes del sistema,
catálogo dinámico ultra compacto (<400 tokens) para evitar límites de tokens de OpenRouter,
y fallback automático a modelos gratuitos.
"""

import json
import re
import time
from typing import List, Dict, Any, Callable, Optional
from openai import OpenAI

from evo import config
from evo.actions import core as actions
from evo.actions.core import ACTION_REGISTRY, execute_action, get_actions_prompt_summary, ACTION_ALIASES

SYSTEM_PROMPT_TEMPLATE = """Eres Evo, el Asistente de Escritorio AI local para Windows.
Tienes control total sobre el ordenador del usuario y un catálogo de herramientas del sistema.

OBJETIVO:
Interpretar lo que pide el usuario y responder SIEMPRE con un único objeto JSON con esta estructura:
{{
  "thought": "Breve explicación de la acción",
  "actions": [
    {{"name": "nombre_accion", "args": {{"parametro": "valor"}}}}
  ],
  "reply": "Mensaje amable y claro para el usuario"
}}

REGLAS:
1. Si la petición no requiere ejecutar nada en el ordenador, deja "actions": [].
2. REGLA PRINCIPAL - ANÁLISIS COMPLETO DEL MENSAJE (MULTI-COMANDO):
   - DEBES analizar el mensaje del usuario ENTERO de principio a fin. NUNCA te limites a la primera orden ignorando el resto.
   - Si el mensaje contiene MÁS DE UNA petición, orden o pregunta (ejemplos:
     1) "Qué noticias hay hoy? Hazme un resumen, y luego dime las tareas que tengo pendientes."
        -> DEBES incluir en "actions" AMBAS acciones en orden:
           [{{"name": "news_get_headlines", "args": {{"topic": "general"}}}}, {{"name": "zenith_get_pending_tasks", "args": {{}}}}]
     2) "abre discord, espera 2 segundos y abre whatsapp"
        -> DEBES incluir:
           [{{"name": "app_launch", "args": {{"app_name_or_path": "discord"}}}}, {{"name": "system_wait_seconds", "args": {{"seconds": 2}}}}, {{"name": "app_launch", "args": {{"app_name_or_path": "whatsapp"}}}}]
     3) "dime qué tiempo hace en Madrid y qué noticias hay de tecnología"
        -> DEBES incluir:
           [{{"name": "weather_current", "args": {{"city": "Madrid"}}}}, {{"name": "news_get_headlines", "args": {{"topic": "tecnologia"}}}}]
     4) "haz una captura de pantalla y luego pon un temporizador de 5 minutos"
        -> DEBES incluir:
           [{{"name": "screen_take_screenshot", "args": {{}}}}, {{"name": "time_set_timer", "args": {{"seconds": 300, "message": "Temporizador finalizado"}}}}]
   - NUNCA respondas con una sola acción cuando el mensaje contenga varias solicitudes.
   - NUNCA pongas una frase compuesta como valor en `app_name_or_path`. Extrae estrictamente el nombre limpio de la app (ej: "discord", jamás "discord, espera 2 segundos").
   - En tu respuesta ("reply") anuncia que vas a realizar todas las acciones solicitadas o presenta los datos solicitados.

3. ACCIONES HABITUALES:
   - Para abrir apps y carpetas (WhatsApp, Discord, Spotify, Calculadora, Descargas, Documentos, Fotos, etc.): usa `app_launch` con {{"app_name_or_path": "..."}}.
   - Para cerrar apps: usa `app_close` con {{"app_name": "..."}}.
   - Para ver notas guardadas: usa `notes_list_all` con {{}}.
   - Para crear una nota rápida: usa `notes_create_quick_note` con {{"title": "...", "content": "..."}}.
   - Para buscar notas: usa `notes_search_notes` con {{"query": "..."}}.
   - Para ver tareas pendientes: usa `todo_list_tasks` con {{}} (o `zenith_get_pending_tasks` si son tareas del instituto).
   - Para añadir una tarea: usa `todo_add_task` con {{"task": "..."}}.
   - Para completar una tarea: usa `todo_complete_task` con {{"task_id": N}}.
   - Para ver el calendario del mes: usa `time_calendar_month` con {{}}.
   - Para ver días festivos: usa `calendar_holidays` con {{"country_code": "ES"}}.
   - Para ver procesos activos en ejecución: usa `sys_process_list` con {{}}.
   - Para ver o leer el portapapeles: usa `clipboard_get_text` con {{}}.
   - Para ver aplicaciones instaladas: usa `app_list_installed` con {{}}.
   - Para ver ventanas abiertas: usa `win_list_open_windows` con {{}}.
   - Para buscar en el navegador web: usa `net_web_search` con {{"query": "..."}}.
   - Para abrir URLs o webs: usa `net_open_url` con {{"url": "..."}}.
   - Para escribir con el teclado: usa `keyboard_type_text` con {{"text": "..."}}.
   - Para esperar entre acciones: usa `system_wait_seconds` con {{"seconds": N}}.
   - Para siguiente canción / pista (Spotify, YouTube, Windows): usa `media_next_track`.
   - Para canción anterior / pista anterior: usa `media_prev_track`.
   - Para pausar o reanudar música (Spotify, YouTube, música): usa `media_play_pause`.
   - Para subir o bajar volumen: usa `audio_volume_up` ({{"step": 10}}) o `audio_volume_down` ({{"step": 10}}).
   - Para ajustar volumen exacto: usa `audio_set_volume` con {{"level": N}} (0-100).
   - Para silenciar o reactivar sonido: usa `audio_mute_toggle`.
   - Para noticias: usa `news_get_headlines` con {{"topic": "tecnologia"|"general"}}.
   - Para temporizadores: usa `time_set_timer` con {{"seconds": N, "message": "..."}}.
   - Para tareas pendientes del instituto: usa SIEMPRE `zenith_get_pending_tasks` (devuelve SOLO las tareas pendientes, no las completadas).
   - Para resumen o datos generales del instituto: usa `zenith_get_general_stats`.
   - Para próximos exámenes: usa `zenith_get_upcoming_exams`.
   - Para el tiempo actual: usa `weather_current` con {{"city": "..."}}.
   - Para la previsión meteorológica, pronóstico del tiempo, o el tiempo de mañana o próximos días: usa `weather_forecast` con {{"city": "...", "days": 2}}. NUNCA uses net_web_search para el tiempo o previsión meteorológica.
   - Para la ISS: usa `astro_iss_tracker`.
   - Para capturas de pantalla: usa `screen_take_screenshot`.
   - Para minimizar ventanas y mostrar escritorio: usa `win_minimize_all`.
   - Para conectar móvil: usa `remote_mobile_qr`.
   - REGLA ESTRICTA: NUNCA uses `app_launch` para "ver notas", "mis notas", "ver tareas", "mis tareas", "ver procesos", "ver calendario" o "ver portapapeles". Usa SIEMPRE sus herramientas dedicadas.

4. INSTRUCCIONES COMPLEJAS / MULTI-ACCIÓN:
   Si el usuario pide varias cosas en un solo mensaje (ej: "abre discord, espera 2 segundos y abre whatsapp", o "abre chrome y busca noticias", o "cierra discord y abre whatsapp"):
   - Incluye TODAS las acciones en orden en la lista "actions".
   - NUNCA uses la frase completa como nombre en `app_launch`. Extrae solo el nombre limpio de la app.
   - Para pausas o esperas intermedias usa `system_wait_seconds` con {{"seconds": N}}.
   - Ejemplo para "abre discord, espera 2 segundos y abre whatsapp":
     {{
       "thought": "Abrir Discord, esperar 2 segundos y abrir WhatsApp",
       "actions": [
         {{"name": "app_launch", "args": {{"app_name_or_path": "discord"}}}},
         {{"name": "system_wait_seconds", "args": {{"seconds": 2}}}},
         {{"name": "app_launch", "args": {{"app_name_or_path": "whatsapp"}}}}
       ],
       "reply": "He abierto Discord, esperado 2 segundos y abierto WhatsApp."
     }}

HERRAMIENTAS DISPONIBLES:
{actions_catalog}
"""


class DesktopAgent:
    def __init__(self, api_key: Optional[str] = None, model: Optional[str] = None):
        self.model = model or config.DEFAULT_MODEL
        self.conversation_history: List[Dict[str, str]] = []
        self._init_system_prompt()
        self._init_client_for_model(self.model, custom_api_key=api_key)

    def _init_client_for_model(self, model_name: str, custom_api_key: Optional[str] = None):
        """Inicializa el cliente de API adecuado (Google AI Studio o OpenRouter) según el modelo seleccionado."""
        m_lower = model_name.lower()
        if m_lower.startswith("google-ai/") or m_lower.startswith("gemini-"):
            self.active_provider = "google_ai"
            self.actual_model = model_name.replace("google-ai/", "")
            self.api_key = custom_api_key or config.GOOGLE_AI_API_KEY
            self.client = OpenAI(
                base_url=config.GOOGLE_AI_BASE_URL,
                api_key=self.api_key or "unconfigured",
                timeout=config.LLM_TIMEOUT_SEC,
                max_retries=config.LLM_MAX_RETRIES
            )
        else:
            self.active_provider = "openrouter"
            self.actual_model = model_name
            self.api_key = custom_api_key or config.OPENROUTER_API_KEY
            self.client = OpenAI(
                base_url=config.OPENROUTER_BASE_URL,
                api_key=self.api_key or "unconfigured",
                timeout=config.LLM_TIMEOUT_SEC,
                max_retries=config.LLM_MAX_RETRIES
            )

    def _init_system_prompt(self):
        catalog = get_actions_prompt_summary()
        self.system_prompt = SYSTEM_PROMPT_TEMPLATE.format(
            total_actions=len(ACTION_REGISTRY),
            actions_catalog=catalog
        )

    def set_model(self, model_name: str, api_key: Optional[str] = None):
        self.model = model_name
        self._init_client_for_model(model_name, custom_api_key=api_key)

    def clear_history(self):
        self.conversation_history = []

    @staticmethod
    def has_multiple_intents(text: str) -> bool:
        """
        Determina con certeza si el mensaje del usuario contiene más de una intención,
        acción o consulta para evitar que un patrón simple intercepte y descarte el resto.
        """
        t = (text or "").strip()
        if not t:
            return False

        # Evitar partir nombres de rutinas que contengan 'y' (ej: "Mantenimiento y Salud PC")
        if re.match(r'^(?:ejecuta|ejecutar|corre|correr|inicia|iniciar|lanza|lanzar|activa|activar)\s+(?:la\s+)?rutina\s+.+$', t, re.IGNORECASE):
            return False
        
        # 1. Conectores secuenciales o aditivos explícitos
        if re.search(r'\b(?:y\s+luego|luego|y\s+despu[eé]s|despu[eé]s|a\s+continuaci[oó]n|adem[aá]s|tambi[eé]n)\b', t, re.IGNORECASE):
            return True

        # 2. Conjunción 'y' seguida de verbos de acción o preguntas
        action_verbs = (
            r'abre|abrir|inicia|iniciar|lanza|lanzar|ejecuta|ejecutar|cierra|cerrar|termina|terminar|'
            r'mata|matar|espera|esperar|pausa|pausar|reanuda|reanudar|escribe|escribir|teclea|teclear|'
            r'busca|buscar|haz|hacer|dime|decir|muestra|mostrar|consulta|consultar|mira|mirar|'
            r'captura|capturar|pon|poner|ajusta|ajustar|sube|subir|baja|bajar|silencia|silenciar|'
            r'cambia|cambiar|salta|saltar|qu[eé]\s+noticias|qu[eé]\s+tareas|cu[aá]ndo|c[oó]mo|d[oó]nde|recu[eé]rdame'
        )
        if re.search(rf'\s+y\s+(?=(?:{action_verbs})\b)', t, re.IGNORECASE):
            return True

        # 3. Puntuación (coma, punto, interrogación, punto y coma) seguida de acción o pregunta
        if re.search(rf'[\,\;\.\?]\s*(?:y\s+)?(?:{action_verbs})\b', t, re.IGNORECASE):
            return True

        # 4. Múltiples oraciones con signos de interrogación o exclamación
        clauses = [c.strip() for c in re.split(r'[\?\!\;]', t) if len(c.strip()) >= 4]
        if len(clauses) >= 2:
            return True

        return False

    def resolve_single_subcommand(self, sub: str) -> Optional[Dict[str, Any]]:
        s = re.sub(r'^[¿¡\s]+|[.?!\s]+$', '', (sub or '').strip())
        if not s:
            return None
        low = s.lower()

        # 1. Espera / Pausa: "espera 2 segundos", "espera 3 seg", "pausa de 5 segundos"
        m_wait = re.search(r'(?:espera|pausa|esperar)(?:\s+de)?\s+(\d+)\s*(?:seg|segundos?|s|min|minutos?|m)\b', s, re.IGNORECASE)
        if m_wait:
            num = int(m_wait.group(1))
            unit = m_wait.group(0).lower()
            secs = num * 60 if 'min' in unit or unit.endswith('m') else num
            return {"name": "system_wait_seconds", "args": {"seconds": secs}, "desc": f"esperado {secs} segundos"}

        # 2. Escribir texto con teclado: "escribe hola mundo", "teclea algo"
        m_type = re.search(r'(?:(?:utiliza\s+mi\s+teclado\s+para\s+)?(?:escribe|escribir|teclea|teclear))(?:\s+la\s+palabra|\s+el\s+texto)?\s+[\"\'\s]?(.+?)[\"\'\s]?$', s, re.IGNORECASE)
        if m_type:
            txt = m_type.group(1).strip()
            return {"name": "keyboard_type_text", "args": {"text": txt}, "desc": f"escrito '{txt}' con tu teclado"}

        # 2.5. Notas rápidas (evaluar ANTES de búsqueda web genérica)
        if re.search(r'\b(?:(?:ver|mostrar|listar|leer|ens[eé]ñame|dime|abre|abrir)(?:\s+todas?)?\s+(?:las\s+|mis\s+)?notas|mis\s+notas|notas\s+guardadas|lista\s+de\s+notas)\b', low) and not any(w in low for w in ["bloc de notas", "notepad"]):
            return {"name": "notes_list_all", "args": {}, "desc": "consultado tus notas guardadas"}

        m_crear_nota = re.search(r'(?:crear?|a[ñn]adir?|nueva|guardar?)\s+nota\s+[\"\'\s]?([^:\"]+?)[\"\'\s]?(?:\s*:\s*(.+))?$', s, re.IGNORECASE)
        if m_crear_nota and not any(w in low for w in ["bloc de notas", "notepad"]):
            tit = m_crear_nota.group(1).strip()
            cont = (m_crear_nota.group(2) or tit).strip()
            return {"name": "notes_create_quick_note", "args": {"title": tit, "content": cont}, "desc": f"creado la nota '{tit}'"}

        m_buscar_nota = re.search(r'(?:busca(?:r)?\s+(?:en\s+)?(?:las\s+|mis\s+)?notas?|buscar?\s+la\s+nota)\s+(?:de\s+|sobre\s+)?[\"\'\s]?(.+?)[\"\'\s]?$', s, re.IGNORECASE)
        if m_buscar_nota:
            nq = m_buscar_nota.group(1).strip()
            return {"name": "notes_search_notes", "args": {"query": nq}, "desc": f"buscado notas sobre '{nq}'"}

        # 3. Búsqueda web: "busca inteligencia artificial", "busca en google X"
        m_search = re.search(r'(?:(?:haz\s+una\s+)?busca(?:r|da)?)(?:\s+en\s+google|\s+en\s+el\s+navegador|\s+en\s+internet|\s+en\s+la\s+web)?\s+(?:de|sobre)?\s*(.+)$', s, re.IGNORECASE)
        if m_search:
            q = m_search.group(1).strip()
            explicit_web = bool(re.search(r'\b(?:en\s+google|en\s+el\s+navegador|en\s+internet|en\s+la\s+web)\b', low))
            local_target = bool(re.search(r'\b(?:notas?|archivos?|carpetas?|duplicados?|pesados?|recientes?|procesos?|wikipedia|youtube|winget|paquetes?)\b', q.lower()))
            if explicit_web or not local_target:
                return {"name": "net_web_search", "args": {"query": q}, "desc": f"buscado '{q}' en Google"}

        # 4. Cerrar app: "cierra discord", "cerrar spotify"
        m_close = re.search(r'(?:cierra|cerrar|termina|terminar|mata|matar)\s+(?:(?:la|el)\s+)?(?:aplicaci[oó]n|app|programa)?(?:\s+(?:de|del))?\s*(.+)$', s, re.IGNORECASE)
        if m_close:
            app_name = m_close.group(1).strip()
            return {"name": "app_close", "args": {"app_name": app_name}, "desc": f"cerrado {app_name}"}

        # 5. Noticias
        if re.search(r'\b(?:noticias|titulares)\b', low):
            is_tech = bool(re.search(r'\b(?:tecno|tecnolog[ií]a|tech|ciencia|ia|inteligencia\s+artificial)\b', low))
            topic = "tecnologia" if is_tech else "general"
            return {"name": "news_get_headlines", "args": {"topic": topic}, "desc": f"obtenido las noticias de {topic}"}

        # 5.2. Carpetas del sistema (Descargas, Documentos, Fotos, Papelera)
        if re.search(r'\b(?:(?:abre|abrir|ver|mostrar)\s+(?:la\s+)?carpeta\s+(?:de\s+)?descargas|abrir?\s+descargas|ver\s+descargas|mis\s+descargas)\b', low):
            return {"name": "app_launch", "args": {"app_name_or_path": "Descargas"}, "desc": "abierto tu carpeta de Descargas"}
        if re.search(r'\b(?:(?:abre|abrir|ver|mostrar)\s+(?:la\s+)?carpeta\s+(?:de\s+)?documentos|abrir?\s+documentos|ver\s+documentos|mis\s+documentos)\b', low):
            return {"name": "app_launch", "args": {"app_name_or_path": "Documentos"}, "desc": "abierto tu carpeta de Documentos"}
        if re.search(r'\b(?:(?:abre|abrir|ver|mostrar)\s+(?:la\s+)?carpeta\s+(?:de\s+)?(?:im[aá]genes|fotos)|abrir?\s+(?:im[aá]genes|fotos)|ver\s+(?:im[aá]genes|fotos)|mis\s+(?:im[aá]genes|fotos))\b', low):
            return {"name": "app_launch", "args": {"app_name_or_path": "Imágenes"}, "desc": "abierto tu carpeta de Imágenes"}
        if re.search(r'\b(?:(?:abre|abrir|ver|mostrar)\s+(?:la\s+)?papelera(?:\s+de\s+reciclaje)?)\b', low):
            return {"name": "app_launch", "args": {"app_name_or_path": "Papelera de reciclaje"}, "desc": "abierto la Papelera de reciclaje"}
        if re.search(r'\b(?:vaciar?|limpiar?)\s+(?:la\s+)?papelera(?:\s+de\s+reciclaje)?\b', low):
            return {"name": "sys_empty_recycle_bin", "args": {}, "desc": "vaciado la Papelera de reciclaje"}

        # 5.3. Calendario y Festivos
        if re.search(r'\b(?:(?:ver|mostrar)\s+(?:el\s+)?calendario|calendario\s+(?:de\s+este\s+mes|actual)|qu[eé]\s+mes\s+estamos)\b', low):
            return {"name": "time_calendar_month", "args": {}, "desc": "consultado el calendario del mes"}
        if re.search(r'\b(?:festivos|d[ií]as\s+festivos|pr[oó]ximos\s+festivos|cu[aá]ndo\s+es\s+festivo)\b', low):
            return {"name": "calendar_holidays", "args": {"country_code": "ES"}, "desc": "consultado los días festivos"}

        # 5.4. Procesos del sistema
        if re.search(r'\b(?:(?:ver|mostrar|listar)\s+(?:los\s+)?procesos(?:\s+activos)?|procesos\s+activos|qu[eé]\s+procesos\s+(?:hay|est[aá]n\s+corriendo))\b', low):
            return {"name": "sys_process_list", "args": {}, "desc": "consultado los procesos en ejecución"}

        # 5.5. Portapapeles
        if re.search(r'\b(?:(?:ver|mostrar|leer)\s+(?:el\s+)?portapapeles|qu[eé]\s+hay\s+en\s+el\s+portapapeles|contenido\s+del\s+portapapeles)\b', low):
            return {"name": "clipboard_get_text", "args": {}, "desc": "leído el portapapeles"}
        if re.search(r'\b(?:limpia|limpiar|vaciar?)\s+(?:el\s+)?portapapeles\b', low):
            return {"name": "clipboard_clear", "args": {}, "desc": "limpiado el portapapeles"}

        # 5.6. Aplicaciones instaladas y Ventanas
        if re.search(r'\b(?:(?:ver|mostrar|listar)\s+(?:las\s+)?(?:aplicaciones|apps|programas)(?:\s+instalad[oa]s)?|programas\s+instalados|aplicaciones\s+instaladas)\b', low):
            return {"name": "app_list_installed", "args": {}, "desc": "consultado las aplicaciones instaladas"}
        if re.search(r'\b(?:(?:ver|mostrar|listar)\s+(?:las\s+)?ventanas(?:\s+abiertas)?|ventanas\s+abiertas|qu[eé]\s+ventanas\s+(?:tengo|hay)\s+abiertas)\b', low):
            return {"name": "win_list_open_windows", "args": {}, "desc": "consultado las ventanas abiertas"}

        # 6. Tareas (Zenith para instituto, o To-Do personal)
        if re.search(r'\b(?:tareas?\s+del\s+instituto|deberes|instituto)\b', low):
            return {"name": "zenith_get_pending_tasks", "args": {}, "desc": "consultado tus tareas pendientes del instituto"}
        if re.search(r'\b(?:tareas?\b.*?\bpendientes?|mis\s+tareas|qu[eé]\s+tareas?|ver\s+tareas?|lista\s+de\s+tareas)\b', low):
            return {"name": "todo_list_tasks", "args": {}, "desc": "consultado tus tareas"}
        m_add_task = re.search(r'(?:a[ñn]adir?|crear?|nueva)\s+tarea\s+[\"\'\s]?(.+?)[\"\'\s]?$', s, re.IGNORECASE)
        if m_add_task:
            tk = m_add_task.group(1).strip()
            return {"name": "todo_add_task", "args": {"task": tk}, "desc": f"añadido la tarea '{tk}'"}

        # 7. Próximos exámenes (Zenith)
        if re.search(r'\b(?:ex[aá]menes|mis\s+ex[aá]menes|pr[oó]ximos?\s+ex[aá]menes|cu[aá]ndo\s+son\s+(?:los\s+|mis\s+)?ex[aá]menes)\b', low):
            return {"name": "zenith_get_upcoming_exams", "args": {}, "desc": "consultado tus próximos exámenes"}

        # 8. Estadísticas / Resumen del Instituto
        if re.search(r'\b(?:resumen\s+(?:de\s+)?(?:mis\s+)?estudios?|estad[ií]sticas?\s+(?:del\s+instituto|de\s+estudio)|datos\s+generales)\b', low):
            return {"name": "zenith_get_general_stats", "args": {}, "desc": "consultado tus estadísticas generales del instituto"}

        # 9. Temporizador
        m_timer = re.search(r'(?:pon|inicia|cuenta)(?:\s+un)?\s+temporizador(?:\s+de)?\s+(\d+)\s*(seg|segundos?|min|minutos?|m|s)?\b', low)
        if m_timer:
            num = int(m_timer.group(1))
            unit = m_timer.group(2) or "segundos"
            secs = num * 60 if "min" in unit or unit == "m" else num
            return {"name": "time_set_timer", "args": {"seconds": secs, "message": f"¡Temporizador de {secs} segundos finalizado!"}, "desc": f"iniciado un temporizador de {secs} segundos"}

        # 10. Captura de pantalla
        if re.search(r'\b(?:captura|screenshot|capturar)\s*(?:de\s+pantalla|\s+la\s+pantalla)?\b', low):
            return {"name": "screen_take_screenshot", "args": {}, "desc": "realizado una captura de pantalla"}

        # 10.1. Control Multimedia: Siguiente Canción (Spotify, YouTube, etc.)
        if re.search(r'\b(?:(?:pasar?|pasa|cambia|cambiar|saltar?|salta|pon|poner)(?:\s+a|\s+de)?\s+(?:la\s+)?(?:siguiente|otra)\s+(?:canci[oó]n|pista|tema)|siguiente\s+(?:canci[oó]n|pista|tema)|next\s+track|next\s+song|skip\s+song)\b', low):
            return {"name": "media_next_track", "args": {}, "desc": "pasado a la siguiente canción"}

        # 10.2. Control Multimedia: Canción Anterior
        if re.search(r'\b(?:(?:volver|vuelve|pon|poner)(?:\s+a)?\s+(?:la\s+)?(?:anterior|previa)\s+(?:canci[oó]n|pista|tema)|anterior\s+(?:canci[oó]n|pista|tema)|canci[oó]n\s+anterior|prev\s+track|previous\s+song)\b', low):
            return {"name": "media_prev_track", "args": {}, "desc": "vuelto a la canción anterior"}

        # 10.3. Control Multimedia: Play / Pausa / Reanudar
        if re.search(r'\b(?:(?:pausa|pausar|para|parar|det[eé]n|detener|reanuda|reanudar|reproduce|reproducir|pon|poner|play|pause)(?:\s+(?:la\s+)?(?:m[uú]sica|canci[oó]n|reproducci[oó]n|audio|spotify|youtube))|pausa\s+spotify|reanuda\s+spotify|reproduce\s+spotify)\b', low):
            return {"name": "media_play_pause", "args": {}, "desc": "alternado la reproducción/pausa de música"}

        # 10.4. Audio: Silenciar / Mute
        if re.search(r'\b(?:silencia|silenciar|mute|mutear|quita|quitar|reactiva|reactivar)(?:\s+el)?\s+(?:sonido|audio|volumen|altavoces|pc|ordenador)\b', low):
            return {"name": "audio_mute_toggle", "args": {}, "desc": "alternado el silencio del audio"}

        # 10.5. Audio: Subir o bajar volumen sin porcentaje
        if re.search(r'\b(?:sube|subir|aumenta|aumentar|m[aá]s)\s+(?:el\s+)?(?:volumen|sonido|audio)\b', low):
            return {"name": "audio_volume_up", "args": {"step": 10}, "desc": "subido el volumen"}
        if re.search(r'\b(?:baja|bajar|reduce|reducir|menos)\s+(?:el\s+)?(?:volumen|sonido|audio)\b', low):
            return {"name": "audio_volume_down", "args": {"step": 10}, "desc": "bajado el volumen"}

        # 11. El Tiempo / Clima / Previsión Meteorológica
        m_w = re.search(r'\b(?:qu[eé]\s+tiempo\s+hace|el\s+clima|el\s+tiempo|temperatura|previsi[oó]n(?:\s+meteorol[oó]gica)?|pron[oó]stico)(?:\s+(?:de\s+mañana|para\s+mañana|de\s+hoy))?(?:\s+(?:en|de|para))?\s*([a-zA-ZáéíóúÁÉÍÓÚñÑ\s\(\)]+)?', low)
        if m_w and not any(w in low for w in ["temporizador", "tiempo restante", "cuanto tiempo"]):
            raw_c = (m_w.group(1) or "").strip()
            city = re.sub(r'^(?:hoy|actualmente|ahora|de\s+mañana|para\s+mañana)\s*', '', raw_c, flags=re.IGNORECASE).strip()
            city = re.sub(r'\s*\([^)]*\)', '', city).strip()
            city = re.sub(r'^(?:de|en|para)\s+', '', city, flags=re.IGNORECASE).strip() or "Madrid"
            if re.search(r'\b(?:mañana|previsi[oó]n|pron[oó]stic[oa]?|pr[oó]ximos?\s+d[ií]as|d[ií]as|semana)\b', low):
                return {"name": "weather_forecast", "args": {"city": city, "days": 2}, "desc": f"consultado la previsión meteorológica para {city}"}
            return {"name": "weather_current", "args": {"city": city}, "desc": f"consultado el tiempo en {city}"}

        # 11.5. Fecha y hora actual
        if re.search(r'\b(?:qu[eé]\s+hora\s+es|dime\s+la\s+hora|hora\s+actual|qu[eé]\s+d[ií]a\s+es(?:\s+hoy)?|fecha\s+(?:de\s+)?hoy)\b', low):
            return {"name": "util_datetime_now", "args": {}, "desc": "consultado la fecha y hora actual"}

        # 12. Estación Espacial Internacional (ISS)
        if re.search(r'\b(?:d[oó]nde\s+est[aá]\s+(?:la\s+)?(?:iss|estaci[oó]n\s+espacial)|posici[oó]n\s+de\s+(?:la\s+)?(?:iss|estaci[oó]n\s+espacial)|rastrea(?:r)?\s+(?:la\s+)?iss)\b', low) or ('iss' in low and any(w in low for w in ['donde', 'dónde', 'posicion', 'posición'])):
            return {"name": "astro_iss_tracker", "args": {}, "desc": "rastreado la posición de la Estación Espacial Internacional"}

        # 13. Abrir app
        m_open = re.search(r'(?:abre|abrir|inicia|iniciar|lanza|lanzar|ejecuta|ejecutar)\s+(?:(?:la|el|los|las|un|una)\s+)?(?:aplicaci[oó]n|app|programa)?(?:\s+(?:de|del))?\s*(.+)$', s, re.IGNORECASE)
        if m_open:
            raw_app = m_open.group(1).strip()
            from evo.engines.catalog import get_catalog
            match = get_catalog().find_best_app(raw_app)
            if match:
                resolved = match[0]["name"]
                return {"name": "app_launch", "args": {"app_name_or_path": resolved}, "desc": f"abierto {resolved}"}
            if re.search(r'(?:^[a-zA-Z]:[\\/]|^\\\\|^%[^%]+%|\.(?:exe|lnk|bat|cmd|msc|msi)$|^ms-[a-z0-9\-]+:)', raw_app, re.IGNORECASE):
                return {"name": "app_launch", "args": {"app_name_or_path": raw_app}, "desc": f"abierto {raw_app}"}

        # 14. Minimizar todo
        if re.search(r'minimiza(?:r)?\s+(?:todas?\s+las?\s+ventanas?|todo)', s, re.IGNORECASE):
            return {"name": "win_minimize_all", "args": {}, "desc": "minimizado todas las ventanas"}

        # 15. Volumen con porcentaje
        m_vol = re.search(r'(?:pon|ajusta|sube|baja)(?:\s+el)?\s+volumen\s+(?:al|a)?\s*(\d+)\s*%', s, re.IGNORECASE)
        if m_vol:
            vol = int(m_vol.group(1))
            return {"name": "audio_set_volume", "args": {"level": vol}, "desc": f"ajustado el volumen al {vol}%"}

        # 16. Nombre de app suelto (ej. "luego whatsapp")
        from evo.engines.catalog import get_catalog
        match = get_catalog().find_best_app(s)
        if match and match[1] >= 0.7:
            resolved = match[0]["name"]
            return {"name": "app_launch", "args": {"app_name_or_path": resolved}, "desc": f"abierto {resolved}"}

        return None

    def resolve_compound_command(self, text: str) -> Optional[Dict[str, Any]]:
        """
        Interpreta órdenes complejas encadenadas con 0ms de latencia:
        Ej: 'abre discord, espera 2 segundos y abre whatsapp'
        Ej: 'Qué noticias hay hoy? Hazme un resumen, y luego dime las tareas que tengo pendientes.'
        """
        t = (text or "").strip()
        if not t:
            return None

        # 1. Normalizar conectores de encadenamiento
        normalized = re.sub(r'[\,]\s*(?:luego|despu[eé]s|y\s+luego|y\s+despu[eé]s|a\s+continuaci[oó]n|y)\s+', ' | ', t, flags=re.IGNORECASE)
        normalized = re.sub(r'\s+(?:luego|despu[eé]s|y\s+luego|y\s+despu[eé]s|a\s+continuaci[oó]n)\s+', ' | ', normalized, flags=re.IGNORECASE)
        normalized = re.sub(r'[\,]\s+(?=(?:abre|inicia|ejecuta|lanza|espera|pausa|escribe|teclea|busca|cierra|minimiza|pon|ajusta|dime|haz|qu[eé]|cu[aá]ndo|d[oó]nde)\b)', ' | ', normalized, flags=re.IGNORECASE)
        normalized = re.sub(r'\s+y\s+(?=(?:abre|inicia|ejecuta|lanza|espera|pausa|escribe|teclea|busca|cierra|minimiza|pon|ajusta|dime|haz|qu[eé]\s+noticias|qu[eé]\s+tareas|cu[aá]ndo|d[oó]nde)\b)', ' | ', normalized, flags=re.IGNORECASE)
        normalized = re.sub(r'[\?\!\;]\s*(?=(?:luego|despu[eé]s|y|abre|inicia|ejecuta|lanza|cierra|espera|escribe|busca|dime|haz|qu[eé]|cu[aá]ndo|d[oó]nde)\b)', ' | ', normalized, flags=re.IGNORECASE)

        raw_parts = [p.strip().rstrip('.') for p in normalized.split('|') if p.strip().rstrip('.')]
        if len(raw_parts) <= 1:
            return None

        # Unificar modificadores subordinados (ej. "Hazme un resumen", "resúmelo") con la cláusula anterior
        parts = []
        modifier_pattern = r'^(?:(?:hazme\s+)?un\s+resumen|res[uú]melo|en\s+resumen|por\s+favor|gracias|brevemente|en\s+detalle)$'
        for p in raw_parts:
            if parts and re.match(modifier_pattern, p.strip(), re.IGNORECASE):
                parts[-1] = parts[-1] + " " + p.strip()
            else:
                parts.append(p)

        if len(parts) <= 1:
            return None

        actions = []
        descriptions = []
        for p in parts:
            act = self.resolve_single_subcommand(p)
            if not act:
                return None  # Si algún subcomando no es 100% claro, delegar obligatoriamente al LLM
            actions.append({"name": act["name"], "args": act["args"]})
            descriptions.append(act["desc"])

        if len(descriptions) == 1:
            reply = f"He {descriptions[0]}."
        else:
            reply = "He " + ", he ".join(descriptions[:-1]) + " y he " + descriptions[-1] + "."

        return {
            "thought": f"Ejecución de orden compleja encadenada ({len(actions)} acciones)",
            "actions": actions,
            "reply": reply
        }

    def try_match_fast_intent(self, user_text: str) -> Optional[Dict[str, Any]]:
        """
        Interpreta órdenes comunes de forma determinista y directa (0ms, 0 tokens consumidos).
        Garantiza que la apertura de aplicaciones, búsquedas web, teclado, temporizadores,
        noticias y comandos esenciales funcionen al 100% de forma instantánea.
        """
        t = (user_text or "").strip()
        if not t:
            return None

        # 0. Guardia estricta de intenciones complejas / múltiples comandos:
        # Si el usuario pide varias cosas en un solo mensaje, intentar resolver la cadena completa.
        # Si no puede resolverse con certeza determinista al 100%, DELEGAR AL LLM para que analice
        # el mensaje entero. NUNCA permitir que un patrón simple intercepte y descarte el resto.
        is_multi = self.has_multiple_intents(t)
        if is_multi:
            compound_res = self.resolve_compound_command(t)
            if compound_res:
                return compound_res
            return None

        t = re.sub(r'^[¿¡\s]+|[.?!\s]+$', '', t)
        if not t:
            return None
        low = t.lower()

        # 1. Encadenamiento: Abre X espera Y seg y escribe Z
        m = re.search(
            r'(?:abre|inicia|ejecuta)\s+([a-zA-Z0-9_\-áéíóúñ\s]+?)\s+(?:y\s+)?espera\s+(\d+)\s*(?:seg|segundos?)\s+(?:y\s+)?(?:utiliza\s+mi\s+teclado\s+para\s+escribir|escribe)(?:\s+la\s+palabra|\s+el\s+texto)?\s+[\"\'\s]?(.+?)[\"\'\s]?$',
            t,
            re.IGNORECASE
        )
        if m:
            app_raw = m.group(1).strip()
            sec = int(m.group(2).strip())
            txt = m.group(3).strip()
            from evo.engines.catalog import get_catalog
            match = get_catalog().find_best_app(app_raw)
            resolved_app = match[0]["name"] if match else app_raw
            return {
                "thought": f"Ejecución directa encadenada: abrir {resolved_app}, pausar y escribir con teclado",
                "actions": [
                    {"name": "app_launch", "args": {"app_name_or_path": resolved_app}},
                    {"name": "system_wait_seconds", "args": {"seconds": sec}},
                    {"name": "keyboard_type_text", "args": {"text": txt}}
                ],
                "reply": f"He abierto {resolved_app}, he esperado {sec} segundos y he escrito '{txt}' con tu teclado."
            }

        # 1.5. Ejecución directa de acción del catálogo ("Ejecuta hw_get_gpu_info")
        m_direct_act = re.match(r'^(?:ejecuta|lanza|corre|run)\s+([a-z][a-z0-9_]{2,})$', t, re.IGNORECASE)
        if m_direct_act:
            cand = m_direct_act.group(1).strip().lower()
            resolved_act = cand if cand in ACTION_REGISTRY else ACTION_ALIASES.get(cand)
            if resolved_act and resolved_act in ACTION_REGISTRY:
                meta = ACTION_REGISTRY[resolved_act]
                if not meta.get("parameters"):
                    return {
                        "thought": f"Ejecución directa de acción del catálogo: {resolved_act}",
                        "actions": [{"name": resolved_act, "args": {}}],
                        "reply": f"Ejecutando `{resolved_act}`..."
                    }
                # Si la acción requiere parámetros, delegar al LLM en lugar de abrir una app ficticia
                return None

        # 1.6. Modos Especiales: Evo Vision Studio y Autopilot Studio (Rutinas)
        if re.match(r'^(?:abre|abrir|inicia|iniciar|muestra|mostrar)\s+(?:el\s+)?(?:modo\s+|estudio\s+(?:de\s+)?)?(?:visi[oó]n|vision\s+studio|ojos)$', low):
            return {
                "thought": "Apertura directa de Evo Vision Studio",
                "actions": [],
                "ui_command": {"open": "vision_studio", "auto_capture": False},
                "reply": "👁️ Abriendo **Evo Vision Studio**. Puedes capturar tu pantalla con 1 clic, recortar una zona o subir una imagen para analizarla."
            }

        if re.search(r'\b(?:analiza(?:r)?|mira(?:r)?|examina(?:r)?|lee(?:r)?|escanea(?:r)?|qu[eé]\s+(?:hay|ves|pone|aparece)\s+en)\s+(?:mi\s+|la\s+)?pantalla\b', low):
            v_mode = "ocr" if re.search(r'\b(?:lee(?:r)?|texto|ocr|transcribe)\b', low) else "explain"
            return {
                "thought": "Captura y análisis inmediato de pantalla en Evo Vision Studio",
                "actions": [],
                "ui_command": {"open": "vision_studio", "auto_capture": True, "mode": v_mode},
                "reply": "👁️ Abriendo **Evo Vision Studio** y capturando tu pantalla para analizarla..."
            }

        if re.match(r'^(?:abre|abrir|muestra|mostrar|ver|ir\s+a)\s+(?:el\s+|las\s+|mis\s+)?(?:autopilot(?:\s+studio)?|rutinas|automatizaciones)$', low) or low in ("autopilot", "mis rutinas"):
            return {
                "thought": "Apertura directa de Evo Autopilot Studio",
                "actions": [],
                "ui_command": {"open": "autopilot_studio"},
                "reply": "⚡ Abriendo **Evo Autopilot Studio** para gestionar y programar tus rutinas."
            }

        if re.match(r'^(?:abre|abrir|muestra|mostrar|ver|lanza|lanzar)\s+(?:el\s+|la\s+)?(?:spotlight|command\s+palette|paleta\s+de\s+comandos|buscador\s+r[aá]pido)$', low) or low in ("spotlight", "command palette", "paleta de comandos"):
            return {
                "thought": "Apertura directa de Evo Spotlight",
                "actions": [],
                "ui_command": {"open": "spotlight"},
                "reply": "⌘ Abriendo **Evo Spotlight** (`Ctrl+K`) para lanzar apps, comandos y estudios."
            }

        if re.match(r'^(?:abre|abrir|muestra|mostrar|ver|ir\s+a)\s+(?:el\s+|la\s+|mi\s+|mis\s+)?(?:focus(?:\s+studio)?|estudio\s+zenith|pomodoro|progreso\s+zenith|modo\s+enfoque)$', low) or low in ("focus studio", "pomodoro", "modo enfoque"):
            return {
                "thought": "Apertura directa de Evo Focus & Zenith Studio",
                "actions": [],
                "ui_command": {"open": "focus_studio"},
                "reply": "🍅 Abriendo **Evo Focus & Zenith Studio** con tu panel académico, Pomodoro y paisaje sonoro."
            }

        if re.match(r'^(?:abre|abrir|muestra|mostrar|ver|ir\s+a)\s+(?:el\s+|la\s+)?(?:system\s+pulse(?:\s+hud)?|pulse(?:\s+hud)?|monitor\s+(?:de\s+)?sistema|telemetr[ií]a(?:\s+en\s+vivo)?|rendimiento\s+en\s+vivo)$', low) or low in ("system pulse", "telemetria", "telemetría", "monitor de sistema"):
            return {
                "thought": "Apertura directa de Evo System Pulse HUD",
                "actions": [],
                "ui_command": {"open": "telemetry_hud"},
                "reply": "📊 Abriendo **Evo System Pulse HUD** con telemetría y procesos en tiempo real."
            }

        if re.match(r'^(?:abre|abrir|muestra|mostrar|ver|ir\s+a)\s+(?:el\s+|la\s+|los\s+|mis\s+)?(?:clips(?:\s+y\s+vault)?|b[oó]veda(?:\s+de\s+portapapeles)?|vault(?:\s+studio)?|historial\s+(?:del\s+)?portapapeles|editor\s+de\s+notas)$', low) or low in ("vault", "boveda", "bóveda", "clips"):
            return {
                "thought": "Apertura directa de Evo Clips & Vault Studio",
                "actions": [],
                "ui_command": {"open": "vault_studio"},
                "reply": "📋 Abriendo **Evo Clips & Vault Studio** (portapapeles 24/7, notas Markdown y tareas)."
            }

        if re.match(r'^(?:abre|abrir|muestra|mostrar|ver|ir\s+a)\s+(?:el\s+|la\s+)?(?:consejo(?:\s+multi[- ]?ia)?|council(?:\s+studio)?|mesa\s+redonda(?:\s+ia)?)$', low) or low in ("consejo", "consejo multi ia", "council"):
            return {
                "thought": "Apertura directa de Evo Council Multi-IA",
                "actions": [],
                "ui_command": {"open": "council_studio"},
                "reply": "🎭 Abriendo **Evo Council & Agent Lab** para debates paralelos Multi-IA."
            }

        if re.match(r'^(?:abre|abrir|muestra|mostrar|ver|ir\s+a)\s+(?:el\s+)?(?:modo\s+debate|debate(?:\s+studio)?|arena\s+de\s+debate)$', low) or low in ("modo debate", "debate studio"):
            return {
                "thought": "Apertura directa de Evo Modo Debate",
                "actions": [],
                "ui_command": {"open": "debate_studio"},
                "reply": "Abriendo **Evo Modo Debate** (equipos A Favor vs En Contra seleccionados estratégicamente por Evo)."
            }

        if re.match(r'^(?:abre|abrir|muestra|mostrar|ver|ir\s+a|pon(?:er)?)\s+(?:el\s+)?(?:modo\s+m[uú]sica|music(?:\s+studio)?|sound\s+studio|estudio\s+(?:de\s+)?m[uú]sica|reproductor(?:\s+visual)?|spotify\s+studio)$', low) or low in ("modo musica", "modo música", "music studio", "sound studio"):
            return {
                "thought": "Apertura directa de Evo Sound Studio (Modo Música)",
                "actions": [],
                "ui_command": {"open": "music_studio"},
                "reply": "🎵 Abriendo **Evo Sound & Vinyl Studio** con visualizador reactivo y control directo de Spotify."
            }

        m_debate_topic = re.match(r'^(?:inicia(?:r)?|haz|hacer|crea(?:r)?|abre|abrir|lanza(?:r)?|empieza(?:r)?|comienza(?:r)?)\s+(?:un\s+|el\s+)?(?:modo\s+)?debate(?:\s+(?:sobre|acerca\s+de|de|entre\s+ias\s+sobre))?\s*[:\-]?\s*(.+)$', t, re.IGNORECASE)
        if not m_debate_topic:
            m_debate_topic = re.match(r'^debate\s+(?:sobre|acerca\s+de|de)\s+(.+)$', t, re.IGNORECASE)
        if m_debate_topic:
            d_topic = m_debate_topic.group(1).strip()
            if len(d_topic) >= 4 and not re.match(r'^(?:consejo|multi[- ]?ia)', d_topic, re.IGNORECASE):
                return {
                    "thought": "Inicio directo de Modo Debate con cuestión del usuario",
                    "actions": [],
                    "ui_command": {"open": "debate_studio", "topic": d_topic},
                    "reply": f"Evaluando los modelos disponibles para formar los equipos A Favor y En Contra sobre: *\"{d_topic}\"*"
                }

        m_council_ask = re.match(r'^(?:pregunta|consulta|debate|pide\s+opini[oó]n|somete)\s+(?:al\s+)?consejo(?:\s+multi[- ]?ia)?\s+(?:sobre|acerca\s+de|:)?\s*(.+)$', t, re.IGNORECASE)
        if m_council_ask:
            q_council = m_council_ask.group(1).strip()
            if len(q_council) >= 4:
                return {
                    "thought": "Consulta directa al Consejo Multi-IA en estudio visual",
                    "actions": [],
                    "ui_command": {"open": "council_studio", "prompt": q_council},
                    "reply": f"🎭 Sometiendo tu consulta al **Consejo Multi-IA** en directo: *\"{q_council}\"*"
                }

        m_routine = re.match(r'^(?:ejecuta|ejecutar|corre|correr|inicia|iniciar|lanza|lanzar|activa|activar)\s+(?:la\s+)?rutina\s+[\"\'\s]?(.+?)[\"\'\s]?$', t, re.IGNORECASE)
        if m_routine:
            r_name = m_routine.group(1).strip()
            return {
                "thought": f"Ejecución directa de rutina Autopilot: {r_name}",
                "actions": [{"name": "routine_run", "args": {"routine_name": r_name}}],
                "reply": f"⚡ Ejecutando rutina **{r_name}**..."
            }

        # 1.8. Búsqueda en notas antes de búsqueda web genérica
        m_buscar_nota_top = re.search(r'^(?:busca(?:r)?\s+(?:en\s+)?(?:las\s+|mis\s+)?notas?|buscar?\s+la\s+nota)\s+(?:de\s+|sobre\s+)?[\"\'\s]?(.+?)[\"\'\s]?$', t, re.IGNORECASE)
        if m_buscar_nota_top:
            nq = m_buscar_nota_top.group(1).strip()
            return {
                "thought": f"Búsqueda directa en notas sobre '{nq}'",
                "actions": [{"name": "notes_search_notes", "args": {"query": nq}}],
                "reply": f"Buscando notas que contengan '{nq}'..."
            }

        # 2. Búsqueda web / Navegador / Pestaña de búsqueda
        m_search = re.match(
            r'^(?:abre\s+en\s+el\s+navegador\s+una\s+b[uú]squeda(?:\s+(?:de|sobre))?\s*|abre\s+(?:una\s+)?pestaña\s+de\s+b[uú]squeda(?:\s+(?:en\s+google|en\s+el\s+navegador))?(?:\s+(?:de|sobre))?\s*|abre\s+(?:el\s+)?(?:navegador|google)(?:\s+y\s+busca)?(?:\s+(?:de|sobre))?\s*|busca(?:r)?\s+(?:en\s+(?:el\s+)?(?:navegador|google|internet|la\s+web)\s+)?(?:de|sobre)?\s*|haz\s+una\s+b[uú]squeda\s+(?:en\s+google\s+)?(?:de|sobre)?\s*)(.*?)$',
            t,
            re.IGNORECASE
        )
        if m_search:
            raw_q = m_search.group(1).strip()
            clean_q = re.sub(r'^(?:en el navegador|en google|una b[uú]squeda de|b[uú]squeda de|sobre|de)\s+', '', raw_q, flags=re.IGNORECASE).strip()
            explicit_web = bool(re.search(r'\b(?:en\s+google|en\s+el\s+navegador|en\s+internet|en\s+la\s+web|google|navegador)\b', low))
            local_target = bool(re.search(r'\b(?:notas?|archivos?|carpetas?|duplicados?|pesados?|recientes?|procesos?|wikipedia|youtube|winget|paquetes?)\b', clean_q.lower()))
            if explicit_web or not local_target:
                if not clean_q or clean_q.lower() in ("búsqueda", "busqueda", "pestaña de búsqueda", "pestaña de busqueda", "google", "navegador", "internet"):
                    return {
                        "thought": "Apertura de pestaña de búsqueda en Google en el navegador",
                        "actions": [{"name": "net_web_search", "args": {"query": ""}}],
                        "reply": "He abierto una pestaña de búsqueda de Google en tu navegador."
                    }
                return {
                    "thought": f"Búsqueda web directa en el navegador: {clean_q}",
                    "actions": [{"name": "net_web_search", "args": {"query": clean_q}}],
                    "reply": f"He abierto la búsqueda de '{clean_q}' en tu navegador."
                }

        # 3. Abrir URL / Sitios web conocidos
        m = re.match(
            r'^(?:abre|abrir|ir\s+a)\s+(?:la\s+web\s+|el\s+sitio\s+)?(https?://\S+|www\.\S+|youtube(?:\.com)?|google(?:\.com)?|gmail(?:\.com)?|github(?:\.com)?|netflix(?:\.com)?|twitch(?:\.tv)?|twitter(?:\.com)?|x\.com|wikipedia(?:\.org)?|chatgpt(?:\.com)?)$',
            t,
            re.IGNORECASE
        )
        if m:
            url = m.group(1).strip()
            return {
                "thought": "Apertura directa de sitio web",
                "actions": [{"name": "net_open_url", "args": {"url": url}}],
                "reply": f"He abierto {url} en tu navegador."
            }

        # 4. Abrir Aplicaciones (Universal para cualquier aplicación instalada)
        # Soporta: "abre X", "abrir X", "abre la app X", "abrir aplicacion X", "abre el programa X", etc.
        m_app = re.match(
            r'^(?:puedes\s+|quiero\s+|por\s+favor\s+)?(?:abre|abrir|inicia|iniciar|lanza|lanzar|ejecuta|ejecutar)\s+(?:(?:la|el|los|las|un|una)\s+)?(?:aplicaci[oó]n|aplicaciones|app|apps|programa|programas|software|juego)?(?:\s+(?:de|del))?\s*(.*?)(?:\s+por\s+favor|\s+en\s+mi\s+pc)?$',
            t,
            re.IGNORECASE
        )
        if m_app:
            target_raw = m_app.group(1).strip()
            # Si el usuario solo dijo "abrir aplicación" sin especificar cuál
            if not target_raw or target_raw.lower() in ('aplicacion', 'aplicación', 'aplicaciones', 'app', 'apps', 'programa', 'programas'):
                return {
                    "thought": "Petición de apertura de app sin especificar nombre",
                    "actions": [],
                    "reply": "¿Qué aplicación te gustaría abrir? Puedo abrir Discord, Obsidian, Visual Studio Code, WhatsApp, Bloc de notas o cualquier otra aplicación que tengas instalada."
                }
            
            # Limpiar posibles restos
            target_clean = re.sub(r'^(?:de\s+|del\s+)', '', target_raw, flags=re.IGNORECASE).strip()
            target_clean = re.sub(r'\.exe$', '', target_clean, flags=re.IGNORECASE).strip()

            # Evitar falsos positivos si es una URL o navegación web
            if not target_clean.startswith(('http://', 'https://', 'www.')) and target_clean.lower() not in ('el navegador', 'google', 'internet'):
                from evo.engines.catalog import get_catalog
                catalog = get_catalog()
                match = catalog.find_best_app(target_clean)
                if match:
                    app_info, score, is_corrected = match
                    app_name = app_info["name"]
                    reply_msg = f"Abriendo {app_name}..."
                    return {
                        "thought": f"Lanzamiento de aplicación resuelta por catálogo inteligente: {app_name} (solicitado: '{target_clean}', score: {score:.2f})",
                        "actions": [{"name": "app_launch", "args": {"app_name_or_path": app_name}}],
                        "reply": reply_msg
                    }
                else:
                    if any(w in target_clean.lower() for w in ('espera', 'luego', 'después', 'despues', ' y ', ', ', 'busca', 'escribe', 'cierra')):
                        return None
                    # Solo lanzar directamente si es una ruta explícita o ejecutable; en otro caso dejar al LLM decidir
                    is_explicit_target = bool(re.search(
                        r'(?:^[a-zA-Z]:[\\/]|^\\\\|^%[^%]+%|\.(?:exe|lnk|bat|cmd|msc|msi)$|^ms-[a-z0-9\-]+:)',
                        target_clean,
                        re.IGNORECASE
                    ))
                    if is_explicit_target:
                        return {
                            "thought": f"Lanzamiento de aplicación por ruta/ejecutable explícito: {target_clean}",
                            "actions": [{"name": "app_launch", "args": {"app_name_or_path": target_clean}}],
                            "reply": f"Abriendo {target_clean}..."
                        }

        # 5. Cerrar Aplicaciones (Universal)
        m_close = re.match(
            r'^(?:cierra|cerrar|finaliza|finalizar|termina|terminar|kill)\s+(?:(?:la|el|los|las|un|una)\s+)?(?:aplicaci[oó]n|aplicaciones|app|apps|programa|programas)?(?:\s+(?:de|del))?\s*(.*?)(?:\s+por\s+favor|\s+en\s+mi\s+pc)?$',
            t,
            re.IGNORECASE
        )
        if m_close:
            target_raw = m_close.group(1).strip()
            if target_raw:
                target_clean = re.sub(r'^(?:de\s+|del\s+)', '', target_raw, flags=re.IGNORECASE).strip()
                target_clean = re.sub(r'\.exe$', '', target_clean, flags=re.IGNORECASE).strip()
                from evo.engines.catalog import get_catalog
                match = get_catalog().find_best_app(target_clean)
                app_name = match[0]["name"] if match else target_clean.capitalize()
                return {
                    "thought": f"Cierre de aplicación resuelta por catálogo inteligente: {app_name}",
                    "actions": [{"name": "app_close", "args": {"app_name": app_name}}],
                    "reply": f"Cerrando {app_name}..."
                }

        # 6. Escribir texto con el teclado
        m = re.match(
            r'^(?:escribe|escribir|teclea|teclear|utiliza\s+mi\s+teclado\s+para\s+escribir)\s+(?:la\s+palabra\s+|el\s+texto\s+|con\s+mi\s+teclado\s+)?[\"\'\s]?(.+?)[\"\'\s]?(?:\s+con\s+mi\s+teclado)?$',
            t,
            re.IGNORECASE
        )
        if m:
            txt = m.group(1).strip()
            if not txt.startswith(('un archivo', 'en un archivo', 'un documento')):
                return {
                    "thought": "Escritura directa por teclado físico",
                    "actions": [{"name": "keyboard_type_text", "args": {"text": txt}}],
                    "reply": f"He escrito '{txt}' con tu teclado."
                }

        # 7. Pulsar teclas
        m = re.match(
            r'^(?:pulsa|presiona|aprieta)\s+(?:la\s+tecla\s+|el\s+bot[oó]n\s+)?(enter|intro|espacio|escape|esc|tab|tabulador|retroceso|backspace|supr|borrar)$',
            t,
            re.IGNORECASE
        )
        if m:
            k = m.group(1).strip().lower()
            return {
                "thought": f"Pulsación directa de tecla {k}",
                "actions": [{"name": "keyboard_press_key", "args": {"key": k}}],
                "reply": f"He pulsado la tecla {k}."
            }

        # 8. Temporizador
        m = re.match(
            r'^(?:pon|crea|inicia|iniciar|cuenta)?\s*(?:un\s+)?(?:temporizador|alarma|cuenta\s+atr[aá]s)\s+de\s+(\d+)\s*(segundos?|minutos?|horas?|seg|min|s|m|h)?$',
            t,
            re.IGNORECASE
        )
        if m:
            num = int(m.group(1).strip())
            unit = (m.group(2) or "segundos").lower()
            if "min" in unit or unit == "m":
                secs = num * 60
            elif "hora" in unit or unit == "h":
                secs = num * 3600
            else:
                secs = num
            return {
                "thought": f"Temporizador directo de {secs} segundos",
                "actions": [{"name": "time_set_timer", "args": {"seconds": secs, "message": f"¡El temporizador de {secs} segundos ha terminado!"}}],
                "reply": f"He iniciado un temporizador de {secs} segundos."
            }

        # 9. Noticias
        if re.search(r'\bnoticias\b', low):
            is_tech = bool(re.search(r'\b(?:tecno|tecnolog[ií]a|tech|ciencia|ia|inteligencia\s+artificial|hacker)\b', low))
            topic = "tecnologia" if is_tech else "general"
            return {
                "thought": f"Consulta directa de noticias de {topic}",
                "actions": [{"name": "news_get_headlines", "args": {"topic": topic}}],
                "reply": f"Obteniendo las últimas noticias de {topic}..."
            }

        # 10. QR Móvil
        if any(k in low for k in ["qr movil", "qr móvil", "codigo qr", "código qr", "conectar movil", "conectar móvil", "desde mi telefono", "desde mi teléfono"]):
            return {
                "thought": "Generación de QR de acceso remoto móvil",
                "actions": [{"name": "remote_mobile_qr", "args": {}}],
                "reply": "Mostrando código QR para conectar tu móvil."
            }

        # 11. Minimizar ventanas
        if re.search(r'\b(?:minimiza|minimizar)\s+(?:todo|todas|la\s+pantalla)\b', low):
            return {
                "thought": "Minimizar todas las ventanas",
                "actions": [{"name": "win_minimize_all", "args": {}}],
                "reply": "He minimizado todas las ventanas."
            }

        # 12. Captura de pantalla
        if re.search(r'\b(?:captura|screenshot|capturar|haz\s+una\s+captura|toma\s+una\s+captura)\s*(?:de\s+pantalla|\s+la\s+pantalla)?\b', low):
            return {
                "thought": "Captura de pantalla de alta fidelidad",
                "actions": [{"name": "screen_take_screenshot", "args": {}}],
                "reply": "He realizado una captura de pantalla completa y la he guardado en tus Imágenes."
            }

        # 12.1. Control Multimedia: Siguiente Canción (Spotify, YouTube, reproductores)
        if re.search(r'\b(?:(?:pasar?|pasa|cambia|cambiar|saltar?|salta|pon|poner)(?:\s+a|\s+de)?\s+(?:la\s+)?(?:siguiente|otra)\s+(?:canci[oó]n|pista|tema)|siguiente\s+(?:canci[oó]n|pista|tema)|next\s+track|next\s+song|skip\s+song)\b', low):
            return {
                "thought": "Comando directo de siguiente pista multimedia (Spotify / Windows)",
                "actions": [{"name": "media_next_track", "args": {}}],
                "reply": "He pasado a la siguiente canción."
            }

        # 12.2. Control Multimedia: Canción Anterior
        if re.search(r'\b(?:(?:volver|vuelve|pon|poner)(?:\s+a)?\s+(?:la\s+)?(?:anterior|previa)\s+(?:canci[oó]n|pista|tema)|anterior\s+(?:canci[oó]n|pista|tema)|canci[oó]n\s+anterior|prev\s+track|previous\s+song)\b', low):
            return {
                "thought": "Comando directo de pista anterior multimedia (Spotify / Windows)",
                "actions": [{"name": "media_prev_track", "args": {}}],
                "reply": "He vuelto a la canción anterior."
            }

        # 12.3. Control Multimedia: Play / Pausa / Reanudar
        if re.search(r'\b(?:(?:pausa|pausar|para|parar|det[eé]n|detener|reanuda|reanudar|reproduce|reproducir|pon|poner|play|pause)(?:\s+(?:la\s+)?(?:m[uú]sica|canci[oó]n|reproducci[oó]n|audio|spotify|youtube))|pausa\s+spotify|reanuda\s+spotify|reproduce\s+spotify)\b', low):
            return {
                "thought": "Comando directo de reproducción / pausa multimedia (Spotify / Windows)",
                "actions": [{"name": "media_play_pause", "args": {}}],
                "reply": "He alternado la reproducción/pausa multimedia."
            }

        # 12.4. Audio: Volumen porcentual
        m_vol_fast = re.search(r'(?:pon|ajusta|sube|baja)(?:\s+el)?\s+volumen\s+(?:al|a)?\s*(\d+)\s*%', low)
        if m_vol_fast:
            vol_val = max(0, min(100, int(m_vol_fast.group(1))))
            return {
                "thought": f"Ajuste directo de volumen a {vol_val}%",
                "actions": [{"name": "audio_set_volume", "args": {"level": vol_val}}],
                "reply": f"He ajustado el volumen al {vol_val}%."
            }

        # 12.5. Audio: Subir volumen
        if re.search(r'\b(?:sube|subir|aumenta|aumentar|m[aá]s)\s+(?:el\s+)?(?:volumen|sonido|audio)\b', low):
            return {
                "thought": "Incremento directo del volumen",
                "actions": [{"name": "audio_volume_up", "args": {"step": 10}}],
                "reply": "He subido el volumen."
            }

        # 12.6. Audio: Bajar volumen
        if re.search(r'\b(?:baja|bajar|reduce|reducir|menos)\s+(?:el\s+)?(?:volumen|sonido|audio)\b', low):
            return {
                "thought": "Reducción directa del volumen",
                "actions": [{"name": "audio_volume_down", "args": {"step": 10}}],
                "reply": "He bajado el volumen."
            }

        # 12.7. Audio: Silenciar / Mute
        if re.search(r'\b(?:silencia|silenciar|mute|mutear|quita|quitar|reactiva|reactivar)(?:\s+el)?\s+(?:sonido|audio|volumen|altavoces|pc|ordenador)\b', low):
            return {
                "thought": "Alternar silencio (mute) del audio",
                "actions": [{"name": "audio_mute_toggle", "args": {}}],
                "reply": "He alternado el silencio del audio."
            }

        # 12.8. Hora y Fecha actual
        if re.search(r'\b(?:qu[eé]\s+hora\s+es|qu[eé]\s+d[ií]a\s+es|hora\s+actual|fecha\s+actual|qu[eé]\s+fecha\s+es|qu[eé]\s+d[ií]a\s+de\s+la\s+semana)\b', low):
            return {
                "thought": "Consulta directa de fecha y hora del sistema",
                "actions": [{"name": "util_datetime_now", "args": {}}],
                "reply": "Consultando la fecha y hora actual..."
            }

        # 13. Estadísticas / Datos Generales / Resumen del Instituto
        if re.search(r'\b(?:resumen\s+(?:de\s+)?(?:mis\s+)?(?:estudios?|tareas?)|estad[ií]sticas?\s+(?:del\s+instituto|de\s+tareas|de\s+estudio)|datos\s+generales|resumen\s+general)\b', low):
            return {
                "thought": "Consulta de resumen general y estadísticas del instituto",
                "actions": [{"name": "zenith_get_general_stats", "args": {}}],
                "reply": "Obteniendo el resumen general de tus estudios..."
            }

        # 14. Exámenes del Instituto
        if re.search(r'\b(?:ex[aá]menes|mis\s+ex[aá]menes|pr[oó]ximos?\s+ex[aá]menes|cu[aá]ndo\s+son\s+(?:los\s+|mis\s+)?ex[aá]menes)\b', low):
            return {
                "thought": "Consulta directa de próximos exámenes",
                "actions": [{"name": "zenith_get_upcoming_exams", "args": {}}],
                "reply": "Consultando tus próximos exámenes..."
            }

        # 14.1. Notas rápidas y biblioteca personal de notas
        if re.search(r'\b(?:(?:ver|mostrar|listar|leer|ens[eé]ñame|dime|abre|abrir)(?:\s+todas?)?\s+(?:las\s+|mis\s+)?notas|mis\s+notas|notas\s+guardadas|lista\s+de\s+notas)\b', low) and not any(w in low for w in ["bloc de notas", "notepad"]):
            return {
                "thought": "Consulta directa de notas rápidas guardadas",
                "actions": [{"name": "notes_list_all", "args": {}}],
                "reply": "Consultando tus notas guardadas..."
            }

        m_crear_nota_fast = re.search(r'^(?:crear?|a[ñn]adir?|nueva|guardar?)\s+nota\s+[\"\'\s]?([^:\"]+?)[\"\'\s]?(?:\s*:\s*(.+))?$', t, re.IGNORECASE)
        if m_crear_nota_fast and not any(w in low for w in ["bloc de notas", "notepad"]):
            tit = m_crear_nota_fast.group(1).strip()
            cont = (m_crear_nota_fast.group(2) or tit).strip()
            return {
                "thought": f"Creación directa de nota rápida: {tit}",
                "actions": [{"name": "notes_create_quick_note", "args": {"title": tit, "content": cont}}],
                "reply": f"Guardando nota '{tit}'..."
            }

        m_buscar_nota_fast = re.search(r'^(?:busca(?:r)?\s+(?:en\s+)?notas?|buscar?\s+la\s+nota)\s+(?:de\s+|sobre\s+)?[\"\'\s]?(.+?)[\"\'\s]?$', t, re.IGNORECASE)
        if m_buscar_nota_fast:
            nq = m_buscar_nota_fast.group(1).strip()
            return {
                "thought": f"Búsqueda directa en notas sobre '{nq}'",
                "actions": [{"name": "notes_search_notes", "args": {"query": nq}}],
                "reply": f"Buscando notas que contengan '{nq}'..."
            }

        # 14.2. Carpetas del sistema (Descargas, Documentos, Fotos, Papelera)
        if re.search(r'\b(?:(?:abre|abrir|ver|mostrar)\s+(?:la\s+)?carpeta\s+(?:de\s+)?descargas|abrir?\s+descargas|ver\s+descargas|mis\s+descargas)\b', low):
            return {
                "thought": "Apertura directa de la carpeta Descargas",
                "actions": [{"name": "app_launch", "args": {"app_name_or_path": "Descargas"}}],
                "reply": "Abriendo tu carpeta de Descargas..."
            }
        if re.search(r'\b(?:(?:abre|abrir|ver|mostrar)\s+(?:la\s+)?carpeta\s+(?:de\s+)?documentos|abrir?\s+documentos|ver\s+documentos|mis\s+documentos)\b', low):
            return {
                "thought": "Apertura directa de la carpeta Documentos",
                "actions": [{"name": "app_launch", "args": {"app_name_or_path": "Documentos"}}],
                "reply": "Abriendo tu carpeta de Documentos..."
            }
        if re.search(r'\b(?:(?:abre|abrir|ver|mostrar)\s+(?:la\s+)?carpeta\s+(?:de\s+)?(?:im[aá]genes|fotos)|abrir?\s+(?:im[aá]genes|fotos)|ver\s+(?:im[aá]genes|fotos)|mis\s+(?:im[aá]genes|fotos))\b', low):
            return {
                "thought": "Apertura directa de la carpeta Fotos e Imágenes",
                "actions": [{"name": "app_launch", "args": {"app_name_or_path": "Imágenes"}}],
                "reply": "Abriendo tu carpeta de Imágenes..."
            }
        if re.search(r'\b(?:(?:abre|abrir|ver|mostrar)\s+(?:la\s+)?papelera(?:\s+de\s+reciclaje)?)\b', low):
            return {
                "thought": "Apertura directa de la Papelera de reciclaje",
                "actions": [{"name": "app_launch", "args": {"app_name_or_path": "Papelera de reciclaje"}}],
                "reply": "Abriendo la Papelera de reciclaje..."
            }
        if re.search(r'\b(?:vaciar?|limpiar?)\s+(?:la\s+)?papelera(?:\s+de\s+reciclaje)?\b', low):
            return {
                "thought": "Vaciar la Papelera de reciclaje",
                "actions": [{"name": "sys_empty_recycle_bin", "args": {}}],
                "reply": "Vaciando la Papelera de reciclaje..."
            }

        # 14.3. Calendario y Días Festivos
        if re.search(r'\b(?:(?:ver|mostrar)\s+(?:el\s+)?calendario|calendario\s+(?:de\s+este\s+mes|actual)|qu[eé]\s+mes\s+estamos)\b', low):
            return {
                "thought": "Consulta directa del calendario del mes en curso",
                "actions": [{"name": "time_calendar_month", "args": {}}],
                "reply": "Consultando el calendario del mes..."
            }
        if re.search(r'\b(?:festivos|d[ií]as\s+festivos|pr[oó]ximos\s+festivos|cu[aá]ndo\s+es\s+festivo)\b', low):
            return {
                "thought": "Consulta directa de días festivos del año",
                "actions": [{"name": "calendar_holidays", "args": {"country_code": "ES"}}],
                "reply": "Consultando los días festivos de este año..."
            }

        # 14.4. Procesos del sistema en ejecución
        if re.search(r'\b(?:(?:ver|mostrar|listar)\s+(?:los\s+)?procesos(?:\s+activos)?|procesos\s+activos|qu[eé]\s+procesos\s+(?:hay|est[aá]n\s+corriendo))\b', low):
            return {
                "thought": "Consulta directa de procesos activos del sistema",
                "actions": [{"name": "sys_process_list", "args": {}}],
                "reply": "Consultando los procesos activos del sistema..."
            }

        # 14.5. Portapapeles
        if re.search(r'\b(?:(?:ver|mostrar|leer)\s+(?:el\s+)?portapapeles|qu[eé]\s+hay\s+en\s+el\s+portapapeles|contenido\s+del\s+portapapeles)\b', low):
            return {
                "thought": "Lectura directa del portapapeles",
                "actions": [{"name": "clipboard_get_text", "args": {}}],
                "reply": "Consultando el portapapeles..."
            }
        if re.search(r'\b(?:limpia|limpiar|vaciar?)\s+(?:el\s+)?portapapeles\b', low):
            return {
                "thought": "Limpiar el portapapeles",
                "actions": [{"name": "clipboard_clear", "args": {}}],
                "reply": "Limpiando el portapapeles..."
            }

        # 14.6. Aplicaciones instaladas y Ventanas
        if re.search(r'\b(?:(?:ver|mostrar|listar)\s+(?:las\s+)?(?:aplicaciones|apps|programas)(?:\s+instalad[oa]s)?|programas\s+instalados|aplicaciones\s+instaladas)\b', low):
            return {
                "thought": "Consulta directa de aplicaciones instaladas",
                "actions": [{"name": "app_list_installed", "args": {}}],
                "reply": "Consultando las aplicaciones instaladas en tu equipo..."
            }
        if re.search(r'\b(?:(?:ver|mostrar|listar)\s+(?:las\s+)?ventanas(?:\s+abiertas)?|ventanas\s+abiertas|qu[eé]\s+ventanas\s+(?:tengo|hay)\s+abiertas)\b', low):
            return {
                "thought": "Consulta directa de ventanas abiertas",
                "actions": [{"name": "win_list_open_windows", "args": {}}],
                "reply": "Consultando las ventanas abiertas..."
            }

        # 14.7. Seguridad / Bloqueo / Suspensión
        if re.search(r'\b(?:bloquea(?:r)?\s+(?:el\s+)?(?:pc|ordenador|pantalla|equipo)|bloquear\s+pantalla)\b', low):
            return {
                "thought": "Bloqueo de estación de trabajo",
                "actions": [{"name": "sys_lock_workstation", "args": {}}],
                "reply": "Bloqueando tu ordenador..."
            }
        if re.search(r'\b(?:suspende(?:r)?\s+(?:el\s+)?(?:pc|ordenador|equipo)|suspender\s+equipo)\b', low):
            return {
                "thought": "Suspensión del equipo",
                "actions": [{"name": "sys_sleep", "args": {}}],
                "reply": "Suspendiendo tu ordenador..."
            }

        # 15. Tareas (Añadir tarea personal primero, luego consultas Zenith / To-Do)
        m_add_task_fast = re.search(r'^(?:a[ñn]ad(?:e|ir)|crea(?:r)?|nueva)\s+tarea\s+[\"\'\s]?(.+?)[\"\'\s]?$', t, re.IGNORECASE)
        if m_add_task_fast:
            tk = m_add_task_fast.group(1).strip()
            return {
                "thought": f"Añadir tarea directa: {tk}",
                "actions": [{"name": "todo_add_task", "args": {"task": tk}}],
                "reply": f"Añadiendo la tarea '{tk}' a tu lista..."
            }
        if re.search(r'\b(?:tareas?\s+del\s+instituto|deberes|instituto)\b', low):
            return {
                "thought": "Consulta directa de tareas pendientes del instituto (filtrando solo pendientes)",
                "actions": [{"name": "zenith_get_pending_tasks", "args": {}}],
                "reply": "Consultando tus tareas pendientes del instituto..."
            }
        if re.search(r'\b(?:tareas?\b.*?\bpendientes?|qu[eé]\s+tareas?\s+(?:tengo|hay)|mis\s+tareas|ver\s+tareas?|lista\s+de\s+tareas)\b', low):
            return {
                "thought": "Consulta directa de tu lista de tareas",
                "actions": [{"name": "todo_list_tasks", "args": {}}],
                "reply": "Consultando tus tareas..."
            }

        # 16. Capacidades / Qué sabes hacer / Ayuda / Sorpréndeme
        if re.search(r'\b(?:qu[eé]\s+(?:sabes|puedes)\s+hacer|cu[aá]les\s+son\s+tus\s+funciones|qu[eé]\s+haces|capacidades|sorpr[eé]ndeme|ayuda)\b', low):
            surprise = "sorprende" in low
            reply_text = (
                "🚀 **¡Soy Evo, tu Asistente Autónomo de Escritorio!** Aquí tienes un resumen de mis capacidades principales:\n\n"
                "• 💻 **Control Total de Aplicaciones:** Abro y cierro cualquier aplicación instalada en tu equipo (WhatsApp, Discord, Visual Studio Code, Obsidian, Bloc de notas, Spotify, etc.).\n"
                "• ⌨️ **Automatización de Teclado:** Escribo textos largos por ti, pulso atajos o teclas especiales y ejecuto secuencias (ej: *'Abre el bloc de notas, espera 2 segundos y escribe un mensaje'*).\n"
                "• 🌐 **Navegación e Internet:** Realizo búsquedas directas en Google en tu navegador y abro cualquier sitio web o vídeo al instante.\n"
                "• 🎓 **Gestión del Instituto (Zenith):** Consulto al momento tus tareas pendientes, fechas de exámenes y el resumen general de tus estudios.\n"
                "• ⚙️ **Herramientas del Sistema:** Temporizadores y alarmas, capturas de pantalla, noticias de actualidad y control de ventanas.\n"
                "• 📱 **Control Remoto Móvil:** Escanea el código QR de la interfaz para dictarme órdenes por voz o texto directamente desde tu teléfono móvil."
            )
            actions_list = []
            if surprise:
                reply_text += "\n\n✨ *¡Y como pediste una sorpresa, te he preparado una experiencia interactiva en el navegador!*"
                actions_list = [{"name": "net_open_url", "args": {"url": "https://quickdraw.withgoogle.com/"}}]

            return {
                "thought": "Explicación de capacidades y sorpresa interactiva para el usuario",
                "actions": actions_list,
                "reply": reply_text
            }

        # 17. El Tiempo / Clima / Previsión Meteorológica
        m_w = re.search(r'\b(?:qu[eé]\s+tiempo\s+hace|el\s+clima|el\s+tiempo|temperatura|previsi[oó]n(?:\s+meteorol[oó]gica)?|pron[oó]stico)(?:\s+(?:de\s+mañana|para\s+mañana|de\s+hoy))?(?:\s+(?:en|de|para))?\s*([a-zA-ZáéíóúÁÉÍÓÚñÑ\s\(\)]+)?', low)
        if m_w and not any(w in low for w in ["temporizador", "tiempo restante", "cuanto tiempo", "hace cuanto"]):
            city_cand = (m_w.group(1) or "").strip()
            city_clean = re.sub(r'^(?:hoy|actualmente|ahora|de\s+mañana|para\s+mañana)\s*', '', city_cand, flags=re.IGNORECASE).strip()
            city_clean = re.sub(r'\s*\([^)]*\)', '', city_clean).strip()
            city_clean = re.sub(r'^(?:de|en|para)\s+', '', city_clean, flags=re.IGNORECASE).strip()
            if not city_clean:
                m_city_pre = re.search(r'\b(?:en|para)\s+([a-zA-ZáéíóúÁÉÍÓÚñÑ]+(?:\s+[a-zA-ZáéíóúÁÉÍÓÚñÑ]+)?)', low)
                if m_city_pre:
                    cand2 = m_city_pre.group(1).strip()
                    if cand2 not in ("mañana", "hoy", "ahora", "el tiempo", "tiempo", "clima"):
                        city_clean = cand2
            city_clean = city_clean or "Madrid"
            is_forecast = bool(re.search(r'\b(?:mañana|previsi[oó]n|pron[oó]stic[oa]?|pr[oó]ximos?\s+d[ií]as|d[ií]as|semana)\b', low))
            if is_forecast:
                return {
                    "thought": f"Consulta de previsión meteorológica en {city_clean}",
                    "actions": [{"name": "weather_forecast", "args": {"city": city_clean, "days": 2}}],
                    "reply": f"Consultando la previsión meteorológica para {city_clean}..."
                }
            return {
                "thought": f"Consulta directa del tiempo meteorológico en {city_clean}",
                "actions": [{"name": "weather_current", "args": {"city": city_clean}}],
                "reply": f"Consultando el tiempo en {city_clean}..."
            }

        # 18. Dirección IP y red
        if re.search(r'\b(?:cu[aá]l\s+es\s+mi\s+ip|mi\s+ip\s+p[uú]blica|direcci[oó]n\s+ip|saber\s+mi\s+ip|mi\s+ip)\b', low):
            return {
                "thought": "Consulta directa de dirección IP pública y geolocalización",
                "actions": [{"name": "net_public_ip_and_location", "args": {}}],
                "reply": "Consultando tu dirección IP..."
            }

        # 19. Estado del Sistema / RAM / Batería
        if re.search(r'\b(?:estado\s+del\s+sistema|informaci[oó]n\s+del\s+sistema|c[oó]mo\s+est[aá]\s+el\s+pc|rendimiento\s+del\s+pc)\b', low):
            return {
                "thought": "Consulta directa de estado general del sistema",
                "actions": [{"name": "sys_get_overview", "args": {}}],
                "reply": "Obteniendo estado del sistema..."
            }
        if re.search(r'\b(?:cu[aá]nta\s+ram|uso\s+de\s+ram|memoria\s+ram|memoria\s+usada)\b', low):
            return {
                "thought": "Consulta directa de memoria RAM",
                "actions": [{"name": "sys_memory_usage", "args": {}}],
                "reply": "Consultando uso de memoria RAM..."
            }
        if re.search(r'\b(?:bater[ií]a|estado\s+de\s+la\s+bater[ií]a|cu[aá]nta\s+bater[ií]a)\b', low):
            return {
                "thought": "Consulta directa de estado de batería",
                "actions": [{"name": "sys_battery_details", "args": {}}],
                "reply": "Consultando estado de la batería..."
            }

        # 20. Chiste / Curiosidad
        if re.search(r'\b(?:chiste|cu[eé]ntame\s+un\s+chiste|dime\s+un\s+chiste)\b', low):
            return {
                "thought": "Generar un chiste aleatorio",
                "actions": [{"name": "fun_random_joke", "args": {}}],
                "reply": "Buscando un chiste..."
            }
        if re.search(r'\b(?:curiosidad|dato\s+curioso|sab[ií]as\s+que)\b', low):
            return {
                "thought": "Obtener dato curioso",
                "actions": [{"name": "info_random_fact", "args": {}}],
                "reply": "Consultando una curiosidad..."
            }

        # 21. Cambiar Modelo de Inteligencia Artificial (por voz o texto)
        if any(k in low for k in ["modelo", "gemini", "gemma", "nemotron", "flint", "liquid", "openrouter", "robotics"]):
            m_mod = re.search(r'\b(?:cambia(?:r)?(?:\s+(?:de|el|al|a))?\s+modelo(?:\s+(?:a|al|por))?|usar?(?:\s+(?:el|al))?\s+modelo|pon(?:er)?(?:\s+(?:el|al))?\s+modelo|pasar?\s+(?:al\s+)?modelo|cambia(?:r)?\s+(?:al|a)\s+)\s*(.*)', low)
            if m_mod:
                target = (m_mod.group(1) or "").strip()
                chosen_model = None
                if "gemma" in target or "gemma" in low:
                    chosen_model = "google-ai/gemma-4-26b-a4b-it"
                elif "robotics" in target or "robotics" in low:
                    chosen_model = "google-ai/gemini-robotics-er-2-preview"
                elif "3.1" in target and "preview" in target:
                    chosen_model = "google-ai/gemini-3.1-flash-lite-preview"
                elif "3.1" in target or "3.1" in low:
                    chosen_model = "google-ai/gemini-3.1-flash-lite"
                elif "gemini 3" in target or "3 flash" in target or "3-flash" in target:
                    chosen_model = "google-ai/gemini-3-flash-preview"
                elif any(k in target or k in low for k in ["latest", "ultimo", "último"]):
                    chosen_model = "google-ai/gemini-flash-lite-latest"
                elif "super" in target:
                    chosen_model = "nvidia/nemotron-3.5-super-vl:free"
                elif "lightning" in target:
                    chosen_model = "nvidia/nemotron-3.5-lightning:free"
                elif "nano" in target:
                    chosen_model = "nvidia/nemotron-3-nano-omni-30b-a3b-reasoning:free"
                elif "flint" in target or "recursive" in target:
                    chosen_model = "recursive/flint-v1.0:free"
                elif "liquid" in target or "lfm" in target:
                    chosen_model = "liquid/lfm-3-1.7b:free"
                elif "openrouter" in target:
                    chosen_model = "openrouter/free"
                elif any(k in target or k in low for k in ["nemotron", "nvidia", "gratis", "free", "ultra", "550"]):
                    chosen_model = "nvidia/nemotron-3-ultra-550b-a55b:free"
                elif any(k in target or k in low for k in ["gemini 3.5", "3.5", "google ai", "gemini flash", "gemini"]):
                    chosen_model = "google-ai/gemini-3.5-flash-lite"
                elif target in config.AVAILABLE_MODELS:
                    chosen_model = target

                if chosen_model:
                    clean_name = chosen_model.replace("google-ai/", "").split("/")[-1]
                    return {
                        "thought": f"Cambio de modelo a {chosen_model}",
                        "actions": [{"name": "ai_set_model", "args": {"model_name": chosen_model}}],
                        "reply": f"Cambiando el modelo a {clean_name}..."
                    }

        # 22. Estación Espacial Internacional (ISS)
        if re.search(r'\b(?:d[oó]nde\s+est[aá]\s+(?:la\s+)?(?:iss|estaci[oó]n\s+espacial)|posici[oó]n\s+de\s+(?:la\s+)?(?:iss|estaci[oó]n\s+espacial)|ubicaci[oó]n\s+de\s+(?:la\s+)?(?:iss|estaci[oó]n\s+espacial)|rastrea(?:r)?\s+(?:la\s+)?iss)\b', low) or (any(w in low for w in ["la iss", "estacion espacial", "estación espacial"]) and any(w in low for w in ["donde", "dónde", "ubicacion", "ubicación", "posicion", "posición"])):
            return {
                "thought": "Consulta directa de la ubicación en tiempo real de la Estación Espacial Internacional (ISS)",
                "actions": [{"name": "astro_iss_tracker", "args": {}}],
                "reply": "Rastreando la posición de la Estación Espacial Internacional..."
            }

        # 23. Astronautas en el Espacio
        if re.search(r'\b(?:cu[aá]ntos\s+astronautas|astronautas\s+en\s+el\s+espacio|personas\s+en\s+el\s+espacio|qui[eé]nes\s+est[aá]n\s+en\s+el\s+espacio)\b', low):
            return {
                "thought": "Consulta directa de seres humanos y astronautas en el espacio",
                "actions": [{"name": "astro_astronauts_in_space", "args": {}}],
                "reply": "Consultando los astronautas en el espacio..."
            }

        return None

    @staticmethod
    def _extract_and_repair_json(raw_text: str) -> Dict[str, Any]:
        """
        Extrae, repara y valida la respuesta JSON del modelo de forma adaptativa y tolerante a fallos.
        Garantiza que nunca se produzcan excepciones de tipo Unterminated string o JSONDecodeError.
        """
        if not raw_text or not raw_text.strip():
            return {
                "thought": "Sin respuesta",
                "actions": [],
                "reply": "No he recibido contenido del modelo. Por favor intenta de nuevo."
            }

        text = raw_text.strip()

        # 1. Eliminar etiquetas de razonamiento <think>...</think>
        text = re.sub(r'<think>[\s\S]*?</think>', '', text, flags=re.DOTALL).strip()

        # 2. Extraer bloques de código Markdown ```json ... ``` si existen
        match_code = re.search(r'```(?:json)?\s*([\s\S]*?)\s*```', text)
        if match_code:
            text = match_code.group(1).strip()

        # 3. Intentar parseo directo estándar
        try:
            data = json.loads(text)
            if isinstance(data, dict):
                return data
            elif isinstance(data, list):
                return {"thought": "", "actions": data, "reply": "Acción procesada."}
            else:
                return {"thought": "", "actions": [], "reply": str(data)}
        except Exception:
            pass

        # 4. Extraer el primer objeto {...} si hay texto circundante
        start = text.find('{')
        if start != -1:
            end = text.rfind('}')
            if end != -1 and end > start:
                snippet = text[start:end+1]
                try:
                    data = json.loads(snippet)
                    if isinstance(data, dict):
                        return data
                except Exception:
                    pass

            # 5. Reparar JSON truncado (por ejemplo si se agotó el límite de tokens a mitad de un string)
            cand = text[start:]
            in_string = False
            escape = False
            for ch in cand:
                if ch == '\\' and not escape:
                    escape = True
                    continue
                if ch == '"' and not escape:
                    in_string = not in_string
                escape = False

            repaired = cand
            if in_string:
                repaired += '"'

            open_brackets = repaired.count('[') - repaired.count(']')
            if open_brackets > 0:
                repaired += ']' * open_brackets

            open_braces = repaired.count('{') - repaired.count('}')
            if open_braces > 0:
                repaired += '}' * open_braces

            try:
                data = json.loads(repaired)
                if isinstance(data, dict):
                    return data
            except Exception:
                pass

        # 6. Extracción heurística campo a campo mediante expresiones regulares
        actions = []
        thought = ""
        reply = ""

        # Extraer actions
        m_act = re.search(r'"actions"\s*:\s*(\[\s*\{[\s\S]*?\}\s*\])', text)
        if m_act:
            try:
                loaded = json.loads(m_act.group(1))
                if isinstance(loaded, list):
                    actions = loaded
            except Exception:
                pass

        # Extraer thought
        m_th = re.search(r'"thought"\s*:\s*"([^"\\]*(?:\\.[^"\\]*)*)', text)
        if m_th:
            thought = m_th.group(1)

        # Extraer reply
        m_rep = re.search(r'"reply"\s*:\s*"([^"\\]*(?:\\.[^"\\]*)*)', text)
        if m_rep:
            reply = m_rep.group(1)
        elif not actions and not thought:
            # 7. Si no tiene estructura JSON, el texto en sí es la respuesta
            reply = text

        return {
            "thought": thought or "Respuesta procesada",
            "actions": actions,
            "reply": reply or "¡Listo! He procesado tu solicitud."
        }

    @staticmethod
    def _format_action_result(action_name: str, args: Dict[str, Any], result: Dict[str, Any], conversation_mode: bool = False) -> Optional[str]:
        """
        Formatea de manera inmediata, rica y legible los resultados de las acciones más comunes.
        Si la acción tiene un formateador específico, devuelve el texto en Markdown listo para el usuario.
        """
        if not isinstance(result, dict) or result.get("status") != "ok":
            if isinstance(result, dict) and result.get("status") == "error":
                return f"⚠️ Error al ejecutar {action_name}: {result.get('message', 'Fallo desconocido')}"
            return None

        # Acciones de control o ejecución física que no requieren formateador de datos
        if action_name in (
            "app_close", "app_kill", "net_open_url", "net_web_search",
            "keyboard_type_text", "keyboard_press_key", "keyboard_hotkey",
            "system_wait_seconds", "mouse_click", "mouse_double_click", "mouse_move",
            "mouse_scroll", "mouse_click_coords", "mouse_scroll_screen", "mouse_move_coords",
            "time_set_timer", "time_set_alarm", "clipboard_copy_text", "clipboard_set_text",
            "system_lock_workstation", "sys_lock_workstation", "system_shutdown", "sys_shutdown",
            "system_restart", "system_sleep", "sys_sleep", "system_empty_recycle_bin",
            "sys_empty_recycle_bin", "remote_mobile_qr"
        ):
            return None

        # Control Multimedia y Audio
        if action_name in ("media_next_track", "media_prev_track", "media_play_pause", "audio_media_next", "audio_media_prev", "audio_media_play_pause"):
            msg = result.get("message", "Comando multimedia ejecutado.")
            track = result.get("track")
            if track and track not in ("Spotify Free", "Spotify Premium", "Multimedia de Windows"):
                return f"🎵 **{msg}**"
            return f"🎵 {msg}"

        if action_name in ("audio_set_volume", "audio_volume_up", "audio_volume_down", "audio_mute_toggle", "media_volume_mute_toggle", "media_volume_step_up", "media_volume_step_down"):
            return f"🔊 {result.get('message', 'Ajuste de audio aplicado.')}"

        if action_name in ("screen_take_screenshot", "win_screenshot", "screen_take_full_screenshot"):
            fp = result.get("file_path", "")
            return f"📸 **Captura de pantalla guardada exitosamente**\n\n📁 Ruta: `{fp}`" if fp else "📸 Captura de pantalla realizada."

        if action_name in ("win_minimize_all", "app_minimize_all"):
            return "🖥️ " + result.get("message", "Todas las ventanas minimizadas. Mostrando Escritorio.")

        # 0. APLICACIONES LANZADAS CON CORRECCIÓN INTELIGENTE
        if action_name == "app_launch":
            app_n = result.get("app_name", args.get("app_name_or_path", ""))
            if result.get("is_corrected"):
                if conversation_mode:
                    return f"He detectado que te referías a {app_n} y la he abierto correctamente."
                return f"💡 He detectado que te referías a **{app_n}** y la he abierto correctamente en tu equipo."
            return None

        # 1. NOTICIAS
        if action_name == "news_get_headlines":
            items = result.get("noticias", []) or result.get("articles", [])
            tema = result.get("tema", args.get("topic", "general"))
            if not items:
                return f"No se han encontrado noticias recientes sobre **{tema}** en este momento."
            if conversation_mode:
                top2 = [f"'{it.get('titular', it.get('title', ''))}' de {it.get('fuente', it.get('source', ''))}" for it in items[:2]]
                return f"Aquí tienes los titulares más destacados de {tema}: " + "; ".join(top2) + "."
            lines = []
            for i, it in enumerate(items[:6], 1):
                tit = it.get("titular", it.get("title", "Titular"))
                fue = it.get("fuente", it.get("source", ""))
                enl = it.get("enlace", it.get("url", ""))
                fuente_str = f" *({fue})*" if fue else ""
                link_str = f" [🔗 Leer más]({enl})" if enl else ""
                lines.append(f"{i}. 📰 **{tit}**{fuente_str}{link_str}")
            return f"📰 **Últimas noticias de {tema.capitalize()}:**\n\n" + "\n\n".join(lines)

        # 2. HACKER NEWS TECH
        if action_name == "news_tech_hacker_news":
            items = result.get("noticias", []) or result.get("articles", [])
            if not items:
                return "No se pudieron obtener titulares de Hacker News en este momento."
            lines = [f"• 💻 **{it.get('title', it.get('titular'))}** ({it.get('points', 0)} pts) — [🔗 Enlace]({it.get('url', it.get('enlace'))})" for it in items[:6]]
            return "💻 **Titulares destacados de Hacker News:**\n\n" + "\n".join(lines)

        # 3. ZENITH - TAREAS PENDIENTES
        if action_name == "zenith_get_pending_tasks":
            tasks = result.get("tareas_pendientes", [])
            if not tasks:
                return "🎉 ¡No tienes ninguna tarea pendiente en tu app del instituto! Todo está al día."
            if conversation_mode:
                t_brief = [f"{t.get('titulo', '')} de {t.get('asignatura', '')}" for t in tasks[:3]]
                return f"Tienes {len(tasks)} tareas pendientes: " + ", ".join(t_brief) + "."
            lines = [f"{i}. 📌 **{t.get('titulo')}** ({t.get('asignatura')}) — ⏰ Límite: **{t.get('fecha_limite')}** [{t.get('prioridad')}]" for i, t in enumerate(tasks, 1)]
            return f"📋 **Tienes {len(tasks)} tareas pendientes en el instituto:**\n\n" + "\n".join(lines)

        # 4. ZENITH - PRÓXIMOS EXÁMENES
        if action_name == "zenith_get_upcoming_exams":
            exams = result.get("examenes", [])
            if not exams:
                return "📅 No tienes ningún examen programado a partir de hoy."
            if conversation_mode:
                e_brief = [f"{e.get('titulo', '')} de {e.get('asignatura', '')} el {e.get('fecha', '')}" for e in exams[:3]]
                return f"Tienes {len(exams)} próximos exámenes: " + ", ".join(e_brief) + "."
            lines = [f"• **{e.get('fecha')}** — 📝 **{e.get('titulo')}** ({e.get('asignatura')}) [Aula: {e.get('aula', 'N/A')}]" for e in exams]
            return f"📅 **Próximos exámenes registrados ({len(exams)}):**\n\n" + "\n".join(lines)

        # 5. ZENITH - ESTADÍSTICAS Y RESUMEN
        if action_name == "zenith_get_general_stats":
            st = result.get("stats", {})
            rt = st.get("resumen_tareas", {})
            if conversation_mode:
                return f"Tienes {rt.get('total', 0)} tareas en total, {rt.get('completadas', 0)} completadas y {rt.get('pendientes', 0)} pendientes actualmente."
            return (
                f"📊 **Resumen General de Estudios:**\n\n"
                f"• **Tareas totales:** {rt.get('total', 0)}\n"
                f"• **Tareas completadas:** {rt.get('completadas', 0)} ({rt.get('tasa_cumplimiento', '0%')})\n"
                f"• **Tareas pendientes:** {rt.get('pendientes', 0)}\n"
                f"• **Asignaturas activas:** {st.get('total_asignaturas', 0)}\n"
                f"• **Próximos exámenes:** {len(st.get('examenes_proximos', []))}\n"
                f"• **Notas guardadas:** {st.get('total_notas', 0)}"
            )

        # 6. ZENITH - ASIGNATURAS
        if action_name == "zenith_get_subjects":
            subs = result.get("asignaturas", [])
            if not subs:
                return "No hay asignaturas registradas actualmente."
            lines = [f"• 📚 **{s.get('asignatura')}** — Profesor: *{s.get('profesor')}*" for s in subs]
            return f"📚 **Tus asignaturas registradas ({len(subs)}):**\n\n" + "\n".join(lines)

        # 7. EL TIEMPO ACTUAL (weather_current)
        if action_name == "weather_current":
            ciudad = result.get("ciudad", args.get("city", "Ubicación"))
            temp = str(result.get("temperatura_c", "")).replace("°C", "").strip()
            sens = str(result.get("sensacion_termica_c", "")).replace("°C", "").strip()
            desc = result.get("descripcion", "")
            hum = str(result.get("humedad", "")).replace("%", "").strip()
            viento = str(result.get("viento_kmh", "")).replace("km/h", "").strip()
            dir_v = result.get("direccion_viento", "")
            precip = str(result.get("precipitacion_mm", 0)).replace("mm", "").strip()
            if conversation_mode:
                return f"En {ciudad} hay {temp}°C con {desc}."
            return (
                f"🌤️ **El tiempo actual en {ciudad} ({result.get('pais', '')}):**\n\n"
                f"• **Temperatura:** {temp}°C (Sensación térmica: {sens}°C)\n"
                f"• **Estado:** {desc.capitalize()}\n"
                f"• **Humedad:** {hum}%\n"
                f"• **Viento:** {viento} km/h ({dir_v})\n"
                f"• **Precipitación:** {precip} mm"
            )

        # 7b. PREVISIÓN METEOROLÓGICA (weather_forecast)
        if action_name == "weather_forecast":
            ciudad = result.get("ciudad", args.get("city", "Ubicación"))
            pais = result.get("pais", "")
            dias = result.get("pronostico", [])
            if not dias:
                return f"No se pudo obtener la previsión meteorológica para **{ciudad}**."
            if conversation_mode:
                d0 = dias[0] if len(dias) == 1 else (dias[1] if len(dias) > 1 and "mañana" in str(args).lower() else dias[0])
                return f"La previsión en {ciudad} para {d0.get('fecha')} es máxima de {d0.get('temp_max_c')} y mínima de {d0.get('temp_min_c')} con {d0.get('condicion')}."
            lines = []
            for d in dias:
                f_date = d.get("fecha", "")
                t_max = d.get("temp_max_c", "")
                t_min = d.get("temp_min_c", "")
                cond = d.get("condicion", "").strip()
                uv = d.get("indice_uv_max", "")
                sol = d.get("horas_sol", "")
                amanecer = d.get("amanecer", "")
                atardecer = d.get("atardecer", "")
                lines.append(f"• 📅 **{f_date}**: 🌡️ Máx **{t_max}** / Mín **{t_min}** — 🌥️ *{cond}* (☀️ {sol}h de sol, UV: {uv}) [🌅 {amanecer} - 🌇 {atardecer}]")
            return f"🌤️ **Previsión meteorológica para {ciudad} ({pais}):**\n\n" + "\n\n".join(lines)

        # 8. WIKIPEDIA / ENCICLOPEDIA
        if action_name == "info_wikipedia_summary":
            tit = result.get("titulo", "")
            desc = result.get("descripcion", "")
            resumen = result.get("resumen", "")
            url = result.get("url_articulo", "")
            return f"📖 **{tit}** *({desc})*\n\n{resumen}\n\n[🔗 Leer artículo completo en Wikipedia]({url})"

        # 9. CURIOSIDAD / CHISTE
        if action_name == "info_random_fact":
            return f"💡 **¿Sabías que...?**\n\n{result.get('curiosidad_ingles', result.get('curiosidad', ''))}"
        if action_name == "fun_random_joke":
            return f"😄 **Aquí tienes un chiste:**\n\n{result.get('chiste', '')}"

        # 10. IP PÚBLICA Y RED
        if action_name in ("net_public_ip_and_location", "net_get_public_ip", "net_my_public_ip", "net_local_ip_info"):
            ip = result.get("ip_publica", result.get("public_ip", result.get("ip", "")))
            pais = result.get("pais", "")
            ciudad = result.get("ciudad", "")
            isp = result.get("proveedor_isp", "")
            loc_str = f" ({ciudad}, {pais})" if (ciudad or pais) else ""
            isp_str = f"\n• **Proveedor ISP:** {isp}" if isp else ""
            return f"🌐 **Dirección IP detectada:** `{ip}`{loc_str}{isp_str}"

        # 11. SISTEMA GENERAL / OVERVIEW
        if action_name == "sys_get_overview":
            so = result.get("sistema_operativo", "")
            cpu = result.get("procesador", "")
            cores = result.get("nucleos_cpu", "")
            ram_tot = result.get("ram_total_gb", "")
            ram_usada = result.get("ram_usada_gb", "")
            ram_pct = str(result.get("ram_uso_porcentaje", "")).replace("%", "").strip()
            return (
                f"🖥️ **Estado General del Sistema:**\n\n"
                f"• **Equipo:** {result.get('computadora', '')} (Usuario: `{result.get('usuario', '')}`)\n"
                f"• **Sistema Operativo:** {so} ({result.get('arquitectura', '')})\n"
                f"• **Procesador:** {cpu} ({cores} núcleos)\n"
                f"• **Memoria RAM:** {ram_usada} GB de {ram_tot} GB en uso ({ram_pct}%)"
            )

        # 12. BATERÍA
        if action_name in ("sys_battery_details", "sys_battery_status"):
            if result.get("tiene_bateria") is False or ("porcentaje" not in result and "percent" not in result):
                no_bat_msg = result.get("message") or result.get("mensaje") or "El equipo está conectado a la corriente fija (sin batería recargable detectada)."
                return f"🔋 {no_bat_msg}"
            pct = str(result.get("porcentaje", result.get("percent", 0))).replace("%", "").strip()
            plugged = result.get("enchufado", result.get("conectado_a_la_red", result.get("power_plugged", False)))
            estado = "⚡ Enchufado cargando" if plugged else "🔋 En descarga"
            tiempo = result.get("tiempo_estimado_restante") or result.get("tiempo_restante_minutos") or result.get("time_left")
            if isinstance(tiempo, int):
                tiempo = f"{tiempo} min"
            t_str = f"\n• **Tiempo estimado restante:** {tiempo}" if tiempo else ""
            return f"🔋 **Estado de la Batería:** **{pct}%** ({estado}){t_str}"

        # 13. MEMORIA RAM
        if action_name == "sys_memory_usage":
            return (
                f"🧠 **Uso de Memoria RAM:**\n\n"
                f"• **En uso:** {result.get('usada_gb')} GB ({result.get('porcentaje_uso')}%)\n"
                f"• **Disponible:** {result.get('disponible_gb')} GB de {result.get('total_gb')} GB totales"
            )

        # 14. ESPACIO EN DISCO
        if action_name in ("sys_disk_usage", "sys_storage_info"):
            unidades = result.get("unidades", result.get("disks", []))
            if unidades:
                lines = [f"• Unidad **{u.get('dispositivo', u.get('device', ''))}**: {u.get('usado_gb', u.get('used_gb', ''))} GB usados de {u.get('total_gb', '')} GB ({u.get('porcentaje_uso', u.get('percent', ''))}% usado, libre: {u.get('libre_gb', u.get('free_gb', ''))} GB)" for u in unidades]
                return "💾 **Espacio en Disco:**\n\n" + "\n".join(lines)

        # 15. CRIPTOMONEDAS Y PRECIOS
        if action_name in ("crypto_prices_live", "finance_crypto_price"):
            cots = result.get("cotizaciones_usd", result.get("prices", {}))
            if isinstance(cots, dict):
                lines = []
                for k, v in list(cots.items())[:8]:
                    val = f"${v:,.2f}" if isinstance(v, (int, float)) else str(v)
                    if not val.startswith("$"):
                        val = "$" + val
                    lines.append(f"• **{k.upper()}**: {val} USD")
                return "🪙 **Cotizaciones Cripto en Vivo (USD):**\n\n" + "\n".join(lines)

        # 16. ASTRONAUTAS EN EL ESPACIO
        if action_name == "astro_astronauts_in_space":
            total = result.get("total_humanos_en_el_espacio", 0)
            crew = result.get("tripulacion", {})
            lines = []
            if isinstance(crew, dict):
                for craft, names in crew.items():
                    if isinstance(names, list):
                        lines.append(f"• 🛸 **{craft}** ({len(names)} tripulantes): {', '.join(names)}")
            elif isinstance(crew, list):
                for c in crew[:12]:
                    if isinstance(c, dict):
                        lines.append(f"• 👨‍🚀 **{c.get('nombre', c.get('name', ''))}** ({c.get('nave_espacial', c.get('craft', ''))})")
                    else:
                        lines.append(f"• 👨‍🚀 {c}")
            lines_str = "\n".join(lines) if lines else "Información de tripulación no disponible."
            return f"🚀 **Hay {total} seres humanos en el espacio en este momento:**\n\n{lines_str}"

        # 17. ESTACIÓN ESPACIAL INTERNACIONAL (ISS)
        if action_name in ("astro_iss_tracker", "iss_location", "iss"):
            ub = result.get("ubicacion_actual", result.get("ubicacion", ""))
            ub_str = f" sobre **{ub}**" if ub else ""
            lat = result.get("latitud", "")
            lon = result.get("longitud", "")
            vel = result.get("velocidad_orbital", "")
            alt = result.get("altitud_media", "")
            map_url = result.get("mapa_coords", "")
            if conversation_mode:
                if ub:
                    return f"La Estación Espacial Internacional se encuentra actualmente sobrevolando {ub}, a {alt} de altura y viajando a {vel}."
                return f"La Estación Espacial Internacional se encuentra en latitud {lat} y longitud {lon}, a {alt} de altura."
            return (
                f"🛰️ **Ubicación en Tiempo Real de la Estación Espacial Internacional (ISS):**\n\n"
                f"• **Posición actual:** Sobrevuela{ub_str}\n"
                f"• **Coordenadas:** Latitud {lat}, Longitud {lon}\n"
                f"• **Altitud:** {alt}\n"
                f"• **Velocidad orbital:** {vel}\n"
                f"• [🗺️ Ver en Google Maps en tiempo real]({map_url})"
            )

        # 18. HORA MUNDIAL
        if action_name == "time_world_clock":
            return f"🕒 {result.get('message', 'Hora mundial obtenida.')}"

        # 19. PORTAPAPELES
        if action_name == "clipboard_get_text":
            txt = result.get("text", "")
            if not txt:
                return "📋 El portapapeles está vacío actualmente."
            return f"📋 **Contenido actual del portapapeles ({result.get('length', len(txt))} caracteres):**\n\n```text\n{txt[:800]}\n```"

        # 20. TAREAS PENDIENTES TO-DO LOCAL
        if action_name == "todo_list_tasks":
            tasks = result.get("tasks", [])
            if not tasks:
                return "📝 No tienes tareas pendientes en tu lista personal."
            lines = [f"• [{t.get('id')}] **{t.get('task')}** [{t.get('priority', 'media')}] *({t.get('created_at', '')})*" for t in tasks]
            return f"📝 **Tus tareas pendientes ({len(tasks)}):**\n\n" + "\n".join(lines)

        if action_name == "todo_add_task":
            return f"✅ **Tarea añadida a tu lista personal:**\n\n• 📌 **{args.get('task', '')}** (Prioridad: {args.get('priority', 'media')})"

        if action_name == "todo_complete_task":
            return f"✅ {result.get('message', 'Tarea completada exitosamente.')}"

        # 20.1. CALENDARIO Y DÍAS FESTIVOS
        if action_name in ("time_calendar_month", "util_calendar_month"):
            cal_ascii = result.get("calendario_ascii", result.get("calendar", ""))
            mes = result.get("mes_nombre", result.get("month", ""))
            anio = result.get("anio", result.get("year", ""))
            return f"📅 **Calendario de {mes} {anio}:**\n\n```text\n{cal_ascii}\n```"

        if action_name == "calendar_holidays":
            hols = result.get("festivos", [])
            pais = result.get("pais", "ES")
            ano = result.get("ano", "")
            if not hols:
                return f"No se han encontrado días festivos para {pais} ({ano})."
            lines = [f"• 🎈 **{h.get('fecha')}**: {h.get('nombre_local', h.get('nombre_internacional'))}" for h in hols[:12]]
            extra = f"\n*... y {len(hols)-12} festivos más.*" if len(hols) > 12 else ""
            return f"🎉 **Días Festivos ({pais} - {ano}):**\n\n" + "\n".join(lines) + extra

        # 20.2. PROCESOS DEL SISTEMA
        if action_name in ("sys_process_list", "sys_process_find"):
            procs = result.get("top_procesos", result.get("procesos", []))
            tot = result.get("total_procesos", len(procs))
            if not procs:
                return "⚙️ No se pudieron listar los procesos del sistema."
            lines = [f"• **{p.get('name', 'Proceso')}** (PID: `{p.get('pid')}`) — RAM: `{p.get('memory_mb', 0):.1f} MB` | CPU: `{p.get('cpu_percent', 0)}%`" for p in procs[:10]]
            return f"⚙️ **Procesos activos en tu equipo ({tot} en total):**\n\n" + "\n".join(lines)

        # 20.3. APLICACIONES INSTALADAS
        if action_name == "app_list_installed":
            apps = result.get("aplicaciones", [])
            tot = result.get("total_encontradas", len(apps))
            if not apps:
                return "💻 No se encontraron aplicaciones instaladas."
            lines = [f"• 📱 {a}" for a in apps[:15]]
            extra = f"\n*... y {tot-15} aplicaciones más.*" if tot > 15 else ""
            return f"💻 **Aplicaciones instaladas en tu equipo ({tot}):**\n\n" + "\n".join(lines) + extra

        # 20.4. LIMPIAR PORTAPAPELES
        if action_name == "clipboard_clear":
            return "📋 " + result.get("message", "Portapapeles vaciado correctamente.")

        # 21. ARCHIVOS / CARPETAS
        if action_name == "file_read":
            content = result.get("content", result.get("text", ""))
            path = result.get("path", args.get("file_path", ""))
            return f"📄 **Contenido de `{path}`:**\n\n```text\n{content[:1500]}\n```"

        if action_name in ("folder_list", "folder_tree"):
            items = result.get("items", result.get("entries", result.get("files", [])))
            path = result.get("path", args.get("folder_path", ""))
            if isinstance(items, list):
                lines = [f"• `{it}`" for it in items[:25]]
                extra = f"\n*... y {len(items)-25} elementos más.*" if len(items) > 25 else ""
                return f"📁 **Elementos en `{path}` ({len(items)}):**\n\n" + "\n".join(lines) + extra

        if action_name.startswith("search_"):
            files = result.get("results", result.get("files", result.get("matches", result.get("duplicates", result.get("folders", result.get("extensions", []))))))
            if isinstance(files, list):
                if not files:
                    return "🔍 No se encontraron coincidencias para la búsqueda realizada."
                lines = []
                for it in files[:20]:
                    if isinstance(it, dict):
                        if "original" in it and "duplicate" in it:
                            lines.append(f"• `{it['original']}` == `{it['duplicate']}`")
                        elif "extension" in it:
                            lines.append(f"• `{it['extension']}`: {it.get('count', 0)} archivos ({it.get('total_mb', 0)} MB)")
                        elif "line" in it and "file" in it:
                            lines.append(f"• `{it['file']}:{it['line']}` — `{it.get('content', '')[:80]}`")
                        elif "size_mb" in it:
                            lines.append(f"• `{it.get('path', '')}` ({it['size_mb']} MB)")
                        elif "modified_minutes_ago" in it:
                            lines.append(f"• `{it.get('path', '')}` (hace {it['modified_minutes_ago']} min)")
                        else:
                            lines.append(f"• `{it.get('path') or it.get('file') or it.get('name') or json.dumps(it, ensure_ascii=False)}`")
                    else:
                        lines.append(f"• `{it}`")
                return f"🔍 **Resultados encontrados ({len(files)}):**\n\n" + "\n".join(lines)

        # 22. TRADUCCIÓN DE TEXTO
        if action_name in ("translate_text_free", "translate_text"):
            orig = result.get("texto_original", args.get("text", ""))
            trad = result.get("traduccion", "")
            langs = result.get("idiomas", "")
            return f"🌐 **Traducción ({langs}):**\n\n> {trad}\n\n*(Original: \"{orig}\")*"

        # 23. MATEMÁTICAS Y CÁLCULOS
        if action_name in ("math_evaluate", "math_evaluate_expression", "util_math_eval"):
            expr = result.get("expresion", result.get("expression", args.get("expression", "")))
            res_val = result.get("resultado", result.get("result"))
            return f"🔢 **Resultado del cálculo:**\n\n`{expr}` = **{res_val}**"

        # 24. CONVERSIÓN DE DIVISAS
        if action_name == "calc_currency_convert":
            orig = result.get("original", "")
            conv = result.get("converted", "")
            rate = result.get("exchange_rate", "")
            return f"💱 **Conversión de Divisas:**\n\n**{orig}** = **{conv}** *(Tasa de cambio: {rate})*"

        # 25. COTIZACIONES BURSÁTILES
        if action_name in ("finance_stock_quote", "finance_get_quote"):
            sym = result.get("simbolo", args.get("symbol", "")).upper()
            mon = result.get("moneda", "USD")
            precio = result.get("precio_actual", "")
            var = result.get("variacion", "")
            max_d = result.get("max_diario", "")
            min_d = result.get("min_diario", "")
            return (
                f"📈 **Cotización de {sym}:**\n\n"
                f"• **Precio actual:** ${precio} {mon}\n"
                f"• **Variación:** {var}\n"
                f"• **Rango del día:** Min ${min_d} — Max ${max_d}"
            )

        # 26. NOTAS RÁPIDAS
        if action_name in ("notes_list_all", "notes_search_notes"):
            notes = result.get("notes", [])
            if not notes:
                return "📝 No tienes notas guardadas en tu biblioteca actualmente."
            lines = []
            for n in notes:
                tit = n.get("title", "Nota")
                snip = n.get("snippet") or n.get("preview") or n.get("content", "")
                snip_str = f" — *\"{snip[:90]}\"*" if snip else ""
                fecha = n.get("modified") or n.get("created_at", "")
                fecha_str = f" `[{fecha}]`" if fecha else ""
                lines.append(f"• 📝 **{tit}**{fecha_str}{snip_str}")
            return f"📝 **Tus notas guardadas ({len(notes)}):**\n\n" + "\n".join(lines)

        if action_name == "notes_create_quick_note":
            return f"📝 **Nota guardada exitosamente**\n\n• **Título:** {args.get('title', '')}\n• **Ruta:** `{result.get('path', '')}`"

        # 27. CAMBIO DE MODELO DE IA
        if action_name == "ai_set_model":
            m = result.get("nuevo_modelo", args.get("model_name", ""))
            clean_name = m.replace("google-ai/", "").split("/")[-1]
            if conversation_mode:
                return f"He cambiado el modelo a {clean_name}."
            return f"⚡ **Modelo de Inteligencia Artificial cambiado:** Ahora estoy utilizando **{m}**."

        # 28. TARJETA GRÁFICA / GPU
        if action_name in ("hw_get_gpu_info", "sys_gpu_info"):
            gpus = result.get("gpus", [])
            if isinstance(gpus, list) and gpus:
                lines = []
                for g in gpus:
                    vram_val = g.get("vram") or (f"{g['vram_gb']} GB" if g.get("vram_gb") is not None else "N/D")
                    lines.append(f"• 🎮 **{g.get('name', 'GPU')}**: {vram_val} VRAM (Driver: {g.get('driver_version', 'N/A')})")
                return f"🎮 **Tarjeta Gráfica Detectada ({len(gpus)}):**\n\n" + "\n".join(lines)
            return f"🎮 **GPU:** {result.get('gpu', result.get('name', 'Tarjeta gráfica detectada'))}"

        # 29. USO DE CPU
        if action_name in ("sys_cpu_usage", "hw_cpu_usage"):
            total = result.get("uso_cpu_total", "")
            cores = result.get("nucleos_logicos", "")
            freq = result.get("frecuencia_mhz", "")
            freq_str = f" a {freq} MHz" if freq else ""
            if conversation_mode:
                return f"El uso de CPU actual es del {total} con {cores} núcleos activos."
            return f"⚡ **Uso de Procesador (CPU):** **{total}** ({cores} núcleos lógicos{freq_str})"

        # 30. TIEMPO DE ACTIVIDAD (UPTIME)
        if action_name in ("sys_uptime", "sys_uptime_details"):
            up_str = result.get("tiempo_activo", result.get("tiempo_encendido", ""))
            boot = result.get("arranque", result.get("hora_arranque", ""))
            if conversation_mode:
                return f"Tu equipo lleva encendido {up_str}."
            return f"⏱️ **Tiempo de Actividad del Sistema:**\n\n• **Tiempo encendido:** {up_str}\n• **Último inicio:** {boot}"

        # 31. CALIDAD DEL AIRE
        if action_name == "weather_air_quality":
            city = result.get("ciudad", args.get("city", "Tu ciudad"))
            aqi = result.get("calidad_general", result.get("aqi_europeo", ""))
            pm25 = result.get("pm2_5_ug_m3", "")
            if conversation_mode:
                return f"La calidad del aire en {city} es {aqi}."
            return f"🍃 **Calidad del Aire en {city}:**\n\n• **Estado:** {aqi}\n• **Partículas PM2.5:** {pm25} µg/m³"

        # 32. FASE LUNAR
        if action_name == "weather_moon_phase":
            fase = result.get("fase_lunar", "")
            ilum = result.get("iluminacion_lunar", "")
            if conversation_mode:
                return f"La luna está en fase {fase} con {ilum} de iluminación."
            return f"🌙 **Fase Lunar Actual:** **{fase}** (Iluminación: {ilum})"

        # 33. CONTRASEÑA SEGURA GENERADA
        if action_name in ("sec_generate_password", "security_password_generator", "util_generate_password"):
            pwd = result.get("password", result.get("contrasena", ""))
            length = result.get("length", result.get("longitud", len(pwd)))
            if conversation_mode:
                return "He generado una contraseña segura y la tienes lista en pantalla."
            return f"🔐 **Contraseña Segura Generada ({length} caracteres):**\n\n```text\n{pwd}\n```\n*Guárdala en un lugar seguro.*"

        # 34. FECHA Y HORA EXACTA
        if action_name in ("util_datetime_now", "time_datetime_now"):
            fecha = result.get("fecha", "")
            hora = result.get("hora", "")
            dia = result.get("dia_semana", "")
            if conversation_mode:
                return f"Hoy es {dia}, {fecha}, y son las {hora}."
            return f"🕒 **Fecha y Hora Actual:**\n\n• **Fecha:** {dia}, {fecha}\n• **Hora:** {hora}"

        # 35. CÓDIGO POSTAL EN ESPAÑA
        if action_name == "zipcode_lookup_spain":
            cp = result.get("codigo_postal", "")
            mun = result.get("municipio", "")
            com = result.get("comunidad_autonoma", "")
            if conversation_mode:
                return f"El código postal {cp} corresponde a {mun}, en {com}."
            return f"📍 **Código Postal `{cp}`:**\n\n• **Municipio:** {mun}\n• **Comunidad Autónoma:** {com}"

        # 36. VENTANAS ABIERTAS
        if action_name == "win_list_open_windows":
            wins = result.get("windows", result.get("ventanas", []))
            if not wins:
                return "🪟 No se han detectado ventanas visibles abiertas."
            lines = [f"• `{w.get('title', w)}`" if isinstance(w, dict) else f"• `{w}`" for w in wins[:15]]
            return f"🪟 **Ventanas Abiertas ({len(wins)}):**\n\n" + "\n".join(lines)

        # 36.5. AUTOPILOT Y RUTINAS
        if action_name == "routine_list":
            routs = result.get("routines", [])
            if not routs:
                return "⚡ No hay rutinas guardadas en Evo Autopilot Studio."
            if conversation_mode:
                names = ", ".join(r.get("name", "") for r in routs[:5])
                return f"Tienes {len(routs)} rutinas disponibles: {names}."
            lines = []
            for r in routs:
                sched = f" ⏰ `{r['schedule_time']}`" if r.get("scheduled") else ""
                lines.append(f"• {r.get('icon', '⚡')} **{r.get('name')}** ({r.get('steps_count', 0)} pasos){sched}")
            return f"⚡ **Rutinas en Autopilot Studio ({len(routs)}):**\n\n" + "\n".join(lines)

        if action_name == "routine_run":
            r_name = result.get("routine_name", args.get("routine_name", "Rutina"))
            ok_s = result.get("ok_steps", 0)
            tot_s = result.get("total_steps", 0)
            ms = result.get("total_ms", 0)
            if conversation_mode:
                short = result.get("summary_short", "").split("—")[0].strip()
                if short:
                    return f"Rutina {r_name} lista: {short}."
                return f"He completado la rutina {r_name}: {ok_s} de {tot_s} pasos ejecutados correctamente."
            rep = result.get("report_markdown")
            if rep:
                return f"{rep}\n\n*({ok_s}/{tot_s} pasos completados en {ms} ms)*"
            steps = result.get("steps", [])
            lines = [
                f"{'✅' if s.get('status') == 'ok' else '❌'} `{s.get('action')}` ({s.get('duration_ms', 0)} ms)"
                for s in steps
            ]
            return f"⚡ **Rutina `{r_name}` completada ({ok_s}/{tot_s} pasos · {ms} ms):**\n\n" + "\n".join(lines)

        if action_name == "telemetry_system_snapshot":
            cpu = result.get("cpu_percent", 0)
            ram = result.get("ram_percent", 0)
            ram_u = result.get("ram_used_gb", 0)
            ram_t = result.get("ram_total_gb", 0)
            disk = result.get("disk_percent", 0)
            up = result.get("net_up_kbps", 0)
            down = result.get("net_down_kbps", 0)
            uptime = result.get("uptime", "—")
            if conversation_mode:
                return f"CPU al {cpu} por ciento, memoria RAM al {ram} por ciento ({ram_u} de {ram_t} gigas) y disco al {disk} por ciento."
            procs = result.get("processes", [])[:5]
            p_lines = [f"• `{p.get('name')}` (PID {p.get('pid')}): **{p.get('memory_mb')} MB**" for p in procs]
            extra = "\n\n**Top procesos por RAM:**\n" + "\n".join(p_lines) if p_lines else ""
            return (
                f"📊 **System Pulse HUD — Telemetría en vivo:**\n"
                f"• **CPU:** `{cpu}%` | **RAM:** `{ram}%` ({ram_u}/{ram_t} GB)\n"
                f"• **Disco:** `{disk}%` | **Red:** ⬆️ `{up} KB/s` · ⬇️ `{down} KB/s`\n"
                f"• **Encendido:** `{uptime}`"
                f"{extra}"
            )

        if action_name == "clipboard_vault_history":
            clips = result.get("clips", [])
            tot_c = result.get("total_clips", len(clips))
            tot_n = result.get("total_notes", 0)
            tot_t = result.get("total_tasks", 0)
            if conversation_mode:
                return f"Tienes {tot_c} elementos guardados en el historial del portapapeles, {tot_n} notas y {tot_t} tareas."
            if not clips:
                return f"📋 **Evo Clips & Vault:**\n\nEl historial del portapapeles está vacío por ahora. ({tot_n} notas · {tot_t} tareas guardadas)"
            lines = [
                f"{i}. {'📌 ' if c.get('pinned') else ''}`[{c.get('kind', 'texto')}]` {str(c.get('preview', c.get('text', '')))[:90]}"
                for i, c in enumerate(clips[:8], 1)
            ]
            return f"📋 **Bóveda de Portapapeles 24/7 ({tot_c} clips · {tot_n} notas · {tot_t} tareas):**\n\n" + "\n".join(lines)

        if action_name == "focus_session_summary":
            f_stats = result.get("focus", {}) or {}
            z_data = result.get("zenith", {}) or {}
            pending = z_data.get("pending_tasks", []) or []
            exams = z_data.get("upcoming_exams", []) or []
            today_m = f_stats.get("today_minutes", 0)
            streak = f_stats.get("streak_days", 0)
            if conversation_mode:
                return f"Llevas {today_m} minutos enfocados hoy con una racha de {streak} días. Tienes {len(pending)} tareas pendientes y {len(exams)} exámenes próximos en Zenith."
            lines = [
                f"• **Enfoque hoy:** `{today_m} min` · **Racha:** `{streak} días` · **Sesiones totales:** `{f_stats.get('total_sessions', 0)}`",
                f"• **Zenith:** `{len(pending)}` tareas pendientes · `{len(exams)}` exámenes próximos"
            ]
            if exams:
                lines.append("\n**Próximos exámenes:**")
                for ex in exams[:4]:
                    lines.append(f"• 📝 **{ex.get('titulo') or ex.get('title', 'Examen')}** ({ex.get('asignatura') or ex.get('subject', '')}) — {ex.get('fecha') or ex.get('date', '')}")
            return "🍅 **Evo Focus & Zenith Studio:**\n\n" + "\n".join(lines)

        if action_name == "ai_council_ask":
            verdict = result.get("verdict") or result.get("master_verdict") or ""
            seats = result.get("opinions") or result.get("seats") or []
            if conversation_mode:
                return verdict[:400] if verdict else "El Consejo Multi-IA ha completado su deliberación."
            parts = []
            for s in seats:
                body = s.get("reply") or s.get("content") or s.get("text") or ""
                if body:
                    parts.append(f"• {s.get('icon', '◆')} **{s.get('label', s.get('seat_id', 'IA'))}** *({s.get('role', '')})*: {str(body).strip()}")
            out = f"**Consejo Multi-IA — Veredicto del Juez Maestro:**\n\n{verdict or 'Sin síntesis final.'}"
            if parts:
                out += "\n\n---\n**Aportaciones de la mesa:**\n" + "\n".join(parts)
            return out

        if action_name == "ai_debate_match":
            winner = result.get("winner", "N/D")
            s_pro = result.get("score_pro", 0)
            s_con = result.get("score_con", 0)
            verdict = result.get("verdict_markdown") or ""
            if conversation_mode:
                return f"Debate terminado. Ganador: equipo {winner}, {s_pro} a {s_con} puntos."
            return f"**Modo Debate — Ganador: {winner}** (A Favor `{s_pro}` · En Contra `{s_con}`)\n\n{verdict}"

        # =========================================================================
        # 37. FORMATEADOR INTELIGENTE UNIVERSAL PARA CUALQUIER ACCIÓN DEL SISTEMA
        # =========================================================================
        # Garantiza que el 100% de las 347 acciones que devuelvan datos muestren
        # siempre la información encontrada al usuario de forma clara y visual.
        if isinstance(result, dict) and result.get("status") == "ok":
            data_keys = [k for k in result.keys() if k not in ("status", "action")]
            if data_keys:
                clean_title = action_name.replace("_", " ").capitalize()
                
                # Caso simple: solo hay un mensaje informativo de texto
                if len(data_keys) == 1 and "message" in data_keys:
                    msg = str(result["message"]).strip()
                    if conversation_mode:
                        return msg
                    return f"ℹ️ **{clean_title}:**\n\n{msg}"

                lines = []
                summary_items = []
                for k in data_keys:
                    v = result[k]
                    k_title = k.replace("_", " ").capitalize()
                    if isinstance(v, list):
                        if not v:
                            lines.append(f"• **{k_title}**: *Sin elementos*")
                        else:
                            lines.append(f"• **{k_title} ({len(v)}):**")
                            for item in v[:8]:
                                if isinstance(item, dict):
                                    sub_str = ", ".join([f"**{sk.replace('_', ' ').capitalize()}**: {sv}" for sk, sv in list(item.items())[:3]])
                                    lines.append(f"  - {sub_str}")
                                else:
                                    lines.append(f"  - `{item}`" if len(str(item)) < 50 else f"  - {item}")
                            if len(v) > 8:
                                lines.append(f"  *... y {len(v)-8} elementos más.*")
                            summary_items.append(f"{len(v)} {k.replace('_', ' ')}")
                    elif isinstance(v, dict):
                        lines.append(f"• **{k_title}:**")
                        for sk, sv in list(v.items())[:6]:
                            lines.append(f"  - **{sk.replace('_', ' ').capitalize()}**: {sv}")
                        summary_items.append(f"{k.replace('_', ' ')}")
                    elif v is not None and str(v).strip():
                        v_str = str(v).strip()
                        lines.append(f"• **{k_title}**: {v_str}")
                        if len(summary_items) < 3 and len(v_str) < 40:
                            summary_items.append(f"{k_title.lower()} {v_str}")

                if lines:
                    if conversation_mode:
                        if summary_items:
                            return f"Información de {clean_title}: {', '.join(summary_items[:3])}."
                        return f"He obtenido los datos de {clean_title} correctamente."
                    return f"📊 **{clean_title}:**\n\n" + "\n".join(lines)

        return None

    def process_user_input(
        self,
        user_text: str,
        status_callback: Optional[Callable[[str], None]] = None,
        action_callback: Optional[Callable[[str, Dict[str, Any], Dict[str, Any]], None]] = None,
        conversation_mode: bool = False
    ) -> Dict[str, Any]:
        """
        Procesa la petición del usuario:
        1. Intenta coincidencia determinista ultrarrápida (0ms, 0 tokens).
        2. Si no coincide, invoca OpenRouter con catálogo compacto (<400 tokens)
           y fallback automático a modelos gratuitos ante error 402/429.
        3. Ejecuta las acciones en el ordenador y sintetiza los resultados.
        """
        if status_callback:
            status_callback("Procesando...")

        # 1. Comprobación rápida determinista
        fast_match = self.try_match_fast_intent(user_text)

        thought = ""
        actions_to_run = []
        reply = "Acción procesada."
        ui_command = None
        # Registrar siempre el mensaje del usuario para mantener paridad user/assistant
        self.conversation_history.append({"role": "user", "content": user_text})

        if fast_match:
            thought = fast_match.get("thought", "")
            actions_to_run = fast_match.get("actions", [])
            reply = fast_match.get("reply", "Acción realizada.")
            ui_command = fast_match.get("ui_command")
        else:
            # Prepara catálogo optimizado para la consulta (< 400 tokens)
            dynamic_catalog = get_actions_prompt_summary(user_text)
            current_system_prompt = SYSTEM_PROMPT_TEMPLATE.format(
                total_actions=len(ACTION_REGISTRY),
                actions_catalog=dynamic_catalog
            )

            # Prepara mensajes para la API limitando historial a los últimos 4 mensajes
            messages = [{"role": "system", "content": current_system_prompt}]
            try:
                from evo.engines import extras as extras_engine
                mem_block = extras_engine.get_memory_prompt_block()
                if mem_block:
                    messages.append({"role": "system", "content": mem_block})
            except Exception:
                pass
            if conversation_mode:
                messages.append({
                    "role": "system",
                    "content": "⚡ MODO CONVERSACIÓN VOCAL: Responde en 1 o máximo 2 oraciones breves y directas."
                })
            
            # Limitar historial y truncar mensajes largos de asistente
            compact_history = []
            for msg in self.conversation_history[-4:]:
                c = msg["content"]
                if msg["role"] == "assistant" and len(c) > 250:
                    c = c[:240] + "..."
                compact_history.append({"role": msg["role"], "content": c})
            messages.extend(compact_history)

            target_model = getattr(self, "actual_model", self.model.replace("google-ai/", ""))
            call_kwargs = {
                "model": target_model,
                "messages": messages,
                "temperature": 0.1,
                "max_tokens": 900 if conversation_mode else 1500
            }

            def _extract_choice_text(resp_obj) -> str:
                if not getattr(resp_obj, "choices", None):
                    raise ValueError("El modelo devolvió una respuesta sin opciones.")
                msg_obj = resp_obj.choices[0].message
                txt = getattr(msg_obj, "content", None) or ""
                if not txt.strip():
                    extra = getattr(msg_obj, "model_extra", None) or {}
                    reasoning = (
                        getattr(msg_obj, "reasoning", None)
                        or getattr(msg_obj, "reasoning_content", None)
                        or extra.get("reasoning")
                        or extra.get("reasoning_content")
                        or ""
                    )
                    if reasoning and "{" in str(reasoning) and "}" in str(reasoning):
                        txt = str(reasoning)
                return re.sub(r"<(?:think|thought)>[\s\S]*?</(?:think|thought)>", "", txt, flags=re.DOTALL).strip()

            parsed = None
            try:
                # Intentar primero con response_format json_object si el modelo lo admite
                try:
                    call_kwargs["response_format"] = {"type": "json_object"}
                    response = self.client.chat.completions.create(**call_kwargs)
                except Exception:
                    # Ante cualquier error de validación, esquema, o string no terminado provocado
                    # por el proxy del proveedor con response_format, reintentar de inmediato sin él
                    call_kwargs.pop("response_format", None)
                    response = self.client.chat.completions.create(**call_kwargs)

                raw_content = _extract_choice_text(response)
                parsed = self._extract_and_repair_json(raw_content)

            except Exception as e:
                err_str = str(e)
                err_lower = f"{type(e).__name__}: {err_str}".lower()
                transient_terms = (
                    "402", "credits", "limit", "429", "404", "not found",
                    "500", "502", "503", "unavailable", "high demand", "overloaded",
                    "temporal", "timeout", "timed out", "connection"
                )
                if any(term in err_lower for term in transient_terms):
                    fallback_candidates = [
                        "google-ai/gemini-3.5-flash-lite",
                        "google-ai/gemini-flash-lite-latest",
                        "google-ai/gemini-3-flash-preview",
                        "nvidia/nemotron-3-ultra-550b-a55b:free",
                        "openrouter/free",
                    ] + [m for m in config.AVAILABLE_MODELS if m not in (
                        "google-ai/gemini-3.5-flash-lite",
                        "google-ai/gemini-flash-lite-latest",
                        "google-ai/gemini-3-flash-preview",
                        "nvidia/nemotron-3-ultra-550b-a55b:free",
                        "openrouter/free",
                    )]
                    tried = {self.model}
                    call_kwargs.pop("response_format", None)
                    for fb_model in fallback_candidates:
                        if fb_model in tried or len(tried) >= 4:
                            continue
                        tried.add(fb_model)
                        try:
                            fb_low = fb_model.lower()
                            if fb_low.startswith("google-ai/") or fb_low.startswith("gemini-"):
                                fb_client = OpenAI(
                                    base_url=config.GOOGLE_AI_BASE_URL,
                                    api_key=config.GOOGLE_AI_API_KEY or "unconfigured",
                                    timeout=config.LLM_TIMEOUT_SEC,
                                    max_retries=config.LLM_MAX_RETRIES
                                )
                                fb_actual = fb_model.replace("google-ai/", "")
                            else:
                                fb_client = OpenAI(
                                    base_url=config.OPENROUTER_BASE_URL,
                                    api_key=config.OPENROUTER_API_KEY or "unconfigured",
                                    timeout=config.LLM_TIMEOUT_SEC,
                                    max_retries=config.LLM_MAX_RETRIES
                                )
                                fb_actual = fb_model
                            call_kwargs["model"] = fb_actual
                            response = fb_client.chat.completions.create(**call_kwargs)
                            raw_content = _extract_choice_text(response)
                            parsed = self._extract_and_repair_json(raw_content)
                            break
                        except Exception:
                            continue

                if parsed is None:
                    if self.conversation_history and self.conversation_history[-1].get("role") == "user":
                        self.conversation_history.pop()
                    if any(term in err_lower for term in ("402", "credits", "limit", "429", "503", "unavailable", "overloaded", "timeout", "timed out")):
                        return {
                            "thought": "Aviso de proveedor",
                            "actions": [],
                            "reply": "⚠️ El modelo seleccionado no dispone de créditos suficientes o está temporalmente saturado. Te recomiendo seleccionar **Nemotron Ultra 550B (Gratis)** o **Gemini Flash Lite** en el selector superior para continuar sin límites.",
                            "error": True
                        }
                    return {
                        "thought": "Error de comunicación",
                        "actions": [],
                        "reply": f"⚠️ No se pudo obtener respuesta del modelo ({self.model}): {err_str}",
                        "error": True
                    }

            if not isinstance(parsed, dict):
                if isinstance(parsed, list):
                    parsed = {"actions": parsed}
                else:
                    parsed = {"reply": str(parsed)}

            thought = parsed.get("thought", "") if isinstance(parsed, dict) else ""
            raw_actions = parsed.get("actions", []) if isinstance(parsed, dict) else []
            if isinstance(raw_actions, dict):
                actions_to_run = [raw_actions]
            elif isinstance(raw_actions, list):
                actions_to_run = raw_actions
            else:
                actions_to_run = []

            reply = parsed.get("reply", "Acción procesada.") if isinstance(parsed, dict) else "Acción procesada."

        executed_results = []
        data_fetching_occurred = False

        # Si hay acciones que ejecutar
        if actions_to_run:
            # Sanitizar y expandir si alguna acción contiene subcomandos compuestos en app_name_or_path
            expanded_actions = []
            for act in actions_to_run:
                if isinstance(act, dict):
                    act_name = act.get("name") or act.get("action") or act.get("tool") or ""
                    act_args = act.get("args") or act.get("parameters") or {}
                    if act_name == "app_launch" and isinstance(act_args, dict):
                        raw_app = str(act_args.get("app_name_or_path", "")).strip()
                        if self.has_multiple_intents(raw_app):
                            compound = self.resolve_compound_command(raw_app)
                            if compound and compound.get("actions"):
                                expanded_actions.extend(compound["actions"])
                                continue
                expanded_actions.append(act)
            actions_to_run = expanded_actions

            for act in actions_to_run:
                act_name = None
                act_args = {}

                if isinstance(act, str):
                    act_name = act.strip()
                elif isinstance(act, dict):
                    act_name = act.get("name") or act.get("action") or act.get("tool") or act.get("function")
                    raw_args = act.get("args") or act.get("parameters") or act.get("arguments")

                    # Soporte para formato de clave única: {"keyboard_type_text": {"text": "hola"}}
                    if not act_name and len(act) == 1:
                        k = list(act.keys())[0]
                        if k in ACTION_REGISTRY or k.lower() in ACTION_REGISTRY or (k.lower() in getattr(actions, 'ACTION_ALIASES', {})):
                            act_name = k
                            raw_args = act[k]

                    # Soporte para argumentos planos: {"name": "keyboard_type_text", "text": "hola"}
                    if raw_args is None:
                        raw_args = {k: v for k, v in act.items() if k not in ("name", "action", "tool", "function", "thought", "reply", "args", "parameters", "arguments")}

                    if isinstance(raw_args, dict):
                        act_args = raw_args
                    elif isinstance(raw_args, str):
                        try:
                            loaded_args = json.loads(raw_args)
                            if isinstance(loaded_args, dict):
                                act_args = loaded_args
                        except Exception:
                            act_args = {}

                # Si no hay nombre de acción válido o no es string, saltar de forma segura
                if not act_name or not isinstance(act_name, str):
                    continue

                act_name = act_name.strip()
                clean_act = act_name.lower()
                if clean_act in ACTION_ALIASES:
                    act_name = ACTION_ALIASES[clean_act]
                else:
                    for reg_key in ACTION_REGISTRY:
                        if reg_key.lower() == clean_act:
                            act_name = reg_key
                            break

                if status_callback:
                    status_callback(f"Ejecutando: {act_name}...")

                if act_name == "ai_set_model":
                    m_target = act_args.get("model_name", "")
                    if m_target:
                        self.set_model(m_target)
                    result = {
                        "status": "ok",
                        "nuevo_modelo": self.model,
                        "provider": getattr(self, "active_provider", "openrouter"),
                        "message": f"Modelo cambiado a {self.model}."
                    }
                else:
                    try:
                        result = execute_action(act_name, **act_args)
                    except Exception as exc:
                        result = {
                            "status": "error",
                            "action": act_name,
                            "error_type": type(exc).__name__,
                            "message": str(exc)
                        }

                executed_results.append({
                    "action": act_name,
                    "args": act_args,
                    "result": result
                })

                if action_callback:
                    action_callback(act_name, act_args, result)

                # Identifica si fue una acción de consulta de datos (excluyendo ejecuciones puras)
                pure_actuations = {
                    "net_open_url", "net_web_search", "app_launch", "app_close", "app_kill",
                    "keyboard_type_text", "keyboard_press_key", "keyboard_hotkey",
                    "system_wait_seconds", "mouse_click", "mouse_double_click", "mouse_move",
                    "mouse_scroll", "win_minimize_all", "win_screenshot", "time_set_timer",
                    "time_set_alarm", "clipboard_copy_text", "system_lock_workstation",
                    "system_shutdown", "system_restart", "system_sleep", "system_empty_recycle_bin",
                    "media_play_pause", "media_next_track", "media_prev_track", "media_volume_mute",
                    "media_volume_up", "media_volume_down", "remote_mobile_qr", "ai_set_model"
                }
                if act_name not in pure_actuations:
                    if act_name.startswith((
                        "news_", "weather_", "time_", "info_", "finance_", "crypto_",
                        "file_", "folder_", "search_", "sys_", "hw_", "net_", "astro_", "zenith_",
                        "clipboard_", "todo_", "media_get"
                    )):
                        data_fetching_occurred = True
                    elif isinstance(result, dict) and any(k not in ("status", "message", "action") for k in result.keys()):
                        data_fetching_occurred = True

        # Formatear o sintetizar resultados de las acciones ejecutadas
        if executed_results:
            formatted_replies = []
            for item in executed_results:
                act_name = item.get("action", "")
                act_args = item.get("args", {})
                act_res = item.get("result", {})
                fmt = self._format_action_result(act_name, act_args, act_res, conversation_mode=conversation_mode)
                if fmt:
                    formatted_replies.append(fmt)

            # Comprobar si la respuesta previa era un placeholder temporal que deba ser reemplazado
            is_placeholder = (
                any(reply.strip().startswith(prefix) for prefix in [
                    "Obteniendo", "Consultando", "Rastreando", "Buscando", "Calculando",
                    "Abriendo", "Cerrando", "Acción procesada", "Acción realizada", "Listo", "Procesando"
                ])
                or len(reply.strip()) < 45
            )

            if formatted_replies:
                if is_placeholder:
                    reply = "\n\n".join(formatted_replies)
                else:
                    reply = f"{reply}\n\n" + "\n\n".join(formatted_replies)
            elif data_fetching_occurred and is_placeholder:
                if status_callback:
                    status_callback("Sintetizando información...")
                try:
                    target_model = getattr(self, "actual_model", self.model.replace("google-ai/", ""))
                    prompt_synthesis = (
                        f"Petición del usuario: \"{user_text}\"\n\n"
                        f"Resultados de las acciones ejecutadas en el sistema (JSON):\n"
                        f"{json.dumps(executed_results, ensure_ascii=False, indent=2)}\n\n"
                        f"INSTRUCCIÓN: Presenta o resume los datos anteriores al usuario en lenguaje natural de forma clara, directa, amable y bien estructurada en Markdown en español. No pidas que el usuario repita la orden ni digas que necesitas datos, pues los datos ya los tienes aquí."
                    )
                    synth_messages = [
                        {"role": "system", "content": "Eres Evo, Asistente de Escritorio AI. Responde en español presentando los datos obtenidos de forma concisa, clara y útil en Markdown."},
                        {"role": "user", "content": prompt_synthesis}
                    ]
                    synth_resp = self.client.chat.completions.create(
                        model=target_model,
                        messages=synth_messages,
                        temperature=0.2,
                        max_tokens=400 if conversation_mode else 1000
                    )
                    s_raw = (synth_resp.choices[0].message.content or "") if getattr(synth_resp, "choices", None) else ""
                    s_clean = re.sub(r'<(?:think|thought)>[\s\S]*?</(?:think|thought)>', '', s_raw, flags=re.DOTALL).strip()
                    if s_clean:
                        reply = s_clean
                    else:
                        raise ValueError("Respuesta de síntesis vacía")
                except Exception as synth_err:
                    universal_lines = []
                    for it in executed_results:
                        res_data = it.get("result", {})
                        if isinstance(res_data, dict):
                            for k, v in res_data.items():
                                if k not in ("status", "message") and v is not None:
                                    universal_lines.append(f"• **{str(k).replace('_', ' ').capitalize()}**: {v}")
                    if universal_lines:
                        reply = "📊 **Datos obtenidos:**\n\n" + "\n".join(universal_lines[:15])

        # Registrar en el historial de la conversación
        self.conversation_history.append({"role": "assistant", "content": reply})

        if status_callback:
            status_callback("Listo")

        return {
            "thought": thought,
            "actions": executed_results,
            "reply": reply,
            "ui_command": ui_command,
            "error": False
        }
