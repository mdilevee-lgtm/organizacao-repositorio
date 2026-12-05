from __future__ import annotations

import html
import json
import re
from typing import Any

from agents.brand_system import BrandDesignSystem

COMPONENT_TYPES = (
    "title_card",
    "bar_chart",
    "line_chart",
    "kpi_card",
    "comparison",
    "lower_third",
)

_NUMBER_TOKEN_RE = re.compile(
    r"(?:R\$\s*)?\d+(?:[.,]\d+)?\s*(?:%|TB/s|GB/s|MB/s|GB|TB|MB|ms|ns|GHz|MHz|nm|x|×|mil|milhões|bilhões)?",
    re.IGNORECASE,
)


def _esc(value: Any) -> str:
    return html.escape(str(value or ""), quote=True)


def _safe_id(value: str, fallback: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9_-]+", "-", value).strip("-")
    return cleaned or fallback


def _extract_numeric_token(text: str) -> str | None:
    match = _NUMBER_TOKEN_RE.search(text or "")
    return match.group(0).strip() if match else None


def _infer_motif(analogy: str, channel: str) -> str:
    topic = (analogy or "").casefold()
    if any(word in topic for word in ("chip", "memória", "memoria", "hbm", "gpu", "processador", "silício")):
        return "chip"
    if any(word in topic for word in ("fluxo", "caminho", "dados", "fila", "conex", "gargalo")):
        return "flow"
    if any(word in topic for word in ("moeda", "juros", "saldo", "preço", "custo", "inflação", "renda")):
        return "coins"
    return "chip" if channel == "Tech & Chips" else "bars"


def infer_scene_component(
    scene: dict[str, Any],
    *,
    scene_index: int,
    total_scenes: int,
    channel: str,
) -> tuple[str, dict[str, Any]]:
    """Return normalized (component_type, component_props) for any scene, including legacy scripts."""
    explicit_type = str(scene.get("component_type") or "").strip()
    explicit_props = scene.get("component_props")
    if explicit_type in COMPONENT_TYPES and isinstance(explicit_props, dict) and explicit_props:
        return explicit_type, dict(explicit_props)

    title = str(scene.get("top_title") or "").strip()
    narration = str(scene.get("narration") or "").strip()
    highlights = [str(item).strip() for item in scene.get("caption_highlights", []) if str(item).strip()]
    analogy = str(scene.get("analogy_visual") or "").strip()
    role = str(scene.get("role") or "").strip().casefold()
    combined = f"{title} {analogy} {narration}".casefold()

    if explicit_type == "kpi_card" or (not explicit_type and role != "hook" and _extract_numeric_token(narration)):
        token = _extract_numeric_token(narration) or "100%"
        return "kpi_card", {
            "label": title or "INDICADOR",
            "value": token,
            "delta": highlights[0] if highlights else "",
            "delta_tone": "positive",
            "context": highlights[1] if len(highlights) > 1 else (highlights[0] if highlights else narration[:90]),
        }

    if explicit_type == "comparison" or (
        not explicit_type and any(k in combined for k in ("antes", "depois", "compar", "versus", "menor", "maior", "gargalo"))
        and scene_index > 0
    ):
        left_label = highlights[0] if highlights else "CENÁRIO BASE"
        right_label = highlights[-1] if len(highlights) > 1 else "COM OTIMIZAÇÃO"
        return "comparison", {
            "title": title,
            "left": {"title": "Modelo Atual", "points": [left_label], "tone": "alert"},
            "right": {"title": "Com Ajuste", "points": [right_label], "tone": "positive"},
            "verdict": highlights[1] if len(highlights) > 2 else "",
        }

    if explicit_type in ("bar_chart", "line_chart") or (not explicit_type and scene_index == total_scenes - 1 and total_scenes >= 3):
        labels = highlights[:4] if highlights else ["Etapa 1", "Etapa 2", "Etapa 3"]
        while len(labels) < 3:
            labels.append(f"Ponto {len(labels) + 1}")
        items = [
            {"label": label[:18], "value": round(35 + idx * 22, 1), "highlight": idx == len(labels) - 1}
            for idx, label in enumerate(labels)
        ]
        if explicit_type == "line_chart":
            return "line_chart", {"chart_title": title, "unit": "", "points": items}
        return "bar_chart", {"chart_title": title, "unit": "", "items": items}

    return "title_card", {
        "eyebrow": f"{channel.upper()} · {scene_index + 1:02d}/{total_scenes:02d}",
        "title": title,
        "subtitle": highlights[0] if highlights else "",
        "badge": role.upper() if role else "DESTAQUE",
        "visual_motif": _infer_motif(analogy, channel),
    }


def _brand_css_vars(brand: BrandDesignSystem, aspect: str) -> str:
    p = brand.palette
    t = brand.typography
    m = brand.margins_for(aspect)
    c = brand.captions
    is_vertical = aspect == "9:16"
    title_size = t.title_size_vertical if is_vertical else t.title_size_wide
    body_size = t.body_size_vertical if is_vertical else t.body_size_wide
    caption_size = t.caption_size_vertical if is_vertical else t.caption_size_wide
    return f"""
      :root {{
        --bg-primary: {p.bg_primary};
        --bg-secondary: {p.bg_secondary};
        --surface: {p.surface};
        --surface-alt: {p.surface_alt};
        --border: {p.border};
        --text-primary: {p.text_primary};
        --text-secondary: {p.text_secondary};
        --text-muted: {p.text_muted};
        --accent-primary: {p.accent_primary};
        --accent-secondary: {p.accent_secondary};
        --accent-positive: {p.accent_positive};
        --accent-danger: {p.accent_danger};
        --grid-line: {p.grid_line};
        --shadow: {p.shadow};
        --font-display: '{t.display_font}', 'Inter', sans-serif;
        --font-body: '{t.body_font}', sans-serif;
        --font-mono: '{t.mono_font}', monospace;
        --title-size: {title_size}px;
        --body-size: {body_size}px;
        --caption-size: {caption_size}px;
        --safe-top: {m.top}px;
        --safe-right: {m.right}px;
        --safe-bottom: {m.bottom}px;
        --safe-left: {m.left}px;
        --safe-lower-right: {m.lower_rail_right}px;
        --caption-bottom: {m.caption_bottom}px;
        --caption-max-width: {m.caption_max_width}px;
        --cap-bg: {c.container_bg};
        --cap-border: {c.container_border};
        --cap-text: {c.text_color};
        --cap-active-fg: {c.active_word_color};
        --cap-active-bg: {c.active_word_bg};
        --cap-highlight: {c.highlight_color};
        --cap-radius: {c.border_radius}px;
      }}
    """


