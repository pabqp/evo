"""
Servidor Web FastAPI para el Asistente de Escritorio AI.
Proporciona endpoints REST y sirve la interfaz web minimalista local.
"""

import sys
import os
import re
import json
import queue
import time
import threading
import webbrowser
import io
import base64
import socket
import urllib.parse
import subprocess
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Dict, Any, Optional

from fastapi import FastAPI, HTTPException, UploadFile, File, Query, Form, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import HTMLResponse, FileResponse, StreamingResponse, JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
import uvicorn
import speech_recognition as sr
import imageio_ffmpeg

# Asegurar importación de módulos del proyecto
BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from evo import config
from evo.actions.core import ACTION_REGISTRY, execute_action
from evo.agent import DesktopAgent
from evo.engines import vision as vision_engine
from evo.engines import routines as routines_engine
from evo.engines import studio as studio_engine
from evo.engines import extras as extras_engine
@asynccontextmanager
async def lifespan(_app: FastAPI):
    routines_engine.start_scheduler()
    studio_engine.start_vault_watcher()
    try:
        yield
    finally:
        extras_engine.toggle_wakeword(False)
        studio_engine.stop_vault_watcher()
        routines_engine.stop_scheduler()


app = FastAPI(title=config.APP_TITLE, version=config.APP_VERSION, lifespan=lifespan)

# Habilitar CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def _evo_lan_pin_middleware(request: Request, call_next):
    path = request.url.path
    if path.startswith("/api/") and path not in ("/api/security/status", "/api/security/unlock"):
        client_host = request.client.host if request.client else "127.0.0.1"
        token = request.headers.get("X-Evo-Remote-Token") or request.cookies.get("evo_remote_token")
        sec = extras_engine.get_security_public_status(client_host, token)
        if not sec.get("unlocked"):
            return JSONResponse(
                status_code=401,
                content={
                    "status": "locked",
                    "pin_required": True,
                    "message": "Acceso remoto protegido por PIN. Desbloquea primero.",
                },
            )
    return await call_next(request)

# Instancia global del agente y lock de concurrencia
agent_instance = DesktopAgent()
agent_lock = threading.Lock()

# Modelo de petición para el chat
class ChatRequest(BaseModel):
    message: str
    conversation_mode: Optional[bool] = False
    model: Optional[str] = None

class ModelRequest(BaseModel):
    model: str


@app.get("/")
async def serve_index():
    template_path = config.TEMPLATES_DIR / "index.html"
    if not template_path.exists():
        raise HTTPException(status_code=404, detail="Plantilla no encontrada")
    headers = {
        "Cache-Control": "no-cache, no-store, must-revalidate, max-age=0",
        "Pragma": "no-cache",
        "Expires": "0"
    }
    return FileResponse(template_path, media_type="text/html; charset=utf-8", headers=headers)


@app.get("/api/status")
async def get_status():
    import psutil
    mem = psutil.virtual_memory()
    return {
        "status": "online",
        "total_actions": len(ACTION_REGISTRY),
        "model": agent_instance.model,
        "provider": getattr(agent_instance, "active_provider", "openrouter"),
        "available_models": config.AVAILABLE_MODELS,
        "ram_percent": mem.percent,
        "cpu_percent": psutil.cpu_percent(interval=None)
    }


@app.get("/api/config")
async def get_config_endpoint(reload: bool = False):
    """Devuelve la configuración activa desde `config.json` (con claves enmascaradas)."""
    if reload:
        config.reload_config()
    return {"status": "ok", "config": config.get_public_config()}


class _ConfigSetupReq(BaseModel):
    values: Dict[str, Any]


@app.get("/api/config/check")
async def check_config_endpoint():
    """Comprueba al iniciar Evo si `config.json` contiene todos los datos necesarios."""
    state = config.validate_config()
    return {
        "status": "ok",
        **state,
        "available_models": config.AVAILABLE_MODELS,
        "model_profiles": config.MODEL_PROFILES,
    }


@app.post("/api/config/setup")
async def setup_config_endpoint(req: _ConfigSetupReq):
    """Guarda los campos completados en `config.json` y recarga los clientes del agente."""
    try:
        state = config.save_config_updates(req.values)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    with agent_lock:
        agent_instance.set_model(config.DEFAULT_MODEL)
        active_model = agent_instance.model
    return {
        "status": "ok",
        **state,
        "config": config.get_public_config(),
        "model": active_model,
        "available_models": config.AVAILABLE_MODELS,
    }


@app.get("/api/actions")
async def get_actions():
    by_category = {}
    for name, item in ACTION_REGISTRY.items():
        cat = item["category"]
        if cat not in by_category:
            by_category[cat] = []
        by_category[cat].append({
            "name": name,
            "description": item["description"],
            "parameters": item["parameters"]
        })
    body = json.dumps({"total": len(ACTION_REGISTRY), "categories": by_category}, ensure_ascii=False).encode("utf-8")
    return _chunked_stream_response(body, media_type="application/json; charset=utf-8")


@app.post("/api/chat")
async def chat_endpoint(req: ChatRequest, request: Request):
    user_msg = req.message.strip()
    if not user_msg:
        raise HTTPException(status_code=400, detail="El mensaje no puede estar vacío")

    client_host = request.client.host if request.client else "127.0.0.1"
    extras_engine.record_audit("chat", "user_prompt", user_msg[:140], client_host)
    executed_actions_log = []

    def action_cb(name: str, args: dict, res: dict):
        executed_actions_log.append({
            "name": name,
            "args": args,
            "result": res
        })

    def _run_agent_sync():
        with agent_lock:
            if req.model and req.model.strip() and req.model.strip() != agent_instance.model:
                agent_instance.set_model(req.model.strip())
            res = agent_instance.process_user_input(
                user_msg,
                action_callback=action_cb,
                conversation_mode=bool(req.conversation_mode)
            )
            return res, agent_instance.model

    try:
        res, active_model = await run_in_threadpool(_run_agent_sync)
        return {
            "thought": res.get("thought", ""),
            "reply": res.get("reply", ""),
            "actions": executed_actions_log or res.get("actions", []),
            "ui_command": res.get("ui_command"),
            "error": res.get("error", False),
            "model": active_model
        }
    except Exception as e:
        import traceback
        traceback.print_exc()
        return {
            "thought": "Error interno en el agente",
            "reply": f"⚠️ Error al procesar tu solicitud: {str(e)}",
            "actions": executed_actions_log,
            "error": True,
            "model": agent_instance.model
        }


@app.post("/api/model")
async def set_model(req: ModelRequest):
    new_model = req.model.strip()
    if not new_model:
        raise HTTPException(status_code=400, detail="El nombre del modelo no puede estar vacío")
    with agent_lock:
        agent_instance.set_model(new_model)
        if new_model not in config.AVAILABLE_MODELS:
            config.AVAILABLE_MODELS.append(new_model)
        curr = agent_instance.model
        prov = getattr(agent_instance, "active_provider", "openrouter")
    return {
        "status": "ok",
        "current_model": curr,
        "provider": prov,
        "available_models": config.AVAILABLE_MODELS,
        "message": f"Modelo cambiado a {new_model}"
    }


@app.post("/api/clear")
async def clear_history():
    with agent_lock:
        agent_instance.clear_history()
    return {"status": "ok", "message": "Historial limpiado"}


@app.post("/api/interrupt")
async def interrupt_endpoint():
    return {"status": "ok", "message": "Interrupción recibida"}


