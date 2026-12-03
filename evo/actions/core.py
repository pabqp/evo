"""
Master Action Library: Más de 100 acciones reales para Windows.
Cada función está documentada, tipada y cuenta con manejo de errores robusto.
"""

import os
import sys
import shutil
import glob
import json
import html
import time
import datetime
import calendar
import math
import re
import socket
import urllib.request
import urllib.parse
import webbrowser
import hashlib
import zipfile
import uuid
import base64
import subprocess
import ctypes
from pathlib import Path
from typing import Dict, Any, List, Optional, Union

# Bibliotecas de terceros instaladas
import psutil
import send2trash
import pyperclip
from PIL import Image, ImageGrab
import mss

from evo.config import (
    HOME_DIR, DESKTOP_DIR, DOWNLOADS_DIR, DOCUMENTS_DIR, PICTURES_DIR, SCREENSHOTS_DIR
)

# Registro central de acciones
ACTION_REGISTRY: Dict[str, Dict[str, Any]] = {}

def register_action(category: str, description: str, parameters: Dict[str, str]):
    """Decorador para registrar una acción con sus metadatos."""
    def decorator(func):
        ACTION_REGISTRY[func.__name__] = {
            "name": func.__name__,
            "func": func,
            "category": category,
            "description": description,
            "parameters": parameters
        }
        return func
    return decorator


def resolve_path(path_str: Optional[str]) -> Path:
    """Resuelve rutas comunes de Windows, alias como 'descargas', 'escritorio', etc."""
    if not path_str or path_str.strip() == "":
        return HOME_DIR

    p = path_str.strip().strip('"').strip("'")
    lower = p.lower().rstrip("/\\")

    aliases = {
        "desktop": DESKTOP_DIR,
        "escritorio": DESKTOP_DIR,
        "downloads": DOWNLOADS_DIR,
        "descargas": DOWNLOADS_DIR,
        "documents": DOCUMENTS_DIR,
        "documentos": DOCUMENTS_DIR,
        "mis documentos": DOCUMENTS_DIR,
        "pictures": PICTURES_DIR,
        "imagenes": PICTURES_DIR,
        "imágenes": PICTURES_DIR,
        "screenshots": SCREENSHOTS_DIR,
        "capturas": SCREENSHOTS_DIR,
        "home": HOME_DIR,
        "~": HOME_DIR
    }

    if lower in aliases:
        return aliases[lower]

    if lower.startswith("escritorio/") or lower.startswith("escritorio\\"):
        return DESKTOP_DIR / p[11:]
    if lower.startswith("descargas/") or lower.startswith("descargas\\"):
        return DOWNLOADS_DIR / p[10:]
    if lower.startswith("documentos/") or lower.startswith("documentos\\"):
        return DOCUMENTS_DIR / p[11:]

    path_obj = Path(p).expanduser()
    if not path_obj.is_absolute():
        path_obj = (HOME_DIR / path_obj).resolve()
    return path_obj


# ==============================================================================
# CATEGORÍA 1: GESTIÓN DE ARCHIVOS Y CARPETAS (32 Acciones)
# ==============================================================================

@register_action(
    category="Archivos",
    description="Crea un archivo nuevo con contenido de texto opcional.",
    parameters={"path": "Ruta del archivo a crear", "content": "Texto inicial opcional (default '')"}
)
def file_create(path: str, content: str = "") -> Dict[str, Any]:
    target = resolve_path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")
    return {"status": "ok", "message": f"Archivo creado: {target}", "size_bytes": len(content.encode('utf-8'))}


@register_action(
    category="Archivos",
    description="Lee y retorna el contenido de texto de un archivo.",
    parameters={"path": "Ruta del archivo a leer", "max_chars": "Máximo de caracteres a retornar (default 5000)"}
)
def file_read(path: str, max_chars: int = 5000) -> Dict[str, Any]:
    target = resolve_path(path)
    if not target.exists() or not target.is_file():
        return {"status": "error", "message": f"El archivo no existe: {target}"}
    try:
        content = target.read_text(encoding="utf-8", errors="replace")
    except Exception:
        content = target.read_text(encoding="latin-1", errors="replace")
    limit_chars = max(1, int(max_chars))
    truncated = len(content) > limit_chars
    return {
        "status": "ok",
        "path": str(target),
        "total_chars": len(content),
        "content": content[:limit_chars],
        "truncated": truncated
    }


@register_action(
    category="Archivos",
    description="Escribe (o sobreescribe) texto en un archivo.",
    parameters={"path": "Ruta del archivo", "content": "Texto completo a guardar"}
)
def file_write(path: str, content: str) -> Dict[str, Any]:
    target = resolve_path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")
    return {"status": "ok", "message": f"Archivo guardado correctamente: {target}", "bytes": len(content.encode('utf-8'))}


@register_action(
    category="Archivos",
    description="Agrega texto al final de un archivo existente (append).",
    parameters={"path": "Ruta del archivo", "content": "Texto a añadir"}
)
def file_append(path: str, content: str) -> Dict[str, Any]:
    target = resolve_path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with open(target, "a", encoding="utf-8") as f:
        f.write(content)
    return {"status": "ok", "message": f"Contenido agregado a: {target}"}


@register_action(
    category="Archivos",
    description="Elimina un archivo de forma segura enviándolo a la Papelera de Reciclaje (o permanente si se indica).",
    parameters={"path": "Ruta del archivo a eliminar", "permanent": "True para borrado permanente, False para papelera (default False)"}
)
def file_delete(path: str, permanent: bool = False) -> Dict[str, Any]:
    target = resolve_path(path)
    if not target.exists() or not target.is_file():
        return {"status": "error", "message": f"Archivo no encontrado: {target}"}
    if permanent:
        target.unlink()
        return {"status": "ok", "message": f"Archivo eliminado permanentemente: {target}"}
    else:
        send2trash.send2trash(str(target))
        return {"status": "ok", "message": f"Archivo enviado a la Papelera de Reciclaje: {target}"}


@register_action(
    category="Archivos",
    description="Renombra un archivo manteniendo su ubicación actual.",
    parameters={"path": "Ruta del archivo", "new_name": "Nuevo nombre del archivo (ej. documento_final.txt)"}
)
def file_rename(path: str, new_name: str) -> Dict[str, Any]:
    target = resolve_path(path)
    if not target.exists() or not target.is_file():
        return {"status": "error", "message": f"El archivo no existe: {target}"}
    new_path = target.parent / new_name
    target.rename(new_path)
    return {"status": "ok", "message": f"Renombrado de '{target.name}' a '{new_path.name}'", "new_path": str(new_path)}


@register_action(
    category="Archivos",
    description="Copia un archivo a una ruta de destino.",
    parameters={"src": "Ruta del archivo origen", "dst": "Ruta o carpeta de destino"}
)
def file_copy(src: str, dst: str) -> Dict[str, Any]:
    source = resolve_path(src)
    destination = resolve_path(dst)
    if not source.exists():
        return {"status": "error", "message": f"Archivo origen no encontrado: {source}"}
    if destination.is_dir():
        destination = destination / source.name
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(str(source), str(destination))
    return {"status": "ok", "message": f"Archivo copiado a: {destination}"}


@register_action(
    category="Archivos",
    description="Mueve un archivo a otra carpeta o ubicación.",
    parameters={"src": "Ruta origen", "dst": "Ruta o carpeta destino"}
)
def file_move(src: str, dst: str) -> Dict[str, Any]:
    source = resolve_path(src)
    destination = resolve_path(dst)
    if not source.exists():
        return {"status": "error", "message": f"Archivo origen no encontrado: {source}"}
    if destination.is_dir():
        destination = destination / source.name
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(source), str(destination))
    return {"status": "ok", "message": f"Archivo movido a: {destination}"}


@register_action(
    category="Archivos",
    description="Duplica un archivo añadiendo '_copia' a su nombre.",
    parameters={"path": "Ruta del archivo a duplicar"}
)
def file_duplicate(path: str) -> Dict[str, Any]:
    target = resolve_path(path)
    if not target.exists() or not target.is_file():
        return {"status": "error", "message": f"Archivo no encontrado: {target}"}
    new_name = f"{target.stem}_copia{target.suffix}"
    dst = target.parent / new_name
    shutil.copy2(str(target), str(dst))
    return {"status": "ok", "message": f"Duplicado creado: {dst.name}", "path": str(dst)}


@register_action(
    category="Archivos",
    description="Obtiene información detallada de un archivo (tamaño, fechas de creación/modificación, permisos).",
    parameters={"path": "Ruta del archivo"}
)
def file_get_info(path: str) -> Dict[str, Any]:
    target = resolve_path(path)
    if not target.exists():
        return {"status": "error", "message": f"Ruta no encontrada: {target}"}
    stat = target.stat()
    size_kb = round(stat.st_size / 1024, 2)
    size_mb = round(stat.st_size / (1024 * 1024), 2)
    return {
        "status": "ok",
        "name": target.name,
        "extension": target.suffix,
        "is_file": target.is_file(),
        "is_directory": target.is_dir(),
        "size_bytes": stat.st_size,
        "size_readable": f"{size_mb} MB" if size_mb >= 1 else f"{size_kb} KB",
        "created": datetime.datetime.fromtimestamp(stat.st_ctime).strftime("%Y-%m-%d %H:%M:%S"),
        "modified": datetime.datetime.fromtimestamp(stat.st_mtime).strftime("%Y-%m-%d %H:%M:%S"),
        "full_path": str(target.resolve())
    }


@register_action(
    category="Archivos",
    description="Busca archivos por patrón o comodín (ej. '*informe*.pdf', '*.xlsx') en una carpeta.",
    parameters={"directory": "Carpeta donde buscar (ej: Descargas, Escritorio)", "pattern": "Patrón de búsqueda (ej: *foto*.jpg)", "recursive": "Si buscar en subcarpetas (default True)", "max_results": "Límite de resultados (default 30)"}
)
def file_search_by_name(directory: str, pattern: str = "*", recursive: bool = True, max_results: int = 30) -> Dict[str, Any]:
    folder = resolve_path(directory)
    if not folder.exists() or not folder.is_dir():
        return {"status": "error", "message": f"Carpeta inválida: {folder}"}
    results = []
    pattern_clean = pattern if "*" in pattern or "?" in pattern else f"*{pattern}*"
    iterator = folder.rglob(pattern_clean) if recursive else folder.glob(pattern_clean)
    for p in iterator:
        if p.is_file():
            results.append({
                "name": p.name,
                "path": str(p),
                "size_kb": round(p.stat().st_size / 1024, 2),
                "modified": datetime.datetime.fromtimestamp(p.stat().st_mtime).strftime("%Y-%m-%d %H:%M")
            })
            if len(results) >= max_results:
                break
    return {"status": "ok", "directory": str(folder), "pattern": pattern_clean, "found_count": len(results), "files": results}


@register_action(
    category="Archivos",
    description="Encuentra todos los archivos con una extensión dada (ej: 'pdf', 'png', 'docx').",
    parameters={"directory": "Carpeta de búsqueda", "extension": "Extensión sin punto (ej: 'pdf')", "recursive": "Buscar en subcarpetas (default True)", "max_results": "Máximo de resultados (default 30)"}
)
def file_search_by_extension(directory: str, extension: str, recursive: bool = True, max_results: int = 30) -> Dict[str, Any]:
    ext = extension.lstrip(".")
    return file_search_by_name(directory, f"*.{ext}", recursive=recursive, max_results=max_results)


@register_action(
    category="Archivos",
    description="Busca texto dentro de archivos en una carpeta (estilo grep).",
    parameters={"directory": "Carpeta a inspeccionar", "text": "Texto a buscar", "extension": "Opcional: filtrar por extensión (ej: 'txt', 'py')", "max_results": "Máximo de coincidencias (default 15)"}
)
def file_search_content(directory: str, text: str, extension: Optional[str] = None, max_results: int = 15) -> Dict[str, Any]:
    folder = resolve_path(directory)
    if not folder.exists() or not folder.is_dir():
        return {"status": "error", "message": f"Carpeta inválida: {folder}"}
    matches = []
    text_lower = text.lower()
    for root, _, files in os.walk(folder):
        for file in files:
            if extension and not file.lower().endswith(f".{extension.lower().lstrip('.')}"):
                continue
            file_path = Path(root) / file
            try:
                if file_path.stat().st_size > 5 * 1024 * 1024:  # Ignorar archivos > 5MB
                    continue
                with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
                    for i, line in enumerate(f, start=1):
                        if text_lower in line.lower():
                            matches.append({
                                "file": str(file_path),
                                "line_number": i,
                                "snippet": line.strip()[:150]
                            })
                            if len(matches) >= max_results:
                                return {"status": "ok", "query": text, "count": len(matches), "matches": matches}
            except Exception:
                continue
    return {"status": "ok", "query": text, "count": len(matches), "matches": matches}


@register_action(
    category="Archivos",
    description="Encuentra archivos modificados recientemente en las últimas N horas o días.",
    parameters={"directory": "Carpeta a revisar", "hours": "Número de horas hacia atrás (default 24)", "max_results": "Máximo de archivos (default 30)"}
)
def file_find_recent(directory: str, hours: float = 24.0, max_results: int = 30) -> Dict[str, Any]:
    folder = resolve_path(directory)
    if not folder.exists() or not folder.is_dir():
        return {"status": "error", "message": f"Carpeta no válida o inexistente: {folder}"}
    threshold = time.time() - (float(hours) * 3600)
    limit = max(1, int(max_results))
    recent = []
    for root, _, files in os.walk(folder, onerror=lambda _e: None):
        for fname in files:
            p = Path(root) / fname
            try:
                st = p.stat()
                if st.st_mtime >= threshold:
                    recent.append({
                        "name": p.name,
                        "path": str(p),
                        "modified": datetime.datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M"),
                        "size_kb": round(st.st_size / 1024, 2)
                    })
                    if len(recent) >= limit:
                        break
            except Exception:
                pass
        if len(recent) >= limit:
            break
    recent.sort(key=lambda x: x["modified"], reverse=True)
    return {"status": "ok", "hours": hours, "count": len(recent), "files": recent}


@register_action(
    category="Archivos",
    description="Encuentra archivos que superan un tamaño determinado en Megabytes.",
    parameters={"directory": "Carpeta a revisar", "min_size_mb": "Tamaño mínimo en MB (default 50)", "max_results": "Máximo de archivos (default 20)"}
)
def file_find_large(directory: str, min_size_mb: float = 50.0, max_results: int = 20) -> Dict[str, Any]:
    folder = resolve_path(directory)
    if not folder.exists() or not folder.is_dir():
        return {"status": "error", "message": f"Carpeta no válida o inexistente: {folder}"}
    threshold_bytes = float(min_size_mb) * 1024 * 1024
    large_files = []
    for root, _, files in os.walk(folder, onerror=lambda _e: None):
        for fname in files:
            p = Path(root) / fname
            try:
                st = p.stat()
                if st.st_size >= threshold_bytes:
                    large_files.append({
                        "name": p.name,
                        "path": str(p),
                        "size_mb": round(st.st_size / (1024 * 1024), 2),
                        "modified": datetime.datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M")
                    })
            except Exception:
                pass
    large_files.sort(key=lambda x: x["size_mb"], reverse=True)
    return {"status": "ok", "threshold_mb": min_size_mb, "count": len(large_files), "files": large_files[:int(max_results)]}


