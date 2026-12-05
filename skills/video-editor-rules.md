---
name: video-editor-rules
description: >-
  Regras permanentes de design, componentes HyperFrames, contrato JSON entre roteiro e
  renderizador e roteamento econômico de LLMs (Plan Big, Execute Small) do projeto MotionStudio-YT.
---

# MotionStudio-YT — Regras Permanentes de Edição Programática

Este documento é a referência oficial do projeto para manter consistência visual, contrato JSON estável e economia de tokens em todas as produções futuras dos canais **Tech & Chips** e **Finanças Explicadas**.

---

## 1. Brand Design System por Canal (`agents/brand_system.py`)

Nunca altere paletas, fontes ou margens ad-hoc dentro de cenas. Todo visual lê os tokens de `get_brand_system(channel)`.

### Tech & Chips — *Dark Blueprint / Silicon Neon*
- **Base:** `#090D16` (primário), `#111827` (secundário), superfícies `#131F30` / `#0E1726`, borda `#1E3A5F`, grid sutil `rgba(34, 211, 238, 0.08)`.
- **Acentos:** Ciano elétrico `#22D3EE` (dados, fluxo, tecnologia) + Âmbar `#F59E0B` (gargalos, alertas, limites). Positivo `#34D399`, negativo `#FB7185`.
- **Texto:** `#F8FAFC` (primário), `#E2E8F0` (secundário), `#94A3B8` (mudo).
- **Tipografia (fontes bundled HyperFrames):** Display `Outfit`, Corpo `Inter`, Mono `JetBrains Mono`.
- **Ritmo de animação:** `snappy-technical` — entrada `0.28s` (`expo.out`), saída `0.16s` (`power3.in`), stagger `0.06s`, transição padrão `whip`.
- **Legendas:** Pill escura `rgba(9, 13, 22, 0.90)` com borda ciano, palavra ativa destacada com pill `#22D3EE` + texto `#090D16`, e `caption_highlights` em `#F59E0B`.

### Finanças Explicadas — *Editorial Papel & Creme*
- **Base:** `#F7F4EC` (primário quente), `#EFE9DA` (secundário), superfícies `#FFFFFF` / `#E9E2D0`, borda `#D6CEBA`, grid editorial `rgba(20, 32, 44, 0.06)`.
- **Acentos:** Esmeralda `#059669` (ganhos, equilíbrio) + Dourado/Âmbar `#D97706` (custos, alertas). Positivo `#047857`, negativo `#DC2626`.
- **Texto:** `#14202C` (primário), `#253545` (secundário), `#5B6978` (mudo).
- **Tipografia (fontes bundled HyperFrames):** Display `Playfair Display`, Corpo `Inter`, Mono `IBM Plex Mono`.
- **Ritmo de animação:** `editorial-calm` — entrada `0.42s` (`power3.out`), saída `0.22s` (`power2.in`), stagger `0.09s`, transição padrão `blur_swap`.
- **Legendas:** Cartão editorial `rgba(20, 32, 44, 0.92)` com borda `#D97706`, palavra ativa em `#10B981` + texto `#0F172A`, e `caption_highlights` em `#FBBF24`.

### Zonas Seguras (Obrigatório)
- **Vertical `9:16` (`1080×1920`, Shorts/Reels/TikTok):**
  - Margens seguras: `top: 288px`, `left: 120px`, `right: 192px` (acima de `y=840`) e `lower_rail_right: 300px` (abaixo de `y=840`, mantendo `x` dentro de `120..780` para não colidir com botões laterais).
  - Borda inferior de texto/legendas: nunca abaixo de `y=1248` (`caption_bottom: 680px` a partir do fundo, `caption_max_width: 650px`, máximo 4 palavras por grupo).
  - Piso tipográfico de leitura: `>= 28px` para textos informativos em `9:16`.
- **Horizontal `16:9` (`1920×1080`):**
  - Margens seguras: `top: 88px`, `left: 128px`, `right: 128px`, `bottom: 150px`.
  - Legendas: `caption_bottom: 72px`, `caption_max_width: 1440px`, máximo 6 palavras por grupo.

---

## 2. Contrato JSON entre Roteiro e Renderizador (`backend/app/schemas.py` e `agents/pipeline_runner.py`)

A raiz do roteiro **sempre** contém exatamente 5 chaves:
- `channel`: `"Tech & Chips"` ou `"Finanças Explicadas"`
- `aspect_ratio`: `"9:16"` ou `"16:9"`
- `project_title`: título do projeto
- `fontes`: lista de `{"titulo": "...", "url": "https://..."}` copiada literalmente do Pesquisador
- `scenes`: lista de cenas

Cada item de `scenes[]` possui os **9 campos obrigatórios** (retrocompatíveis com fixtures antigos) e **4 campos opcionais** de motion graphics:

```json
{
  "scene_id": "scene_01",
  "role": "hook",
  "top_title": "O GARGALO DA GPU",
  "bg_theme": "paper_dark_amber_alert",
  "character_preset": "blocker_cutout_character",
  "analogy_visual": "chip_memory_queue",
  "narration": "Texto falado literalmente pelo TTS ou gravação.",
  "caption_highlights": ["expressão literal da narração"],
  "duration_sec": 7.5,
  "component_type": "title_card",
  "component_props": {
    "eyebrow": "TECH & CHIPS · 01/03",
    "title": "O GARGALO DA GPU",
    "subtitle": "Fluxo de dados até o chip",
    "badge": "HOOK",
    "visual_motif": "chip"
  },
  "lower_third": {
    "title": "Arquitetura de Memória",
    "subtitle": "Fonte: Documentação oficial",
    "tag": "TECH"
  },
  "transition": "whip"
}
```

