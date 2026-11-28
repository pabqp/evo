"""
Módulo de automatización de Teclado, Ratón y Control Temporal para Windows.
Permite simular pulsaciones de teclas, escribir texto fluido, presionar atajos,
controlar el ratón y pausar la ejecución de cadenas de acciones.
Garantiza enlace directo con el escritorio interactivo real del usuario (WinSta0\\Default)
y enfoque automático de ventanas para que todo lo escrito se refleje realmente en pantalla.
"""

import time
import re
import ctypes
import threading
from typing import Dict, Any, List, Optional
import pyautogui
import pyperclip

# Configuración de seguridad de PyAutoGUI
pyautogui.FAILSAFE = False  # Evitar excepción si el cursor va a una esquina
pyautogui.PAUSE = 0.03      # Pausa ágil entre eventos de interfaz

from evo.actions.core import register_action, ACTION_REGISTRY

# Constantes de la API de Windows
INPUT_KEYBOARD = 1
KEYEVENTF_EXTENDEDKEY = 0x0001
KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_UNICODE = 0x0004
KEYEVENTF_SCANCODE = 0x0008

class KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ('wVk', ctypes.c_ushort),
        ('wScan', ctypes.c_ushort),
        ('dwFlags', ctypes.c_ulong),
        ('time', ctypes.c_ulong),
        ('dwExtraInfo', ctypes.POINTER(ctypes.c_ulong))
    ]

class INPUT(ctypes.Structure):
    _fields_ = [('type', ctypes.c_ulong), ('ki', KEYBDINPUT), ('padding', ctypes.c_ubyte * 8)]


# Mapeo de Virtual Key codes (VK) de Windows
VK_MAP = {
    "enter": 0x0D,
    "intro": 0x0D,
    "retorno": 0x0D,
    "return": 0x0D,
    "tab": 0x09,
    "tabulador": 0x09,
    "space": 0x20,
    "espacio": 0x20,
    "backspace": 0x08,
    "retroceso": 0x08,
    "borrar": 0x08,
    "esc": 0x1B,
    "escape": 0x1B,
    "delete": 0x2E,
    "supr": 0x2E,
    "suprimir": 0x2E,
    "up": 0x26,
    "arriba": 0x26,
    "down": 0x28,
    "abajo": 0x28,
    "left": 0x25,
    "izquierda": 0x25,
    "right": 0x27,
    "derecha": 0x27,
    "home": 0x24,
    "inicio": 0x24,
    "end": 0x23,
    "fin": 0x23,
    "pageup": 0x21,
    "repag": 0x21,
    "pagedown": 0x22,
    "avpag": 0x22,
    "capslock": 0x14,
    "bloq mayus": 0x14,
    "win": 0x5B,
    "windows": 0x5B,
    "ctrl": 0x11,
    "control": 0x11,
    "alt": 0x12,
    "shift": 0x10,
    "mayus": 0x10,
    "f1": 0x70, "f2": 0x71, "f3": 0x72, "f4": 0x73, "f5": 0x74, "f6": 0x75,
    "f7": 0x76, "f8": 0x77, "f9": 0x78, "f10": 0x79, "f11": 0x7A, "f12": 0x7B
}

KEY_TRANSLATIONS = {k: k for k in VK_MAP}
for esp, eng in [
    ("intro", "enter"), ("retorno", "enter"), ("espacio", "space"),
    ("barra espaciadora", "space"), ("escape", "esc"), ("supr", "delete"),
    ("suprimir", "delete"), ("retroceso", "backspace"), ("borrar", "backspace"),
    ("tabulador", "tab"), ("arriba", "up"), ("abajo", "down"),
    ("izquierda", "left"), ("derecha", "right"), ("inicio", "home"),
    ("fin", "end"), ("repag", "pageup"), ("avpag", "pagedown"),
    ("bloq mayus", "capslock"), ("tecla windows", "win"), ("windows", "win"),
    ("control", "ctrl"), ("mayus", "shift"), ("mayusculas", "shift")
]:
    KEY_TRANSLATIONS[esp] = eng


