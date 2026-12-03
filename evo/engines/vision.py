"""
Motor multimodal de Evo Vision Studio.
Permite capturar la pantalla del escritorio de Windows de forma segura,
procesar/comprimir imágenes y analizarlas mediante Google AI Studio (Gemini Vision)
con respaldo automático entre modelos.
"""

import base64
import io
import os
import re
import time
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

from openai import OpenAI
from PIL import Image

from evo.actions import core as actions
from evo import config


VISION_SYSTEM_PROMPTS: Dict[str, str] = {
    "explain": (
        "Eres Evo Vision, el sistema de análisis visual de un asistente de escritorio Windows. "
        "Analiza la captura o imagen proporcionada con precisión técnica en español usando Markdown claro. "
        "Si ves código, errores, logs o interfaces, identifica la causa raíz y da pasos concretos para resolverlo o usarlo."
    ),
    "ocr": (
        "Eres un motor OCR de alta precisión. Extrae y transcribe ÍNTEGRAMENTE todo el texto visible en la imagen. "
        "Si hay código, tablas o listas, conserva su estructura en bloques Markdown limpios. "
        "No inventes ni resumas palabras que no aparezcan; responde en español salvo el texto literal transcrito."
    ),
    "study": (
        "Eres un tutor de estudio experto. Analiza los apuntes, diapositivas, ejercicios o documentos de la imagen "
        "y genera: 1) **Resumen estructurado**, 2) **Conceptos clave**, y 3) **3 preguntas rápidas de autoevaluación** en español."
    ),
    "translate": (
        "Actúa como traductor fiel de interfaz y documentos visuales. Identifica todo el texto presente en la imagen "
        "y tradúcelo de forma natural y clara al español, manteniendo títulos, listas o estructura."
    ),
    "general": (
        "Eres Evo Vision, el asistente visual de escritorio del usuario. Responde de forma directa, útil y "
        "estructurada en español sobre el contenido de la imagen."
    ),
}

DEFAULT_PROMPTS: Dict[str, str] = {
    "explain": "Analiza detalladamente lo que aparece en esta imagen, identifica elementos importantes o errores y explica qué hacer.",
    "ocr": "Extrae todo el texto visible de esta imagen de forma limpia y fiel en Markdown.",
    "study": "Resume este material de estudio con esquema de ideas clave y 3 preguntas de repaso.",
    "translate": "Traduce al español todo el texto visible en esta imagen respetando su formato.",
    "general": "Describe de forma útil qué aparece en esta imagen y qué información clave contiene.",
}


def _decode_image_bytes(image_data_url: str) -> Tuple[bytes, int, int]:
    """Decodifica base64/dataURL, normaliza orientación y comprime a JPEG optimizado para Vision."""
    raw_str = (image_data_url or "").strip()
    if not raw_str:
        raise ValueError("La imagen proporcionada está vacía.")

    if raw_str.startswith("data:"):
        match = re.match(r"^data:[^;]+;base64,(.+)$", raw_str, flags=re.DOTALL)
        if not match:
            raise ValueError("Formato Data URL inválido.")
        raw_str = match.group(1)

    raw_bytes = base64.b64decode(raw_str)
    if len(raw_bytes) < 64:
        raise ValueError("Imagen demasiado pequeña o corrupta.")

    with Image.open(io.BytesIO(raw_bytes)) as img:
        if img.mode not in ("RGB", "L"):
            img = img.convert("RGB")
        elif img.mode == "L":
            img = img.convert("RGB")

        max_edge = int(config.VISION_CONFIG.get("max_image_edge", 1600))
        if max(img.size) > max_edge:
            img.thumbnail((max_edge, max_edge), Image.Resampling.LANCZOS)

        width, height = img.size
        out = io.BytesIO()
        img.save(out, format="JPEG", quality=int(config.VISION_CONFIG.get("jpeg_quality", 86)), optimize=True)
        return out.getvalue(), width, height


def capture_pc_screen(ephemeral: bool = True) -> Dict[str, Any]:
    """
    Captura la pantalla principal del usuario reutilizando screen_take_screenshot
    (compatible con la sesión interactiva de escritorio Windows).
    """
    shot = actions.screen_take_screenshot()
    if shot.get("status") != "ok":
        return {
            "status": "error",
            "message": shot.get("message", "No se pudo capturar la pantalla del PC."),
        }

    file_path = shot.get("file_path")
    if not file_path or not os.path.exists(file_path):
        return {"status": "error", "message": "La captura no generó ningún archivo legible."}

    p = Path(file_path)
    try:
        raw_bytes = p.read_bytes()
        with Image.open(io.BytesIO(raw_bytes)) as img:
            orig_w, orig_h = img.size
            preview = img.convert("RGB")
            cap_edge = int(config.VISION_CONFIG.get("capture_max_edge", 1920))
            if max(preview.size) > cap_edge:
                preview.thumbnail((cap_edge, cap_edge), Image.Resampling.LANCZOS)
            buf = io.BytesIO()
            preview.save(buf, format="JPEG", quality=85, optimize=True)
            b64 = base64.b64encode(buf.getvalue()).decode("ascii")
        return {
            "status": "ok",
            "data_url": f"data:image/jpeg;base64,{b64}",
            "width": orig_w,
            "height": orig_h,
            "saved_path": None if ephemeral else str(p),
        }
    except Exception as e:
        return {"status": "error", "message": f"Error leyendo la captura: {e}"}
    finally:
        if ephemeral:
            try:
                p.unlink(missing_ok=True)
            except Exception:
                pass