def _ffmpeg_convert_audio(raw_bytes: bytes, target_fmt: str = "flac") -> bytes:
    """Convierte audio de navegador o móvil (WebM, MP4, M4A, OGG, WAV) a FLAC o WAV PCM 16kHz mono usando archivos temporales seguros."""
    import tempfile

    if target_fmt == "wav" and len(raw_bytes) > 44 and raw_bytes[:4] == b"RIFF" and raw_bytes[8:12] == b"WAVE":
        try:
            with sr.AudioFile(io.BytesIO(raw_bytes)):
                return raw_bytes
        except Exception:
            pass

    ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
    creationflags = 0x08000000 if sys.platform == "win32" else 0
    codec_args = ["-f", "flac"] if target_fmt == "flac" else ["-acodec", "pcm_s16le", "-f", "wav"]

    with tempfile.TemporaryDirectory(prefix="evo_stt_") as tmp_dir:
        in_path = os.path.join(tmp_dir, "in.bin")
        out_path = os.path.join(tmp_dir, f"out.{target_fmt}")
        with open(in_path, "wb") as f:
            f.write(raw_bytes)

        cmds = [
            [ffmpeg_exe, "-y", "-i", in_path, "-af", "highpass=f=80,volume=1.35", "-ar", "16000", "-ac", "1", *codec_args, out_path],
            [ffmpeg_exe, "-y", "-i", in_path, "-ar", "16000", "-ac", "1", *codec_args, out_path],
        ]
        for cmd in cmds:
            try:
                proc = subprocess.run(
                    cmd,
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.PIPE,
                    creationflags=creationflags,
                    check=False,
                    timeout=15,
                )
                if proc.returncode == 0 and os.path.exists(out_path) and os.path.getsize(out_path) > 44:
                    with open(out_path, "rb") as out_f:
                        return out_f.read()
            except Exception:
                continue

    return raw_bytes


def _transcribe_with_google_speech_v2(flac_bytes: bytes) -> str:
    """Envía audio FLAC 16kHz mono al endpoint Google Speech v2 sin depender de flac-win32.exe."""
    import urllib.request
    from speech_recognition.recognizers import google as sr_google

    url = sr_google.create_request_builder(endpoint=sr_google.ENDPOINT, language="es-ES").build_url()
    req = urllib.request.Request(
        url,
        data=flac_bytes,
        headers={"Content-Type": "audio/x-flac; rate=16000"},
    )
    with urllib.request.urlopen(req, timeout=10) as resp:
        raw_resp = resp.read().decode("utf-8", errors="replace")
    txt = sr_google.OutputParser(show_all=False, with_confidence=False).parse(raw_resp)
    return str(txt or "").strip()


def _transcribe_with_gemini_audio(wav_bytes: bytes) -> str:
    """Respaldo multimodal con Gemini (vía OpenAI-compatible SDK) para audios complejos, bajos o si falla Speech v2."""
    from openai import OpenAI

    b64_wav = base64.b64encode(wav_bytes).decode("ascii")
    client = OpenAI(
        base_url=config.GOOGLE_AI_BASE_URL,
        api_key=config.GOOGLE_AI_API_KEY,
        timeout=18.0,
        max_retries=0,
    )
    prompt = (
        "Transcribe literalmente en español el comando o frase que dice la persona en este audio. "
        "Devuelve ÚNICAMENTE el texto hablado sin comillas, ni explicaciones ni etiquetas. "
        "Si el audio contiene únicamente silencio, estática o ruido sin palabras claras, responde exactamente: SILENCIO"
    )
    for model_id in ("gemini-3.5-flash-lite", "gemini-flash-lite-latest", "gemini-3-flash-preview"):
        try:
            resp = client.chat.completions.create(
                model=model_id,
                messages=[{
                    "role": "user",
                    "content": [
                        {"type": "text", "text": prompt},
                        {"type": "input_audio", "input_audio": {"data": b64_wav, "format": "wav"}},
                    ],
                }],
                temperature=0.0,
                max_tokens=300,
            )
            txt = str((resp.choices[0].message.content if resp.choices else "") or "").strip()
            txt = txt.strip("\"' ")
            upper_clean = re.sub(r"[^A-ZÁÉÍÓÚÑ0-9 ]", "", txt.upper()).strip()
            if (
                not txt
                or upper_clean == "SILENCIO"
                or upper_clean.startswith("SILENCIO")
                or upper_clean in ("NO HAY AUDIO", "SIN AUDIO", "RUIDO", "NADA", "MUTE")
            ):
                return ""
            return txt
        except Exception:
            continue
    return ""


def _has_audible_speech(wav_bytes: bytes) -> bool:
    """Comprueba mediante energía PCM si el WAV contiene señal real por encima de silencio digital."""
    try:
        import wave
        import numpy as np
        with wave.open(io.BytesIO(wav_bytes), "rb") as wf:
            frames = wf.readframes(wf.getnframes())
            sw = wf.getsampwidth()
        if not frames or sw != 2:
            return len(wav_bytes) > 400
        samples = np.frombuffer(frames, dtype=np.int16).astype(np.float32)
        if samples.size == 0:
            return False
        rms = float(np.sqrt(np.mean(samples * samples)))
        peak = float(np.max(np.abs(samples)))
        return rms >= 45.0 or peak >= 240.0
    except Exception:
        return True


def _transcribe_audio_sync(raw_bytes: bytes) -> Dict[str, Any]:
    last_err = ""
    wav_bytes = _ffmpeg_convert_audio(raw_bytes, target_fmt="wav")
    if wav_bytes and len(wav_bytes) > 44 and wav_bytes[:4] == b"RIFF" and not _has_audible_speech(wav_bytes):
        return {"status": "ok", "text": "", "note": "No se detectó habla inteligible"}

    flac_bytes = _ffmpeg_convert_audio(raw_bytes, target_fmt="flac")
    if flac_bytes and flac_bytes[:4] == b"fLaC":
        try:
            txt = _transcribe_with_google_speech_v2(flac_bytes)
            if txt:
                return {"status": "ok", "text": txt, "engine": "google_speech_v2"}
        except sr.UnknownValueError:
            last_err = "silence_or_unclear"
        except Exception as e:
            last_err = str(e)

    # Respaldo multimodal con Gemini Audio (o si ffmpeg devolvió WAV/PCM)
    if wav_bytes and len(wav_bytes) > 44:
        try:
            g_txt = _transcribe_with_gemini_audio(wav_bytes)
            if g_txt:
                return {"status": "ok", "text": g_txt, "engine": "gemini_audio"}
        except Exception as ge:
            last_err = str(ge)

    if last_err in ("", "silence_or_unclear"):
        return {"status": "ok", "text": "", "note": "No se detectó habla inteligible"}
    return {"status": "error", "message": f"Error en transcripción: {last_err}"}


@app.post("/api/voice/transcribe")
async def voice_transcribe(audio_file: UploadFile = File(...)):
    """Transcribe audio WAV, M4A, WebM, OGG o MP4 grabado desde el navegador o teléfono móvil."""
    try:
        raw_bytes = await audio_file.read()
        if not raw_bytes or len(raw_bytes) < 400:
            return {"status": "ok", "text": ""}
        return await run_in_threadpool(_transcribe_audio_sync, raw_bytes)
    except Exception as e:
        return {"status": "error", "message": f"Error en transcripción: {str(e)}"}


_LOCAL_MIC_LOCK = threading.Lock()
_LOCAL_MIC_STATE: Dict[str, Any] = {
    "active": False,
    "stream": None,
    "chunks": [],
    "started_at": 0.0,
    "has_speech": False,
    "speech_started_ts": 0.0,
    "last_voice_ts": 0.0,
    "rms": 0.0,
    "peak_rms": 0.0,
    "noise_floor": 180.0,
    "samples_seen": 0,
}