def run_on_user_desktop(fn, *args, **kwargs):
    """
    Ejecuta una función en un hilo dedicado conectado al escritorio interactivo real
    del usuario en Windows (WinSta0\\Default).
    Esto soluciona el problema de los procesos ejecutados como tareas en segundo plano
    cuyo escritorio por defecto no interactúa con el monitor del usuario.
    """
    result = [None]
    exception = [None]

    def _worker():
        try:
            user32 = ctypes.windll.user32
            h_desk = user32.OpenDesktopW("Default", 0, False, 0x1FF)
            if h_desk:
                user32.SetThreadDesktop(h_desk)
            result[0] = fn(*args, **kwargs)
        except Exception as e:
            exception[0] = e

    t = threading.Thread(target=_worker)
    t.start()
    t.join()

    if exception[0]:
        raise exception[0]
    return result[0]


def activate_and_focus_window(target_hint: str = "") -> Optional[str]:
    """
    Busca y enfoca con fuerza en primer plano la ventana correspondiente en el escritorio interactivo.
    Devuelve el título de la ventana enfocada o None si no se encontró.
    """
    if not target_hint or not str(target_hint).strip():
        return None

    def _focus_impl():
        from ctypes import wintypes
        user32 = ctypes.windll.user32
        target_clean = str(target_hint).lower().strip()
        if not target_clean:
            return None
        
        hint_aliases = {
            "whatsapp": ["whatsapp"],
            "bloc de notas": ["notepad", "bloc de notas", "sin título"],
            "notepad": ["notepad", "bloc de notas", "sin título"],
            "discord": ["discord"],
            "spotify": ["spotify"],
            "telegram": ["telegram"],
            "chrome": ["google chrome", "chrome"],
            "brave": ["brave"],
            "edge": ["edge", "microsoft edge"],
            "word": ["word"],
            "excel": ["excel"],
            "code": ["visual studio code", "code"]
        }
        search_terms = hint_aliases.get(target_clean, [target_clean])
        
        found_hwnd = None
        matched_title = ""
        WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)
        
        h_desk = user32.OpenDesktopW("Default", 0, False, 0x1FF)
        if h_desk:
            user32.SetThreadDesktop(h_desk)

        def enum_cb(hwnd, lparam):
            nonlocal found_hwnd, matched_title
            length = user32.GetWindowTextLengthW(hwnd)
            if length > 0:
                buf = ctypes.create_unicode_buffer(length + 1)
                user32.GetWindowTextW(hwnd, buf, length + 1)
                t = buf.value
                t_lower = t.lower()
                
                cls_buf = ctypes.create_unicode_buffer(256)
                user32.GetClassNameW(hwnd, cls_buf, 256)
                cls = cls_buf.value
                
                # Ignorar ventanas internas de soporte y no interactivas
                if any(x in cls for x in ("IME", "GDI+", "Hook", "OleDdeWndClass")):
                    return True
                
                for term in search_terms:
                    if term in t_lower:
                        found_hwnd = hwnd
                        matched_title = t
                        return False
            return True

        if h_desk:
            user32.EnumDesktopWindows(h_desk, WNDENUMPROC(enum_cb), 0)

        if found_hwnd:
            if user32.IsIconic(found_hwnd):
                user32.ShowWindow(found_hwnd, 9) # SW_RESTORE
            else:
                user32.ShowWindow(found_hwnd, 5) # SW_SHOW
            
            # Desbloquear SetForegroundWindow mediante tecla virtual Alt
            user32.keybd_event(0x12, 0, 0, 0)
            user32.BringWindowToTop(found_hwnd)
            user32.SetForegroundWindow(found_hwnd)
            user32.keybd_event(0x12, 0, 2, 0)
            time.sleep(0.2)
            return matched_title
        return None

    try:
        return run_on_user_desktop(_focus_impl)
    except Exception:
        return None


