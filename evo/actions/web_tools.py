"""
Herramientas Web, Scraping, OSINT, Red Avanzada, Utilidades de Windows y APIs Públicas Gratuitas.
Unifica los antiguos módulos `actions_extended`, `actions_extra` y `actions_public`.
"""

import os
import sys
import json
import time
import math
import base64
import uuid
import datetime
import re
import socket
import ssl
import csv
import string
import secrets
import threading
import subprocess
import urllib.request
import urllib.parse
import urllib.error
import webbrowser
import hashlib
from pathlib import Path
from typing import Dict, Any, List, Optional
import xml.etree.ElementTree as ET
import xml.dom.minidom

import psutil
from bs4 import BeautifulSoup
from PIL import Image, ExifTags

from evo import config
from evo.config import HOME_DIR, DESKTOP_DIR, DOWNLOADS_DIR, DOCUMENTS_DIR, SCREENSHOTS_DIR
from evo.actions import core as actions
from evo.actions.core import register_action, resolve_path as _resolve_path


# ==============================================================================
# CATEGORÍA 9: WEB SCRAPING & INTELIGENCIA WEB (12 Acciones)
# ==============================================================================

def _fetch_soup(url: str, timeout: int = 12) -> BeautifulSoup:
    target = url if url.startswith(("http://", "https://")) else f"https://{url}"
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"
    }
    req = urllib.request.Request(target, headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        html = resp.read().decode("utf-8", errors="replace")
    return BeautifulSoup(html, "html.parser")


@actions.register_action(
    category="Web Scraping",
    description="Extrae todos los enlaces (URLs) de una página web, clasificados en internos y externos.",
    parameters={"url": "URL de la página web", "filter_internal": "True para mostrar solo enlaces internos (default False)"}
)
def scrape_extract_links(url: str, filter_internal: bool = False) -> Dict[str, Any]:
    target = url if url.startswith(("http://", "https://")) else f"https://{url}"
    soup = _fetch_soup(target)
    domain = urllib.parse.urlparse(target).netloc
    
    internal_links = []
    external_links = []
    
    for a in soup.find_all("a", href=True):
        href = a["href"].strip()
        full_url = urllib.parse.urljoin(target, href)
        text = a.get_text(strip=True)[:60]
        if not full_url.startswith(("http://", "https://")):
            continue
        item = {"url": full_url, "anchor_text": text}
        if domain in full_url:
            if item not in internal_links:
                internal_links.append(item)
        else:
            if item not in external_links:
                external_links.append(item)
                
    if filter_internal:
        return {"status": "ok", "url": target, "count": len(internal_links), "links": internal_links[:60]}
    return {
        "status": "ok",
        "url": target,
        "total_internos": len(internal_links),
        "total_externos": len(external_links),
        "internos": internal_links[:40],
        "externos": external_links[:40]
    }


@actions.register_action(
    category="Web Scraping",
    description="Extrae tablas HTML completas de una página web y las convierte a formato estructurado JSON/Markdown.",
    parameters={"url": "URL de la página web"}
)
def scrape_extract_tables(url: str) -> Dict[str, Any]:
    soup = _fetch_soup(url)
    tables_found = []
    for idx, table in enumerate(soup.find_all("table"), start=1):
        headers = [th.get_text(strip=True) for th in table.find_all("th")]
        rows = []
        for tr in table.find_all("tr"):
            cells = [td.get_text(strip=True) for td in tr.find_all("td")]
            if cells:
                rows.append(cells)
        if rows:
            tables_found.append({
                "table_index": idx,
                "headers": headers,
                "total_rows": len(rows),
                "rows_preview": rows[:15]
            })
    return {"status": "ok", "url": url, "total_tables": len(tables_found), "tables": tables_found}


@actions.register_action(
    category="Web Scraping",
    description="Extrae todas las imágenes (etiquetas <img>) con sus atributos src, alt y dimensiones de una URL.",
    parameters={"url": "URL de la página"}
)
def scrape_extract_images(url: str) -> Dict[str, Any]:
    target = url if url.startswith(("http://", "https://")) else f"https://{url}"
    soup = _fetch_soup(target)
    images = []
    for img in soup.find_all("img"):
        src = img.get("src") or img.get("data-src")
        if not src:
            continue
        full_src = urllib.parse.urljoin(target, src)
        images.append({
            "src": full_src,
            "alt": img.get("alt", "").strip()[:80],
            "width": img.get("width"),
            "height": img.get("height")
        })
    return {"status": "ok", "url": target, "total_images": len(images), "images": images[:50]}


@actions.register_action(
    category="Web Scraping",
    description="Extrae metadatos SEO, OpenGraph (Facebook/LinkedIn) y Twitter Cards de una página web.",
    parameters={"url": "URL a inspeccionar"}
)
def scrape_meta_tags(url: str) -> Dict[str, Any]:
    soup = _fetch_soup(url)
    title = soup.title.string.strip() if soup.title and soup.title.string else ""
    meta_tags = {}
    og_tags = {}
    twitter_tags = {}
    for meta in soup.find_all("meta"):
        name = meta.get("name") or meta.get("property") or ""
        content = meta.get("content", "")
        if name.startswith("og:"):
            og_tags[name] = content
        elif name.startswith("twitter:"):
            twitter_tags[name] = content
        elif name:
            meta_tags[name] = content
    return {
        "status": "ok",
        "url": url,
        "title": title,
        "description": meta_tags.get("description", og_tags.get("og:description", "")),
        "keywords": meta_tags.get("keywords", ""),
        "open_graph": og_tags,
        "twitter_cards": twitter_tags
    }


@actions.register_action(
    category="Web Scraping",
    description="Inspecciona los encabezados HTTP (Headers), código de estado, cookies y redirecciones de una URL.",
    parameters={"url": "URL a consultar"}
)
def scrape_http_headers(url: str) -> Dict[str, Any]:
    target = url if url.startswith(("http://", "https://")) else f"https://{url}"
    req = urllib.request.Request(
        target,
        headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
    )
    with urllib.request.urlopen(req, timeout=10) as resp:
        headers_dict = dict(resp.headers)
        status_code = resp.status
        final_url = resp.url
    return {
        "status": "ok",
        "target": target,
        "final_url": final_url,
        "status_code": status_code,
        "server": headers_dict.get("Server", "Unknown"),
        "content_type": headers_dict.get("Content-Type", ""),
        "headers": headers_dict
    }


@actions.register_action(
    category="Web Scraping",
    description="Obtiene y parsea el archivo robots.txt y busca sitemap.xml de un dominio.",
    parameters={"url": "Dominio o URL base (ej: 'github.com')"}
)
def scrape_robots_sitemap(url: str) -> Dict[str, Any]:
    target = url if url.startswith(("http://", "https://")) else f"https://{url}"
    parsed = urllib.parse.urlparse(target)
    base = f"{parsed.scheme}://{parsed.netloc}"
    robots_url = f"{base}/robots.txt"
    sitemap_url = f"{base}/sitemap.xml"
    
    robots_content = "No disponible"
    try:
        req = urllib.request.Request(robots_url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=8) as r:
            robots_content = r.read().decode("utf-8", errors="replace")[:2500]
    except Exception:
        pass
        
    sitemap_found = False
    try:
        req = urllib.request.Request(sitemap_url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=8) as r:
            sitemap_found = (r.status == 200)
    except Exception:
        pass

    return {
        "status": "ok",
        "domain": parsed.netloc,
        "robots_url": robots_url,
        "robots_text": robots_content,
        "sitemap_url": sitemap_url,
        "sitemap_exists": sitemap_found
    }


@actions.register_action(
    category="Web Scraping",
    description="Lee y parsea un feed RSS o Atom de noticias/artículos extrayendo títulos, links y fechas.",
    parameters={"url": "URL del feed RSS o Atom"}
)
def scrape_rss_feed(url: str) -> Dict[str, Any]:
    target = url if url.startswith(("http://", "https://")) else f"https://{url}"
    req = urllib.request.Request(target, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=12) as resp:
        xml_data = resp.read()
    root = ET.fromstring(xml_data)
    items = []
    # RSS format
    for item in root.findall(".//item")[:20]:
        title = item.findtext("title", default="Sin título")
        link = item.findtext("link", default="")
        pubdate = item.findtext("pubDate", default="")
        desc = item.findtext("description", default="")[:140]
        items.append({"title": title, "link": link, "date": pubdate, "description": desc})
    # Atom format
    if not items:
        for entry in root.findall(".//{http://www.w3.org/2005/Atom}entry")[:20]:
            title = entry.findtext("{http://www.w3.org/2005/Atom}title", default="")
            link_elem = entry.find("{http://www.w3.org/2005/Atom}link")
            link = link_elem.get("href") if link_elem is not None else ""
            pubdate = entry.findtext("{http://www.w3.org/2005/Atom}updated", default="")
            items.append({"title": title, "link": link, "date": pubdate})
    return {"status": "ok", "url": target, "total_items": len(items), "feed_items": items}


@actions.register_action(
    category="Web Scraping",
    description="Rastrea una página web y extrae todas las direcciones de email encontradas en el código fuente.",
    parameters={"url": "URL a escanear"}
)
def scrape_extract_emails(url: str) -> Dict[str, Any]:
    target = url if url.startswith(("http://", "https://")) else f"https://{url}"
    req = urllib.request.Request(target, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=10) as resp:
        html = resp.read().decode("utf-8", errors="replace")
    pattern = r'[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+'
    found = list(set(re.findall(pattern, html)))
    # Filtrar falsos positivos habituales (archivos .png, .jpg)
    valid_emails = [e for e in found if not e.lower().endswith(('.png', '.jpg', '.jpeg', '.gif', '.svg', '.webp'))]
    return {"status": "ok", "url": target, "count": len(valid_emails), "emails": valid_emails}


@actions.register_action(
    category="Web Scraping",
    description="Descarga todas las imágenes encontradas en una página web a una carpeta local.",
    parameters={"url": "URL de la web", "destination_folder": "Carpeta destino (default Descargas/Scraped_Images)", "max_images": "Máximo de imágenes (default 10)"}
)
def scrape_download_all_images(url: str, destination_folder: Optional[str] = None, max_images: int = 10) -> Dict[str, Any]:
    dest = actions.resolve_path(destination_folder) if destination_folder else DOWNLOADS_DIR / "Scraped_Images"
    dest.mkdir(parents=True, exist_ok=True)
    images_info = scrape_extract_images(url)
    downloaded = []
    for item in images_info.get("images", [])[:int(max_images)]:
        src = item["src"]
        try:
            filename = Path(urllib.parse.urlparse(src).path).name or f"img_{len(downloaded)+1}.jpg"
            if not filename.endswith((".png", ".jpg", ".jpeg", ".webp", ".gif", ".svg")):
                filename += ".jpg"
            out_file = dest / filename
            req = urllib.request.Request(src, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=8) as r, open(out_file, "wb") as f:
                f.write(r.read())
            downloaded.append({"filename": filename, "path": str(out_file), "size_kb": round(out_file.stat().st_size / 1024, 2)})
        except Exception:
            continue
    return {"status": "ok", "destination": str(dest), "total_downloaded": len(downloaded), "images": downloaded}


@actions.register_action(
    category="Web Scraping",
    description="Extrae el texto del cuerpo principal de un artículo o blog limpio de menús, anuncios y cabeceras.",
    parameters={"url": "URL del artículo"}
)
def scrape_clean_article(url: str) -> Dict[str, Any]:
    soup = _fetch_soup(url)
    for tag in soup(["script", "style", "nav", "footer", "header", "aside", "form", "noscript"]):
        tag.decompose()
    title = soup.title.string.strip() if soup.title and soup.title.string else ""
    paragraphs = [p.get_text(strip=True) for p in soup.find_all("p") if len(p.get_text(strip=True)) > 25]
    clean_text = "\n\n".join(paragraphs)
    return {
        "status": "ok",
        "url": url,
        "title": title,
        "paragraph_count": len(paragraphs),
        "text": clean_text[:4000],
        "truncated": len(clean_text) > 4000
    }


@actions.register_action(
    category="Web Scraping",
    description="Comprueba si los enlaces de una página web funcionan o si arrojan error 404 (enlaces rotos).",
    parameters={"url": "URL a auditar", "max_links": "Número de enlaces a verificar (default 15)"}
)
def scrape_check_dead_links(url: str, max_links: int = 15) -> Dict[str, Any]:
    links_data = scrape_extract_links(url, filter_internal=False)
    all_links = (links_data.get("internos", []) + links_data.get("externos", []))[:int(max_links)]
    checked = []
    broken = []
    for item in all_links:
        link = item["url"]
        try:
            req = urllib.request.Request(link, headers={"User-Agent": "Mozilla/5.0"}, method="HEAD")
            with urllib.request.urlopen(req, timeout=5) as r:
                checked.append({"url": link, "status": r.status})
        except urllib.error.HTTPError as e:
            if e.code == 405:
                try:
                    req_get = urllib.request.Request(link, headers={"User-Agent": "Mozilla/5.0"}, method="GET")
                    with urllib.request.urlopen(req_get, timeout=5) as r2:
                        checked.append({"url": link, "status": r2.status})
                    continue
                except Exception:
                    pass
            broken.append({"url": link, "status": e.code, "reason": e.reason})
        except Exception as e:
            broken.append({"url": link, "status": "Error", "reason": str(e)})
    return {
        "status": "ok",
        "url": url,
        "total_checked": len(all_links),
        "broken_count": len(broken),
        "broken_links": broken
    }


@actions.register_action(
    category="Web Scraping",
    description="Ejecuta cualquier selector CSS personalizado (ej: 'div.post-content > p', 'span.price') en una web.",
    parameters={"url": "URL objetivo", "css_selector": "Selector CSS a consultar"}
)
def scrape_custom_selector(url: str, css_selector: str) -> Dict[str, Any]:
    soup = _fetch_soup(url)
    matches = []
    for el in soup.select(css_selector)[:30]:
        matches.append({
            "text": el.get_text(strip=True)[:150],
            "html": str(el)[:250]
        })
    return {"status": "ok", "url": url, "selector": css_selector, "count": len(matches), "elements": matches}


# ==============================================================================
# CATEGORÍA 10: GOOGLE DORKING & RECONOCIMIENTO AVANZADO (8 Acciones)
# ==============================================================================

def _execute_dork(query: str, open_browser: bool = True) -> Dict[str, Any]:
    encoded = urllib.parse.quote(query)
    google_url = f"https://www.google.com/search?q={encoded}"
    if open_browser:
        actions.open_browser_url(google_url)
    return {
        "status": "ok",
        "dork_query": query,
        "google_search_url": google_url,
        "url": google_url,
        "opened_in_browser": open_browser
    }


@actions.register_action(
    category="Google Dorking",
    description="Genera y ejecuta un Google Dork para buscar tipos de archivos específicos (pdf, xlsx, docx, env, log, sql) en un dominio.",
    parameters={"domain": "Dominio objetivo (ej: 'target.com')", "filetype": "Extensión (pdf, xlsx, docx, log, sql, env, conf)", "open_browser": "Abrir en navegador (default True)"}
)
def dork_filetype_search(domain: str, filetype: str, open_browser: bool = True) -> Dict[str, Any]:
    ext = filetype.lstrip(".")
    query = f"site:{domain} filetype:{ext}"
    return _execute_dork(query, open_browser)


@actions.register_action(
    category="Google Dorking",
    description="Dork para encontrar directorios abiertos e indexados sin protección (Directory Listing 'Index of').",
    parameters={"domain": "Dominio objetivo", "open_browser": "Abrir en navegador (default True)"}
)
def dork_directory_listing(domain: str, open_browser: bool = True) -> Dict[str, Any]:
    query = f'site:{domain} intitle:"index of" OR intitle:"index.of"'
    return _execute_dork(query, open_browser)


@actions.register_action(
    category="Google Dorking",
    description="Dork para localizar portales de login, paneles de administración (wp-admin, cpanel, admin dashboard).",
    parameters={"domain": "Dominio objetivo", "open_browser": "Abrir en navegador (default True)"}
)
def dork_login_portals(domain: str, open_browser: bool = True) -> Dict[str, Any]:
    query = f'site:{domain} inurl:admin OR inurl:login OR inurl:dashboard OR inurl:cpanel OR inurl:portal'
    return _execute_dork(query, open_browser)


@actions.register_action(
    category="Google Dorking",
    description="Dork para buscar documentos confidenciales, internos, privados o contratos expuestos.",
    parameters={"domain": "Dominio objetivo", "open_browser": "Abrir en navegador (default True)"}
)
def dork_exposed_documents(domain: str, open_browser: bool = True) -> Dict[str, Any]:
    query = f'site:{domain} (filetype:pdf OR filetype:docx OR filetype:xlsx) ("confidencial" OR "confidential" OR "internal use" OR "privado")'
    return _execute_dork(query, open_browser)


@actions.register_action(
    category="Google Dorking",
    description="Dork para detectar fugas de configuración, repositorios .git expuestos, archivos .env o volcados SQL.",
    parameters={"domain": "Dominio objetivo", "open_browser": "Abrir en navegador (default True)"}
)
def dork_git_env_leaks(domain: str, open_browser: bool = True) -> Dict[str, Any]:
    query = f'site:{domain} inurl:.git OR inurl:.env OR inurl:wp-config.php OR filetype:sql OR filetype:bak OR filetype:conf'
    return _execute_dork(query, open_browser)


@actions.register_action(
    category="Google Dorking",
    description="Dork para descubrir subdominios indexados de una organización excluyendo www.",
    parameters={"domain": "Dominio raíz (ej: 'empresa.com')", "open_browser": "Abrir en navegador (default True)"}
)
def dork_subdomain_discovery(domain: str, open_browser: bool = True) -> Dict[str, Any]:
    query = f'site:*.{domain} -site:www.{domain}'
    return _execute_dork(query, open_browser)


@actions.register_action(
    category="Google Dorking",
    description="Dork para buscar menciones, credenciales o filtraciones en sitios de pastes (Pastebin, JustPaste, GitHub Gist).",
    parameters={"target": "Nombre de empresa, dominio o término objetivo", "open_browser": "Abrir en navegador (default True)"}
)
def dork_pastebin_leaks(target: str, open_browser: bool = True) -> Dict[str, Any]:
    query = f'site:pastebin.com OR site:gist.github.com OR site:justpaste.it "{target}"'
    return _execute_dork(query, open_browser)


@actions.register_action(
    category="Google Dorking",
    description="Construye y ejecuta cualquier consulta Google Dork personalizada.",
    parameters={"query": "Consulta Dork completa (ej: 'intext:password filetype:log')", "search_engine": "google, bing o duckduckgo (default google)", "open_browser": "Abrir en navegador (default True)"}
)
def dork_custom(query: str, search_engine: str = "google", open_browser: bool = True) -> Dict[str, Any]:
    engine = search_engine.lower()
    encoded = urllib.parse.quote(query)
    if engine == "bing":
        url = f"https://www.bing.com/search?q={encoded}"
    elif engine == "duckduckgo":
        url = f"https://duckduckgo.com/?q={encoded}"
    else:
        url = f"https://www.google.com/search?q={encoded}"
    if open_browser:
        actions.open_browser_url(url)
    return {"status": "ok", "query": query, "engine": engine, "search_url": url, "url": url}


# ==============================================================================
# CATEGORÍA 11: OSINT & CIBERINTELIGENCIA (12 Acciones)
# ==============================================================================

@actions.register_action(
    category="OSINT",
    description="Consulta datos WHOIS oficiales de un dominio mediante el protocolo estándar RDAP (Registrador, fechas de creación/expiración, NS).",
    parameters={"domain": "Dominio a consultar (ej: 'google.com')"}
)
def osint_whois_lookup(domain: str) -> Dict[str, Any]:
    clean_domain = domain.strip().lower().replace("https://", "").replace("http://", "").split("/")[0]
    rdap_url = f"https://rdap.org/domain/{clean_domain}"
    try:
        req = urllib.request.Request(rdap_url, headers={"User-Agent": "Mozilla/5.0", "Accept": "application/json"})
        with urllib.request.urlopen(req, timeout=10) as r:
            data = json.loads(r.read().decode())
        events = {e.get("eventAction"): e.get("eventDate") for e in data.get("events", [])}
        nameservers = [ns.get("ldhName") for ns in data.get("nameservers", [])]
        return {
            "status": "ok",
            "domain": clean_domain,
            "handle": data.get("handle"),
            "status_list": data.get("status", []),
            "created_date": events.get("registration"),
            "expiration_date": events.get("expiration"),
            "last_changed": events.get("last changed"),
            "nameservers": nameservers
        }
    except Exception as e:
        return {"status": "error", "message": f"Error en consulta WHOIS/RDAP: {str(e)}"}


@actions.register_action(
    category="OSINT",
    description="Resuelve registros DNS (A, AAAA, MX, TXT, NS, CNAME) de un dominio.",
    parameters={"domain": "Nombre de dominio"}
)
def osint_dns_records(domain: str) -> Dict[str, Any]:
    clean_domain = domain.strip().lower().replace("https://", "").replace("http://", "").split("/")[0]
    import subprocess
    records = {}
    for rtype in ("A", "MX", "NS", "TXT"):
        try:
            ps_cmd = f"Resolve-DnsName -Name '{clean_domain}' -Type {rtype} -ErrorAction SilentlyContinue | Select-Object -ExpandProperty IPAddress,NameExchange,NameHost,Strings"
            proc = subprocess.run(["powershell", "-NoProfile", "-Command", ps_cmd], capture_output=True, text=True, errors="replace", timeout=6)
            lines = [l.strip() for l in proc.stdout.splitlines() if l.strip()]
            if lines:
                records[rtype] = lines
        except Exception:
            pass
    return {"status": "ok", "domain": clean_domain, "dns_records": records}


@actions.register_action(
    category="OSINT",
    description="Descubre todos los subdominios de un dominio consultando los registros de Transparencia de Certificados SSL (crt.sh).",
    parameters={"domain": "Dominio objetivo (ej: 'example.com')"}
)
def osint_subdomain_crtsh(domain: str) -> Dict[str, Any]:
    clean_domain = domain.strip().lower().replace("https://", "").replace("http://", "").split("/")[0]
    url = f"https://crt.sh/?q=%25.{clean_domain}&output=json"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=15) as r:
            entries = json.loads(r.read().decode())
        subdomains = set()
        for e in entries:
            name = e.get("name_value", "")
            for sub in name.split("\n"):
                sub_clean = sub.strip().lower()
                if sub_clean and not sub_clean.startswith("*"):
                    subdomains.add(sub_clean)
        sorted_subs = sorted(list(subdomains))
        return {"status": "ok", "domain": clean_domain, "total_subdomains_found": len(sorted_subs), "subdomains": sorted_subs[:60]}
    except Exception as e:
        return {"status": "error", "message": f"Error consultando crt.sh: {str(e)}"}