@app.post("/api/voice/local-mic/start")
async def local_mic_start():
    """Inicia captura directa desde el micrófono de Windows (respaldo si el navegador bloquea getUserMedia)."""
    try:
        import numpy as np
        import sounddevice as sd
    except Exception as e:
        return JSONResponse(status_code=501, content={"status": "error", "message": f"Micrófono local no disponible: {e}"})

    with _LOCAL_MIC_LOCK:
        old = _LOCAL_MIC_STATE.get("stream")
        if old is not None:
            try:
                old.stop()
                old.close()
            except Exception:
                pass

        _LOCAL_MIC_STATE.update({
            "active": True,
            "stream": None,
            "chunks": [],
            "started_at": time.monotonic(),
            "has_speech": False,
            "speech_started_ts": 0.0,
            "last_voice_ts": 0.0,
            "rms": 0.0,
            "peak_rms": 0.0,
            "noise_floor": 180.0,
            "samples_seen": 0,
        })

        def _cb(indata, frames, _time_info, _status):
            arr = indata.copy().reshape(-1)
            energy = float(np.sqrt(np.mean(arr.astype(np.float32) ** 2))) if arr.size else 0.0
            now = time.monotonic()
            with _LOCAL_MIC_LOCK:
                if not _LOCAL_MIC_STATE["active"]:
                    return
                _LOCAL_MIC_STATE["chunks"].append(arr)
                _LOCAL_MIC_STATE["rms"] = energy
                _LOCAL_MIC_STATE["samples_seen"] += 1
                n_calls = _LOCAL_MIC_STATE["samples_seen"]
                nf = float(_LOCAL_MIC_STATE["noise_floor"])
                if 3 <= n_calls <= 8:
                    nf = max(65.0, min(850.0, energy if n_calls == 3 else (nf * 0.65 + energy * 0.35)))
                    _LOCAL_MIC_STATE["noise_floor"] = nf
                onset_thresh = max(165.0, nf * 1.85 + 55.0)
                has_sp = bool(_LOCAL_MIC_STATE["has_speech"])
                peak_rms = float(_LOCAL_MIC_STATE["peak_rms"])
                keep_thresh = max(onset_thresh, nf + max(0.0, peak_rms - nf) * 0.32) if has_sp else onset_thresh
                if energy > keep_thresh:
                    if not has_sp:
                        _LOCAL_MIC_STATE["has_speech"] = True
                        _LOCAL_MIC_STATE["speech_started_ts"] = now
                    _LOCAL_MIC_STATE["last_voice_ts"] = now
                    _LOCAL_MIC_STATE["peak_rms"] = max(peak_rms * 0.992, energy)
                elif not has_sp:
                    alpha = 0.12 if energy < nf else 0.025
                    _LOCAL_MIC_STATE["noise_floor"] = max(65.0, min(850.0, nf * (1.0 - alpha) + energy * alpha))

        try:
            stream = sd.InputStream(samplerate=16000, channels=1, dtype="int16", blocksize=1600, callback=_cb)
            stream.start()
            _LOCAL_MIC_STATE["stream"] = stream
            return {"status": "ok", "recording": True}
        except Exception as e:
            _LOCAL_MIC_STATE["active"] = False
            return JSONResponse(status_code=500, content={"status": "error", "message": f"No se pudo abrir micrófono del PC: {e}"})


@app.get("/api/voice/local-mic/level")
async def local_mic_level():
    with _LOCAL_MIC_LOCK:
        active = bool(_LOCAL_MIC_STATE["active"])
        now = time.monotonic()
        has_speech = bool(_LOCAL_MIC_STATE["has_speech"])
        last_ts = float(_LOCAL_MIC_STATE["last_voice_ts"])
        speech_ts = float(_LOCAL_MIC_STATE["speech_started_ts"])
        started_at = float(_LOCAL_MIC_STATE["started_at"])
        silence_ms = int((now - last_ts) * 1000) if (has_speech and last_ts > 0) else 0
        speech_ms = int((now - speech_ts) * 1000) if (has_speech and speech_ts > 0) else 0
        duration_ms = int((now - started_at) * 1000) if (active and started_at > 0) else 0
        return {
            "status": "ok",
            "active": active,
            "rms": round(float(_LOCAL_MIC_STATE["rms"]), 1),
            "has_speech": has_speech,
            "silence_ms": silence_ms,
            "speech_ms": speech_ms,
            "duration_ms": duration_ms,
        }


@app.post("/api/voice/local-mic/stop")
async def local_mic_stop(cancel: bool = False):
    import wave
    import numpy as np

    with _LOCAL_MIC_LOCK:
        _LOCAL_MIC_STATE["active"] = False
        stream = _LOCAL_MIC_STATE.get("stream")
        _LOCAL_MIC_STATE["stream"] = None
        chunks = list(_LOCAL_MIC_STATE.get("chunks") or [])
        _LOCAL_MIC_STATE["chunks"] = []

    if stream is not None:
        try:
            stream.stop()
            stream.close()
        except Exception:
            pass

    if cancel or not chunks:
        return {"status": "ok", "text": "", "cancelled": bool(cancel)}

    pcm = np.concatenate(chunks)
    if pcm.size < 3200:
        return {"status": "ok", "text": "", "note": "Audio demasiado corto"}

    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(16000)
        wf.writeframes(pcm.astype(np.int16).tobytes())
    return await run_in_threadpool(_transcribe_audio_sync, buf.getvalue())


def _serve_media_file(raw_path: str):
    if not raw_path or not raw_path.strip():
        raise HTTPException(status_code=400, detail="Ruta vacía")
    clean_p = Path(raw_path).resolve()
    if not clean_p.exists() or not clean_p.is_file():
        raise HTTPException(status_code=404, detail="Archivo multimedia no encontrado")
    if clean_p.suffix.lower() not in (".png", ".jpg", ".jpeg", ".webp", ".svg", ".gif"):
        raise HTTPException(status_code=403, detail="Formato no permitido")
    return FileResponse(clean_p)


@app.get("/api/media")
async def get_media_file_query(path: str = Query(...)):
    """Permite previsualizar imágenes vía query param (?path=...) usado por el frontend."""
    return _serve_media_file(path)


@app.get("/api/media/{file_path:path}")
async def get_media_file(file_path: str):
    """Permite previsualizar imágenes, capturas o códigos QR generados directamente en el chat."""
    return _serve_media_file(file_path)


# ==============================================================================
# EVO VISION STUDIO API (Visión Multimodal de Pantalla e Imágenes)
# ==============================================================================

class VisionAnalyzeRequest(BaseModel):
    image_data_url: str
    prompt: Optional[str] = ""
    mode: Optional[str] = "explain"


class VisionSaveRequest(BaseModel):
    image_data_url: str
    prefix: Optional[str] = "EvoVision"


class VisionNoteRequest(BaseModel):
    title: str
    content: str


@app.post("/api/vision/capture")
async def vision_capture_screen():
    """Captura el escritorio real del usuario y lo devuelve como Data URL listo para editar o analizar."""
    res = await run_in_threadpool(vision_engine.capture_pc_screen, True)
    body = json.dumps(res, ensure_ascii=False).encode("utf-8")
    return _chunked_stream_response(body, media_type="application/json; charset=utf-8", headers={"Cache-Control": "no-store"})


@app.post("/api/vision/save")
async def vision_save_capture(req: VisionSaveRequest):
    """Guarda explícitamente la captura o recorte de Vision Studio en Capturas de pantalla."""
    return await run_in_threadpool(vision_engine.save_image_to_screenshots, req.image_data_url, req.prefix or "EvoVision")


@app.post("/api/vision/analyze")
async def vision_analyze_image(req: VisionAnalyzeRequest):
    """Analiza una pantalla completa, recorte o foto usando Gemini Vision."""
    return await run_in_threadpool(
        vision_engine.analyze_image,
        req.image_data_url,
        req.prompt or "",
        req.mode or "explain",
        agent_instance.model,
    )


@app.post("/api/vision/to-note")
async def vision_save_to_note(req: VisionNoteRequest):
    """Guarda el análisis visual directamente como una nota en Asistente_Notas."""
    return await run_in_threadpool(
        execute_action,
        "notes_create_quick_note",
        title=req.title,
        content=req.content,
    )


# ==============================================================================
# EVO AUTOPILOT STUDIO API (Rutinas Visuales, Streaming y Planificador)
# ==============================================================================

class RoutineGenerateRequest(BaseModel):
    prompt: str


class NotificationSeenRequest(BaseModel):
    id: Optional[str] = None
    run_id: Optional[str] = None
    all: Optional[bool] = False


@app.get("/api/routines")
async def get_routines():
    """Lista rutinas guardadas e historial reciente de ejecuciones."""
    res = await run_in_threadpool(routines_engine.list_state)
    body = json.dumps(res, ensure_ascii=False).encode("utf-8")
    return _chunked_stream_response(body, media_type="application/json; charset=utf-8", headers={"Cache-Control": "no-store"})


@app.get("/api/routines/notifications")
async def get_routine_notifications(unseen_only: bool = False):
    """Lista las notificaciones de Autopilot (Briefing Matutino y demás rutinas)."""
    return await run_in_threadpool(routines_engine.get_notifications, unseen_only)


@app.post("/api/routines/notifications/seen")
async def mark_routine_notification_seen(req: NotificationSeenRequest):
    """Marca una o todas las notificaciones de Autopilot como leídas."""
    return await run_in_threadpool(
        routines_engine.mark_notifications_seen,
        req.id,
        req.run_id,
        bool(req.all),
    )