def _motif_svg(motif: str, accent: str, secondary: str, muted: str) -> str:
    if motif == "chip":
        return f"""
        <svg viewBox="0 0 220 220" width="180" height="180" aria-hidden="true">
          <rect x="46" y="46" width="128" height="128" rx="18" fill="none" stroke="{accent}" stroke-width="4"/>
          <rect x="74" y="74" width="72" height="72" rx="10" fill="{accent}" fill-opacity="0.18" stroke="{secondary}" stroke-width="3"/>
          <line x1="20" y1="80" x2="46" y2="80" stroke="{muted}" stroke-width="4" stroke-linecap="round"/>
          <line x1="20" y1="110" x2="46" y2="110" stroke="{accent}" stroke-width="4" stroke-linecap="round"/>
          <line x1="20" y1="140" x2="46" y2="140" stroke="{muted}" stroke-width="4" stroke-linecap="round"/>
          <line x1="174" y1="80" x2="200" y2="80" stroke="{muted}" stroke-width="4" stroke-linecap="round"/>
          <line x1="174" y1="110" x2="200" y2="110" stroke="{accent}" stroke-width="4" stroke-linecap="round"/>
          <line x1="174" y1="140" x2="200" y2="140" stroke="{muted}" stroke-width="4" stroke-linecap="round"/>
          <line x1="80" y1="20" x2="80" y2="46" stroke="{muted}" stroke-width="4" stroke-linecap="round"/>
          <line x1="110" y1="20" x2="110" y2="46" stroke="{secondary}" stroke-width="4" stroke-linecap="round"/>
          <line x1="140" y1="20" x2="140" y2="46" stroke="{muted}" stroke-width="4" stroke-linecap="round"/>
          <line x1="80" y1="174" x2="80" y2="200" stroke="{muted}" stroke-width="4" stroke-linecap="round"/>
          <line x1="110" y1="174" x2="110" y2="200" stroke="{secondary}" stroke-width="4" stroke-linecap="round"/>
          <line x1="140" y1="174" x2="140" y2="200" stroke="{muted}" stroke-width="4" stroke-linecap="round"/>
        </svg>"""
    if motif == "flow":
        return f"""
        <svg viewBox="0 0 260 140" width="220" height="120" aria-hidden="true">
          <path d="M 24 96 C 72 24, 118 24, 130 70 C 142 116, 188 116, 236 44" fill="none" stroke="{accent}" stroke-width="5" stroke-linecap="round"/>
          <circle cx="24" cy="96" r="10" fill="{secondary}"/>
          <circle cx="130" cy="70" r="10" fill="{accent}"/>
          <circle cx="236" cy="44" r="12" fill="{secondary}"/>
        </svg>"""
    return f"""
    <svg viewBox="0 0 220 140" width="190" height="120" aria-hidden="true">
      <rect x="24" y="68" width="32" height="52" rx="8" fill="{muted}" fill-opacity="0.35"/>
      <rect x="74" y="44" width="32" height="76" rx="8" fill="{secondary}" fill-opacity="0.85"/>
      <rect x="124" y="22" width="32" height="98" rx="8" fill="{accent}"/>
      <rect x="174" y="52" width="24" height="68" rx="8" fill="{muted}" fill-opacity="0.35"/>
    </svg>"""