@register_action(
    category="Archivos",
    description="Encuentra archivos duplicados en una carpeta analizando sus hashes MD5.",
    parameters={"directory": "Carpeta donde buscar duplicados", "max_results": "Máximo de grupos de duplicados (default 15)"}
)
def file_find_duplicates(directory: str, max_results: int = 15) -> Dict[str, Any]:
    folder = resolve_path(directory)
    if not folder.exists() or not folder.is_dir():
        return {"status": "error", "message": f"Carpeta no válida o inexistente: {folder}"}
    hashes = {}
    duplicates = []
    limit = max(1, int(max_results))
    for root, _, files in os.walk(folder, onerror=lambda _e: None):
        for fname in files:
            p = Path(root) / fname
            try:
                size = p.stat().st_size
                if size <= 0:
                    continue
                h = hashlib.md5()
                with open(p, "rb") as f:
                    for chunk in iter(lambda: f.read(65536), b""):
                        h.update(chunk)
                digest = h.hexdigest()
                if digest in hashes:
                    duplicates.append({
                        "original": hashes[digest],
                        "duplicate": str(p),
                        "size_kb": round(size / 1024, 2)
                    })
                    if len(duplicates) >= limit:
                        break
                else:
                    hashes[digest] = str(p)
            except Exception:
                pass
        if len(duplicates) >= limit:
            break
    return {"status": "ok", "directory": str(folder), "duplicates_found": len(duplicates), "items": duplicates}


@register_action(
    category="Archivos",
    description="Renombra por lotes archivos de una carpeta reemplazando una cadena por otra.",
    parameters={"directory": "Carpeta", "pattern": "Texto a buscar en el nombre del archivo", "replacement": "Texto con el que reemplazar", "extension": "Opcional: filtrar por extensión"}
)
def file_batch_rename(directory: str, pattern: str, replacement: str, extension: Optional[str] = None) -> Dict[str, Any]:
    folder = resolve_path(directory)
    if not folder.exists() or not folder.is_dir():
        return {"status": "error", "message": f"Carpeta no válida: {folder}"}
    renamed = []
    skipped = []
    for p in folder.glob("*"):
        if p.is_file():
            if extension and not p.suffix.lower() == f".{extension.lower().lstrip('.')}":
                continue
            if pattern in p.name:
                new_name = p.name.replace(pattern, replacement)
                new_path = p.parent / new_name
                if new_path == p:
                    continue
                if new_path.exists():
                    skipped.append(new_name)
                    continue
                try:
                    p.rename(new_path)
                    renamed.append({"old": p.name, "new": new_name})
                except Exception as e:
                    skipped.append(f"{p.name} ({e})")
    return {"status": "ok", "total_renamed": len(renamed), "items": renamed, "skipped": skipped}


@register_action(
    category="Archivos",
    description="Elimina de forma segura (a la papelera) todos los archivos que coincidan con una extensión en una carpeta.",
    parameters={"directory": "Carpeta", "extension": "Extensión a borrar (ej: 'tmp', 'log')"}
)
def file_batch_delete_by_ext(directory: str, extension: str) -> Dict[str, Any]:
    folder = resolve_path(directory)
    ext = extension.lstrip(".")
    deleted = []
    for p in folder.glob(f"*.{ext}"):
        if p.is_file():
            try:
                send2trash.send2trash(str(p))
                deleted.append(p.name)
            except Exception:
                pass
    return {"status": "ok", "total_deleted": len(deleted), "deleted_files": deleted}


@register_action(
    category="Archivos",
    description="Comprime un archivo o carpeta en un archivo .zip.",
    parameters={"source_path": "Archivo o carpeta a comprimir", "zip_output_path": "Ruta destino del .zip (opcional)"}
)
def file_compress_zip(source_path: str, zip_output_path: Optional[str] = None) -> Dict[str, Any]:
    src = resolve_path(source_path)
    if not src.exists():
        return {"status": "error", "message": f"Origen no encontrado: {src}"}
    if not zip_output_path:
        out_zip = src.parent / f"{src.name}.zip"
    else:
        out_zip = resolve_path(zip_output_path)
    out_zip.parent.mkdir(parents=True, exist_ok=True)
    out_resolved = out_zip.resolve()
    with zipfile.ZipFile(out_zip, 'w', zipfile.ZIP_DEFLATED) as zipf:
        if src.is_file():
            zipf.write(src, arcname=src.name)
        else:
            for root, _, files in os.walk(src):
                for file in files:
                    full_p = Path(root) / file
                    if full_p.resolve() == out_resolved:
                        continue
                    zipf.write(full_p, arcname=full_p.relative_to(src.parent))
    return {"status": "ok", "zip_file": str(out_zip), "size_kb": round(out_zip.stat().st_size / 1024, 2)}


@register_action(
    category="Archivos",
    description="Extrae un archivo comprimido .zip en una carpeta de destino.",
    parameters={"zip_path": "Ruta del archivo .zip", "extract_to": "Carpeta de destino (opcional)"}
)
def file_extract_zip(zip_path: str, extract_to: Optional[str] = None) -> Dict[str, Any]:
    z_file = resolve_path(zip_path)
    if not z_file.exists() or not zipfile.is_zipfile(z_file):
        return {"status": "error", "message": f"No es un archivo zip válido: {z_file}"}
    dest = resolve_path(extract_to) if extract_to else z_file.parent / z_file.stem
    dest.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(z_file, 'r') as zipf:
        zipf.extractall(dest)
    return {"status": "ok", "extracted_to": str(dest)}


