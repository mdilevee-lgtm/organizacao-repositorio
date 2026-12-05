from __future__ import annotations

import copy
import json
import re
from typing import Any, Callable

from agents.hyperframes_components import COMPONENT_TYPES, infer_scene_component
from agents.llm_router import ModelRouter

VALID_TRANSITIONS = ("whip", "morph", "blur_swap", "colour_flood", "dip_cut", "cut")

ENRICHMENT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "scenes": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "scene_id": {"type": "string"},
                    "component_type": {"type": "string", "enum": list(COMPONENT_TYPES)},
                    "component_props": {"type": "object"},
                    "lower_third": {
                        "type": "object",
                        "properties": {
                            "title": {"type": "string"},
                            "subtitle": {"type": "string"},
                            "tag": {"type": "string"},
                        },
                        "required": ["title"],
                        "additionalProperties": False,
                    },
                    "transition": {"type": "string", "enum": list(VALID_TRANSITIONS)},
                },
                "required": ["scene_id", "component_type", "component_props", "transition"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["scenes"],
    "additionalProperties": False,
}


def _word_count(text: str) -> int:
    return len(re.findall(r"[0-9A-Za-zÀ-ÖØ-öø-ÿ]+", text or ""))


def review_scene_timestamps(script: dict[str, Any]) -> dict[str, Any]:
    """Review and refine declared duration_sec per scene from spoken PT-BR cadence."""
    updated = copy.deepcopy(script)
    scenes = updated.get("scenes", [])
    if not isinstance(scenes, list) or not scenes:
        return updated
    aspect = str(updated.get("aspect_ratio") or "9:16")
    # ~2.3 words/sec + 0.8s visual breathing room per scene
    for scene in scenes:
        if not isinstance(scene, dict):
            continue
        words = _word_count(str(scene.get("narration") or ""))
        estimated = round(max(3.0, words / 2.3 + 0.8), 1)
        current = float(scene.get("duration_sec") or estimated)
        # Only raise or gently rebalance when declared duration is wildly off.
        if abs(current - estimated) > 3.5 or current < words / 2.9:
            scene["duration_sec"] = estimated
    if aspect == "9:16":
        total = sum(float(s.get("duration_sec") or 0) for s in scenes if isinstance(s, dict))
        if total > 45.0 and total > 0:
            scale = 42.0 / total
            for scene in scenes:
                if isinstance(scene, dict):
                    scene["duration_sec"] = round(max(3.0, float(scene["duration_sec"]) * scale), 1)
    return updated