@actions.register_action(
    category="OSINT",
    description="Geolocalización profunda de una IP o dominio (País, Ciudad, Coordenadas GPS, ASN, ISP).",
    parameters={"ip_or_domain": "Dirección IP o dominio a geolocalizar"}
)
def osint_ip_geolocation(ip_or_domain: str) -> Dict[str, Any]:
    target = ip_or_domain.strip().lower().replace("https://", "").replace("http://", "").split("/")[0]
    try:
        # Resolver si es dominio
        if not re.match(r'^\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}$', target):
            target = socket.gethostbyname(target)
        url = f"http://ip-api.com/json/{target}"
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=8) as r:
            data = json.loads(r.read().decode())
        return {
            "status": "ok",
            "ip": data.get("query"),
            "pais": data.get("country"),
            "codigo_pais": data.get("countryCode"),
            "region": data.get("regionName"),
            "ciudad": data.get("city"),
            "codigo_postal": data.get("zip"),
            "latitud": data.get("lat"),
            "longitud": data.get("lon"),
            "zona_horaria": data.get("timezone"),
            "isp": data.get("isp"),
            "organizacion": data.get("org"),
            "as_number": data.get("as")
        }
    except Exception as e:
        return {"status": "error", "message": f"Error de geolocalización: {str(e)}"}


@actions.register_action(
    category="OSINT",
    description="Audita los encabezados de seguridad HTTP de un sitio web (HSTS, CSP, X-Frame-Options, CORS, X-XSS).",
    parameters={"url": "URL a evaluar"}
)
def osint_http_security_headers(url: str) -> Dict[str, Any]:
    headers_info = scrape_http_headers(url)
    hdrs = headers_info.get("headers", {})
    lower_hdrs = {k.lower(): v for k, v in hdrs.items()}
    
    security_audit = {
        "Strict-Transport-Security (HSTS)": "Presente" if "strict-transport-security" in lower_hdrs else "Faltante (Inseguro)",
        "Content-Security-Policy (CSP)": "Presente" if "content-security-policy" in lower_hdrs else "Faltante (Vulnerable a XSS)",
        "X-Frame-Options": lower_hdrs.get("x-frame-options", "Faltante (Vulnerable a Clickjacking)"),
        "X-Content-Type-Options": lower_hdrs.get("x-content-type-options", "Faltante (MIME Sniffing)"),
        "Referrer-Policy": lower_hdrs.get("referrer-policy", "No configurado"),
        "Permissions-Policy": "Presente" if "permissions-policy" in lower_hdrs else "Faltante"
    }
    
    score = sum(1 for v in security_audit.values() if "Presente" in v or "DENY" in v or "SAMEORIGIN" in v)
    grade = "A" if score >= 5 else "B" if score >= 3 else "C" if score >= 2 else "F"
    
    return {
        "status": "ok",
        "url": url,
        "security_grade": grade,
        "headers_score": f"{score}/6",
        "audit": security_audit
    }


@actions.register_action(
    category="OSINT",
    description="Inspecciona el certificado SSL/TLS de un dominio (Emisor, Validez, Días para expirar, SANs).",
    parameters={"domain": "Nombre de dominio (ej: 'github.com')", "port": "Puerto SSL (default 443)"}
)
def osint_ssl_cert_inspect(domain: str, port: int = 443) -> Dict[str, Any]:
    clean_domain = domain.strip().lower().replace("https://", "").replace("http://", "").split("/")[0]
    ctx = ssl.create_default_context()
    with socket.create_connection((clean_domain, int(port)), timeout=8) as sock:
        with ctx.wrap_socket(sock, server_hostname=clean_domain) as ssock:
            cert = ssock.getpeercert()
            
    subject = dict(x[0] for x in cert.get("subject", []))
    issuer = dict(x[0] for x in cert.get("issuer", []))
    not_after = cert.get("notAfter", "")
    sans = [alt[1] for alt in cert.get("subjectAltName", []) if alt[0] == "DNS"]
    
    exp_date = datetime.datetime.strptime(not_after, "%b %d %H:%M:%S %Y %Z")
    days_left = (exp_date - datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)).days
    
    return {
        "status": "ok",
        "domain": clean_domain,
        "subject_common_name": subject.get("commonName"),
        "issuer": issuer.get("organizationName", issuer.get("commonName")),
        "valid_until": exp_date.strftime("%Y-%m-%d %H:%M:%S UTC"),
        "dias_restantes": days_left,
        "esta_expirado": days_left < 0,
        "subdominios_san": sans[:20]
    }


@actions.register_action(
    category="OSINT",
    description="Comprueba la presencia o existencia de un nombre de usuario en las principales redes sociales y plataformas.",
    parameters={"username": "Nombre de usuario a buscar"}
)
def osint_username_check(username: str) -> Dict[str, Any]:
    u = username.strip().lstrip("@")
    platforms = {
        "GitHub": f"https://github.com/{u}",
        "Reddit": f"https://www.reddit.com/user/{u}",
        "Telegram": f"https://t.me/{u}",
        "Pinterest": f"https://www.pinterest.com/{u}/",
        "Steam": f"https://steamcommunity.com/id/{u}",
        "GitLab": f"https://gitlab.com/{u}"
    }
    results = {}
    for name, link in platforms.items():
        try:
            req = urllib.request.Request(link, headers={"User-Agent": "Mozilla/5.0"}, method="HEAD")
            with urllib.request.urlopen(req, timeout=4) as resp:
                results[name] = {"found": resp.status == 200, "profile_url": link}
        except urllib.error.HTTPError as e:
            results[name] = {"found": False if e.code in (404, 410) else "Privado/Incierto", "profile_url": link}
        except Exception:
            results[name] = {"found": False, "profile_url": link}
    return {"status": "ok", "username": u, "platforms": results}


@actions.register_action(
    category="OSINT",
    description="Valida el formato de un correo electrónico y verifica si su dominio tiene servidores de correo MX activos.",
    parameters={"email": "Correo electrónico a validar"}
)
def osint_email_domain_validate(email: str) -> Dict[str, Any]:
    e = email.strip()
    is_valid_format = bool(re.match(r'^[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+$', e))
    if not is_valid_format:
        return {"status": "ok", "email": e, "valid_format": False, "message": "Formato inválido"}
    domain = e.split("@")[1]
    has_mx = False
    try:
        import subprocess
        proc = subprocess.run(["powershell", "-NoProfile", "-Command", f"Resolve-DnsName -Name '{domain}' -Type MX -ErrorAction SilentlyContinue"], capture_output=True, text=True, errors="replace", timeout=6)
        has_mx = "NameExchange" in proc.stdout or len(proc.stdout.strip()) > 10
    except Exception:
        has_mx = True
    return {
        "status": "ok",
        "email": e,
        "valid_format": True,
        "domain": domain,
        "mx_records_exist": has_mx
    }


@actions.register_action(
    category="OSINT",
    description="Identifica el posible algoritmo de un hash (MD5, SHA1, SHA256, NTLM, Bcrypt, UUID) basándose en su longitud y juego de caracteres.",
    parameters={"hash_str": "Cadena del hash a identificar"}
)
def osint_hash_identifier(hash_str: str) -> Dict[str, Any]:
    h = hash_str.strip()
    length = len(h)
    is_hex = bool(re.match(r'^[0-9a-fA-F]+$', h))
    candidates = []
    
    if is_hex:
        if length == 32:
            candidates.extend(["MD5", "NTLM", "MD4"])
        elif length == 40:
            candidates.extend(["SHA-1", "RIPEMD-160"])
        elif length == 56:
            candidates.extend(["SHA-224"])
        elif length == 64:
            candidates.extend(["SHA-256", "Keccak-256", "BLAKE2s"])
        elif length == 96:
            candidates.extend(["SHA-384"])
        elif length == 128:
            candidates.extend(["SHA-512", "Whirlpool", "BLAKE2b"])
    elif h.startswith("$2a$") or h.startswith("$2b$") or h.startswith("$2y$"):
        candidates.append("Bcrypt")
    elif h.startswith("$6$"):
        candidates.append("SHA-512 Crypt")
    elif h.startswith("$1$"):
        candidates.append("MD5 Crypt")
    elif length == 36 and re.match(r'^[0-9a-fA-F-]{36}$', h):
        candidates.append("UUID v4")
        
    return {
        "status": "ok",
        "input_hash": h,
        "length": length,
        "is_hexadecimal": is_hex,
        "possible_algorithms": candidates or ["Desconocido / Formato no estándar"]
    }


@actions.register_action(
    category="OSINT",
    description="Desglosa y parsea una cadena User-Agent (Navegador, Sistema Operativo, Motor de Renderizado).",
    parameters={"user_agent_str": "Cadena User-Agent"}
)
def osint_user_agent_parser(user_agent_str: str) -> Dict[str, Any]:
    ua = user_agent_str.strip()
    os_name = "Desconocido"
    if "Windows NT 10.0" in ua: os_name = "Windows 10/11"
    elif "Windows NT 6.3" in ua: os_name = "Windows 8.1"
    elif "Macintosh" in ua or "Mac OS X" in ua: os_name = "macOS"
    elif "Android" in ua: os_name = "Android"
    elif "iPhone" in ua or "iPad" in ua: os_name = "iOS"
    elif "Linux" in ua: os_name = "Linux"
    
    browser = "Desconocido"
    if "Edg/" in ua: browser = "Microsoft Edge"
    elif "Chrome/" in ua: browser = "Google Chrome"
    elif "Firefox/" in ua: browser = "Mozilla Firefox"
    elif "Safari/" in ua and "Chrome" not in ua: browser = "Apple Safari"
    elif "Opera" in ua or "OPR/" in ua: browser = "Opera"
    
    return {
        "status": "ok",
        "user_agent": ua,
        "detected_os": os_name,
        "detected_browser": browser,
        "is_mobile": any(m in ua for m in ("Mobile", "Android", "iPhone"))
    }


@actions.register_action(
    category="OSINT",
    description="Extrae metadatos EXIF ocultos de una fotografía o imagen (Cámara, Fecha/Hora de disparo, ISO, GPS si existe).",
    parameters={"image_path": "Ruta de la imagen a inspeccionar"}
)
def osint_exif_metadata(image_path: str) -> Dict[str, Any]:
    target = actions.resolve_path(image_path)
    if not target.exists() or not target.is_file():
        return {"status": "error", "message": f"Imagen no encontrada: {target}"}
    try:
        img = Image.open(target)
        exif_raw = img._getexif()
        if not exif_raw:
            return {"status": "ok", "message": "La imagen no contiene metadatos EXIF.", "exif_data": {}}
        data = {}
        for tag, val in exif_raw.items():
            tag_name = ExifTags.TAGS.get(tag, str(tag))
            if tag_name not in ("MakerNote", "UserComment"):
                data[tag_name] = str(val)[:120]
        return {"status": "ok", "image": target.name, "total_tags": len(data), "exif_data": data}
    except Exception as e:
        return {"status": "error", "message": f"Error leyendo EXIF: {str(e)}"}


