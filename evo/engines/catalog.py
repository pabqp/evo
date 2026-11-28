"""
Módulo de Catálogo, Descubrimiento y Resolución Inteligente de Aplicaciones Instaladas en Windows.
Escanea todas las aplicaciones del equipo (StartApps, Accesos directos .lnk, Registro App Paths,
herramientas estándar y protocolos) y realiza cotejo difuso (fuzzy matching) tolerante a erratas
fonéticas, abreviaciones y nombres parciales (ej: 'bloo de notas' -> 'Bloc de notas').
"""

import os
import re
import time
import json
import glob
import difflib
import subprocess
import unicodedata
from typing import Dict, Any, List, Optional, Tuple

_GLOBAL_APP_CATALOG = None
_LAST_CATALOG_SCAN = 0.0
from evo import config

CATALOG_CACHE_TTL = config.CATALOG_CACHE_TTL


def normalize_str(text: str) -> str:
    """Normaliza texto eliminando acentos, mayúsculas y caracteres no alfanuméricos."""
    if not text:
        return ""
    text = text.lower().strip()
    text = unicodedata.normalize('NFD', text)
    text = "".join(c for c in text if unicodedata.category(c) != 'Mn')
    text = re.sub(r'[^a-z0-9\s]', ' ', text)
    return " ".join(text.split())


