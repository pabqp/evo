"""
Acciones de Suite, Hardware, Git/DevOps, Música/Spotify SMTC, Meteorología, Noticias y Sistema Avanzado.
Unifica los antiguos módulos `actions_suite` y `actions_ultimate`.
"""

import os
import re
import sys
import json
import time
import math
import socket
import ssl
import shutil
import zipfile
import difflib
import calendar
import datetime
import threading
import subprocess
import urllib.request
import urllib.parse
import urllib.error
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Dict, Any, List, Optional

import psutil

from evo import config
from evo.config import HOME_DIR, DESKTOP_DIR, DOWNLOADS_DIR, DOCUMENTS_DIR
from evo.actions.core import register_action, resolve_path as _resolve_path


USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) EvoAI/2.0"


def _http_get_json(url: str, timeout: int = 7) -> Optional[Any]:
    """Helper seguro para realizar peticiones GET y devolver JSON."""
    try:
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8", errors="ignore"))
    except Exception:
        return None


# ==============================================================================
# CATEGORÍA 1: EL TIEMPO Y METEOROLOGÍA (4 Acciones)
# ==============================================================================

def _open_meteo_weather(city: str, days: int = 3) -> Optional[Dict[str, Any]]:
    """Fallback de alta fiabilidad basado en Open-Meteo Geocoding + Forecast API."""
    city_clean = city.strip() or "Madrid"
    geo = _http_get_json(
        f"https://geocoding-api.open-meteo.com/v1/search?name={urllib.parse.quote(city_clean)}&count=1&language=es&format=json",
        timeout=6
    )
    if not geo or not geo.get("results"):
        return None
    r0 = geo["results"][0]
    lat, lon = r0["latitude"], r0["longitude"]
    cname = r0.get("name", city_clean)
    country = r0.get("country", "")
    url = (
        f"https://api.open-meteo.com/v1/forecast?latitude={lat}&longitude={lon}"
        f"&current=temperature_2m,apparent_temperature,relative_humidity_2m,precipitation,wind_speed_10m,weather_code"
        f"&daily=temperature_2m_max,temperature_2m_min,precipitation_sum,uv_index_max,sunrise,sunset,weather_code"
        f"&timezone=auto&forecast_days={min(max(int(days), 1), 7)}"
    )
    data = _http_get_json(url, timeout=6)
    if not data:
        return None
    wmo_map = {
        0: "Despejado", 1: "Mayormente despejado", 2: "Parcialmente nublado", 3: "Nublado",
        45: "Niebla", 48: "Niebla con escarcha", 51: "Llovizna ligera", 53: "Llovizna moderada",
        55: "Llovizna intensa", 61: "Lluvia ligera", 63: "Lluvia moderada", 65: "Lluvia fuerte",
        71: "Nieve ligera", 73: "Nieve moderada", 75: "Nieve intensa", 80: "Chubascos",
        95: "Tormenta eléctrica"
    }
    data["_meta_city"] = cname
    data["_meta_country"] = country
    data["_wmo_map"] = wmo_map
    return data


@register_action(
    category="El Tiempo y Clima",
    description="Obtiene el estado del tiempo actual en cualquier ciudad del mundo (temperatura, sensación térmica, humedad, viento, índice UV y descripción). Si no se especifica ciudad, detecta la ubicación actual por IP.",
    parameters={"city": "Nombre de la ciudad o localidad (ej: 'Madrid', 'Barcelona', 'Buenos Aires', 'Mexico City', 'Tokyo')"}
)
def weather_current(city: str = "") -> Dict[str, Any]:
    target = urllib.parse.quote(city.strip()) if city.strip() else ""
    url = f"https://wttr.in/{target}?format=j1"
    data = _http_get_json(url, timeout=6)

    if data and data.get("current_condition"):
        try:
            cur = data["current_condition"][0]
            nearest = (data.get("nearest_area") or [{}])[0]
            area_list = nearest.get("areaName") or [{}]
            country_list = nearest.get("country") or [{}]
            area_name = area_list[0].get("value", city or "Tu ubicación")
            country = country_list[0].get("value", "")

            lang_es = cur.get("lang_es") or []
            w_desc = cur.get("weatherDesc") or []
            desc = (lang_es[0].get("value") if lang_es else "") or (w_desc[0].get("value") if w_desc else "")

            return {
                "status": "ok",
                "ciudad": area_name,
                "pais": country,
                "temperatura_c": f"{cur.get('temp_C')}°C",
                "sensacion_termica_c": f"{cur.get('FeelsLikeC')}°C",
                "descripcion": str(desc).strip(),
                "humedad": f"{cur.get('humidity')}%",
                "viento_kmh": f"{cur.get('windspeedKmph')} km/h",
                "direccion_viento": cur.get("winddir16Point"),
                "presion_hpa": f"{cur.get('pressure')} hPa",
                "indice_uv": cur.get("uvIndex"),
                "visibilidad_km": f"{cur.get('visibility')} km",
                "precipitacion_mm": f"{cur.get('precipMM')} mm"
            }
        except Exception:
            pass

    om = _open_meteo_weather(city, days=1)
    if om and "current" in om:
        cur = om["current"]
        wcode = cur.get("weather_code", 0)
        return {
            "status": "ok",
            "ciudad": om["_meta_city"],
            "pais": om["_meta_country"],
            "temperatura_c": f"{cur.get('temperature_2m')}°C",
            "sensacion_termica_c": f"{cur.get('apparent_temperature')}°C",
            "descripcion": om["_wmo_map"].get(wcode, "Variable"),
            "humedad": f"{cur.get('relative_humidity_2m')}%",
            "viento_kmh": f"{cur.get('wind_speed_10m')} km/h",
            "direccion_viento": "N/D",
            "precipitacion_mm": f"{cur.get('precipitation', 0)} mm"
        }

    return {"status": "error", "message": f"No se pudo obtener el tiempo para '{city}'. Verifica el nombre de la ciudad."}


@register_action(
    category="El Tiempo y Clima",
    description="Pronóstico del tiempo para los próximos 1 a 3 días con temperaturas máximas y mínimas, probabilidad de lluvia, horas de sol, amanecer y atardecer.",
    parameters={
        "city": "Nombre de la ciudad (ej: 'Sevilla', 'Valencia', 'Bogota', 'Santiago')",
        "days": "Días de pronóstico (1 a 3, default 3)"
    }
)
def weather_forecast(city: str = "", days: int = 3) -> Dict[str, Any]:
    limit_days = min(max(int(days), 1), 3)
    target = urllib.parse.quote(city.strip()) if city.strip() else ""
    url = f"https://wttr.in/{target}?format=j1"
    data = _http_get_json(url, timeout=6)

    if data and data.get("weather"):
        try:
            nearest = (data.get("nearest_area") or [{}])[0]
            area_list = nearest.get("areaName") or [{}]
            country_list = nearest.get("country") or [{}]
            area_name = area_list[0].get("value", city or "Ubicación actual")
            country = country_list[0].get("value", "")

            forecast_list = []
            for w in data["weather"][:limit_days]:
                date_str = w.get("date", "")
                astronomy = (w.get("astronomy") or [{}])[0]
                desc = ""
                hourly = w.get("hourly") or []
                if len(hourly) > 0:
                    midday = hourly[min(4, len(hourly) - 1)]
                    l_es = midday.get("lang_es") or []
                    w_d = midday.get("weatherDesc") or []
                    desc = (l_es[0].get("value") if l_es else "") or (w_d[0].get("value") if w_d else "")

                forecast_list.append({
                    "fecha": date_str,
                    "temp_max_c": f"{w.get('maxtempC')}°C",
                    "temp_min_c": f"{w.get('mintempC')}°C",
                    "condicion": desc,
                    "horas_sol": w.get("sunHour"),
                    "indice_uv_max": w.get("uvIndex"),
                    "amanecer": astronomy.get("sunrise"),
                    "atardecer": astronomy.get("sunset")
                })

            return {
                "status": "ok",
                "ciudad": area_name,
                "pais": country,
                "dias_pronostico": limit_days,
                "pronostico": forecast_list
            }
        except Exception:
            pass

    om = _open_meteo_weather(city, days=limit_days)
    if om and "daily" in om:
        d = om["daily"]
        times = d.get("time", [])
        forecast_list = []
        for idx in range(min(limit_days, len(times))):
            wcode = (d.get("weather_code") or [0])[idx]
            sr = (d.get("sunrise") or [""])[idx]
            ss = (d.get("sunset") or [""])[idx]
            forecast_list.append({
                "fecha": times[idx],
                "temp_max_c": f"{d['temperature_2m_max'][idx]}°C",
                "temp_min_c": f"{d['temperature_2m_min'][idx]}°C",
                "condicion": om["_wmo_map"].get(wcode, "Variable"),
                "horas_sol": "-",
                "indice_uv_max": (d.get("uv_index_max") or ["-"])[idx],
                "amanecer": sr.split("T")[-1] if "T" in sr else sr,
                "atardecer": ss.split("T")[-1] if "T" in ss else ss
            })
        return {
            "status": "ok",
            "ciudad": om["_meta_city"],
            "pais": om["_meta_country"],
            "dias_pronostico": len(forecast_list),
            "pronostico": forecast_list
        }

    return {"status": "error", "message": f"No se pudo obtener el pronóstico para '{city}'."}


@register_action(
    category="El Tiempo y Clima",
    description="Consulta la calidad del aire (AQI) y concentración de partículas contaminantes para una ciudad.",
    parameters={"city": "Nombre de la ciudad (ej: 'Madrid', 'Barcelona', 'Ciudad de Mexico')"}
)
def weather_air_quality(city: str = "") -> Dict[str, Any]:
    # Usar servicio abierto de geocodificación y open-meteo air-quality
    city_clean = city.strip() or "Madrid"
    geo_url = f"https://geocoding-api.open-meteo.com/v1/search?name={urllib.parse.quote(city_clean)}&count=1&language=es&format=json"
    geo = _http_get_json(geo_url, timeout=6)
    
    if not geo or not geo.get("results"):
        return {"status": "error", "message": f"No se encontraron coordenadas geográficas para '{city_clean}'."}
    
    res = geo["results"][0]
    lat, lon = res["latitude"], res["longitude"]
    cname = f"{res.get('name')}, {res.get('country')}"
    
    aq_url = f"https://air-quality-api.open-meteo.com/v1/air-quality?latitude={lat}&longitude={lon}&current=european_aqi,us_aqi,pm10,pm2_5,carbon_monoxide,nitrogen_dioxide,ozone"
    aq_data = _http_get_json(aq_url, timeout=6)
    if not aq_data or "current" not in aq_data:
        return {"status": "error", "message": "No se pudieron obtener métricas de calidad del aire."}
    
    cur = aq_data["current"]
    eu_aqi = cur.get("european_aqi", 0)
    qual = "Muy Buena"
    if eu_aqi > 80: qual = "Peligrosa / Muy Mala"
    elif eu_aqi > 60: qual = "Mala"
    elif eu_aqi > 40: qual = "Moderada"
    elif eu_aqi > 20: qual = "Buena"
    
    return {
        "status": "ok",
        "ciudad": cname,
        "calidad_general": qual,
        "aqi_europeo": eu_aqi,
        "aqi_usa": cur.get("us_aqi"),
        "pm2_5_ug_m3": cur.get("pm2_5"),
        "pm10_ug_m3": cur.get("pm10"),
        "ozono_ug_m3": cur.get("ozone"),
        "dioxido_nitrogeno_ug_m3": cur.get("nitrogen_dioxide"),
        "monoxido_carbono_ug_m3": cur.get("carbon_monoxide")
    }


@register_action(
    category="El Tiempo y Clima",
    description="Devuelve la fase lunar actual, porcentaje de iluminación y horas de salida y puesta de la luna.",
    parameters={}
)
def weather_moon_phase() -> Dict[str, Any]:
    url = "https://wttr.in/?format=j1"
    data = _http_get_json(url, timeout=6)
    if not data or "weather" not in data:
        return {"status": "error", "message": "No se pudieron obtener datos lunares."}
    
    try:
        astro = data["weather"][0]["astronomy"][0]
        return {
            "status": "ok",
            "fase_lunar": astro.get("moon_phase"),
            "iluminacion_lunar": f"{astro.get('moon_illumination')}%",
            "salida_luna": astro.get("moonrise"),
            "puesta_luna": astro.get("moonset")
        }
    except Exception as e:
        return {"status": "error", "message": str(e)}


# ==============================================================================
# CATEGORÍA 2: FINANZAS, CRIPTOMONEDAS Y DIVISAS (4 Acciones)
# ==============================================================================

@register_action(
    category="Finanzas y Cripto",
    description="Consulta el precio en tiempo real, cambio en 24h y capitalización de cualquier criptomoneda (ej: 'bitcoin', 'ethereum', 'solana', 'cardano', 'dogecoin', 'ripple', 'polkadot').",
    parameters={"coin": "Nombre o ID de la criptomoneda en CoinGecko (default 'bitcoin')"}
)
def finance_crypto_price(coin: str = "bitcoin") -> Dict[str, Any]:
    cid = coin.lower().strip()
    # Mapeo de nombres comunes
    alias = {
        "btc": "bitcoin", "eth": "ethereum", "sol": "solana",
        "xrp": "ripple", "doge": "dogecoin", "ada": "cardano",
        "dot": "polkadot", "avax": "avalanche-2", "matic": "matic-network"
    }
    cid = alias.get(cid, cid)
    
    url = f"https://api.coingecko.com/api/v3/simple/price?ids={cid}&vs_currencies=usd,eur&include_24hr_change=true&include_market_cap=true"
    data = _http_get_json(url, timeout=7)
    
    if not data or cid not in data:
        return {"status": "error", "message": f"Criptomoneda '{coin}' no encontrada en CoinGecko."}
    
    c = data[cid]
    eur_val = c.get("eur")
    usd_val = c.get("usd")
    ch_eur = c.get("eur_24h_change")
    ch_str = f"{ch_eur:+.2f}%" if ch_eur is not None else "N/A"
    mcap = c.get("eur_market_cap")

    return {
        "status": "ok",
        "criptomoneda": cid.capitalize(),
        "precio_eur": (f"{eur_val:,}".replace(",", ".") + " €") if eur_val is not None else "N/D",
        "precio_usd": f"${usd_val:,}" if usd_val is not None else "N/D",
        "cambio_24h": ch_str,
        "capitalizacion_mercado_eur": (f"{int(mcap):,} €".replace(",", ".")) if mcap is not None else "N/D"
    }


@register_action(
    category="Finanzas y Cripto",
    description="Obtiene el ranking de las principales criptomonedas por capitalización de mercado con sus precios y rendimiento en 24h.",
    parameters={"limit": "Número de criptomonedas a listar (máx 10, default 5)"}
)
def finance_crypto_top(limit: int = 5) -> Dict[str, Any]:
    n = min(max(int(limit), 1), 10)
    coins = ["bitcoin", "ethereum", "solana", "ripple", "cardano", "dogecoin", "avalanche-2", "polkadot"][:n]
    ids = ",".join(coins)
    url = f"https://api.coingecko.com/api/v3/simple/price?ids={ids}&vs_currencies=usd,eur&include_24hr_change=true"
    data = _http_get_json(url, timeout=7)
    
    if not data:
        return {"status": "error", "message": "No se pudo obtener el top de criptomonedas."}
    
    results = []
    for cid in coins:
        if cid in data:
            c = data[cid]
            ev = c.get("eur")
            uv = c.get("usd")
            ch = c.get("eur_24h_change")
            results.append({
                "cripto": cid.capitalize(),
                "eur": f"{ev:,} €".replace(",", ".") if ev is not None else "N/D",
                "usd": f"${uv:,}" if uv is not None else "N/D",
                "cambio_24h": f"{ch:+.2f}%" if ch is not None else "N/A"
            })
            
    return {"status": "ok", "total": len(results), "top_criptomonedas": results}


@register_action(
    category="Finanzas y Cripto",
    description="Conversor de divisas en tiempo real con tipos de cambio oficiales internacionales (EUR, USD, GBP, JPY, CAD, MXN, CHF, etc.).",
    parameters={
        "amount": "Cantidad a convertir (ej: 100)",
        "from_curr": "Moneda origen (código de 3 letras, ej: 'EUR', 'USD', 'GBP')",
        "to_curr": "Moneda destino (ej: 'USD', 'EUR', 'MXN', 'JPY')"
    }
)
def finance_currency_convert(amount: float, from_curr: str = "EUR", to_curr: str = "USD") -> Dict[str, Any]:
    base = from_curr.upper().strip()
    target = to_curr.upper().strip()
    amt = float(amount)
    
    url = f"https://open.er-api.com/v6/latest/{base}"
    data = _http_get_json(url, timeout=6)
    
    if not data or "rates" not in data:
        return {"status": "error", "message": f"No se pudieron obtener tipos de cambio para la divisa '{base}'."}
    
    rates = data["rates"]
    if target not in rates:
        return {"status": "error", "message": f"Divisa destino '{target}' no soportada."}
    
    rate = rates[target]
    converted = amt * rate
    
    return {
        "status": "ok",
        "cantidad_origen": f"{amt:,.2f} {base}",
        "resultado": f"{converted:,.2f} {target}",
        "tipo_de_cambio": f"1 {base} = {rate:.4f} {target}",
        "fecha_actualizacion": data.get("time_last_update_utc", "")
    }


@register_action(
    category="Finanzas y Cripto",
    description="Consulta la cotización bursátil o valor de acciones de empresas (ej: 'AAPL', 'MSFT', 'GOOGL', 'AMZN', 'TSLA', 'NVDA') usando Yahoo Finance API.",
    parameters={"symbol": "Símbolo de cotización bursátil (ej: 'AAPL', 'MSFT', 'TSLA', 'NVDA')"}
)
def finance_stock_quote(symbol: str = "AAPL") -> Dict[str, Any]:
    sym = symbol.upper().strip()
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{sym}?interval=1d&range=1d"
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=6) as response:
            data = json.loads(response.read().decode("utf-8"))
            meta = data["chart"]["result"][0]["meta"]
            price = meta.get("regularMarketPrice", 0)
            prev_close = meta.get("previousClose", price)
            change = price - prev_close
            change_pct = (change / prev_close * 100) if prev_close else 0
            
            return {
                "status": "ok",
                "simbolo": sym,
                "moneda": meta.get("currency", "USD"),
                "precio_actual": f"{price:.2f}",
                "cierre_anterior": f"{prev_close:.2f}",
                "variacion": f"{change:+.2f} ({change_pct:+.2f}%)",
                "max_diario": meta.get("regularMarketDayHigh"),
                "min_diario": meta.get("regularMarketDayLow"),
                "zona_horaria": meta.get("exchangeTimezoneName")
            }
    except Exception as e:
        return {"status": "error", "message": f"No se pudo consultar cotización para '{sym}': {str(e)}"}


