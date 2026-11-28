"""
Generador de informes HTML interactivos y autocontenidos para Evo Modo Debate.
Convierte una sesión completa de debate en un documento .html portátil con:
  - Vista Resumen Ejecutivo (marcador, rúbrica por criterios, puntos clave, mejores argumentos, dictamen)
  - Vista Esquema Jerárquico (árbol colapsable por ronda, bando, orador y sub-puntos extraídos)
  - Vista Cara a Cara (choques temáticos + comparación sincronizada A Favor vs En Contra)
  - Vista Transcripción / Acta Completa (índice lateral + lectura continua)
  - Vista Presentación Paso a Paso (diapositivas navegables con teclado)
  - Buscador en tiempo real, selector Silo Dark / Silo Paper e impresión PDF limpia.
"""

from __future__ import annotations

import datetime
import html as _html
import json
import re
from typing import Any, Dict, List, Tuple


def _slugify(text: str, max_len: int = 44) -> str:
    clean = re.sub(r"[^a-zA-Z0-9áéíóúÁÉÍÓÚñÑ\s-]", "", text or "debate")
    clean = (
        clean.lower()
        .replace("á", "a")
        .replace("é", "e")
        .replace("í", "i")
        .replace("ó", "o")
        .replace("ú", "u")
        .replace("ñ", "n")
    )
    slug = re.sub(r"[\s_-]+", "-", clean).strip("-")
    return (slug[:max_len].strip("-")) or "debate"


def _strip_md_inline(text: str) -> str:
    s = re.sub(r"\*\*([^*]+)\*\*", r"\1", text or "")
    s = re.sub(r"__([^_]+)__", r"\1", s)
    s = re.sub(r"`([^`]+)`", r"\1", s)
    s = re.sub(r"\*([^*]+)\*", r"\1", s)
    return re.sub(r"\s+", " ", s).strip()


def _md_to_safe_html(md: str) -> str:
    """Convierte Markdown básico a HTML seguro sin dependencias externas."""
    lines = (md or "").replace("\r\n", "\n").split("\n")
    out: List[str] = []
    in_ul = False
    in_ol = False

    def _close_lists() -> None:
        nonlocal in_ul, in_ol
        if in_ul:
            out.append("</ul>")
            in_ul = False
        if in_ol:
            out.append("</ol>")
            in_ol = False

    def _fmt_inline(raw: str) -> str:
        esc = _html.escape(raw)
        esc = re.sub(r"`([^`]+)`", r"<code>\1</code>", esc)
        esc = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", esc)
        esc = re.sub(r"__([^_]+)__", r"<strong>\1</strong>", esc)
        esc = re.sub(r"(?<!\*)\*([^*]+)\*(?!\*)", r"<em>\1</em>", esc)
        return esc

    for raw_line in lines:
        line = raw_line.strip()
        if not line:
            _close_lists()
            continue

        hm = re.match(r"^(#{1,4})\s+(.+)$", line)
        if hm:
            _close_lists()
            lvl = min(4, max(2, len(hm.group(1)) + 1))
            out.append(f"<h{lvl}>{_fmt_inline(hm.group(2))}</h{lvl}>")
            continue

        if line.startswith(">"):
            _close_lists()
            out.append(f"<blockquote>{_fmt_inline(line.lstrip('> ').strip())}</blockquote>")
            continue

        ulm = re.match(r"^(?:[-*•])\s+(.+)$", line)
        if ulm:
            if in_ol:
                out.append("</ol>")
                in_ol = False
            if not in_ul:
                out.append("<ul>")
                in_ul = True
            out.append(f"<li>{_fmt_inline(ulm.group(1))}</li>")
            continue

        olm = re.match(r"^\d+[\.)]\s+(.+)$", line)
        if olm:
            if in_ul:
                out.append("</ul>")
                in_ul = False
            if not in_ol:
                out.append("<ol>")
                in_ol = True
            out.append(f"<li>{_fmt_inline(olm.group(1))}</li>")
            continue

        _close_lists()
        out.append(f"<p>{_fmt_inline(line)}</p>")

    _close_lists()
    return "\n".join(out)


def _classify_point_tag(text: str, round_num: int, is_last: bool) -> str:
    low = (text or "").lower()
    if "?" in text or "¿" in text:
        return "PREGUNTA DIRECTA"
    if any(k in low for k in ("dato", "estudio", "ocde", "pisa", "%", "evidencia", "informe", "unesco", "universidad", "cifra", "ejemplo")):
        return "EVIDENCIA / CASO"
    if round_num == 2 or any(k in low for k in ("falla", "contradic", "falacia", "omite", "refut", "esquiv", "error de")):
        return "ATAQUE / REFUTACIÓN"
    if round_num >= 3 and is_last:
        return "CIERRE FINAL"
    if is_last and any(k in low for k in ("en conclusión", "por tanto", "en definitiva", "en suma", "por eso")):
        return "CONCLUSIÓN"
    return "ARGUMENTO"


def _make_short_title(text: str, max_len: int = 92) -> str:
    clean = _strip_md_inline(text)
    bold_m = re.match(r"^\*\*([^*]{4,80})\*\*[:.\-\s]*", (text or "").strip())
    if bold_m:
        return bold_m.group(1).strip().rstrip(":")
    # Tomar primera oración o cláusula corta
    sent_m = re.split(r"(?<=[.!?])\s+", clean, maxsplit=1)
    head = sent_m[0] if sent_m else clean
    if len(head) <= max_len:
        return head
    cut = head[:max_len].rsplit(" ", 1)[0]
    return (cut or head[:max_len]).rstrip(".,;:") + "…"


def extract_turn_points(content: str, round_num: int = 1) -> List[Dict[str, str]]:
    """Extrae una lista estructurada de puntos lógicos a partir del texto de una intervención."""
    raw = (content or "").replace("\r\n", "\n").strip()
    if not raw:
        return []

    blocks: List[str] = []
    # Dividir primero por bloques separados por doble salto o viñetas/numeraciones explícitas
    for chunk in re.split(r"\n{2,}", raw):
        lines = [ln.strip() for ln in chunk.split("\n") if ln.strip()]
        if not lines:
            continue
        # Si el bloque tiene varias viñetas/items numerados, separarlos en puntos distintos
        cur_item: List[str] = []
        for ln in lines:
            is_bullet = bool(re.match(r"^(?:[-*•]|\d+[\.)])\s+", ln))
            if is_bullet and cur_item:
                blocks.append(" ".join(cur_item))
                cur_item = [re.sub(r"^(?:[-*•]|\d+[\.)])\s+", "", ln)]
            elif is_bullet:
                cur_item = [re.sub(r"^(?:[-*•]|\d+[\.)])\s+", "", ln)]
            else:
                cur_item.append(ln)
        if cur_item:
            blocks.append(" ".join(cur_item))

    # Si todo vino en 1 solo bloque largo sin saltos de párrafo, segmentar en frases agrupadas
    if len(blocks) == 1 and len(blocks[0]) > 340:
        sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", blocks[0]) if s.strip()]
        if len(sentences) >= 3:
            grouped: List[str] = []
            buf: List[str] = []
            for s in sentences:
                buf.append(s)
                if len(" ".join(buf)) >= 170 or "?" in s:
                    grouped.append(" ".join(buf))
                    buf = []
            if buf:
                if grouped and len(buf[0]) < 90:
                    grouped[-1] = grouped[-1] + " " + " ".join(buf)
                else:
                    grouped.append(" ".join(buf))
            if len(grouped) > 1:
                blocks = grouped

    points: List[Dict[str, str]] = []
    total = len(blocks)
    for idx, blk in enumerate(blocks):
        clean_blk = _strip_md_inline(blk)
        if not clean_blk:
            continue
        tag = _classify_point_tag(clean_blk, round_num, idx == total - 1)
        points.append({
            "tag": tag,
            "title": _make_short_title(blk),
            "text": clean_blk,
            "html": _md_to_safe_html(blk),
        })
    return points