@app.get("/api/routines/runs/{run_id}")
async def get_routine_run_detail(run_id: str):
    """Devuelve el informe completo y resultados paso a paso de una ejecución."""
    res = await run_in_threadpool(routines_engine.get_run_detail, run_id)
    if res.get("status") != "ok":
        raise HTTPException(status_code=404, detail=res.get("message", "Ejecución no encontrada"))
    return res


@app.post("/api/routines")
async def save_routine_endpoint(payload: Dict[str, Any]):
    """Crea o actualiza una rutina automatizada."""
    return await run_in_threadpool(routines_engine.save_routine, payload)


@app.post("/api/routines/generate")
async def generate_routine_endpoint(req: RoutineGenerateRequest):
    """Genera un borrador de rutina editable usando IA a partir de lenguaje natural."""
    return await run_in_threadpool(routines_engine.generate_routine_with_ai, req.prompt, agent_instance.model)


@app.post("/api/routines/{routine_id}/duplicate")
async def duplicate_routine_endpoint(routine_id: str):
    return await run_in_threadpool(routines_engine.duplicate_routine, routine_id)


@app.delete("/api/routines/{routine_id}")
async def delete_routine_endpoint(routine_id: str):
    res = await run_in_threadpool(routines_engine.delete_routine, routine_id)
    if res.get("status") != "ok":
        raise HTTPException(status_code=404, detail=res.get("message", "Rutina no encontrada"))
    return res


@app.post("/api/routines/{routine_id}/run")
async def run_routine_endpoint(routine_id: str):
    return await run_in_threadpool(routines_engine.execute_routine, routine_id, "manual")


@app.post("/api/routines/{routine_id}/run-stream")
async def run_routine_stream_endpoint(routine_id: str):
    """Ejecuta una rutina emitiendo progreso paso a paso en NDJSON en tiempo real."""
    ev_queue: "queue.Queue[Optional[Dict[str, Any]]]" = queue.Queue()

    def _worker():
        try:
            routines_engine.execute_routine(
                routine_id,
                trigger="manual",
                event_cb=lambda ev: ev_queue.put(ev),
            )
        except Exception as exc:
            ev_queue.put({"event": "routine_error", "message": str(exc)})
        finally:
            ev_queue.put(None)

    threading.Thread(target=_worker, daemon=True).start()

    def _stream():
        while True:
            item = ev_queue.get()
            if item is None:
                break
            yield (json.dumps(item, ensure_ascii=False) + "\n").encode("utf-8")

    return StreamingResponse(_stream(), media_type="application/x-ndjson")


# ==============================================================================
# EVO SUITES: TELEMETRY HUD, VAULT (CLIPS/NOTES/TASKS), FOCUS & ZENITH, COUNCIL, SPOTLIGHT
# ==============================================================================
import asyncio as _asyncio
import queue as _queue
import threading as _threading
import ctypes as _ctypes
from pathlib import Path as _Path
from typing import Optional as _Opt, List as _List, Dict as _Dict, Any as _Any
from datetime import datetime as _dt
from pydantic import BaseModel as _BaseModel


class _VaultPauseReq(_BaseModel):
    paused: bool


class _ClipCopyReq(_BaseModel):
    text: str


class _NoteSaveReq(_BaseModel):
    title: str
    content: str
    original_filename: str = ""


class _TaskCreateReq(_BaseModel):
    title: str
    priority: str = "media"
    category: str = "General"


class _FocusCompleteReq(_BaseModel):
    task_title: str = "Sesión de enfoque"
    subject: str = "General"
    minutes: int = 25
    preset: str = "Pomodoro"


class _CouncilAskReq(_BaseModel):
    prompt: str
    seat_ids: _Opt[_List[str]] = None
    judge_model: _Opt[str] = None


class _AppLaunchReq(_BaseModel):
    app_name: str


class _MediaControlReq(_BaseModel):
    command: str = "status"  # play_pause | next | prev | mute | vol_up | vol_down | status


class _MusicVolumeReq(_BaseModel):
    level: int


class _MusicSeekReq(_BaseModel):
    position_sec: int


class _ActionRunReq(_BaseModel):
    action: str
    params: _Dict[str, _Any] = {}


class _OptimizeReq(_BaseModel):
    op: str  # temp | dns | recycle


class _DebateStartReq(_BaseModel):
    topic: str
    team_size: int = 0
    rounds: int = 3
    length_mode: str = "amplia"
    debate_style: str = "parlamentario"
    simple_language: bool = False
    judge_model: _Opt[str] = None


class _DebateFollowupReq(_BaseModel):
    debate_state: _Dict[str, _Any]
    question: str
    target_side: str = "both"


class _DebateExportReq(_BaseModel):
    payload: _Dict[str, _Any]


def _exec_first_registered(candidates: _List[str], raw_params: _Dict[str, _Any]) -> _Dict[str, _Any]:
    """Ejecuta la primera acción registrada en ACTION_REGISTRY mapeando parámetros compatibles."""
    for name in candidates:
        spec = ACTION_REGISTRY.get(name)
        if not spec:
            continue
        expected = list((spec.get("parameters") or {}).keys())
        mapped: _Dict[str, _Any] = {}
        if expected:
            for k in expected:
                if k in raw_params:
                    mapped[k] = raw_params[k]
                elif len(raw_params) == 1 and len(expected) == 1:
                    mapped[k] = next(iter(raw_params.values()))
        return execute_action(name, mapped)
    return {"status": "error", "message": f"Ninguna acción disponible entre {candidates}"}


def _send_media_vk(vk_code: int) -> None:
    """Envía una tecla virtual multimedia de Windows mediante user32.keybd_event."""
    user32 = _ctypes.windll.user32
    KEYEVENTF_EXTENDEDKEY = 0x0001
    KEYEVENTF_KEYUP = 0x0002
    user32.keybd_event(vk_code, 0, KEYEVENTF_EXTENDEDKEY, 0)
    user32.keybd_event(vk_code, 0, KEYEVENTF_EXTENDEDKEY | KEYEVENTF_KEYUP, 0)


@app.get("/api/telemetry/live")
async def api_telemetry_live(include_processes: bool = True, include_ports: bool = False):
    return await _asyncio.to_thread(
        studio_engine.get_live_telemetry,
        include_processes=include_processes,
        include_ports=include_ports,
    )


@app.post("/api/telemetry/kill/{pid}")
async def api_telemetry_kill(pid: int):
    return await _asyncio.to_thread(studio_engine.kill_process_safe, pid)


@app.post("/api/telemetry/diagnose")
async def api_telemetry_diagnose(model: _Opt[str] = None):
    preferred = model or getattr(agent_instance, "model", None)
    return await _asyncio.to_thread(studio_engine.diagnose_system_with_ai, preferred_model=preferred)


@app.post("/api/telemetry/optimize")
async def api_telemetry_optimize(req: _OptimizeReq):
    op = (req.op or "").strip().lower()
    if op == "dns":
        res = await _asyncio.to_thread(_exec_first_registered, ["sys_flush_dns_cache", "net_flush_dns"], {})
    elif op == "temp":
        res = await _asyncio.to_thread(_exec_first_registered, ["sys_clean_temp_files", "clean_temp_files"], {})
    elif op == "recycle":
        res = await _asyncio.to_thread(_exec_first_registered, ["sys_empty_recycle_bin", "empty_recycle_bin"], {})
    else:
        return JSONResponse(status_code=400, content={"status": "error", "message": f"Operación desconocida: {op}"})
    return res


@app.get("/api/vault")
async def api_vault_get():
    return await _asyncio.to_thread(studio_engine.get_vault_state)


@app.post("/api/vault/pause")
async def api_vault_pause(req: _VaultPauseReq):
    return await _asyncio.to_thread(studio_engine.set_vault_paused, req.paused)


@app.post("/api/vault/clip/{clip_id}/pin")
async def api_vault_clip_pin(clip_id: str):
    return await _asyncio.to_thread(studio_engine.toggle_clip_pin, clip_id)


@app.delete("/api/vault/clip/{clip_id}")
async def api_vault_clip_delete(clip_id: str):
    return await _asyncio.to_thread(studio_engine.delete_clip_item, clip_id)