# ==============================================================================
# CATEGORÍA 3: NOTICIAS Y TENDENCIAS (2 Acciones)
# ==============================================================================

@register_action(
    category="Noticias y Actualidad",
    description="Obtiene los titulares de noticias más recientes de actualidad general, tecnología, negocios o ciencia desde fuentes oficiales RSS de Google News.",
    parameters={"topic": "Tema o término de búsqueda (ej: 'tecnologia', 'ciencia', 'espacio', 'ia', 'espana', 'economia')"}
)
def news_get_headlines(topic: str = "general") -> Dict[str, Any]:
    raw_topic = str(topic or "general").lower().strip()
    # Limpieza de conectores en lenguaje natural
    for noise in ["las de", "los de", "noticias de", "noticias sobre", "noticias", "dame las", "de hoy", "titulares de", "últimas", "resumen de", "un resumen"]:
        raw_topic = raw_topic.replace(noise, "")
    clean_topic = raw_topic.strip()
    
    if clean_topic in ("general", "actualidad", "hoy", "portada", "titulares", "mundo", ""):
        url = "https://news.google.com/rss?hl=es&gl=ES&ceid=ES:es"
        topic_display = "actualidad general"
    else:
        q = urllib.parse.quote(clean_topic)
        url = f"https://news.google.com/rss/search?q={q}&hl=es&gl=ES&ceid=ES:es"
        topic_display = clean_topic
    
    try:
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=7) as response:
            tree = ET.fromstring(response.read())
            items = []
            for item in tree.findall(".//item")[:6]:
                title = item.findtext("title", "")
                link = item.findtext("link", "")
                pub_date = item.findtext("pubDate", "")
                source = item.findtext("source", "")
                
                if title:
                    items.append({
                        "titular": title,
                        "fuente": source or "Google News",
                        "fecha": pub_date,
                        "enlace": link
                    })
                    
            if not items:
                # Fallback a titulares principales si la búsqueda específica no devolvió resultados
                fallback_url = "https://news.google.com/rss?hl=es&gl=ES&ceid=ES:es"
                f_req = urllib.request.Request(fallback_url, headers={"User-Agent": USER_AGENT})
                with urllib.request.urlopen(f_req, timeout=6) as f_resp:
                    f_tree = ET.fromstring(f_resp.read())
                    for item in f_tree.findall(".//item")[:5]:
                        items.append({
                            "titular": item.findtext("title", ""),
                            "fuente": item.findtext("source", "") or "Google News",
                            "fecha": item.findtext("pubDate", ""),
                            "enlace": item.findtext("link", "")
                        })

            return {
                "status": "ok",
                "tema": topic_display,
                "total_titulares": len(items),
                "noticias": items
            }
    except Exception as e:
        # Fallback de emergencia a Hacker News si falla Google News
        try:
            hn = news_tech_hacker_news(limit=5)
            if hn.get("status") == "ok":
                return {
                    "status": "ok",
                    "tema": "tecnología (Hacker News)",
                    "total_titulares": len(hn.get("historias", [])),
                    "noticias": [
                        {"titular": h["titulo"], "fuente": "Hacker News", "fecha": "Hoy", "enlace": h["url"]}
                        for h in hn.get("historias", [])
                    ]
                }
        except Exception:
            pass
        return {"status": "error", "message": f"Error al recuperar noticias: {str(e)}"}


@register_action(
    category="Noticias y Actualidad",
    description="Consulta las historias y proyectos más votados del momento en la comunidad tecnológica global de Hacker News.",
    parameters={"limit": "Número de noticias a recuperar (máx 10, default 5)"}
)
def news_tech_hacker_news(limit: int = 5) -> Dict[str, Any]:
    from concurrent.futures import ThreadPoolExecutor
    n = min(max(int(limit), 1), 10)
    top_ids = _http_get_json("https://hacker-news.firebaseio.com/v0/topstories.json", timeout=6)
    if not top_ids:
        return {"status": "error", "message": "No se pudo conectar a Hacker News API."}

    def _fetch_item(sid):
        sdata = _http_get_json(f"https://hacker-news.firebaseio.com/v0/item/{sid}.json", timeout=4)
        if sdata:
            return {
                "titulo": sdata.get("title"),
                "puntuacion": sdata.get("score"),
                "autor": sdata.get("by"),
                "comentarios": sdata.get("descendants", 0),
                "url": sdata.get("url") or f"https://news.ycombinator.com/item?id={sid}"
            }
        return None

    with ThreadPoolExecutor(max_workers=min(6, n)) as pool:
        fetched = list(pool.map(_fetch_item, top_ids[:n]))
    results = [item for item in fetched if item]
    return {"status": "ok", "total": len(results), "historias": results}


# ==============================================================================
# CATEGORÍA 4: ENCICLOPEDIA Y DICCIONARIO (3 Acciones)
# ==============================================================================

@register_action(
    category="Enciclopedia y Diccionario",
    description="Consulta un resumen enciclopédico oficial completo sobre cualquier tema, personalidad, acontecimiento histórico, ciencia o lugar desde Wikipedia.",
    parameters={
        "query": "Término o tema a consultar (ej: 'Inteligencia artificial', 'Alan Turing', 'Madrid', 'Agujero negro')",
        "lang": "Idioma de Wikipedia ('es' para español, 'en' para inglés)"
    }
)
def info_wikipedia_summary(query: str, lang: str = "es") -> Dict[str, Any]:
    term = urllib.parse.quote(query.strip())
    l = lang.lower().strip() or "es"
    url = f"https://{l}.wikipedia.org/api/rest_v1/page/summary/{term}"
    
    data = _http_get_json(url, timeout=7)
    if not data or "extract" not in data:
        return {"status": "error", "message": f"No se encontró ningún artículo de Wikipedia para '{query}' en idioma '{l}'."}
    
    return {
        "status": "ok",
        "titulo": data.get("title"),
        "descripcion": data.get("description", ""),
        "resumen": data.get("extract"),
        "url_articulo": data.get("content_urls", {}).get("desktop", {}).get("page", "")
    }


@register_action(
    category="Enciclopedia y Diccionario",
    description="Busca la definición gramatical, significados, fonética y etimología de una palabra.",
    parameters={
        "word": "Palabra a consultar (ej: 'paradigma', 'algoritmo', 'serendipia', 'resiliencia')",
        "lang": "Código de idioma ('es' para español, 'en' para inglés)"
    }
)
def info_dictionary_define(word: str, lang: str = "es") -> Dict[str, Any]:
    w = word.strip().lower()
    l = lang.strip().lower() or "es"
    url = f"https://api.dictionaryapi.dev/api/v2/entries/{l}/{urllib.parse.quote(w)}"
    data = _http_get_json(url, timeout=6)
    
    if not data or not isinstance(data, list):
        # Fallback a Wikipedia si no está en FreeDictionary
        return info_wikipedia_summary(w, lang=l)
    
    entry = data[0]
    meanings = []
    for m in entry.get("meanings", []):
        part = m.get("partOfSpeech", "")
        defs = [d.get("definition") for d in m.get("definitions", [])[:2]]
        meanings.append({"tipo": part, "definiciones": defs})
        
    return {
        "status": "ok",
        "palabra": entry.get("word"),
        "fonetica": entry.get("phonetic", ""),
        "significados": meanings
    }


@register_action(
    category="Enciclopedia y Diccionario",
    description="Devuelve una curiosidad o dato científico verificado fascinante.",
    parameters={}
)
def info_random_fact() -> Dict[str, Any]:
    url = "https://uselessfacts.jsph.pl/random.json?language=en"
    data = _http_get_json(url, timeout=5)
    if data and "text" in data:
        return {"status": "ok", "curiosidad_ingles": data["text"]}
    
    facts = [
        "Las abejas pueden reconocer rostros humanos individuales utilizando configuraciones de patrones.",
        "La miel pura jamás caduca: los arqueólogos han encontrado vasijas de miel en tumbas egipcias de 3000 años perfectamente comestibles.",
        "El corazón del camarón pistolero yace en su cabeza.",
        "Si pudieras desplegar todo el ADN de tu cuerpo en línea recta, llegaría desde la Tierra hasta el Sol y volvería unas 300 veces.",
        "La luz del Sol que vemos hoy tardó aproximadamente 100.000 años en viajar desde el núcleo solar hasta la superficie, pero solo 8 minutos y 20 segundos en llegar a la Tierra."
    ]
    import random
    return {"status": "ok", "curiosidad": random.choice(facts)}


# ==============================================================================
# CATEGORÍA 5: RELOJ MUNDIAL, TEMPORIZADORES Y CALENDARIO (4 Acciones)
# ==============================================================================

@register_action(
    category="Tiempo y Calendario",
    description="Programa una alarma o temporizador que cuenta los segundos en segundo plano y te avisa con un sonido y notificación de Windows cuando termine.",
    parameters={
        "seconds": "Segundos a esperar antes de alertar (ej: 60 para 1 min, 300 para 5 min)",
        "message": "Mensaje de la alarma (ej: '¡Reunión en 5 minutos!', '¡Saca la pizza del horno!')"
    }
)
def time_set_timer(seconds: int, message: str = "¡Tiempo cumplido!") -> Dict[str, Any]:
    try:
        secs = int(float(seconds))
    except Exception:
        secs = 10
    if secs <= 0:
        return {"status": "error", "message": "Los segundos deben ser mayores a 0."}
        
    def _timer_worker():
        time.sleep(secs)
        # 1. Alarma sonora inconfundible con tonos de frecuencia de Windows
        try:
            import winsound
            for freq in [880, 1100, 1320, 1760]:
                try:
                    winsound.Beep(freq, 280)
                    time.sleep(0.04)
                except Exception:
                    pass
            # Repetir una segunda ráfaga para máxima audibilidad
            time.sleep(0.15)
            for freq in [1100, 1320, 1760]:
                try:
                    winsound.Beep(freq, 250)
                    time.sleep(0.04)
                except Exception:
                    pass
        except Exception:
            pass

        # 2. Ventana modal emergente en primer plano (Topmost) para que el usuario la vea de inmediato
        def _show_topmost_dialog():
            try:
                import ctypes
                safe_msg = str(message).replace('"', "'")
                ctypes.windll.user32.MessageBoxW(
                    0,
                    f"{safe_msg}\n\n¡El temporizador ({secs} segundos) ha finalizado!",
                    "⏰ Evo — Temporizador",
                    0x40 | 0x40000  # MB_ICONINFORMATION | MB_SETFOREGROUND / MB_TOPMOST
                )
            except Exception:
                pass

        threading.Thread(target=_show_topmost_dialog, daemon=True).start()

        # 3. Notificación moderna Windows Toast (sin expandir variables PowerShell)
        try:
            from evo.actions.core import sys_notify
            sys_notify(title="⏰ Evo — Temporizador", message=f"{message} ({secs}s)")
        except Exception:
            try:
                safe_balloon_msg = str(message).replace("'", "''")
                ps_script = f"Add-Type -AssemblyName System.Windows.Forms; $b = New-Object System.Windows.Forms.NotifyIcon; $b.Icon = [System.Drawing.SystemIcons]::Information; $b.BalloonTipIcon = 'Info'; $b.BalloonTipTitle = '⏰ Evo — Temporizador'; $b.BalloonTipText = '{safe_balloon_msg}'; $b.Visible = $true; $b.ShowBalloonTip(10000); Start-Sleep -Seconds 2; $b.Dispose()"
                flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
                subprocess.Popen(["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", ps_script], creationflags=flags)
            except Exception:
                pass
            
    t = threading.Thread(target=_timer_worker, daemon=True)
    t.start()
    
    mins = secs // 60
    rem_secs = secs % 60
    time_repr = f"{mins} min {rem_secs} s" if mins > 0 else f"{secs} segundos"
    return {
        "status": "ok",
        "message": f"Temporizador iniciado para {time_repr}. Sonará una alarma y aparecerá una alerta cuando termine.",
        "duracion_segundos": secs,
        "recordatorio": message
    }


@register_action(
    category="Tiempo y Calendario",
    description="Consulta la hora local exacta, fecha actual y diferencia horaria (UTC) en cualquier ciudad o capital del mundo (ej: 'Tokyo', 'New York', 'London', 'Buenos Aires', 'Sydney', 'Paris').",
    parameters={"city": "Nombre de la ciudad o zona horaria"}
)
def time_world_clock(city: str = "Tokyo") -> Dict[str, Any]:
    from zoneinfo import ZoneInfo

    raw_city = (city or "Madrid").strip()
    low = raw_city.lower()
    known_tz = {
        "tokyo": "Asia/Tokyo", "tokio": "Asia/Tokyo",
        "madrid": "Europe/Madrid", "barcelona": "Europe/Madrid", "espana": "Europe/Madrid", "españa": "Europe/Madrid",
        "london": "Europe/London", "londres": "Europe/London",
        "paris": "Europe/Paris", "parís": "Europe/Paris",
        "berlin": "Europe/Berlin", "berlín": "Europe/Berlin",
        "rome": "Europe/Rome", "roma": "Europe/Rome",
        "new york": "America/New_York", "nueva york": "America/New_York",
        "los angeles": "America/Los_Angeles", "miami": "America/New_York",
        "mexico": "America/Mexico_City", "ciudad de mexico": "America/Mexico_City", "cdmx": "America/Mexico_City",
        "buenos aires": "America/Argentina/Buenos_Aires", "santiago": "America/Santiago",
        "bogota": "America/Bogota", "bogotá": "America/Bogota", "lima": "America/Lima",
        "sydney": "Australia/Sydney", "sidney": "Australia/Sydney",
        "dubai": "Asia/Dubai", "dubái": "Asia/Dubai", "seoul": "Asia/Seoul", "seul": "Asia/Seoul",
        "beijing": "Asia/Shanghai", "pekin": "Asia/Shanghai", "shanghai": "Asia/Shanghai",
        "moscow": "Europe/Moscow", "moscu": "Europe/Moscow", "utc": "UTC"
    }

    tz_name = known_tz.get(low)
    if not tz_name and "/" in raw_city:
        tz_name = raw_city

    if not tz_name:
        geo = _http_get_json(f"https://geocoding-api.open-meteo.com/v1/search?name={urllib.parse.quote(raw_city)}&count=1", timeout=5)
        if geo and geo.get("results"):
            tz_name = geo["results"][0].get("timezone")

    if tz_name:
        try:
            now_tz = datetime.datetime.now(ZoneInfo(tz_name))
            dias_es = ["Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo"]
            day_es = dias_es[now_tz.weekday()]
            is_dst = bool(now_tz.dst() and now_tz.dst().total_seconds() != 0)
            return {
                "status": "ok",
                "ciudad_zona": raw_city,
                "hora_actual": f"{now_tz.strftime('%H:%M:%S')} ({day_es})",
                "fecha": now_tz.strftime("%d/%m/%Y"),
                "zona_horaria": tz_name,
                "es_horario_verano": is_dst,
                "message": f"En {raw_city} ({tz_name}) son las {now_tz.strftime('%H:%M')} del {day_es} {now_tz.strftime('%d/%m/%Y')}."
            }
        except Exception:
            pass

    return {"status": "error", "message": f"No se pudo resolver la hora mundial para '{city}'."}


@register_action(
    category="Tiempo y Calendario",
    description="Calcula exactamente cuántos días, horas y minutos faltan hasta una fecha futura específica (ej: cumpleaños, año nuevo, examen o evento).",
    parameters={
        "target_date": "Fecha objetivo en formato AAAA-MM-DD (ej: '2026-12-31') o DD/MM/AAAA",
        "event_name": "Nombre o descripción del evento (ej: 'Fin de Año', 'Viaje', 'Vacaciones')"
    }
)
def time_countdown_event(target_date: str, event_name: str = "Evento") -> Dict[str, Any]:
    raw = target_date.strip()
    target_dt = None
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%Y/%m/%d", "%d-%m-%Y"):
        try:
            target_dt = datetime.datetime.strptime(raw, fmt)
            break
        except ValueError:
            pass
            
    if not target_dt:
        return {"status": "error", "message": f"Formato de fecha no reconocido: '{target_date}'. Usa AAAA-MM-DD o DD/MM/AAAA."}
        
    now = datetime.datetime.now()
    diff = target_dt - now
    
    if diff.total_seconds() < 0:
        past_days = abs(diff.days)
        return {
            "status": "ok",
            "evento": event_name,
            "fecha_objetivo": raw,
            "estado": "Fecha ya pasada",
            "dias_transcurridos": past_days
        }
        
    days = diff.days
    hours = diff.seconds // 3600
    minutes = (diff.seconds % 3600) // 60
    seconds = diff.seconds % 60
    
    return {
        "status": "ok",
        "evento": event_name,
        "fecha_objetivo": raw,
        "dias_restantes": days,
        "horas_restantes": hours,
        "minutos_restantes": minutes,
        "resumen": f"Faltan {days} días, {hours} horas y {minutes} minutos para {event_name} ({raw})."
    }


@register_action(
    category="Tiempo y Calendario",
    description="Muestra el calendario mensual completo en cuadrícula de texto para cualquier mes y año.",
    parameters={
        "year": "Año (0 para año actual)",
        "month": "Mes del 1 al 12 (0 para mes actual)"
    }
)
def time_calendar_month(year: int = 0, month: int = 0) -> Dict[str, Any]:
    now = datetime.datetime.now()
    y = int(year) if int(year) > 0 else now.year
    m = int(month) if 1 <= int(month) <= 12 else now.month
    
    cal_text = calendar.month(y, m)
    month_names = ["Enero", "Febrero", "Marzo", "Abril", "Mayo", "Junio", "Julio", "Agosto", "Septiembre", "Octubre", "Noviembre", "Diciembre"]
    
    return {
        "status": "ok",
        "mes_nombre": month_names[m - 1],
        "mes": m,
        "anio": y,
        "calendario_ascii": cal_text
    }