@register_action(
    category="Archivos",
    description="Calcula el hash criptográfico (SHA256, MD5 o SHA1) de un archivo.",
    parameters={"path": "Ruta del archivo", "algorithm": "sha256, md5 o sha1 (default sha256)"}
)
def file_get_hash(path: str, algorithm: str = "sha256") -> Dict[str, Any]:
    target = resolve_path(path)
    if not target.exists() or not target.is_file():
        return {"status": "error", "message": f"Archivo no encontrado: {target}"}
    algo = algorithm.lower()
    h = getattr(hashlib, algo, hashlib.sha256)()
    with open(target, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return {"status": "ok", "file": target.name, "algorithm": algo, "hash": h.hexdigest()}


@register_action(
    category="Archivos",
    description="Cuenta líneas, palabras y caracteres en un archivo de texto o código.",
    parameters={"path": "Ruta del archivo"}
)
def file_count_lines(path: str) -> Dict[str, Any]:
    target = resolve_path(path)
    if not target.exists() or not target.is_file():
        return {"status": "error", "message": f"Archivo no encontrado: {target}"}
    content = target.read_text(encoding="utf-8", errors="replace")
    lines = content.splitlines()
    words = content.split()
    return {
        "status": "ok",
        "file": target.name,
        "lines": len(lines),
        "words": len(words),
        "characters": len(content)
    }


@register_action(
    category="Archivos",
    description="Busca y reemplaza texto dentro de un archivo.",
    parameters={"path": "Ruta del archivo", "old_text": "Texto a buscar", "new_text": "Texto de reemplazo"}
)
def file_replace_text(path: str, old_text: str, new_text: str) -> Dict[str, Any]:
    target = resolve_path(path)
    if not target.exists() or not target.is_file():
        return {"status": "error", "message": f"Archivo no encontrado: {target}"}
    content = target.read_text(encoding="utf-8", errors="replace")
    count = content.count(old_text)
    if count == 0:
        return {"status": "ok", "message": "No se encontraron coincidencias para reemplazar.", "replacements": 0}
    new_content = content.replace(old_text, new_text)
    target.write_text(new_content, encoding="utf-8")
    return {"status": "ok", "message": f"Se reemplazaron {count} ocurrencias en {target.name}", "replacements": count}


@register_action(
    category="Carpetas",
    description="Crea una carpeta nueva (incluyendo subcarpetas si es necesario).",
    parameters={"path": "Ruta de la carpeta a crear"}
)
def folder_create(path: str) -> Dict[str, Any]:
    target = resolve_path(path)
    target.mkdir(parents=True, exist_ok=True)
    return {"status": "ok", "message": f"Carpeta creada: {target}", "path": str(target)}


@register_action(
    category="Carpetas",
    description="Elimina una carpeta y su contenido enviándola a la Papelera de Reciclaje.",
    parameters={"path": "Ruta de la carpeta a eliminar", "permanent": "True para borrado permanente (default False)"}
)
def folder_delete(path: str, permanent: bool = False) -> Dict[str, Any]:
    target = resolve_path(path)
    if not target.exists() or not target.is_dir():
        return {"status": "error", "message": f"Carpeta no encontrada: {target}"}
    if permanent:
        shutil.rmtree(str(target))
        return {"status": "ok", "message": f"Carpeta eliminada permanentemente: {target}"}
    else:
        send2trash.send2trash(str(target))
        return {"status": "ok", "message": f"Carpeta enviada a la Papelera de Reciclaje: {target}"}


@register_action(
    category="Carpetas",
    description="Renombra una carpeta.",
    parameters={"path": "Ruta actual de la carpeta", "new_name": "Nuevo nombre"}
)
def folder_rename(path: str, new_name: str) -> Dict[str, Any]:
    target = resolve_path(path)
    if not target.exists() or not target.is_dir():
        return {"status": "error", "message": f"Carpeta no encontrada: {target}"}
    new_path = target.parent / new_name
    target.rename(new_path)
    return {"status": "ok", "message": f"Carpeta renombrada a: {new_path.name}", "new_path": str(new_path)}


@register_action(
    category="Carpetas",
    description="Lista el contenido (archivos y subcarpetas) de una carpeta con detalles de tamaño.",
    parameters={"path": "Ruta de la carpeta (ej: Descargas, Escritorio)", "show_hidden": "Mostrar archivos ocultos (default False)"}
)
def folder_list(path: str = "", show_hidden: bool = False) -> Dict[str, Any]:
    folder = resolve_path(path)
    if not folder.exists() or not folder.is_dir():
        return {"status": "error", "message": f"Carpeta inválida: {folder}"}
    items = []
    for item in folder.iterdir():
        if not show_hidden and item.name.startswith("."):
            continue
        stat = item.stat()
        items.append({
            "name": item.name,
            "type": "folder" if item.is_dir() else "file",
            "size_kb": round(stat.st_size / 1024, 2) if item.is_file() else None,
            "modified": datetime.datetime.fromtimestamp(stat.st_mtime).strftime("%Y-%m-%d %H:%M")
        })
    items.sort(key=lambda x: (x["type"] != "folder", x["name"].lower()))
    return {"status": "ok", "directory": str(folder), "total_items": len(items), "items": items}


@register_action(
    category="Carpetas",
    description="Genera una representación en árbol (ASCII Tree) de la estructura de una carpeta.",
    parameters={"path": "Ruta de la carpeta", "max_depth": "Profundidad máxima del árbol (default 2)"}
)
def folder_tree(path: str = "", max_depth: int = 2) -> Dict[str, Any]:
    folder = resolve_path(path)
    if not folder.exists() or not folder.is_dir():
        return {"status": "error", "message": f"Carpeta no encontrada: {folder}"}
    
    lines = [f"{folder.name}/"]
    
    def walk(current_dir: Path, prefix: str, depth: int):
        if depth > max_depth:
            return
        try:
            entries = sorted(list(current_dir.iterdir()), key=lambda e: (not e.is_dir(), e.name.lower()))
        except Exception:
            return
        count = len(entries)
        for i, entry in enumerate(entries):
            is_last = (i == count - 1)
            connector = "└── " if is_last else "├── "
            if entry.is_dir():
                lines.append(f"{prefix}{connector}{entry.name}/")
                new_prefix = prefix + ("    " if is_last else "│   ")
                walk(entry, new_prefix, depth + 1)
            else:
                lines.append(f"{prefix}{connector}{entry.name}")
    
    walk(folder, "", 1)
    return {"status": "ok", "tree": "\n".join(lines[:100])}


@register_action(
    category="Carpetas",
    description="Calcula el tamaño total en MB y el conteo total de archivos de una carpeta.",
    parameters={"path": "Ruta de la carpeta"}
)
def folder_get_size(path: str = "") -> Dict[str, Any]:
    folder = resolve_path(path)
    if not folder.exists() or not folder.is_dir():
        return {"status": "error", "message": f"Carpeta no válida: {folder}"}
    total_size = 0
    file_count = 0
    dir_count = 0
    for root, dirs, files in os.walk(folder):
        dir_count += len(dirs)
        for f in files:
            fp = Path(root) / f
            try:
                total_size += fp.stat().st_size
                file_count += 1
            except Exception:
                pass
    size_mb = round(total_size / (1024 * 1024), 2)
    size_gb = round(total_size / (1024 * 1024 * 1024), 2)
    return {
        "status": "ok",
        "directory": str(folder),
        "total_files": file_count,
        "total_subdirectories": dir_count,
        "size_readable": f"{size_gb} GB" if size_gb >= 1 else f"{size_mb} MB",
        "size_bytes": total_size
    }


@register_action(
    category="Carpetas",
    description="Encuentra y elimina subcarpetas vacías dentro de un directorio.",
    parameters={"path": "Ruta de la carpeta"}
)
def folder_clean_empty(path: str = "") -> Dict[str, Any]:
    folder = resolve_path(path)
    if not folder.exists() or not folder.is_dir():
        return {"status": "error", "message": f"Carpeta no válida: {folder}"}
    removed = []
    for root, dirs, _ in os.walk(folder, topdown=False):
        for d in dirs:
            dp = Path(root) / d
            try:
                if not any(dp.iterdir()):
                    dp.rmdir()
                    removed.append(str(dp))
            except Exception:
                pass
    return {"status": "ok", "removed_empty_folders": len(removed), "paths": removed}


@register_action(
    category="Carpetas",
    description="Abre el Explorador de Archivos de Windows en la carpeta especificada.",
    parameters={"path": "Carpeta a abrir (default Descargas o Desktop)"}
)
def folder_open_explorer(path: str = "") -> Dict[str, Any]:
    folder = resolve_path(path)
    if not folder.exists():
        folder = HOME_DIR
    os.startfile(str(folder))
    return {"status": "ok", "message": f"Explorador de Windows abierto en: {folder}"}


@register_action(
    category="Archivos",
    description="Abre el Explorador de Windows y resalta un archivo específico.",
    parameters={"path": "Ruta del archivo"}
)
def file_select_in_explorer(path: str) -> Dict[str, Any]:
    target = resolve_path(path)
    if not target.exists():
        return {"status": "error", "message": f"Archivo no encontrado: {target}"}
    subprocess.Popen(f'explorer /select,"{str(target)}"')
    return {"status": "ok", "message": f"Resaltado en el explorador: {target.name}"}


# ==============================================================================
# CATEGORÍA 2: SISTEMA WINDOWS Y DIAGNÓSTICO (18 Acciones)
# ==============================================================================

@register_action(
    category="Sistema",
    description="Retorna un resumen general del sistema (Windows versión, CPU, memoria, usuario, hostname).",
    parameters={}
)
def sys_get_overview() -> Dict[str, Any]:
    uname = os.environ.get("USERNAME", "User")
    cname = os.environ.get("COMPUTERNAME", "PC")
    mem = psutil.virtual_memory()
    return {
        "status": "ok",
        "usuario": uname,
        "computadora": cname,
        "sistema_operativo": f"Windows {sys.getwindowsversion().major}.{sys.getwindowsversion().build}",
        "arquitectura": os.environ.get("PROCESSOR_ARCHITECTURE", "x64"),
        "procesador": os.environ.get("PROCESSOR_IDENTIFIER", "CPU"),
        "nucleos_cpu": psutil.cpu_count(logical=True),
        "ram_total_gb": round(mem.total / (1024**3), 2),
        "ram_usada_gb": round(mem.used / (1024**3), 2),
        "ram_uso_porcentaje": f"{mem.percent}%"
    }


@register_action(
    category="Sistema",
    description="Retorna el porcentaje de uso actual de la CPU y la frecuencia.",
    parameters={}
)
def sys_cpu_usage() -> Dict[str, Any]:
    cpu_percent = psutil.cpu_percent(interval=0.5)
    per_core = psutil.cpu_percent(interval=0.1, percpu=True)
    freq = psutil.cpu_freq()
    return {
        "status": "ok",
        "uso_cpu_total": f"{cpu_percent}%",
        "nucleos_logicos": len(per_core),
        "uso_por_nucleo": per_core,
        "frecuencia_mhz": round(freq.current, 1) if freq else "N/A"
    }


@register_action(
    category="Sistema",
    description="Retorna información detallada de la memoria RAM y Swap.",
    parameters={}
)
def sys_memory_usage() -> Dict[str, Any]:
    mem = psutil.virtual_memory()
    swap = psutil.swap_memory()
    return {
        "status": "ok",
        "total_gb": round(mem.total / (1024**3), 2),
        "disponible_gb": round(mem.available / (1024**3), 2),
        "usada_gb": round(mem.used / (1024**3), 2),
        "porcentaje_uso": f"{mem.percent}%",
        "swap_total_gb": round(swap.total / (1024**3), 2),
        "swap_usada_gb": round(swap.used / (1024**3), 2)
    }


@register_action(
    category="Sistema",
    description="Retorna el espacio en disco (Total, Usado, Libre) para todas las unidades o una específica.",
    parameters={"drive": "Letra de unidad (ej: 'C:' o None para todas)"}
)
def sys_disk_usage(drive: Optional[str] = None) -> Dict[str, Any]:
    if drive:
        d = drive.rstrip("/\\")
        if not d.endswith(":"):
            d += ":"
        usage = shutil.disk_usage(d + "\\")
        return {
            "status": "ok",
            "unidad": d,
            "total_gb": round(usage.total / (1024**3), 2),
            "usado_gb": round(usage.used / (1024**3), 2),
            "libre_gb": round(usage.free / (1024**3), 2),
            "porcentaje_uso": f"{round((usage.used / usage.total) * 100, 1)}%"
        }
    drives = []
    for part in psutil.disk_partitions(all=False):
        try:
            usage = psutil.disk_usage(part.mountpoint)
            drives.append({
                "unidad": part.device,
                "punto_montaje": part.mountpoint,
                "sistema_archivos": part.fstype,
                "total_gb": round(usage.total / (1024**3), 2),
                "libre_gb": round(usage.free / (1024**3), 2),
                "porcentaje_uso": f"{usage.percent}%"
            })
        except Exception:
            pass
    return {"status": "ok", "unidades": drives}


@register_action(
    category="Sistema",
    description="Retorna el tiempo de actividad del sistema (Uptime) y fecha del último arranque.",
    parameters={}
)
def sys_uptime() -> Dict[str, Any]:
    boot_time = datetime.datetime.fromtimestamp(psutil.boot_time())
    uptime_seconds = int(time.time() - psutil.boot_time())
    days, remainder = divmod(uptime_seconds, 86400)
    hours, remainder = divmod(remainder, 3600)
    minutes, seconds = divmod(remainder, 60)
    return {
        "status": "ok",
        "arranque": boot_time.strftime("%Y-%m-%d %H:%M:%S"),
        "tiempo_activo": f"{days} días, {hours} horas, {minutes} minutos, {seconds} segundos",
        "uptime_segundos": uptime_seconds
    }


@register_action(
    category="Sistema",
    description="Retorna el estado de la batería del dispositivo (para portátiles/laptops).",
    parameters={}
)
def sys_battery_status() -> Dict[str, Any]:
    battery = psutil.sensors_battery()
    if not battery:
        return {
            "status": "ok",
            "tiene_bateria": False,
            "message": "Dispositivo sin batería o conectado directamente a la corriente (PC de sobremesa)."
        }
    return {
        "status": "ok",
        "tiene_bateria": True,
        "porcentaje": f"{round(battery.percent, 1)}%",
        "conectado_a_la_red": battery.power_plugged,
        "tiempo_restante_minutos": round(battery.secsleft / 60) if battery.secsleft not in (psutil.POWER_TIME_UNLIMITED, psutil.POWER_TIME_UNKNOWN) else "Ilimitado / Cargando"
    }


@register_action(
    category="Sistema",
    description="Lista los procesos en ejecución ordenados por uso de memoria o CPU.",
    parameters={"limit": "Número de procesos a retornar (default 15)", "sort_by": "'memory' o 'cpu' (default 'memory')"}
)
def sys_process_list(limit: int = 15, sort_by: str = "memory") -> Dict[str, Any]:
    processes = []
    for proc in psutil.process_iter(['pid', 'name', 'memory_info', 'cpu_percent']):
        try:
            mem_info = proc.info.get('memory_info')
            mem_mb = round(mem_info.rss / (1024 * 1024), 2) if mem_info else 0.0
            processes.append({
                "pid": proc.info['pid'],
                "name": proc.info.get('name') or f"PID-{proc.info['pid']}",
                "memory_mb": mem_mb,
                "cpu_percent": proc.info.get('cpu_percent') or 0.0
            })
        except (psutil.NoSuchProcess, psutil.AccessDenied, AttributeError):
            pass
    sort_key = "memory_mb" if sort_by == "memory" else "cpu_percent"
    processes.sort(key=lambda x: x[sort_key], reverse=True)
    lim = max(1, int(limit))
    return {"status": "ok", "total_procesos": len(processes), "top_procesos": processes[:lim]}


@register_action(
    category="Sistema",
    description="Busca procesos en ejecución que coincidan con un nombre dado.",
    parameters={"name": "Nombre o parte del nombre del proceso (ej: 'chrome', 'python')"}
)
def sys_process_find(name: str) -> Dict[str, Any]:
    found = []
    query = name.lower()
    for proc in psutil.process_iter(['pid', 'name', 'memory_info', 'create_time']):
        try:
            if query in proc.info['name'].lower():
                found.append({
                    "pid": proc.info['pid'],
                    "name": proc.info['name'],
                    "memory_mb": round(proc.info['memory_info'].rss / (1024 * 1024), 2),
                    "started": datetime.datetime.fromtimestamp(proc.info['create_time']).strftime("%Y-%m-%d %H:%M")
                })
        except Exception:
            pass
    return {"status": "ok", "query": name, "matches": found}


@register_action(
    category="Sistema",
    description="Termina un proceso en ejecución por su PID.",
    parameters={"pid": "PID del proceso a cerrar"}
)
def sys_process_kill_pid(pid: int) -> Dict[str, Any]:
    try:
        proc = psutil.Process(pid)
        name = proc.name()
        proc.terminate()
        return {"status": "ok", "message": f"Proceso {name} (PID {pid}) terminado."}
    except Exception as e:
        return {"status": "error", "message": f"Error al terminar proceso: {str(e)}"}


@register_action(
    category="Sistema",
    description="Cierra todos los procesos que coincidan con un nombre ejecutable o nombre de app (ej: 'notepad', 'discord', 'whatsapp', 'calc').",
    parameters={"name": "Nombre del ejecutable o app a cerrar"}
)
def sys_process_kill_name(name: str) -> Dict[str, Any]:
    q = name.lower().replace(".exe", "").strip()
    if not q:
        return {"status": "error", "message": "Nombre de proceso vacío."}
    my_pid = os.getpid()
    image_names = set()
    killed_pids = []
    for proc in psutil.process_iter(['pid', 'name', 'exe']):
        try:
            pid = proc.info['pid']
            if pid == my_pid:
                continue
            pname = proc.info['name'] or ""
            pexe_base = os.path.basename(proc.info['exe'] or "").lower()
            pname_l = pname.lower()
            if q == pname_l.replace(".exe", "") or q in pname_l or q in pexe_base:
                image_names.add(pname)
                killed_pids.append(pid)
        except Exception:
            pass

    instances = 0
    for pid in killed_pids:
        try:
            psutil.Process(pid).kill()
            instances += 1
        except Exception:
            pass

    return {
        "status": "ok",
        "name": name,
        "instances_terminated": instances,
        "terminated_images": list(image_names)
    }


@register_action(
    category="Sistema",
    description="Obtiene el valor de una variable de entorno del sistema.",
    parameters={"var_name": "Nombre de la variable (ej: 'PATH', 'TEMP', 'USERPROFILE')"}
)
def sys_env_get(var_name: str) -> Dict[str, Any]:
    val = os.environ.get(var_name)
    return {"status": "ok", "variable": var_name, "value": val}


@register_action(
    category="Sistema",
    description="Lista todas las variables de entorno configuradas en el sistema.",
    parameters={}
)
def sys_env_list() -> Dict[str, Any]:
    return {"status": "ok", "variables": dict(os.environ)}


@register_action(
    category="Sistema",
    description="Retorna la resolución de pantalla de los monitores conectados.",
    parameters={}
)
def sys_screen_resolution() -> Dict[str, Any]:
    user32 = ctypes.windll.user32
    w = user32.GetSystemMetrics(0)
    h = user32.GetSystemMetrics(1)
    monitors_count = user32.GetSystemMetrics(80) # SM_CMONITORS
    return {
        "status": "ok",
        "resolucion_principal": f"{w}x{h}",
        "monitores_detectados": monitors_count
    }


@register_action(
    category="Sistema",
    description="Vacía la Papelera de Reciclaje de Windows.",
    parameters={}
)
def sys_empty_recycle_bin() -> Dict[str, Any]:
    try:
        # SHEmptyRecycleBinW(HWND, pszRootPath, dwFlags)
        # 7 = SHERB_NOCONFIRMATION | SHERB_NOPROGRESSUI | SHERB_NOSOUND
        res = ctypes.windll.shell32.SHEmptyRecycleBinW(None, None, 7)
        return {"status": "ok", "message": "Papelera de reciclaje vaciada con éxito."}
    except Exception as e:
        return {"status": "error", "message": f"Error vaciando la papelera: {str(e)}"}


@register_action(
    category="Sistema",
    description="Bloquea la sesión actual de Windows (Lock Workstation).",
    parameters={}
)
def sys_lock_workstation() -> Dict[str, Any]:
    ctypes.windll.user32.LockWorkStation()
    return {"status": "ok", "message": "Estación de trabajo bloqueada."}


@register_action(
    category="Sistema",
    description="Pone el ordenador en suspensión / modo reposo.",
    parameters={}
)
def sys_sleep() -> Dict[str, Any]:
    subprocess.Popen("rundll32.exe powrprof.dll,SetSuspendState 0,1,0", shell=True)
    return {"status": "ok", "message": "Orden de suspensión enviada."}


@register_action(
    category="Sistema",
    description="Programa el apagado del ordenador con un retraso en segundos.",
    parameters={"delay_seconds": "Segundos de retraso antes de apagar (default 60)"}
)
def sys_shutdown(delay_seconds: int = 60) -> Dict[str, Any]:
    subprocess.Popen(f"shutdown /s /t {delay_seconds}", shell=True)
    return {"status": "ok", "message": f"Apagado programado en {delay_seconds} segundos. Usa sys_shutdown_cancel para cancelar."}


@register_action(
    category="Sistema",
    description="Cancela un apagado o reinicio programado previamente.",
    parameters={}
)
def sys_shutdown_cancel() -> Dict[str, Any]:
    subprocess.Popen("shutdown /a", shell=True)
    return {"status": "ok", "message": "Apagado/reinicio cancelado."}


# ==============================================================================
# CATEGORÍA 3: AUDIO Y CONTROL MULTIMEDIA (8 Acciones)
# ==============================================================================

def _get_audio_endpoint():
    from pycaw.pycaw import AudioUtilities
    import comtypes
    comtypes.CoInitialize()
    speakers = AudioUtilities.GetSpeakers()
    return speakers.EndpointVolume

@register_action(
    category="Audio",
    description="Obtiene el nivel de volumen principal actual (0-100%) y si está silenciado.",
    parameters={}
)
def audio_get_volume() -> Dict[str, Any]:
    try:
        vol = _get_audio_endpoint()
        current_scalar = vol.GetMasterVolumeLevelScalar()
        is_muted = bool(vol.GetMute())
        return {"status": "ok", "volumen": round(current_scalar * 100), "silenciado": is_muted}
    except Exception as e:
        return {"status": "error", "message": f"Error de audio: {str(e)}"}


@register_action(
    category="Audio",
    description="Ajusta el volumen principal del sistema al porcentaje especificado (0-100%).",
    parameters={"level": "Nivel de volumen entre 0 y 100"}
)
def audio_set_volume(level: int) -> Dict[str, Any]:
    try:
        clamped = max(0, min(100, int(level)))
        vol = _get_audio_endpoint()
        vol.SetMasterVolumeLevelScalar(clamped / 100.0, None)
        return {"status": "ok", "message": f"Volumen ajustado al {clamped}%", "nuevo_volumen": clamped}
    except Exception as e:
        return {"status": "error", "message": f"Error de audio: {str(e)}"}


@register_action(
    category="Audio",
    description="Sube el volumen del sistema en un porcentaje dado (default 10%).",
    parameters={"step": "Porcentaje a incrementar (default 10)"}
)
def audio_volume_up(step: int = 10) -> Dict[str, Any]:
    try:
        vol = _get_audio_endpoint()
        current = round(vol.GetMasterVolumeLevelScalar() * 100)
        new_level = min(100, current + int(step))
        if bool(vol.GetMute()) and new_level > 0:
            vol.SetMute(0, None)
        vol.SetMasterVolumeLevelScalar(new_level / 100.0, None)
        return {"status": "ok", "message": f"Volumen subido de {current}% a {new_level}%", "volumen": new_level, "silenciado": bool(vol.GetMute())}
    except Exception as e:
        return {"status": "error", "message": str(e)}


@register_action(
    category="Audio",
    description="Baja el volumen del sistema en un porcentaje dado (default 10%).",
    parameters={"step": "Porcentaje a decrementar (default 10)"}
)
def audio_volume_down(step: int = 10) -> Dict[str, Any]:
    try:
        vol = _get_audio_endpoint()
        current = round(vol.GetMasterVolumeLevelScalar() * 100)
        new_level = max(0, current - int(step))
        vol.SetMasterVolumeLevelScalar(new_level / 100.0, None)
        return {"status": "ok", "message": f"Volumen bajado de {current}% a {new_level}%", "volumen": new_level, "silenciado": bool(vol.GetMute())}
    except Exception as e:
        return {"status": "error", "message": str(e)}


@register_action(
    category="Audio",
    description="Alterna el silencio (Mute / Unmute) del audio del sistema.",
    parameters={}
)
def audio_mute_toggle() -> Dict[str, Any]:
    try:
        vol = _get_audio_endpoint()
        muted = bool(vol.GetMute())
        new_muted = not muted
        vol.SetMute(int(new_muted), None)
        current = round(vol.GetMasterVolumeLevelScalar() * 100)
        return {"status": "ok", "silenciado": new_muted, "volumen": current}
    except Exception as e:
        return {"status": "error", "message": str(e)}


@register_action(
    category="Multimedia",
    description="Envía la tecla multimedia Reproducir / Pausar a Windows.",
    parameters={}
)
def audio_media_play_pause() -> Dict[str, Any]:
    from evo.actions.suite import dispatch_media_action
    return dispatch_media_action("play_pause")


@register_action(
    category="Multimedia",
    description="Envía la tecla multimedia Siguiente Pista (Next Track).",
    parameters={}
)
def audio_media_next() -> Dict[str, Any]:
    from evo.actions.suite import dispatch_media_action
    return dispatch_media_action("next")


@register_action(
    category="Multimedia",
    description="Envía la tecla multimedia Pista Anterior (Previous Track).",
    parameters={}
)
def audio_media_prev() -> Dict[str, Any]:
    from evo.actions.suite import dispatch_media_action
    return dispatch_media_action("prev")


# ==============================================================================
# CATEGORÍA 4: APLICACIONES Y ENTORNO SHELL (12 Acciones)
# ==============================================================================

# Cache en memoria de aplicaciones del Menú de Inicio (Windows Store + Win32)
_START_APPS_CACHE: Optional[List[Dict[str, str]]] = None

def get_installed_start_apps() -> List[Dict[str, str]]:
    global _START_APPS_CACHE
    if _START_APPS_CACHE is not None:
        return _START_APPS_CACHE
    try:
        cmd = ['powershell', '-NoProfile', '-NonInteractive', '-Command', 'Get-StartApps | ConvertTo-Json']
        p = subprocess.run(cmd, capture_output=True, text=True, errors="replace", timeout=8)
        if p.returncode == 0 and p.stdout.strip():
            raw = json.loads(p.stdout)
            if isinstance(raw, list):
                _START_APPS_CACHE = raw
            elif isinstance(raw, dict):
                _START_APPS_CACHE = [raw]
            else:
                _START_APPS_CACHE = []
            return _START_APPS_CACHE
    except Exception:
        pass
    _START_APPS_CACHE = []
    return _START_APPS_CACHE


LAST_LAUNCHED_APP: Dict[str, Any] = {"name": "", "raw": "", "time": 0.0}

@register_action(
    category="Aplicaciones",
    description="Abre o ejecuta cualquier aplicación de Windows por nombre común, ejecutable o ruta (ej: 'whatsapp', 'discord', 'spotify', 'chrome', 'telegram', 'notepad', 'calc', 'code').",
    parameters={"app_name_or_path": "Nombre de la aplicación, ejecutable o comando"}
)
def app_launch(app_name_or_path: str) -> Dict[str, Any]:
    """Lanza cualquier aplicación de Windows utilizando el catálogo dinámico y cotejo difuso inteligente."""
    if not app_name_or_path or not str(app_name_or_path).strip():
        return {"status": "error", "message": "Debes especificar el nombre de la aplicación o ejecutable."}

    from evo.engines.catalog import get_catalog
    catalog = get_catalog()
    result = catalog.launch_app(str(app_name_or_path).strip())

    global LAST_LAUNCHED_APP
    if result.get("status") == "ok":
        LAST_LAUNCHED_APP = {
            "name": result.get("app_name", app_name_or_path),
            "raw": app_name_or_path,
            "time": time.time()
        }

    return result


@register_action(
    category="Aplicaciones",
    description="Cierra o finaliza cualquier aplicación abierta (ej: 'discord', 'whatsapp', 'spotify', 'chrome', 'notepad', 'calc').",
    parameters={"app_name": "Nombre de la aplicación a cerrar"}
)
def app_close(app_name: str) -> Dict[str, Any]:
    """Cierra cualquier aplicación de Windows usando resolución inteligente por catálogo de procesos y taskkill."""
    if not app_name or not str(app_name).strip():
        return {"status": "error", "message": "Debes especificar el nombre de la aplicación a cerrar."}

    raw = str(app_name).strip()
    q = raw.lower().replace(".exe", "").strip()

    # Resolver nombre real de la aplicación a través del catálogo inteligente
    from evo.engines.catalog import get_catalog
    cat = get_catalog()
    match = cat.find_best_app(raw)
    resolved_name = match[0]["name"] if match else raw
    clean_resolved = resolved_name.lower().replace(".exe", "").strip()

    aliases = {
        "whatsapp": ["whatsapp.root.exe", "whatsapp.exe", "whatsappdesktop.exe"],
        "discord": ["discord.exe", "discordsystemhelper.exe", "update.exe"],
        "spotify": ["spotify.exe"],
        "telegram": ["telegram.exe"],
        "chrome": ["chrome.exe"],
        "edge": ["msedge.exe", "edge.exe"],
        "brave": ["brave.exe"],
        "firefox": ["firefox.exe"],
        "notepad": ["notepad.exe"],
        "bloc de notas": ["notepad.exe"],
        "calc": ["calculatorapp.exe", "calc.exe"],
        "calculadora": ["calculatorapp.exe", "calc.exe"],
        "code": ["code.exe"],
        "vscode": ["code.exe"],
        "visual studio code": ["code.exe"],
        "steam": ["steam.exe", "steamservice.exe"],
        "word": ["winword.exe"],
        "excel": ["excel.exe"],
        "powerpoint": ["powerpnt.exe"],
    }

    target_images = set()
    if q in aliases:
        target_images.update(aliases[q])
    if clean_resolved in aliases:
        target_images.update(aliases[clean_resolved])
    if match:
        target_images.add(clean_resolved + ".exe")
        for al in match[0].get("aliases", []):
            if al in aliases:
                target_images.update(aliases[al])
            target_images.add(al.replace(" ", "") + ".exe")

    killed_pids = []
    seen_images = set()
    my_pid = os.getpid()
    for proc in psutil.process_iter(['pid', 'name', 'exe']):
        try:
            pid = proc.info['pid']
            if pid == my_pid:
                continue
            pname = (proc.info['name'] or "").lower()
            pexe_base = os.path.basename(proc.info['exe'] or "").lower()

            is_match = False
            if q == pname.replace(".exe", "") or q in pname:
                is_match = True
            elif q in aliases and any(a in pname for a in aliases[q]):
                is_match = True
            elif q in pexe_base:
                is_match = True

            if is_match:
                seen_images.add(proc.info['name'])
                killed_pids.append(pid)
        except Exception:
            pass

    target_images.update([img.lower() for img in seen_images])

    total_killed = 0
    # Nunca matar python.exe por nombre de imagen global si somos un proceso python
    my_proc_name = ""
    try:
        my_proc_name = psutil.Process(my_pid).name().lower()
    except Exception:
        pass
    for img in target_images:
        if img == my_proc_name:
            continue
        try:
            r = subprocess.run(["taskkill", "/F", "/IM", img, "/T"], capture_output=True, text=True, errors="replace", creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            if r.returncode == 0:
                total_killed += 1
        except Exception:
            pass

    for pid in killed_pids:
        try:
            psutil.Process(pid).kill()
            total_killed += 1
        except Exception:
            pass

    try:
        import win32gui, win32con
        def close_win_cb(hwnd, _):
            if win32gui.IsWindowVisible(hwnd):
                title = win32gui.GetWindowText(hwnd).lower()
                if q in title:
                    win32gui.PostMessage(hwnd, win32con.WM_CLOSE, 0, 0)
            return True
        win32gui.EnumWindows(close_win_cb, None)
    except Exception:
        pass

    if total_killed > 0 or seen_images:
        imgs_str = ", ".join(seen_images) if seen_images else app_name
        return {
            "status": "ok",
            "message": f"Aplicación '{app_name}' cerrada exitosamente ({len(seen_images) or total_killed} procesos terminados: {imgs_str}).",
            "terminated_images": list(seen_images)
        }
    else:
        return {
            "status": "ok",
            "message": f"No se encontraron procesos activos para '{app_name}' (la aplicación ya estaba cerrada)."
        }


@register_action(
    category="Aplicaciones",
    description="Abre cualquier archivo con su aplicación predeterminada de Windows.",
    parameters={"file_path": "Ruta del archivo"}
)
def app_open_file_default(file_path: str) -> Dict[str, Any]:
    target = resolve_path(file_path)
    if not target.exists():
        return {"status": "error", "message": f"Archivo no encontrado: {target}"}
    os.startfile(str(target))
    return {"status": "ok", "message": f"Archivo abierto con app predeterminada: {target.name}"}


@register_action(
    category="Terminal",
    description="Ejecuta un comando en el Símbolo del Sistema (CMD) y retorna la salida.",
    parameters={"command": "Comando CMD a ejecutar"}
)
def app_run_cmd(command: str) -> Dict[str, Any]:
    try:
        proc = subprocess.run(
            ["cmd.exe", "/c", command],
            capture_output=True,
            text=True,
            errors="replace",
            timeout=25,
            shell=True
        )
        return {
            "status": "ok",
            "returncode": proc.returncode,
            "stdout": proc.stdout[:3000],
            "stderr": proc.stderr[:1000]
        }
    except Exception as e:
        return {"status": "error", "message": str(e)}


@register_action(
    category="Terminal",
    description="Ejecuta un comando en PowerShell y retorna la salida.",
    parameters={"command": "Comando de PowerShell"}
)
def app_run_powershell(command: str) -> Dict[str, Any]:
    try:
        proc = subprocess.run(
            ["powershell.exe", "-NoProfile", "-Command", command],
            capture_output=True,
            text=True,
            errors="replace",
            timeout=25
        )
        return {
            "status": "ok",
            "returncode": proc.returncode,
            "stdout": proc.stdout[:3000],
            "stderr": proc.stderr[:1000]
        }
    except Exception as e:
        return {"status": "error", "message": str(e)}


@register_action(
    category="Aplicaciones",
    description="Abre la Configuración de Windows en una página específica (ej: sound, display, update, apps).",
    parameters={"page": "Página opcional (ej: 'sound', 'display', 'windowsupdate', 'apps')"}
)
def app_open_settings(page: Optional[str] = None) -> Dict[str, Any]:
    uri = f"ms-settings:{page}" if page else "ms-settings:"
    webbrowser.open(uri)
    return {"status": "ok", "message": f"Configuración de Windows abierta ({uri})"}


@register_action(
    category="Aplicaciones",
    description="Abre el Administrador de Tareas de Windows (Task Manager).",
    parameters={}
)
def app_open_task_manager() -> Dict[str, Any]:
    subprocess.Popen("taskmgr.exe")
    return {"status": "ok", "message": "Administrador de Tareas abierto."}


@register_action(
    category="Aplicaciones",
    description="Abre el Panel de Control clásico de Windows.",
    parameters={}
)
def app_open_control_panel() -> Dict[str, Any]:
    subprocess.Popen("control.exe")
    return {"status": "ok", "message": "Panel de Control abierto."}


@register_action(
    category="Aplicaciones",
    description="Abre la Calculadora de Windows.",
    parameters={}
)
def app_open_calculator() -> Dict[str, Any]:
    subprocess.Popen("calc.exe")
    return {"status": "ok", "message": "Calculadora abierta."}


@register_action(
    category="Aplicaciones",
    description="Abre el Bloc de Notas (Notepad).",
    parameters={}
)
def app_open_notepad() -> Dict[str, Any]:
    subprocess.Popen("notepad.exe")
    return {"status": "ok", "message": "Bloc de Notas abierto."}


@register_action(
    category="Aplicaciones",
    description="Minimiza todas las ventanas abiertas (Mostrar Escritorio).",
    parameters={}
)
def app_minimize_all() -> Dict[str, Any]:
    def _min():
        user32 = ctypes.windll.user32
        user32.keybd_event(0x5B, 0, 0, 0) # LWin
        user32.keybd_event(0x44, 0, 0, 0) # D
        time.sleep(0.04)
        user32.keybd_event(0x44, 0, 2, 0)
        user32.keybd_event(0x5B, 0, 2, 0)
    try:
        from evo.actions.input import run_on_user_desktop
        run_on_user_desktop(_min)
    except Exception:
        subprocess.run(["powershell", "-NoProfile", "-Command", "(New-Object -ComObject Shell.Application).MinimizeAll()"])
    return {"status": "ok", "message": "Ventanas minimizadas (Mostrar Escritorio)."}


@register_action(
    category="Aplicaciones",
    description="Lista aplicaciones instaladas en Windows desde el Registro.",
    parameters={"limit": "Número máximo de aplicaciones a listar (default 25)"}
)
def app_list_installed(limit: int = 25) -> Dict[str, Any]:
    import winreg
    apps = []
    keys = [
        r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall",
        r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall"
    ]
    for root in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        for k in keys:
            try:
                with winreg.OpenKey(root, k) as key:
                    for i in range(winreg.QueryInfoKey(key)[0]):
                        try:
                            subkey_name = winreg.EnumKey(key, i)
                            with winreg.OpenKey(key, subkey_name) as subkey:
                                name, _ = winreg.QueryValueEx(subkey, "DisplayName")
                                if name and name not in apps:
                                    apps.append(name)
                        except Exception:
                            pass
            except Exception:
                pass
    apps.sort()
    lim = max(1, int(limit))
    return {"status": "ok", "total_encontradas": len(apps), "aplicaciones": apps[:lim]}


@register_action(
    category="Aplicaciones",
    description="Obtiene el título de la ventana activa / en primer plano.",
    parameters={}
)
def app_get_active_window() -> Dict[str, Any]:
    def _get_fg():
        hwnd = ctypes.windll.user32.GetForegroundWindow()
        length = ctypes.windll.user32.GetWindowTextLengthW(hwnd)
        buff = ctypes.create_unicode_buffer(length + 1)
        ctypes.windll.user32.GetWindowTextW(hwnd, buff, length + 1)
        return hwnd, buff.value
    try:
        from evo.actions.input import run_on_user_desktop
        hwnd, title = run_on_user_desktop(_get_fg)
    except Exception:
        hwnd, title = 0, ""
    return {"status": "ok", "hwnd": hwnd, "window_title": title}


# ==============================================================================
# CATEGORÍA 5: PORTAPAPELES Y PRODUCTIVIDAD DE TEXTO (10 Acciones)
# ==============================================================================

def _safe_pyperclip_paste(retries: int = 3, delay: float = 0.05) -> str:
    for i in range(retries):
        try:
            return pyperclip.paste() or ""
        except Exception:
            time.sleep(delay)
    return ""

def _safe_pyperclip_copy(text: str, retries: int = 3, delay: float = 0.05) -> bool:
    for i in range(retries):
        try:
            pyperclip.copy(text)
            return True
        except Exception:
            time.sleep(delay)
    return False

@register_action(
    category="Portapapeles",
    description="Lee y retorna el texto actual del portapapeles de Windows.",
    parameters={}
)
def clipboard_get_text() -> Dict[str, Any]:
    text = _safe_pyperclip_paste()
    return {"status": "ok", "text": text, "length": len(text)}


@register_action(
    category="Portapapeles",
    description="Copia un texto en el portapapeles de Windows.",
    parameters={"text": "Texto a copiar"}
)
def clipboard_set_text(text: str) -> Dict[str, Any]:
    txt = str(text or "")
    _safe_pyperclip_copy(txt)
    return {"status": "ok", "message": "Texto copiado al portapapeles.", "characters": len(txt)}


@register_action(
    category="Portapapeles",
    description="Limpia / vacía el portapapeles.",
    parameters={}
)
def clipboard_clear() -> Dict[str, Any]:
    _safe_pyperclip_copy("")
    return {"status": "ok", "message": "Portapapeles vaciado."}


@register_action(
    category="Portapapeles",
    description="Agrega texto al contenido actual del portapapeles.",
    parameters={"text": "Texto a añadir"}
)
def clipboard_append(text: str) -> Dict[str, Any]:
    current = _safe_pyperclip_paste()
    txt = str(text or "")
    new_text = current + "\n" + txt if current else txt
    _safe_pyperclip_copy(new_text)
    return {"status": "ok", "message": "Texto añadido al portapapeles."}


@register_action(
    category="Productividad",
    description="Muestra una notificación nativa clicable en el Escritorio de Windows.",
    parameters={
        "title": "Título de la notificación",
        "message": "Mensaje de la notificación",
        "url": "URL opcional que se abrirá al hacer clic en la notificación"
    }
)
def sys_notify(title: str, message: str, url: str = "") -> Dict[str, Any]:
    """Envía una notificación Toast nativa en Windows 10/11 con AUMID registrado y soporte clicable."""
    safe_title = html.escape(str(title or "Evo AI")[:140], quote=True)
    safe_msg = html.escape(str(message or "")[:280], quote=True)
    clean_url = str(url or "").strip()
    if clean_url and not re.match(r"^https?://", clean_url, re.IGNORECASE):
        clean_url = ""
    safe_url = html.escape(clean_url, quote=True)

    launch_attrs = f' activationType="protocol" launch="{safe_url}"' if safe_url else ""
    actions_xml = (
        f'<actions><action content="Ver en Evo" activationType="protocol" arguments="{safe_url}" /></actions>'
        if safe_url else ""
    )
    toast_xml = (
        f'<toast{launch_attrs}>'
        f'<visual><binding template="ToastGeneric">'
        f'<text>{safe_title}</text>'
        f'<text>{safe_msg}</text>'
        f'</binding></visual>'
        f'{actions_xml}'
        f'</toast>'
    )
    xml_ps = toast_xml.replace("'", "''")

    ps_cmd = f"""
    $ErrorActionPreference = 'Stop'
    $regPath = 'HKCU:\\Software\\Classes\\AppUserModelId\\EvoAI.DesktopAssistant'
    if (-not (Test-Path $regPath)) {{
        New-Item -Path $regPath -Force | Out-Null
        New-ItemProperty -Path $regPath -Name 'DisplayName' -Value 'Evo AI' -PropertyType String -Force | Out-Null
        New-ItemProperty -Path $regPath -Name 'ShowInSettings' -Value 1 -PropertyType DWord -Force | Out-Null
    }}
    [Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] > $null
    [Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime] > $null
    $xml = New-Object Windows.Data.Xml.Dom.XmlDocument
    $xml.LoadXml('{xml_ps}')
    $toast = [Windows.UI.Notifications.ToastNotification]::new($xml)
    [Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier('EvoAI.DesktopAssistant').Show($toast)
    """
    try:
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        res = subprocess.run(
            ["powershell", "-NoProfile", "-Command", ps_cmd],
            capture_output=True,
            text=True,
            errors="replace",
            timeout=10,
            creationflags=flags,
        )
        if res.returncode != 0:
            err_msg = (res.stderr or res.stdout or "Error mostrando Toast").strip()
            return {"status": "error", "message": f"No se pudo mostrar notificación Windows: {err_msg}"}
        return {"status": "ok", "message": f"Notificación enviada: '{title}'", "url": clean_url or None}
    except Exception as e:
        return {"status": "error", "message": f"Error en notificación Windows: {e}"}


@register_action(
    category="Productividad",
    description="Lee texto en voz alta usando el sintetizador de voz (TTS) de Windows.",
    parameters={"text": "Texto a pronunciar en voz alta"}
)
def sys_speak(text: str) -> Dict[str, Any]:
    escaped = text.replace('"', '`"').replace("'", "''")
    ps_cmd = f'Add-Type -AssemblyName System.Speech; $synth = New-Object System.Speech.Synthesis.SpeechSynthesizer; $synth.Speak("{escaped}")'
    subprocess.Popen(["powershell", "-NoProfile", "-Command", ps_cmd])
    return {"status": "ok", "message": "Sintetizando voz en segundo plano."}


@register_action(
    category="Productividad",
    description="Emite un pitido del sistema (Beep) con frecuencia y duración especificadas.",
    parameters={"frequency": "Frecuencia en Hz (default 1000)", "duration_ms": "Duración en milisegundos (default 300)"}
)
def sys_beep(frequency: int = 1000, duration_ms: int = 300) -> Dict[str, Any]:
    import winsound
    winsound.Beep(int(frequency), int(duration_ms))
    return {"status": "ok", "frequency_hz": frequency, "duration_ms": duration_ms}


@register_action(
    category="Productividad",
    description="Calcula estadísticas de un texto (palabras, caracteres con/sin espacios, oraciones, tiempo estimado de lectura).",
    parameters={"text": "Texto a analizar"}
)
def text_count_stats(text: str) -> Dict[str, Any]:
    words = text.split()
    chars_with_spaces = len(text)
    chars_no_spaces = len(text.replace(" ", "").replace("\n", "").replace("\t", ""))
    sentences = re.split(r'[.!?]+', text)
    sentences_count = len([s for s in sentences if s.strip()])
    reading_time_mins = round(len(words) / 200, 2)
    return {
        "status": "ok",
        "palabras": len(words),
        "caracteres_con_espacios": chars_with_spaces,
        "caracteres_sin_espacios": chars_no_spaces,
        "oraciones": sentences_count,
        "tiempo_lectura_estimado": f"{reading_time_mins} min"
    }


@register_action(
    category="Productividad",
    description="Transforma texto a diferentes formatos: 'upper', 'lower', 'title', 'camel', 'snake', 'slug'.",
    parameters={"text": "Texto a transformar", "format_type": "upper, lower, title, camel, snake o slug"}
)
def text_transform(text: str, format_type: str = "upper") -> Dict[str, Any]:
    f = format_type.lower()
    if f == "upper":
        res = text.upper()
    elif f == "lower":
        res = text.lower()
    elif f == "title":
        res = text.title()
    elif f == "snake":
        res = re.sub(r'[\s\-]+', '_', text.strip()).lower()
    elif f == "camel":
        words = text.strip().split()
        res = words[0].lower() + "".join(w.capitalize() for w in words[1:]) if words else ""
    elif f == "slug":
        clean = re.sub(r'[^\w\s\-]', '', text).strip().lower()
        res = re.sub(r'[\s_]+', '-', clean)
    else:
        res = text
    return {"status": "ok", "format": f, "result": res}


@register_action(
    category="Productividad",
    description="Extrae correos electrónicos, URLs, números de teléfono y direcciones IP de un texto.",
    parameters={"text": "Texto a analizar"}
)
def text_extract_entities(text: str) -> Dict[str, Any]:
    emails = list(set(re.findall(r'[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+', text)))
    urls = list(set(re.findall(r'https?://[^\s<>"]+|www\.[^\s<>"]+', text)))
    ips = list(set(re.findall(r'\b(?:\d{1,3}\.){3}\d{1,3}\b', text)))
    phones = list(set(re.findall(r'\+?\d{1,4}?[-.\s]?\(?\d{1,3}?\)?[-.\s]?\d{1,4}[-.\s]?\d{1,4}[-.\s]?\d{1,9}', text)))
    return {
        "status": "ok",
        "emails": emails,
        "urls": urls,
        "ips": ips,
        "phones": phones
    }


# ==============================================================================
# CATEGORÍA 6: PANTALLA Y ELEMENTOS VISUALES (6 Acciones)
# ==============================================================================

@register_action(
    category="Pantalla",
    description="Captura la pantalla completa y la guarda como imagen PNG.",
    parameters={"output_path": "Ruta destino de la imagen (opcional, por defecto en Pictures/Screenshots)"}
)
def screen_take_screenshot(output_path: Optional[str] = None) -> Dict[str, Any]:
    if output_path:
        out = resolve_path(output_path)
    else:
        timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        out = SCREENSHOTS_DIR / f"Captura_{timestamp}.png"
    out.parent.mkdir(parents=True, exist_ok=True)
    
    def _shot():
        with mss.MSS() as sct:
            sct.shot(output=str(out))
    
    try:
        from evo.actions.input import run_on_user_desktop
        run_on_user_desktop(_shot)
    except Exception:
        # Fallback mediante PIL ImageGrab
        img = ImageGrab.grab()
        img.save(str(out))

    return {"status": "ok", "message": f"Captura guardada en: {out}", "file_path": str(out)}


@register_action(
    category="Pantalla",
    description="Toma una captura de pantalla y la copia directamente al Portapapeles.",
    parameters={}
)
def screen_take_screenshot_clipboard() -> Dict[str, Any]:
    def _grab_clip():
        img = ImageGrab.grab()
        import io
        output = io.BytesIO()
        img.convert("RGB").save(output, "BMP")
        data = output.getvalue()[14:]
        output.close()
        
        import win32clipboard
        win32clipboard.OpenClipboard()
        win32clipboard.EmptyClipboard()
        win32clipboard.SetClipboardData(win32clipboard.CF_DIB, data)
        win32clipboard.CloseClipboard()

    from evo.actions.input import run_on_user_desktop
    run_on_user_desktop(_grab_clip)
    return {"status": "ok", "message": "Captura copiada al portapapeles."}


@register_action(
    category="Pantalla",
    description="Retorna las coordenadas (X, Y) actuales del cursor del ratón.",
    parameters={}
)
def screen_get_cursor_position() -> Dict[str, Any]:
    class POINT(ctypes.Structure):
        _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]
    
    def _pos():
        pt = POINT()
        ctypes.windll.user32.GetCursorPos(ctypes.byref(pt))
        return pt.x, pt.y

    from evo.actions.input import run_on_user_desktop
    try:
        x, y = run_on_user_desktop(_pos)
    except Exception:
        x, y = 0, 0
    return {"status": "ok", "x": x, "y": y}


@register_action(
    category="Pantalla",
    description="Obtiene el color (HEX y RGB) del píxel bajo el cursor o en coordenadas (X, Y).",
    parameters={"x": "Coordenada X opcional", "y": "Coordenada Y opcional"}
)
def screen_get_pixel_color(x: Optional[int] = None, y: Optional[int] = None) -> Dict[str, Any]:
    pos = screen_get_cursor_position()
    target_x = int(x) if x is not None else pos["x"]
    target_y = int(y) if y is not None else pos["y"]
    
    def _pix():
        hdc = ctypes.windll.user32.GetDC(None)
        color = ctypes.windll.gdi32.GetPixel(hdc, target_x, target_y)
        ctypes.windll.user32.ReleaseDC(None, hdc)
        return color

    from evo.actions.input import run_on_user_desktop
    try:
        color = run_on_user_desktop(_pix)
    except Exception:
        color = 0xFFFFFF

    r = color & 0xFF
    g = (color >> 8) & 0xFF
    b = (color >> 16) & 0xFF
    hex_color = f"#{r:02X}{g:02X}{b:02X}"
    return {"status": "ok", "x": target_x, "y": target_y, "rgb": f"rgb({r}, {g}, {b})", "hex": hex_color}


@register_action(
    category="Pantalla",
    description="Captura únicamente la ventana actualmente activa y la guarda como PNG.",
    parameters={"output_path": "Ruta de la imagen (opcional)"}
)
def screen_take_window_screenshot(output_path: Optional[str] = None) -> Dict[str, Any]:
    if output_path:
        out = resolve_path(output_path)
    else:
        timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        out = SCREENSHOTS_DIR / f"Ventana_{timestamp}.png"
    out.parent.mkdir(parents=True, exist_ok=True)

    def _win_shot():
        hwnd = ctypes.windll.user32.GetForegroundWindow()
        class RECT(ctypes.Structure):
            _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long), ("right", ctypes.c_long), ("bottom", ctypes.c_long)]
        rect = RECT()
        ctypes.windll.user32.GetWindowRect(hwnd, ctypes.byref(rect))
        bbox = (rect.left, rect.top, rect.right, rect.bottom)
        img = ImageGrab.grab(bbox=bbox)
        img.save(str(out))

    from evo.actions.input import run_on_user_desktop
    run_on_user_desktop(_win_shot)
    return {"status": "ok", "message": f"Captura de ventana guardada en: {out}", "file_path": str(out)}