def _build_fallback_key_points(turns: List[Dict[str, Any]], side: str, limit: int = 4) -> List[str]:
    pts: List[str] = []
    side_turns = sorted(
        [t for t in turns if t.get("side") == side],
        key=lambda x: int(x.get("round") or 1),
    )
    for t in side_turns:
        extracted = t.get("points") or extract_turn_points(t.get("content", ""), int(t.get("round") or 1))
        if extracted:
            p0 = extracted[0]
            label = f"{t.get('model_name', '')} (R{t.get('round', 1)}): {p0['title']}"
            if label not in pts:
                pts.append(label)
        if len(pts) >= limit:
            break
    return pts


def _normalize_debate_payload(raw: Dict[str, Any]) -> Dict[str, Any]:
    data = dict(raw or {})
    topic = str(data.get("topic") or "Debate Evo").strip()
    rounds = max(1, int(data.get("rounds") or 3))
    turns_in = list(data.get("turns") or [])

    enriched_turns: List[Dict[str, Any]] = []
    for idx, t in enumerate(turns_in):
        td = dict(t)
        rnum = int(td.get("round") or 1)
        content = str(td.get("content") or "")
        td["round"] = rnum
        td["side"] = "pro" if td.get("side") == "pro" else "con"
        td["content_html"] = _md_to_safe_html(content)
        td["points"] = extract_turn_points(content, rnum)
        td["word_count"] = int(td.get("word_count") or len(content.split()))
        td["order_index"] = idx
        enriched_turns.append(td)

    crit_raw = data.get("criteria") if isinstance(data.get("criteria"), dict) else {}
    criteria_norm: Dict[str, Dict[str, int]] = {}
    for k in ("logica", "evidencia", "ataque", "defensa"):
        pair = crit_raw.get(k) if isinstance(crit_raw.get(k), dict) else {}
        criteria_norm[k] = {
            "pro": max(0, min(25, int(pair.get("pro") or 0))),
            "con": max(0, min(25, int(pair.get("con") or 0))),
        }

    key_pro = [str(x).strip() for x in (data.get("key_points_pro") or []) if str(x).strip()]
    key_con = [str(x).strip() for x in (data.get("key_points_con") or []) if str(x).strip()]
    if not key_pro:
        key_pro = _build_fallback_key_points(enriched_turns, "pro")
    if not key_con:
        key_con = _build_fallback_key_points(enriched_turns, "con")

    clashes_in = data.get("clashes") if isinstance(data.get("clashes"), list) else []
    clashes_norm: List[Dict[str, str]] = []
    for c in clashes_in:
        if isinstance(c, dict) and (c.get("pro_claim") or c.get("con_claim")):
            clashes_norm.append({
                "axis": str(c.get("axis") or "Eje de contraste").strip(),
                "pro_claim": str(c.get("pro_claim") or "").strip(),
                "con_claim": str(c.get("con_claim") or "").strip(),
                "winner": str(c.get("winner") or "EMPATE").strip().upper(),
            })

    # Si no hubo clashes explícitos del jurado, emparejar R2 (o R1) como choques automáticos
    if not clashes_norm:
        src_pro = [t for t in enriched_turns if t["round"] == 2 and t["side"] == "pro"] or [t for t in enriched_turns if t["round"] == 1 and t["side"] == "pro"]
        src_con = [t for t in enriched_turns if t["round"] == 2 and t["side"] == "con"] or [t for t in enriched_turns if t["round"] == 1 and t["side"] == "con"]
        pairs = max(len(src_pro), len(src_con))
        for i in range(pairs):
            tp = src_pro[i] if i < len(src_pro) else None
            tc = src_con[i] if i < len(src_con) else None
            clashes_norm.append({
                "axis": f"Choque directo #{i + 1}",
                "pro_claim": (tp["points"][0]["text"] if tp and tp["points"] else (tp["content"][:220] if tp else "")),
                "con_claim": (tc["points"][0]["text"] if tc and tc["points"] else (tc["content"][:220] if tc else "")),
                "winner": f"CONTRASTE R{tp['round'] if tp else (tc['round'] if tc else 1)}",
            })

    total_words = int(data.get("total_words") or sum(t["word_count"] for t in enriched_turns))
    now_str = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")

    return {
        "topic": topic,
        "generated_at": now_str,
        "rounds": rounds,
        "style_label": str(data.get("style_label") or data.get("debate_style") or ""),
        "length_label": str(data.get("length_label") or data.get("length_mode") or ""),
        "simple_language": bool(data.get("simple_language")),
        "team_pro": list(data.get("team_pro") or []),
        "team_con": list(data.get("team_con") or []),
        "judge": dict(data.get("judge") or {"name": "Evo Judge"}),
        "strategy_note": str(data.get("strategy_note") or ""),
        "turns": enriched_turns,
        "winner": str(data.get("winner") or "N/D"),
        "score_pro": int(data.get("score_pro") or 0),
        "score_con": int(data.get("score_con") or 0),
        "criteria": criteria_norm,
        "key_points_pro": key_pro,
        "key_points_con": key_con,
        "clashes": clashes_norm,
        "best_argument_pro": str(data.get("best_argument_pro") or ""),
        "best_argument_con": str(data.get("best_argument_con") or ""),
        "decisive_moment": str(data.get("decisive_moment") or ""),
        "verdict_markdown": str(data.get("verdict_markdown") or ""),
        "verdict_html": _md_to_safe_html(str(data.get("verdict_markdown") or "")),
        "total_words": total_words,
        "elapsed_s": float(data.get("elapsed_s") or 0.0),
    }