# ==============================================================================
# CATEGORÍA 6: CONTROL MULTIMEDIA Y AUDIO DE WINDOWS (6 Acciones)
# ==============================================================================

_SMTC_PS_SCRIPT = r"""
param([string]$Action = 'status', [int]$IncludeThumb = 0, [int]$SeekSec = -1)
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$methods = [System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'
}
$asTaskGeneric = $methods[0]
function Await($WinRtTask, $ResultType) {
    $asTask = $asTaskGeneric.MakeGenericMethod($ResultType)
    $netTask = $asTask.Invoke($null, @($WinRtTask))
    $netTask.Wait(-1) | Out-Null
    $netTask.Result
}
[Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager,Windows.Media.Control,ContentType=WindowsRuntime] | Out-Null
$mgr = Await ([Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager]::RequestAsync()) ([Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager])
$sessions = @($mgr.GetSessions())
$spotifyRunning = [bool](Get-Process -Name Spotify -ErrorAction SilentlyContinue)
if ($sessions.Count -eq 0) {
    Write-Output (@{ found = $false; spotify_running = $spotifyRunning } | ConvertTo-Json -Compress)
    exit 0
}
# Priorizar Spotify (u otro reproductor dedicado) frente a pestañas del navegador si existe sesión activa
$target = $sessions | Where-Object { $_.SourceAppUserModelId -like '*Spotify*' } | Select-Object -First 1
if (-not $target) {
    if ($Action -ne 'status' -and $spotifyRunning) {
        Write-Output '{"found":false,"spotify_cold":true,"spotify_running":true}'
        exit 0
    }
    $target = $sessions | Where-Object { $_.SourceAppUserModelId -match 'Music|VLC|Apple|Tidal|Deezer|AIMP|Foobar' } | Select-Object -First 1
}
if (-not $target) {
    $target = $mgr.GetCurrentSession()
}
if (-not $target) {
    $target = $sessions[0]
}
$prevInfo = Await ($target.TryGetMediaPropertiesAsync()) ([Windows.Media.Control.GlobalSystemMediaTransportControlsSessionMediaProperties])
$prevTitle = "$($prevInfo.Title)"
$prevPb = "$($target.GetPlaybackInfo().PlaybackStatus)"
$ok = $true
if ($Action -eq 'next') {
    $ok = Await ($target.TrySkipNextAsync()) ([bool])
    for ($i = 0; $i -lt 15; $i++) {
        Start-Sleep -Milliseconds 80
        $chk = Await ($target.TryGetMediaPropertiesAsync()) ([Windows.Media.Control.GlobalSystemMediaTransportControlsSessionMediaProperties])
        if ("$($chk.Title)" -and "$($chk.Title)" -ne $prevTitle) { break }
    }
} elseif ($Action -eq 'prev') {
    $ok = Await ($target.TrySkipPreviousAsync()) ([bool])
    for ($i = 0; $i -lt 15; $i++) {
        Start-Sleep -Milliseconds 80
        $chk = Await ($target.TryGetMediaPropertiesAsync()) ([Windows.Media.Control.GlobalSystemMediaTransportControlsSessionMediaProperties])
        if ("$($chk.Title)" -and "$($chk.Title)" -ne $prevTitle) { break }
    }
} elseif ($Action -eq 'play_pause') {
    $expected = if ($prevPb -eq 'Playing') { 'Paused' } else { 'Playing' }
    if ($prevPb -eq 'Playing') {
        $ok = Await ($target.TryPauseAsync()) ([bool])
        if (-not $ok) { $ok = Await ($target.TryTogglePlayPauseAsync()) ([bool]) }
    } else {
        $ok = Await ($target.TryPlayAsync()) ([bool])
        if (-not $ok) { $ok = Await ($target.TryTogglePlayPauseAsync()) ([bool]) }
    }
    for ($i = 0; $i -lt 15; $i++) {
        Start-Sleep -Milliseconds 80
        if ("$($target.GetPlaybackInfo().PlaybackStatus)" -eq $expected) { break }
    }
} elseif ($Action -eq 'stop') {
    $ok = Await ($target.TryStopAsync()) ([bool])
    Start-Sleep -Milliseconds 180
} elseif ($Action -eq 'seek' -and $SeekSec -ge 0) {
    $ticks = [int64]$SeekSec * 10000000
    $ok = Await ($target.TryChangePlaybackPositionAsync($ticks)) ([bool])
    Start-Sleep -Milliseconds 120
}
$info = Await ($target.TryGetMediaPropertiesAsync()) ([Windows.Media.Control.GlobalSystemMediaTransportControlsSessionMediaProperties])
$pb = $target.GetPlaybackInfo()
$tl = $target.GetTimelineProperties()
$thumbB64 = ''
$thumbMime = 'image/jpeg'
if ($IncludeThumb -eq 1 -and $null -ne $info.Thumbnail) {
    try {
        $stream = Await ($info.Thumbnail.OpenReadAsync()) ([Windows.Storage.Streams.IRandomAccessStreamWithContentType])
        $sz = [uint32]$stream.Size
        if ($sz -gt 0 -and $sz -lt 2500000) {
            if ($stream.ContentType) { $thumbMime = "$($stream.ContentType)" }
            $reader = New-Object Windows.Storage.Streams.DataReader($stream.GetInputStreamAt(0))
            Await ($reader.LoadAsync($sz)) ([uint32]) | Out-Null
            $bytes = New-Object byte[] $sz
            $reader.ReadBytes($bytes)
            $thumbB64 = [Convert]::ToBase64String($bytes)
        }
    } catch {}
}
$out = @{
    found = $true
    ok = [bool]$ok
    spotify_running = $spotifyRunning
    app = "$($target.SourceAppUserModelId)"
    playback_status = "$($pb.PlaybackStatus)"
    title = "$($info.Title)"
    artist = "$($info.Artist)"
    album = "$($info.AlbumTitle)"
    pos_sec = [int]$tl.Position.TotalSeconds
    end_sec = [int]$tl.EndTime.TotalSeconds
    thumb_b64 = $thumbB64
    thumb_mime = $thumbMime
}
$out | ConvertTo-Json -Compress
"""

_MUSIC_THUMB_CACHE: Dict[str, str] = {}


def _run_smtc_command(action: str = "status", include_thumb: bool = False, seek_sec: int = -1) -> Optional[Dict[str, Any]]:
    """Controla directamente Spotify / reproductores mediante Windows SMTC (WinRT) sin depender del foco ni ser interceptado por Chrome/Brave."""
    import json as _json
    import sys as _sys
    import subprocess as _sp
    import tempfile as _tf

    if _sys.platform != "win32":
        return None
    flags = 0x08000000
    try:
        with _tf.TemporaryDirectory(prefix="evo_smtc_") as tdir:
            ps_file = os.path.join(tdir, "smtc.ps1")
            with open(ps_file, "w", encoding="utf-8") as f:
                f.write(_SMTC_PS_SCRIPT)
            cmd = [
                "powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
                "-File", ps_file,
                "-Action", str(action),
                "-IncludeThumb", "1" if include_thumb else "0",
                "-SeekSec", str(int(seek_sec)),
            ]
            proc = _sp.run(
                cmd,
                stdin=_sp.DEVNULL,
                stdout=_sp.PIPE,
                stderr=_sp.DEVNULL,
                creationflags=flags,
                timeout=7,
            )
        if proc.returncode == 0 and proc.stdout:
            raw = proc.stdout.decode("utf-8", errors="replace").strip()
            for line in reversed(raw.splitlines()):
                line = line.strip()
                if line.startswith("{") and line.endswith("}"):
                    parsed = _json.loads(line)
                    if isinstance(parsed, dict) and parsed.get("found"):
                        return parsed
                    if isinstance(parsed, dict):
                        return parsed
    except Exception:
        return None
    return None


_AUDIO_METER_LOCK = None
_AUDIO_METER_EXECUTOR = None
_AUDIO_METER_STATE: Dict[str, Any] = {"com_init": False, "speakers": None, "iface": None, "meter": None}


def _read_peak_in_meter_thread() -> float:
    import comtypes
    from ctypes import POINTER, cast
    from pycaw.pycaw import AudioUtilities, IAudioMeterInformation

    if not _AUDIO_METER_STATE["com_init"]:
        comtypes.CoInitialize()
        _AUDIO_METER_STATE["com_init"] = True

    for _ in range(2):
        try:
            if _AUDIO_METER_STATE["meter"] is None:
                speakers = AudioUtilities.GetSpeakers()
                iface = speakers._dev.Activate(IAudioMeterInformation._iid_, comtypes.CLSCTX_ALL, None)
                meter = cast(iface, POINTER(IAudioMeterInformation))
                _AUDIO_METER_STATE["speakers"] = speakers
                _AUDIO_METER_STATE["iface"] = iface
                _AUDIO_METER_STATE["meter"] = meter
            val = float(_AUDIO_METER_STATE["meter"].GetPeakValue())
            return max(0.0, min(1.0, val))
        except Exception:
            _AUDIO_METER_STATE["meter"] = None
            _AUDIO_METER_STATE["iface"] = None
            _AUDIO_METER_STATE["speakers"] = None
    return 0.0


def get_system_audio_peak() -> float:
    """Lee el nivel pico instantáneo real de salida de altavoces en Windows (0.0 - 1.0) vía pycaw IAudioMeterInformation en hilo COM dedicado."""
    global _AUDIO_METER_LOCK, _AUDIO_METER_EXECUTOR
    try:
        import threading
        from concurrent.futures import ThreadPoolExecutor

        if _AUDIO_METER_LOCK is None:
            _AUDIO_METER_LOCK = threading.Lock()
        with _AUDIO_METER_LOCK:
            if _AUDIO_METER_EXECUTOR is None:
                _AUDIO_METER_EXECUTOR = ThreadPoolExecutor(max_workers=1, thread_name_prefix="EvoAudioMeter")
        return float(_AUDIO_METER_EXECUTOR.submit(_read_peak_in_meter_thread).result(timeout=1.2))
    except Exception:
        return 0.0


def get_media_session_status() -> Dict[str, Any]:
    """Obtiene la sesión multimedia activa (priorizando Spotify) y su pista actual."""
    res = _run_smtc_command("status", include_thumb=False)
    if not res or not res.get("found"):
        return {
            "active": False,
            "spotify_running": bool(res and res.get("spotify_running")),
            "app": "",
            "playback_status": "",
            "title": "",
            "artist": "",
            "album": "",
            "pos_sec": 0,
            "end_sec": 0,
        }
    app_raw = str(res.get("app") or "")
    app_clean = "Spotify" if "spotify" in app_raw.lower() else app_raw.replace(".exe", "").split("!")[-1]
    return {
        "active": True,
        "spotify_running": bool(res.get("spotify_running")),
        "app": app_clean,
        "playback_status": str(res.get("playback_status") or ""),
        "title": str(res.get("title") or "").strip(),
        "artist": str(res.get("artist") or "").strip(),
        "album": str(res.get("album") or "").strip(),
        "pos_sec": int(res.get("pos_sec") or 0),
        "end_sec": int(res.get("end_sec") or 0),
    }


def get_rich_music_state(include_thumb: bool = True) -> Dict[str, Any]:
    """Devuelve estado enriquecido para Evo Sound Studio incluyendo carátula cacheada por pista, timeline y pico real."""
    base = get_media_session_status()
    thumb_url = ""
    if include_thumb and base.get("active") and base.get("title"):
        key = f"{base['app']}|{base['title']}|{base['artist']}|{base['album']}"
        if key in _MUSIC_THUMB_CACHE:
            thumb_url = _MUSIC_THUMB_CACHE[key]
        else:
            raw_res = _run_smtc_command("status", include_thumb=True)
            if raw_res and raw_res.get("thumb_b64"):
                mime = str(raw_res.get("thumb_mime") or "image/jpeg")
                thumb_url = f"data:{mime};base64,{raw_res['thumb_b64']}"
                while len(_MUSIC_THUMB_CACHE) > int(config.MUSIC_CONFIG.get("thumb_cache_max", 24)):
                    _MUSIC_THUMB_CACHE.pop(next(iter(_MUSIC_THUMB_CACHE)))
                _MUSIC_THUMB_CACHE[key] = thumb_url
            else:
                _MUSIC_THUMB_CACHE[key] = ""
    return {
        **base,
        "thumb_url": thumb_url,
        "peak": round(get_system_audio_peak(), 4),
    }


def seek_media_position(position_sec: int) -> Dict[str, Any]:
    """Salta a una posición en segundos en Spotify / sesión multimedia SMTC."""
    sec = max(0, int(position_sec))
    res = _run_smtc_command("seek", include_thumb=False, seek_sec=sec)
    if res and res.get("found"):
        return {
            "status": "ok",
            "ok": bool(res.get("ok")),
            "pos_sec": int(res.get("pos_sec") or sec),
            "end_sec": int(res.get("end_sec") or 0),
        }
    return {"status": "error", "message": "No hay sesión multimedia activa compatible con búsqueda temporal."}


def dispatch_media_action(action: str) -> Dict[str, Any]:
    """
    Controlador multimedia universal para Windows (Spotify, YouTube, navegadores y reproductores).
    Usa primero Windows SMTC directo sobre la sesión de Spotify (o reproductor activo) para que funcione
    incluso en segundo plano o con navegadores abiertos; recurre a WM_APPCOMMAND/SendInput si hace falta.
    """
    import ctypes
    from ctypes import wintypes
    import time
    import psutil

    cmd_map = {
        "next": (11, 0xB0, "Siguiente pista"),
        "prev": (12, 0xB1, "Pista anterior"),
        "play_pause": (14, 0xB3, "Play/Pausa"),
        "stop": (13, 0xB2, "Detener reproducción"),
        "mute": (8, 0xAD, "Silencio (Mute toggle)"),
        "vol_up": (10, 0xAF, "Subir volumen"),
        "vol_down": (9, 0xAE, "Bajar volumen"),
    }
    clean_action = str(action or "").lower().strip()
    if clean_action not in cmd_map:
        clean_action = "play_pause"

    app_cmd, vk_code, desc = cmd_map[clean_action]

    # Capa principal: Control directo WinRT SMTC (no falla cuando Chrome/Brave está abierto delante de Spotify)
    if clean_action in ("next", "prev", "play_pause", "stop"):
        smtc_res = _run_smtc_command(clean_action)
        if smtc_res and smtc_res.get("ok"):
            app_raw = str(smtc_res.get("app") or "")
            app_label = "Spotify" if "spotify" in app_raw.lower() else (app_raw.replace(".exe", "") or "Multimedia")
            title = str(smtc_res.get("title") or "").strip()
            artist = str(smtc_res.get("artist") or "").strip()
            pb_status = str(smtc_res.get("playback_status") or "").strip()
            track_str = f"{title} — {artist}" if (title and artist) else (title or app_label)
            return {
                "status": "ok",
                "command": clean_action,
                "via": "smtc",
                "app": app_label,
                "playback_status": pb_status,
                "title": title,
                "artist": artist,
                "track": track_str,
                "message": f"{desc} en {app_label}: {track_str}",
            }

    user32 = ctypes.windll.user32
    l_param = app_cmd << 16

    def _media_worker():
        h_desk = user32.OpenDesktopW("Default", 0, False, 0x1FF)
        if h_desk:
            user32.SetThreadDesktop(h_desk)

        spotify_pids = set()
        for p in psutil.process_iter(['name', 'pid']):
            try:
                pname = (p.info.get('name') or '').lower()
                if 'spotify' in pname:
                    spotify_pids.add(p.info['pid'])
            except Exception:
                pass

        spotify_hwnds = []
        track_title_found = ""
        WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)

        def enum_cb(hwnd, lparam):
            nonlocal track_title_found
            pid = wintypes.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            length = user32.GetWindowTextLengthW(hwnd)
            title = ""
            if length > 0:
                buf = ctypes.create_unicode_buffer(length + 1)
                user32.GetWindowTextW(hwnd, buf, length + 1)
                title = buf.value

            cls_buf = ctypes.create_unicode_buffer(256)
            user32.GetClassNameW(hwnd, cls_buf, 256)
            cls_name = cls_buf.value

            if pid.value in spotify_pids or 'spotify' in cls_name.lower():
                if 'WidgetWin_1' in cls_name or title:
                    spotify_hwnds.append(hwnd)
                if title and title not in ("Spotify Free", "Spotify Premium", "Default IME") and " - " in title:
                    track_title_found = title
            return True

        if h_desk:
            user32.EnumDesktopWindows(h_desk, WNDENUMPROC(enum_cb), 0)

        for shwnd in spotify_hwnds:
            try:
                user32.SendMessageW(shwnd, 0x0319, shwnd, l_param)
            except Exception:
                pass

        if not spotify_hwnds:
            scan = user32.MapVirtualKeyW(vk_code, 0)
            user32.keybd_event(vk_code, scan, 0x0001, 0)
            time.sleep(0.04)
            user32.keybd_event(vk_code, scan, 0x0001 | 0x0002, 0)

        time.sleep(0.3)
        for shwnd in spotify_hwnds:
            length = user32.GetWindowTextLengthW(shwnd)
            if length > 0:
                buf = ctypes.create_unicode_buffer(length + 1)
                user32.GetWindowTextW(shwnd, buf, length + 1)
                if buf.value and buf.value not in ("Spotify Free", "Spotify Premium", "Default IME"):
                    track_title_found = buf.value
                    break

        return track_title_found

    try:
        from evo.actions.input import run_on_user_desktop
        current_track = run_on_user_desktop(_media_worker)
    except Exception:
        current_track = ""

    msg = f"Comando {desc} enviado con éxito."
    if current_track:
        msg = f"{desc} ejecutada con éxito. (Pista actual: {current_track})"

    return {
        "status": "ok",
        "command": clean_action,
        "message": msg,
        "track": current_track or "Multimedia de Windows"
    }