def _render_component_markup_and_js(
    comp_id: str,
    component_type: str,
    props: dict[str, Any],
    *,
    brand: BrandDesignSystem,
    aspect: str,
    duration: float,
) -> tuple[str, str, str]:
    """Return (extra_css, body_html, gsap_js) for the requested component."""
    p = brand.palette
    rhythm = brand.rhythm
    enter_dur = min(rhythm.enter_duration, max(0.18, duration * 0.28))
    exit_dur = min(rhythm.exit_duration, max(0.12, duration * 0.14))
    exit_at = max(enter_dur + 0.15, duration - exit_dur - 0.04)
    is_vertical = aspect == "9:16"

    if component_type == "bar_chart":
        chart_title = _esc(props.get("chart_title") or "Comparação")
        unit = _esc(props.get("unit") or "")
        source_note = _esc(props.get("source_note") or "")
        raw_items = props.get("items") or []
        items = [item for item in raw_items if isinstance(item, dict)][:5]
        if not items:
            items = [{"label": "Base", "value": 40}, {"label": "Meta", "value": 85, "highlight": True}]
        max_val = max(float(item.get("value", 1) or 1) for item in items) or 1.0
        bars_html = []
        for idx, item in enumerate(items):
            val = float(item.get("value", 0) or 0)
            pct = max(12.0, min(100.0, (val / max_val) * 100.0))
            hl = bool(item.get("highlight"))
            val_fmt = f"{val:g}{unit}"
            bars_html.append(f"""
              <div class="bar-col">
                <div class="bar-val" id="{comp_id}-bval-{idx}">{_esc(val_fmt)}</div>
                <div class="bar-track">
                  <div class="bar-fill {'is-hl' if hl else ''}" id="{comp_id}-bfill-{idx}" style="height:{pct:.1f}%"></div>
                </div>
                <div class="bar-label">{_esc(item.get('label', ''))}</div>
              </div>""")
        extra_css = f"""
          .chart-card {{
            background: var(--surface); border: 2px solid var(--border); border-radius: 24px;
            padding: {'26px 24px' if is_vertical else '34px 40px'};
            box-shadow: 0 22px 48px var(--shadow); display: flex; flex-direction: column; gap: 18px;
          }}
          .chart-title {{ font-family: var(--font-display); font-size: {'36px' if is_vertical else '40px'}; font-weight: 700; color: var(--text-primary); line-height: 1.15; }}
          .bar-grid {{ display: grid; grid-template-columns: repeat({len(items)}, minmax(0, 1fr)); gap: {'14px' if is_vertical else '26px'}; align-items: end; height: {'270px' if is_vertical else '330px'}; padding-top: 12px; border-bottom: 2px solid var(--border); }}
          .bar-col {{ display: flex; flex-direction: column; align-items: center; justify-content: flex-end; height: 100%; gap: 10px; }}
          .bar-val {{ font-family: var(--font-mono); font-size: {'28px' if is_vertical else '28px'}; font-weight: 700; color: var(--text-primary); font-variant-numeric: tabular-nums; }}
          .bar-track {{ width: 100%; max-width: 110px; flex: 1; display: flex; align-items: flex-end; justify-content: center; }}
          .bar-fill {{ width: 100%; border-radius: 12px 12px 4px 4px; background: var(--text-muted); transform-origin: bottom center; }}
          .bar-fill.is-hl {{ background: linear-gradient(180deg, var(--accent-primary), var(--accent-secondary)); }}
          .bar-label {{ font-family: var(--font-body); font-size: {'28px' if is_vertical else '26px'}; font-weight: 600; color: var(--text-secondary); text-align: center; padding-bottom: 10px; }}
          .chart-source {{ font-family: var(--font-mono); font-size: 28px; color: var(--text-muted); }}
        """
        body_html = f"""
          <div class="chart-card" id="{comp_id}-card">
            <div class="chart-title" id="{comp_id}-title">{chart_title}</div>
            <div class="bar-grid">{''.join(bars_html)}</div>
            {f'<div class="chart-source">{source_note}</div>' if source_note else ''}
          </div>
        """
        bar_tweens = "\n".join(
            f'tl.fromTo("#{comp_id}-bfill-{idx}", {{ scaleY: 0 }}, {{ scaleY: 1, duration: {enter_dur + 0.14:.2f}, ease: "{rhythm.enter_ease}" }}, {0.18 + idx * rhythm.stagger:.2f});\n'
            f'tl.fromTo("#{comp_id}-bval-{idx}", {{ opacity: 0, y: 10 }}, {{ opacity: 1, y: 0, duration: 0.22, ease: "power2.out" }}, {0.30 + idx * rhythm.stagger:.2f});'
            for idx in range(len(items))
        )
        gsap_js = f"""
          tl.fromTo("#{comp_id}-card", {{ opacity: 0, y: 24 }}, {{ opacity: 1, y: 0, duration: {enter_dur:.2f}, ease: "{rhythm.enter_ease}" }}, 0.04);
          {bar_tweens}
          tl.to("#{comp_id}-card", {{ opacity: 0, y: -14, duration: {exit_dur:.2f}, ease: "{rhythm.exit_ease}" }}, {exit_at:.2f});
        """
        return extra_css, body_html, gsap_js

    if component_type == "line_chart":
        chart_title = _esc(props.get("chart_title") or "Evolução")
        unit = _esc(props.get("unit") or "")
        raw_pts = props.get("points") or []
        pts = [pt for pt in raw_pts if isinstance(pt, dict)][:8]
        if len(pts) < 2:
            pts = [{"label": "Início", "value": 20}, {"label": "Meio", "value": 55}, {"label": "Atual", "value": 92}]
        vals = [float(pt.get("value", 0) or 0) for pt in pts]
        min_v, max_v = min(vals), max(vals)
        span = (max_v - min_v) or 1.0
        w_svg, h_svg = 600, 260
        pad_x, pad_y = 44, 34
        coords = []
        for idx, pt in enumerate(pts):
            x = pad_x + (idx / max(1, len(pts) - 1)) * (w_svg - 2 * pad_x)
            y = h_svg - pad_y - ((float(pt.get("value", 0) or 0) - min_v) / span) * (h_svg - 2 * pad_y)
            coords.append((x, y, pt))
        path_d = " ".join(f"{'M' if idx == 0 else 'L'} {x:.1f} {y:.1f}" for idx, (x, y, _) in enumerate(coords))
        hl_idx = int(props.get("highlight_index", len(coords) - 1))
        hl_idx = max(0, min(len(coords) - 1, hl_idx))
        hx, hy, hpt = coords[hl_idx]
        dots_svg = "".join(
            f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{"9" if idx == hl_idx else "5"}" fill="{p.accent_secondary if idx == hl_idx else p.accent_primary}" />'
            for idx, (x, y, _) in enumerate(coords)
        )
        labels_html = "".join(f'<span>{_esc(pt.get("label", ""))}</span>' for _, _, pt in coords)
        extra_css = f"""
          .line-card {{
            background: var(--surface); border: 2px solid var(--border); border-radius: 24px;
            padding: {'24px' if is_vertical else '32px 40px'}; box-shadow: 0 22px 48px var(--shadow);
            display: flex; flex-direction: column; gap: 14px;
          }}
          .line-title {{ font-family: var(--font-display); font-size: {'34px' if is_vertical else '40px'}; font-weight: 700; color: var(--text-primary); }}
          .line-badge {{ align-self: flex-start; font-family: var(--font-mono); font-size: 28px; font-weight: 700; color: var(--accent-primary); background: var(--surface-alt); border: 1px solid var(--border); padding: 6px 14px; border-radius: 999px; }}
          .line-labels {{ display: flex; justify-content: space-between; font-family: var(--font-mono); font-size: 28px; color: var(--text-muted); padding: 0 12px; }}
        """
        body_html = f"""
          <div class="line-card" id="{comp_id}-card">
            <div class="line-title">{chart_title}</div>
            <div class="line-badge" id="{comp_id}-badge">{_esc(hpt.get('label', ''))}: {_esc(f"{float(hpt.get('value', 0) or 0):g}{unit}")}</div>
            <svg viewBox="0 0 {w_svg} {h_svg}" width="100%" height="{'230' if is_vertical else '290'}">
              <line x1="{pad_x}" y1="{h_svg - pad_y}" x2="{w_svg - pad_x}" y2="{h_svg - pad_y}" stroke="{p.border}" stroke-width="2"/>
              <path id="{comp_id}-path" d="{path_d}" fill="none" stroke="{p.accent_primary}" stroke-width="6" stroke-linecap="round" stroke-linejoin="round" stroke-dasharray="1200" stroke-dashoffset="1200"/>
              <g id="{comp_id}-dots">{dots_svg}</g>
            </svg>
            <div class="line-labels">{labels_html}</div>
          </div>
        """
        gsap_js = f"""
          tl.fromTo("#{comp_id}-card", {{ opacity: 0, y: 20 }}, {{ opacity: 1, y: 0, duration: {enter_dur:.2f}, ease: "{rhythm.enter_ease}" }}, 0.04);
          tl.fromTo("#{comp_id}-path", {{ strokeDashoffset: 1200 }}, {{ strokeDashoffset: 0, duration: {max(0.55, enter_dur * 2):.2f}, ease: "power2.out" }}, 0.18);
          tl.fromTo("#{comp_id}-dots", {{ opacity: 0 }}, {{ opacity: 1, duration: 0.25 }}, 0.45);
          tl.fromTo("#{comp_id}-badge", {{ opacity: 0, scale: 0.92 }}, {{ opacity: 1, scale: 1, duration: 0.26, ease: "back.out(1.4)" }}, 0.48);
          tl.to("#{comp_id}-card", {{ opacity: 0, duration: {exit_dur:.2f}, ease: "{rhythm.exit_ease}" }}, {exit_at:.2f});
        """
        return extra_css, body_html, gsap_js

    if component_type == "kpi_card":
        label = _esc(props.get("label") or "DESTAQUE")
        value = _esc(props.get("value") or "—")
        delta = _esc(props.get("delta") or "")
        tone = str(props.get("delta_tone") or "positive")
        context = _esc(props.get("context") or "")
        delta_color = p.accent_danger if tone == "negative" else (p.accent_secondary if tone == "neutral" else p.accent_positive)
        extra_css = f"""
          .kpi-card {{
            background: var(--surface); border: 2px solid var(--accent-primary); border-radius: 28px;
            padding: {'32px 28px' if is_vertical else '44px 52px'}; box-shadow: 0 24px 52px var(--shadow);
            display: flex; flex-direction: column; gap: 16px;
          }}
          .kpi-label {{ font-family: var(--font-mono); font-size: {'28px' if is_vertical else '28px'}; letter-spacing: 0.08em; text-transform: uppercase; color: var(--accent-secondary); font-weight: 700; }}
          .kpi-value {{ font-family: var(--font-display); font-size: {'86px' if is_vertical else '118px'}; font-weight: 800; line-height: 1.02; color: var(--text-primary); font-variant-numeric: tabular-nums; letter-spacing: -0.02em; }}
          .kpi-delta {{ align-self: flex-start; font-family: var(--font-mono); font-size: {'28px' if is_vertical else '28px'}; font-weight: 700; color: {delta_color}; background: var(--surface-alt); border: 1px solid {delta_color}; padding: 8px 16px; border-radius: 12px; }}
          .kpi-context {{ font-family: var(--font-body); font-size: {'28px' if is_vertical else '30px'}; line-height: 1.38; color: var(--text-secondary); }}
        """
        body_html = f"""
          <div class="kpi-card" id="{comp_id}-card">
            <div class="kpi-label" id="{comp_id}-lbl">{label}</div>
            <div class="kpi-value" id="{comp_id}-val">{value}</div>
            {f'<div class="kpi-delta" id="{comp_id}-delta">{delta}</div>' if delta else ''}
            {f'<div class="kpi-context" id="{comp_id}-ctx">{context}</div>' if context else ''}
          </div>
        """
        delta_tween = f'tl.fromTo("#{comp_id}-delta", {{ opacity: 0, x: -16 }}, {{ opacity: 1, x: 0, duration: 0.25, ease: "{rhythm.enter_ease}" }}, 0.34);' if delta else ""
        ctx_tween = f'tl.fromTo("#{comp_id}-ctx", {{ opacity: 0 }}, {{ opacity: 1, duration: 0.25 }}, 0.42);' if context else ""
        gsap_js = f"""
          tl.fromTo("#{comp_id}-card", {{ opacity: 0, scale: 0.96 }}, {{ opacity: 1, scale: 1, duration: {enter_dur:.2f}, ease: "{rhythm.enter_ease}" }}, 0.04);
          tl.fromTo("#{comp_id}-val", {{ opacity: 0, y: 18 }}, {{ opacity: 1, y: 0, duration: {enter_dur + 0.12:.2f}, ease: "{rhythm.enter_ease}" }}, 0.16);
          {delta_tween}
          {ctx_tween}
          tl.to("#{comp_id}-card", {{ opacity: 0, duration: {exit_dur:.2f}, ease: "{rhythm.exit_ease}" }}, {exit_at:.2f});
        """
        return extra_css, body_html, gsap_js

    if component_type == "comparison":
        comp_title = _esc(props.get("title") or "Comparativo")
        left = props.get("left") if isinstance(props.get("left"), dict) else {}
        right = props.get("right") if isinstance(props.get("right"), dict) else {}
        verdict = _esc(props.get("verdict") or "")
        left_pts = "".join(f"<li>{_esc(pt)}</li>" for pt in (left.get("points") or [])[:3])
        right_pts = "".join(f"<li>{_esc(pt)}</li>" for pt in (right.get("points") or [])[:3])
        extra_css = f"""
          .cmp-wrap {{ display: flex; flex-direction: column; gap: 16px; }}
          .cmp-heading {{ font-family: var(--font-display); font-size: {'36px' if is_vertical else '44px'}; font-weight: 700; color: var(--text-primary); }}
          .cmp-grid {{ display: grid; grid-template-columns: {'1fr' if is_vertical else '1fr auto 1fr'}; gap: {'14px' if is_vertical else '22px'}; align-items: stretch; }}
          .cmp-col {{ background: var(--surface); border: 2px solid var(--border); border-radius: 22px; padding: {'20px 22px' if is_vertical else '30px 32px'}; box-shadow: 0 18px 40px var(--shadow); display: flex; flex-direction: column; gap: 10px; }}
          .cmp-col.is-right {{ border-color: var(--accent-primary); }}
          .cmp-col.is-left {{ border-color: var(--accent-secondary); }}
          .cmp-col-title {{ font-family: var(--font-mono); font-size: {'28px' if is_vertical else '28px'}; font-weight: 700; text-transform: uppercase; color: var(--accent-secondary); }}
          .cmp-col.is-right .cmp-col-title {{ color: var(--accent-primary); }}
          .cmp-col-val {{ font-family: var(--font-display); font-size: {'38px' if is_vertical else '48px'}; font-weight: 800; color: var(--text-primary); }}
          .cmp-pts {{ list-style: none; display: flex; flex-direction: column; gap: 8px; font-family: var(--font-body); font-size: {'28px' if is_vertical else '28px'}; color: var(--text-secondary); line-height: 1.35; }}
          .cmp-vs {{ align-self: center; justify-self: center; font-family: var(--font-mono); font-weight: 800; font-size: 28px; color: var(--bg-primary); background: var(--accent-secondary); padding: 8px 16px; border-radius: 999px; }}
          .cmp-verdict {{ font-family: var(--font-mono); font-size: 28px; color: var(--accent-primary); font-weight: 700; }}
        """
        body_html = f"""
          <div class="cmp-wrap" id="{comp_id}-wrap">
            <div class="cmp-heading">{comp_title}</div>
            <div class="cmp-grid">
              <div class="cmp-col is-left" id="{comp_id}-left">
                <div class="cmp-col-title">{_esc(left.get('title') or 'Antes')}</div>
                {f'<div class="cmp-col-val">{_esc(left.get("value"))}</div>' if left.get("value") else ''}
                <ul class="cmp-pts">{left_pts}</ul>
              </div>
              <div class="cmp-vs" id="{comp_id}-vs">VS</div>
              <div class="cmp-col is-right" id="{comp_id}-right">
                <div class="cmp-col-title">{_esc(right.get('title') or 'Depois')}</div>
                {f'<div class="cmp-col-val">{_esc(right.get("value"))}</div>' if right.get("value") else ''}
                <ul class="cmp-pts">{right_pts}</ul>
              </div>
            </div>
            {f'<div class="cmp-verdict" id="{comp_id}-verdict">{verdict}</div>' if verdict else ''}
          </div>
        """
        gsap_js = f"""
          tl.fromTo("#{comp_id}-left", {{ opacity: 0, x: -24 }}, {{ opacity: 1, x: 0, duration: {enter_dur:.2f}, ease: "{rhythm.enter_ease}" }}, 0.08);
          tl.fromTo("#{comp_id}-vs", {{ opacity: 0, scale: 0.7 }}, {{ opacity: 1, scale: 1, duration: 0.24, ease: "back.out(1.4)" }}, 0.22);
          tl.fromTo("#{comp_id}-right", {{ opacity: 0, x: 24 }}, {{ opacity: 1, x: 0, duration: {enter_dur:.2f}, ease: "{rhythm.enter_ease}" }}, 0.26);
          tl.to("#{comp_id}-wrap", {{ opacity: 0, duration: {exit_dur:.2f}, ease: "{rhythm.exit_ease}" }}, {exit_at:.2f});
        """
        return extra_css, body_html, gsap_js

    # Default: title_card (and fallback for lower_third-only scenes)
    eyebrow = _esc(props.get("eyebrow") or "")
    title = _esc(props.get("title") or "CONCEITO CENTRAL")
    subtitle = _esc(props.get("subtitle") or "")
    badge = _esc(props.get("badge") or "")
    motif = str(props.get("visual_motif") or "chip")
    motif_markup = _motif_svg(motif, p.accent_primary, p.accent_secondary, p.text_muted)
    extra_css = f"""
      .tc-card {{
        background: var(--surface); border: 2px solid var(--border); border-radius: 28px;
        padding: {'28px 26px' if is_vertical else '44px 50px'}; box-shadow: 0 24px 56px var(--shadow);
        display: flex; flex-direction: {'column' if is_vertical else 'row'}; align-items: {'flex-start' if is_vertical else 'center'};
        justify-content: space-between; gap: {'20px' if is_vertical else '44px'};
      }}
      .tc-copy {{ display: flex; flex-direction: column; gap: 14px; flex: 1; }}
      .tc-top-row {{ display: flex; align-items: center; gap: 12px; flex-wrap: wrap; }}
      .tc-badge {{ font-family: var(--font-mono); font-size: 28px; font-weight: 700; letter-spacing: 0.06em; text-transform: uppercase; color: var(--bg-primary); background: var(--accent-secondary); padding: 6px 14px; border-radius: 10px; }}
      .tc-eyebrow {{ font-family: var(--font-mono); font-size: 28px; font-weight: 600; color: var(--accent-primary); letter-spacing: 0.04em; }}
      .tc-title {{ font-family: var(--font-display); font-size: var(--title-size); font-weight: 800; line-height: 1.08; color: var(--text-primary); letter-spacing: -0.02em; }}
      .tc-rule {{ width: 120px; height: 6px; border-radius: 999px; background: linear-gradient(90deg, var(--accent-primary), var(--accent-secondary)); }}
      .tc-sub {{ font-family: var(--font-body); font-size: var(--body-size); font-weight: 600; color: var(--text-secondary); line-height: 1.35; }}
      .tc-art {{ align-self: center; flex-shrink: 0; padding: 12px; border-radius: 22px; background: var(--surface-alt); border: 1px solid var(--border); }}
    """
    body_html = f"""
      <div class="tc-card" id="{comp_id}-card">
        <div class="tc-copy">
          <div class="tc-top-row">
            {f'<span class="tc-badge">{badge}</span>' if badge else ''}
            {f'<span class="tc-eyebrow">{eyebrow}</span>' if eyebrow else ''}
          </div>
          <div class="tc-title" id="{comp_id}-title">{title}</div>
          <div class="tc-rule" id="{comp_id}-rule"></div>
          {f'<div class="tc-sub" id="{comp_id}-sub">{subtitle}</div>' if subtitle else ''}
        </div>
        <div class="tc-art" id="{comp_id}-art">{motif_markup}</div>
      </div>
    """
    sub_tween = f'tl.fromTo("#{comp_id}-sub", {{ opacity: 0, y: 12 }}, {{ opacity: 1, y: 0, duration: 0.28, ease: "power2.out" }}, 0.28);' if subtitle else ""
    gsap_js = f"""
      tl.fromTo("#{comp_id}-card", {{ opacity: 0, y: 20 }}, {{ opacity: 1, y: 0, duration: {enter_dur:.2f}, ease: "{rhythm.enter_ease}" }}, 0.04);
      tl.fromTo("#{comp_id}-title", {{ opacity: 0, filter: "blur(6px)" }}, {{ opacity: 1, filter: "blur(0px)", duration: {enter_dur:.2f}, ease: "{rhythm.enter_ease}" }}, 0.10);
      tl.fromTo("#{comp_id}-rule", {{ scaleX: 0 }}, {{ scaleX: 1, transformOrigin: "left center", duration: 0.26, ease: "power3.out" }}, 0.22);
      {sub_tween}
      tl.fromTo("#{comp_id}-art", {{ opacity: 0, scale: 0.9 }}, {{ opacity: 1, scale: 1, duration: {enter_dur + 0.08:.2f}, ease: "{rhythm.enter_ease}" }}, 0.18);
      tl.to("#{comp_id}-card", {{ opacity: 0, duration: {exit_dur:.2f}, ease: "{rhythm.exit_ease}" }}, {exit_at:.2f});
    """
    return extra_css, body_html, gsap_js