### Regras de Validação Rígida
1. Proibido qualquer campo extra fora dos listados (`extra="forbid"` no Pydantic).
2. Proibido `N/D`, `não informado`, `TODO` (mesmo em maiúsculas como palavra portuguesa), `TBD`, `[...]` ou `{{...}}` em qualquer campo, incluindo strings aninhadas em `component_props` e `lower_third`.
3. Todo item de `caption_highlights` deve existir literalmente na `narration` da mesma cena.
4. Proibido CTA promocional (`inscreva-se`, `like`, `comente`) antes da última cena.
5. Roteiros antigos sem `component_type`/`component_props` são enriquecidos automaticamente via `infer_scene_component(...)` ou `enrich_script_components(...)` antes da renderização.

---

## 3. Biblioteca de Componentes HyperFrames (`agents/hyperframes_components.py`)

| `component_type` | Uso ideal | Chaves de `component_props` |
| --- | --- | --- |
| `title_card` | Gancho inicial, capítulos, conceitos visuais | `eyebrow`, `title`, `subtitle`, `badge`, `visual_motif` (`chip\|flow\|coins\|bars`) |
| `bar_chart` | Comparação quantitativa entre categorias | `chart_title`, `unit`, `items: [{label, value, highlight?}]`, `source_note` |
| `line_chart` | Evolução temporal ou tendência contínua | `chart_title`, `unit`, `points: [{label, value}]`, `highlight_index`, `source_note` |
| `kpi_card` | Um número/métrica central de grande impacto | `label`, `value`, `delta`, `delta_tone` (`positive\|negative\|neutral`), `context` |
| `comparison` | Antes vs. Depois, A vs. B | `title`, `left: {title, value?, points[]}`, `right: {title, value?, points[]}`, `verdict` |
| `lower_third` | Barra de identificação/contexto sobre qualquer cena | Definido em `scene.lower_third: {title, subtitle?, tag?}` |
| `captions` (automático) | Legenda dinâmica palavra-a-palavra em `data-track-kind="captions"` | Gerado automaticamente dos `WordBoundary` do Edge TTS / Whisper |

### Regras Técnicas do Contrato HyperFrames
- Toda sub-composição fica em `compositions/<id>.html` dentro de `<template>` com `#root { position: absolute; inset: 0; }`.
- `id` do host em `index.html`, `data-composition-id` de `#root` na sub-composição e chave em `window.__timelines["<id>"]` devem ser **idênticos**.
- Use sempre `gsap.fromTo(...)` (nunca `gsap.from(...)`) e **nunca** anime `visibility` ou transforms diretamente em elementos `.clip` (anime um elemento filho interno, ex.: `#cap-grp-000-pill`).
- Antes do render, o pipeline roda `hyperframes check --json` (com `--safe-zone shorts` para `9:16`).
- O áudio final (Edge TTS ou `gravado`) e as legendas `.srt` (`mov_text` não-padrão + faixa auxiliar invisível) continuam sendo muxados pelo FFmpeg após o render visual do HyperFrames (`_mux_hyperframes_video`), preservando o QA integral.
- Fallback visual: `--renderer auto` usa HyperFrames e cai automaticamente para Pillow (`_render_with_pillow_and_ffmpeg`) se Node/Chrome/HyperFrames estiverem indisponíveis. Use `--renderer pillow` ou `MOTIONSTUDIO_RENDERER=pillow` para forçar o modo legado.

---

## 4. Roteamento Econômico de LLMs — *Plan Big, Execute Small* (`agents/llm_router.py`)

| Papel (`role`) | Tier Primário | Fallback Automático |
| --- | --- | --- |
| `research`, `writer`, `plan_script`, `supervisor` | Modelo externo configurado (`OPENAI_MODEL` + `OPENAI_API_KEY`) quando em modo `hybrid` | Ollama local (`OLLAMA_MODEL`, padrão `qwen2.5:7b`) em erros 429/cota/rede/timeout |
| `fill_templates`, `review_timestamps`, `adapt_shorts`, `compress_script` | **Direto no Qwen local** (`OLLAMA_EXECUTOR_MODEL`, ex.: `qwen3.5:4b` ou `qwen2.5:7b`) | Determinístico em Python (`infer_scene_component`, `review_scene_timestamps`) se Ollama estiver offline |

### Comandos Úteis de Validação
```powershell
# Validar lint e suítes completas
.\.venv\Scripts\ruff.exe check agents backend
python -m unittest discover -s backend\tests -v
python -m unittest discover -s agents\tests -v

# Dry-run com HyperFrames (Tech & Chips 9:16)
python .\agents\pipeline_runner.py --channel "Tech & Chips" --aspect-ratio 9:16 --reference-script .\output\roteiros_aprovados\tech-chips_memoria-hbm-em-aceleradores-de-ia_20261127T125020Z\approved_script.json --renderer hyperframes --dry-run

# Adaptar roteiro 16:9 para Shorts 9:16 com Qwen local + render HyperFrames
python .\agents\pipeline_runner.py --channel "Finanças Explicadas" --reference-script <roteiro_16x9.json> --adapt-shorts --renderer hyperframes --dry-run
```