def _send_vk(vk_code: int):
    """Envía un virtual key code multimedia de Windows usando extended key."""
    import ctypes
    user32 = ctypes.windll.user32
    scan = user32.MapVirtualKeyW(vk_code, 0)
    user32.keybd_event(vk_code, scan, 0x0001, 0)
    time.sleep(0.04)
    user32.keybd_event(vk_code, scan, 0x0001 | 0x0002, 0)


@register_action(
    category="Control Multimedia",
    description="Pausa o reanuda la reproducción multimedia actual en Windows (Spotify, YouTube, reproductor de música o vídeo).",
    parameters={}
)
def media_play_pause() -> Dict[str, Any]:
    return dispatch_media_action("play_pause")


@register_action(
    category="Control Multimedia",
    description="Pasa a la siguiente canción o pista multimedia (Spotify, YouTube Music, etc.).",
    parameters={}
)
def media_next_track() -> Dict[str, Any]:
    return dispatch_media_action("next")


@register_action(
    category="Control Multimedia",
    description="Vuelve a la canción o pista anterior (Spotify, YouTube Music, etc.).",
    parameters={}
)
def media_prev_track() -> Dict[str, Any]:
    return dispatch_media_action("prev")


@register_action(
    category="Control Multimedia",
    description="Silencia o reactiva el sonido del ordenador (Mute toggle).",
    parameters={}
)
def media_volume_mute_toggle() -> Dict[str, Any]:
    # Integrar con pycaw si es posible para respuesta inmediata en endpoint principal
    try:
        from evo.actions.core import audio_mute_toggle
        return audio_mute_toggle()
    except Exception:
        return dispatch_media_action("mute")


@register_action(
    category="Control Multimedia",
    description="Sube el volumen del sistema en varios pasos o niveles.",
    parameters={"steps": "Número de niveles a subir (default 5)"}
)
def media_volume_step_up(steps: int = 5) -> Dict[str, Any]:
    n = min(max(int(steps), 1), 50)
    try:
        from evo.actions.core import audio_volume_up
        return audio_volume_up(step=n * 2)
    except Exception:
        for _ in range(n):
            dispatch_media_action("vol_up")
        return {"status": "ok", "message": f"Volumen incrementado ({n} pasos)."}


@register_action(
    category="Control Multimedia",
    description="Baja el volumen del sistema en varios pasos o niveles.",
    parameters={"steps": "Número de niveles a bajar (default 5)"}
)
def media_volume_step_down(steps: int = 5) -> Dict[str, Any]:
    n = min(max(int(steps), 1), 50)
    try:
        from evo.actions.core import audio_volume_down
        return audio_volume_down(step=n * 2)
    except Exception:
        for _ in range(n):
            dispatch_media_action("vol_down")
        return {"status": "ok", "message": f"Volumen reducido ({n} pasos)."}


# ==============================================================================
# CATEGORÍA 7: DIAGNÓSTICO Y MANTENIMIENTO DEL SISTEMA (6 Acciones)
# ==============================================================================

@register_action(
    category="Diagnóstico del Sistema",
    description="Consulta información detallada de la batería de tu portátil (porcentaje, si está enchufado a la corriente, tiempo estimado restante).",
    parameters={}
)
def sys_battery_details() -> Dict[str, Any]:
    battery = psutil.sensors_battery()
    if not battery:
        return {"status": "ok", "tiene_bateria": False, "message": "No se detectó batería (equipo de sobremesa o conectado directamente)."}
    
    secs = battery.secsleft
    if secs == psutil.POWER_TIME_UNLIMITED:
        time_left = "Conectado a la corriente (ilimitado)"
    elif secs == psutil.POWER_TIME_UNKNOWN:
        time_left = "Calculando..."
    else:
        h = secs // 3600
        m = (secs % 3600) // 60
        time_left = f"{h}h {m}m"
        
    return {
        "status": "ok",
        "tiene_bateria": True,
        "porcentaje": f"{battery.percent}%",
        "enchufado": battery.power_plugged,
        "tiempo_estimado_restante": time_left
    }


@register_action(
    category="Diagnóstico del Sistema",
    description="Muestra el tiempo exacto que lleva el ordenador encendido ininterrumpidamente (Uptime) y la hora de arranque.",
    parameters={}
)
def sys_uptime_details() -> Dict[str, Any]:
    boot_time_ts = psutil.boot_time()
    boot_dt = datetime.datetime.fromtimestamp(boot_time_ts)
    now = datetime.datetime.now()
    uptime_delta = now - boot_dt
    
    days = uptime_delta.days
    hours = uptime_delta.seconds // 3600
    minutes = (uptime_delta.seconds % 3600) // 60
    seconds = uptime_delta.seconds % 60
    
    return {
        "status": "ok",
        "tiempo_encendido": f"{days} días, {hours} horas, {minutes} minutos y {seconds} segundos",
        "hora_arranque": boot_dt.strftime("%Y-%m-%d %H:%M:%S"),
        "total_segundos": int(uptime_delta.total_seconds())
    }