def build_scene_composition_html(
    *,
    scene: dict[str, Any],
    scene_index: int,
    total_scenes: int,
    brand: BrandDesignSystem,
    aspect: str,
    width: int,
    height: int,
    duration: float,
) -> str:
    """Build a standalone HyperFrames <template> composition HTML for one scene."""
    comp_id = _safe_id(str(scene.get("scene_id") or f"scene-{scene_index + 1:02d}"), f"scene-{scene_index + 1:02d}")
    component_type, props = infer_scene_component(
        scene, scene_index=scene_index, total_scenes=total_scenes, channel=brand.channel,
    )
    extra_css, body_html, gsap_js = _render_component_markup_and_js(
        comp_id, component_type, props, brand=brand, aspect=aspect, duration=duration,
    )
    is_vertical = aspect == "9:16"
    lower_third = scene.get("lower_third")
    lt_html = ""
    lt_js = ""
    if isinstance(lower_third, dict) and str(lower_third.get("title") or "").strip():
        lt_title = _esc(lower_third.get("title"))
        lt_sub = _esc(lower_third.get("subtitle") or "")
        lt_tag = _esc(lower_third.get("tag") or brand.channel)
        lt_html = f"""
          <div class="lt-bar" id="{comp_id}-lt">
            <span class="lt-tag">{lt_tag}</span>
            <div class="lt-texts">
              <div class="lt-title">{lt_title}</div>
              {f'<div class="lt-sub">{lt_sub}</div>' if lt_sub else ''}
            </div>
          </div>
        """
        lt_exit = max(0.5, duration - brand.rhythm.exit_duration - 0.08)
        lt_js = f"""
          tl.fromTo("#{comp_id}-lt", {{ opacity: 0, x: -24 }}, {{ opacity: 1, x: 0, duration: 0.30, ease: "{brand.rhythm.enter_ease}" }}, 0.35);
          tl.to("#{comp_id}-lt", {{ opacity: 0, x: -12, duration: {brand.rhythm.exit_duration:.2f}, ease: "{brand.rhythm.exit_ease}" }}, {lt_exit:.2f});
        """

    progress_pct = round(((scene_index + 1) / max(1, total_scenes)) * 100.0, 1)
    safe_right = "var(--safe-lower-right)" if is_vertical else "var(--safe-right)"
    return f"""<template>
  <style>
    {_brand_css_vars(brand, aspect)}
    * {{ box-sizing: border-box; margin: 0; padding: 0; }}
    #root {{
      position: absolute;
      inset: 0;
      overflow: hidden;
      background: radial-gradient(circle at 80% 15%, var(--bg-secondary) 0%, var(--bg-primary) 72%);
      font-family: var(--font-body);
      color: var(--text-primary);
    }}
    .bg-grid {{
      position: absolute;
      inset: 0;
      background-image:
        linear-gradient(to right, var(--grid-line) 1px, transparent 1px),
        linear-gradient(to bottom, var(--grid-line) 1px, transparent 1px);
      background-size: 64px 64px;
      pointer-events: none;
    }}
    .safe-stage {{
      position: absolute;
      top: var(--safe-top);
      left: var(--safe-left);
      right: {safe_right};
      bottom: {'790px' if is_vertical else 'var(--safe-bottom)'};
      display: flex;
      flex-direction: column;
      justify-content: center;
      gap: 18px;
    }}
    .hud-header {{
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 14px;
      padding: 10px 16px;
      border-radius: 14px;
      background: var(--surface-alt);
      border: 1px solid var(--border);
    }}
    .hud-channel {{
      font-family: var(--font-mono);
      font-size: {'28px' if is_vertical else '24px'};
      font-weight: 700;
      letter-spacing: 0.05em;
      text-transform: uppercase;
      color: var(--accent-primary);
    }}
    .hud-progress-track {{
      width: {'160px' if is_vertical else '260px'};
      height: 8px;
      border-radius: 999px;
      background: var(--border);
      overflow: hidden;
    }}
    .hud-progress-fill {{
      width: {progress_pct}%;
      height: 100%;
      background: linear-gradient(90deg, var(--accent-primary), var(--accent-secondary));
    }}
    .lt-bar {{
      display: flex;
      align-items: center;
      gap: 14px;
      background: var(--surface-alt);
      border-left: 5px solid var(--accent-secondary);
      border-radius: 14px;
      padding: 12px 18px;
      box-shadow: 0 12px 28px var(--shadow);
    }}
    .lt-tag {{
      font-family: var(--font-mono);
      font-size: 16px;
      font-weight: 700;
      color: var(--accent-primary);
      text-transform: uppercase;
      letter-spacing: 0.06em;
    }}
    .lt-title {{ font-size: 22px; font-weight: 700; color: var(--text-primary); }}
    .lt-sub {{ font-size: 18px; color: var(--text-muted); }}
    {extra_css}
  </style>
  <div id="root" data-composition-id="{comp_id}" data-width="{width}" data-height="{height}">
    <div class="bg-grid" data-layout-ignore="true"></div>
    <div class="safe-stage">
      <div class="hud-header clip" id="{comp_id}-hud" data-start="0" data-duration="{duration:.3f}">
        <span class="hud-channel">{_esc(brand.channel)} · {scene_index + 1:02d}/{total_scenes:02d}</span>
        <div class="hud-progress-track"><div class="hud-progress-fill"></div></div>
      </div>
      <div class="clip" id="{comp_id}-main" data-start="0" data-duration="{duration:.3f}" data-hold="true">
        {body_html}
      </div>
      {f'<div class="clip" id="{comp_id}-lt-wrap" data-start="0" data-duration="{duration:.3f}">{lt_html}</div>' if lt_html else ''}
    </div>
  </div>
  <script>
    const tl = gsap.timeline({{ paused: true }});
    {gsap_js}
    {lt_js}
    window.__timelines["{comp_id}"] = tl;
  </script>
</template>
"""