def save_image_to_screenshots(image_data_url: str, prefix: str = "EvoVision") -> Dict[str, Any]:
    """Guarda una captura o recorte de Vision Studio en Screenshots del usuario."""
    try:
        jpg_bytes, w, h = _decode_image_bytes(image_data_url)
        config.SCREENSHOTS_DIR.mkdir(parents=True, exist_ok=True)
        safe_prefix = re.sub(r"[^a-zA-Z0-9_\-]", "", str(prefix or "EvoVision"))[:32] or "EvoVision"
        ts = time.strftime("%Y%m%d_%H%M%S")
        out_path = config.SCREENSHOTS_DIR / f"{safe_prefix}_{ts}.png"
        idx = 1
        while out_path.exists():
            out_path = config.SCREENSHOTS_DIR / f"{safe_prefix}_{ts}_{idx}.png"
            idx += 1
        with Image.open(io.BytesIO(jpg_bytes)) as im:
            im.save(str(out_path), format="PNG")
        return {
            "status": "ok",
            "file_path": str(out_path),
            "width": w,
            "height": h,
            "message": f"Captura guardada en {out_path.name}",
        }
    except Exception as e:
        return {"status": "error", "message": f"No se pudo guardar la imagen: {e}"}


def analyze_image(
    image_data_url: str,
    prompt: str = "",
    mode: str = "explain",
    preferred_model: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Envía una imagen (pantalla completa, recorte o foto) al modelo multimodal
    con fallback automático entre modelos compatibles con visión.
    """
    t0 = time.perf_counter()
    try:
        jpg_bytes, width, height = _decode_image_bytes(image_data_url)
    except Exception as e:
        return {"status": "error", "message": str(e)}

    b64_jpg = base64.b64encode(jpg_bytes).decode("ascii")
    clean_mode = mode if mode in VISION_SYSTEM_PROMPTS else "general"
    sys_prompt = VISION_SYSTEM_PROMPTS[clean_mode]
    user_prompt = (prompt or "").strip() or DEFAULT_PROMPTS.get(clean_mode, DEFAULT_PROMPTS["general"])

    vision_candidates = []
    if preferred_model and ("gemini" in preferred_model.lower() or "gpt-4o" in preferred_model.lower()):
        vision_candidates.append(preferred_model)
    default_vision_models = config.VISION_CONFIG.get("preferred_models") or (
        "google-ai/gemini-flash-lite-latest",
        "google-ai/gemini-3.5-flash-lite",
        "google-ai/gemini-3.1-flash-lite",
        "google-ai/gemini-3-flash-preview",
        "nvidia/nemotron-3.5-super-vl:free",
    )
    for m in default_vision_models:
        if m not in vision_candidates:
            vision_candidates.append(m)

    messages = [
        {"role": "system", "content": sys_prompt},
        {
            "role": "user",
            "content": [
                {"type": "text", "text": user_prompt},
                {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64_jpg}"}},
            ],
        },
    ]

    last_error = "No hay modelos de visión disponibles."
    for candidate in vision_candidates:
        c_low = candidate.lower()
        try:
            if c_low.startswith("google-ai/") or c_low.startswith("gemini-"):
                client = OpenAI(
                    base_url=config.GOOGLE_AI_BASE_URL,
                    api_key=config.GOOGLE_AI_API_KEY,
                    timeout=float(config.VISION_CONFIG.get("timeout_sec", 25.0)),
                    max_retries=0,
                )
                actual_model = candidate.replace("google-ai/", "")
            else:
                client = OpenAI(
                    base_url=config.OPENROUTER_BASE_URL,
                    api_key=config.OPENROUTER_API_KEY,
                    timeout=float(config.VISION_CONFIG.get("timeout_sec", 25.0)),
                    max_retries=0,
                )
                actual_model = candidate

            resp = client.chat.completions.create(
                model=actual_model,
                messages=messages,
                temperature=0.2,
                max_tokens=int(config.VISION_CONFIG.get("max_tokens", 1400)),
            )
            if not getattr(resp, "choices", None):
                last_error = f"El modelo {candidate} no devolvió opciones válidas."
                continue
            raw_c = resp.choices[0].message.content
            if isinstance(raw_c, list):
                content = "".join(
                    str(part.get("text", "") if isinstance(part, dict) else part)
                    for part in raw_c
                ).strip()
            else:
                content = (raw_c or "").strip()
            if not content:
                last_error = f"El modelo {candidate} devolvió una respuesta vacía."
                continue

            elapsed_ms = int((time.perf_counter() - t0) * 1000)
            return {
                "status": "ok",
                "reply": content,
                "model": candidate,
                "mode": clean_mode,
                "width": width,
                "height": height,
                "elapsed_ms": elapsed_ms,
            }
        except Exception as e:
            last_error = f"{candidate}: {e}"
            continue

    return {
        "status": "error",
        "message": f"No se pudo completar el análisis visual ({last_error})",
    }