@register_action(
    category="Diagnóstico del Sistema",
    description="Limpia y vacía la caché de resolución DNS de Windows para solucionar problemas de conexión a páginas web.",
    parameters={}
)
def sys_flush_dns_cache() -> Dict[str, Any]:
    try:
        p = subprocess.run(
            ["ipconfig", "/flushdns"],
            capture_output=True,
            text=True,
            encoding="oem",
            errors="replace",
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except Exception:
        p = subprocess.run(
            ["ipconfig", "/flushdns"],
            capture_output=True,
            text=True,
            errors="replace",
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    out = (p.stdout or p.stderr or "").strip()
    if p.returncode != 0 or "elevaci" in out.lower() or "elevation" in out.lower():
        return {
            "status": "error",
            "message": "Vaciar la caché DNS requiere permisos de Administrador en Windows.",
            "output": out,
        }
    return {
        "status": "ok",
        "message": "Caché de resolución DNS de Windows vaciada correctamente.",
        "output": out,
    }


@register_action(
    category="Diagnóstico del Sistema",
    description="Detecta cuál es el navegador web predeterminado configurado actualmente en Windows.",
    parameters={}
)
def sys_default_browser() -> Dict[str, Any]:
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"SOFTWARE\Microsoft\Windows\Shell\Associations\UrlAssociations\http\UserChoice") as key:
            prog_id, _ = winreg.QueryValueEx(key, "ProgId")
            browser_map = {
                "ChromeHTML": "Google Chrome",
                "MSEdgeHTM": "Microsoft Edge",
                "FirefoxURL": "Mozilla Firefox",
                "BraveHTML": "Brave Browser",
                "OperaStable": "Opera"
            }
            name = browser_map.get(prog_id, prog_id)
            return {"status": "ok", "navegador_predeterminado": name, "prog_id": prog_id}
    except Exception as e:
        return {"status": "error", "message": f"No se pudo consultar el navegador predeterminado: {str(e)}"}


@register_action(
    category="Diagnóstico del Sistema",
    description="Limpia los archivos temporales obsoletos acumulados en la carpeta TEMP del usuario para liberar espacio en disco.",
    parameters={}
)
def sys_clean_temp_files() -> Dict[str, Any]:
    temp_dir = Path(os.environ.get("TEMP", os.path.expanduser("~\\AppData\\Local\\Temp")))
    deleted_files = 0
    deleted_bytes = 0
    
    if temp_dir.exists():
        for root, dirs, files in os.walk(temp_dir):
            for f in files:
                fp = Path(root) / f
                try:
                    size = fp.stat().st_size
                    fp.unlink()
                    deleted_files += 1
                    deleted_bytes += size
                except Exception:
                    pass
                    
    mb_freed = deleted_bytes / (1024 * 1024)
    return {
        "status": "ok",
        "archivos_eliminados": deleted_files,
        "espacio_liberado_mb": f"{mb_freed:.2f} MB",
        "carpeta_limpiada": str(temp_dir)
    }


@register_action(
    category="Diagnóstico del Sistema",
    description="Muestra la resolución, frecuencia de refresco (Hz) y número de pantallas/monitores conectados a tu equipo.",
    parameters={}
)
def screen_display_info() -> Dict[str, Any]:
    import ctypes
    user32 = ctypes.windll.user32
    w = user32.GetSystemMetrics(0) # SM_CXSCREEN
    h = user32.GetSystemMetrics(1) # SM_CYSCREEN
    monitors_count = user32.GetSystemMetrics(80) # SM_CMONITORS
    
    return {
        "status": "ok",
        "resolucion_pantalla_principal": f"{w}x{h}",
        "total_monitores": max(monitors_count, 1)
    }


# ==============================================================================
# CATEGORÍA 8: REDES Y HERRAMIENTAS WEB (4 Acciones)
# ==============================================================================

@register_action(
    category="Redes y Conectividad",
    description="Realiza un ping a un servidor o IP para medir la latencia media y comprobar la estabilidad de tu conexión.",
    parameters={
        "host": "Dominio o IP a comprobar (default '1.1.1.1' o 'google.com')",
        "count": "Número de paquetes de prueba (default 4)"
    }
)
def net_ping_host(host: str = "1.1.1.1", count: int = 4) -> Dict[str, Any]:
    h = host.strip() or "1.1.1.1"
    n = min(max(int(count), 1), 10)
    try:
        p = subprocess.run(["ping", "-n", str(n), h], capture_output=True, text=True, errors="replace", timeout=12)
        out = p.stdout or ""
        loss_match = re.search(r"(\d+)%\s*perdidos|(\d+)%\s*loss", out, re.I)
        avg_match = re.search(r"Media\s*=\s*(\d+)ms|Average\s*=\s*(\d+)ms", out, re.I)

        loss = (loss_match.group(1) or loss_match.group(2)) if loss_match else "0"
        avg = (avg_match.group(1) or avg_match.group(2)) if avg_match else "Desconocido"

        return {
            "status": "ok" if p.returncode == 0 else "error",
            "host": h,
            "latencia_media_ms": f"{avg} ms",
            "paquetes_perdidos": f"{loss}%",
            "exito": p.returncode == 0,
            "salida_completa": out.strip()
        }
    except Exception as e:
        return {"status": "error", "host": h, "message": f"Error haciendo ping a '{h}': {str(e)}"}


@register_action(
    category="Redes y Conectividad",
    description="Comprueba si una página web está online y funcionando, midiendo su código de respuesta HTTP (200, 404, 500) y tiempo de carga.",
    parameters={"url": "Dirección web a verificar (ej: 'https://github.com', 'google.com')"}
)
def net_check_website_online(url: str) -> Dict[str, Any]:
    u = url.strip()
    if not u.startswith(("http://", "https://")):
        u = "https://" + u
        
    start = time.time()
    try:
        req = urllib.request.Request(u, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=8) as r:
            duration_ms = int((time.time() - start) * 1000)
            return {
                "status": "ok",
                "online": True,
                "codigo_http": r.status,
                "tiempo_respuesta_ms": f"{duration_ms} ms",
                "url_final": r.geturl()
            }
    except urllib.error.HTTPError as he:
        return {"status": "ok", "online": False, "codigo_http": he.code, "error": he.reason}
    except Exception as e:
        return {"status": "error", "online": False, "message": f"No se pudo conectar a '{u}': {str(e)}"}


@register_action(
    category="Redes y Conectividad",
    description="Expande un enlace acortado (ej: bit.ly, tinyurl, t.co) para ver su destino real antes de abrirlo.",
    parameters={"short_url": "Enlace acortado"}
)
def net_url_expand_shortener(short_url: str) -> Dict[str, Any]:
    u = short_url.strip()
    if not u.startswith(("http://", "https://")):
        u = "https://" + u
        
    try:
        req = urllib.request.Request(u, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=6) as response:
            final_url = response.geturl()
            return {
                "status": "ok",
                "url_original": short_url,
                "url_destino_real": final_url,
                "es_redireccion": final_url != u
            }
    except Exception as e:
        return {"status": "error", "message": f"Error al expandir URL: {str(e)}"}


# ==============================================================================
# CATEGORÍA 9: HERRAMIENTAS DE TEXTO Y DATOS (4 Acciones)
# ==============================================================================

@register_action(
    category="Productividad de Texto",
    description="Calcula estadísticas detalladas de un texto: cantidad de palabras, caracteres con y sin espacios, frases, párrafos y tiempo estimado de lectura.",
    parameters={"text": "Texto a analizar"}
)
def text_word_stats(text: str) -> Dict[str, Any]:
    raw = text or ""
    words = raw.split()
    chars_with_spaces = len(raw)
    chars_no_spaces = len(raw.replace(" ", "").replace("\n", "").replace("\t", ""))
    paragraphs = len([p for p in raw.split("\n\n") if p.strip()])
    sentences = len(re.findall(r'[\.\?\!]+', raw))
    reading_time_min = round(len(words) / 200, 2)
    
    return {
        "status": "ok",
        "total_palabras": len(words),
        "caracteres_con_espacios": chars_with_spaces,
        "caracteres_sin_espacios": chars_no_spaces,
        "parrafos": max(paragraphs, 1 if raw.strip() else 0),
        "oraciones": max(sentences, 1 if raw.strip() else 0),
        "tiempo_lectura_estimado": f"{reading_time_min} min (~200 palabras/min)"
    }


@register_action(
    category="Productividad de Texto",
    description="Compara dos bloques de texto y muestra un informe detallado con las diferencias línea por línea.",
    parameters={"text_a": "Primer texto original", "text_b": "Segundo texto modificado"}
)
def text_diff_compare(text_a: str, text_b: str) -> Dict[str, Any]:
    lines_a = text_a.splitlines(keepends=True)
    lines_b = text_b.splitlines(keepends=True)
    diff = list(difflib.unified_diff(lines_a, lines_b, fromfile="Texto_A", tofile="Texto_B"))
    
    return {
        "status": "ok",
        "son_identicos": text_a == text_b,
        "diferencias_lineas": len(diff),
        "diff_unificado": "".join(diff) if diff else "No hay diferencias entre ambos textos."
    }


@register_action(
    category="Datos y Criptografía",
    description="Genera hashes criptográficos (SHA256, MD5, SHA512 o SHA1) de cualquier texto o contraseña.",
    parameters={
        "text": "Texto a hashear",
        "algorithm": "Algoritmo: 'sha256', 'md5', 'sha512', 'sha1' (default 'sha256')"
    }
)
def data_hash_digest(text: str, algorithm: str = "sha256") -> Dict[str, Any]:
    import hashlib
    algo = algorithm.lower().strip()
    data = text.encode("utf-8")
    
    if algo == "md5": h = hashlib.md5(data)
    elif algo == "sha1": h = hashlib.sha1(data)
    elif algo == "sha512": h = hashlib.sha512(data)
    else:
        algo = "sha256"
        h = hashlib.sha256(data)
        
    return {
        "status": "ok",
        "algoritmo": algo.upper(),
        "hash": h.hexdigest(),
        "longitud_hash": len(h.hexdigest())
    }


@register_action(
    category="Datos y Criptografía",
    description="Genera identificadores universales únicos (UUID v4) aleatorios para desarrollo o bases de datos.",
    parameters={"quantity": "Cantidad de UUIDs a generar (máx 20, default 1)"}
)
def data_uuid_v4(quantity: int = 1) -> Dict[str, Any]:
    import uuid
    n = min(max(int(quantity), 1), 20)
    uuids = [str(uuid.uuid4()) for _ in range(n)]
    return {
        "status": "ok",
        "cantidad": n,
        "uuids": uuids,
        "primer_uuid": uuids[0]
    }


# ==============================================================================
# CATEGORÍA 10: MATEMÁTICAS Y CONVERSIÓN DE UNIDADES (2 Acciones)
# ==============================================================================

@register_action(
    category="Matemáticas y Cálculo",
    description="Evalúa fórmulas matemáticas avanzadas, raíces cuadradas, potencias, trigonometría y porcentajes de forma segura.",
    parameters={"expression": "Expresión matemática a evaluar (ej: 'sqrt(144) + 2^5', '(250 * 0.21) + 100', 'sin(pi/2)')"}
)
def math_evaluate(expression: str) -> Dict[str, Any]:
    raw = str(expression or "").replace("^", "**").replace("×", "*").replace("÷", "/").strip()
    if not raw or not re.match(r"^[0-9a-zA-Z_\s\+\-\*\/\(\)\.\,%]+$", raw) or "__" in raw:
        return {"status": "error", "message": "Expresión inválida o con caracteres no permitidos."}

    allowed = {
        "sqrt": math.sqrt, "sin": math.sin, "cos": math.cos, "tan": math.tan,
        "log": math.log, "log10": math.log10, "exp": math.exp,
        "pi": math.pi, "e": math.e, "abs": abs, "round": round
    }

    try:
        # Evaluación segura sin builtins ni acceso dunder
        val = eval(raw, {"__builtins__": None}, allowed)
        return {
            "status": "ok",
            "expresion": expression,
            "resultado": val
        }
    except Exception as e:
        return {"status": "error", "message": f"Error al calcular '{expression}': {str(e)}"}


@register_action(
    category="Matemáticas y Cálculo",
    description="Conversor universal de unidades físicas (longitud, peso, temperatura, datos informáticos).",
    parameters={
        "value": "Valor numérico a convertir",
        "from_unit": "Unidad origen (ej: 'km', 'millas', 'kg', 'libras', 'celsius', 'fahrenheit', 'MB', 'GB')",
        "to_unit": "Unidad destino (ej: 'millas', 'km', 'libras', 'kg', 'fahrenheit', 'celsius', 'GB', 'TB')"
    }
)
def math_unit_convert(value: float, from_unit: str, to_unit: str) -> Dict[str, Any]:
    v = float(value)
    u_from = from_unit.lower().strip().lstrip("°")
    u_to = to_unit.lower().strip().lstrip("°")

    res = None
    if u_from in ("km", "kilometros", "kilómetros") and u_to in ("millas", "mi", "miles"):
        res = v * 0.621371
    elif u_from in ("millas", "mi", "miles") and u_to in ("km", "kilometros", "kilómetros"):
        res = v * 1.60934
    elif u_from in ("kg", "kilos", "kilogramos") and u_to in ("libras", "lb", "lbs"):
        res = v * 2.20462
    elif u_from in ("libras", "lb", "lbs") and u_to in ("kg", "kilos", "kilogramos"):
        res = v * 0.453592
    elif u_from in ("celsius", "c") and u_to in ("fahrenheit", "f"):
        res = (v * 9 / 5) + 32
    elif u_from in ("fahrenheit", "f") and u_to in ("celsius", "c"):
        res = (v - 32) * 5 / 9
    elif u_from == "mb" and u_to == "gb":
        res = v / 1024
    elif u_from == "gb" and u_to == "mb":
        res = v * 1024
    elif u_from == "gb" and u_to == "tb":
        res = v / 1024
    elif u_from == "tb" and u_to == "gb":
        res = v * 1024
    elif u_from in ("m", "metros") and u_to in ("pies", "ft"):
        res = v * 3.28084
    elif u_from in ("pies", "ft") and u_to in ("m", "metros"):
        res = v / 3.28084

    if res is not None:
        return {
            "status": "ok",
            "valor_original": f"{v} {from_unit}",
            "resultado": f"{round(res, 4)} {to_unit}"
        }
    return {"status": "error", "message": f"Conversión no soportada entre '{from_unit}' y '{to_unit}'."}


# ==============================================================================
# CATEGORÍA 23: HARDWARE Y SENSORES DETALLADOS (8 Acciones)
# ==============================================================================

@register_action(
    category="Hardware y Sensores",
    description="Obtiene información detallada de la tarjeta gráfica (GPU): nombre, VRAM, versión de controlador y fabricante.",
    parameters={}
)
def hw_get_gpu_info() -> Dict[str, Any]:
    ps_cmd = "Get-CimInstance Win32_VideoController | Select-Object Name, AdapterRAM, DriverVersion, VideoProcessor, Status | ConvertTo-Json"
    res = subprocess.run(["powershell", "-NoProfile", "-Command", ps_cmd], capture_output=True, text=True, errors="replace")
    if res.returncode == 0 and res.stdout.strip():
        try:
            data = json.loads(res.stdout)
            gpus = [data] if isinstance(data, dict) else data
            results = []
            for g in gpus:
                ram_bytes = g.get("AdapterRAM") or 0
                ram_gb = round(ram_bytes / (1024**3), 2) if isinstance(ram_bytes, int) and ram_bytes > 0 else "N/A"
                results.append({
                    "name": g.get("Name"),
                    "vram_gb": ram_gb,
                    "driver_version": g.get("DriverVersion"),
                    "processor": g.get("VideoProcessor"),
                    "status": g.get("Status")
                })
            return {"status": "ok", "gpu_count": len(results), "gpus": results}
        except Exception:
            pass
    return {"status": "error", "message": "No se pudo obtener información de la GPU."}


@register_action(
    category="Hardware y Sensores",
    description="Obtiene información de la placa base, fabricante, modelo y versión de BIOS.",
    parameters={}
)
def hw_get_motherboard_bios() -> Dict[str, Any]:
    ps_cmd = """
    $mb = Get-CimInstance Win32_BaseBoard | Select-Object Manufacturer, Product, SerialNumber
    $bios = Get-CimInstance Win32_BIOS | Select-Object Manufacturer, SMBIOSBIOSVersion, ReleaseDate
    [PSCustomObject]@{
        MotherboardManufacturer = $mb.Manufacturer
        MotherboardModel = $mb.Product
        MotherboardSerial = $mb.SerialNumber
        BiosVendor = $bios.Manufacturer
        BiosVersion = $bios.SMBIOSBIOSVersion
        BiosReleaseDate = $bios.ReleaseDate
    } | ConvertTo-Json
    """
    res = subprocess.run(["powershell", "-NoProfile", "-Command", ps_cmd], capture_output=True, text=True, errors="replace")
    if res.returncode == 0 and res.stdout.strip():
        try:
            data = json.loads(res.stdout)
            return {"status": "ok", "hardware": data}
        except Exception as e:
            return {"status": "error", "message": str(e)}
    return {"status": "error", "message": res.stderr.strip() or "Error al consultar placa base."}


@register_action(
    category="Hardware y Sensores",
    description="Detalle de cada ranura (slot) de memoria RAM instalada: capacidad, velocidad en MHz y fabricante.",
    parameters={}
)
def hw_get_ram_slots() -> Dict[str, Any]:
    ps_cmd = "Get-CimInstance Win32_PhysicalMemory | Select-Object BankLabel, DeviceLocator, Capacity, Speed, Manufacturer, PartNumber | ConvertTo-Json"
    res = subprocess.run(["powershell", "-NoProfile", "-Command", ps_cmd], capture_output=True, text=True, errors="replace")
    if res.returncode == 0 and res.stdout.strip():
        try:
            data = json.loads(res.stdout)
            slots = [data] if isinstance(data, dict) else data
            results = []
            total_capacity = 0
            for s in slots:
                cap_bytes = int(s.get("Capacity") or 0)
                total_capacity += cap_bytes
                results.append({
                    "slot": s.get("DeviceLocator") or s.get("BankLabel"),
                    "capacity_gb": round(cap_bytes / (1024**3), 1),
                    "speed_mhz": s.get("Speed"),
                    "manufacturer": str(s.get("Manufacturer")).strip(),
                    "part_number": str(s.get("PartNumber")).strip()
                })
            return {
                "status": "ok",
                "total_installed_ram_gb": round(total_capacity / (1024**3), 1),
                "total_modules": len(results),
                "slots": results
            }
        except Exception as e:
            return {"status": "error", "message": str(e)}
    return {"status": "error", "message": "No se pudo obtener información de memoria física."}


@register_action(
    category="Hardware y Sensores",
    description="Estado de salud, modelo, número de serie e interfaz de discos de almacenamiento (SSD/HDD).",
    parameters={}
)
def hw_get_storage_smart() -> Dict[str, Any]:
    ps_cmd = "Get-PhysicalDisk | Select-Object DeviceId, FriendlyName, MediaType, BusType, Size, OperationalStatus, HealthStatus | ConvertTo-Json"
    res = subprocess.run(["powershell", "-NoProfile", "-Command", ps_cmd], capture_output=True, text=True, errors="replace")
    if res.returncode == 0 and res.stdout.strip():
        try:
            data = json.loads(res.stdout)
            disks = [data] if isinstance(data, dict) else data
            results = []
            for d in disks:
                size_bytes = int(d.get("Size") or 0)
                results.append({
                    "id": d.get("DeviceId"),
                    "name": d.get("FriendlyName"),
                    "type": d.get("MediaType"),
                    "interface": d.get("BusType"),
                    "size_gb": round(size_bytes / (1024**3), 1),
                    "health": d.get("HealthStatus"),
                    "status": d.get("OperationalStatus")
                })
            return {"status": "ok", "disk_count": len(results), "disks": results}
        except Exception as e:
            return {"status": "error", "message": str(e)}
    return {"status": "error", "message": "No se pudo consultar información de discos físicos."}


@register_action(
    category="Hardware y Sensores",
    description="Lista todos los dispositivos USB conectados actualmente al equipo.",
    parameters={}
)
def hw_get_connected_devices() -> Dict[str, Any]:
    ps_cmd = "Get-PnpDevice -PresentOnly | Where-Object { $_.InstanceId -like '*USB*' } | Select-Object FriendlyName, Class, Status, InstanceId | ConvertTo-Json"
    res = subprocess.run(["powershell", "-NoProfile", "-Command", ps_cmd], capture_output=True, text=True, errors="replace")
    if res.returncode == 0 and res.stdout.strip():
        try:
            data = json.loads(res.stdout)
            devs = [data] if isinstance(data, dict) else data
            items = []
            for d in devs:
                name = d.get("FriendlyName")
                if name:
                    items.append({
                        "name": name,
                        "class": d.get("Class"),
                        "status": d.get("Status")
                    })
            return {"status": "ok", "total_usb_devices": len(items), "devices": items[:25]}
        except Exception as e:
            return {"status": "error", "message": str(e)}
    return {"status": "error", "message": "No se pudieron enumerar dispositivos USB."}


@register_action(
    category="Hardware y Sensores",
    description="Lista todos los dispositivos de audio instalados (altavoces, micrófonos, auriculares).",
    parameters={}
)
def hw_get_audio_devices() -> Dict[str, Any]:
    ps_cmd = "Get-CimInstance Win32_SoundDevice | Select-Object Name, Manufacturer, Status | ConvertTo-Json"
    res = subprocess.run(["powershell", "-NoProfile", "-Command", ps_cmd], capture_output=True, text=True, errors="replace")
    if res.returncode == 0 and res.stdout.strip():
        try:
            data = json.loads(res.stdout)
            devs = [data] if isinstance(data, dict) else data
            return {"status": "ok", "count": len(devs), "audio_devices": devs}
        except Exception as e:
            return {"status": "error", "message": str(e)}
    return {"status": "error", "message": "No se pudieron consultar dispositivos de audio."}


@register_action(
    category="Hardware y Sensores",
    description="Lista las impresoras configuradas en Windows y cuál es la predeterminada.",
    parameters={}
)
def hw_get_printers() -> Dict[str, Any]:
    ps_cmd = "Get-CimInstance Win32_Printer | Select-Object Name, Default, PortName, PrinterStatus | ConvertTo-Json"
    res = subprocess.run(["powershell", "-NoProfile", "-Command", ps_cmd], capture_output=True, text=True, errors="replace")
    if res.returncode == 0 and res.stdout.strip():
        try:
            data = json.loads(res.stdout)
            printers = [data] if isinstance(data, dict) else data
            return {"status": "ok", "total_printers": len(printers), "printers": printers}
        except Exception as e:
            return {"status": "error", "message": str(e)}
    return {"status": "error", "message": "No se pudieron consultar impresoras."}


@register_action(
    category="Hardware y Sensores",
    description="Velocidad de enlace negociada (Link Speed en Mbps/Gbps) de las tarjetas de red físicas y virtuales.",
    parameters={}
)
def hw_get_network_adapters_speed() -> Dict[str, Any]:
    ps_cmd = "Get-NetAdapter | Select-Object Name, InterfaceDescription, Status, LinkSpeed | ConvertTo-Json"
    res = subprocess.run(["powershell", "-NoProfile", "-Command", ps_cmd], capture_output=True, text=True, errors="replace")
    if res.returncode == 0 and res.stdout.strip():
        try:
            data = json.loads(res.stdout)
            adapters = [data] if isinstance(data, dict) else data
            return {"status": "ok", "adapters": adapters}
        except Exception as e:
            return {"status": "error", "message": str(e)}
    return {"status": "error", "message": "No se pudieron consultar adaptadores de red."}


# ==============================================================================
# CATEGORÍA 24: CONTROL DE VERSIONES GIT LOCAL (8 Acciones)
# ==============================================================================

def _find_git_exe() -> Optional[str]:
    git_exe = shutil.which("git")
    if git_exe:
        return git_exe
    candidates = [
        Path(r"C:\Program Files\Git\cmd\git.exe"),
        Path(r"C:\Program Files (x86)\Git\cmd\git.exe"),
        Path.home() / "AppData" / "Local" / "Programs" / "Git" / "cmd" / "git.exe",
    ]
    for c in candidates:
        if c.exists():
            return str(c)
    return None


def _run_git_cmd(repo_path: str, args: List[str]) -> subprocess.CompletedProcess:
    r_path = _resolve_path(repo_path)
    git_exe = _find_git_exe()
    if not git_exe:
        return subprocess.CompletedProcess(
            args=["git"] + args,
            returncode=127,
            stdout="",
            stderr="Git no está instalado o no se encuentra en el PATH.",
        )
    if not r_path.exists() or not r_path.is_dir():
        return subprocess.CompletedProcess(
            args=[git_exe] + args,
            returncode=1,
            stdout="",
            stderr=f"La carpeta '{repo_path}' no existe.",
        )
    cmd = [git_exe] + args
    try:
        return subprocess.run(cmd, cwd=str(r_path), capture_output=True, text=True, errors="replace", timeout=30)
    except Exception as e:
        return subprocess.CompletedProcess(args=cmd, returncode=1, stdout="", stderr=str(e))


@register_action(
    category="Git y DevOps",
    description="Consulta el estado actual de un repositorio Git (rama, archivos modificados, pendientes).",
    parameters={"repo_path": "Ruta de la carpeta del repositorio Git (default '.' o ruta de proyecto)"}
)
def git_status(repo_path: str = ".") -> Dict[str, Any]:
    res = _run_git_cmd(repo_path, ["status", "--porcelain", "-b"])
    if res.returncode != 0:
        return {"status": "error", "message": res.stderr.strip() or "No es un repositorio Git válido o no está instalado."}
    
    lines = res.stdout.strip().splitlines()
    branch_line = lines[0] if lines else "## Desconocido"
    changes = lines[1:] if len(lines) > 1 else []
    return {
        "status": "ok",
        "branch_info": branch_line.replace("## ", ""),
        "total_modified_files": len(changes),
        "changes": changes[:30]
    }


@register_action(
    category="Git y DevOps",
    description="Obtiene los últimos N commits de un repositorio con hash, autor, fecha y mensaje.",
    parameters={"repo_path": "Ruta del repositorio Git", "count": "Número de commits a mostrar (default 5)"}
)
def git_log(repo_path: str = ".", count: int = 5) -> Dict[str, Any]:
    n = max(1, min(30, int(count)))
    res = _run_git_cmd(repo_path, ["log", f"-n{n}", "--pretty=format:%h|%an|%ar|%s"])
    if res.returncode != 0:
        return {"status": "error", "message": res.stderr.strip()}
    
    commits = []
    for line in res.stdout.strip().splitlines():
        parts = line.split("|", 3)
        if len(parts) == 4:
            commits.append({"hash": parts[0], "author": parts[1], "date": parts[2], "message": parts[3]})
    return {"status": "ok", "count": len(commits), "commits": commits}


@register_action(
    category="Git y DevOps",
    description="Muestra las diferencias (diff) de cambios locales no committeados.",
    parameters={"repo_path": "Ruta del repositorio Git"}
)
def git_diff(repo_path: str = ".") -> Dict[str, Any]:
    res = _run_git_cmd(repo_path, ["diff", "--stat"])
    if res.returncode != 0:
        return {"status": "error", "message": res.stderr.strip()}
    return {"status": "ok", "diff_stat": res.stdout.strip()}


@register_action(
    category="Git y DevOps",
    description="Realiza un commit en un repositorio Git agregando todos los cambios (`git add -A`).",
    parameters={"message": "Mensaje del commit", "repo_path": "Ruta del repositorio Git (default '.')"}
)
def git_commit(message: str, repo_path: str = ".") -> Dict[str, Any]:
    add_res = _run_git_cmd(repo_path, ["add", "-A"])
    if add_res.returncode != 0:
        return {"status": "error", "message": f"Error al añadir archivos: {add_res.stderr.strip()}"}
    
    commit_res = _run_git_cmd(repo_path, ["commit", "-m", message])
    if commit_res.returncode != 0:
        return {"status": "error", "message": commit_res.stderr.strip() or commit_res.stdout.strip()}
    return {"status": "ok", "message": f"Commit realizado con éxito: '{message}'", "output": commit_res.stdout.strip()}


@register_action(
    category="Git y DevOps",
    description="Lista todas las ramas locales y remotas de un repositorio Git.",
    parameters={"repo_path": "Ruta del repositorio Git"}
)
def git_branch_list(repo_path: str = ".") -> Dict[str, Any]:
    res = _run_git_cmd(repo_path, ["branch", "-a"])
    if res.returncode != 0:
        return {"status": "error", "message": res.stderr.strip()}
    branches = [b.strip() for b in res.stdout.splitlines() if b.strip()]
    return {"status": "ok", "branches": branches}


@register_action(
    category="Git y DevOps",
    description="Crea y/o cambia a una rama en un repositorio Git.",
    parameters={"branch_name": "Nombre de la rama", "create_new": "True para crearla si no existe (-b), default True", "repo_path": "Ruta del repositorio"}
)
def git_branch_create(branch_name: str, create_new: bool = True, repo_path: str = ".") -> Dict[str, Any]:
    args = ["checkout", "-b", branch_name] if create_new else ["checkout", branch_name]
    res = _run_git_cmd(repo_path, args)
    if res.returncode == 0:
        return {"status": "ok", "message": f"Cambiado a rama '{branch_name}'."}
    return {"status": "error", "message": res.stderr.strip() or res.stdout.strip()}


@register_action(
    category="Git y DevOps",
    description="Guarda o recupera cambios temporales en stash (`push` o `pop`).",
    parameters={"action_type": "'push' para guardar o 'pop' para recuperar (default 'push')", "repo_path": "Ruta del repositorio"}
)
def git_stash(action_type: str = "push", repo_path: str = ".") -> Dict[str, Any]:
    subcmd = "pop" if action_type.lower() == "pop" else "push"
    res = _run_git_cmd(repo_path, ["stash", subcmd])
    if res.returncode == 0:
        return {"status": "ok", "message": res.stdout.strip()}
    return {"status": "error", "message": res.stderr.strip()}


@register_action(
    category="Git y DevOps",
    description="Inicializa un nuevo repositorio Git vacío en una carpeta.",
    parameters={"target_dir": "Carpeta donde inicializar el repositorio"}
)
def git_init(target_dir: str) -> Dict[str, Any]:
    git_exe = _find_git_exe()
    if not git_exe:
        return {"status": "error", "message": "Git no está instalado o no se encuentra en el PATH."}
    p = _resolve_path(target_dir)
    p.mkdir(parents=True, exist_ok=True)
    try:
        res = subprocess.run([git_exe, "init"], cwd=str(p), capture_output=True, text=True, errors="replace", timeout=20)
        if res.returncode == 0:
            return {"status": "ok", "message": f"Repositorio Git inicializado en: {p}"}
        return {"status": "error", "message": res.stderr.strip() or res.stdout.strip()}
    except Exception as e:
        return {"status": "error", "message": f"No se pudo inicializar Git: {e}"}


# ==============================================================================
# CATEGORÍA 25: GESTIÓN DE PAQUETES Y HERRAMIENTAS DEV (8 Acciones)
# ==============================================================================

@register_action(
    category="Gestión de Paquetes",
    description="Lista todos los paquetes instalados en el entorno Python actual con sus versiones.",
    parameters={"filter_query": "Filtro opcional por nombre (default '')"}
)
def pkg_list_python_packages(filter_query: str = "") -> Dict[str, Any]:
    cmd = [sys.executable, "-m", "pip", "list", "--format=json"]
    res = subprocess.run(cmd, capture_output=True, text=True, errors="replace")
    if res.returncode != 0:
        return {"status": "error", "message": res.stderr.strip()}
    try:
        pkgs = json.loads(res.stdout)
        if filter_query:
            pkgs = [p for p in pkgs if filter_query.lower() in p.get("name", "").lower()]
        return {"status": "ok", "count": len(pkgs), "packages": pkgs[:50]}
    except Exception as e:
        return {"status": "error", "message": str(e)}


@register_action(
    category="Gestión de Paquetes",
    description="Comprueba qué paquetes de Python tienen actualizaciones pendientes.",
    parameters={}
)
def pkg_check_outdated_python() -> Dict[str, Any]:
    cmd = [sys.executable, "-m", "pip", "list", "--outdated", "--format=json"]
    res = subprocess.run(cmd, capture_output=True, text=True, errors="replace")
    if res.returncode != 0:
        return {"status": "error", "message": res.stderr.strip()}
    try:
        pkgs = json.loads(res.stdout)
        return {"status": "ok", "outdated_count": len(pkgs), "packages": pkgs}
    except Exception:
        return {"status": "ok", "outdated_count": 0, "packages": []}


@register_action(
    category="Gestión de Paquetes",
    description="Instala o actualiza un paquete en el entorno Python local usando pip.",
    parameters={"package_name": "Nombre del paquete (ej: 'httpx', 'rich')"}
)
def pkg_pip_install(package_name: str) -> Dict[str, Any]:
    clean_name = package_name.strip()
    if not clean_name or " " in clean_name and not clean_name.startswith(("-", "git+")):
        clean_name = clean_name.split()[0]
    cmd = [sys.executable, "-m", "pip", "install", clean_name]
    res = subprocess.run(cmd, capture_output=True, text=True, errors="replace", timeout=60)
    if res.returncode == 0:
        return {"status": "ok", "message": f"Paquete '{package_name}' instalado/actualizado con éxito."}
    return {"status": "error", "message": res.stderr.strip() or res.stdout.strip()}


@register_action(
    category="Gestión de Paquetes",
    description="Desinstala un paquete del entorno Python local usando pip.",
    parameters={"package_name": "Nombre del paquete a desinstalar"}
)
def pkg_pip_uninstall(package_name: str) -> Dict[str, Any]:
    cmd = [sys.executable, "-m", "pip", "uninstall", "-y", package_name.strip()]
    res = subprocess.run(cmd, capture_output=True, text=True, errors="replace")
    if res.returncode == 0:
        return {"status": "ok", "message": f"Paquete '{package_name}' desinstalado."}
    return {"status": "error", "message": res.stderr.strip()}


@register_action(
    category="Gestión de Paquetes",
    description="Encuentra la ruta absoluta de un ejecutable en las variables de entorno PATH (where.exe).",
    parameters={"executable_name": "Nombre del comando o ejecutable (ej: 'git', 'node', 'python')"}
)
def pkg_which_executable(executable_name: str) -> Dict[str, Any]:
    cmd = ["where.exe", executable_name]
    res = subprocess.run(cmd, capture_output=True, text=True, errors="replace")
    if res.returncode == 0 and res.stdout.strip():
        paths = [p.strip() for p in res.stdout.splitlines() if p.strip()]
        return {"status": "ok", "executable": executable_name, "paths": paths}
    return {"status": "error", "message": f"'{executable_name}' no se encontró en el PATH del sistema."}


@register_action(
    category="Gestión de Paquetes",
    description="Verifica si Node.js y npm están instalados y devuelve sus versiones.",
    parameters={}
)
def pkg_node_npm_version() -> Dict[str, Any]:
    try:
        node_res = subprocess.run(["node", "-v"], capture_output=True, text=True, errors="replace")
        node_v = node_res.stdout.strip() if node_res.returncode == 0 else "No disponible"
        node_ok = node_res.returncode == 0
    except Exception:
        node_v = "No instalado"
        node_ok = False

    try:
        npm_res = subprocess.run(["npm", "-v"], capture_output=True, text=True, errors="replace")
        npm_v = npm_res.stdout.strip() if npm_res.returncode == 0 else "No disponible"
        npm_ok = npm_res.returncode == 0
    except Exception:
        npm_v = "No instalado"
        npm_ok = False

    return {
        "status": "ok",
        "node_installed": node_ok,
        "node_version": node_v,
        "npm_installed": npm_ok,
        "npm_version": npm_v
    }


@register_action(
    category="Gestión de Paquetes",
    description="Busca programas y aplicaciones en el repositorio oficial de Windows Package Manager (winget).",
    parameters={"query": "Nombre o palabra clave del programa a buscar (ej: 'vlc', 'blender', 'vscode')"}
)
def pkg_winget_search(query: str) -> Dict[str, Any]:
    try:
        cmd = ["winget", "search", query, "--accept-source-agreements"]
        res = subprocess.run(cmd, capture_output=True, text=True, errors="replace", timeout=30)
        lines = [l.strip() for l in res.stdout.splitlines() if l.strip()]
        if res.returncode != 0 and not lines:
            return {"status": "error", "message": res.stderr.strip() or f"No se encontraron resultados para '{query}'."}
        return {"status": "ok", "query": query, "results": lines[:25]}
    except FileNotFoundError:
        return {"status": "error", "message": "winget no está instalado o disponible en el PATH."}
    except subprocess.TimeoutExpired:
        return {"status": "error", "message": f"Tiempo agotado buscando '{query}' en winget."}
    except Exception as e:
        return {"status": "error", "message": f"Error ejecutando winget search: {e}"}


@register_action(
    category="Gestión de Paquetes",
    description="Lista aplicaciones instaladas reconocidas por el gestor winget de Windows.",
    parameters={"filter_name": "Filtro opcional por nombre (default '')"}
)
def pkg_winget_list(filter_name: str = "") -> Dict[str, Any]:
    try:
        cmd = ["winget", "list"]
        if filter_name:
            cmd.append(filter_name)
        res = subprocess.run(cmd, capture_output=True, text=True, errors="replace", timeout=30)
        lines = [l.strip() for l in res.stdout.splitlines() if l.strip()]
        if res.returncode != 0 and not lines:
            return {"status": "error", "message": res.stderr.strip() or "No se pudo listar paquetes con winget."}
        return {"status": "ok", "installed_apps": lines[:30]}
    except FileNotFoundError:
        return {"status": "error", "message": "winget no está instalado o disponible en el PATH."}
    except subprocess.TimeoutExpired:
        return {"status": "error", "message": "Tiempo agotado listando aplicaciones con winget."}
    except Exception as e:
        return {"status": "error", "message": f"Error ejecutando winget list: {e}"}


# ==============================================================================
# CATEGORÍA 26: AUTOMATIZACIÓN WEB & WEBHOOKS (8 Acciones)
# ==============================================================================

@register_action(
    category="Web y APIs",
    description="Cliente HTTP universal para hacer peticiones GET, POST, PUT, DELETE con cabeceras y JSON personalizado.",
    parameters={
        "url": "Dirección URL a consultar",
        "method": "Método HTTP ('GET', 'POST', 'PUT', 'DELETE', default 'GET')",
        "headers": "Diccionario de cabeceras HTTP opcional",
        "json_body": "Diccionario o string con cuerpo JSON (opcional)"
    }
)
def web_http_request(
    url: str,
    method: str = "GET",
    headers: Optional[Dict[str, str]] = None,
    json_body: Optional[Any] = None
) -> Dict[str, Any]:
    target = url if url.startswith(("http://", "https://")) else f"https://{url}"
    hdrs = headers or {}
    if "User-Agent" not in hdrs:
        hdrs["User-Agent"] = "AI-Desktop-Assistant/2.0"
        
    data_bytes = None
    if json_body is not None:
        if isinstance(json_body, (dict, list)):
            data_bytes = json.dumps(json_body).encode("utf-8")
        else:
            data_bytes = str(json_body).encode("utf-8")
        if "Content-Type" not in hdrs:
            hdrs["Content-Type"] = "application/json"
            
    req = urllib.request.Request(target, data=data_bytes, headers=hdrs, method=method.upper())
    start = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            elapsed = round((time.perf_counter() - start) * 1000, 1)
            raw_data = resp.read().decode("utf-8", errors="replace")
            try:
                parsed = json.loads(raw_data)
            except Exception:
                parsed = raw_data[:2000]
            return {
                "status": "ok",
                "status_code": resp.status,
                "latency_ms": elapsed,
                "response": parsed
            }
    except urllib.error.HTTPError as he:
        return {"status": "error", "status_code": he.code, "message": he.reason}
    except Exception as e:
        return {"status": "error", "message": str(e)}


@register_action(
    category="Web y APIs",
    description="Envía un mensaje o notificación enriquecida a un Webhook de Discord.",
    parameters={
        "webhook_url": "URL completa del Webhook de Discord",
        "content": "Texto del mensaje a enviar",
        "username": "Nombre con el que aparecerá el bot (opcional)"
    }
)
def web_discord_webhook(webhook_url: str, content: str, username: str = "AI Assistant") -> Dict[str, Any]:
    payload = {"content": content, "username": username}
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(webhook_url, data=data, headers={"Content-Type": "application/json", "User-Agent": "DiscordBot"})
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            return {"status": "ok", "message": "Mensaje enviado a Discord correctamente."}
    except Exception as e:
        return {"status": "error", "message": f"Fallo al enviar a Discord: {str(e)}"}


@register_action(
    category="Web y APIs",
    description="Envía un mensaje usando un Bot de Telegram a un chat o canal.",
    parameters={
        "bot_token": "Token del bot de Telegram (ej: 123456:ABC-DEF...)",
        "chat_id": "ID del chat o canal de Telegram",
        "text": "Mensaje a enviar"
    }
)
def web_telegram_message(bot_token: str, chat_id: str, text: str) -> Dict[str, Any]:
    url = f"https://api.telegram.org/bot{bot_token}/sendMessage"
    payload = {"chat_id": chat_id, "text": text, "parse_mode": "Markdown"}
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            return {"status": "ok", "message": "Mensaje enviado a Telegram."}
    except Exception as e:
        return {"status": "error", "message": f"Error Telegram: {str(e)}"}


@register_action(
    category="Web y APIs",
    description="Lee y parsea los últimos titulares y artículos de un Feed RSS o Atom (ej: periódicos, blogs, podcasts).",
    parameters={"feed_url": "URL del feed RSS", "limit": "Número de noticias a extraer (default 10)"}
)
def web_rss_feed_reader(feed_url: str, limit: int = 10) -> Dict[str, Any]:
    import xml.etree.ElementTree as ET
    target = feed_url if feed_url.startswith(("http://", "https://")) else f"https://{feed_url}"
    try:
        req = urllib.request.Request(target, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=12) as resp:
            xml_content = resp.read()
        root = ET.fromstring(xml_content)
        items = []
        lim = max(1, int(limit))
        for item in root.findall(".//item")[:lim]:
            title = item.findtext("title") or "Sin título"
            link = item.findtext("link") or ""
            pub = item.findtext("pubDate") or ""
            desc = (item.findtext("description") or "")[:200]
            items.append({"title": title.strip(), "link": link.strip(), "published": pub.strip(), "snippet": desc.strip()})
        if not items:
            for entry in root.findall(".//{http://www.w3.org/2005/Atom}entry")[:lim]:
                title = entry.findtext("{http://www.w3.org/2005/Atom}title") or "Sin título"
                items.append({"title": title.strip()})
        return {"status": "ok", "feed_url": target, "count": len(items), "articles": items}
    except Exception as e:
        return {"status": "error", "message": f"Error leyendo feed RSS: {e}"}


@register_action(
    category="Web y APIs",
    description="Comprueba la fecha de caducidad y días restantes del certificado SSL de un dominio.",
    parameters={"domain": "Nombre de dominio (ej: 'google.com', 'github.com')"}
)
def web_check_ssl_cert_expiry(domain: str) -> Dict[str, Any]:
    import datetime
    clean_domain = domain.replace("https://", "").replace("http://", "").split("/")[0].strip()
    try:
        ctx = ssl.create_default_context()
        with ctx.wrap_socket(socket.socket(), server_hostname=clean_domain) as s:
            s.settimeout(6.0)
            s.connect((clean_domain, 443))
            cert = s.getpeercert()
        expire_str = cert.get("notAfter")
        expire_dt = datetime.datetime.strptime(expire_str, "%b %d %H:%M:%S %Y %Z")
        remaining_days = (expire_dt - datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)).days
        return {
            "status": "ok",
            "domain": clean_domain,
            "expires_on": expire_str,
            "days_remaining": remaining_days,
            "is_valid": remaining_days > 0,
            "issuer": cert.get("issuer")
        }
    except Exception as e:
        return {"status": "error", "message": f"Error inspeccionando SSL de '{clean_domain}': {e}"}