def build_captions_composition_html(
    *,
    caption_groups: list[dict[str, Any]],
    brand: BrandDesignSystem,
    aspect: str,
    width: int,
    height: int,
) -> str:
    """Build the HyperFrames captions sub-composition with word-level dynamic highlighting."""
    is_vertical = aspect == "9:16"
    m = brand.margins_for(aspect)
    group_html_blocks: list[str] = []
    group_js_blocks: list[str] = []

    for g_idx, group in enumerate(caption_groups):
        g_id = f"cap-grp-{g_idx:03d}"
        start = max(0.05, float(group["start"]))
        end = max(start + 0.16, float(group["end"]))
        dur = end - start
        words = group.get("words") or []
        highlight_tokens = {token.casefold() for token in group.get("highlight_words", [])}
        word_spans = []
        for w_idx, word in enumerate(words):
            w_text = str(word.get("text") or "").strip()
            if not w_text:
                continue
            w_norm = re.sub(r"[^a-zA-Z0-9À-ÿ]+", "", w_text).casefold()
            is_hl = w_norm in highlight_tokens
            word_spans.append(
                f'<span class="cap-word {"is-hl" if is_hl else ""}" id="{g_id}-w-{w_idx}">{_esc(w_text)}</span>'
            )
        group_html_blocks.append(
            f'<div class="cap-group clip" id="{g_id}" data-start="{start:.3f}" data-duration="{dur:.3f}" data-layout-allow-caption-zone="true">'
            f'<div class="cap-pill" id="{g_id}-pill">{" ".join(word_spans)}</div></div>'
        )
        word_tweens = []
        for w_idx, word in enumerate(words):
            w_start = max(start, float(word.get("start", start)))
            w_end = max(w_start + 0.08, float(word.get("end", w_start + 0.18)))
            w_sel = f"#{g_id}-w-{w_idx}"
            word_tweens.append(
                f'tl.fromTo("{w_sel}", {{ backgroundColor: "transparent", color: "var(--cap-text)", scale: 1 }}, '
                f'{{ backgroundColor: "var(--cap-active-bg)", color: "var(--cap-active-fg)", scale: 1.05, duration: 0.06, ease: "power2.out" }}, {w_start:.3f});'
                f'tl.to("{w_sel}", {{ backgroundColor: "transparent", color: "var(--cap-text)", scale: 1, duration: 0.08 }}, {min(end - 0.04, w_end):.3f});'
            )
        exit_t = max(start + 0.05, end - 0.12)
        group_js_blocks.append(
            f'tl.fromTo("#{g_id}-pill", {{ opacity: 0, y: 10 }}, {{ opacity: 1, y: 0, duration: 0.10, ease: "power3.out" }}, {start:.3f});\n'
            + "\n".join(word_tweens)
            + f'\ntl.to("#{g_id}-pill", {{ opacity: 0, duration: 0.10, ease: "power2.in" }}, {exit_t:.3f});\n'
            f'tl.set("#{g_id}-pill", {{ opacity: 0, visibility: "hidden" }}, {end:.3f});'
        )

    box_style = (
        f"left: {m.left}px; width: {m.caption_max_width}px; bottom: {m.caption_bottom}px;"
        if is_vertical
        else f"left: 160px; right: 160px; bottom: {m.caption_bottom}px;"
    )
    return f"""<template>
  <style>
    {_brand_css_vars(brand, aspect)}
    * {{ box-sizing: border-box; margin: 0; padding: 0; }}
    #root {{
      position: absolute;
      inset: 0;
      overflow: visible;
      pointer-events: none;
    }}
    .cap-group {{
      position: absolute;
      {box_style}
      display: flex;
      justify-content: center;
      overflow: visible;
    }}
    .cap-pill {{
      display: inline-flex;
      flex-wrap: wrap;
      justify-content: center;
      gap: 8px 10px;
      padding: {'12px 18px' if is_vertical else '14px 24px'};
      background: var(--cap-bg);
      border: 2px solid var(--cap-border);
      border-radius: var(--cap-radius);
      box-shadow: 0 12px 32px rgba(0, 0, 0, 0.45);
      font-family: var(--font-body);
      font-size: var(--caption-size);
      font-weight: 800;
      line-height: 1.25;
      text-align: center;
      color: var(--cap-text);
    }}
    .cap-word {{
      display: inline-block;
      padding: 2px 8px;
      border-radius: 8px;
    }}
    .cap-word.is-hl {{
      color: var(--cap-highlight);
    }}
  </style>
  <div id="root" data-composition-id="captions" data-width="{width}" data-height="{height}">
    {''.join(group_html_blocks)}
  </div>
  <script>
    const tl = gsap.timeline({{ paused: true }});
    {''.join(group_js_blocks)}
    window.__timelines["captions"] = tl;
  </script>
</template>
"""