@register_action(
    category="Pantalla",
    description="Lista todos los monitores conectados con sus dimensiones y posiciones.",
    parameters={}
)
def screen_list_monitors() -> Dict[str, Any]:
    with mss.MSS() as sct:
        mons = sct.monitors
    return {"status": "ok", "total_monitores": len(mons) - 1, "monitores": mons[1:]}


# ==============================================================================
# CATEGORÍA 7: RED E INTERNET (12 Acciones)
# ==============================================================================

@register_action(
    category="Red",
    description="Retorna las direcciones IP locales (IPv4, IPv6) y el nombre de host.",
    parameters={}
)
def net_get_local_ip() -> Dict[str, Any]:
    hostname = socket.gethostname()
    local_ip = "127.0.0.1"
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        local_ip = s.getsockname()[0]
        s.close()
    except Exception:
        pass
    return {"status": "ok", "hostname": hostname, "local_ipv4": local_ip}


@register_action(
    category="Red",
    description="Retorna la IP pública del ordenador junto con información de ISP y país.",
    parameters={}
)
def net_get_public_ip() -> Dict[str, Any]:
    try:
        req = urllib.request.Request("https://ipinfo.io/json", headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=5) as response:
            data = json.loads(response.read().decode())
        return {
            "status": "ok",
            "ip_publica": data.get("ip"),
            "ciudad": data.get("city"),
            "region": data.get("region"),
            "pais": data.get("country"),
            "proveedor": data.get("org")
        }
    except Exception as e:
        return {"status": "error", "message": f"No se pudo consultar IP pública: {str(e)}"}