@register_action(
    category="Web y APIs",
    description="Extrae metadatos OpenGraph (og:title, og:image, og:description) de una página web.",
    parameters={"url": "URL de la página"}
)
def web_extract_opengraph_tags(url: str) -> Dict[str, Any]:
    from bs4 import BeautifulSoup
    target = url if url.startswith(("http://", "https://")) else f"https://{url}"
    try:
        req = urllib.request.Request(target, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=10) as resp:
            soup = BeautifulSoup(resp.read(), "html.parser")
        og_data = {}
        for meta in soup.find_all("meta"):
            prop = meta.get("property") or meta.get("name")
            if prop and (prop.startswith("og:") or prop.startswith("twitter:")):
                og_data[prop] = meta.get("content", "")
        return {"status": "ok", "url": target, "metadata": og_data}
    except Exception as e:
        return {"status": "error", "message": f"Error extrayendo metadatos OpenGraph: {e}"}


@register_action(
    category="Web y APIs",
    description="Comprueba si una API o web tiene cabeceras CORS habilitadas.",
    parameters={"url": "URL del endpoint"}
)
def web_test_cors_headers(url: str) -> Dict[str, Any]:
    target = url if url.startswith(("http://", "https://")) else f"https://{url}"
    req = urllib.request.Request(target, headers={"Origin": "https://example.com", "User-Agent": "Mozilla/5.0"})
    try:
        with urllib.request.urlopen(req, timeout=8) as resp:
            headers = dict(resp.headers)
            cors_origin = headers.get("Access-Control-Allow-Origin")
            cors_methods = headers.get("Access-Control-Allow-Methods")
            return {
                "status": "ok",
                "url": target,
                "cors_enabled": cors_origin is not None,
                "allow_origin": cors_origin or "No configurado",
                "allow_methods": cors_methods or "No especificado"
            }
    except Exception as e:
        return {"status": "error", "message": str(e)}


@register_action(
    category="Web y APIs",
    description="Resuelve redirecciones y encuentra la URL final detrás de un enlace acortado (t.co, bit.ly, etc.).",
    parameters={"short_url": "Enlace acortado"}
)
def web_shorten_expand_url(short_url: str) -> Dict[str, Any]:
    target = short_url if short_url.startswith(("http://", "https://")) else f"https://{short_url}"
    req = urllib.request.Request(target, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=10) as resp:
        final_url = resp.geturl()
    return {"status": "ok", "original": target, "final_url": final_url, "was_redirected": target != final_url}


# ==============================================================================
# CATEGORÍA 27: AUDIO, SINTETIZADOR Y SONIDO AVANZADO (6 Acciones)
# ==============================================================================

@register_action(
    category="Audio y Sonido",
    description="Reproduce un archivo de audio local (.mp3, .wav) en segundo plano.",
    parameters={"file_path": "Ruta del archivo de audio a reproducir"}
)
def snd_play_audio_file(file_path: str) -> Dict[str, Any]:
    p = _resolve_path(file_path)
    if not p.exists() or not p.is_file():
        return {"status": "error", "message": f"El archivo '{file_path}' no existe."}
        
    ps_cmd = f"""
    Add-Type -AssemblyName presentationCore
    $mediaPlayer = New-Object system.windows.media.mediaplayer
    $mediaPlayer.open('{p}')
    $mediaPlayer.Play()
    Start-Sleep 5
    """
    subprocess.Popen(["powershell", "-NoProfile", "-Command", ps_cmd])
    return {"status": "ok", "message": f"Reproduciendo: {p.name}", "file": str(p)}


@register_action(
    category="Audio y Sonido",
    description="Detiene todas las reproducciones de audio de PowerShell y sistema.",
    parameters={}
)
def snd_stop_all_audio() -> Dict[str, Any]:
    try:
        return dispatch_media_action("stop")
    except Exception as e:
        return {"status": "error", "message": f"No se pudo detener la reproducción multimedia: {e}"}