def build_root_index_html(
    *,
    scenes_meta: list[dict[str, Any]],
    has_captions: bool,
    brand: BrandDesignSystem,
    aspect: str,
    width: int,
    height: int,
    total_duration: float,
) -> str:
    """Build the root HyperFrames index.html mounting all scene and caption sub-compositions."""
    scene_hosts = []
    for item in scenes_meta:
        comp_id = _esc(item["comp_id"])
        src = _esc(item["src"])
        start = float(item["start"])
        dur = float(item["duration"])
        scene_hosts.append(
            f'<div id="{comp_id}" data-composition-id="{comp_id}" data-composition-src="{src}" '
            f'data-start="{start:.3f}" data-duration="{dur:.3f}" data-track-index="0" '
            f'data-track-kind="graphics" data-width="{width}" data-height="{height}"></div>'
        )
    captions_host = ""
    if has_captions:
        captions_host = (
            f'<div id="captions" data-composition-id="captions" data-composition-src="compositions/captions.html" '
            f'data-start="0" data-duration="{total_duration:.3f}" data-track-index="1" '
            f'data-track-kind="captions" data-width="{width}" data-height="{height}"></div>'
        )
    return f"""<!doctype html>
<html lang="pt-BR">
  <head>
    <meta charset="UTF-8" />
    <meta name="viewport" content="width={width}, height={height}" />
    <script src="https://cdn.jsdelivr.net/npm/gsap@3.15.0/dist/gsap.min.js"></script>
    <style>
      {_brand_css_vars(brand, aspect)}
      * {{ margin: 0; padding: 0; box-sizing: border-box; }}
      html, body {{
        margin: 0;
        width: {width}px;
        height: {height}px;
        overflow: hidden;
        background: var(--bg-primary);
      }}
      #root {{
        position: relative;
        width: 100%;
        height: 100%;
      }}
    </style>
  </head>
  <body>
    <div id="root" data-composition-id="main" data-start="0" data-duration="{total_duration:.3f}" data-width="{width}" data-height="{height}">
      {''.join(scene_hosts)}
      {captions_host}
    </div>
    <script>
      window.__timelines = window.__timelines || {{}};
      window.__timelines["main"] = gsap.timeline({{ paused: true }});
    </script>
  </body>
</html>
"""