def send_unicode_string(text: str, interval: float = 0.025):
    """
    Envía texto carácter a carácter usando la API SendInput con KEYEVENTF_UNICODE.
    Soporta caracteres BMP y pares subrogados UTF-16 (acentos, eñes, símbolos, emojis).
    """
    user32 = ctypes.windll.user32
    for ch in text:
        if ch == '\n' or ch == '\r':
            send_vk_key(0x0D)
        elif ch == '\t':
            send_vk_key(0x09)
        else:
            raw_u16 = ch.encode("utf-16-le")
            code_units = [
                int.from_bytes(raw_u16[i:i + 2], "little")
                for i in range(0, len(raw_u16), 2)
            ]
            for cu in code_units:
                inp_down = INPUT()
                inp_down.type = INPUT_KEYBOARD
                inp_down.ki.wScan = cu
                inp_down.ki.dwFlags = KEYEVENTF_UNICODE
                user32.SendInput(1, ctypes.byref(inp_down), ctypes.sizeof(INPUT))

                inp_up = INPUT()
                inp_up.type = INPUT_KEYBOARD
                inp_up.ki.wScan = cu
                inp_up.ki.dwFlags = KEYEVENTF_UNICODE | KEYEVENTF_KEYUP
                user32.SendInput(1, ctypes.byref(inp_up), ctypes.sizeof(INPUT))

        if interval > 0:
            time.sleep(interval)


def send_vk_key(vk_code: int):
    """Presiona y suelta una tecla virtual de Windows."""
    user32 = ctypes.windll.user32
    user32.keybd_event(vk_code, 0, 0, 0)
    time.sleep(0.03)
    user32.keybd_event(vk_code, 0, KEYEVENTF_KEYUP, 0)
    time.sleep(0.02)


@register_action(
    category="Control de Teclado y Ratón",
    description="Escribe texto utilizando el teclado físico simulando pulsaciones reales en la ventana activa o mediante pegado rápido.",
    parameters={
        "text": "Texto a escribir con el teclado (ej. 'hola', 'Buenos días', etc.)",
        "delay_before": "Segundos a esperar antes de escribir para que la app activa cargue (ej. 3 para esperar a WhatsApp, por defecto 0)",
        "press_enter": "Si es True, pulsa la tecla Enter tras terminar de escribir (default False)",
        "mode": "'auto' (simulación nativa de teclado tecla por tecla), 'type' (escritura directa), 'paste' (portapapeles rápido)",
        "target_app": "Opcional: nombre de la aplicación o ventana donde escribir (ej: 'whatsapp', 'notepad')"
    }
)
def keyboard_type_text(
    text: str,
    delay_before: float = 0.0,
    press_enter: bool = False,
    mode: str = "auto",
    target_app: Optional[str] = None
) -> Dict[str, Any]:
    """Escribe texto simulando el teclado del usuario conectado a su pantalla real."""
    if text is None:
        return {"status": "error", "message": "Debes especificar el texto a escribir."}
    
    text = str(text)
    
    # 1. Espera previa opcional
    if delay_before and float(delay_before) > 0:
        time.sleep(min(float(delay_before), 30.0))

    # 2. Si no se especificó target_app, comprobar si se lanzó una app recientemente
    app_focused = None
    if not target_app:
        try:
            from evo.actions import core as actions
            last_app = getattr(actions, "LAST_LAUNCHED_APP", None)
            if last_app and (time.time() - last_app.get("time", 0)) < 20.0:
                target_app = last_app.get("name")
        except Exception:
            pass

    if target_app:
        app_focused = activate_and_focus_window(target_app)

    # 3. Función de escritura ejecutada en el escritorio real del usuario
    def _write_action():
        user32 = ctypes.windll.user32
        
        # Modo portapapeles si fue solicitado explícitamente
        if mode == "paste":
            pyperclip.copy(text)
            time.sleep(0.05)
            # Ctrl+V
            user32.keybd_event(0x11, 0, 0, 0)
            user32.keybd_event(0x56, 0, 0, 0)
            time.sleep(0.04)
            user32.keybd_event(0x56, 0, KEYEVENTF_KEYUP, 0)
            user32.keybd_event(0x11, 0, KEYEVENTF_KEYUP, 0)
            time.sleep(0.05)
        else:
            # Escritura por hardware simulado (SendInput Unicode)
            send_unicode_string(text, interval=0.025)

        if press_enter:
            time.sleep(0.1)
            send_vk_key(0x0D)

    try:
        run_on_user_desktop(_write_action)
        return {
            "status": "ok",
            "message": f"Texto escrito exitosamente con el teclado ({len(text)} caracteres)" + (f" en '{app_focused}'." if app_focused else "."),
            "text": text,
            "enter_pressed": bool(press_enter),
            "ventana_enfocada": app_focused or "Ventana en primer plano",
            "modo": "escritura_tecla_a_tecla" if mode != "paste" else "inyeccion_portapapeles"
        }
    except Exception as e:
        return {"status": "error", "message": f"Error al escribir con el teclado: {str(e)}"}