@register_action(
    category="Audio y Sonido",
    description="Genera y guarda un tono puro en formato WAV a una frecuencia (Hz) y duración dada.",
    parameters={"frequency_hz": "Frecuencia en Hertz (default 440 para La/A4)", "duration_sec": "Duración en segundos (default 2)"}
)
def snd_generate_tone(frequency_hz: int = 440, duration_sec: float = 2.0) -> Dict[str, Any]:
    import wave
    import math
    out_p = DESKTOP_DIR / f"tone_{frequency_hz}Hz.wav"
    sample_rate = 44100
    num_samples = int(sample_rate * float(duration_sec))
    
    with wave.open(str(out_p), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(sample_rate)
        for i in range(num_samples):
            val = int(32767.0 * 0.5 * math.sin(2.0 * math.pi * float(frequency_hz) * (i / sample_rate)))
            wav.writeframes(val.to_bytes(2, byteorder="little", signed=True))
            
    return {"status": "ok", "frequency": frequency_hz, "duration": duration_sec, "saved_path": str(out_p)}


@register_action(
    category="Audio y Sonido",
    description="Lista los sonidos de eventos nativos integrados en Windows.",
    parameters={}
)
def snd_list_system_sounds() -> Dict[str, Any]:
    sounds = ["Asterisk", "Beep", "Exclamation", "Hand", "Question"]
    return {"status": "ok", "system_sounds": sounds}


@register_action(
    category="Audio y Sonido",
    description="Reproduce un sonido de evento nativo de Windows (Asterisk, Beep, Exclamation, Hand, Question).",
    parameters={"sound_name": "Nombre del sonido ('Asterisk', 'Beep', 'Exclamation', 'Hand', 'Question')"}
)
def snd_play_system_event_sound(sound_name: str = "Asterisk") -> Dict[str, Any]:
    import winsound
    snd_map = {
        "asterisk": winsound.MB_ICONASTERISK,
        "exclamation": winsound.MB_ICONEXCLAMATION,
        "hand": winsound.MB_ICONHAND,
        "question": winsound.MB_ICONQUESTION,
        "beep": -1
    }
    snd_type = snd_map.get(sound_name.lower().strip(), winsound.MB_ICONASTERISK)
    winsound.MessageBeep(snd_type)
    return {"status": "ok", "played_sound": sound_name}


@register_action(
    category="Audio y Sonido",
    description="Graba audio desde el micrófono predeterminado durante N segundos y lo guarda en un archivo WAV.",
    parameters={"duration_sec": "Segundos a grabar (default 5, max 30)", "output_filename": "Nombre del archivo .wav"}
)
def snd_record_mic_to_file(duration_sec: int = 5, output_filename: str = "grabacion.wav") -> Dict[str, Any]:
    import wave
    sec = max(1, min(30, int(duration_sec)))
    out_p = DESKTOP_DIR / (output_filename if output_filename.endswith(".wav") else f"{output_filename}.wav")

    try:
        import numpy as np
        import sounddevice as sd

        sr_hz = 16000
        rec = sd.rec(int(sec * sr_hz), samplerate=sr_hz, channels=1, dtype="int16")
        sd.wait()
        with wave.open(str(out_p), "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(sr_hz)
            wf.writeframes(rec.astype(np.int16).tobytes())
        return {"status": "ok", "message": f"Grabación completada ({sec}s)", "saved_path": str(out_p)}
    except Exception as e_sd:
        try:
            import speech_recognition as sr
            r = sr.Recognizer()
            with sr.Microphone() as source:
                r.adjust_for_ambient_noise(source, duration=0.5)
                audio = r.record(source, duration=sec)
            with open(out_p, "wb") as f:
                f.write(audio.get_wav_data())
            return {"status": "ok", "message": f"Grabación completada ({sec}s)", "saved_path": str(out_p)}
        except Exception as e_sr:
            return {"status": "error", "message": f"Error al grabar del micrófono: {e_sd} | {e_sr}"}


# ==============================================================================
# CATEGORÍA 28: POWERSHELL & REGISTRO DE WINDOWS AVANZADO (8 Acciones)
# ==============================================================================

@register_action(
    category="Sistema Windows",
    description="Ejecuta un script o comando de PowerShell de forma segura con captura limpia de salida.",
    parameters={"script_text": "Código PowerShell a ejecutar"}
)
def ps_run_script_safe(script_text: str) -> Dict[str, Any]:
    res = subprocess.run(["powershell", "-NoProfile", "-Command", script_text], capture_output=True, text=True, errors="replace", timeout=25)
    return {
        "status": "ok" if res.returncode == 0 else "error",
        "return_code": res.returncode,
        "stdout": res.stdout.strip(),
        "stderr": res.stderr.strip()
    }


@register_action(
    category="Sistema Windows",
    description="Lee un valor del Registro de Windows (HKCU o HKLM).",
    parameters={"root_key": "'HKCU' o 'HKLM'", "sub_key": "Ruta de la clave", "value_name": "Nombre del valor a leer"}
)
def reg_read_key(root_key: str, sub_key: str, value_name: str) -> Dict[str, Any]:
    import winreg
    hkey = winreg.HKEY_CURRENT_USER if root_key.upper() == "HKCU" else winreg.HKEY_LOCAL_MACHINE
    try:
        with winreg.OpenKey(hkey, sub_key, 0, winreg.KEY_READ) as key:
            val, v_type = winreg.QueryValueEx(key, value_name)
            return {"status": "ok", "value": val, "type": v_type}
    except Exception as e:
        return {"status": "error", "message": str(e)}


@register_action(
    category="Sistema Windows",
    description="Escribe o modifica un valor de cadena en el Registro de Windows del usuario (HKCU).",
    parameters={"sub_key": "Ruta de la clave", "value_name": "Nombre del valor", "value_data": "Contenido de texto"}
)
def reg_write_string(sub_key: str, value_name: str, value_data: str) -> Dict[str, Any]:
    import winreg
    try:
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, sub_key) as key:
            winreg.SetValueEx(key, value_name, 0, winreg.REG_SZ, value_data)
        return {"status": "ok", "message": f"Valor '{value_name}' establecido con éxito en HKCU\\{sub_key}"}
    except Exception as e:
        return {"status": "error", "message": str(e)}


@register_action(
    category="Sistema Windows",
    description="Elimina un valor del Registro de Windows en HKCU.",
    parameters={"sub_key": "Ruta de la clave", "value_name": "Nombre del valor a eliminar"}
)
def reg_delete_value(sub_key: str, value_name: str) -> Dict[str, Any]:
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, sub_key, 0, winreg.KEY_SET_VALUE) as key:
            winreg.DeleteValue(key, value_name)
        return {"status": "ok", "message": f"Valor '{value_name}' eliminado."}
    except Exception as e:
        return {"status": "error", "message": str(e)}


@register_action(
    category="Sistema Windows",
    description="Genera el informe oficial de batería y ciclos de Windows (powercfg /batteryreport) en HTML.",
    parameters={}
)
def sys_battery_report_generate() -> Dict[str, Any]:
    out_p = DESKTOP_DIR / "battery_report.html"
    cmd = ["powercfg", "/batteryreport", "/output", str(out_p)]
    res = subprocess.run(cmd, capture_output=True, text=True, errors="replace")
    if res.returncode == 0 and out_p.exists():
        return {"status": "ok", "message": f"Informe de batería generado en: {out_p}", "report_path": str(out_p)}
    return {"status": "error", "message": res.stderr.strip() or "No se pudo generar informe (posiblemente un PC de sobremesa sin batería)."}


@register_action(
    category="Sistema Windows",
    description="Genera un informe detallado de consumo y eficiencia energética (powercfg /energy).",
    parameters={"duration_sec": "Segundos de análisis (default 5)"}
)
def sys_energy_report_generate(duration_sec: int = 5) -> Dict[str, Any]:
    out_p = DESKTOP_DIR / "energy_report.html"
    cmd = ["powercfg", "/energy", "/duration", str(duration_sec), "/output", str(out_p)]
    res = subprocess.run(cmd, capture_output=True, text=True, errors="replace")
    if out_p.exists():
        return {"status": "ok", "message": f"Informe energético generado en: {out_p}", "report_path": str(out_p)}
    return {"status": "error", "message": res.stderr.strip() or "Requiere permisos de administrador para ejecutar powercfg /energy."}


@register_action(
    category="Sistema Windows",
    description="Lista todos los planes de energía disponibles en Windows (Equilibrado, Alto Rendimiento, etc.).",
    parameters={}
)
def sys_list_power_plans() -> Dict[str, Any]:
    res = subprocess.run(["powercfg", "/list"], capture_output=True, text=True, errors="replace")
    lines = [l.strip() for l in res.stdout.splitlines() if l.strip()]
    return {"status": "ok", "power_plans": lines}


@register_action(
    category="Sistema Windows",
    description="Cambia el plan de energía activo de Windows por su GUID.",
    parameters={"plan_guid": "GUID del plan de energía (ej: '381b4222-f694-41f0-9685-ff5bb260df2e' para Equilibrado)"}
)
def sys_set_power_plan(plan_guid: str) -> Dict[str, Any]:
    res = subprocess.run(["powercfg", "/setactive", plan_guid.strip()], capture_output=True, text=True, errors="replace")
    if res.returncode == 0:
        return {"status": "ok", "message": f"Plan de energía '{plan_guid}' activado."}
    return {"status": "error", "message": res.stderr.strip()}


# ==============================================================================
# CATEGORÍA 29: BÚSQUEDA AVANZADA & FORENSE LOCAL (8 Acciones)
# ==============================================================================

@register_action(
    category="Archivos y Búsqueda",
    description="Busca un patrón Regex dentro de todos los archivos de una carpeta (grep recursivo local).",
    parameters={"folder_path": "Carpeta a escanear", "regex_pattern": "Patrón de expresión regular a buscar"}
)
def search_regex_in_files(folder_path: str, regex_pattern: str) -> Dict[str, Any]:
    p = _resolve_path(folder_path)
    if not p.exists() or not p.is_dir():
        return {"status": "error", "message": f"La carpeta '{folder_path}' no existe."}
    try:
        pattern = re.compile(regex_pattern, re.IGNORECASE)
    except re.error as e:
        return {"status": "error", "message": f"Expresión regular inválida: {e}"}
    matches = []
    
    for root, _, files in os.walk(p, onerror=lambda e: None):
        for f in files:
            fp = Path(root) / f
            if fp.suffix.lower() in (".txt", ".py", ".json", ".csv", ".log", ".md", ".html", ".js", ".css", ".env"):
                try:
                    text = fp.read_text(encoding="utf-8", errors="ignore")
                    for line_num, line in enumerate(text.splitlines(), start=1):
                        if pattern.search(line):
                            matches.append({
                                "file": str(fp),
                                "line": line_num,
                                "content": line.strip()[:140]
                            })
                            if len(matches) >= 40:
                                return {"status": "ok", "total_matches": len(matches), "matches": matches}
                except Exception:
                    continue
                    
    return {"status": "ok", "total_matches": len(matches), "matches": matches}


@register_action(
    category="Archivos y Búsqueda",
    description="Encuentra los archivos más pesados (> N MB) en una carpeta para liberar espacio en disco.",
    parameters={"folder_path": "Carpeta a inspeccionar", "min_size_mb": "Tamaño mínimo en MB (default 50)", "limit": "Máximo de resultados (default 20)"}
)
def search_find_large_files(folder_path: str, min_size_mb: int = 50, limit: int = 20) -> Dict[str, Any]:
    p = _resolve_path(folder_path)
    if not p.exists() or not p.is_dir():
        return {"status": "error", "message": f"La carpeta '{folder_path}' no existe."}
    threshold = max(0, int(min_size_mb)) * 1024 * 1024
    max_results = max(1, min(100, int(limit)))
    large_files = []
    
    for root, _, files in os.walk(p, onerror=lambda e: None):
        for f in files:
            fp = Path(root) / f
            try:
                size = fp.stat().st_size
                if size >= threshold:
                    large_files.append({"path": str(fp), "size_mb": round(size / (1024 * 1024), 2)})
            except (OSError, PermissionError):
                continue
                
    large_files.sort(key=lambda x: x["size_mb"], reverse=True)
    return {"status": "ok", "found_count": len(large_files), "files": large_files[:max_results]}


@register_action(
    category="Archivos y Búsqueda",
    description="Encuentra archivos creados o modificados recientemente en las últimas N horas.",
    parameters={"folder_path": "Carpeta a buscar", "hours": "Número de horas hacia atrás (default 24)"}
)
def search_find_recent_files(folder_path: str, hours: int = 24) -> Dict[str, Any]:
    p = _resolve_path(folder_path)
    if not p.exists() or not p.is_dir():
        return {"status": "error", "message": f"La carpeta '{folder_path}' no existe."}
    now = time.time()
    cutoff = now - (max(1, int(hours)) * 3600)
    recent = []
    
    for root, _, files in os.walk(p, onerror=lambda e: None):
        for f in files:
            fp = Path(root) / f
            try:
                mtime = fp.stat().st_mtime
                if mtime >= cutoff:
                    recent.append({
                        "path": str(fp),
                        "modified_minutes_ago": round((now - mtime) / 60, 1)
                    })
            except Exception:
                continue
                
    recent.sort(key=lambda x: x["modified_minutes_ago"])
    return {"status": "ok", "recent_count": len(recent), "files": recent[:30]}


@register_action(
    category="Archivos y Búsqueda",
    description="Encuentra archivos duplicados exactos en una carpeta calculando sus hashes SHA256.",
    parameters={"folder_path": "Carpeta a escanear"}
)
def search_duplicate_files_by_hash(folder_path: str) -> Dict[str, Any]:
    import hashlib
    p = _resolve_path(folder_path)
    if not p.exists() or not p.is_dir():
        return {"status": "error", "message": f"La carpeta '{folder_path}' no existe."}
    hashes = {}
    duplicates = []
    
    for root, _, files in os.walk(p, onerror=lambda e: None):
        for f in files:
            fp = Path(root) / f
            try:
                size = fp.stat().st_size
                if size < 50 * 1024 * 1024: # Limitar a archivos < 50MB en streaming por bloques
                    hasher = hashlib.sha256()
                    with fp.open("rb") as fh:
                        for chunk in iter(lambda: fh.read(65536), b""):
                            hasher.update(chunk)
                    h = hasher.hexdigest()
                    if h in hashes:
                        duplicates.append({"original": hashes[h], "duplicate": str(fp), "hash": h})
                    else:
                        hashes[h] = str(fp)
            except Exception:
                continue
                
    return {"status": "ok", "duplicate_pairs_found": len(duplicates), "duplicates": duplicates[:20]}


@register_action(
    category="Archivos y Búsqueda",
    description="Encuentra todas las carpetas vacías en un directorio.",
    parameters={"folder_path": "Directorio raíz"}
)
def search_empty_folders(folder_path: str) -> Dict[str, Any]:
    p = _resolve_path(folder_path)
    if not p.exists() or not p.is_dir():
        return {"status": "error", "message": f"La carpeta '{folder_path}' no existe."}
    empty_dirs = []
    for root, dirs, files in os.walk(p, onerror=lambda e: None):
        if not dirs and not files:
            empty_dirs.append(root)
    return {"status": "ok", "empty_folders_count": len(empty_dirs), "folders": empty_dirs[:40]}


@register_action(
    category="Archivos y Búsqueda",
    description="Cuenta y agrupa archivos por extensión con estadísticas de tamaño en un árbol de directorios.",
    parameters={"folder_path": "Carpeta a analizar"}
)
def search_files_by_extension(folder_path: str) -> Dict[str, Any]:
    p = _resolve_path(folder_path)
    if not p.exists() or not p.is_dir():
        return {"status": "error", "message": f"La carpeta '{folder_path}' no existe."}
    ext_map = {}
    for root, _, files in os.walk(p, onerror=lambda e: None):
        for f in files:
            ext = Path(f).suffix.lower() or "sin_extension"
            try:
                sz = (Path(root) / f).stat().st_size
            except Exception:
                sz = 0
            if ext not in ext_map:
                ext_map[ext] = {"count": 0, "total_bytes": 0}
            ext_map[ext]["count"] += 1
            ext_map[ext]["total_bytes"] += sz
            
    summary = []
    for k, v in ext_map.items():
        summary.append({
            "extension": k,
            "count": v["count"],
            "total_mb": round(v["total_bytes"] / (1024 * 1024), 2)
        })
    summary.sort(key=lambda x: x["count"], reverse=True)
    return {"status": "ok", "extensions": summary[:20]}


@register_action(
    category="Archivos y Búsqueda",
    description="Sobreescribe de forma segura un archivo con ceros o bytes aleatorios antes de eliminarlo permanentemente (borrado seguro).",
    parameters={"file_path": "Ruta del archivo a destruir de forma segura", "passes": "Pases de sobreescritura (default 3)"}
)
def file_secure_wipe(file_path: str, passes: int = 3) -> Dict[str, Any]:
    import secrets
    p = _resolve_path(file_path)
    if not p.exists() or not p.is_file():
        return {"status": "error", "message": f"El archivo '{file_path}' no existe."}
        
    n_passes = max(1, min(7, int(passes)))
    length = p.stat().st_size
    chunk_size = 1024 * 1024
    zero_block = b"\x00" * chunk_size
    try:
        if length > 0:
            with p.open("r+b") as f:
                for _ in range(n_passes):
                    f.seek(0)
                    rem = length
                    while rem > 0:
                        w = min(chunk_size, rem)
                        f.write(secrets.token_bytes(w))
                        rem -= w
                    f.flush()
                    f.seek(0)
                    rem = length
                    while rem > 0:
                        w = min(chunk_size, rem)
                        f.write(zero_block[:w])
                        rem -= w
                    f.flush()
        p.unlink()
        return {"status": "ok", "message": f"Archivo '{p.name}' sobreescrito {n_passes} veces y destruido permanentemente."}
    except Exception as e:
        return {"status": "error", "message": f"No se pudo destruir el archivo: {e}"}


@register_action(
    category="Archivos y Búsqueda",
    description="Comprime múltiples archivos o una carpeta entera en un archivo .zip optimizado.",
    parameters={"source_path": "Archivo o carpeta a comprimir", "zip_output_path": "Ruta del archivo .zip resultante"}
)
def file_create_zip_archive(source_path: str, zip_output_path: str) -> Dict[str, Any]:
    src = _resolve_path(source_path)
    if not src.exists():
        return {"status": "error", "message": f"La ruta origen '{source_path}' no existe."}
    out = _resolve_path(zip_output_path)
    if out.suffix.lower() != ".zip":
        out = Path(f"{out}.zip")
    out.parent.mkdir(parents=True, exist_ok=True)
    out_resolved = out.resolve()
        
    try:
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
            if src.is_file():
                z.write(src, arcname=src.name)
            else:
                for root, _, files in os.walk(src, onerror=lambda e: None):
                    for f in files:
                        fp = Path(root) / f
                        if fp.resolve() == out_resolved:
                            continue
                        z.write(fp, arcname=fp.relative_to(src))
        return {"status": "ok", "zip_path": str(out), "size_kb": round(out.stat().st_size / 1024, 1)}
    except Exception as e:
        return {"status": "error", "message": f"Error creando archivo ZIP: {e}"}


# ==============================================================================
# CATEGORÍA 30: PRODUCTIVIDAD & ORGANIZACIÓN PERSONAL (8 Acciones)
# ==============================================================================