@actions.register_action(
    category="OSINT",
    description="Detecta las tecnologías web (CMS, Servidores, Frameworks, Cloudflare, WordPress) analizando el HTML y las cabeceras.",
    parameters={"url": "URL del sitio web a analizar"}
)
def osint_technology_fingerprint(url: str) -> Dict[str, Any]:
    hdrs_res = scrape_http_headers(url)
    hdrs = {k.lower(): v.lower() for k, v in hdrs_res.get("headers", {}).items()}
    soup = _fetch_soup(url)
    html_str = str(soup).lower()
    
    detected = []
    # Server / CDN
    if "cf-ray" in hdrs or "cloudflare" in hdrs.get("server", ""): detected.append("Cloudflare (CDN / WAF)")
    if "nginx" in hdrs.get("server", ""): detected.append("Nginx Server")
    if "apache" in hdrs.get("server", ""): detected.append("Apache Server")
    # CMS
    if "wp-content" in html_str or "wp-includes" in html_str: detected.append("WordPress CMS")
    if "shopify" in html_str: detected.append("Shopify E-commerce")
    if "drupal" in html_str: detected.append("Drupal CMS")
    # JS Frameworks
    if "react" in html_str or "_next" in html_str: detected.append("React / Next.js")
    if "vue" in html_str or "_nuxt" in html_str: detected.append("Vue.js / Nuxt.js")
    if "bootstrap" in html_str: detected.append("Bootstrap CSS")
    if "tailwind" in html_str: detected.append("Tailwind CSS")
    
    return {
        "status": "ok",
        "url": url,
        "server_header": hdrs.get("server", "No expuesto"),
        "technologies_detected": list(set(detected)) or ["Tecnología genérica / Servidor personalizado"]
    }


# ==============================================================================
# CATEGORÍA 12: HERRAMIENTAS AVANZADAS DE DESARROLLADOR (10 Acciones)
# ==============================================================================

@actions.register_action(
    category="Desarrollador",
    description="Escáner rápido de puertos TCP abiertos en un host o IP local/remota.",
    parameters={"host": "Dirección IP o host (default 127.0.0.1)", "ports": "Puertos separados por coma (default 80,443,8080,22,21,3389,3306,5432)"}
)
def dev_port_scan(host: str = "127.0.0.1", ports: str = "80,443,8080,22,21,3389,3306,5432") -> Dict[str, Any]:
    port_list = [int(p.strip()) for p in ports.split(",") if p.strip().isdigit()]
    open_ports = []
    for port in port_list:
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            s.settimeout(1.2)
            res = s.connect_ex((host, port))
            if res == 0:
                open_ports.append(port)
            s.close()
        except Exception:
            continue
    return {"status": "ok", "host": host, "tested_ports": port_list, "open_ports": open_ports}


@actions.register_action(
    category="Desarrollador",
    description="Consulta el estado de un repositorio Git (rama actual, archivos modificados, pendientes).",
    parameters={"repo_path": "Carpeta del repositorio (opcional, por defecto directorio actual)"}
)
def dev_git_status(repo_path: Optional[str] = None) -> Dict[str, Any]:
    import subprocess
    target = actions.resolve_path(repo_path) if repo_path else Path.cwd()
    try:
        proc = subprocess.run(["git", "status", "--short", "--branch"], cwd=str(target), capture_output=True, text=True, errors="replace", timeout=8)
        if proc.returncode != 0:
            return {"status": "error", "message": f"No es un repositorio git: {proc.stderr.strip()}"}
        return {"status": "ok", "repository": str(target), "status_output": proc.stdout.strip()}
    except Exception as e:
        return {"status": "error", "message": str(e)}


@actions.register_action(
    category="Desarrollador",
    description="Consulta los commits recientes de un repositorio Git con autor, fecha y mensaje.",
    parameters={"repo_path": "Carpeta del repositorio (opcional)", "max_commits": "Número de commits a mostrar (default 10)"}
)
def dev_git_log(repo_path: Optional[str] = None, max_commits: int = 10) -> Dict[str, Any]:
    import subprocess
    target = actions.resolve_path(repo_path) if repo_path else Path.cwd()
    try:
        proc = subprocess.run(
            ["git", "log", f"-n{int(max_commits)}", "--pretty=format:%h|%an|%ar|%s"],
            cwd=str(target), capture_output=True, text=True, errors="replace", timeout=8
        )
        if proc.returncode != 0:
            return {"status": "error", "message": proc.stderr.strip()}
        commits = []
        for line in proc.stdout.splitlines():
            parts = line.split("|", 3)
            if len(parts) == 4:
                commits.append({"hash": parts[0], "author": parts[1], "date": parts[2], "message": parts[3]})
        return {"status": "ok", "commits": commits}
    except Exception as e:
        return {"status": "error", "message": str(e)}


@actions.register_action(
    category="Desarrollador",
    description="Prueba una expresión regular (Regex) contra un texto mostrando coincidencias, grupos y posiciones.",
    parameters={"pattern": "Expresión regular", "text": "Texto a probar"}
)
def dev_regex_test(pattern: str, text: str) -> Dict[str, Any]:
    try:
        regex = re.compile(pattern)
        matches = []
        for m in regex.finditer(text):
            matches.append({
                "match": m.group(0),
                "start": m.start(),
                "end": m.end(),
                "groups": m.groups()
            })
        return {"status": "ok", "pattern": pattern, "total_matches": len(matches), "matches": matches[:30]}
    except Exception as e:
        return {"status": "error", "message": f"Error en la expresión regular: {str(e)}"}


@actions.register_action(
    category="Desarrollador",
    description="Convierte datos JSON o un archivo .json en un archivo estructurado CSV.",
    parameters={"json_path_or_str": "Ruta a archivo .json o texto JSON", "output_csv_path": "Ruta destino del CSV (opcional)"}
)
def dev_json_to_csv(json_path_or_str: str, output_csv_path: Optional[str] = None) -> Dict[str, Any]:
    target = actions.resolve_path(json_path_or_str)
    if target.exists() and target.is_file():
        data = json.loads(target.read_text(encoding="utf-8"))
        out = actions.resolve_path(output_csv_path) if output_csv_path else target.parent / f"{target.stem}.csv"
    else:
        data = json.loads(json_path_or_str)
        out = actions.resolve_path(output_csv_path) if output_csv_path else DOWNLOADS_DIR / "convertido.csv"
        
    if isinstance(data, dict):
        data = [data]
    if not isinstance(data, list) or not data:
        return {"status": "error", "message": "El JSON debe ser una lista de objetos"}
        
    headers = list(data[0].keys())
    with open(out, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=headers, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(data)
    return {"status": "ok", "csv_file": str(out), "total_rows": len(data)}


@actions.register_action(
    category="Desarrollador",
    description="Convierte un archivo CSV a formato estructurado JSON.",
    parameters={"csv_path": "Ruta del archivo CSV", "output_json_path": "Ruta destino del JSON (opcional)"}
)
def dev_csv_to_json(csv_path: str, output_json_path: Optional[str] = None) -> Dict[str, Any]:
    target = actions.resolve_path(csv_path)
    if not target.exists() or not target.is_file():
        return {"status": "error", "message": f"Archivo no encontrado: {target}"}
    out = actions.resolve_path(output_json_path) if output_json_path else target.parent / f"{target.stem}.json"
    rows = []
    with open(target, "r", encoding="utf-8", errors="replace") as f:
        reader = csv.DictReader(f)
        for r in reader:
            rows.append(r)
    out.write_text(json.dumps(rows, indent=2, ensure_ascii=False), encoding="utf-8")
    return {"status": "ok", "json_file": str(out), "total_rows": len(rows)}


@actions.register_action(
    category="Desarrollador",
    description="Convierte texto en Markdown a HTML estilizado con soporte para tablas y bloques de código.",
    parameters={"markdown_text": "Texto en formato Markdown"}
)
def dev_markdown_to_html(markdown_text: str) -> Dict[str, Any]:
    import markdown_it
    md = markdown_it.MarkdownIt()
    html = md.render(markdown_text)
    return {"status": "ok", "html": html}


@actions.register_action(
    category="Desarrollador",
    description="Minifica código JSON, CSS o JavaScript eliminando espacios en blanco innecesarios y saltos de línea.",
    parameters={"code": "Código a minificar", "lang": "json, css o js (default json)"}
)
def dev_minify_code(code: str, lang: str = "json") -> Dict[str, Any]:
    l = lang.lower()
    if l == "json":
        minified = json.dumps(json.loads(code), separators=(',', ':'))
    else:
        # Regex básico para CSS/JS
        minified = re.sub(r'/\*.*?\*/', '', code, flags=re.DOTALL)
        minified = re.sub(r'//.*', '', minified)
        minified = re.sub(r'\s+', ' ', minified).strip()
    return {
        "status": "ok",
        "original_len": len(code),
        "minified_len": len(minified),
        "saved_percent": f"{round((1 - len(minified)/max(1, len(code)))*100, 1)}%",
        "minified_code": minified
    }


@actions.register_action(
    category="Desarrollador",
    description="Genera datos ficticios (Mock data) para pruebas: perfiles de usuario, direcciones, emails o teléfonos.",
    parameters={"data_type": "profile, user, email, o credit_card (default profile)"}
)
def dev_generate_fake_data(data_type: str = "profile") -> Dict[str, Any]:
    import random
    nombres = ["Alejandro", "Carlos", "Lucia", "Elena", "Sofia", "Mateo", "Javier", "Valeria"]
    apellidos = ["Garcia", "Rodriguez", "Fernandez", "Lopez", "Martinez", "Sanchez", "Perez"]
    dominios = ["gmail.com", "outlook.com", "yahoo.com", "empresa.es", "proton.me"]
    calles = ["Gran Via", "Calle Mayor", "Av. Diagonal", "Paseo de la Castellana", "Calle Alcala"]
    
    nom = random.choice(nombres)
    ape = random.choice(apellidos)
    email = f"{nom.lower()}.{ape.lower()}{random.randint(10, 99)}@{random.choice(dominios)}"
    phone = f"+34 6{random.randint(10, 99)} {random.randint(100, 999)} {random.randint(100, 999)}"
    addr = f"{random.choice(calles)}, {random.randint(1, 150)}, 280{random.randint(10, 99)} Madrid"
    
    return {
        "status": "ok",
        "nombre_completo": f"{nom} {ape}",
        "email": email,
        "telefono": phone,
        "direccion": addr,
        "uuid": str(actions.uuid.uuid4())
    }


@actions.register_action(
    category="Desarrollador",
    description="Explica en lenguaje humano y natural la programación de una expresión Cron de 5 campos.",
    parameters={"cron_expression": "Expresión cron (ej: '0 8 * * 1-5' o '*/15 * * * *')"}
)
def dev_cron_explainer(cron_expression: str) -> Dict[str, Any]:
    parts = cron_expression.strip().split()
    if len(parts) != 5:
        return {"status": "error", "message": "La expresión cron debe tener 5 campos: minuto hora día mes día-semana"}
    minute, hour, dom, month, dow = parts
    desc = f"Se ejecuta: Minuto '{minute}', Hora '{hour}', Día del mes '{dom}', Mes '{month}', Día de la semana '{dow}'."
    return {"status": "ok", "cron": cron_expression, "explanation": desc}


# ==============================================================================
# CATEGORÍA 13: EDICIÓN Y PROCESAMIENTO AVANZADO DE IMÁGENES (6 Acciones)
# ==============================================================================

@actions.register_action(
    category="Imágenes",
    description="Redimensiona una imagen a las dimensiones especificadas en píxeles.",
    parameters={"image_path": "Ruta de la imagen", "width": "Ancho en píxeles", "height": "Alto en píxeles", "output_path": "Ruta de salida (opcional)"}
)
def media_image_resize(image_path: str, width: int, height: int, output_path: Optional[str] = None) -> Dict[str, Any]:
    target = actions.resolve_path(image_path)
    if not target.exists() or not target.is_file():
        return {"status": "error", "message": f"Imagen no encontrada: {target}"}
    w_i, h_i = max(1, int(width)), max(1, int(height))
    out = actions.resolve_path(output_path) if output_path else target.parent / f"{target.stem}_{w_i}x{h_i}{target.suffix}"
    with Image.open(target) as img:
        orig_sz = f"{img.width}x{img.height}"
        resized = img.resize((w_i, h_i), Image.Resampling.LANCZOS)
        resized.save(out)
    return {"status": "ok", "original_size": orig_sz, "new_size": f"{w_i}x{h_i}", "saved_path": str(out)}


@actions.register_action(
    category="Imágenes",
    description="Convierte una imagen a otro formato (webp, png, jpg, ico, bmp).",
    parameters={"image_path": "Ruta de la imagen", "output_format": "webp, png, jpg, ico, o bmp", "output_path": "Ruta de salida (opcional)"}
)
def media_image_convert(image_path: str, output_format: str = "webp", output_path: Optional[str] = None) -> Dict[str, Any]:
    target = actions.resolve_path(image_path)
    if not target.exists() or not target.is_file():
        return {"status": "error", "message": f"Imagen no encontrada: {target}"}
    fmt = output_format.lower().lstrip(".")
    out = actions.resolve_path(output_path) if output_path else target.parent / f"{target.stem}.{fmt}"
    with Image.open(target) as img:
        if fmt in ("jpg", "jpeg") and img.mode in ("RGBA", "P"):
            img = img.convert("RGB")
        img.save(out)
    return {"status": "ok", "format": fmt, "saved_path": str(out), "size_kb": round(out.stat().st_size / 1024, 2)}


@actions.register_action(
    category="Imágenes",
    description="Convierte una imagen a escala de grises (blanco y negro).",
    parameters={"image_path": "Ruta de la imagen", "output_path": "Ruta de salida (opcional)"}
)
def media_image_grayscale(image_path: str, output_path: Optional[str] = None) -> Dict[str, Any]:
    target = actions.resolve_path(image_path)
    if not target.exists() or not target.is_file():
        return {"status": "error", "message": f"Imagen no encontrada: {target}"}
    out = actions.resolve_path(output_path) if output_path else target.parent / f"{target.stem}_bn{target.suffix}"
    with Image.open(target) as img:
        img.convert("L").save(out)
    return {"status": "ok", "saved_path": str(out)}


@actions.register_action(
    category="Imágenes",
    description="Rota una imagen los grados especificados (ej: 90, 180, 270 grados).",
    parameters={"image_path": "Ruta de la imagen", "angle": "Ángulo de rotación en grados (default 90)", "output_path": "Ruta de salida (opcional)"}
)
def media_image_rotate(image_path: str, angle: int = 90, output_path: Optional[str] = None) -> Dict[str, Any]:
    target = actions.resolve_path(image_path)
    if not target.exists() or not target.is_file():
        return {"status": "error", "message": f"Imagen no encontrada: {target}"}
    out = actions.resolve_path(output_path) if output_path else target.parent / f"{target.stem}_rot{angle}{target.suffix}"
    with Image.open(target) as img:
        rotated = img.rotate(-int(angle), expand=True)
        rotated.save(out)
    return {"status": "ok", "angle": angle, "saved_path": str(out)}


@actions.register_action(
    category="Imágenes",
    description="Comprime una imagen JPEG o WEBP ajustando la calidad para reducir su peso en disco.",
    parameters={"image_path": "Ruta de la imagen", "quality": "Calidad de compresión 1-100 (default 75)", "output_path": "Ruta de salida (opcional)"}
)
def media_image_compress(image_path: str, quality: int = 75, output_path: Optional[str] = None) -> Dict[str, Any]:
    target = actions.resolve_path(image_path)
    if not target.exists() or not target.is_file():
        return {"status": "error", "message": f"Imagen no encontrada: {target}"}
    out = actions.resolve_path(output_path) if output_path else target.parent / f"{target.stem}_comprimida{target.suffix}"
    orig_size = max(1, target.stat().st_size)
    with Image.open(target) as img:
        if out.suffix.lower() in (".jpg", ".jpeg") and img.mode in ("RGBA", "P"):
            img = img.convert("RGB")
        img.save(out, quality=max(1, min(100, int(quality))), optimize=True)
    new_size = out.stat().st_size
    return {
        "status": "ok",
        "original_kb": round(orig_size / 1024, 2),
        "new_kb": round(new_size / 1024, 2),
        "ahorro": f"{round((1 - new_size/orig_size)*100, 1)}%",
        "saved_path": str(out)
    }


@actions.register_action(
    category="Imágenes",
    description="Extrae la paleta de colores dominantes de una imagen retornando sus códigos HEX y RGB.",
    parameters={"image_path": "Ruta de la imagen", "num_colors": "Cantidad de colores a extraer (default 5)"}
)
def media_generate_color_palette(image_path: str, num_colors: int = 5) -> Dict[str, Any]:
    target = actions.resolve_path(image_path)
    if not target.exists() or not target.is_file():
        return {"status": "error", "message": f"Imagen no encontrada: {target}"}
    img = Image.open(target).convert("RGB")
    img = img.resize((150, 150))
    result = img.quantize(colors=int(num_colors))
    palette = result.getpalette()[:int(num_colors)*3]
    colors = []
    for i in range(0, len(palette), 3):
        r, g, b = palette[i], palette[i+1], palette[i+2]
        hex_code = f"#{r:02X}{g:02X}{b:02X}"
        colors.append({"hex": hex_code, "rgb": f"rgb({r}, {g}, {b})"})
    return {"status": "ok", "image": target.name, "colors": colors}


# ==============================================================================
# CATEGORÍA 14: SISTEMA WINDOWS AVANZADO (6 Acciones)
# ==============================================================================

@actions.register_action(
    category="Sistema Avanzado",
    description="Consulta el estado de ejecución de un servicio de Windows (ej: 'Spooler', 'wuauserv', 'Themes').",
    parameters={"service_name": "Nombre del servicio de Windows"}
)
def sys_service_status(service_name: str) -> Dict[str, Any]:
    import psutil
    try:
        service = psutil.win_service_get(service_name)
        info = service.as_dict()
        return {
            "status": "ok",
            "name": info.get("name"),
            "display_name": info.get("display_name"),
            "service_status": info.get("status"),
            "start_type": info.get("start_type"),
            "description": info.get("description", "")
        }
    except Exception as e:
        return {"status": "error", "message": f"No se encontró el servicio '{service_name}': {str(e)}"}


@actions.register_action(
    category="Sistema Avanzado",
    description="Destruye y tritura de forma segura un archivo confidencial sobrescribiéndolo con bytes aleatorios antes de borrarlo.",
    parameters={"file_path": "Ruta del archivo a destruir", "passes": "Número de pasadas de sobreescritura (default 3)"}
)
def sys_file_secure_shred(file_path: str, passes: int = 3) -> Dict[str, Any]:
    target = actions.resolve_path(file_path)
    if not target.exists() or not target.is_file():
        return {"status": "error", "message": f"Archivo no encontrado: {target}"}
    size = target.stat().st_size
    if size > 0:
        chunk_size = 1024 * 1024
        with open(target, "r+b", buffering=0) as f:
            for _ in range(max(1, int(passes))):
                f.seek(0)
                rem = size
                while rem > 0:
                    blk = min(chunk_size, rem)
                    f.write(os.urandom(blk))
                    rem -= blk
    target.unlink()
    return {"status": "ok", "message": f"Archivo triturado con {passes} pasadas aleatorias y destruido: {target.name}"}


@actions.register_action(
    category="Sistema Avanzado",
    description="Limpia archivos temporales de Windows (%TEMP%) para liberar espacio en disco.",
    parameters={}
)
def sys_temp_cleanup() -> Dict[str, Any]:
    temp_dir = Path(os.environ.get("TEMP", "C:/Windows/Temp"))
    deleted_count = 0
    freed_bytes = 0
    for root, dirs, files in os.walk(temp_dir):
        for f in files:
            fp = Path(root) / f
            try:
                sz = fp.stat().st_size
                fp.unlink()
                deleted_count += 1
                freed_bytes += sz
            except Exception:
                continue
    freed_mb = round(freed_bytes / (1024 * 1024), 2)
    return {"status": "ok", "deleted_files": deleted_count, "freed_mb": freed_mb}


@actions.register_action(
    category="Sistema Avanzado",
    description="Lista los controladores y drivers de dispositivos activos en el sistema mediante driverquery.",
    parameters={"limit": "Número de controladores a mostrar (default 20)"}
)
def sys_installed_drivers(limit: int = 20) -> Dict[str, Any]:
    import subprocess
    try:
        proc = subprocess.run(["driverquery", "/FO", "CSV", "/NH"], capture_output=True, text=True, errors="replace", timeout=12)
        drivers = []
        for line in proc.stdout.splitlines():
            parts = [p.strip().strip('"') for p in line.split('","')]
            if len(parts) >= 3:
                drivers.append({"module_name": parts[0], "display_name": parts[1], "driver_type": parts[2]})
        return {"status": "ok", "total_drivers": len(drivers), "drivers": drivers[:int(limit)]}
    except Exception as e:
        return {"status": "error", "message": str(e)}


@actions.register_action(
    category="Sistema Avanzado",
    description="Lista los adaptadores de red físicos y virtuales instalados, sus direcciones MAC y estados.",
    parameters={}
)
def sys_network_adapters() -> Dict[str, Any]:
    import psutil
    adapters = []
    addrs = psutil.net_if_addrs()
    stats = psutil.net_if_stats()
    for name, addr_list in addrs.items():
        mac = None
        ipv4 = None
        for a in addr_list:
            if a.family == psutil.AF_LINK or getattr(a.family, "name", "") == "AF_LINK":
                mac = a.address
            elif a.family == socket.AF_INET:
                ipv4 = a.address
        st = stats.get(name)
        adapters.append({
            "name": name,
            "is_up": st.isup if st else False,
            "speed_mbps": st.speed if st else 0,
            "mac_address": mac,
            "ipv4": ipv4
        })
    return {"status": "ok", "total_adapters": len(adapters), "adapters": adapters}


@actions.register_action(
    category="Sistema Avanzado",
    description="Vacía y refresca la caché de resolución DNS de Windows (ipconfig /flushdns).",
    parameters={}
)
def sys_dns_flush() -> Dict[str, Any]:
    import subprocess
    proc = subprocess.run(["ipconfig", "/flushdns"], capture_output=True, text=True, errors="replace", timeout=8)
    return {"status": "ok", "output": proc.stdout.strip()}


# ==============================================================================
# CATEGORÍA 15: AUTOMATIZACIÓN Y TAREAS DE WINDOWS (8 Acciones)
# ==============================================================================

@register_action(
    category="Automatización",
    description="Crea una tarea programada en Windows (schtasks) con comando y horario.",
    parameters={
        "task_name": "Nombre identificativo de la tarea programada",
        "command": "Comando o ruta del ejecutable a ejecutar",
        "trigger": "Frecuencia ('DAILY', 'WEEKLY', 'HOURLY', 'ONLOGON', default 'DAILY')",
        "start_time": "Hora de inicio en formato HH:MM (ej '14:30')"
    }
)
def auto_create_scheduled_task(
    task_name: str,
    command: str,
    trigger: str = "DAILY",
    start_time: str = "12:00"
) -> Dict[str, Any]:
    cmd = [
        "schtasks", "/Create",
        "/TN", task_name,
        "/TR", command,
        "/SC", trigger.upper(),
        "/ST", start_time,
        "/F"
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, errors="replace")
    if res.returncode == 0:
        return {"status": "ok", "message": f"Tarea programada '{task_name}' creada correctamente para ejecutarse a las {start_time} ({trigger})."}
    return {"status": "error", "message": res.stderr.strip() or res.stdout.strip()}


@register_action(
    category="Automatización",
    description="Lista tareas programadas registradas en Windows, con filtro opcional.",
    parameters={"prefix": "Prefijo o nombre de filtro opcional (default '')"}
)
def auto_list_scheduled_tasks(prefix: str = "") -> Dict[str, Any]:
    cmd = ["schtasks", "/Query", "/FO", "CSV", "/NH"]
    res = subprocess.run(cmd, capture_output=True, text=True, errors="replace")
    if res.returncode != 0:
        return {"status": "error", "message": res.stderr.strip()}
    
    tasks = []
    for line in res.stdout.strip().splitlines():
        parts = [p.strip('"') for p in line.split('","')]
        if parts and len(parts) >= 2:
            t_name = parts[0]
            if not prefix or prefix.lower() in t_name.lower():
                tasks.append({
                    "name": t_name,
                    "next_run": parts[1] if len(parts) > 1 else "",
                    "status": parts[2] if len(parts) > 2 else ""
                })
    return {"status": "ok", "total_found": len(tasks), "tasks": tasks[:30]}


@register_action(
    category="Automatización",
    description="Elimina una tarea programada existente en Windows.",
    parameters={"task_name": "Nombre de la tarea programada a eliminar"}
)
def auto_delete_scheduled_task(task_name: str) -> Dict[str, Any]:
    cmd = ["schtasks", "/Delete", "/TN", task_name, "/F"]
    res = subprocess.run(cmd, capture_output=True, text=True, errors="replace")
    if res.returncode == 0:
        return {"status": "ok", "message": f"Tarea programada '{task_name}' eliminada correctamente."}
    return {"status": "error", "message": res.stderr.strip() or res.stdout.strip()}


@register_action(
    category="Automatización",
    description="Lista programas configurados para iniciarse automáticamente con Windows (Registro Run).",
    parameters={}
)
def auto_list_startup_programs() -> Dict[str, Any]:
    import winreg
    paths = [
        (winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run", "CurrentUser"),
        (winreg.HKEY_LOCAL_MACHINE, r"Software\Microsoft\Windows\CurrentVersion\Run", "LocalMachine")
    ]
    programs = []
    for hkey, subkey, scope in paths:
        try:
            with winreg.OpenKey(hkey, subkey, 0, winreg.KEY_READ) as key:
                index = 0
                while True:
                    try:
                        name, val, _ = winreg.EnumValue(key, index)
                        programs.append({"name": name, "command": val, "scope": scope})
                        index += 1
                    except OSError:
                        break
        except Exception:
            continue
    return {"status": "ok", "count": len(programs), "startup_programs": programs}


@register_action(
    category="Automatización",
    description="Agrega un programa o ejecutable al inicio de Windows del usuario actual.",
    parameters={"name": "Nombre identificativo de la entrada", "app_path": "Ruta absoluta del ejecutable o script"}
)
def auto_add_startup_program(name: str, app_path: str) -> Dict[str, Any]:
    import winreg
    target = _resolve_path(app_path)
    if not target.exists():
        return {"status": "error", "message": f"El archivo '{app_path}' no existe."}
    
    key_path = r"Software\Microsoft\Windows\CurrentVersion\Run"
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path, 0, winreg.KEY_SET_VALUE) as key:
            winreg.SetValueEx(key, name, 0, winreg.REG_SZ, str(target))
        return {"status": "ok", "message": f"'{name}' agregado al inicio de Windows con la ruta: {target}"}
    except Exception as e:
        return {"status": "error", "message": str(e)}


@register_action(
    category="Automatización",
    description="Elimina un programa del inicio automático de Windows.",
    parameters={"name": "Nombre de la entrada en el inicio"}
)
def auto_remove_startup_program(name: str) -> Dict[str, Any]:
    import winreg
    key_path = r"Software\Microsoft\Windows\CurrentVersion\Run"
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path, 0, winreg.KEY_SET_VALUE) as key:
            winreg.DeleteValue(key, name)
        return {"status": "ok", "message": f"'{name}' eliminado del inicio de Windows."}
    except FileNotFoundError:
        return {"status": "error", "message": f"La clave '{name}' no existe en el inicio de Windows."}
    except Exception as e:
        return {"status": "error", "message": str(e)}