def build_debate_html_report(raw_payload: Dict[str, Any]) -> Tuple[str, str, Dict[str, Any]]:
    """Genera el documento HTML autocontenido con múltiples vistas interactivas y devuelve (filename, html, stats)."""
    doc = _normalize_debate_payload(raw_payload)
    ts_tag = datetime.datetime.now().strftime("%Y%m%d-%H%M")
    filename = f"evo-debate-{_slugify(doc['topic'])}-{ts_tag}.html"

    # Evitar que '</' dentro del texto rompa el tag <script>
    json_safe = json.dumps(doc, ensure_ascii=False).replace("</", "<\\/")
    title_esc = _html.escape(doc["topic"])

    html_out = f"""<!DOCTYPE html>
<html lang="es">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>Evo Modo Debate · {title_esc}</title>
  <link rel="preconnect" href="https://fonts.googleapis.com">
  <link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&family=JetBrains+Mono:wght@400;500;600;700&display=swap" rel="stylesheet">
  <style>
    :root {{
      --bg-black: #030304;
      --bg-surface: #0b0b0e;
      --bg-card: #121216;
      --bg-elevated: #18181d;
      --text-primary: #f5f5f7;
      --text-secondary: #c4c4cc;
      --text-muted: #8a8a96;
      --accent: #ffffff;
      --accent-soft: rgba(255, 255, 255, 0.14);
      --border-subtle: rgba(255, 255, 255, 0.10);
      --border-hover: rgba(255, 255, 255, 0.24);
      --font-sans: 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
      --font-mono: 'JetBrains Mono', Consolas, 'Courier New', monospace;
      --radius-lg: 14px;
      --radius-md: 10px;
      --radius-sm: 7px;
      --grid-line: rgba(255, 255, 255, 0.03);
    }}

    body.paper-theme {{
      --bg-black: #f6f6f7;
      --bg-surface: #ffffff;
      --bg-card: #fbfbfc;
      --bg-elevated: #f0f0f3;
      --text-primary: #0b0b0e;
      --text-secondary: #2d2d35;
      --text-muted: #666672;
      --accent: #0b0b0e;
      --accent-soft: rgba(11, 11, 14, 0.10);
      --border-subtle: rgba(11, 11, 14, 0.12);
      --border-hover: rgba(11, 11, 14, 0.28);
      --grid-line: rgba(0, 0, 0, 0.035);
    }}

    * {{ box-sizing: border-box; margin: 0; padding: 0; }}

    body {{
      font-family: var(--font-sans);
      background-color: var(--bg-black);
      background-image:
        linear-gradient(to right, var(--grid-line) 1px, transparent 1px),
        linear-gradient(to bottom, var(--grid-line) 1px, transparent 1px);
      background-size: 36px 36px;
      color: var(--text-primary);
      line-height: 1.6;
      min-height: 100vh;
    }}

    .shell {{
      max-width: 1240px;
      margin: 0 auto;
      padding: 20px 22px 64px;
      display: flex;
      flex-direction: column;
      gap: 16px;
    }}

    .topbar {{
      position: sticky;
      top: 0;
      z-index: 50;
      background: color-mix(in srgb, var(--bg-surface) 92%, transparent);
      backdrop-filter: blur(12px);
      border: 1px solid var(--border-subtle);
      border-radius: var(--radius-lg);
      padding: 12px 16px;
      display: flex;
      flex-direction: column;
      gap: 12px;
    }}

    .topbar-row {{
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 12px;
      flex-wrap: wrap;
    }}

    .brand {{
      display: flex;
      align-items: center;
      gap: 10px;
      font-family: var(--font-mono);
      font-size: 0.78rem;
      font-weight: 700;
      letter-spacing: 0.06em;
      text-transform: uppercase;
    }}

    .brand-mark {{
      width: 28px;
      height: 28px;
      border-radius: 7px;
      background: var(--text-primary);
      color: var(--bg-black);
      display: inline-flex;
      align-items: center;
      justify-content: center;
      font-weight: 800;
    }}

    .nav-tabs {{
      display: flex;
      align-items: center;
      gap: 6px;
      flex-wrap: wrap;
    }}

    .tab-btn {{
      background: var(--bg-card);
      color: var(--text-secondary);
      border: 1px solid var(--border-subtle);
      border-radius: var(--radius-sm);
      padding: 7px 12px;
      font-family: var(--font-mono);
      font-size: 0.74rem;
      font-weight: 600;
      cursor: pointer;
      display: inline-flex;
      align-items: center;
      gap: 6px;
      transition: all 0.15s ease;
    }}

    .tab-btn:hover {{
      border-color: var(--border-hover);
      color: var(--text-primary);
    }}

    .tab-btn.active {{
      background: var(--text-primary);
      color: var(--bg-black);
      border-color: var(--text-primary);
    }}

    .controls-bar {{
      display: flex;
      align-items: center;
      gap: 8px;
      flex-wrap: wrap;
    }}

    .search-box {{
      flex: 1;
      min-width: 220px;
      background: var(--bg-black);
      color: var(--text-primary);
      border: 1px solid var(--border-subtle);
      border-radius: var(--radius-sm);
      padding: 7px 12px;
      font-family: var(--font-mono);
      font-size: 0.78rem;
      outline: none;
    }}

    .search-box:focus {{
      border-color: var(--border-hover);
    }}

    .btn-sm {{
      background: var(--bg-card);
      color: var(--text-secondary);
      border: 1px solid var(--border-subtle);
      border-radius: var(--radius-sm);
      padding: 6px 11px;
      font-family: var(--font-mono);
      font-size: 0.73rem;
      cursor: pointer;
      transition: all 0.15s ease;
    }}

    .btn-sm:hover {{
      border-color: var(--border-hover);
      color: var(--text-primary);
    }}

    .btn-sm.active {{
      background: var(--text-primary);
      color: var(--bg-black);
      border-color: var(--text-primary);
    }}

    .hero-card {{
      background: var(--bg-surface);
      border: 1px solid var(--border-subtle);
      border-radius: var(--radius-lg);
      padding: 22px 24px;
      display: flex;
      flex-direction: column;
      gap: 14px;
    }}

    .hero-kicker {{
      font-family: var(--font-mono);
      font-size: 0.72rem;
      color: var(--text-muted);
      letter-spacing: 0.08em;
      text-transform: uppercase;
      display: flex;
      justify-content: space-between;
      flex-wrap: wrap;
      gap: 8px;
    }}

    .hero-title {{
      font-size: 1.48rem;
      font-weight: 700;
      line-height: 1.28;
      letter-spacing: -0.02em;
    }}

    .chips-row {{
      display: flex;
      flex-wrap: wrap;
      gap: 8px;
    }}

    .chip {{
      font-family: var(--font-mono);
      font-size: 0.72rem;
      color: var(--text-secondary);
      background: var(--bg-card);
      border: 1px solid var(--border-subtle);
      border-radius: 99px;
      padding: 4px 11px;
    }}

    .chip.strong {{
      background: var(--text-primary);
      color: var(--bg-black);
      border-color: var(--text-primary);
      font-weight: 700;
    }}

    .card {{
      background: var(--bg-surface);
      border: 1px solid var(--border-subtle);
      border-radius: var(--radius-lg);
      padding: 18px 20px;
      display: flex;
      flex-direction: column;
      gap: 12px;
    }}

    .card-head {{
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 10px;
      flex-wrap: wrap;
      padding-bottom: 10px;
      border-bottom: 1px solid var(--border-subtle);
    }}

    .card-title {{
      font-family: var(--font-mono);
      font-size: 0.82rem;
      font-weight: 700;
      letter-spacing: 0.05em;
      text-transform: uppercase;
    }}

    .grid-2 {{
      display: grid;
      grid-template-columns: 1fr 1fr;
      gap: 14px;
    }}

    .grid-4 {{
      display: grid;
      grid-template-columns: repeat(4, 1fr);
      gap: 10px;
    }}

    .score-track {{
      width: 100%;
      height: 11px;
      border-radius: 99px;
      background: var(--bg-black);
      border: 1px solid var(--border-subtle);
      overflow: hidden;
      display: flex;
    }}

    .score-pro {{
      background: var(--text-primary);
      height: 100%;
    }}

    .score-con {{
      background: var(--accent-soft);
      height: 100%;
    }}

    .crit-box {{
      background: var(--bg-card);
      border: 1px solid var(--border-subtle);
      border-radius: var(--radius-md);
      padding: 10px 12px;
      display: flex;
      flex-direction: column;
      gap: 6px;
    }}

    .crit-bar {{
      height: 5px;
      border-radius: 99px;
      background: var(--accent-soft);
      overflow: hidden;
      display: flex;
    }}

    .crit-bar-fill {{
      height: 100%;
      background: var(--text-primary);
    }}

    .quote-box {{
      background: var(--bg-card);
      border: 1px solid var(--border-subtle);
      border-left: 3px solid var(--text-primary);
      border-radius: var(--radius-sm);
      padding: 11px 14px;
      font-size: 0.86rem;
      color: var(--text-secondary);
    }}

    .member-item {{
      background: var(--bg-card);
      border: 1px solid var(--border-subtle);
      border-radius: var(--radius-md);
      padding: 11px 13px;
      display: flex;
      flex-direction: column;
      gap: 4px;
    }}

    .md-body h2, .md-body h3, .md-body h4 {{
      margin: 10px 0 6px;
      font-size: 0.94rem;
      color: var(--text-primary);
    }}

    .md-body p {{
      margin-bottom: 8px;
      color: var(--text-secondary);
      font-size: 0.88rem;
    }}

    .md-body ul, .md-body ol {{
      margin: 6px 0 10px 20px;
      color: var(--text-secondary);
      font-size: 0.87rem;
    }}

    .md-body blockquote {{
      border-left: 2px solid var(--border-hover);
      padding-left: 10px;
      color: var(--text-muted);
      margin: 8px 0;
    }}

    .md-body code {{
      font-family: var(--font-mono);
      font-size: 0.82em;
      background: var(--bg-elevated);
      padding: 1px 5px;
      border-radius: 4px;
    }}

    /* ESQUEMA JERÁRQUICO */
    .outline-section {{
      background: var(--bg-surface);
      border: 1px solid var(--border-subtle);
      border-radius: var(--radius-lg);
      overflow: hidden;
    }}

    .outline-summary {{
      list-style: none;
      cursor: pointer;
      padding: 13px 16px;
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 10px;
      background: var(--bg-card);
      font-family: var(--font-mono);
      font-size: 0.82rem;
      font-weight: 700;
      border-bottom: 1px solid var(--border-subtle);
      user-select: none;
    }}

    .outline-summary::-webkit-details-marker {{ display: none; }}

    .outline-body {{
      padding: 14px 16px;
      display: flex;
      flex-direction: column;
      gap: 12px;
    }}

    .outline-node {{
      border: 1px solid var(--border-subtle);
      border-radius: var(--radius-md);
      background: var(--bg-card);
      overflow: hidden;
    }}

    .outline-node-head {{
      list-style: none;
      cursor: pointer;
      padding: 10px 13px;
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 8px;
      flex-wrap: wrap;
      font-size: 0.85rem;
      font-weight: 600;
      border-bottom: 1px solid var(--border-subtle);
    }}

    .outline-node-head::-webkit-details-marker {{ display: none; }}

    .outline-points {{
      padding: 10px 14px 12px;
      display: flex;
      flex-direction: column;
      gap: 9px;
      border-left: 2px solid var(--border-hover);
      margin: 10px 12px 12px;
    }}

    .point-item {{
      background: var(--bg-surface);
      border: 1px solid var(--border-subtle);
      border-radius: var(--radius-sm);
      padding: 9px 12px;
      display: flex;
      flex-direction: column;
      gap: 5px;
    }}

    .point-tag {{
      font-family: var(--font-mono);
      font-size: 0.66rem;
      letter-spacing: 0.06em;
      color: var(--text-primary);
      border: 1px solid var(--border-hover);
      border-radius: 4px;
      padding: 1px 6px;
      display: inline-block;
    }}

    .point-title {{
      font-size: 0.86rem;
      font-weight: 600;
      color: var(--text-primary);
    }}

    .point-detail {{
      font-size: 0.82rem;
      color: var(--text-secondary);
    }}

    /* CARA A CARA Y TABLAS */
    .clash-table {{
      width: 100%;
      border-collapse: collapse;
      font-size: 0.84rem;
    }}

    .clash-table th, .clash-table td {{
      border: 1px solid var(--border-subtle);
      padding: 10px 12px;
      text-align: left;
      vertical-align: top;
    }}

    .clash-table th {{
      background: var(--bg-card);
      font-family: var(--font-mono);
      font-size: 0.74rem;
      text-transform: uppercase;
      color: var(--text-muted);
    }}

    .turn-card {{
      background: var(--bg-card);
      border: 1px solid var(--border-subtle);
      border-radius: var(--radius-md);
      padding: 13px 15px;
      display: flex;
      flex-direction: column;
      gap: 8px;
      break-inside: avoid;
    }}

    /* ACTA + TOC */
    .acta-layout {{
      display: grid;
      grid-template-columns: 240px 1fr;
      gap: 16px;
      align-items: start;
    }}

    .toc-panel {{
      position: sticky;
      top: 118px;
      background: var(--bg-surface);
      border: 1px solid var(--border-subtle);
      border-radius: var(--radius-lg);
      padding: 14px;
      display: flex;
      flex-direction: column;
      gap: 6px;
    }}

    .toc-link {{
      text-decoration: none;
      color: var(--text-secondary);
      font-family: var(--font-mono);
      font-size: 0.75rem;
      padding: 6px 8px;
      border-radius: var(--radius-sm);
      border: 1px solid transparent;
    }}

    .toc-link:hover {{
      border-color: var(--border-subtle);
      color: var(--text-primary);
      background: var(--bg-card);
    }}

    /* MODO PRESENTACIÓN */
    .slide-stage {{
      background: var(--bg-surface);
      border: 1px solid var(--border-hover);
      border-radius: var(--radius-lg);
      padding: 26px 28px;
      min-height: 360px;
      display: flex;
      flex-direction: column;
      justify-content: space-between;
      gap: 18px;
    }}

    .view-panel {{ display: none; flex-direction: column; gap: 16px; }}
    .view-panel.active {{ display: flex; }}

    mark {{
      background: var(--text-primary);
      color: var(--bg-black);
      padding: 0 3px;
      border-radius: 3px;
    }}

    @media (max-width: 920px) {{
      .grid-2, .grid-4, .acta-layout {{ grid-template-columns: 1fr; }}
      .toc-panel {{ position: static; }}
    }}

    @media print {{
      body {{ background: #ffffff !important; color: #000000 !important; }}
      .topbar, .no-print {{ display: none !important; }}
      .view-panel {{ display: flex !important; }}
      .card, .hero-card, .turn-card, .outline-section {{
        border-color: #cccccc !important;
        background: #ffffff !important;
        color: #000000 !important;
      }}
      #view-presentacion {{ display: none !important; }}
    }}
  </style>
</head>
<body>
  <div class="shell">
    <header class="topbar">
      <div class="topbar-row">
        <div class="brand">
          <span class="brand-mark">E</span>
          <span>EVO MODO DEBATE · DOSSIER INTERACTIVO</span>
        </div>
        <nav class="nav-tabs" id="view-nav">
          <button type="button" class="tab-btn active" data-view="resumen">Resumen</button>
          <button type="button" class="tab-btn" data-view="esquema">Esquema por Puntos</button>
          <button type="button" class="tab-btn" data-view="cara">Cara a Cara</button>
          <button type="button" class="tab-btn" data-view="acta">Acta Completa</button>
          <button type="button" class="tab-btn" data-view="presentacion">Presentación</button>
        </nav>
      </div>
      <div class="controls-bar">
        <input type="text" class="search-box" id="doc-search" placeholder="Buscar argumentos, modelos, citas o palabras clave...">
        <span class="chip" id="search-count-badge">Mostrando todo</span>
        <button type="button" class="btn-sm active" data-side="all" onclick="setSideFilter('all')">Ambos bandos</button>
        <button type="button" class="btn-sm" data-side="pro" onclick="setSideFilter('pro')">Solo A Favor</button>
        <button type="button" class="btn-sm" data-side="con" onclick="setSideFilter('con')">Solo En Contra</button>
        <button type="button" class="btn-sm" id="theme-toggle-btn" onclick="togglePaperTheme()">Modo Papel</button>
        <button type="button" class="btn-sm" onclick="window.print()">Imprimir / PDF</button>
      </div>
    </header>

    <section class="hero-card" id="hero-banner"></section>

    <main id="view-resumen" class="view-panel active"></main>
    <main id="view-esquema" class="view-panel"></main>
    <main id="view-cara" class="view-panel"></main>
    <main id="view-acta" class="view-panel"></main>
    <main id="view-presentacion" class="view-panel"></main>
  </div>

  <script>
    const DEBATE_DOC = {json_safe};
    let activeView = 'resumen';
    let sideFilter = 'all';
    let searchQuery = '';
    let outlineDetailMode = 'full';
    let caraRoundFilter = 'all';
    let slideIndex = 0;

    function esc(s) {{
      return String(s ?? '').replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;');
    }}

    function matchesFilter(text, side) {{
      if (sideFilter !== 'all' && side && side !== sideFilter) return false;
      if (!searchQuery) return true;
      return String(text || '').toLowerCase().includes(searchQuery);
    }}

    function highlightText(raw) {{
      const safe = esc(raw);
      if (!searchQuery) return safe;
      try {{
        const re = new RegExp('(' + searchQuery.replace(/[.*+?^${{}}()|[\\]\\\\]/g, '\\\\$&') + ')', 'gi');
        return safe.replace(re, '<mark>$1</mark>');
      }} catch(e) {{
        return safe;
      }}
    }}

    function roundLabel(r) {{
      const num = Number(r);
      const turnsR = (DEBATE_DOC.turns || []).filter(t => Number(t.round) === num);
      if (turnsR.length && turnsR[0].round_title) return turnsR[0].round_title;
      const map = {{
        1: 'Ronda 1 · Argumentos de Apertura',
        2: 'Ronda 2 · Ataques Directos y Preguntas Cruzadas',
        3: 'Ronda 3 · Defensa Final y Réplica'
      }};
      return map[num] || ('Ronda ' + num + ' · Pregunta del Moderador');
    }}

    function renderHero() {{
      const d = DEBATE_DOC;
      const el = document.getElementById('hero-banner');
      const sp = Number(d.score_pro || 0);
      const sc = Number(d.score_con || 0);
      const tot = Math.max(1, sp + sc);
      el.innerHTML = `
        <div class="hero-kicker">
          <span>TESIS DEBATIDA · ${{esc(d.generated_at)}}</span>
          <span>JURADO: ${{esc((d.judge && d.judge.name) || 'Evo Judge')}}</span>
        </div>
        <h1 class="hero-title">${{esc(d.topic)}}</h1>
        <div class="chips-row">
          <span class="chip strong">GANADOR: ${{esc(d.winner)}} (${{sp}} vs ${{sc}})</span>
          <span class="chip">${{d.rounds}} rondas</span>
          ${{d.style_label ? `<span class="chip">${{esc(d.style_label)}}</span>` : ''}}
          ${{d.length_label ? `<span class="chip">Extensión ${{esc(d.length_label)}}</span>` : ''}}
          ${{d.simple_language ? '<span class="chip">Lenguaje simple</span>' : ''}}
          <span class="chip">${{(d.turns || []).length}} intervenciones</span>
          <span class="chip">${{Number(d.total_words || 0).toLocaleString()}} palabras</span>
          <span class="chip">${{Number(d.elapsed_s || 0).toFixed(1)}}s duración</span>
        </div>
        <div class="score-track">
          <div class="score-pro" style="width:${{((sp/tot)*100).toFixed(1)}}%"></div>
          <div class="score-con" style="width:${{((sc/tot)*100).toFixed(1)}}%"></div>
        </div>
      `;
    }}

    function renderResumen() {{
      const d = DEBATE_DOC;
      const el = document.getElementById('view-resumen');
      const crLabels = {{ logica: 'Lógica', evidencia: 'Evidencia', ataque: 'Ataque', defensa: 'Defensa' }};
      const critHtml = Object.entries(crLabels).map(([k, lbl]) => {{
        const pair = (d.criteria && d.criteria[k]) || {{ pro: 0, con: 0 }};
        const p = Number(pair.pro || 0);
        const c = Number(pair.con || 0);
        const pct = ((p / Math.max(1, p + c)) * 100).toFixed(0);
        return `
          <div class="crit-box">
            <div style="display:flex;justify-content:space-between;font-family:var(--font-mono);font-size:0.74rem;">
              <span style="color:var(--text-muted)">${{lbl}}</span>
              <strong>${{p}} vs ${{c}}</strong>
            </div>
            <div class="crit-bar"><div class="crit-bar-fill" style="width:${{pct}}%"></div></div>
          </div>
        `;
      }}).join('');

      const keyProHtml = (d.key_points_pro || []).map((p, i) => `
        <div class="point-item">
          <span class="point-tag">PUNTO A FAVOR #${{i+1}}</span>
          <div class="point-detail">${{highlightText(p)}}</div>
        </div>
      `).join('') || '<div class="point-detail">Sin puntos extraídos.</div>';

      const keyConHtml = (d.key_points_con || []).map((p, i) => `
        <div class="point-item">
          <span class="point-tag">PUNTO EN CONTRA #${{i+1}}</span>
          <div class="point-detail">${{highlightText(p)}}</div>
        </div>
      `).join('') || '<div class="point-detail">Sin puntos extraídos.</div>';

      const renderTeam = (arr) => (arr || []).map(m => `
        <div class="member-item">
          <div style="display:flex;justify-content:space-between;gap:8px;flex-wrap:wrap;">
            <strong style="font-size:0.86rem;">${{esc(m.glyph || '◆')}} ${{esc(m.name || m.id)}}</strong>
            <span class="chip">${{esc(m.provider || '')}}</span>
          </div>
          <div style="font-family:var(--font-mono);font-size:0.73rem;color:var(--text-muted);">Rol: ${{esc(m.role || '')}}</div>
          <div style="font-size:0.8rem;color:var(--text-secondary);">${{esc(m.reason || '')}}</div>
        </div>
      `).join('');

      el.innerHTML = `
        <div class="card">
          <div class="card-head">
            <span class="card-title">Puntuación por Criterios (máx. 25 c/u)</span>
            <span class="chip">A Favor ${{d.score_pro}} · En Contra ${{d.score_con}}</span>
          </div>
          <div class="grid-4">${{critHtml}}</div>
          ${{d.best_argument_pro ? `<div class="quote-box"><strong>Mejor argumento A FAVOR:</strong><br>${{highlightText(d.best_argument_pro)}}</div>` : ''}}
          ${{d.best_argument_con ? `<div class="quote-box"><strong>Mejor argumento EN CONTRA:</strong><br>${{highlightText(d.best_argument_con)}}</div>` : ''}}
          ${{d.decisive_moment ? `<div class="quote-box"><strong>Momento decisivo:</strong><br>${{highlightText(d.decisive_moment)}}</div>` : ''}}
        </div>

        <div class="grid-2">
          <div class="card">
            <div class="card-head"><span class="card-title">Síntesis · Puntos Clave A Favor</span></div>
            ${{keyProHtml}}
          </div>
          <div class="card">
            <div class="card-head"><span class="card-title">Síntesis · Puntos Clave En Contra</span></div>
            ${{keyConHtml}}
          </div>
        </div>

        <div class="card">
          <div class="card-head">
            <span class="card-title">Dictamen Razonado del Jurado</span>
            <span class="chip">${{esc((d.judge && d.judge.name) || 'Jurado')}}</span>
          </div>
          <div class="md-body">${{d.verdict_html || ''}}</div>
        </div>

        <div class="card">
          <div class="card-head">
            <span class="card-title">Formación Estratégica Seleccionada por Evo</span>
            <span class="chip">${{(d.team_pro || []).length}} vs ${{(d.team_con || []).length}}</span>
          </div>
          ${{d.strategy_note ? `<div style="font-size:0.86rem;color:var(--text-secondary);">${{esc(d.strategy_note)}}</div>` : ''}}
          <div class="grid-2">
            <div style="display:flex;flex-direction:column;gap:8px;">
              <div class="chip strong" style="align-self:flex-start;">EQUIPO A FAVOR</div>
              ${{renderTeam(d.team_pro)}}
            </div>
            <div style="display:flex;flex-direction:column;gap:8px;">
              <div class="chip" style="align-self:flex-start;">EQUIPO EN CONTRA</div>
              ${{renderTeam(d.team_con)}}
            </div>
          </div>
        </div>
      `;
    }}

    function toggleAllOutline(openState) {{
      document.querySelectorAll('#view-esquema details').forEach(det => {{ det.open = openState; }});
    }}

    function setOutlineMode(mode) {{
      outlineDetailMode = mode;
      renderEsquema();
    }}

    function renderEsquema() {{
      const d = DEBATE_DOC;
      const el = document.getElementById('view-esquema');
      const roundsHtml = [];

      for (let r = 1; r <= Number(d.rounds || 3); r++) {{
        const turnsR = (d.turns || []).filter(t => Number(t.round) === r && matchesFilter(
          (t.model_name || '') + ' ' + (t.role || '') + ' ' + (t.content || ''), t.side
        ));
        if (!turnsR.length) continue;

        const nodesHtml = turnsR.map((t, idx) => {{
          const bando = t.side === 'pro' ? 'A FAVOR' : 'EN CONTRA';
          const pts = t.points || [];
          const ptsHtml = pts.map((pt, pIdx) => `
            <div class="point-item">
              <div style="display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap;">
                <span class="point-tag">${{r}}.${{idx + 1}}.${{pIdx + 1}} · ${{esc(pt.tag || 'PUNTO')}}</span>
              </div>
              <div class="point-title">${{highlightText(pt.title || '')}}</div>
              ${{outlineDetailMode === 'full' ? `<div class="point-detail">${{highlightText(pt.text || '')}}</div>` : ''}}
            </div>
          `).join('');

          return `
            <details class="outline-node" open>
              <summary class="outline-node-head">
                <span>${{esc(t.glyph || '◆')}} [${{bando}}] ${{esc(t.model_name || '')}} · <span style="color:var(--text-muted);font-weight:500;">${{esc(t.role || '')}}</span></span>
                <span class="chip">${{pts.length}} puntos · ${{t.word_count || 0}} palabras</span>
              </summary>
              <div class="outline-points">${{ptsHtml}}</div>
            </details>
          `;
        }}).join('');

        roundsHtml.push(`
          <details class="outline-section" open>
            <summary class="outline-summary">
              <span>${{r}}. ${{esc(roundLabel(r))}}</span>
              <span class="chip">${{turnsR.length}} oradores</span>
            </summary>
            <div class="outline-body">${{nodesHtml}}</div>
          </details>
        `);
      }}

      el.innerHTML = `
        <div class="card">
          <div class="card-head">
            <span class="card-title">Esquema Estructurado del Debate (Árbol de Argumentos)</span>
            <div class="controls-bar no-print">
              <button type="button" class="btn-sm ${{outlineDetailMode === 'full' ? 'active' : ''}}" onclick="setOutlineMode('full')">Esquema detallado</button>
              <button type="button" class="btn-sm ${{outlineDetailMode === 'compact' ? 'active' : ''}}" onclick="setOutlineMode('compact')">Solo titulares</button>
              <button type="button" class="btn-sm" onclick="toggleAllOutline(true)">Expandir todo</button>
              <button type="button" class="btn-sm" onclick="toggleAllOutline(false)">Contraer todo</button>
            </div>
          </div>
          <div style="font-size:0.82rem;color:var(--text-muted);font-family:var(--font-mono);">
            Cada intervención ha sido descompuesta automáticamente en nodos numerados (Argumento, Evidencia, Ataque, Pregunta Directa y Cierre).
          </div>
        </div>
        ${{roundsHtml.join('') || '<div class="card">No hay nodos que coincidan con el filtro actual.</div>'}}
        <details class="outline-section" open>
          <summary class="outline-summary">
            <span>${{Number(d.rounds || 3) + 1}}. Resolución y Veredicto Final (${{esc(d.winner)}})</span>
            <span class="chip">A Favor ${{d.score_pro}} · En Contra ${{d.score_con}}</span>
          </summary>
          <div class="outline-body">
            <div class="point-item">
              <span class="point-tag">SÍNTESIS FINAL</span>
              <div class="point-title">Ganador: ${{esc(d.winner)}}</div>
              <div class="point-detail">${{highlightText(d.decisive_moment || '')}}</div>
            </div>
            <div class="md-body" style="padding:4px 2px;">${{d.verdict_html || ''}}</div>
          </div>
        </details>
      `;
    }}

    function setCaraRound(r) {{
      caraRoundFilter = String(r || 'all');
      renderCara();
    }}

    function renderCara() {{
      const d = DEBATE_DOC;
      const el = document.getElementById('view-cara');

      const clashesRows = (d.clashes || []).map(c => `
        <tr>
          <td><strong>${{esc(c.axis)}}</strong><br><span class="chip" style="margin-top:4px;display:inline-block;">${{esc(c.winner)}}</span></td>
          <td>${{highlightText(c.pro_claim)}}</td>
          <td>${{highlightText(c.con_claim)}}</td>
        </tr>
      `).join('');

      const roundsBtns = ['all'];
      for (let r = 1; r <= Number(d.rounds || 3); r++) roundsBtns.push(String(r));

      const roundFilterHtml = roundsBtns.map(rv => `
        <button type="button" class="btn-sm ${{caraRoundFilter === rv ? 'active' : ''}}" onclick="setCaraRound('${{rv}}')">
          ${{rv === 'all' ? 'Todas las rondas' : 'Ronda ' + rv}}
        </button>
      `).join('');

      const visible = (d.turns || []).filter(t =>
        (caraRoundFilter === 'all' || String(t.round) === caraRoundFilter) &&
        matchesFilter((t.model_name || '') + ' ' + (t.role || '') + ' ' + (t.content || ''), t.side)
      );
      const proTurns = visible.filter(t => t.side === 'pro');
      const conTurns = visible.filter(t => t.side === 'con');

      const renderCol = (arr) => arr.map(t => `
        <div class="turn-card">
          <div style="display:flex;justify-content:space-between;gap:6px;flex-wrap:wrap;">
            <strong>${{esc(t.glyph || '◆')}} ${{esc(t.model_name || '')}}</strong>
            <span class="chip">R${{t.round}} · ${{esc(t.turn_kind || '')}}</span>
          </div>
          <div style="font-family:var(--font-mono);font-size:0.72rem;color:var(--text-muted);">${{esc(t.role || '')}} · ${{t.word_count || 0}} palabras</div>
          <div class="md-body">${{t.content_html || esc(t.content || '')}}</div>
        </div>
      `).join('') || '<div class="point-detail">Sin intervenciones visibles con este filtro.</div>';

      el.innerHTML = `
        <div class="card">
          <div class="card-head">
            <span class="card-title">Matriz de Choques Principales</span>
            <span class="chip">${{(d.clashes || []).length}} ejes enfrentados</span>
          </div>
          <div style="overflow:auto;">
            <table class="clash-table">
              <thead><tr><th style="width:18%;">Eje / Balance</th><th style="width:41%;">Postura A Favor</th><th style="width:41%;">Postura En Contra</th></tr></thead>
              <tbody>${{clashesRows}}</tbody>
            </table>
          </div>
        </div>

        <div class="card">
          <div class="card-head">
            <span class="card-title">Comparativa Directa Bando vs Bando</span>
            <div class="controls-bar">${{roundFilterHtml}}</div>
          </div>
          <div class="grid-2">
            <div style="display:flex;flex-direction:column;gap:10px;">
              <div class="chip strong" style="align-self:flex-start;">A FAVOR (${{proTurns.length}})</div>
              ${{renderCol(proTurns)}}
            </div>
            <div style="display:flex;flex-direction:column;gap:10px;">
              <div class="chip" style="align-self:flex-start;">EN CONTRA (${{conTurns.length}})</div>
              ${{renderCol(conTurns)}}
            </div>
          </div>
        </div>
      `;
    }}

    function renderActa() {{
      const d = DEBATE_DOC;
      const el = document.getElementById('view-acta');
      const tocLinks = ['<a class="toc-link" href="#acta-equipos">1. Equipos y Estrategia</a>'];
      const blocks = [];

      for (let r = 1; r <= Number(d.rounds || 3); r++) {{
        tocLinks.push(`<a class="toc-link" href="#acta-ronda-${{r}}">${{r + 1}}. ${{esc(roundLabel(r))}}</a>`);
        const turnsR = (d.turns || []).filter(t => Number(t.round) === r && matchesFilter(
          (t.model_name || '') + ' ' + (t.role || '') + ' ' + (t.content || ''), t.side
        ));
        const turnsHtml = turnsR.map(t => `
          <div class="turn-card">
            <div style="display:flex;justify-content:space-between;gap:8px;flex-wrap:wrap;">
              <strong>${{esc(t.glyph || '◆')}} [${{t.side === 'pro' ? 'A FAVOR' : 'EN CONTRA'}}] ${{esc(t.model_name || '')}}</strong>
              <div class="chips-row">
                <span class="chip">${{esc(t.turn_kind || '')}}</span>
                <span class="chip">${{t.word_count || 0}} palabras</span>
                <span class="chip">${{((t.elapsed_ms || 0)/1000).toFixed(1)}}s</span>
              </div>
            </div>
            <div style="font-family:var(--font-mono);font-size:0.72rem;color:var(--text-muted);">${{esc(t.role || '')}}</div>
            <div class="md-body">${{t.content_html || esc(t.content || '')}}</div>
          </div>
        `).join('') || '<div class="point-detail">Sin intervenciones con este filtro.</div>';

        blocks.push(`
          <section class="card" id="acta-ronda-${{r}}">
            <div class="card-head">
              <span class="card-title">${{esc(roundLabel(r))}}</span>
              <span class="chip">${{turnsR.length}} turnos</span>
            </div>
            ${{turnsHtml}}
          </section>
        `);
      }}
      tocLinks.push(`<a class="toc-link" href="#acta-veredicto">${{Number(d.rounds || 3) + 2}}. Veredicto Final</a>`);

      el.innerHTML = `
        <div class="acta-layout">
          <aside class="toc-panel no-print">
            <div class="card-title" style="margin-bottom:4px;">Índice del Acta</div>
            ${{tocLinks.join('')}}
          </aside>
          <div style="display:flex;flex-direction:column;gap:14px;">
            <section class="card" id="acta-equipos">
              <div class="card-head"><span class="card-title">Equipos y Rol de Selección</span></div>
              <p style="font-size:0.86rem;color:var(--text-secondary);">${{esc(d.strategy_note || '')}}</p>
              <div style="font-family:var(--font-mono);font-size:0.76rem;color:var(--text-muted);">
                <strong>A Favor:</strong> ${{(d.team_pro || []).map(m => esc(m.name) + ' (' + esc(m.role) + ')').join(' · ')}}<br>
                <strong>En Contra:</strong> ${{(d.team_con || []).map(m => esc(m.name) + ' (' + esc(m.role) + ')').join(' · ')}}
              </div>
            </section>
            ${{blocks.join('')}}
            <section class="card" id="acta-veredicto">
              <div class="card-head">
                <span class="card-title">Veredicto del Jurado · ${{esc(d.winner)}}</span>
                <span class="chip strong">${{d.score_pro}} vs ${{d.score_con}}</span>
              </div>
              <div class="md-body">${{d.verdict_html || ''}}</div>
            </section>
          </div>
        </div>
      `;
    }}

    function buildSlides() {{
      const d = DEBATE_DOC;
      const slides = [{{
        kicker: 'DIAPOSITIVA 1 · APERTURA Y ALINEACIÓN',
        title: d.topic,
        badge: `${{d.rounds}} Rondas · ${{(d.team_pro||[]).length}} vs ${{(d.team_con||[]).length}}`,
        body: `
          <div class="quote-box">${{esc(d.strategy_note || '')}}</div>
          <div class="grid-2" style="margin-top:10px;">
            <div class="member-item"><strong>A FAVOR</strong><div>${{(d.team_pro||[]).map(m => esc(m.name) + ' — ' + esc(m.role)).join('<br>')}}</div></div>
            <div class="member-item"><strong>EN CONTRA</strong><div>${{(d.team_con||[]).map(m => esc(m.name) + ' — ' + esc(m.role)).join('<br>')}}</div></div>
          </div>
        `
      }}];
      (d.turns || []).forEach(t => {{
        const bando = t.side === 'pro' ? 'EQUIPO A FAVOR' : 'EQUIPO EN CONTRA';
        slides.push({{
          kicker: `RONDA ${{t.round}} · ${{bando}} · ${{String(t.turn_kind || '').toUpperCase()}}`,
          title: `${{t.glyph || '◆'}} ${{t.model_name || ''}} — ${{t.role || ''}}`,
          badge: `${{t.word_count || 0}} palabras`,
          body: `
            <div class="md-body">${{t.content_html || ''}}</div>
            ${{(t.points && t.points.length) ? `<div class="quote-box" style="margin-top:8px;"><strong>Puntos clave:</strong><br>${{t.points.map(p => '• ' + esc(p.title)).join('<br>')}}</div>` : ''}}
          `
        }});
      }});
      slides.push({{
        kicker: 'VEREDICTO FINAL DEL TRIBUNAL',
        title: `GANADOR: ${{d.winner}} (${{d.score_pro}} vs ${{d.score_con}})`,
        badge: (d.judge && d.judge.name) || 'Evo Judge',
        body: `
          ${{d.decisive_moment ? `<div class="quote-box" style="margin-bottom:10px;"><strong>Momento decisivo:</strong> ${{esc(d.decisive_moment)}}</div>` : ''}}
          <div class="md-body">${{d.verdict_html || ''}}</div>
        `
      }});
      return slides;
    }}

    function moveSlide(delta) {{
      const slides = buildSlides();
      slideIndex = Math.max(0, Math.min(slides.length - 1, slideIndex + delta));
      renderPresentacion();
    }}

    function renderPresentacion() {{
      const el = document.getElementById('view-presentacion');
      const slides = buildSlides();
      if (slideIndex >= slides.length) slideIndex = 0;
      const cur = slides[slideIndex];
      const pct = (((slideIndex + 1) / slides.length) * 100).toFixed(0);
      el.innerHTML = `
        <div class="slide-stage">
          <div>
            <div class="hero-kicker">
              <span>${{esc(cur.kicker)}}</span>
              <span class="chip">${{slideIndex + 1}} / ${{slides.length}} · ${{esc(cur.badge)}}</span>
            </div>
            <h2 style="font-size:1.25rem;margin:10px 0 14px;">${{esc(cur.title)}}</h2>
            <div>${{cur.body}}</div>
          </div>
          <div>
            <div class="score-track" style="height:5px;margin-bottom:12px;">
              <div class="score-pro" style="width:${{pct}}%;"></div>
            </div>
            <div style="display:flex;justify-content:space-between;align-items:center;gap:10px;">
              <button type="button" class="tab-btn" onclick="moveSlide(-1)" ${{slideIndex === 0 ? 'disabled' : ''}}>← Anterior</button>
              <span style="font-family:var(--font-mono);font-size:0.74rem;color:var(--text-muted);">Usa las flechas ← / → del teclado</span>
              <button type="button" class="tab-btn" onclick="moveSlide(1)" ${{slideIndex === slides.length - 1 ? 'disabled' : ''}}>Siguiente →</button>
            </div>
          </div>
        </div>
      `;
    }}

    function updateSearchCount() {{
      const d = DEBATE_DOC;
      const total = (d.turns || []).length;
      const matched = (d.turns || []).filter(t => matchesFilter(
        (t.model_name || '') + ' ' + (t.role || '') + ' ' + (t.content || ''), t.side
      )).length;
      const badge = document.getElementById('search-count-badge');
      if (badge) {{
        badge.textContent = (searchQuery || sideFilter !== 'all') ? `${{matched}} / ${{total}} turnos` : 'Mostrando todo';
      }}
    }}

    function renderAll() {{
      renderResumen();
      renderEsquema();
      renderCara();
      renderActa();
      renderPresentacion();
      updateSearchCount();
    }}

    function switchView(view) {{
      activeView = view;
      document.querySelectorAll('#view-nav .tab-btn').forEach(b => {{
        b.classList.toggle('active', b.dataset.view === view);
      }});
      document.querySelectorAll('.view-panel').forEach(p => {{
        p.classList.toggle('active', p.id === 'view-' + view);
      }});
    }}

    function setSideFilter(side) {{
      sideFilter = side;
      document.querySelectorAll('[data-side]').forEach(b => {{
        b.classList.toggle('active', b.dataset.side === side);
      }});
      renderAll();
    }}

    function togglePaperTheme() {{
      const isPaper = document.body.classList.toggle('paper-theme');
      const btn = document.getElementById('theme-toggle-btn');
      if (btn) btn.textContent = isPaper ? 'Modo Oscuro' : 'Modo Papel';
    }}

    document.querySelectorAll('#view-nav .tab-btn').forEach(btn => {{
      btn.addEventListener('click', () => switchView(btn.dataset.view));
    }});

    document.getElementById('doc-search')?.addEventListener('input', (e) => {{
      searchQuery = String(e.target.value || '').trim().toLowerCase();
      renderAll();
    }});

    document.addEventListener('keydown', (e) => {{
      if (activeView !== 'presentacion' || document.activeElement?.tagName === 'INPUT') return;
      if (e.key === 'ArrowRight') moveSlide(1);
      if (e.key === 'ArrowLeft') moveSlide(-1);
    }});

    renderHero();
    renderAll();
  </script>
</body>
</html>
"""

    stats = {
        "turns": len(doc["turns"]),
        "total_points": sum(len(t.get("points") or []) for t in doc["turns"]),
        "clashes": len(doc["clashes"]),
        "size_bytes": len(html_out.encode("utf-8")),
    }
    return filename, html_out, stats