def _get_todo_file() -> Path:
    f = config.TODO_FILE
    if not f.exists():
        f.write_text("[]", encoding="utf-8")
    return f


@register_action(
    category="Organización Personal",
    description="Añade una tarea pendiente a la lista de tareas del asistente.",
    parameters={"task": "Descripción de la tarea", "priority": "'alta', 'media', 'baja' (default 'media')"}
)
def todo_add_task(task: str, priority: str = "media") -> Dict[str, Any]:
    task_clean = str(task or "").strip()
    if not task_clean:
        return {"status": "error", "message": "La descripción de la tarea no puede estar vacía."}
    f = _get_todo_file()
    try:
        tasks = json.loads(f.read_text(encoding="utf-8"))
        if not isinstance(tasks, list):
            tasks = []
    except Exception:
        tasks = []
        
    next_id = max((int(t.get("id", 0)) for t in tasks if str(t.get("id", "")).isdigit()), default=0) + 1
    new_item = {
        "id": next_id,
        "task": task_clean,
        "priority": str(priority or "media").lower(),
        "created_at": time.strftime("%Y-%m-%d %H:%M"),
        "completed": False
    }
    tasks.append(new_item)
    f.write_text(json.dumps(tasks, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"status": "ok", "message": f"Tarea añadida: '{task_clean}'", "task": new_item}


@register_action(
    category="Organización Personal",
    description="Lista las tareas pendientes y completadas de tu lista personal.",
    parameters={"show_completed": "True para incluir tareas completadas (default False)"}
)
def todo_list_tasks(show_completed: bool = False) -> Dict[str, Any]:
    f = _get_todo_file()
    try:
        tasks = json.loads(f.read_text(encoding="utf-8"))
        if not isinstance(tasks, list):
            tasks = []
    except Exception:
        tasks = []
        
    filtered = tasks if show_completed else [t for t in tasks if not t.get("completed")]
    return {"status": "ok", "total_pending": len([t for t in tasks if not t.get("completed")]), "tasks": filtered}


@register_action(
    category="Organización Personal",
    description="Marca una tarea como completada indicando su número de ID o texto.",
    parameters={"task_id_or_text": "ID numérico o parte del texto de la tarea"}
)
def todo_complete_task(task_id_or_text: str) -> Dict[str, Any]:
    target = str(task_id_or_text or "").strip()
    if not target:
        return {"status": "error", "message": "Debes indicar el ID o texto de la tarea a completar."}
    f = _get_todo_file()
    try:
        tasks = json.loads(f.read_text(encoding="utf-8"))
        if not isinstance(tasks, list):
            tasks = []
    except Exception:
        tasks = []
    found = False
    completed_task = None
    
    for t in tasks:
        if str(t.get("id")) == target or target.lower() in str(t.get("task", "")).lower():
            t["completed"] = True
            t["completed_at"] = time.strftime("%Y-%m-%d %H:%M")
            completed_task = t
            found = True
            break
            
    if found:
        f.write_text(json.dumps(tasks, ensure_ascii=False, indent=2), encoding="utf-8")
        return {"status": "ok", "message": f"Tarea marcada como completada: '{completed_task.get('task', target)}'.", "task": completed_task}
    return {"status": "error", "message": f"Tarea '{target}' no encontrada."}


@register_action(
    category="Organización Personal",
    description="Elimina una tarea de la lista.",
    parameters={"task_id": "ID de la tarea a eliminar"}
)
def todo_delete_task(task_id: int) -> Dict[str, Any]:
    try:
        tid = int(str(task_id).strip().lstrip("#"))
    except ValueError:
        return {"status": "error", "message": f"ID de tarea inválido: '{task_id}'."}
    f = _get_todo_file()
    try:
        tasks = json.loads(f.read_text(encoding="utf-8"))
        if not isinstance(tasks, list):
            tasks = []
    except Exception:
        tasks = []
    new_tasks = [t for t in tasks if str(t.get("id")) != str(tid)]
    if len(new_tasks) == len(tasks):
        return {"status": "error", "message": f"No se encontró la tarea #{tid}."}
    f.write_text(json.dumps(new_tasks, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"status": "ok", "message": f"Tarea #{tid} eliminada."}


@register_action(
    category="Organización Personal",
    description="Crea y guarda una nota rápida con título y fecha en la carpeta de Notas.",
    parameters={"title": "Título de la nota", "content": "Cuerpo o texto de la nota"}
)
def notes_create_quick_note(title: str, content: str) -> Dict[str, Any]:
    notes_dir = config.NOTES_DIR
    notes_dir.mkdir(parents=True, exist_ok=True)
    
    clean_title = re.sub(r'[\\/*?:"<>|]', "", str(title or "")).strip()
    if not clean_title:
        clean_title = f"nota_{int(time.time())}"
    filename = f"{clean_title}.md"
    note_path = notes_dir / filename
    
    now_str = time.strftime("%Y-%m-%d %H:%M:%S")
    body = f"# {title or clean_title}\n*Fecha: {now_str}*\n\n{content}\n"
    note_path.write_text(body, encoding="utf-8")
    return {"status": "ok", "message": f"Nota guardada: '{filename}'", "path": str(note_path)}


@register_action(
    category="Organización Personal",
    description="Busca notas guardadas que coincidan con una palabra clave.",
    parameters={"query": "Término a buscar"}
)
def notes_search_notes(query: str) -> Dict[str, Any]:
    notes_dir = config.NOTES_DIR
    if not notes_dir.exists():
        return {"status": "ok", "count": 0, "notes": []}
        
    q_low = str(query or "").strip().lower()
    matches = []
    for f in notes_dir.glob("*.md"):
        txt = f.read_text(encoding="utf-8", errors="ignore")
        if not q_low or q_low in f.stem.lower() or q_low in txt.lower():
            matches.append({"title": f.stem, "path": str(f), "snippet": txt[:160]})
    return {"status": "ok", "count": len(matches), "notes": matches}


@register_action(
    category="Organización Personal",
    description="Lista todas las notas rápidas guardadas en la biblioteca.",
    parameters={}
)
def notes_list_all() -> Dict[str, Any]:
    notes_dir = config.NOTES_DIR
    if not notes_dir.exists():
        return {"status": "ok", "total_notes": 0, "notes": []}
    notes = []
    for f in sorted(notes_dir.glob("*.md"), key=lambda p: p.stat().st_mtime, reverse=True):
        try:
            txt = f.read_text(encoding="utf-8", errors="replace").strip()
            # Omitir cabeceras markdown como "# Titulo" o "*Fecha: ...*" para el snippet
            lines = [l.strip() for l in txt.splitlines() if l.strip() and not l.strip().startswith(("#", "*Fecha:"))]
            snippet = lines[0] if lines else txt[:80]
        except Exception:
            snippet = ""
        mod_str = time.strftime("%Y-%m-%d %H:%M", time.localtime(f.stat().st_mtime))
        notes.append({"title": f.stem, "snippet": snippet, "modified": mod_str})
    return {"status": "ok", "total_notes": len(notes), "notes": notes}


@register_action(
    category="Organización Personal",
    description="Convierte divisas en tiempo real (EUR, USD, GBP, JPY, MXN, CAD, etc.) vía API abierta de tipos de cambio.",
    parameters={"amount": "Cantidad numérica", "from_currency": "Moneda origen (ej: 'USD', 'EUR')", "to_currency": "Moneda destino (ej: 'EUR', 'USD')"}
)
def calc_currency_convert(amount: float, from_currency: str = "USD", to_currency: str = "EUR") -> Dict[str, Any]:
    try:
        val = float(amount)
    except (TypeError, ValueError):
        return {"status": "error", "message": f"Cantidad inválida: '{amount}'."}
    f = str(from_currency or "USD").upper().strip()
    t = str(to_currency or "EUR").upper().strip()
    url = f"https://open.er-api.com/v6/latest/{urllib.parse.quote(f)}"
    
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "AI-Assistant"})
        with urllib.request.urlopen(req, timeout=8) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        if data.get("result") == "error":
            return {"status": "error", "message": f"Moneda origen '{f}' no soportada ({data.get('error-type')})."}
        rates = data.get("rates", {})
        rate = rates.get(t)
        if not rate:
            return {"status": "error", "message": f"Moneda '{t}' no disponible en tipos de cambio."}
        converted = round(val * rate, 2)
        return {
            "status": "ok",
            "original": f"{val} {f}",
            "converted": f"{converted} {t}",
            "exchange_rate": rate,
            "last_updated": data.get("time_last_update_utc")
        }
    except Exception as e:
        return {"status": "error", "message": f"Error obteniendo tipo de cambio {f}->{t}: {e}"}


# ==============================================================================
# CATEGORÍA 29: AUTOPILOT & RUTINAS AUTOMATIZADAS (2 Acciones)
# ==============================================================================

@register_action(
    category="Automatización",
    description="Lista las rutinas automatizadas configuradas en Evo Autopilot Studio con su horario y último estado.",
    parameters={}
)
def routine_list() -> Dict[str, Any]:
    from evo.engines import routines as routines_engine
    state = routines_engine.list_state()
    routines = state.get("routines", [])
    compact = [
        {
            "id": r.get("id"),
            "name": r.get("name"),
            "icon": r.get("icon", "⚡"),
            "steps_count": len(r.get("steps", [])),
            "scheduled": r.get("schedule", {}).get("enabled", False),
            "schedule_time": r.get("schedule", {}).get("time"),
            "last_status": r.get("last_status"),
        }
        for r in routines
    ]
    return {"status": "ok", "total_routines": len(compact), "routines": compact}


@register_action(
    category="Automatización",
    description="Ejecuta por nombre o ID una rutina guardada en Evo Autopilot Studio.",
    parameters={"routine_name": "Nombre o ID de la rutina (ej: 'Briefing Matutino', 'Sesión Estudio Zenith')"}
)
def routine_run(routine_name: str) -> Dict[str, Any]:
    from evo.engines import routines as routines_engine
    return routines_engine.execute_routine(routine_name, trigger="chat")


@register_action(
    category="Sistema",
    description="Devuelve una instantánea de telemetría en vivo (CPU, RAM, disco, red, batería y procesos top).",
    parameters={"include_processes": "Incluir top procesos (true/false)", "include_ports": "Incluir puertos activos (true/false)"}
)
def telemetry_system_snapshot(include_processes: bool = True, include_ports: bool = False) -> Dict[str, Any]:
    from evo.engines import studio as studio_engine
    data = studio_engine.get_live_telemetry(include_processes=bool(include_processes), include_ports=bool(include_ports))
    return data


@register_action(
    category="Portapapeles",
    description="Consulta el historial reciente capturado en la bóveda 24/7 del portapapeles, además de conteo de notas y tareas.",
    parameters={"limit": "Máximo de clips a mostrar (por defecto 10)"}
)
def clipboard_vault_history(limit: int = 10) -> Dict[str, Any]:
    from evo.engines import studio as studio_engine
    state = studio_engine.get_vault_state()
    n = max(1, min(int(limit or 10), 50))
    clips = state.get("clips", [])[:n]
    return {
        "status": "ok",
        "paused": state.get("paused", False),
        "total_clips": len(state.get("clips", [])),
        "clips": clips,
        "total_notes": len(state.get("notes", [])),
        "total_tasks": len(state.get("tasks", [])),
    }


@register_action(
    category="Estudio",
    description="Obtiene el resumen de Focus & Zenith Studio: tareas académicas pendientes, exámenes próximos, sesiones Pomodoro y racha.",
    parameters={"refresh": "Forzar recarga en vivo desde Zenith (true/false)"}
)
def focus_session_summary(refresh: bool = False) -> Dict[str, Any]:
    from evo.engines import studio as studio_engine
    return studio_engine.get_focus_zenith_state(refresh_zenith=bool(refresh))


@register_action(
    category="IA Multi-Modelo",
    description="Lanza un debate paralelo en el Consejo Multi-IA (varios modelos con distintos roles) y sintetiza un veredicto maestro.",
    parameters={"prompt": "Pregunta o dilema para someter al Consejo Multi-IA"}
)
def ai_council_ask(prompt: str) -> Dict[str, Any]:
    from evo.engines import studio as studio_engine
    q = (prompt or "").strip()
    if not q:
        return {"status": "error", "message": "La consulta para el Consejo Multi-IA está vacía."}
    res = studio_engine.run_council_stream(prompt=q)
    return res


@register_action(
    category="IA Multi-Modelo",
    description="Organiza un Debate en toda regla por equipos de IA (A Favor vs En Contra): Evo elige los mejores modelos para cada bando, ejecutan rondas de argumentos, ataques y defensas en español completo, y el Jurado emite un veredicto ganador.",
    parameters={
        "topic": "Cuestión o tesis a debatir",
        "team_size": "Agentes por equipo (0=auto, 2, 3 o 4)",
        "rounds": "Número de rondas (2 o 3)",
        "length_mode": "Extensión (estandar, amplia, profunda)",
        "debate_style": "Estilo (parlamentario, combate, academico, ejecutivo)",
        "simple_language": "Modo lenguaje simple sin tecnicismos (true/false)",
    }
)
def ai_debate_match(
    topic: str,
    team_size: int = 0,
    rounds: int = 3,
    length_mode: str = "amplia",
    debate_style: str = "parlamentario",
    simple_language: bool = False,
) -> Dict[str, Any]:
    from evo.engines import studio as studio_engine
    q = (topic or "").strip()
    if not q:
        return {"status": "error", "message": "La cuestión para el Modo Debate está vacía."}
    return studio_engine.run_debate_stream(
        topic=q,
        team_size=int(team_size or 0),
        rounds=int(rounds or 3),
        length_mode=length_mode or "amplia",
        debate_style=debate_style or "parlamentario",
        simple_language=bool(simple_language),
    )


# ==============================================================================
# BLOQUE PRO: ESCENAS, AUDIO POR APP, MEMORIA, MONITOR Y ASISTENTE CONTEXTUAL
# ==============================================================================

@register_action(
    category="Audio",
    description="Lista las aplicaciones que actualmente tienen sesión de audio en Windows (Spotify, Chrome, Discord, etc.) con su volumen y estado.",
    parameters={}
)
def audio_list_app_sessions() -> Dict[str, Any]:
    from evo.engines import extras as extras_engine
    return extras_engine.list_app_audio_sessions()


@register_action(
    category="Audio",
    description="Ajusta el volumen (0-100) o silencio de una aplicación específica en el mezclador de Windows.",
    parameters={
        "app_name": "Nombre de la app o proceso (ej: 'spotify', 'chrome', 'discord')",
        "volume": "Volumen deseado de 0 a 100 (opcional)",
        "muted": "Silenciar (true) o activar sonido (false) (opcional)"
    }
)
def audio_set_app_volume(
    app_name: str,
    volume: Optional[int] = None,
    muted: Optional[bool] = None,
) -> Dict[str, Any]:
    from evo.engines import extras as extras_engine
    return extras_engine.set_app_audio_volume(app_name=app_name, volume=volume, muted=muted)


@register_action(
    category="Automatización",
    description="Ejecuta una Escena de un toque configurada en Evo (ej: 'modo-estudio', 'modo-noche', 'modo-cine').",
    parameters={"scene_id": "ID o nombre de la escena (ej: 'modo-estudio', 'modo-noche', 'modo-cine')"}
)
def scene_run(scene_id: str) -> Dict[str, Any]:
    from evo.engines import extras as extras_engine
    target = str(scene_id or "").strip().lower()
    scenes = extras_engine.list_scenes().get("scenes", [])
    match = next((s for s in scenes if s.get("id", "").lower() == target or target in s.get("name", "").lower()), None)
    if not match:
        return {"status": "error", "message": f"Escena '{scene_id}' no encontrada."}
    return extras_engine.execute_scene(match["id"])


@register_action(
    category="Sistema",
    description="Apaga la pantalla/monitor del PC para ahorrar energía sin cerrar ni suspender aplicaciones.",
    parameters={}
)
def power_monitor_off() -> Dict[str, Any]:
    from evo.engines import extras as extras_engine
    return extras_engine.monitor_display_off()


@register_action(
    category="Memoria Personal",
    description="Guarda un dato, alias, carpeta favorita o preferencia persistente del usuario para futuras conversaciones.",
    parameters={
        "key": "Nombre corto o clave del recuerdo (ej: 'carpeta_universidad', 'editor_codigo')",
        "value": "Contenido o ruta que debe recordar Evo",
        "category": "Categoría opcional: 'preferencia', 'carpeta', 'alias', 'trabajo'"
    }
)
def memory_set(key: str, value: str, category: str = "preferencia") -> Dict[str, Any]:
    from evo.engines import extras as extras_engine
    return extras_engine.set_user_memory(key=key, value=value, category=category)


@register_action(
    category="Memoria Personal",
    description="Recupera los recuerdos, alias o preferencias persistentes guardadas por el usuario.",
    parameters={"key": "Clave específica opcional (vacío lista toda la memoria)"}
)
def memory_get(key: str = "") -> Dict[str, Any]:
    from evo.engines import extras as extras_engine
    data = extras_engine.list_user_memory()
    items = data.get("items", [])
    k = str(key or "").strip().lower()
    if not k:
        return {"status": "ok", "items": items, "total": len(items)}
    found = [it for it in items if k in str(it.get("key", "")).lower() or k in str(it.get("value", "")).lower()]
    return {"status": "ok", "items": found, "total": len(found)}


@register_action(
    category="Memoria Personal",
    description="Lista todas las preferencias, alias y recuerdos persistentes del usuario.",
    parameters={}
)
def memory_list() -> Dict[str, Any]:
    from evo.engines import extras as extras_engine
    data = extras_engine.list_user_memory()
    items = data.get("items", [])
    return {"status": "ok", "items": items, "total": len(items)}


@register_action(
    category="Visión y Contexto",
    description="Analiza la ventana activa del usuario combinando su título/proceso y una captura en vivo de la pantalla para ayudarle con lo que está haciendo.",
    parameters={"question": "Pregunta o instrucción específica sobre la ventana actual (opcional)"}
)
def assist_active_window(question: str = "") -> Dict[str, Any]:
    from evo.engines import extras as extras_engine
    return extras_engine.assist_active_window(question=question)