@app.post("/api/vault/clear")
async def api_vault_clear():
    return await _asyncio.to_thread(studio_engine.clear_unpinned_clips)


@app.post("/api/vault/clip/copy")
async def api_vault_clip_copy(req: _ClipCopyReq):
    res = await _asyncio.to_thread(_exec_first_registered, ["clipboard_set_text", "clipboard_copy"], {"text": req.text})
    if res.get("status") != "error":
        await _asyncio.to_thread(studio_engine.capture_clipboard_text, req.text)
    return res


@app.post("/api/vault/note")
async def api_vault_note_save(req: _NoteSaveReq):
    return await _asyncio.to_thread(
        studio_engine.save_note_full,
        req.title,
        req.content,
        req.original_filename,
    )


@app.delete("/api/vault/note/{filename}")
async def api_vault_note_delete(filename: str):
    return await _asyncio.to_thread(studio_engine.delete_note_file, filename)


@app.post("/api/vault/task/toggle/{task_id}")
async def api_vault_task_toggle(task_id: int):
    return await _asyncio.to_thread(studio_engine.toggle_personal_task, task_id)


def _tasks_file_path() -> _Path:
    return config.TODO_FILE


def _add_personal_task_sync(title: str, priority: str, category: str) -> _Dict[str, _Any]:
    clean_title = (title or "").strip()
    if not clean_title:
        return {"status": "error", "message": "El título de la tarea no puede estar vacío."}
    if "todo_add_task" in ACTION_REGISTRY:
        res = execute_action("todo_add_task", {"task": clean_title, "priority": priority or "media"})
        if res.get("status") != "error":
            return {"status": "ok", "action_result": res, "vault": studio_engine.get_vault_state()}
    path = _tasks_file_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tasks: _List[_Any] = []
    if path.exists():
        try:
            loaded = json.loads(path.read_text(encoding="utf-8", errors="replace"))
            if isinstance(loaded, list):
                tasks = loaded
        except Exception:
            tasks = []
    max_id = max([int(t.get("id", 0)) for t in tasks if isinstance(t, dict) and str(t.get("id", "")).isdigit()] + [0])
    new_task = {
        "id": max_id + 1,
        "task": clean_title,
        "priority": priority or "media",
        "created_at": _dt.now().strftime("%Y-%m-%d %H:%M"),
        "completed": False,
    }
    tasks.append(new_task)
    path.write_text(json.dumps(tasks, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"status": "ok", "task": new_task, "vault": studio_engine.get_vault_state()}


def _delete_personal_task_sync(task_id: int) -> _Dict[str, _Any]:
    for act in ("todo_delete_task", "todo_delete", "todo_remove"):
        if act in ACTION_REGISTRY:
            res = execute_action(act, {"task_id": task_id})
            if res.get("status") != "error":
                return {"status": "ok", "action_result": res, "vault": studio_engine.get_vault_state()}
    path = _tasks_file_path()
    if not path.exists():
        return {"status": "error", "message": "No existe archivo de tareas."}
    try:
        loaded = json.loads(path.read_text(encoding="utf-8", errors="replace"))
        if not isinstance(loaded, list):
            loaded = []
    except Exception:
        loaded = []
    new_list = [t for i, t in enumerate(loaded) if not ((isinstance(t, dict) and int(t.get("id", i + 1)) == task_id) or (not isinstance(t, dict) and (i + 1) == task_id))]
    path.write_text(json.dumps(new_list, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"status": "ok", "removed": len(loaded) - len(new_list), "vault": studio_engine.get_vault_state()}


@app.post("/api/vault/task")
async def api_vault_task_add(req: _TaskCreateReq):
    return await _asyncio.to_thread(_add_personal_task_sync, req.title, req.priority, req.category)


@app.delete("/api/vault/task/{task_id}")
async def api_vault_task_delete(task_id: int):
    return await _asyncio.to_thread(_delete_personal_task_sync, task_id)


@app.get("/api/focus/state")
async def api_focus_state(refresh: bool = False):
    return await _asyncio.to_thread(studio_engine.get_focus_zenith_state, refresh_zenith=refresh)


@app.post("/api/focus/complete")
async def api_focus_complete(req: _FocusCompleteReq):
    return await _asyncio.to_thread(
        studio_engine.record_focus_session,
        req.task_title,
        req.subject,
        req.minutes,
        req.preset,
    )


@app.get("/api/council/seats")
async def api_council_seats():
    return {"status": "ok", "seats": studio_engine.COUNCIL_DEFAULT_SEATS}


@app.post("/api/council/ask-stream")
async def api_council_ask_stream(req: _CouncilAskReq):
    q: "_queue.Queue[_Any]" = _queue.Queue()
    _DONE = object()

    def _on_event(ev: _Dict[str, _Any]) -> None:
        q.put(ev)

    def _worker() -> None:
        try:
            judge = req.judge_model or getattr(agent_instance, "model", None)
            result = studio_engine.run_council_stream(
                prompt=req.prompt,
                seat_ids=req.seat_ids,
                judge_model=judge,
                event_cb=_on_event,
            )
            if isinstance(result, dict) and result.get("status") == "error":
                q.put({"type": "error", "message": result.get("message", "Error en el Consejo Multi-IA")})
        except Exception as exc:
            q.put({"type": "error", "message": str(exc)})
        finally:
            q.put(_DONE)

    _threading.Thread(target=_worker, daemon=True).start()

    async def _stream():
        while True:
            item = await _asyncio.to_thread(q.get)
            if item is _DONE:
                break
            yield (json.dumps(item, ensure_ascii=False) + "\n").encode("utf-8")

    return StreamingResponse(_stream(), media_type="application/x-ndjson")


@app.get("/api/spotlight/index")
async def api_spotlight_index():
    return await _asyncio.to_thread(studio_engine.get_spotlight_index)


@app.post("/api/apps/launch")
async def api_apps_launch(req: _AppLaunchReq, request: Request):
    client_host = request.client.host if request.client else "127.0.0.1"
    extras_engine.record_audit("remote", "app_launch", str(req.app_name), client_host)
    return await _asyncio.to_thread(_exec_first_registered, ["app_launch"], {"app_name": req.app_name})


@app.post("/api/action/run")
async def api_action_run(req: _ActionRunReq, request: Request):
    if req.action not in ACTION_REGISTRY:
        return JSONResponse(status_code=404, content={"status": "error", "message": f"Acción '{req.action}' no existe."})
    client_host = request.client.host if request.client else "127.0.0.1"
    extras_engine.record_audit("action", req.action, json.dumps(req.params or {}, ensure_ascii=False)[:120], client_host)
    return await _asyncio.to_thread(execute_action, req.action, req.params or {})


@app.post("/api/media/control")
async def api_media_control(req: _MediaControlReq):
    from evo.actions import suite as actions_suite
    cmd = (req.command or "status").strip().lower()
    action_res: _Dict[str, _Any] = {"status": "ok", "command": cmd}
    vk_map = {
        "play_pause": 0xB3,
        "next": 0xB0,
        "prev": 0xB1,
        "mute": 0xAD,
        "vol_up": 0xAF,
        "vol_down": 0xAE,
    }
    action_candidates = {
        "play_pause": ["media_play_pause", "audio_media_play_pause"],
        "next": ["media_next_track", "audio_media_next"],
        "prev": ["media_prev_track", "audio_media_prev"],
        "mute": ["audio_mute_toggle", "media_volume_mute_toggle"],
        "vol_up": ["audio_volume_up"],
        "vol_down": ["audio_volume_down"],
    }
    if cmd in vk_map:
        cands = [c for c in action_candidates.get(cmd, []) if c in ACTION_REGISTRY]
        if cands:
            extra_p = {"step": 6} if cmd in ("vol_up", "vol_down") else {}
            action_res = await _asyncio.to_thread(_exec_first_registered, cands, extra_p)
            if action_res.get("status") != "ok":
                await _asyncio.to_thread(_send_media_vk, vk_map[cmd])
                action_res = {"status": "ok", "command": cmd, "via": "vk_fallback"}
        elif cmd == "vol_up" and "audio_set_volume" in ACTION_REGISTRY and "audio_get_volume" in ACTION_REGISTRY:
            cur = await _asyncio.to_thread(execute_action, "audio_get_volume", {})
            lvl = int(cur.get("volume", cur.get("volumen", 50)))
            action_res = await _asyncio.to_thread(execute_action, "audio_set_volume", {"level": min(100, lvl + 6)})
        elif cmd == "vol_down" and "audio_set_volume" in ACTION_REGISTRY and "audio_get_volume" in ACTION_REGISTRY:
            cur = await _asyncio.to_thread(execute_action, "audio_get_volume", {})
            lvl = int(cur.get("volume", cur.get("volumen", 50)))
            action_res = await _asyncio.to_thread(execute_action, "audio_set_volume", {"level": max(0, lvl - 6)})
        else:
            await _asyncio.to_thread(_send_media_vk, vk_map[cmd])
            action_res = {"status": "ok", "command": cmd, "via": "vk"}

    vol_info: _Dict[str, _Any] = {}
    if "audio_get_volume" in ACTION_REGISTRY:
        vol_info = await _asyncio.to_thread(execute_action, "audio_get_volume", {})

    if cmd in ("next", "prev", "play_pause", "stop") and action_res.get("via") == "smtc":
        media_info = {
            "active": True,
            "app": action_res.get("app", ""),
            "playback_status": action_res.get("playback_status", ""),
            "title": action_res.get("title", ""),
            "artist": action_res.get("artist", ""),
        }
    else:
        media_info = await _asyncio.to_thread(actions_suite.get_media_session_status)

    return {"status": "ok", "action": action_res, "audio": vol_info, "media": media_info}


@app.get("/api/music/state")
async def api_music_state(include_thumb: bool = True):
    from evo.actions import suite as actions_suite
    media = await _asyncio.to_thread(actions_suite.get_rich_music_state, include_thumb=include_thumb)
    vol_info: _Dict[str, _Any] = {}
    if "audio_get_volume" in ACTION_REGISTRY:
        vol_info = await _asyncio.to_thread(execute_action, "audio_get_volume", {})
    return {"status": "ok", "audio": vol_info, "media": media}


@app.get("/api/music/peak")
async def api_music_peak():
    from evo.actions import suite as actions_suite
    peak = await _asyncio.to_thread(actions_suite.get_system_audio_peak)
    return {"status": "ok", "peak": round(float(peak), 4)}


@app.post("/api/music/volume")
async def api_music_volume(req: _MusicVolumeReq):
    lvl = max(0, min(100, int(req.level)))
    res: _Dict[str, _Any] = {"status": "ok", "volumen": lvl}
    if "audio_set_volume" in ACTION_REGISTRY:
        res = await _asyncio.to_thread(execute_action, "audio_set_volume", {"level": lvl})
        if lvl > 0 and "audio_get_volume" in ACTION_REGISTRY:
            cur = await _asyncio.to_thread(execute_action, "audio_get_volume", {})
            if cur.get("silenciado") and "audio_mute_toggle" in ACTION_REGISTRY:
                await _asyncio.to_thread(execute_action, "audio_mute_toggle", {})
    vol_info = await _asyncio.to_thread(execute_action, "audio_get_volume", {}) if "audio_get_volume" in ACTION_REGISTRY else res
    return {"status": "ok", "action": res, "audio": vol_info}


@app.post("/api/music/seek")
async def api_music_seek(req: _MusicSeekReq):
    from evo.actions import suite as actions_suite
    return await _asyncio.to_thread(actions_suite.seek_media_position, int(req.position_sec))


@app.post("/api/music/launch-spotify")
async def api_music_launch_spotify():
    res = await _asyncio.to_thread(_exec_first_registered, ["app_launch"], {"app_name": "Spotify"})
    return {"status": "ok", "launch": res}


@app.get("/api/models/catalog")
async def api_models_catalog(live_refresh: bool = False):
    return await _asyncio.to_thread(studio_engine.get_models_catalog, live_refresh=live_refresh)


def _stream_debate_job(worker_fn) -> StreamingResponse:
    q: "_queue.Queue[_Any]" = _queue.Queue()
    _DONE = object()

    def _on_event(ev: _Dict[str, _Any]) -> None:
        q.put(ev)

    def _runner() -> None:
        try:
            res = worker_fn(_on_event)
            if isinstance(res, dict) and res.get("status") == "error":
                q.put({"event": "debate_error", "message": res.get("message", "Error en Modo Debate")})
        except Exception as exc:
            q.put({"event": "debate_error", "message": str(exc)})
        finally:
            q.put(_DONE)

    _threading.Thread(target=_runner, daemon=True).start()

    async def _stream():
        while True:
            item = await _asyncio.to_thread(q.get)
            if item is _DONE:
                break
            yield (json.dumps(item, ensure_ascii=False) + "\n").encode("utf-8")

    return StreamingResponse(_stream(), media_type="application/x-ndjson")


@app.post("/api/debate/start-stream")
async def api_debate_start_stream(req: _DebateStartReq):
    return _stream_debate_job(
        lambda cb: studio_engine.run_debate_stream(
            topic=req.topic,
            team_size=req.team_size,
            rounds=req.rounds,
            length_mode=req.length_mode,
            debate_style=req.debate_style,
            simple_language=req.simple_language,
            judge_model=req.judge_model,
            event_cb=cb,
        )
    )


@app.post("/api/debate/followup-stream")
async def api_debate_followup_stream(req: _DebateFollowupReq):
    return _stream_debate_job(
        lambda cb: studio_engine.run_debate_followup_stream(
            debate_state=req.debate_state,
            question=req.question,
            target_side=req.target_side,
            event_cb=cb,
        )
    )


_DEBATE_EXPORT_STORE: _Dict[str, tuple[str, str]] = {}


def _chunked_stream_response(
    data_bytes: bytes,
    media_type: str,
    headers: _Dict[str, str] | None = None,
):
    """Envía cargas grandes en bloques de 16 KB para evitar cierres TCP abruptos en Windows."""
    from fastapi.responses import StreamingResponse

    async def _chunk_gen():
        chunk_size = 16384
        if not data_bytes:
            yield b""
            return
        for offset in range(0, len(data_bytes), chunk_size):
            yield data_bytes[offset : offset + chunk_size]
            await _asyncio.sleep(0)

    return StreamingResponse(_chunk_gen(), media_type=media_type, headers=dict(headers or {}))


@app.post("/api/debate/export-html")
async def api_debate_export_html(req: _DebateExportReq):
    import json as _json
    import uuid
    from evo.engines import debate_export
    if not isinstance(req.payload, dict) or not req.payload.get("topic"):
        return JSONResponse(status_code=400, content={"status": "error", "message": "No hay un debate completado para exportar."})
    filename, html_doc, stats = await _asyncio.to_thread(debate_export.build_debate_html_report, req.payload)
    eid = uuid.uuid4().hex[:12]
    _DEBATE_EXPORT_STORE[eid] = (filename, html_doc)
    while len(_DEBATE_EXPORT_STORE) > config.DEBATE_EXPORT_CACHE_MAX:
        _DEBATE_EXPORT_STORE.pop(next(iter(_DEBATE_EXPORT_STORE)))
    body_bytes = _json.dumps(
        {
            "status": "ok",
            "export_id": eid,
            "preview_url": f"/api/debate/export-preview/{eid}",
            "filename": filename,
            "html": html_doc,
            "stats": stats,
        },
        ensure_ascii=False,
    ).encode("utf-8")
    return _chunked_stream_response(
        body_bytes,
        media_type="application/json; charset=utf-8",
        headers={"Cache-Control": "no-store"},
    )


@app.get("/api/debate/export-preview/{export_id}")
async def api_debate_export_preview(export_id: str, download: bool = False):
    entry = _DEBATE_EXPORT_STORE.get(export_id)
    if not entry:
        return JSONResponse(status_code=404, content={"status": "error", "message": "Dossier HTML no encontrado o expirado."})
    filename, html_doc = entry
    headers = {"Cache-Control": "no-store"}
    if download:
        headers["Content-Disposition"] = f'attachment; filename="{filename}"'
    return _chunked_stream_response(
        html_doc.encode("utf-8"),
        media_type="text/html; charset=utf-8",
        headers=headers,
    )


# ==============================================================================
# ENDPOINTS PRO (BLOQUES 1-4): REMOTO, AUDIO POR APP, ESCENAS, MEMORIA Y PIN
# ==============================================================================

class _RemoteMouseReq(BaseModel):
    op: str = "move"
    dx: float = 0.0
    dy: float = 0.0
    button: str = "left"
    clicks: int = 1


class _RemoteTapReq(BaseModel):
    norm_x: float
    norm_y: float
    button: str = "left"
    clicks: int = 1


class _RemoteKeyReq(BaseModel):
    text: Optional[str] = None
    key: Optional[str] = None
    hotkey: Optional[str] = None


class _OpenUrlReq(BaseModel):
    url: str


class _AppVolReq(BaseModel):
    app_name: str
    volume: Optional[int] = None
    muted: Optional[bool] = None


class _SceneSaveReq(BaseModel):
    id: Optional[str] = None
    name: str
    subtitle: Optional[str] = ""
    icon: Optional[str] = "✦"
    steps: list


class _PowerReq(BaseModel):
    mode: str
    delay_seconds: int = 30


class _AssistReq(BaseModel):
    question: Optional[str] = ""


class _MemorySetReq(BaseModel):
    key: str
    value: str
    category: Optional[str] = "preferencia"


class _WakeToggleReq(BaseModel):
    enabled: bool


class _SecurityConfigReq(BaseModel):
    pin_enabled: bool
    new_pin: Optional[str] = None
    rotate_sessions: bool = False


class _SecurityUnlockReq(BaseModel):
    pin: str


@app.get("/api/remote/screen")
async def api_remote_screen(max_width: int = 960, quality: int = 62):
    res = await run_in_threadpool(extras_engine.capture_remote_screen_preview, max_width, quality)
    body = json.dumps(res, ensure_ascii=False).encode("utf-8")
    return _chunked_stream_response(body, media_type="application/json; charset=utf-8", headers={"Cache-Control": "no-store"})


@app.post("/api/remote/mouse")
async def api_remote_mouse(req: _RemoteMouseReq):
    op = (req.op or "move").lower()
    if op == "click":
        return await run_in_threadpool(extras_engine.remote_mouse_click, req.button, req.clicks)
    if op == "scroll":
        return await run_in_threadpool(extras_engine.remote_mouse_scroll, int(round(req.dy)))
    return await run_in_threadpool(extras_engine.remote_mouse_move, req.dx, req.dy)


@app.post("/api/remote/tap")
async def api_remote_tap(req: _RemoteTapReq, request: Request):
    client_host = request.client.host if request.client else "127.0.0.1"
    extras_engine.record_audit("remote", "screen_tap", f"({req.norm_x:.2f}, {req.norm_y:.2f}) {req.button}", client_host)
    return await run_in_threadpool(extras_engine.remote_tap_screen, req.norm_x, req.norm_y, req.button, req.clicks)


@app.post("/api/remote/key")
async def api_remote_key(req: _RemoteKeyReq, request: Request):
    client_host = request.client.host if request.client else "127.0.0.1"
    extras_engine.record_audit("remote", "keyboard", str(req.hotkey or req.key or req.text or "")[:80], client_host)
    return await run_in_threadpool(extras_engine.remote_keyboard_input, req.text, req.key, req.hotkey)


@app.get("/api/files/list")
async def api_files_list(root: str = "downloads", limit: int = 35):
    return await run_in_threadpool(extras_engine.list_transfer_files, root, limit)


@app.post("/api/files/upload")
async def api_files_upload(request: Request, file: UploadFile = File(...), root: str = Form("downloads")):
    raw = await file.read()
    if len(raw) > 50 * 1024 * 1024:
        return JSONResponse(status_code=413, content={"status": "error", "message": "Archivo demasiado grande (máx 50 MB)."})
    client_host = request.client.host if request.client else "127.0.0.1"
    res = await run_in_threadpool(extras_engine.save_uploaded_transfer_file, root, file.filename or "archivo.bin", raw)
    extras_engine.record_audit("airdrop", "file_upload", f"{res.get('filename')} -> {root}", client_host, res.get("status", "ok"))
    return res


@app.get("/api/files/download")
async def api_files_download(request: Request, root: str = Query("downloads"), name: str = Query(...)):
    path = await run_in_threadpool(extras_engine.resolve_download_transfer_file, root, name)
    if path is None:
        raise HTTPException(status_code=404, detail="Archivo no encontrado o fuera de carpeta permitida.")
    client_host = request.client.host if request.client else "127.0.0.1"
    extras_engine.record_audit("airdrop", "file_download", f"{root}/{path.name}", client_host)
    return FileResponse(path, filename=path.name, media_type="application/octet-stream")


@app.post("/api/files/open-url")
async def api_files_open_url(req: _OpenUrlReq, request: Request):
    client_host = request.client.host if request.client else "127.0.0.1"
    res = await run_in_threadpool(extras_engine.open_remote_url_on_pc, req.url)
    extras_engine.record_audit("airdrop", "open_url", req.url[:140], client_host, res.get("status", "ok"))
    return res


@app.get("/api/audio/sessions")
async def api_audio_sessions():
    return await run_in_threadpool(extras_engine.list_app_audio_sessions)


@app.post("/api/audio/app-volume")
async def api_audio_app_volume(req: _AppVolReq, request: Request):
    client_host = request.client.host if request.client else "127.0.0.1"
    res = await run_in_threadpool(extras_engine.set_app_audio_volume, req.app_name, req.volume, req.muted)
    extras_engine.record_audit("audio", "app_volume", f"{req.app_name} vol={req.volume} mute={req.muted}", client_host, res.get("status", "ok"))
    return res


@app.get("/api/scenes")
async def api_scenes_list():
    return await run_in_threadpool(extras_engine.list_scenes)


@app.post("/api/scenes")
async def api_scenes_save(req: _SceneSaveReq):
    return await run_in_threadpool(extras_engine.save_scene, req.model_dump())


@app.delete("/api/scenes/{scene_id}")
async def api_scenes_delete(scene_id: str):
    return await run_in_threadpool(extras_engine.delete_scene, scene_id)


@app.post("/api/scenes/{scene_id}/run")
async def api_scenes_run(scene_id: str, request: Request):
    client_host = request.client.host if request.client else "127.0.0.1"
    res = await run_in_threadpool(extras_engine.execute_scene, scene_id)
    extras_engine.record_audit("scenes", f"scene:{scene_id}", res.get("message", ""), client_host, res.get("status", "ok"))
    return res


@app.get("/api/power/status")
async def api_power_status():
    return await run_in_threadpool(extras_engine.get_power_timer_status)


@app.post("/api/power/action")
async def api_power_action(req: _PowerReq, request: Request):
    client_host = request.client.host if request.client else "127.0.0.1"
    res = await run_in_threadpool(extras_engine.trigger_power_action, req.mode, req.delay_seconds)
    extras_engine.record_audit("power", req.mode, res.get("message", ""), client_host, res.get("status", "ok"))
    return res


@app.post("/api/power/cancel")
async def api_power_cancel(request: Request):
    client_host = request.client.host if request.client else "127.0.0.1"
    res = await run_in_threadpool(extras_engine.cancel_power_timer)
    extras_engine.record_audit("power", "cancel_timer", res.get("message", ""), client_host)
    return res


@app.post("/api/context/assist")
async def api_context_assist(req: _AssistReq, request: Request):
    client_host = request.client.host if request.client else "127.0.0.1"
    res = await run_in_threadpool(extras_engine.assist_active_window, req.question or "")
    extras_engine.record_audit("context", "assist_window", str(res.get("process_name") or req.question or "")[:120], client_host, res.get("status", "ok"))
    return res


@app.get("/api/memory")
async def api_memory_list():
    return await run_in_threadpool(extras_engine.list_user_memory)


@app.post("/api/memory")
async def api_memory_set(req: _MemorySetReq):
    return await run_in_threadpool(extras_engine.set_user_memory, req.key, req.value, req.category or "preferencia")


@app.delete("/api/memory/{key}")
async def api_memory_delete(key: str):
    return await run_in_threadpool(extras_engine.delete_user_memory, key)


@app.get("/api/wakeword/status")
async def api_wakeword_status():
    return await run_in_threadpool(extras_engine.get_wakeword_status, None)


@app.post("/api/wakeword/toggle")
async def api_wakeword_toggle(req: _WakeToggleReq):
    return await run_in_threadpool(extras_engine.toggle_wakeword, req.enabled)


@app.get("/api/wakeword/poll")
async def api_wakeword_poll(since: int = 0):
    return await run_in_threadpool(extras_engine.get_wakeword_status, since)


@app.get("/api/security/status")
async def api_security_status(request: Request):
    client_host = request.client.host if request.client else "127.0.0.1"
    token = request.headers.get("X-Evo-Remote-Token") or request.cookies.get("evo_remote_token")
    return extras_engine.get_security_public_status(client_host, token)


@app.post("/api/security/config")
async def api_security_config(req: _SecurityConfigReq, request: Request):
    client_host = request.client.host if request.client else "127.0.0.1"
    if not extras_engine.is_local_client_host(client_host):
        return JSONResponse(status_code=403, content={"status": "error", "message": "La configuración del PIN sólo puede modificarse desde el propio ordenador local."})
    return await run_in_threadpool(extras_engine.configure_remote_pin, req.pin_enabled, req.new_pin, req.rotate_sessions)


@app.post("/api/security/unlock")
async def api_security_unlock(req: _SecurityUnlockReq, request: Request):
    client_host = request.client.host if request.client else "127.0.0.1"
    res = await run_in_threadpool(extras_engine.unlock_remote_with_pin, req.pin, client_host)
    if res.get("status") != "ok":
        return JSONResponse(status_code=401, content=res)
    resp = JSONResponse(content=res)
    resp.set_cookie(key="evo_remote_token", value=res["token"], max_age=12 * 3600, samesite="lax", path="/")
    return resp


@app.get("/api/audit")
async def api_audit_list(limit: int = 80):
    return {"status": "ok", "items": extras_engine.list_audit_log(limit)}


@app.post("/api/audit/clear")
async def api_audit_clear():
    return extras_engine.clear_audit_log()


def get_lan_ip() -> str:
    """Detecta la IP local de la tarjeta de red / Wi-Fi del ordenador."""
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "127.0.0.1"


def generate_qr_data_uri(data_str: str) -> str:
    """Genera un código QR localmente en base64 PNG de alta nitidez sin depender de APIs externas."""
    try:
        import qrcode
        qr = qrcode.QRCode(
            version=None,
            error_correction=qrcode.constants.ERROR_CORRECT_M,
            box_size=8,
            border=2,
        )
        qr.add_data(data_str)
        qr.make(fit=True)
        img = qr.make_image(fill_color="#000000", back_color="#ffffff")
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        b64 = base64.b64encode(buf.getvalue()).decode("utf-8")
        return f"data:image/png;base64,{b64}"
    except Exception as e:
        return f"https://api.qrserver.com/v1/create-qr-code/?size=320x320&margin=12&data={urllib.parse.quote(data_str)}"


@app.get("/api/remote-info")
async def get_remote_info():
    """Devuelve los datos de conexión y las URLs con códigos QR (HTTP y HTTPS) para control remoto desde el móvil."""
    lan_ip = get_lan_ip()
    http_port = config.SERVER_PORT
    https_port = config.HTTPS_PORT
    http_url = f"http://{lan_ip}:{http_port}"
    https_url = f"https://{lan_ip}:{https_port}"
    
    cert_path = config.SSL_CERT_FILE
    key_path = config.SSL_KEY_FILE
    has_ssl = cert_path.exists() and key_path.exists()
    
    http_qr = generate_qr_data_uri(http_url)
    https_qr = generate_qr_data_uri(https_url)
    active_url = https_url if has_ssl else http_url
    active_qr = https_qr if has_ssl else http_qr
    
    return {
        "status": "ok",
        "lan_ip": lan_ip,
        "has_ssl": has_ssl,
        "http_url": http_url,
        "https_url": https_url,
        "mobile_url_http": http_url,
        "mobile_url_https": https_url,
        "remote_url": active_url,
        "http_port": http_port,
        "https_port": https_port,
        "http_qr": http_qr,
        "https_qr": https_qr,
        "qr_code_http": http_qr,
        "qr_code_https": https_qr,
        "qr_url": active_qr,
        "message": f"Conecta tu teléfono a la misma red Wi-Fi y abre: {active_url}"
    }


def free_ports(*ports):
    """Detecta y cierra automáticamente cualquier proceso previo que bloquee los puertos de Evo."""
    curr_pid = os.getpid()
    try:
        import psutil
        for p in ports:
            for conn in psutil.net_connections(kind='inet'):
                if conn.laddr and conn.laddr.port == p and conn.status == 'LISTEN':
                    if conn.pid and conn.pid != curr_pid:
                        try:
                            proc = psutil.Process(conn.pid)
                            print(f"Liberando puerto {p} bloqueado por proceso anterior (PID {conn.pid})...")
                            proc.kill()
                            proc.wait(timeout=1.5)
                        except Exception:
                            pass
    except Exception:
        pass

    if sys.platform == "win32":
        for p in ports:
            try:
                out = subprocess.check_output(f'netstat -ano | findstr :{p}', shell=True, text=True, errors="replace", stderr=subprocess.DEVNULL)
                for line in out.strip().splitlines():
                    if "LISTENING" in line.upper():
                        parts = line.strip().split()
                        if len(parts) >= 2 and parts[1].endswith(f":{p}"):
                            pid = parts[-1]
                            if pid.isdigit() and int(pid) != curr_pid and int(pid) > 0:
                                subprocess.run(f'taskkill /F /PID {pid}', shell=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            except Exception:
                pass


def launch_web_server(host: Optional[str] = None, port: Optional[int] = None, auto_open: Optional[bool] = None):
    """Inicia el servidor Uvicorn en HTTP y HTTPS leyendo los valores por defecto desde `config.json`."""
    host = host or config.SERVER_HOST
    port = int(port or config.SERVER_PORT)
    https_port = int(config.HTTPS_PORT)
    if auto_open is None:
        auto_open = config.AUTO_OPEN_BROWSER
    config.SERVER_PORT = port
    free_ports(port, https_port)
    time.sleep(0.3)
    lan_ip = get_lan_ip()
    url_local = f"http://127.0.0.1:{port}"
    url_remote_http = f"http://{lan_ip}:{port}"
    url_remote_https = f"https://{lan_ip}:{https_port}"
    
    cert_path = config.SSL_CERT_FILE
    key_path = config.SSL_KEY_FILE
    has_ssl = cert_path.exists() and key_path.exists()

    if has_ssl:
        def _run_https():
            try:
                config_https = uvicorn.Config(
                    app,
                    host=host,
                    port=https_port,
                    ssl_keyfile=str(key_path),
                    ssl_certfile=str(cert_path),
                    log_level="warning"
                )
                server_https = uvicorn.Server(config_https)
                server_https.run()
            except Exception as e:
                print(f"Aviso al iniciar HTTPS en 8443: {e}")

        t_https = threading.Thread(target=_run_https, daemon=True)
        t_https.start()

    print(f"\n✦ Evo AI Desktop Assistant Web Server iniciado")
    print(f"✦ Acceso Local en este PC: {url_local}")
    print(f"✦ Acceso Remoto Móvil HTTP: {url_remote_http}")
    if has_ssl:
        print(f"✦ Acceso Remoto Móvil HTTPS (Voz en Vivo Continua): {url_remote_https}")
    print(f"✦ Escanea el código QR en la interfaz para controlar desde el móvil")
    print(f"✦ Total de acciones disponibles: {len(ACTION_REGISTRY)}")
    cfg_check = config.validate_config()
    if not cfg_check.get("complete"):
        missing_names = ", ".join(f["key"] for f in cfg_check.get("missing_fields", []))
        print(f"✦ AVISO: Faltan datos en config.json ({missing_names}). Se abrirá el asistente de configuración en la web.")
    print(f"✦ Pulsa Ctrl+C en la terminal para detener el servidor.\n")
    
    if auto_open:
        def _open():
            time.sleep(1.0)
            webbrowser.open(url_local)
        threading.Thread(target=_open, daemon=True).start()

    uvicorn.run(app, host=host, port=port, log_level="warning")


if __name__ == "__main__":
    launch_web_server()