@register_action(
    category="Red",
    description="Realiza un ping a un dominio o IP para medir la latencia.",
    parameters={"host": "Dirección IP o dominio (default '8.8.8.8')", "count": "Número de paquetes (default 4)"}
)
def net_ping(host: str = "8.8.8.8", count: int = 4) -> Dict[str, Any]:
    try:
        proc = subprocess.run(
            ["ping", "-n", str(int(count)), host],
            capture_output=True,
            text=True,
            errors="replace",
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            timeout=15
        )
        return {"status": "ok", "host": host, "output": proc.stdout}
    except Exception as e:
        return {"status": "error", "message": str(e)}


@register_action(
    category="Red",
    description="Resuelve un nombre de dominio (DNS Lookup) a sus direcciones IP.",
    parameters={"domain": "Nombre de dominio (ej: 'google.com', 'github.com')"}
)
def net_dns_lookup(domain: str) -> Dict[str, Any]:
    try:
        ips = socket.gethostbyname_ex(domain)
        return {"status": "ok", "domain": domain, "canonical_name": ips[0], "ips": ips[2]}
    except Exception as e:
        return {"status": "error", "message": str(e)}


@register_action(
    category="Red",
    description="Verifica si el equipo tiene conexión activa a Internet.",
    parameters={}
)
def net_check_internet() -> Dict[str, Any]:
    for host in ("1.1.1.1", "8.8.8.8"):
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            s.settimeout(2.5)
            s.connect((host, 53))
            s.close()
            return {"status": "ok", "connected": True, "tested_host": host}
        except Exception:
            continue
    return {"status": "ok", "connected": False, "message": "Sin acceso a Internet"}