@register_action(
    category="Automatización",
    description="Crea un acceso directo (.lnk) en el Escritorio o carpeta indicada.",
    parameters={"target_path": "Ruta del archivo o carpeta objetivo", "shortcut_name": "Nombre del archivo de acceso directo (sin .lnk opcional)"}
)
def auto_create_desktop_shortcut(target_path: str, shortcut_name: str = "") -> Dict[str, Any]:
    target = _resolve_path(target_path)
    if not target.exists():
        return {"status": "error", "message": f"El objetivo '{target_path}' no existe."}
    
    s_name = shortcut_name.strip() if shortcut_name.strip() else target.stem
    if not s_name.endswith(".lnk"):
        s_name += ".lnk"
    
    lnk_path = DESKTOP_DIR / s_name
    ps_cmd = f"""
    $WshShell = New-Object -comObject WScript.Shell
    $Shortcut = $WshShell.CreateShortcut('{lnk_path}')
    $Shortcut.TargetPath = '{target}'
    $Shortcut.Save()
    """
    res = subprocess.run(["powershell", "-NoProfile", "-Command", ps_cmd], capture_output=True, text=True)
    if res.returncode == 0:
        return {"status": "ok", "message": f"Acceso directo creado en: {lnk_path}", "shortcut_path": str(lnk_path)}
    return {"status": "error", "message": res.stderr.strip()}


@register_action(
    category="Automatización",
    description="Ejecuta un comando en segundo plano tras un retardo en segundos sin congelar la app.",
    parameters={"command": "Comando de shell o ejecutable", "delay_seconds": "Segundos a esperar antes de ejecutar (default 5)"}
)
def auto_run_delayed_command(command: str, delay_seconds: int = 5) -> Dict[str, Any]:
    def _delayed():
        time.sleep(max(1, delay_seconds))
        subprocess.Popen(command, shell=True)
    
    th = threading.Thread(target=_delayed, daemon=True)
    th.start()
    return {"status": "ok", "message": f"Comando '{command}' programado para ejecutarse en {delay_seconds} segundos."}


# ==============================================================================
# CATEGORÍA 16: CONVERSIÓN Y MANIPULACIÓN DE ARCHIVOS (8 Acciones)
# ==============================================================================

@register_action(
    category="Conversión de Archivos",
    description="Convierte texto o un archivo de texto plano a formato PDF usando PowerShell Print/Report.",
    parameters={"text_or_file": "Texto o ruta de archivo .txt a convertir", "output_path": "Ruta destino .pdf (opcional)"}
)
def conv_text_to_pdf(text_or_file: str, output_path: str = "") -> Dict[str, Any]:
    in_p = _resolve_path(text_or_file)
    if in_p.exists() and in_p.is_file():
        content = in_p.read_text(encoding="utf-8", errors="replace")
        default_out = in_p.with_suffix(".pdf")
    else:
        content = text_or_file
        default_out = DOCUMENTS_DIR / f"documento_{int(time.time())}.pdf"
    
    out_p = _resolve_path(output_path) if output_path else default_out
    if not str(out_p).endswith(".pdf"):
        out_p = out_p.with_suffix(".pdf")
    
    # Escribir HTML limpio temporal y convertir o generar PDF simple
    import html
    temp_html = out_p.with_suffix(".temp.html")
    escaped_body = html.escape(content).replace("\n", "<br>")
    html_code = f"""<!DOCTYPE html>
<html><head><meta charset="utf-8"><style>body{{font-family:sans-serif;margin:40px;line-height:1.6;color:#222;}}</style></head>
<body><h2>Evo AI Document</h2><hr><p>{escaped_body}</p></body></html>"""
    temp_html.write_text(html_code, encoding="utf-8")

    # Usar headless Edge/Chrome para generar PDF perfecto de alta fidelidad
    import shutil as _shutil
    browser_bin = _shutil.which("msedge") or _shutil.which("chrome")
    if not browser_bin:
        for cand in (
            r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
            r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
            r"C:\Program Files\Google\Chrome\Application\chrome.exe",
            r"C:\Program Files\BraveSoftware\Brave-Browser\Application\brave.exe",
        ):
            if os.path.exists(cand):
                browser_bin = cand
                break
    if browser_bin:
        edge_cmd = [
            browser_bin, "--headless", "--disable-gpu",
            f"--print-to-pdf={out_p}", temp_html.resolve().as_uri()
        ]
        try:
            subprocess.run(edge_cmd, capture_output=True, timeout=15)
            if temp_html.exists():
                temp_html.unlink()
            if out_p.exists() and out_p.stat().st_size > 0:
                return {"status": "ok", "message": f"PDF generado exitosamente en: {out_p}", "pdf_path": str(out_p)}
        except Exception:
            pass
    
    if temp_html.exists():
        temp_html.unlink()
    return {"status": "error", "message": "No se pudo invocar el motor de PDF (Edge)."}


@register_action(
    category="Conversión de Archivos",
    description="Convierte un archivo CSV a formato JSON.",
    parameters={"csv_path": "Ruta del archivo CSV", "output_path": "Ruta de salida JSON (opcional)"}
)
def conv_csv_to_json(csv_path: str, output_path: str = "") -> Dict[str, Any]:
    import csv
    in_p = _resolve_path(csv_path)
    if not in_p.exists() or not in_p.is_file():
        return {"status": "error", "message": f"El archivo '{csv_path}' no existe."}
    
    out_p = _resolve_path(output_path) if output_path else in_p.with_suffix(".json")
    rows = []
    with in_p.open("r", encoding="utf-8", errors="replace") as f:
        reader = csv.DictReader(f)
        for r in reader:
            rows.append(r)
    
    out_p.write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"status": "ok", "total_records": len(rows), "output_file": str(out_p)}