@register_action(
    category="Control de Teclado y Ratón",
    description="Presiona una tecla específica del teclado (enter, espacio, tab, esc, retroceso, supr, flechas, f1-f12, win).",
    parameters={
        "key": "Nombre de la tecla (ej. 'enter', 'esc', 'tab', 'space', 'backspace', 'up', 'down')",
        "presses": "Número de veces que se pulsará la tecla (default 1)",
        "delay_before": "Segundos a esperar antes de pulsar la tecla (default 0)",
        "target_app": "Opcional: ventana a enfocar antes de presionar la tecla"
    }
)
def keyboard_press_key(
    key: str,
    presses: int = 1,
    delay_before: float = 0.0,
    target_app: Optional[str] = None
) -> Dict[str, Any]:
    """Presiona una tecla en el teclado en el escritorio interactivo del usuario."""
    if not key:
        return {"status": "error", "message": "Debes especificar la tecla a presionar."}

    clean_key = str(key).strip().lower()
    norm_key = KEY_TRANSLATIONS.get(clean_key, clean_key)
    vk = VK_MAP.get(norm_key)

    if delay_before and float(delay_before) > 0:
        time.sleep(min(float(delay_before), 30.0))

    if target_app:
        activate_and_focus_window(target_app)

    count = min(max(int(presses), 1), 50)

    def _press_impl():
        if vk is not None:
            for _ in range(count):
                send_vk_key(vk)
        else:
            pyautogui.press(norm_key, presses=count, interval=0.05)

    try:
        run_on_user_desktop(_press_impl)
        return {
            "status": "ok",
            "message": f"Tecla '{norm_key}' presionada {count} vez/veces.",
            "key": norm_key,
            "presses": count
        }
    except Exception as e:
        return {"status": "error", "message": f"Error al presionar la tecla '{key}': {str(e)}"}


@register_action(
    category="Control de Teclado y Ratón",
    description="Ejecuta una combinación de teclas simultáneas (hotkey), como 'ctrl+c', 'ctrl+v', 'alt+tab', 'win+d', 'ctrl+a'.",
    parameters={
        "keys": "Combinación separada por signos más o comas (ej. 'ctrl+c', 'ctrl+v', 'alt+tab', 'win+r')",
        "delay_before": "Segundos a esperar antes de ejecutar el atajo (default 0)",
        "target_app": "Opcional: ventana a enfocar antes de ejecutar el atajo"
    }
)
def keyboard_hotkey(
    keys: str,
    delay_before: float = 0.0,
    target_app: Optional[str] = None
) -> Dict[str, Any]:
    """Presiona una combinación de teclas simultáneas en el escritorio del usuario."""
    if not keys:
        return {"status": "error", "message": "Debes especificar las teclas a combinar (ej: 'ctrl+c')."}

    if delay_before and float(delay_before) > 0:
        time.sleep(min(float(delay_before), 30.0))

    if target_app:
        activate_and_focus_window(target_app)

    raw_keys = re.split(r"[+,\- ]+", str(keys).strip().lower())
    norm_keys = [KEY_TRANSLATIONS.get(k, k) for k in raw_keys if k]

    if not norm_keys:
        return {"status": "error", "message": "No se reconocieron teclas válidas en la combinación."}

    def _hotkey_impl():
        pyautogui.hotkey(*norm_keys)

    try:
        run_on_user_desktop(_hotkey_impl)
        return {
            "status": "ok",
            "message": f"Atajo de teclado ejecutado: {' + '.join(norm_keys)}",
            "combination": norm_keys
        }
    except Exception as e:
        return {"status": "error", "message": f"Error al presionar atajo '{keys}': {str(e)}"}


