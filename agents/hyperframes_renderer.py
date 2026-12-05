from __future__ import annotations

import json
import os
from pathlib import Path
import re
import shutil
import subprocess
from typing import Any

from agents.brand_system import BrandDesignSystem, get_brand_system
from agents.hyperframes_components import build_hyperframes_project_files

ROOT = Path(__file__).resolve().parents[1]
PLUGIN_CLI = ROOT / ".agents" / "skills" / "hyperframes" / "scripts" / "plugin-cli.mjs"


class HyperFramesUnavailableError(RuntimeError):
    """Raised when Node.js or the HyperFrames CLI cannot be executed locally."""


def resolve_hyperframes_command() -> list[str]:
    """Resolve the command prefix used to invoke the HyperFrames CLI."""
    custom = os.getenv("HYPERFRAMES_CLI_BIN", "").strip()
    if custom:
        return [custom]
    node = shutil.which("node")
    if node and PLUGIN_CLI.is_file():
        return [node, str(PLUGIN_CLI)]
    npx = shutil.which("npx.cmd") or shutil.which("npx")
    if npx:
        return [npx, "--yes", "hyperframes@0.10.10"]
    raise HyperFramesUnavailableError("Node.js e HyperFrames CLI não encontrados no ambiente.")


def build_dynamic_caption_groups(
    scenes: list[dict[str, Any]],
    *,
    boundaries_by_scene: list[list[dict[str, Any]]] | None = None,
    segment_durations: list[float] | None = None,
    flat_boundaries: list[dict[str, Any]] | None = None,
    brand: BrandDesignSystem,
    aspect: str,
) -> list[dict[str, Any]]:
    """Build word-timed caption groups aligned to audio boundaries and scene highlights."""
    max_words = brand.captions.max_words_vertical if aspect == "9:16" else brand.captions.max_words_wide
    all_words: list[dict[str, Any]] = []

    if boundaries_by_scene is not None and segment_durations is not None:
        cursor = 0.0
        for scene, boundaries, seg_dur in zip(scenes, boundaries_by_scene, segment_durations):
            hl_tokens = _highlight_tokens(scene.get("caption_highlights", []))
            for item in boundaries:
                text = str(item.get("text") or "").strip()
                if not text:
                    continue
                start = cursor + max(0.0, float(item.get("offset", 0.0)))
                end = start + max(0.06, float(item.get("duration", 0.18)))
                all_words.append({
                    "text": text,
                    "start": start,
                    "end": min(cursor + seg_dur, end),
                    "highlight_words": hl_tokens,
                })
            cursor += seg_dur
    elif flat_boundaries is not None:
        combined_hl: set[str] = set()
        for scene in scenes:
            combined_hl.update(_highlight_tokens(scene.get("caption_highlights", [])))
        hl_list = sorted(combined_hl)
        for item in flat_boundaries:
            text = str(item.get("text") or "").strip()
            if not text:
                continue
            start = max(0.0, float(item.get("offset", 0.0)))
            end = start + max(0.06, float(item.get("duration", 0.18)))
            all_words.append({
                "text": text,
                "start": start,
                "end": end,
                "highlight_words": hl_list,
            })

    if not all_words:
        return []

    groups: list[dict[str, Any]] = []
    bucket: list[dict[str, Any]] = []
    for word in all_words:
        if bucket:
            gap = word["start"] - bucket[-1]["end"]
            prev_ends_sentence = bucket[-1]["text"][-1:] in ".!?"
            if len(bucket) >= max_words or gap >= 0.16 or prev_ends_sentence:
                groups.append(_finalize_caption_group(bucket))
                bucket = []
        bucket.append(word)
    if bucket:
        groups.append(_finalize_caption_group(bucket))
    return groups


def _highlight_tokens(highlights: list[Any]) -> list[str]:
    tokens: list[str] = []
    for phrase in highlights:
        for raw in str(phrase).split():
            norm = re.sub(r"[^a-zA-Z0-9À-ÿ]+", "", raw).casefold()
            if len(norm) >= 2:
                tokens.append(norm)
    return tokens


def _finalize_caption_group(words: list[dict[str, Any]]) -> dict[str, Any]:
    hl: set[str] = set()
    for word in words:
        hl.update(word.get("highlight_words", []))
    return {
        "start": words[0]["start"],
        "end": max(words[0]["start"] + 0.18, words[-1]["end"]),
        "words": [{"text": w["text"], "start": w["start"], "end": w["end"]} for w in words],
        "highlight_words": sorted(hl),
    }


def render_hyperframes_video(
    *,
    script: dict[str, Any],
    segment_durations: list[float],
    caption_groups: list[dict[str, Any]],
    work_dir: Path,
    output_mp4: Path,
    quality: str = "looks",
    run_check: bool = True,
    timeout: int = 600,
) -> dict[str, Any]:
    """Materialize a HyperFrames project and render its deterministic MP4 track."""
    cmd_prefix = resolve_hyperframes_command()
    channel = str(script.get("channel") or "Tech & Chips")
    aspect = str(script.get("aspect_ratio") or "9:16")
    brand = get_brand_system(channel)
    project_dir = work_dir / "hyperframes_project"
    project_dir.mkdir(parents=True, exist_ok=True)

    files = build_hyperframes_project_files(
        script=script,
        brand=brand,
        segment_durations=segment_durations,
        caption_groups=caption_groups,
    )
    for rel_path, content in files.items():
        target = project_dir / rel_path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")

    check_summary: dict[str, Any] | None = None
    if run_check:
        check_args = [*cmd_prefix, "check", str(project_dir), "--json"]
        if aspect == "9:16":
            check_args.extend(["--safe-zone", "shorts"])
        check_proc = subprocess.run(
            check_args,
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=120,
        )
        try:
            check_summary = json.loads(check_proc.stdout or "{}")
        except json.JSONDecodeError:
            check_summary = {"raw_stdout": (check_proc.stdout or "")[:500]}
        if check_proc.returncode != 0:
            errors = check_summary.get("errors") or check_proc.stderr or check_proc.stdout
            raise RuntimeError(f"HyperFrames check falhou: {errors}")

    render_args = [
        *cmd_prefix,
        "render",
        str(project_dir),
        "-f",
        "30",
        "-q",
        quality,
        "-o",
        str(output_mp4),
    ]
    render_proc = subprocess.run(
        render_args,
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
    )
    if render_proc.returncode != 0 or not output_mp4.is_file() or output_mp4.stat().st_size == 0:
        detail = (render_proc.stderr or render_proc.stdout or "").strip()[-800:]
        raise RuntimeError(f"HyperFrames render falhou (exit={render_proc.returncode}): {detail}")

    return {
        "project_dir": str(project_dir),
        "brand_aesthetic": brand.aesthetic_name,
        "check_summary": check_summary,
    }