@register_action(
    category="Conversión de Archivos",
    description="Convierte un archivo JSON a formato CSV.",
    parameters={"json_path": "Ruta del archivo JSON (debe contener una lista de objetos)", "output_path": "Ruta de salida CSV (opcional)"}
)
def conv_json_to_csv(json_path: str, output_path: str = "") -> Dict[str, Any]:
    import csv
    in_p = _resolve_path(json_path)
    if not in_p.exists() or not in_p.is_file():
        return {"status": "error", "message": f"El archivo '{json_path}' no existe."}
    
    try:
        data = json.loads(in_p.read_text(encoding="utf-8"))
    except Exception as e:
        return {"status": "error", "message": f"JSON no válido: {str(e)}"}
    
    if not isinstance(data, list) or len(data) == 0:
        return {"status": "error", "message": "El JSON debe contener una lista no vacía de objetos."}
    
    fieldnames = list(data[0].keys())
    out_p = _resolve_path(output_path) if output_path else in_p.with_suffix(".csv")
    with out_p.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for row in data:
            writer.writerow({k: row.get(k, "") for k in fieldnames})
            
    return {"status": "ok", "rows_written": len(data), "output_file": str(out_p)}


@register_action(
    category="Conversión de Archivos",
    description="Redimensiona una imagen a las dimensiones especificadas en píxeles.",
    parameters={"image_path": "Ruta de la imagen original", "width": "Ancho deseado", "height": "Alto deseado", "output_path": "Ruta destino (opcional)"}
)
def conv_image_resize(image_path: str, width: int, height: int, output_path: str = "") -> Dict[str, Any]:
    in_p = _resolve_path(image_path)
    if not in_p.exists() or not in_p.is_file():
        return {"status": "error", "message": f"Imagen no encontrada: {image_path}"}
    
    out_p = _resolve_path(output_path) if output_path else in_p.parent / f"{in_p.stem}_{width}x{height}{in_p.suffix}"
    with Image.open(in_p) as img:
        resized = img.resize((int(width), int(height)), Image.Resampling.LANCZOS)
        resized.save(out_p)
    return {"status": "ok", "new_dimensions": f"{width}x{height}", "saved_path": str(out_p)}


@register_action(
    category="Conversión de Archivos",
    description="Convierte una imagen a escala de grises (blanco y negro).",
    parameters={"image_path": "Ruta de la imagen original", "output_path": "Ruta destino (opcional)"}
)
def conv_image_to_grayscale(image_path: str, output_path: str = "") -> Dict[str, Any]:
    in_p = _resolve_path(image_path)
    if not in_p.exists() or not in_p.is_file():
        return {"status": "error", "message": f"Imagen no encontrada: {image_path}"}
    
    out_p = _resolve_path(output_path) if output_path else in_p.parent / f"{in_p.stem}_bw{in_p.suffix}"
    with Image.open(in_p) as img:
        bw = img.convert("L")
        bw.save(out_p)
    return {"status": "ok", "message": "Imagen convertida a escala de grises.", "saved_path": str(out_p)}


@register_action(
    category="Conversión de Archivos",
    description="Convierte cualquier imagen (JPG, WEBP, BMP, GIF) a formato PNG estándar.",
    parameters={"image_path": "Ruta de la imagen a convertir", "output_path": "Ruta destino .png (opcional)"}
)
def conv_image_to_png(image_path: str, output_path: str = "") -> Dict[str, Any]:
    in_p = _resolve_path(image_path)
    if not in_p.exists() or not in_p.is_file():
        return {"status": "error", "message": f"Imagen no encontrada: {image_path}"}
    
    out_p = _resolve_path(output_path) if output_path else in_p.with_suffix(".png")
    with Image.open(in_p) as img:
        img.save(out_p, "PNG")
    return {"status": "ok", "message": "Imagen convertida a PNG con éxito.", "saved_path": str(out_p)}


@register_action(
    category="Conversión de Archivos",
    description="Combina múltiples archivos de texto plano en un único archivo.",
    parameters={"file_paths": "Lista de rutas de archivos de texto", "output_path": "Ruta del archivo combinado final"}
)
def conv_merge_text_files(file_paths: List[str], output_path: str) -> Dict[str, Any]:
    paths_list = [s.strip() for s in file_paths.split(",") if s.strip()] if isinstance(file_paths, str) else list(file_paths or [])
    out_p = _resolve_path(output_path)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    merged_lines = 0
    merged_count = 0
    with out_p.open("w", encoding="utf-8") as outfile:
        for f in paths_list:
            fp = _resolve_path(f)
            if fp.exists() and fp.is_file():
                content = fp.read_text(encoding="utf-8", errors="replace")
                outfile.write(f"\n--- INICIO: {fp.name} ---\n")
                outfile.write(content)
                outfile.write(f"\n--- FIN: {fp.name} ---\n\n")
                merged_lines += len(content.splitlines())
                merged_count += 1
    return {"status": "ok", "files_merged": merged_count, "output_file": str(out_p), "approx_lines": merged_lines}


@register_action(
    category="Conversión de Archivos",
    description="Extrae y limpia todo el texto plano de un documento o código HTML.",
    parameters={"html_or_file": "Código HTML o ruta de archivo .html", "output_path": "Ruta de archivo destino (opcional)"}
)
def conv_html_to_plain_text(html_or_file: str, output_path: str = "") -> Dict[str, Any]:
    from bs4 import BeautifulSoup
    p = _resolve_path(html_or_file)
    if p.exists() and p.is_file():
        raw_html = p.read_text(encoding="utf-8", errors="replace")
    else:
        raw_html = html_or_file
    
    soup = BeautifulSoup(raw_html, "html.parser")
    # Limpiar scripts y estilos
    for s in soup(["script", "style", "noscript"]):
        s.extract()
    text = soup.get_text(separator="\n", strip=True)
    
    if output_path:
        out_p = _resolve_path(output_path)
        out_p.write_text(text, encoding="utf-8")
        return {"status": "ok", "saved_to": str(out_p), "text_length": len(text)}
    return {"status": "ok", "clean_text": text[:3000], "total_length": len(text)}


# ==============================================================================
# CATEGORÍA 17: RED Y CONECTIVIDAD AVANZADA (8 Acciones)
# ==============================================================================

@register_action(
    category="Red Avanzada",
    description="Mide la velocidad de descarga en tiempo real descargando un payload seguro (Cloudflare speed CDN).",
    parameters={"test_mb": "Megabytes a descargar para la prueba (default 10, max 25)"}
)
def net_speed_test(test_mb: int = 10) -> Dict[str, Any]:
    mb = min(25, max(1, int(test_mb)))
    url = f"https://speed.cloudflare.com/__down?bytes={mb * 1024 * 1024}"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    
    start = time.perf_counter()
    downloaded = 0
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            while chunk := resp.read(64 * 1024):
                downloaded += len(chunk)
        elapsed = time.perf_counter() - start
        mbps = (downloaded * 8 / (1024 * 1024)) / elapsed if elapsed > 0 else 0
        mb_s = (downloaded / (1024 * 1024)) / elapsed if elapsed > 0 else 0
        return {
            "status": "ok",
            "speed_mbps": round(mbps, 2),
            "speed_mb_per_sec": round(mb_s, 2),
            "megabytes_downloaded": round(downloaded / (1024 * 1024), 2),
            "elapsed_seconds": round(elapsed, 2)
        }
    except Exception as e:
        return {"status": "error", "message": f"Error en test de velocidad: {str(e)}"}


# net_ping_host se define de forma unificada en actions_suite.py

@register_action(
    category="Red Avanzada",
    description="Realiza un Traceroute a un host para ver los saltos de red.",
    parameters={"host": "Dirección IP o dominio a trazar", "max_hops": "Número máximo de saltos (default 12)"}
)
def net_traceroute(host: str, max_hops: int = 12) -> Dict[str, Any]:
    cmd = ["tracert", "-h", str(max_hops), "-d", host]
    res = subprocess.run(cmd, capture_output=True, text=True, errors="replace", timeout=30)
    lines = [line.strip() for line in res.stdout.splitlines() if line.strip() and not line.startswith("Tracing")]
    return {"status": "ok", "host": host, "hops": lines[:max_hops + 2]}


@register_action(
    category="Red Avanzada",
    description="Escanea puertos comunes en un host (HTTP, HTTPS, SSH, FTP, RDP, DNS, etc.).",
    parameters={"host": "Host o IP a escanear", "ports": "Puertos separados por coma (default '80,443,21,22,25,53,3389,8080')"}
)
def net_port_scan(host: str, ports: str = "80,443,21,22,25,53,3389,8080") -> Dict[str, Any]:
    port_list = [int(p.strip()) for p in ports.split(",") if p.strip().isdigit()]
    results = []
    
    for port in port_list[:25]:
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        s.settimeout(0.8)
        code = s.connect_ex((host, port))
        is_open = (code == 0)
        s.close()
        results.append({"port": port, "state": "OPEN" if is_open else "CLOSED"})
        
    open_ports = [r["port"] for r in results if r["state"] == "OPEN"]
    return {"status": "ok", "host": host, "open_ports": open_ports, "all_results": results}


@register_action(
    category="Red Avanzada",
    description="Obtiene la dirección IP pública y proveedor/ubicación del usuario vía ipify/ip-api.",
    parameters={}
)
def net_my_public_ip() -> Dict[str, Any]:
    try:
        req = urllib.request.Request("http://ip-api.com/json", headers={"User-Agent": "AI-Assistant"})
        with urllib.request.urlopen(req, timeout=6) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            return {
                "status": "ok",
                "ip": data.get("query"),
                "country": data.get("country"),
                "city": data.get("city"),
                "isp": data.get("isp"),
                "org": data.get("org")
            }
    except Exception:
        # Fallback a ipify
        try:
            req = urllib.request.Request("https://api.ipify.org?format=json")
            with urllib.request.urlopen(req, timeout=5) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                return {"status": "ok", "ip": data.get("ip")}
        except Exception as e:
            return {"status": "error", "message": f"No se pudo consultar IP pública: {str(e)}"}


@register_action(
    category="Red Avanzada",
    description="Devuelve información detallada de adaptadores de red locales, IPs IPv4/IPv6 y puertas de enlace.",
    parameters={}
)
def net_local_ip_info() -> Dict[str, Any]:
    nics = psutil.net_if_addrs()
    gateways = psutil.net_if_stats()
    results = {}
    
    for name, addrs in nics.items():
        is_up = gateways.get(name).isup if name in gateways else False
        ip_list = []
        for a in addrs:
            if a.family == socket.AF_INET:
                ip_list.append({"type": "IPv4", "address": a.address, "netmask": a.netmask})
            elif a.family == socket.AF_INET6:
                ip_list.append({"type": "IPv6", "address": a.address})
        if ip_list:
            results[name] = {"up": is_up, "addresses": ip_list}
            
    return {"status": "ok", "interfaces": results}


@register_action(
    category="Red Avanzada",
    description="Comprueba el estado HTTP (código 200, 404, 500, etc.) y tiempo de respuesta de una o más URLs.",
    parameters={"urls": "Lista de URLs a verificar"}
)
def net_check_website_status(urls: List[str]) -> Dict[str, Any]:
    url_list = [s.strip() for s in urls.split(",") if s.strip()] if isinstance(urls, str) else list(urls or [])
    results = []
    for u in url_list[:10]:
        target = u if u.startswith(("http://", "https://")) else f"https://{u}"
        start = time.perf_counter()
        try:
            req = urllib.request.Request(target, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=8) as resp:
                elapsed = round((time.perf_counter() - start) * 1000, 1)
                results.append({"url": target, "status_code": resp.status, "response_time_ms": elapsed, "online": True})
        except urllib.error.HTTPError as he:
            elapsed = round((time.perf_counter() - start) * 1000, 1)
            results.append({"url": target, "status_code": he.code, "response_time_ms": elapsed, "online": False, "error": he.reason})
        except Exception as e:
            results.append({"url": target, "status_code": 0, "online": False, "error": str(e)})
            
    return {"status": "ok", "checked_count": len(results), "results": results}


# net_download_file se define de forma unificada en actions.py


# ==============================================================================
# CATEGORÍA 18: GESTIÓN DE VENTANAS Y ESCRITORIO (6 Acciones)
# ==============================================================================

@register_action(
    category="Gestión de Ventanas",
    description="Lista todas las ventanas visibles actualmente abiertas en el escritorio de Windows.",
    parameters={}
)
def win_list_open_windows() -> Dict[str, Any]:
    from evo.actions.input import run_on_user_desktop
    import win32gui
    import win32process

    def _list_impl():
        windows = []
        def enum_cb(hwnd, _):
            if win32gui.IsWindowVisible(hwnd):
                title = win32gui.GetWindowText(hwnd).strip()
                if title:
                    _, pid = win32process.GetWindowThreadProcessId(hwnd)
                    windows.append({"hwnd": hwnd, "title": title, "pid": pid})
            return True
        win32gui.EnumWindows(enum_cb, None)
        return windows

    try:
        windows = run_on_user_desktop(_list_impl)
    except Exception:
        windows = []
    return {"status": "ok", "total_windows": len(windows), "windows": windows}


@register_action(
    category="Gestión de Ventanas",
    description="Trae al frente (foco) una ventana por coincidencia parcial de su título.",
    parameters={"title_query": "Texto o parte del título de la ventana a enfocar"}
)
def win_focus_window(title_query: str) -> Dict[str, Any]:
    from evo.actions.input import activate_and_focus_window
    matched = activate_and_focus_window(str(title_query).strip())
    if matched:
        return {"status": "ok", "message": f"Ventana '{matched}' enfocada en primer plano."}
    return {"status": "error", "message": f"No se encontró ninguna ventana abierta que coincida con '{title_query}'"}


@register_action(
    category="Gestión de Ventanas",
    description="Minimiza todas las ventanas abiertas en el escritorio (Mostrar Escritorio).",
    parameters={}
)
def win_minimize_all() -> Dict[str, Any]:
    from evo.actions.core import app_minimize_all
    return app_minimize_all()


@register_action(
    category="Gestión de Ventanas",
    description="Cierra una ventana de forma limpia enviando el mensaje WM_CLOSE por coincidencia de título.",
    parameters={"title_query": "Texto que debe contener el título de la ventana"}
)
def win_close_window(title_query: str) -> Dict[str, Any]:
    from evo.actions.input import run_on_user_desktop
    import win32gui
    import win32con

    q = str(title_query or "").strip().lower()
    if len(q) < 2:
        return {"status": "error", "message": "Debes especificar al menos 2 caracteres del título de la ventana a cerrar."}

    def _close_impl():
        closed = []
        def enum_cb(hwnd, _):
            if win32gui.IsWindowVisible(hwnd):
                t = win32gui.GetWindowText(hwnd).strip()
                if q in t.lower():
                    win32gui.PostMessage(hwnd, win32con.WM_CLOSE, 0, 0)
                    closed.append(t)
            return True
        win32gui.EnumWindows(enum_cb, None)
        return closed

    try:
        closed_titles = run_on_user_desktop(_close_impl)
    except Exception:
        closed_titles = []

    if closed_titles:
        return {"status": "ok", "message": f"Cerrada(s) {len(closed_titles)} ventana(s): {', '.join(closed_titles)}"}
    return {"status": "error", "message": f"No se encontró ninguna ventana activa con '{title_query}'"}


@register_action(
    category="Gestión de Ventanas",
    description="Obtiene información y título de la ventana que tiene el foco activo actualmente.",
    parameters={}
)
def win_get_active_window() -> Dict[str, Any]:
    from evo.actions.input import run_on_user_desktop
    import win32gui
    import win32process
    import psutil

    def _active_impl():
        hwnd = win32gui.GetForegroundWindow()
        if not hwnd:
            return None
        title = win32gui.GetWindowText(hwnd)
        _, pid = win32process.GetWindowThreadProcessId(hwnd)
        proc_name = "Desconocido"
        try:
            proc_name = psutil.Process(pid).name()
        except Exception:
            pass
        rect = win32gui.GetWindowRect(hwnd)
        return {
            "status": "ok",
            "hwnd": hwnd,
            "title": title,
            "pid": pid,
            "process_name": proc_name,
            "position": {"left": rect[0], "top": rect[1], "right": rect[2], "bottom": rect[3]}
        }

    try:
        res = run_on_user_desktop(_active_impl)
        if res:
            return res
    except Exception:
        pass
    return {"status": "error", "message": "No hay ventana activa en primer plano."}


@register_action(
    category="Gestión de Ventanas",
    description="Modifica el título visible de una ventana activa.",
    parameters={"old_title_query": "Texto de la ventana a buscar", "new_title": "Nuevo título a asignar"}
)
def win_set_window_title(old_title_query: str, new_title: str) -> Dict[str, Any]:
    from evo.actions.input import run_on_user_desktop
    import win32gui

    q = str(old_title_query or "").strip().lower()
    if len(q) < 2:
        return {"status": "error", "message": "Debes especificar parte del título actual de la ventana."}

    def _set_impl():
        found = None
        def enum_cb(hwnd, _):
            nonlocal found
            if win32gui.IsWindowVisible(hwnd):
                t = win32gui.GetWindowText(hwnd).strip()
                if q in t.lower():
                    found = hwnd
                    return False
            return True
        try:
            win32gui.EnumWindows(enum_cb, None)
        except Exception:
            pass
        if found:
            win32gui.SetWindowText(found, new_title)
            return True
        return False

    try:
        ok = run_on_user_desktop(_set_impl)
        if ok:
            return {"status": "ok", "message": f"Título actualizado a: '{new_title}'"}
    except Exception:
        pass
    return {"status": "error", "message": f"Ventana '{old_title_query}' no encontrada."}