@register_action(
    category="Control de Teclado y Ratón",
    description="Pausa o espera la ejecución durante un número determinado de segundos antes de continuar con la siguiente acción encadenada.",
    parameters={
        "seconds": "Número de segundos a pausar (ej. 3 para esperar a que una aplicación cargue en pantalla)"
    }
)
def system_wait_seconds(seconds: float = 3.0) -> Dict[str, Any]:
    """Pausa temporal para dar tiempo a aplicaciones o interfaces de cargar."""
    try:
        sec = max(0.1, min(float(seconds), 60.0))
        time.sleep(sec)
        return {
            "status": "ok",
            "message": f"Pausa completada exitosamente durante {sec} segundos.",
            "seconds": sec
        }
    except Exception as e:
        return {"status": "error", "message": f"Error en system_wait_seconds: {str(e)}"}


@register_action(
    category="Control de Teclado y Ratón",
    description="Abre cualquier aplicación (ej: WhatsApp, Discord, Bloc de notas), espera los segundos indicados y escribe texto con el teclado.",
    parameters={
        "app_name": "Nombre de la aplicación a abrir (ej: 'whatsapp', 'discord', 'notepad', 'bloc de notas')",
        "text": "Texto a escribir con el teclado una vez abierta la aplicación",
        "wait_seconds": "Segundos a esperar para que la app se dibuje en pantalla (default 3)",
        "press_enter": "Si es True, pulsa Enter después de escribir el texto (default False)"
    }
)
def keyboard_open_and_type(
    app_name: str,
    text: str,
    wait_seconds: float = 3.0,
    press_enter: bool = False
) -> Dict[str, Any]:
    """Abre una aplicación, espera a que cargue, la enfoca en primer plano y escribe el texto solicitado."""
    from evo.actions.core import execute_action
    
    # 1. Lanzar la aplicación
    launch_res = execute_action("app_launch", app_name_or_path=app_name)
    
    # 2. Esperar a que la ventana aparezca
    pause_s = max(0.5, min(float(wait_seconds), 30.0))
    time.sleep(pause_s)
    
    # 3. Enfocar explícitamente la ventana
    activate_and_focus_window(app_name)
    
    # 4. Escribir el texto con el teclado
    type_res = keyboard_type_text(text=text, delay_before=0.0, press_enter=press_enter, target_app=app_name)
    
    return {
        "status": "ok",
        "message": f"Aplicación '{app_name}' iniciada y texto '{text}' escrito tras {pause_s}s de espera.",
        "app_launch_result": launch_res,
        "type_result": type_res
    }