class AppCatalog:
    def __init__(self):
        self.apps: List[Dict[str, Any]] = []
        self.scan_and_index()

    def scan_and_index(self):
        """Descubre y categoriza todas las aplicaciones instaladas en el sistema."""
        seen_targets = set()
        apps_list = []

        # 1. StartApps de Windows (UWP, Store y aplicaciones tradicionales registradas en Inicio)
        try:
            p = subprocess.run(
                ['powershell', '-NoProfile', '-NonInteractive', '-Command', 'Get-StartApps | ConvertTo-Json'],
                capture_output=True, text=True, errors="replace",
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), timeout=8
            )
            if p.returncode == 0 and p.stdout.strip():
                raw = json.loads(p.stdout)
                if isinstance(raw, dict):
                    raw = [raw]
                for item in raw:
                    name = item.get("Name", "").strip()
                    app_id = item.get("AppID", "").strip()
                    if not name or not app_id:
                        continue
                    if app_id in seen_targets:
                        continue
                    seen_targets.add(app_id)

                    norm = normalize_str(name)
                    aliases = [norm]
                    # Acrónimo para nombres de más de una palabra (ej: "visual studio code" -> "vsc")
                    words = norm.split()
                    if len(words) > 1:
                        aliases.append("".join(w[0] for w in words))

                    apps_list.append({
                        "name": name,
                        "norm_name": norm,
                        "target": app_id,
                        "type": "start_app",
                        "aliases": aliases
                    })
        except Exception:
            pass

        # 2. Accesos directos (.lnk) en Menú de Inicio y Escritorio
        shortcut_dirs = [
            r'C:\ProgramData\Microsoft\Windows\Start Menu\Programs\**\*.lnk',
            os.path.expanduser('~') + r'\AppData\Roaming\Microsoft\Windows\Start Menu\Programs\**\*.lnk',
            os.path.expanduser('~') + r'\Desktop\*.lnk',
            r'C:\Users\Public\Desktop\*.lnk'
        ]
        for pattern in shortcut_dirs:
            try:
                for lnk in glob.glob(pattern, recursive=True):
                    base = os.path.basename(lnk)
                    if base.lower().endswith(".lnk"):
                        base = base[:-4]
                    if any(noise in base.lower() for noise in ("desinstalar", "uninstall", "help", "manual", "license", "leeme", "readme")):
                        continue
                    norm = normalize_str(base)
                    if lnk in seen_targets or norm in [a["norm_name"] for a in apps_list]:
                        continue
                    seen_targets.add(lnk)

                    aliases = [norm]
                    words = norm.split()
                    if len(words) > 1:
                        aliases.append("".join(w[0] for w in words))

                    apps_list.append({
                        "name": base,
                        "norm_name": norm,
                        "target": lnk,
                        "type": "shortcut",
                        "aliases": aliases
                    })
            except Exception:
                pass

        # 3. Registro de Windows (App Paths)
        try:
            import winreg
            for root in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
                sub = r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths"
                try:
                    with winreg.OpenKey(root, sub) as key:
                        for i in range(winreg.QueryInfoKey(key)[0]):
                            subk_name = winreg.EnumKey(key, i)
                            base_app = subk_name.lower().replace(".exe", "").strip()
                            norm = normalize_str(base_app)
                            with winreg.OpenKey(key, subk_name) as appk:
                                exe_path, _ = winreg.QueryValueEx(appk, "")
                                if exe_path and os.path.exists(exe_path) and exe_path not in seen_targets:
                                    seen_targets.add(exe_path)
                                    apps_list.append({
                                        "name": base_app.capitalize(),
                                        "norm_name": norm,
                                        "target": exe_path,
                                        "type": "executable",
                                        "aliases": [norm, base_app]
                                    })
                except Exception:
                    pass
        except Exception:
            pass

        # 4. Enriquecimiento de herramientas nativas de Windows, protocolos y alias fonéticos
        BUILTIN_ENRICHMENTS = [
            {
                "keys": ["bloc de notas", "notepad"],
                "name": "Bloc de notas",
                "target": "notepad.exe",
                "type": "command",
                "aliases": [
                    "bloc de notas", "bloc notas", "bloc", "notepad", "notepad exe",
                    "cuaderno de notas", "bloo de notas", "bloque de notas", "blocdenotas"
                ]
            },
            {
                "keys": ["calculadora", "calc"],
                "name": "Calculadora",
                "target": "calc.exe",
                "type": "command",
                "aliases": ["calculadora", "calc", "calculator", "calc exe", "calculador", "calculo"]
            },
            {
                "keys": ["visual studio code", "code", "vscode"],
                "name": "Visual Studio Code",
                "target": "vscode:",
                "type": "protocol",
                "aliases": ["visual studio code", "visual studio", "vscode", "vs code", "code", "visual", "vsc", "editor de codigo"]
            },
            {
                "keys": ["explorador de archivos", "explorer", "ele xplorador de archivos", "ele xplorador"],
                "name": "Explorador de archivos",
                "target": "explorer.exe shell:MyComputerFolder",
                "type": "command",
                "aliases": [
                    "explorador de archivos", "explorador", "carpetas", "mis archivos", "archivos",
                    "explorer", "explorer exe", "disco", "ele xplorador de archivos", "ele xplorador",
                    "el explorador de archivos", "el explorador", "este equipo", "mi pc"
                ]
            },
            {
                "keys": ["administrador de tareas", "taskmgr"],
                "name": "Administrador de tareas",
                "target": "taskmgr.exe",
                "type": "command",
                "aliases": ["administrador de tareas", "taskmgr", "task manager", "administrador tareas", "adm de tareas"]
            },
            {
                "keys": ["terminal", "windows terminal"],
                "name": "Terminal",
                "target": "wt.exe",
                "type": "command",
                "aliases": ["terminal", "windows terminal", "wt", "wt exe", "consola terminal"]
            },
            {
                "keys": ["simbolo del sistema", "cmd"],
                "name": "Símbolo del sistema",
                "target": "cmd.exe",
                "type": "command",
                "aliases": ["simbolo del sistema", "cmd", "cmd exe", "consola", "command prompt", "simbolo de sistema", "linea de comandos"]
            },
            {
                "keys": ["paint", "mspaint"],
                "name": "Paint",
                "target": "mspaint.exe",
                "type": "command",
                "aliases": ["paint", "mspaint", "dibujo", "paint exe", "pintar"]
            },
            {
                "keys": ["herramienta recortes", "recortes", "snipping tool"],
                "name": "Herramienta Recortes",
                "target": "snippingtool.exe",
                "type": "command",
                "aliases": ["herramienta recortes", "recortes", "snipping tool", "captura de pantalla", "recorte"]
            },
            {
                "keys": ["configuracion", "settings"],
                "name": "Configuración",
                "target": "ms-settings:",
                "type": "protocol",
                "aliases": ["configuracion", "settings", "ajustes", "panel de configuracion", "ms settings"]
            },
            {
                "keys": ["panel de control", "control panel"],
                "name": "Panel de control",
                "target": "control.exe",
                "type": "command",
                "aliases": ["panel de control", "control panel", "panel control"]
            },
            {
                "keys": ["whatsapp"],
                "name": "WhatsApp",
                "target": "whatsapp:",
                "type": "protocol",
                "aliases": ["whatsapp", "wasap", "guasap", "wpp", "whatssap", "guasa"]
            },
            {
                "keys": ["discord"],
                "name": "Discord",
                "target": "discord:",
                "type": "protocol",
                "aliases": ["discord", "discor", "discort", "discordia"]
            },
            {
                "keys": ["spotify"],
                "name": "Spotify",
                "target": "spotify:",
                "type": "protocol",
                "aliases": ["spotify", "espotifai", "spoty", "spoti", "espoty"]
            },
            {
                "keys": ["telegram"],
                "name": "Telegram",
                "target": "tg:",
                "type": "protocol",
                "aliases": ["telegram", "telegran", "tg"]
            },
            {
                "keys": ["obsidian"],
                "name": "Obsidian",
                "target": "obsidian:",
                "type": "protocol",
                "aliases": ["obsidian", "obsidiam", "opzidian", "obcidiana", "notas obsidian"]
            },
            {
                "keys": ["brave"],
                "name": "Brave",
                "target": "brave.exe",
                "type": "command",
                "aliases": ["brave", "brave browser", "navegador brave", "navegador"]
            },
            {
                "keys": ["tor browser", "tor"],
                "name": "Tor Browser",
                "target": "tor browser",
                "type": "start_app",
                "aliases": ["tor browser", "tor", "navegador tor"]
            },
            {
                "keys": ["chatgpt"],
                "name": "ChatGPT",
                "target": "chatgpt",
                "type": "start_app",
                "aliases": ["chatgpt", "chat gpt", "openai"]
            },
            {
                "keys": ["obs studio", "obs"],
                "name": "OBS Studio",
                "target": "obs studio",
                "type": "start_app",
                "aliases": ["obs studio", "obs", "stream", "grabador"]
            },
            {
                "keys": ["raycast"],
                "name": "Raycast",
                "target": "raycast",
                "type": "start_app",
                "aliases": ["raycast"]
            },
            {
                "keys": ["localsend"],
                "name": "LocalSend",
                "target": "localsend",
                "type": "start_app",
                "aliases": ["localsend", "local send"]
            },
            {
                "keys": ["descargas", "downloads"],
                "name": "Descargas",
                "target": "explorer.exe shell:Downloads",
                "type": "command",
                "aliases": ["descargas", "mis descargas", "carpeta de descargas", "carpeta descargas", "downloads", "ver descargas"]
            },
            {
                "keys": ["documentos", "documents"],
                "name": "Documentos",
                "target": "explorer.exe shell:Personal",
                "type": "command",
                "aliases": ["documentos", "mis documentos", "carpeta de documentos", "carpeta documentos", "documents", "ver documentos"]
            },
            {
                "keys": ["imagenes", "fotos", "pictures"],
                "name": "Imágenes",
                "target": "explorer.exe shell:My Pictures",
                "type": "command",
                "aliases": ["imagenes", "mis imagenes", "fotos", "mis fotos", "carpeta de imagenes", "carpeta imagenes", "pictures", "ver fotos", "ver imagenes"]
            },
            {
                "keys": ["musica", "music"],
                "name": "Música",
                "target": "explorer.exe shell:My Music",
                "type": "command",
                "aliases": ["musica", "mi musica", "carpeta de musica", "music"]
            },
            {
                "keys": ["videos"],
                "name": "Vídeos",
                "target": "explorer.exe shell:My Video",
                "type": "command",
                "aliases": ["videos", "mis videos", "carpeta de videos"]
            },
            {
                "keys": ["papelera", "papelera de reciclaje", "recycle bin"],
                "name": "Papelera de reciclaje",
                "target": "explorer.exe shell:RecycleBinFolder",
                "type": "command",
                "aliases": ["papelera", "papelera de reciclaje", "la papelera", "recycle bin", "trash", "ver papelera"]
            },
            {
                "keys": ["escritorio", "desktop"],
                "name": "Escritorio",
                "target": "explorer.exe shell:Desktop",
                "type": "command",
                "aliases": ["escritorio", "mi escritorio", "carpeta escritorio", "desktop"]
            },
            {
                "keys": ["camara", "camera"],
                "name": "Cámara",
                "target": "microsoft.windows.camera:",
                "type": "protocol",
                "aliases": ["camara", "camera", "webcam"]
            },
            {
                "keys": ["reloj", "clock"],
                "name": "Reloj",
                "target": "ms-clock:",
                "type": "protocol",
                "aliases": ["reloj", "alarmas", "temporizador reloj", "clock"]
            },
            {
                "keys": ["calendario", "calendar"],
                "name": "Calendario",
                "target": "outlookcal:",
                "type": "protocol",
                "aliases": ["calendario", "agenda", "calendar"]
            }
        ]

        # Inyectar o fusionar enriquecimientos con la lista de apps descubiertas
        for enh in BUILTIN_ENRICHMENTS:
            matched_existing = None
            for key in enh["keys"]:
                for app in apps_list:
                    anorm = app["norm_name"]
                    if not anorm:
                        continue
                    if anorm == key or (len(key) >= 5 and re.search(rf'\b{re.escape(key)}\b', anorm)):
                        matched_existing = app
                        break
                if matched_existing:
                    break

            if matched_existing:
                # Actualizar target y type preferente si el enriquecimiento define uno específico (ej: explorer.exe shell:MyComputerFolder)
                if enh.get("target"):
                    matched_existing["target"] = enh["target"]
                if enh.get("type"):
                    matched_existing["type"] = enh["type"]
                for al in enh["aliases"]:
                    norm_al = normalize_str(al)
                    if norm_al not in matched_existing["aliases"]:
                        matched_existing["aliases"].append(norm_al)
            else:
                apps_list.append({
                    "name": enh["name"],
                    "norm_name": normalize_str(enh["name"]),
                    "target": enh["target"],
                    "type": enh["type"],
                    "aliases": [normalize_str(a) for a in enh["aliases"]]
                })

        self.apps = apps_list

    def find_best_app(self, raw_query: str) -> Optional[Tuple[Dict[str, Any], float, bool]]:
        """
        Coteja la petición del usuario contra todas las aplicaciones instaladas.
        Devuelve (app_dict, match_score, is_corrected) o None si no hay coincidencia fiable.
        """
        if not raw_query or not str(raw_query).strip():
            return None

        # Limpieza inicial de la consulta
        q = normalize_str(raw_query)

        # Consultas de visualización de datos o tareas que NO deben resolverse como lanzamiento de app
        view_only_keywords = {
            "notas", "mis notas", "ver notas", "mostrar notas", "listar notas", "leer notas",
            "tareas", "mis tareas", "ver tareas", "mostrar tareas", "listar tareas", "lista de tareas",
            "procesos", "mis procesos", "ver procesos", "mostrar procesos", "procesos activos",
            "calendario", "ver calendario", "mostrar calendario",
            "portapapeles", "ver portapapeles", "mostrar portapapeles", "leer portapapeles"
        }
        if q in view_only_keywords:
            return None

        # Quitar prefijos y conectores comunes ("abre la aplicacion de bloo de notas" -> "bloo de notas")
        for noise in [
            "la aplicacion de", "la aplicacion del", "la aplicacion",
            "el programa de", "el programa del", "el programa",
            "la app de", "la app del", "la app",
            "el software de", "el software", "el juego de", "el juego",
            "carpeta de", "carpeta del", "la carpeta de", "carpeta",
            "aplicacion", "programa", "software", "app"
        ]:
            q = re.sub(rf'\b{noise}\b', '', q).strip()
        q = " ".join(q.split())
        if not q:
            return None

        if q in view_only_keywords:
            return None

        # 1. Coincidencia exacta con nombre normalizado o con cualquiera de sus alias
        for app in self.apps:
            if q == app["norm_name"] or q in app["aliases"]:
                is_corrected = (q != app["norm_name"])
                return (app, 1.0, is_corrected)

        # 2. Coincidencia por palabra completa (word boundary match)
        # Evita que "tor" coincida por error con "escritorio"
        for app in self.apps:
            app_words = app["norm_name"].split()
            if q in app_words:
                return (app, 0.98, True)
            for al in app["aliases"]:
                if q in al.split():
                    return (app, 0.97, True)

        # 3. Coincidencia de subcadena al inicio (prefijo)
        if len(q) >= 4:
            for app in self.apps:
                if app["norm_name"].startswith(q) or any(al.startswith(q) for al in app["aliases"]):
                    return (app, 0.94, True)

        # 4. Fuzzy Matching inteligente con cálculo de similitud Levenshtein/difflib
        best_app = None
        best_score = 0.0

        for app in self.apps:
            # Puntuación frente al nombre completo
            s_name = difflib.SequenceMatcher(None, q, app["norm_name"]).ratio()
            score = s_name

            # Puntuación frente a cada alias
            for al in app["aliases"]:
                s_al = difflib.SequenceMatcher(None, q, al).ratio()
                if s_al > score:
                    score = s_al

                # Comparación de palabras clave individuales (ej: "bloo" vs "bloc" en "bloo de notas")
                q_words = q.split()
                al_words = al.split()
                if len(q_words) == len(al_words) and len(q_words) > 1:
                    w_scores = [difflib.SequenceMatcher(None, qw, aw).ratio() for qw, aw in zip(q_words, al_words)]
                    avg_w = sum(w_scores) / len(w_scores)
                    if avg_w > score:
                        score = avg_w

            if score > best_score:
                best_score = score
                best_app = app

        # Umbral mínimo de confianza para evitar falsos positivos
        if best_app and best_score >= 0.78:
            return (best_app, best_score, True)

        return None

    def launch_app(self, raw_query: str) -> Dict[str, Any]:
        """
        Coteja la aplicación solicitada, determina cuál es y la abre en el sistema.
        Garantiza que errores tipográficos como 'bloo de notas' abran la app correcta,
        y redirige de forma segura comandos de consulta (ver notas, tareas, procesos) a sus acciones reales.
        """
        norm_q = normalize_str(raw_query or "")

        # Redirección de seguridad si un modelo envía consultas de datos a app_launch
        try:
            from evo.actions import core as actions
            if norm_q in ("notas", "mis notas", "ver notas", "mostrar notas", "listar notas", "leer notas"):
                return actions.execute_action("notes_list_all")
            if norm_q in ("tareas", "mis tareas", "ver tareas", "mostrar tareas", "listar tareas", "lista de tareas"):
                return actions.execute_action("todo_list_tasks")
            if norm_q in ("procesos", "mis procesos", "ver procesos", "mostrar procesos", "procesos activos"):
                return actions.execute_action("sys_process_list")
            if norm_q in ("calendario", "ver calendario", "mostrar calendario"):
                return actions.execute_action("time_calendar_month")
            if norm_q in ("portapapeles", "ver portapapeles", "mostrar portapapeles", "leer portapapeles"):
                return actions.execute_action("clipboard_get_text")
            if norm_q in ("aplicaciones", "ver aplicaciones", "aplicaciones instaladas", "programas instalados"):
                return actions.execute_action("app_list_installed")
        except Exception:
            pass

        match_result = self.find_best_app(raw_query)

        if not match_result:
            # Obtener sugerencias cercanas de la lista para orientar al usuario
            q_clean = normalize_str(raw_query)
            all_names = [a["name"] for a in self.apps]
            close = difflib.get_close_matches(q_clean, [normalize_str(n) for n in all_names], n=3, cutoff=0.4)
            suggestions = [n for n in all_names if normalize_str(n) in close][:3]
            sugg_str = f" ¿Quizás te refieres a alguna de estas: {', '.join(suggestions)}?" if suggestions else ""
            return {
                "status": "error",
                "query": raw_query,
                "message": f"No se ha encontrado ninguna aplicación instalada que coincida con '{raw_query}'.{sugg_str}"
            }

        app, score, is_corrected = match_result
        app_name = app["name"]
        target = app["target"]
        app_type = app.get("type", "start_app")

        success = False
        err_detail = ""

        try:
            import shutil as _shutil
            # Caso especial: Carpetas del sistema y comandos explorer con target explícito
            if target.startswith("explorer.exe") or "shell:" in target:
                subprocess.Popen(target, shell=True)
                success = True

            elif app_name.lower() in ("explorador de archivos", "explorador"):
                subprocess.Popen("explorer.exe shell:MyComputerFolder", shell=True)
                success = True

            # Caso especial: Terminal de Windows (wt.exe) con fallback a powershell.exe
            elif target == "wt.exe" or "wt.exe" in target:
                if _shutil.which("wt.exe"):
                    subprocess.Popen("wt.exe", shell=True)
                    success = True
                else:
                    subprocess.Popen("powershell.exe", shell=True)
                    success = True

            # Modo 1: Protocolo URI (whatsapp:, vscode:, spotify:, etc.)
            elif app_type == "protocol" or target.endswith(":"):
                proto = target.rstrip(":")
                proto_registered = False
                try:
                    import winreg
                    with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, proto):
                        proto_registered = True
                except Exception:
                    proto_registered = False
                if not proto_registered:
                    err_detail = f"El protocolo '{target}' ({app_name}) no está registrado en este equipo."
                else:
                    os.startfile(target)
                    success = True

            # Modo 2: StartApp de Windows (UWP o AppID)
            elif app_type == "start_app":
                if os.path.exists(target):
                    os.startfile(target)
                    success = True
                else:
                    # Validar existencia antes de lanzar vía shell:AppsFolder
                    ps_chk = subprocess.run(
                        ['powershell', '-NoProfile', '-NonInteractive', '-Command', f'(Get-StartApps | Where-Object {{ $_.AppID -eq "{target}" -or $_.Name -eq "{target}" }}).Count'],
                        capture_output=True, text=True, errors="replace",
                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), timeout=4
                    )
                    if ps_chk.returncode == 0 and ps_chk.stdout.strip().isdigit() and int(ps_chk.stdout.strip()) > 0:
                        os.startfile(f"shell:AppsFolder\\{target}")
                        success = True
                    else:
                        err_detail = f"La aplicación '{app_name}' no está instalada en AppsFolder."

            # Modo 3: Acceso directo (.lnk)
            elif app_type == "shortcut":
                if os.path.exists(target):
                    os.startfile(target)
                    success = True
                else:
                    err_detail = f"El acceso directo '{target}' no existe."

            # Modo 4: Ejecutable directo o comando del sistema (notepad.exe, calc.exe, etc.)
            elif app_type in ("command", "executable"):
                exe_part = target.split()[0].strip('"')
                if os.path.exists(exe_part) or _shutil.which(exe_part):
                    if " " in target:
                        subprocess.Popen(target, shell=True)
                    else:
                        os.startfile(target)
                    success = True
                else:
                    err_detail = f"El ejecutable '{exe_part}' no se encuentra en el sistema."

            else:
                if os.path.exists(target) or _shutil.which(target):
                    os.startfile(target)
                    success = True
                else:
                    err_detail = f"Objetivo '{target}' no encontrado."

        except Exception as ex:
            err_detail = str(ex)

        if not success:
            return {
                "status": "error",
                "app_name": app_name,
                "query": raw_query,
                "message": f"Error al iniciar {app_name}: {err_detail}"
            }

        # Intentar enfocar la ventana
        time.sleep(0.4)
        try:
            from evo.actions.input import activate_and_focus_window
            activate_and_focus_window(app_name)
        except Exception:
            pass

        if is_corrected and score < 0.99:
            msg = f"He detectado que te referías a '{app_name}' y la he abierto correctamente."
        else:
            msg = f"Aplicación abierta exitosamente: {app_name}"

        return {
            "status": "ok",
            "app_name": app_name,
            "query": raw_query,
            "target": target,
            "match_score": round(score, 3),
            "is_corrected": is_corrected,
            "message": msg
        }


def get_catalog() -> AppCatalog:
    """Obtiene la instancia global en caché del catálogo de aplicaciones."""
    global _GLOBAL_APP_CATALOG, _LAST_CATALOG_SCAN
    now = time.time()
    if _GLOBAL_APP_CATALOG is None or (now - _LAST_CATALOG_SCAN) > CATALOG_CACHE_TTL:
        _GLOBAL_APP_CATALOG = AppCatalog()
        _LAST_CATALOG_SCAN = now
    return _GLOBAL_APP_CATALOG