# ==============================================================================
# CATEGORÍA 19: SEGURIDAD, CRIPTOGRAFÍA Y HASHES (7 Acciones)
# ==============================================================================

@register_action(
    category="Seguridad y Cripto",
    description="Genera una contraseña criptográficamente segura con longitud y caracteres configurables.",
    parameters={"length": "Longitud de la contraseña (default 16)", "include_symbols": "True para incluir símbolos (!@#$%^&*), default True"}
)
def sec_generate_password(length: int = 16, include_symbols: bool = True) -> Dict[str, Any]:
    chars = string.ascii_letters + string.digits
    if include_symbols:
        chars += "!@#$%^&*()-_=+[]{}<>?"
        
    pwd = "".join(secrets.choice(chars) for _ in range(max(8, length)))
    return {"status": "ok", "password": pwd, "length": len(pwd)}


@register_action(
    category="Seguridad y Cripto",
    description="Calcula los hashes criptográficos (MD5, SHA1, SHA256) de un archivo.",
    parameters={"file_path": "Ruta del archivo a verificar", "algorithm": "'sha256', 'md5' o 'sha1' (default 'sha256')"}
)
def sec_hash_file(file_path: str, algorithm: str = "sha256") -> Dict[str, Any]:
    import hashlib
    p = _resolve_path(file_path)
    if not p.exists() or not p.is_file():
        return {"status": "error", "message": f"El archivo '{file_path}' no existe."}
    
    h = getattr(hashlib, algorithm.lower(), hashlib.sha256)()
    with p.open("rb") as f:
        while chunk := f.read(65536):
            h.update(chunk)
            
    return {"status": "ok", "file": str(p), "algorithm": algorithm.upper(), "hash": h.hexdigest()}


@register_action(
    category="Seguridad y Cripto",
    description="Calcula el hash de una cadena de texto (MD5, SHA256, SHA512).",
    parameters={"text": "Texto a hashear", "algorithm": "'sha256', 'md5', 'sha512' (default 'sha256')"}
)
def sec_hash_text(text: str, algorithm: str = "sha256") -> Dict[str, Any]:
    import hashlib
    h_func = getattr(hashlib, algorithm.lower(), hashlib.sha256)
    hashed = h_func(text.encode("utf-8")).hexdigest()
    return {"status": "ok", "algorithm": algorithm.upper(), "hash": hashed}


@register_action(
    category="Seguridad y Cripto",
    description="Codifica un texto a Base64.",
    parameters={"text": "Texto a codificar"}
)
def sec_base64_encode(text: str) -> Dict[str, Any]:
    encoded = base64.b64encode(text.encode("utf-8")).decode("utf-8")
    return {"status": "ok", "encoded_base64": encoded}


@register_action(
    category="Seguridad y Cripto",
    description="Decodifica una cadena Base64 a texto UTF-8 legible.",
    parameters={"encoded_text": "Cadena Base64 a decodificar"}
)
def sec_base64_decode(encoded_text: str) -> Dict[str, Any]:
    try:
        decoded = base64.b64decode(encoded_text.strip().encode("utf-8")).decode("utf-8", errors="replace")
        return {"status": "ok", "decoded_text": decoded}
    except Exception as e:
        return {"status": "error", "message": f"Error al decodificar Base64: {str(e)}"}


@register_action(
    category="Seguridad y Cripto",
    description="Analiza la fortaleza de una contraseña calculando entropía y comprobando debilidades comunes.",
    parameters={"password": "Contraseña a analizar"}
)
def sec_check_password_strength(password: str) -> Dict[str, Any]:
    length = len(password)
    has_lower = bool(re.search(r"[a-z]", password))
    has_upper = bool(re.search(r"[A-Z]", password))
    has_digits = bool(re.search(r"\d", password))
    has_special = bool(re.search(r"[^A-Za-z0-9]", password))
    
    score = 0
    if length >= 8: score += 1
    if length >= 12: score += 1
    if length >= 16: score += 1
    if has_lower and has_upper: score += 1
    if has_digits: score += 1
    if has_special: score += 1
    
    levels = ["Muy débil", "Débil", "Aceptable", "Buena", "Fuerte", "Muy fuerte", "Excelente"]
    level = levels[min(score, len(levels) - 1)]
    
    return {
        "status": "ok",
        "length": length,
        "score_out_of_6": score,
        "strength_level": level,
        "has_lowercase": has_lower,
        "has_uppercase": has_upper,
        "has_digits": has_digits,
        "has_special_chars": has_special
    }


@register_action(
    category="Seguridad y Cripto",
    description="Genera un identificador universal único (UUID) v4.",
    parameters={"count": "Cantidad de UUIDs a generar (default 1)"}
)
def sec_generate_uuid(count: int = 1) -> Dict[str, Any]:
    n = max(1, min(20, int(count)))
    uuids = [str(uuid.uuid4()) for _ in range(n)]
    return {"status": "ok", "uuids": uuids if n > 1 else uuids[0]}


# ==============================================================================
# CATEGORÍA 20: PROCESAMIENTO AVANZADO DE TEXTO (8 Acciones)
# ==============================================================================

@register_action(
    category="Procesamiento de Texto",
    description="Cuenta detalladamente palabras, líneas, caracteres, párrafos y tiempo estimado de lectura en un archivo o texto.",
    parameters={"file_or_text": "Ruta de archivo o texto directo a analizar"}
)
def text_word_count(file_or_text: str) -> Dict[str, Any]:
    p = _resolve_path(file_or_text)
    if p.exists() and p.is_file():
        content = p.read_text(encoding="utf-8", errors="replace")
    else:
        content = file_or_text
        
    lines = content.splitlines()
    words = content.split()
    chars_with_spaces = len(content)
    chars_without_spaces = len(re.sub(r"\s+", "", content))
    paragraphs = [p for p in content.split("\n\n") if p.strip()]
    reading_time_min = round(len(words) / 200, 1) # promedio 200 ppm
    
    return {
        "status": "ok",
        "words": len(words),
        "lines": len(lines),
        "characters_total": chars_with_spaces,
        "characters_no_spaces": chars_without_spaces,
        "paragraphs": len(paragraphs),
        "estimated_reading_time_minutes": reading_time_min
    }


@register_action(
    category="Procesamiento de Texto",
    description="Busca y reemplaza una cadena o expresión en un archivo de texto con guardado seguro.",
    parameters={"file_path": "Ruta del archivo", "search": "Texto o cadena a buscar", "replace": "Texto de reemplazo"}
)
def text_find_replace_in_file(file_path: str, search: str, replace: str) -> Dict[str, Any]:
    p = _resolve_path(file_path)
    if not p.exists() or not p.is_file():
        return {"status": "error", "message": f"El archivo '{file_path}' no existe."}
        
    content = p.read_text(encoding="utf-8", errors="replace")
    occurrences = content.count(search)
    if occurrences == 0:
        return {"status": "ok", "message": f"No se encontraron coincidencias para '{search}'. Archivo no modificado.", "replacements": 0}
        
    new_content = content.replace(search, replace)
    p.write_text(new_content, encoding="utf-8")
    return {"status": "ok", "message": f"Reemplazadas {occurrences} coincidencias en '{p.name}'.", "replacements": occurrences}


@register_action(
    category="Procesamiento de Texto",
    description="Ordena las líneas de un archivo de texto o cadena alfabéticamente.",
    parameters={"file_or_text": "Ruta de archivo o texto", "descending": "True para orden descendente (Z-A), default False"}
)
def text_sort_lines(file_or_text: str, descending: bool = False) -> Dict[str, Any]:
    p = _resolve_path(file_or_text)
    is_file = p.exists() and p.is_file()
    content = p.read_text(encoding="utf-8", errors="replace") if is_file else file_or_text
    
    lines = [l for l in content.splitlines() if l.strip()]
    lines.sort(reverse=descending)
    res = "\n".join(lines)
    
    if is_file:
        p.write_text(res, encoding="utf-8")
        return {"status": "ok", "message": f"Líneas ordenadas en archivo '{p.name}'.", "lines_count": len(lines)}
    return {"status": "ok", "sorted_text": res, "lines_count": len(lines)}


@register_action(
    category="Procesamiento de Texto",
    description="Elimina líneas duplicadas de un archivo de texto manteniendo el orden original.",
    parameters={"file_or_text": "Ruta de archivo o texto"}
)
def text_remove_duplicates(file_or_text: str) -> Dict[str, Any]:
    p = _resolve_path(file_or_text)
    is_file = p.exists() and p.is_file()
    content = p.read_text(encoding="utf-8", errors="replace") if is_file else file_or_text
    
    seen = set()
    unique_lines = []
    for l in content.splitlines():
        if l not in seen:
            seen.add(l)
            unique_lines.append(l)
            
    res = "\n".join(unique_lines)
    diff = len(content.splitlines()) - len(unique_lines)
    
    if is_file:
        p.write_text(res, encoding="utf-8")
        return {"status": "ok", "message": f"Eliminadas {diff} líneas duplicadas de '{p.name}'.", "unique_lines": len(unique_lines)}
    return {"status": "ok", "unique_text": res, "duplicates_removed": diff}


@register_action(
    category="Procesamiento de Texto",
    description="Extrae todas las direcciones de correo electrónico encontradas en un archivo o texto.",
    parameters={"file_or_text": "Ruta del archivo o texto a escanear"}
)
def text_extract_emails(file_or_text: str) -> Dict[str, Any]:
    p = _resolve_path(file_or_text)
    content = p.read_text(encoding="utf-8", errors="replace") if (p.exists() and p.is_file()) else file_or_text
    emails = list(set(re.findall(r"[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+", content)))
    return {"status": "ok", "count": len(emails), "emails": emails}


@register_action(
    category="Procesamiento de Texto",
    description="Extrae todas las URLs y enlaces web (http, https) encontrados en un archivo o texto.",
    parameters={"file_or_text": "Ruta del archivo o texto a escanear"}
)
def text_extract_urls(file_or_text: str) -> Dict[str, Any]:
    p = _resolve_path(file_or_text)
    content = p.read_text(encoding="utf-8", errors="replace") if (p.exists() and p.is_file()) else file_or_text
    urls = list(set(re.findall(r"https?://[^\s<>\"']+", content)))
    return {"status": "ok", "count": len(urls), "urls": urls}


@register_action(
    category="Procesamiento de Texto",
    description="Genera texto de relleno Lorem Ipsum configurable por párrafos.",
    parameters={"paragraphs": "Número de párrafos a generar (default 3)"}
)
def text_lorem_ipsum(paragraphs: int = 3) -> Dict[str, Any]:
    sample = (
        "Lorem ipsum dolor sit amet, consectetur adipiscing elit. Sed do eiusmod tempor incididunt ut labore et dolore magna aliqua. "
        "Ut enim ad minim veniam, quis nostrud exercitation ullamco laboris nisi ut aliquip ex ea commodo consequat. "
        "Duis aute irure dolor in reprehenderit in voluptate velit esse cillum dolore eu fugiat nulla pariatur. "
        "Excepteur sint occaecat cupidatat non proident, sunt in culpa qui officia deserunt mollit anim id est laborum."
    )
    paras = [f"Párrafo {i+1}: {sample}" for i in range(max(1, min(10, int(paragraphs))))]
    return {"status": "ok", "paragraphs_count": len(paras), "text": "\n\n".join(paras)}


@register_action(
    category="Procesamiento de Texto",
    description="Compara dos archivos de texto y muestra las líneas agregadas, eliminadas o modificadas (Diff).",
    parameters={"file1_path": "Ruta del primer archivo", "file2_path": "Ruta del segundo archivo"}
)
def text_compare_files(file1_path: str, file2_path: str) -> Dict[str, Any]:
    import difflib
    p1 = _resolve_path(file1_path)
    p2 = _resolve_path(file2_path)
    if not p1.exists() or not p2.exists():
        return {"status": "error", "message": "Uno o ambos archivos no existen."}
        
    lines1 = p1.read_text(encoding="utf-8", errors="replace").splitlines()
    lines2 = p2.read_text(encoding="utf-8", errors="replace").splitlines()
    
    diff = list(difflib.unified_diff(lines1, lines2, fromfile=p1.name, tofile=p2.name, lineterm=""))
    return {"status": "ok", "identical": len(diff) == 0, "diff_lines": diff[:50]}


# ==============================================================================
# CATEGORÍA 21: MATEMÁTICAS, ESTADÍSTICAS Y CONVERSIÓN (6 Acciones)
# ==============================================================================

@register_action(
    category="Matemáticas",
    description="Evalúa de forma segura una expresión matemática compleja (sqrt, sin, cos, pow, log, etc.).",
    parameters={"expression": "Expresión matemática a evaluar (ej: 'sqrt(144) + 2^4 * sin(pi/2)')"}
)
def math_evaluate_expression(expression: str) -> Dict[str, Any]:
    safe_dict = {
        "sqrt": math.sqrt, "sin": math.sin, "cos": math.cos, "tan": math.tan,
        "pi": math.pi, "e": math.e, "log": math.log, "log10": math.log10,
        "pow": pow, "abs": abs, "round": round, "ceil": math.ceil, "floor": math.floor
    }
    clean_expr = expression.replace("^", "**")
    # Validación segura: solo caracteres matemáticos
    if not re.match(r"^[0-9a-zA-Z_\s\+\-\*\/\(\)\.\,]+$", clean_expr):
        return {"status": "error", "message": "Expresión inválida por caracteres no permitidos."}
        
    try:
        val = eval(clean_expr, {"__builtins__": None}, safe_dict)
        return {"status": "ok", "expression": expression, "result": val}
    except Exception as e:
        return {"status": "error", "message": f"Error evaluando expresión: {str(e)}"}


# math_unit_convert se define de forma unificada en actions_suite.py

@register_action(
    category="Matemáticas",
    description="Calcula estadísticas básicas (media, mediana, desviación estándar, mínimo, máximo, suma) de una lista de números.",
    parameters={"numbers": "Lista de números a analizar"}
)
def math_statistics(numbers: List[float]) -> Dict[str, Any]:
    import statistics
    if isinstance(numbers, str):
        raw_nums = [s.strip() for s in re.split(r'[,\s]+', numbers) if s.strip()]
    else:
        raw_nums = list(numbers or [])
    if not raw_nums:
        return {"status": "error", "message": "La lista de números no puede estar vacía."}
    
    nums = [float(n) for n in raw_nums]
    return {
        "status": "ok",
        "count": len(nums),
        "mean": round(statistics.mean(nums), 4),
        "median": round(statistics.median(nums), 4),
        "stdev": round(statistics.stdev(nums), 4) if len(nums) > 1 else 0.0,
        "min": min(nums),
        "max": max(nums),
        "sum": sum(nums)
    }


@register_action(
    category="Matemáticas",
    description="Convierte un número entre distintas bases numéricas (decimal, binario, octal, hexadecimal).",
    parameters={"number": "Cadena que representa el número", "from_base": "Base origen (2, 8, 10, 16)", "to_base": "Base destino (2, 8, 10, 16)"}
)
def math_base_convert(number: str, from_base: int, to_base: int) -> Dict[str, Any]:
    try:
        dec = int(str(number).strip(), int(from_base))
        tb = int(to_base)
        if tb == 2:
            res = bin(dec)[2:]
        elif tb == 8:
            res = oct(dec)[2:]
        elif tb == 10:
            res = str(dec)
        elif tb == 16:
            res = hex(dec)[2:].upper()
        else:
            return {"status": "error", "message": "Base destino debe ser 2, 8, 10 o 16."}
        return {"status": "ok", "original": number, "from_base": from_base, "to_base": tb, "result": res}
    except Exception as e:
        return {"status": "error", "message": f"Error de conversión: {str(e)}"}


@register_action(
    category="Matemáticas",
    description="Genera un número aleatorio en un rango definido o lanza dados.",
    parameters={"min_val": "Valor mínimo (default 1)", "max_val": "Valor máximo (default 100)"}
)
def math_random_number(min_val: int = 1, max_val: int = 100) -> Dict[str, Any]:
    lo, hi = int(min_val), int(max_val)
    if lo > hi:
        lo, hi = hi, lo
    val = secrets.randbelow(hi - lo + 1) + lo
    return {"status": "ok", "min": lo, "max": hi, "random_value": val}