def build_hyperframes_project_files(
    *,
    script: dict[str, Any],
    brand: BrandDesignSystem,
    segment_durations: list[float],
    caption_groups: list[dict[str, Any]],
) -> dict[str, str]:
    """Return relative-path -> file-content map for a complete HyperFrames project."""
    aspect = str(script.get("aspect_ratio", "9:16"))
    width, height = (1080, 1920) if aspect == "9:16" else (1920, 1080)
    scenes = script.get("scenes", [])
    files: dict[str, str] = {}
    scenes_meta: list[dict[str, Any]] = []
    cursor = 0.0
    for idx, (scene, dur) in enumerate(zip(scenes, segment_durations)):
        comp_id = _safe_id(str(scene.get("scene_id") or f"scene-{idx + 1:02d}"), f"scene-{idx + 1:02d}")
        rel_src = f"compositions/{comp_id}.html"
        files[rel_src] = build_scene_composition_html(
            scene=scene,
            scene_index=idx,
            total_scenes=len(scenes),
            brand=brand,
            aspect=aspect,
            width=width,
            height=height,
            duration=dur,
        )
        scenes_meta.append({"comp_id": comp_id, "src": rel_src, "start": cursor, "duration": dur})
        cursor += dur

    total_duration = max(0.5, sum(segment_durations))
    has_captions = bool(caption_groups)
    if has_captions:
        files["compositions/captions.html"] = build_captions_composition_html(
            caption_groups=caption_groups,
            brand=brand,
            aspect=aspect,
            width=width,
            height=height,
        )

    files["index.html"] = build_root_index_html(
        scenes_meta=scenes_meta,
        has_captions=has_captions,
        brand=brand,
        aspect=aspect,
        width=width,
        height=height,
        total_duration=total_duration,
    )
    files["hyperframes.json"] = json.dumps({
        "$schema": "https://hyperframes.heygen.com/schema/hyperframes.json",
        "paths": {"blocks": "compositions", "components": "compositions/components", "assets": "assets"},
    }, indent=2) + "\n"
    return files