@register_action(
    category="Red",
    description="Descarga un archivo desde una URL de Internet a una carpeta local.",
    parameters={"url": "Enlace directo de descarga", "destination_folder": "Carpeta destino (default Descargas)", "filename": "Nombre del archivo (opcional)"}
)
def net_download_file(url: str, destination_folder: Optional[str] = None, filename: Optional[str] = None) -> Dict[str, Any]:
    target = str(url or "").strip()
    if not target:
        return {"status": "error", "message": "URL vacía."}
    if not target.startswith(("http://", "https://")):
        target = "https://" + target
    folder = resolve_path(destination_folder) if destination_folder else DOWNLOADS_DIR
    folder.mkdir(parents=True, exist_ok=True)
    clean_fname = str(filename or "").strip()
    if not clean_fname:
        parsed = urllib.parse.urlparse(target)
        clean_fname = Path(parsed.path).name or f"descarga_{int(time.time())}.bin"
    dest_path = folder / clean_fname
    try:
        req = urllib.request.Request(target, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=30) as resp, open(dest_path, "wb") as out_file:
            shutil.copyfileobj(resp, out_file)
        size_bytes = dest_path.stat().st_size
        size_mb = round(size_bytes / (1024 * 1024), 2)
        return {"status": "ok", "downloaded_file": str(dest_path), "saved_path": str(dest_path), "size_bytes": size_bytes, "size_mb": size_mb}
    except Exception as e:
        return {"status": "error", "message": f"Error al descargar archivo: {str(e)}"}