@register_action(
    category="Matemáticas",
    description="Calcula porcentajes rápidos (porcentaje de un total, o incremento/decremento entre dos números).",
    parameters={
        "value": "Primer valor",
        "total_or_percent": "Segundo valor (total o porcentaje)",
        "operation": "'percent_of' (ej 20% de 500) o 'difference' (cambio porcentual entre val1 y val2)"
    }
)
def math_percentage_calc(value: float, total_or_percent: float, operation: str = "percent_of") -> Dict[str, Any]:
    if operation == "percent_of":
        # value % de total_or_percent
        res = (value / 100.0) * total_or_percent
        return {"status": "ok", "message": f"{value}% de {total_or_percent} = {res}", "result": res}
    elif operation == "difference":
        # cambio de value a total_or_percent
        if value == 0:
            return {"status": "error", "message": "El valor inicial no puede ser cero para calcular diferencia."}
        diff = ((total_or_percent - value) / abs(value)) * 100.0
        return {"status": "ok", "message": f"Cambio de {value} a {total_or_percent} = {round(diff, 2)}%", "percentage_change": round(diff, 2)}
    return {"status": "error", "message": "Operación debe ser 'percent_of' o 'difference'."}


# ==============================================================================
# CATEGORÍA 22: PORTAPAPELES Y HERRAMIENTAS DE DATOS (5 Acciones)
# ==============================================================================

@register_action(
    category="Portapapeles",
    description="Guarda el contenido actual del portapapeles en un archivo histórico con fecha y nota opcional.",
    parameters={"note": "Nota opcional sobre el contenido"}
)
def clip_history_save(note: str = "") -> Dict[str, Any]:
    import pyperclip
    content = pyperclip.paste()
    if not content:
        return {"status": "error", "message": "El portapapeles está vacío."}
        
    log_dir = DOCUMENTS_DIR / "Clipboard_History"
    log_dir.mkdir(parents=True, exist_ok=True)
    history_file = log_dir / "clipboard_history.txt"
    
    timestamp = time.strftime("%Y-%m-%d %H:%M:%S")
    entry = f"\n=== [{timestamp}] {note} ===\n{content}\n"
    with history_file.open("a", encoding="utf-8") as f:
        f.write(entry)
        
    return {"status": "ok", "message": "Contenido del portapapeles archivado en historial.", "history_file": str(history_file)}


@register_action(
    category="Portapapeles",
    description="Pega el contenido del portapapeles directamente como un nuevo archivo en el Escritorio o Descargas.",
    parameters={"filename": "Nombre del archivo a crear (default 'nota_portapapeles.txt')"}
)
def clip_paste_as_file(filename: str = "nota_portapapeles.txt") -> Dict[str, Any]:
    import pyperclip
    content = pyperclip.paste()
    if not content:
        return {"status": "error", "message": "El portapapeles está vacío."}
        
    out_p = DESKTOP_DIR / filename
    out_p.write_text(content, encoding="utf-8")
    return {"status": "ok", "message": f"Guardado portapapeles como archivo en: {out_p}", "file_path": str(out_p)}


@register_action(
    category="Herramientas de Datos",
    description="Formatea e indenta de forma bonita (pretty-print) una cadena o archivo JSON.",
    parameters={"json_or_file": "Ruta de archivo .json o cadena JSON directa"}
)
def data_json_prettify(json_or_file: str) -> Dict[str, Any]:
    p = _resolve_path(json_or_file)
    is_file = p.exists() and p.is_file()
    content = p.read_text(encoding="utf-8", errors="replace") if is_file else json_or_file
    
    try:
        parsed = json.loads(content)
        formatted = json.dumps(parsed, indent=2, ensure_ascii=False)
        if is_file:
            p.write_text(formatted, encoding="utf-8")
            return {"status": "ok", "message": f"Archivo JSON '{p.name}' formateado con éxito."}
        return {"status": "ok", "formatted_json": formatted}
    except Exception as e:
        return {"status": "error", "message": f"Error parseando JSON: {str(e)}"}


@register_action(
    category="Herramientas de Datos",
    description="Formatea e indenta de forma bonita (pretty-print) una cadena o archivo XML.",
    parameters={"xml_or_file": "Ruta de archivo .xml o texto XML directo"}
)
def data_xml_prettify(xml_or_file: str) -> Dict[str, Any]:
    p = _resolve_path(xml_or_file)
    is_file = p.exists() and p.is_file()
    content = p.read_text(encoding="utf-8", errors="replace") if is_file else xml_or_file
    
    try:
        dom = xml.dom.minidom.parseString(content)
        formatted = dom.toprettyxml(indent="  ")
        if is_file:
            p.write_text(formatted, encoding="utf-8")
            return {"status": "ok", "message": f"Archivo XML '{p.name}' formateado con éxito."}
        return {"status": "ok", "formatted_xml": formatted}
    except Exception as e:
        return {"status": "error", "message": f"Error parseando XML: {str(e)}"}


@register_action(
    category="Herramientas de Datos",
    description="Convierte un archivo o texto YAML simple a JSON.",
    parameters={"yaml_or_file": "Ruta de archivo YAML o texto YAML"}
)
def data_yaml_to_json(yaml_or_file: str) -> Dict[str, Any]:
    # Intentar usar pyyaml si está instalado, o parser estructurado básico
    p = _resolve_path(yaml_or_file)
    content = p.read_text(encoding="utf-8", errors="replace") if (p.exists() and p.is_file()) else yaml_or_file
    
    try:
        import yaml
        parsed = yaml.safe_load(content)
        res_json = json.dumps(parsed, indent=2, ensure_ascii=False)
        return {"status": "ok", "json": res_json}
    except ImportError:
        # Fallback para YAML básico clave: valor
        d = {}
        for line in content.splitlines():
            line = line.strip()
            if line and not line.startswith("#") and ":" in line:
                k, v = line.split(":", 1)
                d[k.strip()] = v.strip().strip('"').strip("'")
        return {"status": "ok", "note": "Parseado básico sin pyyaml", "json": json.dumps(d, indent=2, ensure_ascii=False)}
    except Exception as e:
        return {"status": "error", "message": f"Error parseando YAML: {str(e)}"}


HTTP_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36 EvoAI/2.0"
}

# ==============================================================================
# CACHÉ EN MEMORIA CON TTL (Ultra velocidad)
# ==============================================================================
_API_CACHE: Dict[str, Dict[str, Any]] = {}

def _get_cached(key: str, ttl_seconds: int = 60) -> Optional[Any]:
    if key in _API_CACHE:
        entry = _API_CACHE[key]
        if time.time() - entry["timestamp"] < ttl_seconds:
            return entry["data"]
    return None

def _set_cached(key: str, data: Any):
    _API_CACHE[key] = {"timestamp": time.time(), "data": data}

def _http_get_json(url: str, timeout: int = 5, ttl: int = 60) -> Optional[Any]:
    cached = _get_cached(url, ttl)
    if cached is not None:
        return cached
    try:
        req = urllib.request.Request(url, headers=HTTP_HEADERS)
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="replace"))
            _set_cached(url, data)
            return data
    except Exception:
        return None


# ==============================================================================
# CATEGORÍA: RED, IP Y GEOLOCALIZACIÓN PÚBLICA
# ==============================================================================

@register_action(
    category="APIs Públicas y Red",
    description="Consulta la dirección IP pública actual de tu conexión o de cualquier IP/dominio, con país, ciudad, provincia, código postal, coordenadas e ISP.",
    parameters={"ip": "IP o dominio a consultar (dejar vacío para consultar tu propia IP pública)"}
)
def net_public_ip_and_location(ip: str = "") -> Dict[str, Any]:
    target = ip.strip()
    url = f"http://ip-api.com/json/{target}?fields=status,message,country,countryCode,region,regionName,city,zip,lat,lon,timezone,isp,org,as,query"
    data = _http_get_json(url, timeout=5, ttl=120)
    
    if not data or data.get("status") != "success":
        return {
            "status": "error",
            "message": f"No se pudo resolver la geolocalización de la IP: {data.get('message', 'Error de red') if data else 'Sin conexión'}"
        }
        
    return {
        "status": "ok",
        "ip_publica": data.get("query"),
        "pais": f"{data.get('country')} ({data.get('countryCode')})",
        "region": data.get("regionName"),
        "ciudad": data.get("city"),
        "codigo_postal": data.get("zip"),
        "coordenadas": f"{data.get('lat')}, {data.get('lon')}",
        "zona_horaria": data.get("timezone"),
        "proveedor_isp": data.get("isp"),
        "organizacion": data.get("org") or data.get("as")
    }


@register_action(
    category="APIs Públicas y Red",
    description="Mide la latencia de ping (ms), pérdida de paquetes y estabilidad de conexión contra servidores DNS globales (Cloudflare 1.1.1.1, Google 8.8.8.8) o cualquier host.",
    parameters={"target": "Servidor o IP a probar (ej: '1.1.1.1', '8.8.8.8', 'google.com', 'discord.com')"}
)
def net_ping_test(target: str = "1.1.1.1") -> Dict[str, Any]:
    host = target.strip() or "1.1.1.1"
    try:
        proc = subprocess.run(
            ["ping", "-n", "4", host],
            capture_output=True,
            text=True,
            errors="replace",
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            timeout=8
        )
        out = proc.stdout
        
        # Extraer estadísticas de Windows ping
        avg_ms = "Desconocido"
        loss_pct = "0%"
        for line in out.splitlines():
            line_lower = line.lower()
            if "media =" in line_lower or "average =" in line_lower:
                parts = line.split("=")
                if len(parts) >= 4:
                    avg_ms = parts[-1].strip()
            if "perdidos =" in line_lower or "lost =" in line_lower:
                if "(" in line and ")" in line:
                    loss_pct = line[line.find("(")+1 : line.find(")")]

        return {
            "status": "ok",
            "host": host,
            "latencia_media": avg_ms,
            "perdida_paquetes": loss_pct,
            "diagnostico": "Conexión excelente" if "ms" in avg_ms and int(''.join(filter(str.isdigit, avg_ms)) or 999) < 50 else "Conexión operativa"
        }
    except Exception as e:
        return {"status": "error", "message": f"Error al ejecutar ping: {str(e)}"}


# ==============================================================================
# CATEGORÍA: TRADUCCIÓN GRATUITA Y LINGÜÍSTICA
# ==============================================================================

@register_action(
    category="APIs Públicas y Utilidades",
    description="Traduce cualquier texto, frase o palabra entre idiomas de forma inmediata a través de la API pública MyMemory sin necesidad de API key.",
    parameters={
        "text": "Texto a traducir",
        "source_lang": "Código del idioma origen ('es', 'en', 'fr', 'de', 'it', 'pt', 'ja')",
        "target_lang": "Código del idioma destino ('es' para español, 'en' para inglés, etc.)"
    }
)
def translate_text_free(text: str, source_lang: str = "es", target_lang: str = "en") -> Dict[str, Any]:
    t = text.strip()
    if not t:
        return {"status": "error", "message": "El texto a traducir está vacío."}
        
    src = (source_lang or "es").strip().lower()
    tgt = (target_lang or "en").strip().lower()
    if src in ("auto", "") or src == tgt:
        src = "en" if tgt == "es" else "es"
        
    pair = f"{src}|{tgt}"
    encoded = urllib.parse.quote(t)
    url = f"https://api.mymemory.translated.net/get?q={encoded}&langpair={pair}"
    
    data = _http_get_json(url, timeout=6, ttl=300)
    if not data or "responseData" not in data:
        return {"status": "error", "message": "No se pudo obtener la traducción de la API pública."}
        
    translated = data["responseData"].get("translatedText", "")
    match_pct = data["responseData"].get("match", 1.0)
    
    return {
        "status": "ok",
        "texto_original": t,
        "idiomas": f"{src} -> {tgt}",
        "traduccion": translated,
        "confianza": f"{round(float(match_pct)*100)}%"
    }


# ==============================================================================
# CATEGORÍA: FINANZAS Y CRIPTOMONEDAS EN TIEMPO REAL
# ==============================================================================

@register_action(
    category="Finanzas y Criptomonedas",
    description="Convierte divisas en tiempo real (EUR, USD, GBP, JPY, CAD, MXN, ARS, COP, etc.) con tipos de cambio oficiales actualizados sin requerir API key.",
    parameters={
        "amount": "Cantidad numérica a convertir (ej: 100)",
        "from_curr": "Moneda origen (ej: 'EUR', 'USD', 'GBP', 'JPY')",
        "to_curr": "Moneda destino (ej: 'USD', 'EUR', 'GBP', 'MXN')"
    }
)
def finance_currency_exchange(amount: float = 1.0, from_curr: str = "USD", to_curr: str = "EUR") -> Dict[str, Any]:
    fc = from_curr.strip().upper()
    tc = to_curr.strip().upper()
    amt = float(amount)
    
    url = f"https://open.er-api.com/v6/latest/{fc}"
    data = _http_get_json(url, timeout=5, ttl=180)
    
    if not data or data.get("result") != "success":
        return {"status": "error", "message": f"No se pudo consultar el tipo de cambio para {fc}."}
        
    rates = data.get("rates", {})
    if tc not in rates:
        return {"status": "error", "message": f"Moneda destino '{tc}' no soportada."}
        
    rate = rates[tc]
    converted = round(amt * rate, 2)
    
    return {
        "status": "ok",
        "cantidad_origen": f"{amt} {fc}",
        "cantidad_convertida": f"{converted} {tc}",
        "tipo_cambio_1": f"1 {fc} = {round(rate, 4)} {tc}",
        "actualizado": data.get("time_last_update_utc", "Reciente")
    }


@register_action(
    category="Finanzas y Criptomonedas",
    description="Consulta precios oficiales en tiempo real de las principales criptomonedas (Bitcoin, Ethereum, Solana, Binance Coin, Dogecoin, etc.) sin requerir API key.",
    parameters={"symbols": "Lista de símbolos separados por coma (ej: 'BTC,ETH,SOL,BNB,DOGE')"}
)
def crypto_prices_live(symbols: str = "BTC,ETH,SOL,BNB,DOGE") -> Dict[str, Any]:
    alias_sym = {
        "BITCOIN": "BTC", "ETHEREUM": "ETH", "SOLANA": "SOL",
        "BINANCE": "BNB", "DOGECOIN": "DOGE", "RIPPLE": "XRP", "CARDANO": "ADA",
    }
    raw_symbols = [s.strip().upper() for s in symbols.split(",") if s.strip()]
    req_symbols = [alias_sym.get(s, s) for s in raw_symbols] or ["BTC", "ETH", "SOL", "BNB", "DOGE"]

    pairs = [f'"{s}USDT"' for s in req_symbols]
    url = f"https://api.binance.com/api/v3/ticker/price?symbols=%5B{','.join(pairs)}%5D"
    data = _http_get_json(url, timeout=5, ttl=30)

    results = {}
    if isinstance(data, list):
        for item in data:
            pair_name = item.get("symbol", "").replace("USDT", "")
            raw_price = float(item.get("price", 0))
            results[pair_name] = f"${raw_price:,.2f}" if raw_price >= 1 else f"${raw_price:.6f}"
    else:
        for s in req_symbols:
            one = _http_get_json(f"https://api.binance.com/api/v3/ticker/price?symbol={urllib.parse.quote(s)}USDT", timeout=3, ttl=30)
            if isinstance(one, dict) and "price" in one:
                rp = float(one["price"])
                results[s] = f"${rp:,.2f}" if rp >= 1 else f"${rp:.6f}"

    if not results:
        return {"status": "error", "message": "No se pudieron obtener las cotizaciones de criptomonedas."}

    return {
        "status": "ok",
        "total_monedas": len(results),
        "cotizaciones_usd": results,
        "fuente": "Binance Public Market Ticker"
    }


# ==============================================================================
# CATEGORÍA: ENTRETENIMIENTO, CINE Y SERIES
# ==============================================================================

@register_action(
    category="Entretenimiento y Medios",
    description="Busca fichas completas de series de televisión, películas o anime: sinopsis, temporadas, calificación oficial, géneros, actores y emisión desde la API abierta de TVmaze.",
    parameters={"query": "Nombre de la serie, película o programa (ej: 'Breaking Bad', 'Stranger Things', 'Attack on Titan', 'The Last of Us')"}
)
def entertainment_tv_movie_info(query: str) -> Dict[str, Any]:
    q = urllib.parse.quote(query.strip())
    url = f"https://api.tvmaze.com/search/shows?q={q}"
    data = _http_get_json(url, timeout=5, ttl=600)
    
    if not data or not isinstance(data, list) or len(data) == 0:
        return {"status": "error", "message": f"No se encontraron resultados para '{query}'."}
        
    show = data[0].get("show", {})
    name = show.get("name", query)
    genres = ", ".join(show.get("genres", [])) or "No especificado"
    rating = show.get("rating", {}).get("average") or "Sin puntuación"
    status = show.get("status", "Desconocido")
    premiered = show.get("premiered", "N/A")
    network = show.get("network", {}).get("name") if show.get("network") else (show.get("webChannel", {}).get("name") if show.get("webChannel") else "N/A")
    summary = show.get("summary", "")
    # Limpiar etiquetas HTML de la sinopsis
    summary_clean = summary.replace("<p>", "").replace("</p>", "").replace("<b>", "").replace("</b>", "").replace("<i>", "").replace("</i>", "").strip()
    image_url = show.get("image", {}).get("medium") or ""
    
    return {
        "status": "ok",
        "titulo": name,
        "calificacion": f"⭐ {rating}/10",
        "generos": genres,
        "estado": status,
        "estreno": premiered,
        "cadena_plataforma": network,
        "sinopsis": summary_clean[:400] + ("..." if len(summary_clean) > 400 else ""),
        "poster_url": image_url
    }