def enrich_script_components(
    script: dict[str, Any],
    *,
    research: dict[str, Any] | None = None,
    router: ModelRouter | None = None,
    chat_fn: Callable[[Any, str, str, str, str, dict[str, Any], int], dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Populate component_type/component_props/transition via local Qwen with deterministic fallback."""
    enriched = copy.deepcopy(script)
    scenes = enriched.get("scenes", [])
    if not isinstance(scenes, list) or not scenes:
        return enriched

    channel = str(enriched.get("channel") or "Tech & Chips")
    aspect = str(enriched.get("aspect_ratio") or "9:16")
    default_transition = "whip" if channel == "Tech & Chips" else "blur_swap"

    llm_map: dict[str, dict[str, Any]] = {}
    if router is not None and chat_fn is not None:
        system = (
            "Você é um Motion Designer técnico. Converta cada cena do roteiro em um componente "
            "HyperFrames JSON parametrizado (title_card, bar_chart, line_chart, kpi_card, comparison, lower_third). "
            "Use EXCLUSIVAMENTE números e fatos presentes em scenes/verified_facts; nunca invente dados ou placeholders."
        )
        payload = {
            "channel": channel,
            "aspect_ratio": aspect,
            "verified_facts": (research or {}).get("verified_facts", []),
            "scenes": [
                {
                    "scene_id": s.get("scene_id"),
                    "role": s.get("role"),
                    "top_title": s.get("top_title"),
                    "analogy_visual": s.get("analogy_visual"),
                    "narration": s.get("narration"),
                    "caption_highlights": s.get("caption_highlights"),
                }
                for s in scenes
                if isinstance(s, dict)
            ],
        }
        try:
            result, _ = router.call_with_fallback(
                role="fill_templates",
                invoke=lambda client, route: chat_fn(
                    client,
                    route.model,
                    system,
                    json.dumps(payload, ensure_ascii=False),
                    "hyperframes_components",
                    ENRICHMENT_SCHEMA,
                    1400,
                ),
            )
            for item in result.get("scenes", []):
                if isinstance(item, dict) and item.get("scene_id"):
                    llm_map[str(item["scene_id"])] = item
        except Exception:
            llm_map = {}

    total = len(scenes)
    for idx, scene in enumerate(scenes):
        if not isinstance(scene, dict):
            continue
        sid = str(scene.get("scene_id") or f"scene_{idx + 1:02d}")
        from_llm = llm_map.get(sid)
        if from_llm and from_llm.get("component_type") in COMPONENT_TYPES and isinstance(from_llm.get("component_props"), dict):
            scene.setdefault("component_type", from_llm["component_type"])
            scene.setdefault("component_props", from_llm["component_props"])
            if isinstance(from_llm.get("lower_third"), dict) and str(from_llm["lower_third"].get("title") or "").strip():
                scene.setdefault("lower_third", from_llm["lower_third"])
            if from_llm.get("transition") in VALID_TRANSITIONS:
                scene.setdefault("transition", from_llm["transition"])
        else:
            comp_type, comp_props = infer_scene_component(
                scene, scene_index=idx, total_scenes=total, channel=channel,
            )
            scene.setdefault("component_type", comp_type)
            scene.setdefault("component_props", comp_props)
            scene.setdefault("transition", default_transition)
    return enriched


def adapt_script_to_shorts(
    script: dict[str, Any],
    *,
    scene_count: int = 3,
    router: ModelRouter | None = None,
    chat_fn: Callable[[Any, str, str, str, str, dict[str, Any], int], dict[str, Any]] | None = None,
    script_schema: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Adapt a horizontal 16:9 script into a tight 9:16 Shorts script (75-95 words, 35-45s)."""
    adapted = copy.deepcopy(script)
    if router is not None and chat_fn is not None and script_schema is not None:
        system = (
            "Adapte o roteiro 16:9 para um corte vertical 9:16 (Shorts) com exatamente "
            f"{scene_count} cenas, 75 a 95 palavras faladas no total (máximo 100), 35 a 45 segundos, "
            "preservando exatamente fontes, factos e caption_highlights literais na narração."
        )
        try:
            candidate, _ = router.call_with_fallback(
                role="adapt_shorts",
                invoke=lambda client, route: chat_fn(
                    client,
                    route.model,
                    system,
                    json.dumps({"script": adapted, "target_aspect": "9:16", "scene_count": scene_count}, ensure_ascii=False),
                    "shorts_adaptation",
                    script_schema,
                    1300,
                ),
            )
            if isinstance(candidate, dict) and isinstance(candidate.get("scenes"), list) and len(candidate["scenes"]) == scene_count:
                candidate["aspect_ratio"] = "9:16"
                candidate["fontes"] = adapted.get("fontes", [])
                return review_scene_timestamps(candidate)
        except Exception:
            pass

    # Deterministic fallback: pick hook + core explanation + payoff and trim to 9:16 budget.
    source_scenes = [s for s in adapted.get("scenes", []) if isinstance(s, dict)]
    if len(source_scenes) > scene_count:
        picked_indices = [0]
        if scene_count >= 3:
            picked_indices.append(len(source_scenes) // 2)
        if scene_count >= 2:
            picked_indices.append(len(source_scenes) - 1)
        while len(picked_indices) < scene_count:
            for candidate_idx in range(len(source_scenes)):
                if candidate_idx not in picked_indices:
                    picked_indices.append(candidate_idx)
                    break
            else:
                break
        picked_indices = sorted(picked_indices[:scene_count])
        source_scenes = [copy.deepcopy(source_scenes[i]) for i in picked_indices]

    adapted["aspect_ratio"] = "9:16"
    adapted["scenes"] = source_scenes[:scene_count]
    for idx, scene in enumerate(adapted["scenes"], start=1):
        scene["scene_id"] = f"short_{idx:02d}"
        words = str(scene.get("narration") or "").split()
        if len(words) > 32:
            scene["narration"] = " ".join(words[:30]).rstrip(",;:") + "."
        narration_cf = scene["narration"].casefold()
        kept_hl = [h for h in scene.get("caption_highlights", []) if str(h).casefold() in narration_cf]
        if not kept_hl:
            fallback_words = [w.strip(".,!?;:") for w in scene["narration"].split() if len(w.strip(".,!?;:")) >= 3]
            kept_hl = [" ".join(fallback_words[:2]).upper()] if fallback_words else [scene.get("top_title", "DESTAQUE")]
        scene["caption_highlights"] = kept_hl[:3]
    return review_scene_timestamps(adapted)