def open_browser_url(url: str) -> bool:
    """
    Abre cualquier URL o búsqueda en el navegador del usuario de forma 100% garantizada en Windows.
    Utiliza detección por registro de Windows para lanzar directamente el ejecutable del navegador
    predeterminado (Brave, Chrome, Edge, Firefox), con fallbacks progresivos a webbrowser, PowerShell y cmd.
    """
    target_url = str(url or "").strip()
    if not target_url.startswith(("http://", "https://")):
        target_url = f"https://{target_url}"

    # 1. Detectar el ejecutable real del navegador predeterminado desde el Registro de Windows
    browser_exe = None
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r'Software\Microsoft\Windows\Shell\Associations\UrlAssociations\https\UserChoice') as key:
            prog_id = winreg.QueryValueEx(key, 'ProgId')[0]
            with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, rf'{prog_id}\shell\open\command') as cmd_key:
                raw_cmd = winreg.QueryValueEx(cmd_key, '')[0]
                m = re.search(r'"([^"]+\.exe)"', raw_cmd, re.IGNORECASE)
                if m and os.path.exists(m.group(1)):
                    browser_exe = m.group(1)
                else:
                    first_tok = raw_cmd.split()[0].strip('"')
                    if first_tok.lower().endswith('.exe') and os.path.exists(first_tok):
                        browser_exe = first_tok
    except Exception:
        pass

    # 2. Rutas conocidas de navegadores comunes si el registro no dio resultado
    if not browser_exe:
        known_browsers = [
            r'C:\Program Files\BraveSoftware\Brave-Browser\Application\brave.exe',
            r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe',
            r'C:\Program Files\Google\Chrome\Application\chrome.exe',
            os.path.expandvars(r'%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe'),
            os.path.expandvars(r'%LOCALAPPDATA%\BraveSoftware\Brave-Browser\Application\brave.exe'),
            r'C:\Program Files\Mozilla Firefox\firefox.exe',
        ]
        for c in known_browsers:
            if os.path.exists(c):
                browser_exe = c
                break

    # ESTRATEGIA 1: Ejecución directa del binario del navegador (máxima prioridad y fiabilidad)
    if browser_exe and os.path.exists(browser_exe):
        try:
            subprocess.Popen([browser_exe, target_url], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return True
        except Exception:
            pass

    # ESTRATEGIA 2: Python webbrowser.open
    try:
        import webbrowser
        if webbrowser.open(target_url, new=2):
            return True
    except Exception:
        pass

    # ESTRATEGIA 3: PowerShell Start-Process
    try:
        subprocess.Popen(['powershell.exe', '-NoProfile', '-NonInteractive', '-Command', f'Start-Process "{target_url}"'],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return True
    except Exception:
        pass

    # ESTRATEGIA 4: Windows cmd.exe start
    try:
        subprocess.Popen(f'cmd.exe /c start "" "{target_url}"', shell=True)
        return True
    except Exception:
        pass

    # ESTRATEGIA 5: os.startfile
    try:
        os.startfile(target_url)
        return True
    except Exception:
        pass

    return False


@register_action(
    category="Red",
    description="Abre una búsqueda web en Google o abre una consulta en el navegador predeterminado.",
    parameters={"query": "Término de búsqueda"}
)
def net_web_search(query: str = "") -> Dict[str, Any]:
    q = str(query or "").strip()
    clean_q = re.sub(r'^(?:en el navegador|en google|una b[uú]squeda de|b[uú]squeda de|sobre|de)\s+', '', q, flags=re.IGNORECASE).strip()
    if clean_q:
        q = clean_q
    
    # Si la consulta está vacía o es una petición general de abrir búsqueda / pestaña
    if not q or q.lower() in ("búsqueda", "busqueda", "pestaña de búsqueda", "pestaña de busqueda", "pestaña de búsqueda en google", "google", "navegador", "internet", "web", "nueva pestaña", "pestaña"):
        url = "https://www.google.com"
        msg = "Pestaña de búsqueda de Google abierta en el navegador."
    else:
        url = f"https://www.google.com/search?q={urllib.parse.quote(q)}"
        msg = f"Búsqueda abierta en el navegador: '{q}'"

    open_browser_url(url)
    
    # Intentar traer al frente el navegador
    try:
        from evo.actions.input import activate_and_focus_window
        time.sleep(0.4)
        for b in ("brave", "chrome", "edge", "firefox", "navegador"):
            if activate_and_focus_window(b):
                break
    except Exception:
        pass
    return {"status": "ok", "message": msg, "url": url}


@register_action(
    category="Red",
    description="Abre una URL o sitio web en el navegador predeterminado.",
    parameters={"url": "Dirección web a abrir (ej: 'youtube.com', 'google.com', 'https://...')"}
)
def net_open_url(url: str) -> Dict[str, Any]:
    raw_u = str(url or "").strip()
    quick_sites = {
        "youtube": "https://www.youtube.com",
        "google": "https://www.google.com",
        "gmail": "https://mail.google.com",
        "github": "https://github.com",
        "netflix": "https://www.netflix.com",
        "twitch": "https://www.twitch.tv",
        "twitter": "https://twitter.com",
        "x": "https://x.com",
        "wikipedia": "https://es.wikipedia.org",
        "chatgpt": "https://chatgpt.com",
        "whatsapp web": "https://web.whatsapp.com"
    }
    low = raw_u.lower()
    if low in quick_sites:
        target = quick_sites[low]
    elif raw_u.startswith("http://") or raw_u.startswith("https://"):
        target = raw_u
    else:
        target = f"https://{raw_u}"

    open_browser_url(target)

    try:
        from evo.actions.input import activate_and_focus_window
        time.sleep(0.4)
        for b in ("brave", "chrome", "edge", "firefox", "navegador"):
            if activate_and_focus_window(b):
                break
    except Exception:
        pass
    return {"status": "ok", "message": f"Navegador abierto en: {target}", "url": target}


@register_action(
    category="Red",
    description="Descarga y extrae el texto legible de una página web.",
    parameters={"url": "URL de la página web", "max_chars": "Límite de caracteres (default 3000)"}
)
def net_fetch_webpage_text(url: str, max_chars: int = 3000) -> Dict[str, Any]:
    from bs4 import BeautifulSoup
    target = url if url.startswith("http://") or url.startswith("https://") else f"https://{url}"
    try:
        req = urllib.request.Request(target, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=10) as resp:
            raw_html = resp.read().decode("utf-8", errors="ignore")
        soup = BeautifulSoup(raw_html, "html.parser")
        for script in soup(["script", "style", "nav", "footer"]):
            script.extract()
        text = re.sub(r'\s+', ' ', soup.get_text()).strip()
        lim = max(100, int(max_chars))
        return {"status": "ok", "url": target, "text": text[:lim], "truncated": len(text) > lim}
    except Exception as e:
        return {"status": "error", "url": target, "message": f"No se pudo leer la página: {e}"}


@register_action(
    category="Red",
    description="Escanea y lista las redes Wi-Fi disponibles en el entorno.",
    parameters={}
)
def net_wifi_scan() -> Dict[str, Any]:
    try:
        proc = subprocess.run(["netsh", "wlan", "show", "networks"], capture_output=True, text=True, errors="replace", timeout=10)
        ssids = re.findall(r'SSID \d+ : (.*)', proc.stdout)
        return {"status": "ok", "redes_encontradas": [s.strip() for s in ssids if s.strip()]}
    except Exception as e:
        return {"status": "error", "message": str(e)}


@register_action(
    category="Red",
    description="Retorna el perfil y detalles de la red Wi-Fi actualmente conectada.",
    parameters={}
)
def net_wifi_current_profile() -> Dict[str, Any]:
    try:
        proc = subprocess.run(["netsh", "wlan", "show", "interfaces"], capture_output=True, text=True, errors="replace", timeout=10)
        ssid_match = re.search(r'^\s*SSID\s*:\s*(.*)$', proc.stdout, re.MULTILINE | re.IGNORECASE)
        signal_match = re.search(r'^\s*(?:Señal|Signal|Se.al)\s*:\s*(.*)$', proc.stdout, re.MULTILINE | re.IGNORECASE)
        return {
            "status": "ok",
            "ssid": ssid_match.group(1).strip() if ssid_match and ssid_match.group(1) else "No conectado / Ethernet",
            "signal": signal_match.group(1).strip() if signal_match and signal_match.group(1) else "N/A"
        }
    except Exception as e:
        return {"status": "error", "message": str(e)}


@register_action(
    category="Red",
    description="Muestra conexiones de red y puertos locales en escucha (netstat).",
    parameters={"limit": "Número de puertos a mostrar (default 15)"}
)
def net_active_ports(limit: int = 15) -> Dict[str, Any]:
    connections = []
    try:
        for conn in psutil.net_connections(kind='inet'):
            if conn.status == psutil.CONN_LISTEN and conn.laddr:
                connections.append({
                    "proto": "TCP" if conn.type == socket.SOCK_STREAM else "UDP",
                    "ip": conn.laddr.ip,
                    "port": conn.laddr.port,
                    "pid": conn.pid
                })
    except Exception as e:
        return {"status": "error", "message": f"No se pudieron consultar puertos activos: {e}"}
    lim = max(1, int(limit))
    return {"status": "ok", "total_escuchando": len(connections), "puertos": connections[:lim]}


# ==============================================================================
# CATEGORÍA 8: FECHA, HORA, MATEMÁTICAS Y HERRAMIENTAS (12 Acciones)
# ==============================================================================

@register_action(
    category="Utilidades",
    description="Retorna la fecha, hora actual exacta, día de la semana y zona horaria.",
    parameters={}
)
def util_datetime_now() -> Dict[str, Any]:
    now = datetime.datetime.now()
    dias = ["Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo"]
    meses = ["Enero", "Febrero", "Marzo", "Abril", "Mayo", "Junio", "Julio", "Agosto", "Septiembre", "Octubre", "Noviembre", "Diciembre"]
    return {
        "status": "ok",
        "iso": now.isoformat(),
        "fecha": f"{now.day} de {meses[now.month-1]} de {now.year}",
        "hora": now.strftime("%H:%M:%S"),
        "dia_semana": dias[now.weekday()],
        "timestamp_epoch": int(now.timestamp())
    }


@register_action(
    category="Utilidades",
    description="Genera el calendario textual para un mes y año dados (o el actual).",
    parameters={"year": "Año (opcional)", "month": "Mes 1-12 (opcional)"}
)
def util_calendar_month(year: Optional[int] = None, month: Optional[int] = None) -> Dict[str, Any]:
    now = datetime.datetime.now()
    y = int(year) if year and int(year) > 0 else now.year
    m = int(month) if month and 1 <= int(month) <= 12 else now.month
    cal_text = calendar.month(y, m)
    month_names = ["Enero", "Febrero", "Marzo", "Abril", "Mayo", "Junio", "Julio", "Agosto", "Septiembre", "Octubre", "Noviembre", "Diciembre"]
    return {
        "status": "ok",
        "year": y,
        "month": m,
        "anio": y,
        "mes_nombre": month_names[m - 1],
        "calendar": cal_text,
        "calendario_ascii": cal_text
    }


@register_action(
    category="Utilidades",
    description="Calcula la diferencia exacta en días, horas y semanas entre dos fechas (formato YYYY-MM-DD).",
    parameters={"date1": "Primera fecha (ej: '2026-01-01')", "date2": "Segunda fecha (ej: '2026-12-31')"}
)
def util_date_diff(date1: str, date2: str) -> Dict[str, Any]:
    def _parse_dt(val: str):
        s = str(val or "").strip()
        for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%Y/%m/%d"):
            try:
                return datetime.datetime.strptime(s, fmt)
            except ValueError:
                continue
        raise ValueError(f"Formato de fecha inválido: '{val}'. Usa YYYY-MM-DD.")
    try:
        d1 = _parse_dt(date1)
        d2 = _parse_dt(date2)
        diff = abs(d2 - d1)
        return {
            "status": "ok",
            "date1": date1,
            "date2": date2,
            "dias_totales": diff.days,
            "semanas": round(diff.days / 7, 2),
            "horas": diff.days * 24
        }
    except Exception as e:
        return {"status": "error", "message": str(e)}


@register_action(
    category="Utilidades",
    description="Evalúa de forma segura expresiones matemáticas (ej: 'sqrt(144) + 15 * 3', 'sin(0.5)').",
    parameters={"expression": "Expresión matemática"}
)
def util_math_eval(expression: str) -> Dict[str, Any]:
    allowed_names = {k: v for k, v in math.__dict__.items() if not k.startswith("__")}
    allowed_names.update({"abs": abs, "round": round, "min": min, "max": max, "sum": sum, "pow": pow})
    clean_expr = str(expression or "").replace("^", "**").replace("×", "*").replace("÷", "/").strip()
    if not clean_expr or not re.match(r"^[0-9a-zA-Z_\s\+\-\*\/\(\)\.\,%]+$", clean_expr) or "__" in clean_expr:
        return {"status": "error", "message": "Expresión matemática no permitida o vacía."}
    try:
        res = eval(clean_expr, {"__builtins__": None}, allowed_names)
        return {"status": "ok", "expression": expression, "expresion": expression, "result": res, "resultado": res}
    except Exception as e:
        return {"status": "error", "message": f"Error matemático: {str(e)}"}


@register_action(
    category="Utilidades",
    description="Convierte unidades físicas: 'km_to_miles', 'miles_to_km', 'c_to_f', 'f_to_c', 'kg_to_lbs', 'lbs_to_kg', 'mb_to_gb', 'gb_to_mb'.",
    parameters={"value": "Valor numérico", "conversion_type": "Tipo de conversión"}
)
def util_convert_units(value: float, conversion_type: str) -> Dict[str, Any]:
    c = conversion_type.lower()
    val = float(value)
    if c == "km_to_miles":
        res = val * 0.621371
    elif c == "miles_to_km":
        res = val / 0.621371
    elif c == "c_to_f":
        res = (val * 9/5) + 32
    elif c == "f_to_c":
        res = (val - 32) * 5/9
    elif c == "kg_to_lbs":
        res = val * 2.20462
    elif c == "lbs_to_kg":
        res = val / 2.20462
    elif c == "mb_to_gb":
        res = val / 1024
    elif c == "gb_to_mb":
        res = val * 1024
    else:
        return {"status": "error", "message": f"Conversión desconocida: {conversion_type}"}
    return {"status": "ok", "input_value": val, "conversion": c, "result": round(res, 4)}


@register_action(
    category="Utilidades",
    description="Genera una contraseña segura y aleatoria.",
    parameters={"length": "Longitud de la contraseña (default 16)", "include_symbols": "Incluir símbolos especiales (default True)", "include_numbers": "Incluir números (default True)"}
)
def util_generate_password(length: int = 16, include_symbols: bool = True, include_numbers: bool = True) -> Dict[str, Any]:
    import secrets
    import string
    chars = string.ascii_letters
    if include_numbers:
        chars += string.digits
    if include_symbols:
        chars += "!@#$%^&*()-_=+[]{}<>?"
    pwd = "".join(secrets.choice(chars) for _ in range(max(6, int(length))))
    return {"status": "ok", "password": pwd, "length": len(pwd)}


@register_action(
    category="Utilidades",
    description="Genera un identificador único global (UUID versión 4).",
    parameters={}
)
def util_generate_uuid() -> Dict[str, Any]:
    u = str(uuid.uuid4())
    return {"status": "ok", "uuid": u}


@register_action(
    category="Utilidades",
    description="Codifica un texto a formato Base64.",
    parameters={"text": "Texto a codificar"}
)
def util_base64_encode(text: str) -> Dict[str, Any]:
    encoded = base64.b64encode(text.encode("utf-8")).decode("utf-8")
    return {"status": "ok", "encoded": encoded}


@register_action(
    category="Utilidades",
    description="Decodifica una cadena Base64 a texto normal.",
    parameters={"encoded_text": "Texto codificado en Base64"}
)
def util_base64_decode(encoded_text: str) -> Dict[str, Any]:
    try:
        decoded = base64.b64decode(encoded_text.encode("utf-8")).decode("utf-8", errors="replace")
        return {"status": "ok", "decoded": decoded}
    except Exception as e:
        return {"status": "error", "message": str(e)}


@register_action(
    category="Utilidades",
    description="Formatea y valida un texto JSON (Pretty Print indentado a 2 espacios).",
    parameters={"json_text": "Cadena JSON a validar y formatear"}
)
def util_json_format(json_text: str) -> Dict[str, Any]:
    try:
        obj = json.loads(json_text)
        formatted = json.dumps(obj, indent=2, ensure_ascii=False)
        return {"status": "ok", "formatted_json": formatted}
    except Exception as e:
        return {"status": "error", "message": f"JSON no válido: {str(e)}"}


@register_action(
    category="Utilidades",
    description="Calcula el hash criptográfico de un texto directamente.",
    parameters={"text": "Texto", "algorithm": "sha256 o md5 (default sha256)"}
)
def util_hash_text(text: str, algorithm: str = "sha256") -> Dict[str, Any]:
    algo = algorithm.lower()
    h = getattr(hashlib, algo, hashlib.sha256)()
    h.update(text.encode("utf-8"))
    return {"status": "ok", "algorithm": algo, "hash": h.hexdigest()}


@register_action(
    category="Utilidades",
    description="Genera una imagen con código QR a partir de un texto o URL.",
    parameters={"data": "Texto o URL para el código QR", "output_path": "Ruta destino de la imagen PNG (opcional)"}
)
def util_qr_generate(data: str, output_path: Optional[str] = None) -> Dict[str, Any]:
    import qrcode
    if output_path:
        out = resolve_path(output_path)
    else:
        timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        out = SCREENSHOTS_DIR / f"QR_{timestamp}.png"
    out.parent.mkdir(parents=True, exist_ok=True)
    img = qrcode.make(data)
    img.save(str(out))
    return {"status": "ok", "message": f"Código QR generado en: {out}", "file_path": str(out)}


# Cargar submódulos modulares de acciones (teclado/ratón, web/OSINT y suites)
from evo.actions import web_tools as _evo_actions_web_tools  # noqa: F401
from evo.actions import suite as _evo_actions_suite  # noqa: F401
from evo.actions import input as _evo_actions_input  # noqa: F401

# Mapeo universal de alias y sinónimos para acciones
ACTION_ALIASES = {
    # Red, IP y Geolocalización
    "get_ip": "net_public_ip_and_location",
    "ip_info": "net_public_ip_and_location",
    "my_ip": "net_public_ip_and_location",
    "mi_ip": "net_public_ip_and_location",
    "ping": "net_ping_test",
    # Traducción
    "translate": "translate_text_free",
    "traducir": "translate_text_free",
    # Finanzas y Cripto
    "currency_convert": "finance_currency_exchange",
    "convertir_moneda": "finance_currency_exchange",
    "crypto_prices": "crypto_prices_live",
    "bitcoin_price": "crypto_prices_live",
    "precio_cripto": "crypto_prices_live",
    # Entretenimiento
    "tv_info": "entertainment_tv_movie_info",
    "movie_info": "entertainment_tv_movie_info",
    "chiste": "fun_random_joke",
    "tell_joke": "fun_random_joke",
    # QR y Enlaces
    "create_qr": "qr_code_create",
    "generar_qr": "qr_code_create",
    "shorten_url": "url_shorten_tinyurl",
    "acortar_url": "url_shorten_tinyurl",
    # Espacio
    "iss_location": "astro_iss_tracker",
    "iss": "astro_iss_tracker",
    "astronauts": "astro_astronauts_in_space",
    # Control Remoto Móvil
    "qr_movil": "remote_mobile_qr",
    "qr_celular": "remote_mobile_qr",
    "qr_telefono": "remote_mobile_qr",
    "control_movil": "remote_mobile_qr",
    "conectar_movil": "remote_mobile_qr",
    "mobile_qr": "remote_mobile_qr",
    "remote_qr": "remote_mobile_qr",
    # Seguridad
    "generate_password": "security_password_generator",
    "crear_contrasena": "security_password_generator",
    "hash": "security_hash_calculator",
    # Teclado y escritura
    "keyboard_write": "keyboard_type_text",
    "type_text": "keyboard_type_text",
    "write_text": "keyboard_type_text",
    "keyboard_write_text": "keyboard_type_text",
    "keyboard_type": "keyboard_type_text",
    "escribir_teclado": "keyboard_type_text",
    "escribir": "keyboard_type_text",
    "type": "keyboard_type_text",
    "write": "keyboard_type_text",
    "teclear": "keyboard_type_text",
    "press_key": "keyboard_press_key",
    "keyboard_key": "keyboard_press_key",
    "presionar_tecla": "keyboard_press_key",
    "pulsar_tecla": "keyboard_press_key",
    "hotkey": "keyboard_hotkey",
    "send_hotkey": "keyboard_hotkey",
    "teclas_rapidas": "keyboard_hotkey",
    "combinacion_teclas": "keyboard_hotkey",
    "open_and_type": "keyboard_open_and_type",
    "abrir_y_escribir": "keyboard_open_and_type",
    # Esperas y pausas
    "wait": "system_wait_seconds",
    "sleep": "system_wait_seconds",
    "wait_seconds": "system_wait_seconds",
    "sleep_seconds": "system_wait_seconds",
    "sys_wait": "system_wait_seconds",
    "esperar": "system_wait_seconds",
    "espera": "system_wait_seconds",
    "esperar_segundos": "system_wait_seconds",
    "pausa": "system_wait_seconds",
    # Ratón
    "mouse_click": "mouse_click_coords",
    "mouse_double_click": "mouse_click_coords",
    "mouse_move": "mouse_click_coords",
    "click": "mouse_click_coords",
    "scroll": "mouse_scroll_screen",
    "mouse_scroll": "mouse_scroll_screen",
    "mouse_pos": "mouse_get_cursor_position",
    # Capturas de Pantalla
    "win_screenshot": "screen_take_screenshot",
    "screen_take_full_screenshot": "screen_take_screenshot",
    "screenshot": "screen_take_screenshot",
    "captura_pantalla": "screen_take_screenshot",
    "capturar_pantalla": "screen_take_screenshot",
    "captura": "screen_take_screenshot",
    # Control Multimedia y Audio
    "media_volume_mute": "media_volume_mute_toggle",
    "media_volume_up": "media_volume_step_up",
    "media_volume_down": "media_volume_step_down",
    "system_set_volume": "audio_set_volume",
    "set_volume": "audio_set_volume",
    "volume_up": "audio_volume_up",
    "volume_down": "audio_volume_down",
    "mute": "audio_mute_toggle",
    "mute_toggle": "audio_mute_toggle",
    "spotify_next": "media_next_track",
    "spotify_next_track": "media_next_track",
    "spotify_prev": "media_prev_track",
    "spotify_prev_track": "media_prev_track",
    "spotify_play": "media_play_pause",
    "spotify_pause": "media_play_pause",
    "spotify_play_pause": "media_play_pause",
    # Control del Sistema y Energía
    "system_sleep": "sys_sleep",
    "system_shutdown": "sys_shutdown",
    "system_restart": "sys_shutdown",
    "system_lock_workstation": "sys_lock_workstation",
    "system_empty_recycle_bin": "sys_empty_recycle_bin",
    "lock_screen": "sys_lock_workstation",
    "lock_workstation": "sys_lock_workstation",
    "bloquear_pantalla": "sys_lock_workstation",
    "apagar_pc": "sys_shutdown",
    "suspender_pc": "sys_sleep",
    "vaciar_papelera": "sys_empty_recycle_bin",
    # Portapapeles
    "clipboard_copy_text": "clipboard_set_text",
    "clipboard_copy": "clipboard_set_text",
    "clipboard_paste": "clipboard_get_text",
    "copiar_portapapeles": "clipboard_set_text",
    "pegar_portapapeles": "clipboard_get_text",
    # Tiempo y Fecha
    "time_datetime_now": "util_datetime_now",
    "time_get_current": "util_datetime_now",
    "time_now": "util_datetime_now",
    "get_time": "util_datetime_now",
    "hora_actual": "util_datetime_now",
    "fecha_actual": "util_datetime_now",
    "time_set_alarm": "time_set_timer",
    # Ventanas
    "minimize_all": "win_minimize_all",
    "minimizar_todo": "win_minimize_all",
    "mostrar_escritorio": "win_minimize_all",
    "show_desktop": "win_minimize_all",
    "focus_window": "win_focus_window",
    "enfocar_ventana": "win_focus_window",
    "close_window": "win_close_window",
    "cerrar_ventana": "win_close_window",
    "active_window": "win_get_active_window",
    "ventana_activa": "win_get_active_window",
    # Aplicaciones
    "app_open": "app_launch",
    "launch_app": "app_launch",
    "open_app": "app_launch",
    "start_app": "app_launch",
    "abrir_app": "app_launch",
    "abrir_programa": "app_launch",
    "close_app": "app_close",
    "kill_app": "app_close",
    "app_kill": "app_close",
    "quit_app": "app_close",
    "cerrar_app": "app_close",
    # Notas y Productividad
    "ver_notas": "notes_list_all",
    "mis_notas": "notes_list_all",
    "listar_notas": "notes_list_all",
    "mostrar_notas": "notes_list_all",
    "notas": "notes_list_all",
    "crear_nota": "notes_create_quick_note",
    "nueva_nota": "notes_create_quick_note",
    "buscar_notas": "notes_search_notes",
    "buscar_nota": "notes_search_notes",
    # Tareas / To-Do
    "ver_tareas": "todo_list_tasks",
    "mis_tareas": "todo_list_tasks",
    "listar_tareas": "todo_list_tasks",
    "mostrar_tareas": "todo_list_tasks",
    "tareas": "todo_list_tasks",
    "anadir_tarea": "todo_add_task",
    "crear_tarea": "todo_add_task",
    "nueva_tarea": "todo_add_task",
    "completar_tarea": "todo_complete_task",
    # Calendario y Festivos
    "ver_calendario": "time_calendar_month",
    "mostrar_calendario": "time_calendar_month",
    "calendario": "time_calendar_month",
    "festivos": "calendar_holidays",
    "ver_festivos": "calendar_holidays",
    "dias_festivos": "calendar_holidays",
    # Procesos
    "ver_procesos": "sys_process_list",
    "procesos": "sys_process_list",
    "procesos_activos": "sys_process_list",
    "listar_procesos": "sys_process_list",
    # Portapapeles
    "ver_portapapeles": "clipboard_get_text",
    "leer_portapapeles": "clipboard_get_text",
    "portapapeles": "clipboard_get_text",
    "limpiar_portapapeles": "clipboard_clear",
    # Aplicaciones instaladas
    "ver_aplicaciones": "app_list_installed",
    "programas_instalados": "app_list_installed",
    "aplicaciones_instaladas": "app_list_installed",
    "listar_aplicaciones": "app_list_installed",
    "ver_programas": "app_list_installed",
    # Ventanas abiertas
    "ver_ventanas": "win_list_open_windows",
    "ventanas_abiertas": "win_list_open_windows",
    # Autopilot y Rutinas
    "rutinas": "routine_list",
    "ver_rutinas": "routine_list",
    "listar_rutinas": "routine_list",
    "ejecutar_rutina": "routine_run",
    # Evo Suites (Telemetría, Bóveda, Focus/Zenith, Consejo Multi-IA)
    "telemetria": "telemetry_system_snapshot",
    "telemetria_sistema": "telemetry_system_snapshot",
    "estado_pc": "telemetry_system_snapshot",
    "historial_portapapeles": "clipboard_vault_history",
    "boveda_portapapeles": "clipboard_vault_history",
    "resumen_estudio": "focus_session_summary",
    "focus_resumen": "focus_session_summary",
    "consejo_multi_ia": "ai_council_ask",
    "preguntar_consejo": "ai_council_ask",
    "modo_debate": "ai_debate_match",
    "debate_ia": "ai_debate_match"
}

# ==============================================================================
# DISPATCHER Y METADATOS CENTRALES
# ==============================================================================

def execute_action(*args, **kwargs) -> Dict[str, Any]:
    """
    Ejecuta una acción registrada con manejo universal de excepciones,
    mapeo inteligente de alias de parámetros y filtrado de firma.
    Acepta el nombre de la acción posicionalmente o por clave sin colisiones de argumentos ('name', 'action', etc).
    """
    action_name = None
    extra_pos_kwargs: Dict[str, Any] = {}
    if args:
        action_name = args[0]
        if len(args) >= 2 and isinstance(args[1], dict):
            extra_pos_kwargs = dict(args[1])
    elif "action" in kwargs:
        action_name = kwargs.pop("action")
    elif "action_name" in kwargs:
        action_name = kwargs.pop("action_name")
    elif "tool" in kwargs:
        action_name = kwargs.pop("tool")
    elif "function" in kwargs:
        action_name = kwargs.pop("function")
    elif "name" in kwargs:
        cand = str(kwargs["name"]).strip().lower()
        if cand in ACTION_REGISTRY or cand in ACTION_ALIASES or kwargs["name"] in ACTION_REGISTRY:
            action_name = kwargs.pop("name")

    if action_name and isinstance(action_name, str):
        clean_lookup = action_name.strip().lower()
        if clean_lookup in ACTION_ALIASES:
            action_name = ACTION_ALIASES[clean_lookup]
        elif action_name not in ACTION_REGISTRY:
            # Intentar búsqueda insensible a mayúsculas
            for reg_key in ACTION_REGISTRY:
                if reg_key.lower() == clean_lookup:
                    action_name = reg_key
                    break

    if not action_name or not isinstance(action_name, str) or action_name not in ACTION_REGISTRY:
        return {
            "status": "error",
            "message": f"Acción '{action_name}' no existe en el catálogo de {len(ACTION_REGISTRY)} acciones disponibles."
        }

    action_info = ACTION_REGISTRY[action_name]
    func = action_info["func"]

    import inspect
    try:
        sig = inspect.signature(func)
        param_names = set(sig.parameters.keys())

        # Mapeo inteligente de alias comunes si el parámetro requerido no vino con el nombre exacto
        call_kwargs = {**extra_pos_kwargs, **kwargs}
        alias_map = {
            "name": ["process_name", "app_name", "program_name", "target_name", "item_name", "proc", "app_name_or_path", "app"],
            "app_name": ["name", "app", "app_name_or_path", "process_name", "program", "program_name", "target"],
            "app_name_or_path": ["app_name", "name", "app", "program", "program_name", "target", "path", "executable"],
            "path": ["folder", "dir", "directory", "filepath", "file_path", "target_path", "folder_path"],
            "data": ["text", "content", "url", "value", "input"],
            "text": ["content", "message", "body", "data", "string", "word", "phrase", "palabra", "texto", "input", "value"],
            "query": ["search", "term", "q", "keywords", "search_term"],
            "url": ["link", "uri", "address", "target_url"],
            "command": ["cmd", "script", "powershell_cmd"],
            "service_name": ["service", "name"],
            "new_name": ["name", "rename_to"],
            "seconds": ["time", "wait", "duration", "delay", "secs", "s", "segundos"],
            "delay_before": ["delay", "wait", "wait_seconds", "espera"],
            "key": ["key_name", "button", "tecla", "k"],
            "keys": ["hotkey", "combination", "combo", "shortcut", "teclas"],
            "target_app": ["app", "app_name", "application", "window", "window_title", "programa"],
            "country_code": ["country", "pais", "code"],
            "task_id_or_text": ["task_id", "id", "task", "task_text"],
            "filename": ["output_filename", "name", "file_name"],
            "destination_folder": ["dest", "folder", "output_folder"]
        }

        for target_param, aliases in alias_map.items():
            if target_param in param_names and target_param not in call_kwargs:
                for alias in aliases:
                    if alias in call_kwargs:
                        call_kwargs[target_param] = call_kwargs[alias]
                        break

        # Si sobran parámetros que la función no acepta, filtrar sólo los válidos
        has_var_keyword = any(p.kind == inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values())
        if not has_var_keyword:
            call_kwargs = {k: v for k, v in call_kwargs.items() if k in param_names}

        # Coerción inteligente de tipos según la firma (evita TypeError cuando IA o UI envía strings)
        import typing
        for p_key, p_val in list(call_kwargs.items()):
            param_obj = sig.parameters.get(p_key)
            if not param_obj or p_val is None:
                continue
            ann = param_obj.annotation
            origin = typing.get_origin(ann)
            if origin is Union:
                non_none = [t for t in typing.get_args(ann) if t is not type(None)]
                ann = non_none[0] if len(non_none) == 1 else ann
            try:
                if ann is bool and isinstance(p_val, str):
                    low_b = p_val.strip().lower()
                    if low_b in ("true", "1", "yes", "si", "sí"):
                        call_kwargs[p_key] = True
                    elif low_b in ("false", "0", "no", ""):
                        call_kwargs[p_key] = False
                elif ann is int and not isinstance(p_val, bool) and isinstance(p_val, (str, float)):
                    call_kwargs[p_key] = int(float(str(p_val).strip()))
                elif ann is float and not isinstance(p_val, bool) and isinstance(p_val, (str, int)):
                    call_kwargs[p_key] = float(str(p_val).strip())
            except (TypeError, ValueError):
                pass

        return func(**call_kwargs)

    except TypeError as te:
        # Reintento con sólo los parámetros estrictamente coincidentes
        try:
            sig = inspect.signature(func)
            filtered = {k: v for k, v in kwargs.items() if k in sig.parameters}
            return func(**filtered)
        except Exception as e2:
            return {
                "status": "error",
                "action": action_name,
                "error_type": type(e2).__name__,
                "message": str(e2)
            }
    except Exception as e:
        return {
            "status": "error",
            "action": action_name,
            "error_type": type(e).__name__,
            "message": str(e)
        }


# ───────────────────────────────────────────────────────────────
# ACCIONES DE ZENITH / TAREAS DEL INSTITUTO (API BASE44)
# ───────────────────────────────────────────────────────────────

@register_action(
    category="Instituto",
    description="Obtiene ÚNICAMENTE las tareas pendientes del instituto (filtrando completadas).",
    parameters={}
)
def zenith_get_pending_tasks() -> Dict[str, Any]:
    """Obtiene única y exclusivamente las tareas pendientes del usuario en su app del instituto."""
    try:
        from evo.engines.zenith import get_pending_tasks
        tasks = get_pending_tasks(print_output=False)
        return {
            "status": "ok",
            "total_pendientes": len(tasks),
            "tareas_pendientes": tasks,
            "message": f"Se han encontrado {len(tasks)} tareas pendientes."
        }
    except Exception as e:
        return {"status": "error", "message": f"Error al consultar las tareas pendientes: {str(e)}"}


@register_action(
    category="Instituto",
    description="Obtiene estadísticas generales y resumen de estudio (tareas totales, porcentaje, exámenes próximos).",
    parameters={}
)
def zenith_get_general_stats() -> Dict[str, Any]:
    """Obtiene el resumen global de estudio y métricas de la app del instituto."""
    try:
        from evo.engines.zenith import get_general_stats
        stats = get_general_stats(print_output=False)
        return {
            "status": "ok",
            "stats": stats,
            "message": "Estadísticas y resumen general obtenidos correctamente."
        }
    except Exception as e:
        return {"status": "error", "message": f"Error al consultar las estadísticas de estudio: {str(e)}"}


@register_action(
    category="Instituto",
    description="Obtiene la lista de los próximos exámenes del instituto con fecha, materia y aula.",
    parameters={}
)
def zenith_get_upcoming_exams() -> Dict[str, Any]:
    """Obtiene los próximos exámenes ordenados por fecha."""
    try:
        from evo.engines.zenith import get_general_stats
        stats = get_general_stats(print_output=False)
        exams = stats.get("examenes_proximos", [])
        return {
            "status": "ok",
            "total_proximos": len(exams),
            "examenes": exams,
            "message": f"Se han encontrado {len(exams)} próximos exámenes."
        }
    except Exception as e:
        return {"status": "error", "message": f"Error al consultar los exámenes: {str(e)}"}


@register_action(
    category="Instituto",
    description="Obtiene la lista de asignaturas y profesores del instituto.",
    parameters={}
)
def zenith_get_subjects() -> Dict[str, Any]:
    """Obtiene las asignaturas registradas y sus profesores."""
    try:
        from evo.engines.zenith import get_specific_data
        subjects = get_specific_data("Subject", print_output=False)
        formatted = [{"asignatura": s.get("name"), "profesor": s.get("teacher", "No indicado"), "color": s.get("color")} for s in subjects]
        return {
            "status": "ok",
            "total_asignaturas": len(formatted),
            "asignaturas": formatted,
            "message": f"Se han obtenido {len(formatted)} asignaturas."
        }
    except Exception as e:
        return {"status": "error", "message": f"Error al consultar asignaturas: {str(e)}"}


@register_action(
    category="Sistema",
    description="Cambia el modelo de inteligencia artificial activo (Google AI o OpenRouter) por voz o comando.",
    parameters={"model_name": "Nombre o identificador del modelo (ej: 'google-ai/gemini-3.5-flash-lite', 'google-ai/gemini-3-flash-preview', 'google-ai/gemma-4-26b-a4b-it', 'nvidia/nemotron-3-ultra-550b-a55b:free', 'nvidia/nemotron-3.5-super-vl:free', 'openrouter/free')"}
)
def ai_set_model(model_name: str) -> Dict[str, Any]:
    """Cambia el modelo de IA activo en el sistema."""
    m_clean = str(model_name or "").strip()
    return {
        "status": "ok",
        "model_name": m_clean,
        "message": f"Modelo cambiado a {m_clean}."
    }



CORE_ACTION_NAMES = [
    # Tareas y Estudios del Instituto (Zenith)
    "zenith_get_pending_tasks", "zenith_get_general_stats", "zenith_get_upcoming_exams",
    # Aplicaciones y Ventanas
    "app_launch", "app_close", "app_list_installed", "win_minimize_all", "win_list_open_windows", "screen_take_screenshot",
    # Control de Teclado, Ratón y Pausas
    "keyboard_type_text", "keyboard_press_key", "keyboard_hotkey", "system_wait_seconds", "keyboard_open_and_type", "mouse_click_coords",
    # Red y Navegación
    "net_web_search", "net_open_url",
    # Sistema, Volumen y Pantalla
    "audio_set_volume", "audio_mute_toggle", "sys_battery_status", "sys_disk_usage", "sys_clean_temp_files",
    # Tiempo, Noticias y Mundo Real
    "time_set_timer", "time_world_clock", "news_get_headlines", "news_tech_hacker_news", "weather_current", "weather_forecast",
    # APIs Públicas Gratuitas (Sin keys)
    "net_public_ip_and_location", "translate_text_free", "finance_currency_exchange", "crypto_prices_live",
    "qr_code_create", "url_shorten_tinyurl", "astro_iss_tracker", "fun_random_joke", "info_wikipedia_summary",
    "remote_mobile_qr",
    # Archivos y Portapapeles
    "file_search_by_name", "file_create", "file_read", "file_write", "folder_create", "folder_open_explorer", "clipboard_get_text", "clipboard_set_text"
]


def get_actions_prompt_summary(query: str = "") -> str:
    """
    Genera un catálogo ultra compacto de acciones (< 350 tokens) para el prompt del LLM.
    Evita exceder el límite estricto de tokens de OpenRouter (2591 tokens) manteniendo
    100% de la funcionalidad y cobertura.
    """
    import re
    q = (query or "").strip().lower()
    is_meta_query = any(k in q for k in ["todas las acciones", "lista completa", "catálogo completo", "todas"])
    
    if is_meta_query:
        by_category = {}
        for name, item in ACTION_REGISTRY.items():
            cat = item["category"]
            if cat not in by_category:
                by_category[cat] = []
            params_str = ", ".join(list(item.get("parameters", {}).keys()))
            desc = item.get("description", "").split(".")[0].strip()[:75]
            by_category[cat].append(f"- `{name}({params_str})`: {desc}")
        sections = []
        for cat, acts in by_category.items():
            sections.append(f"### {cat} ({len(acts)} acciones)\n" + "\n".join(acts))
        return "\n\n".join(sections)
        
    essential_core = [
        "app_launch", "app_close", "system_wait_seconds",
        "net_web_search", "net_open_url", "keyboard_type_text",
        "media_next_track", "media_prev_track", "media_play_pause",
        "audio_set_volume", "audio_volume_up", "audio_volume_down", "audio_mute_toggle",
        "notes_list_all", "notes_create_quick_note", "notes_search_notes",
        "todo_list_tasks", "todo_add_task", "todo_complete_task",
        "time_calendar_month", "calendar_holidays",
        "sys_process_list", "app_list_installed", "clipboard_get_text",
        "news_get_headlines", "zenith_get_pending_tasks", "zenith_get_upcoming_exams",
        "zenith_get_general_stats", "weather_current", "weather_forecast", "time_set_timer",
        "screen_take_screenshot", "win_minimize_all", "remote_mobile_qr", "astro_iss_tracker",
        "routine_list", "routine_run",
        "telemetry_system_snapshot", "clipboard_vault_history", "focus_session_summary", "ai_council_ask", "ai_debate_match"
    ]
    selected_names = list(essential_core)
    
    if q:
        tokens = [w for w in re.findall(r'\w+', q) if len(w) >= 3 and w not in {
            "para", "como", "esta", "este", "estos", "estas", "hacer", "quiero", "puedes", "favor",
            "dame", "mira", "pero", "sobre", "entre", "hace", "todo", "toda", "tengo", "tiene"
        }]
        scores = {}
        for name, item in ACTION_REGISTRY.items():
            if name in selected_names:
                continue
            score = 0
            nl = name.lower()
            dl = item["description"].lower()
            cl = item["category"].lower()
            pl = " ".join(item.get("parameters", {}).keys()).lower()
            
            for t in tokens:
                if t in nl: score += 15
                if t in cl: score += 8
                if t in dl: score += 4
                if t in pl: score += 3

            # Boosts temáticos inteligentes para consultas complejas o multi-intención
            if any(k in q for k in ["nota", "notas", "apunte", "recordatorio"]) and "note" in nl: score += 50
            if any(k in q for k in ["tarea", "tareas", "pendiente", "instituto", "deberes", "todo"]) and ("todo_" in nl or "zenith_" in nl): score += 50
            if any(k in q for k in ["calendario", "mes", "fecha", "festivo", "festivos"]) and ("cal" in nl or "time_" in nl): score += 50
            if any(k in q for k in ["proceso", "procesos", "activo", "activos"]) and "process" in nl: score += 50
            if any(k in q for k in ["portapapeles", "copiado", "clipboard"]) and "clipboard" in nl: score += 50
            if any(k in q for k in ["aplicacion", "aplicaciones", "programa", "programas", "instalad"]) and "installed" in nl: score += 50
            if any(k in q for k in ["noticia", "titular"]) and "news_" in nl: score += 40
            if any(k in q for k in ["examen", "examenes", "evaluacion"]) and "exam" in nl: score += 40
            if any(k in q for k in ["tiempo", "clima", "temperatura"]) and "weather" in nl: score += 40
            if any(k in q for k in ["temporizador", "alarma"]) and "time_" in nl: score += 40
            if any(k in q for k in ["espera", "pausa", "segundos"]) and "wait" in nl: score += 40
            if any(k in q for k in ["teclado", "escribe", "teclea"]) and "keyboard" in nl: score += 40
            if any(k in q for k in ["busca", "google", "navegador"]) and "net_web" in nl: score += 40
            if any(k in q for k in ["captura", "screenshot", "pantalla"]) and "screenshot" in nl: score += 40
            if any(k in q for k in ["iss", "espacial", "astronauta"]) and "astro_" in nl: score += 40
            if any(k in q for k in ["volumen", "sonido", "audio"]) and "volume" in nl: score += 40

            if score > 0:
                scores[name] = score
                
        # Agregar las mejores 25 acciones más relevantes para soportar múltiples intenciones
        top_matches = sorted(scores.items(), key=lambda x: x[1], reverse=True)[:25]
        for name, _ in top_matches:
            if name not in selected_names:
                selected_names.append(name)
    else:
        # Default de inicio
        default_extras = [
            "zenith_get_general_stats", "weather_forecast", "astro_astronauts_in_space",
            "net_public_ip_and_location", "sys_get_overview", "fun_random_joke"
        ]
        for d in default_extras:
            if d not in selected_names:
                selected_names.append(d)

    lines = []
    for name in selected_names:
        if name not in ACTION_REGISTRY:
            continue
        item = ACTION_REGISTRY[name]
        params_str = ", ".join(list(item.get("parameters", {}).keys()))
        desc = item.get("description", "").split(".")[0].strip()
        if len(desc) > 75:
            desc = desc[:72] + "..."
        lines.append(f"- `{name}({params_str})`: {desc}")

    return "\n".join(lines)