# ==============================================================================
# CATEGORÍA: CÓDIGOS QR Y ENLACES
# ==============================================================================

@register_action(
    category="APIs Públicas y Utilidades",
    description="Genera un código QR de alta resolución para cualquier texto, enlace web o contraseña, y lo guarda como imagen PNG en tu carpeta de Imágenes/Capturas.",
    parameters={
        "data": "Texto, URL o información a codificar en el QR",
        "filename": "Nombre opcional del archivo PNG (ej: 'mi_qr.png')"
    }
)
def qr_code_create(data: str, filename: str = "") -> Dict[str, Any]:
    text = str(data or "").strip()
    if not text:
        return {"status": "error", "message": "El contenido para el QR no puede estar vacío."}

    save_dir = config.SCREENSHOTS_DIR
    save_dir.mkdir(parents=True, exist_ok=True)

    name = str(filename or "").strip() or f"qr_evo_{int(time.time())}.png"
    if not name.lower().endswith(".png"):
        name += ".png"
    save_path = save_dir / name

    # Generar localmente con qrcode (0 latencia y funciona sin internet)
    try:
        import qrcode
        img = qrcode.make(text)
        img.save(str(save_path))
        return {
            "status": "ok",
            "message": f"Código QR generado y guardado en {save_path.name}",
            "file_path": str(save_path),
            "ruta_archivo": str(save_path),
            "contenido_codificado": text,
            "tamano": "Local PNG Alta Nitidez"
        }
    except Exception:
        pass

    encoded = urllib.parse.quote(text)
    url = f"https://api.qrserver.com/v1/create-qr-code/?size=350x350&data={encoded}"
    try:
        req = urllib.request.Request(url, headers=HTTP_HEADERS)
        with urllib.request.urlopen(req, timeout=8) as resp:
            save_path.write_bytes(resp.read())

        return {
            "status": "ok",
            "message": f"Código QR generado y guardado en {save_path.name}",
            "file_path": str(save_path),
            "ruta_archivo": str(save_path),
            "contenido_codificado": text,
            "tamano": "350x350 px"
        }
    except Exception as e:
        return {"status": "error", "message": f"Error al generar código QR: {str(e)}"}


@register_action(
    category="APIs Públicas y Utilidades",
    description="Acorta cualquier URL larga usando el servicio oficial y gratuito de TinyURL sin necesidad de registro ni API key.",
    parameters={"url": "Enlace web completo a acortar (ej: 'https://ejemplo.com/pagina/muy/larga')"}
)
def url_shorten_tinyurl(url: str) -> Dict[str, Any]:
    u = url.strip()
    if not u.startswith(("http://", "https://")):
        u = "https://" + u
        
    encoded = urllib.parse.quote(u)
    api_url = f"https://tinyurl.com/api-create.php?url={encoded}"
    
    try:
        req = urllib.request.Request(api_url, headers=HTTP_HEADERS)
        with urllib.request.urlopen(req, timeout=6) as resp:
            shortened = resp.read().decode("utf-8").strip()
            
        return {
            "status": "ok",
            "url_original": u,
            "url_corta": shortened
        }
    except Exception as e:
        return {"status": "error", "message": f"Error al acortar URL: {str(e)}"}


# ==============================================================================
# CATEGORÍA: ASTRONOMÍA Y ESPACIO EN VIVO
# ==============================================================================

@register_action(
    category="Astronomía y Ciencia",
    description="Obtiene las coordenadas geográficas exactas (latitud y longitud) en tiempo real de la Estación Espacial Internacional (ISS) orbitando a 27.600 km/h.",
    parameters={}
)
def astro_iss_tracker() -> Dict[str, Any]:
    # 1. Intentar primero con la API HTTPS ultra fiable de wheretheiss.at
    lat, lon, alt_km, vel_kmh = None, None, None, None
    try:
        url_main = "https://api.wheretheiss.at/v1/satellites/25544"
        data_main = _http_get_json(url_main, timeout=4, ttl=5)
        if isinstance(data_main, dict) and "latitude" in data_main:
            lat = round(float(data_main.get("latitude", 0)), 4)
            lon = round(float(data_main.get("longitude", 0)), 4)
            alt_km = round(float(data_main.get("altitude", 408)), 1)
            vel_kmh = round(float(data_main.get("velocity", 27600)), 1)
    except Exception:
        pass

    # 2. Fallback a OpenNotify
    if lat is None or lon is None:
        try:
            url_fb = "http://api.open-notify.org/iss-now.json"
            data_fb = _http_get_json(url_fb, timeout=4, ttl=5)
            if isinstance(data_fb, dict) and data_fb.get("message") == "success":
                pos = data_fb.get("iss_position", {})
                lat = round(float(pos.get("latitude", 0)), 4)
                lon = round(float(pos.get("longitude", 0)), 4)
                alt_km = 408.0
                vel_kmh = 27600.0
        except Exception:
            pass

    if lat is None or lon is None:
        return {"status": "error", "message": "No se pudo conectar a los servicios de telemetría orbital de la ISS."}

    ubicacion = ""
    try:
        geo_url = f"https://api.bigdatacloud.net/data/reverse-geocode-client?latitude={lat}&longitude={lon}&localityLanguage=es"
        geo_data = _http_get_json(geo_url, timeout=2, ttl=120)
        if isinstance(geo_data, dict):
            loc = geo_data.get("locality", "")
            sub = geo_data.get("principalSubdivision", "")
            cou = geo_data.get("countryName", "")
            parts = []
            for p in (sub, cou):
                if p and p != loc and p not in parts:
                    parts.append(p)
            if loc and not parts:
                ubicacion = loc
            elif parts:
                ubicacion = f"{loc} ({', '.join(parts)})" if loc else ", ".join(parts)
    except Exception:
        pass

    if not ubicacion:
        # Estimación geográfica aproximada por cuadrantes de océanos/continentes
        if -60 <= lat <= 30 and 20 <= lon <= 100:
            ubicacion = "el océano Índico"
        elif lon > 100 or lon < -70:
            ubicacion = "el océano Pacífico"
        elif -70 <= lon <= 20:
            ubicacion = "el océano Atlántico"
        else:
            ubicacion = "aguas internacionales"

    vel_display = f"{vel_kmh:,.1f} km/h (~{vel_kmh / 3600:.2f} km/s)".replace(",", ".") if vel_kmh else "~27.600 km/h (7.66 km/s)"
    alt_display = f"{alt_km:.1f} km sobre la Tierra" if alt_km else "~408 km sobre la Tierra"

    return {
        "status": "ok",
        "estacion": "Estación Espacial Internacional (ISS)",
        "ubicacion_actual": ubicacion,
        "latitud": f"{lat}°",
        "longitud": f"{lon}°",
        "velocidad_orbital": vel_display,
        "altitud_media": alt_display,
        "mapa_coords": f"https://www.google.com/maps?q={lat},{lon}"
    }


@register_action(
    category="Astronomía y Ciencia",
    description="Consulta en tiempo real cuántas personas (astronautas, cosmonautas y taikonautas) están actualmente en el espacio y en qué estaciones espaciales se encuentran.",
    parameters={}
)
def astro_astronauts_in_space() -> Dict[str, Any]:
    url = "http://api.open-notify.org/astros.json"
    data = _http_get_json(url, timeout=5, ttl=300)
    
    if not data or data.get("message") != "success":
        return {"status": "error", "message": "No se pudo obtener la lista de astronautas en el espacio."}
        
    total = data.get("number", 0)
    people = data.get("people", [])
    
    crew_by_craft = {}
    for p in people:
        craft = p.get("craft", "Espacio")
        if craft not in crew_by_craft:
            crew_by_craft[craft] = []
        crew_by_craft[craft].append(p.get("name"))
        
    return {
        "status": "ok",
        "total_humanos_en_el_espacio": total,
        "tripulacion": crew_by_craft
    }


# ==============================================================================
# CATEGORÍA: HUMOR, CURIOSIDADES Y TRIVIA
# ==============================================================================

@register_action(
    category="Entretenimiento y Medios",
    description="Cuenta un chiste aleatorio y limpio en español desde la API pública de JokeAPI.",
    parameters={"category": "Categoría opcional ('Any', 'Programming', 'Misc')"}
)
def fun_random_joke(category: str = "Any") -> Dict[str, Any]:
    cat = category.strip() or "Any"
    url = f"https://v2.jokeapi.dev/joke/{cat}?lang=es&blacklistFlags=nsfw,racist,sexist"
    data = _http_get_json(url, timeout=5, ttl=0)
    
    if not data or data.get("error"):
        # Fallback a chistes de respaldo
        return {
            "status": "ok",
            "chiste": "¿Qué le dice un bit a otro? Nos vemos en el bus.",
            "tipo": "single"
        }
        
    if data.get("type") == "twopart":
        joke_text = f"{data.get('setup')}\n\n— {data.get('delivery')}"
    else:
        joke_text = data.get("joke", "¿Por qué los pájaros no usan Facebook? Porque ya tienen Twitter.")
        
    return {
        "status": "ok",
        "categoria": data.get("category", "General"),
        "chiste": joke_text
    }


# ==============================================================================
# CATEGORÍA: CALENDARIO OFICIAL Y CÓDIGOS POSTALES
# ==============================================================================

@register_action(
    category="Tiempo y Calendario",
    description="Obtiene la lista oficial de días festivos nacionales y no laborables del año en curso para España o cualquier otro país sin requerir API key.",
    parameters={
        "year": "Año a consultar (ej: 2026)",
        "country_code": "Código de país ISO de 2 letras (ej: 'ES' para España, 'MX', 'US', 'AR', 'CO')"
    }
)
def calendar_holidays(year: int = 0, country_code: str = "ES") -> Dict[str, Any]:
    import datetime
    y = int(year) if str(year).isdigit() and int(year) > 0 else datetime.datetime.now().year
    cc = country_code.strip().upper() or "ES"
    url = f"https://date.nager.at/api/v3/PublicHolidays/{y}/{cc}"
    
    data = _http_get_json(url, timeout=5, ttl=86400)
    if not data or not isinstance(data, list):
        return {"status": "error", "message": f"No se pudieron recuperar los festivos para {cc} en {y}."}
        
    holidays = []
    for h in data:
        holidays.append({
            "fecha": h.get("date"),
            "nombre_local": h.get("localName"),
            "nombre_internacional": h.get("name"),
            "fijo": h.get("fixed", True)
        })
        
    return {
        "status": "ok",
        "pais": cc,
        "ano": y,
        "total_festivos": len(holidays),
        "festivos": holidays
    }


@register_action(
    category="APIs Públicas y Utilidades",
    description="Consulta la localidad, comunidad autónoma, provincia y coordenadas de cualquier código postal de España a través de la API abierta Zippopotam.",
    parameters={"postal_code": "Código postal de 5 dígitos (ej: '28001', '08001', '41001', '46001')"}
)
def zipcode_lookup_spain(postal_code: str) -> Dict[str, Any]:
    cp = postal_code.strip().zfill(5)
    url = f"https://api.zippopotam.us/es/{cp}"
    data = _http_get_json(url, timeout=5, ttl=86400)
    
    if not data or "places" not in data or not data["places"]:
        return {"status": "error", "message": f"Código postal '{cp}' no encontrado en España."}
        
    place = data["places"][0]
    return {
        "status": "ok",
        "codigo_postal": cp,
        "municipio": place.get("place name"),
        "comunidad_autonoma": place.get("state"),
        "latitud": place.get("latitude"),
        "longitud": place.get("longitude")
    }


# ==============================================================================
# CATEGORÍA: SEGURIDAD Y CRIPTOGRAFÍA LOCAL (0 Latencia)
# ==============================================================================

@register_action(
    category="Seguridad y Sistema",
    description="Genera una contraseña criptográficamente segura de alta entropía con longitud y complejidad configurables.",
    parameters={
        "length": "Longitud de la contraseña en caracteres (ej: 16 o 24)",
        "include_symbols": "Incluir símbolos especiales (!@#$%^&*) (true o false)"
    }
)
def security_password_generator(length: int = 16, include_symbols: bool = True) -> Dict[str, Any]:
    n = max(8, min(int(length), 64))
    use_sym = bool(include_symbols)
    
    chars = string.ascii_letters + string.digits
    symbols = "!@#$%&*-_=+"
    if use_sym:
        chars += symbols
        
    # Garantizar que al menos contenga minúscula, mayúscula, dígito y símbolo
    password_chars = [
        secrets.choice(string.ascii_lowercase),
        secrets.choice(string.ascii_uppercase),
        secrets.choice(string.digits)
    ]
    if use_sym:
        password_chars.append(secrets.choice(symbols))
        
    while len(password_chars) < n:
        password_chars.append(secrets.choice(chars))
        
    # Mezclar
    secrets.SystemRandom().shuffle(password_chars)
    password = "".join(password_chars)
    
    entropy_bits = round(n * 5.95, 1) if use_sym else round(n * 5.17, 1)
    
    return {
        "status": "ok",
        "password": password,
        "length": n,
        "contrasena": password,
        "longitud": n,
        "entropia_estimada": f"{entropy_bits} bits (Fuerza muy alta)",
        "segura": True
    }


@register_action(
    category="Seguridad y Sistema",
    description="Calcula el hash criptográfico (SHA256, MD5, SHA1 o SHA512) de cualquier texto o cadena para verificar integridad o seguridad.",
    parameters={
        "text": "Texto a procesar",
        "algorithm": "Algoritmo criptográfico ('sha256', 'md5', 'sha1', 'sha512')"
    }
)
def security_hash_calculator(text: str, algorithm: str = "sha256") -> Dict[str, Any]:
    t = text.encode("utf-8")
    algo = algorithm.lower().strip()
    
    if algo == "md5":
        h = hashlib.md5(t).hexdigest()
    elif algo == "sha1":
        h = hashlib.sha1(t).hexdigest()
    elif algo == "sha512":
        h = hashlib.sha512(t).hexdigest()
    else:
        algo = "sha256"
        h = hashlib.sha256(t).hexdigest()
        
    return {
        "status": "ok",
        "algoritmo": algo.upper(),
        "longitud_hash": len(h),
        "hash": h
    }


# ==============================================================================
# CATEGORÍA: CONTROL REMOTO MÓVIL (QR & WI-FI)
# ==============================================================================

@register_action(
    category="Control Remoto y Red",
    description="Genera el código QR y la URL de red Wi-Fi local para conectar y controlar Jarvis/Evo desde cualquier teléfono móvil o tablet, ejecutando todas las órdenes en el ordenador.",
    parameters={}
)
def remote_mobile_qr() -> Dict[str, Any]:
    import socket
    from pathlib import Path
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        lan_ip = s.getsockname()[0]
        s.close()
    except Exception:
        lan_ip = "127.0.0.1"
        
    srv_port = getattr(config, "SERVER_PORT", 8000) or 8000
    http_url = f"http://{lan_ip}:{srv_port}"
    https_url = f"https://{lan_ip}:8443"
    
    cert_path = config.SSL_CERT_FILE
    has_ssl = cert_path.exists()
    
    preferred_url = https_url if has_ssl else http_url
    qr_url = f"https://api.qrserver.com/v1/create-qr-code/?size=320x320&margin=12&data={urllib.parse.quote(preferred_url)}"
    qr_http_url = f"https://api.qrserver.com/v1/create-qr-code/?size=320x320&margin=12&data={urllib.parse.quote(http_url)}"
    
    return {
        "status": "ok",
        "ip_local": lan_ip,
        "enlace_https_voz_continua": https_url,
        "enlace_http_directo": http_url,
        "qr_imagen_url": qr_url,
        "instrucciones": (
            f"Conecta tu teléfono a la misma red Wi-Fi y escanea el código QR o abre {preferred_url}.\n\n"
            f"🎙️ Para micrófono en vivo continuo y animación en tiempo real: usa HTTPS ({https_url}). "
            f"Al entrar la primera vez en el móvil, acepta el certificado local pulsando en 'Configuración avanzada' -> 'Continuar'.\n\n"
            f"🌐 Para acceso directo sin certificados: usa HTTP ({http_url}), donde podrás usar el teclado o la grabadora táctil de voz de tu smartphone."
        )
    }