@register_action(
    category="Control de Teclado y Ratón",
    description="Hace clic con el ratón en coordenadas específicas de la pantalla o en la posición actual del cursor.",
    parameters={
        "x": "Coordenada horizontal X (deja -1 para la posición actual del cursor)",
        "y": "Coordenada vertical Y (deja -1 para la posición actual del cursor)",
        "button": "'left' (izquierdo), 'right' (derecho) o 'middle' (rueda central)",
        "clicks": "Número de clics (1 para clic simple, 2 para doble clic)",
        "delay_before": "Segundos a esperar antes del clic (default 0)"
    }
)
def mouse_click_coords(
    x: int = -1,
    y: int = -1,
    button: str = "left",
    clicks: int = 1,
    delay_before: float = 0.0
) -> Dict[str, Any]:
    """Hace clic en la pantalla con el ratón en el escritorio del usuario."""
    if delay_before and float(delay_before) > 0:
        time.sleep(min(float(delay_before), 30.0))

    btn = button if button in ("left", "right", "middle") else "left"
    clk_count = min(max(int(clicks), 1), 5)

    def _click_impl():
        if int(x) >= 0 and int(y) >= 0:
            pyautogui.click(x=int(x), y=int(y), button=btn, clicks=clk_count)
            target = f"en ({x}, {y})"
        else:
            pyautogui.click(button=btn, clicks=clk_count)
            cur = pyautogui.position()
            target = f"en la posición actual ({cur.x}, {cur.y})"
        return target

    try:
        target = run_on_user_desktop(_click_impl)
        return {
            "status": "ok",
            "message": f"Clic ({btn}) x{clk_count} ejecutado {target}.",
            "button": btn,
            "clicks": clk_count
        }
    except Exception as e:
        return {"status": "error", "message": f"Error al hacer clic con el ratón: {str(e)}"}


@register_action(
    category="Control de Teclado y Ratón",
    description="Realiza scroll con la rueda del ratón hacia arriba o hacia abajo en la ventana activa.",
    parameters={
        "clicks": "Intensidad del desplazamiento (número de pasos de rueda, default 5)",
        "direction": "'down' (hacia abajo) o 'up' (hacia arriba)"
    }
)
def mouse_scroll_screen(clicks: int = 5, direction: str = "down") -> Dict[str, Any]:
    """Desplaza la rueda del ratón en el escritorio del usuario."""
    try:
        steps = min(max(int(clicks), 1), 50)
        amount = -(steps * 120) if direction.lower() == "down" else (steps * 120)
        
        def _scroll_impl():
            pyautogui.scroll(amount)

        run_on_user_desktop(_scroll_impl)
        return {
            "status": "ok",
            "message": f"Scroll realizado hacia {direction} ({steps} pasos).",
            "direction": direction,
            "steps": steps
        }
    except Exception as e:
        return {"status": "error", "message": f"Error al hacer scroll: {str(e)}"}


@register_action(
    category="Control de Teclado y Ratón",
    description="Obtiene las coordenadas (X, Y) actuales del puntero del ratón y la resolución de la pantalla.",
    parameters={}
)
def mouse_get_cursor_position() -> Dict[str, Any]:
    """Consulta la posición del ratón y resolución en el escritorio del usuario."""
    try:
        def _get_pos_impl():
            return pyautogui.position(), pyautogui.size()

        pos, size = run_on_user_desktop(_get_pos_impl)
        return {
            "status": "ok",
            "cursor_x": pos.x,
            "cursor_y": pos.y,
            "pantalla_ancho": size.width,
            "pantalla_alto": size.height,
            "message": f"Cursor en ({pos.x}, {pos.y}) en pantalla de {size.width}x{size.height}"
        }
    except Exception as e:
        return {"status": "error", "message": f"Error al obtener posición del ratón: {str(e)}"}


@register_action(
    category="Control de Teclado y Ratón",
    description="Mueve el cursor del ratón a unas coordenadas específicas de la pantalla (X, Y).",
    parameters={
        "x": "Coordenada horizontal X en píxeles",
        "y": "Coordenada vertical Y en píxeles",
        "duration": "Tiempo en segundos para el desplazamiento suave (default 0.2)"
    }
)
def mouse_move_coords(x: int, y: int, duration: float = 0.2) -> Dict[str, Any]:
    """Mueve el cursor del ratón en el escritorio del usuario."""
    try:
        dur = max(0.0, min(float(duration), 5.0))
        def _move_impl():
            pyautogui.moveTo(int(x), int(y), duration=dur)

        run_on_user_desktop(_move_impl)
        return {
            "status": "ok",
            "message": f"Cursor movido a ({x}, {y}) en {dur}s.",
            "x": int(x),
            "y": int(y)
        }
    except Exception as e:
        return {"status": "error", "message": f"Error al mover el ratón: {str(e)}"}
