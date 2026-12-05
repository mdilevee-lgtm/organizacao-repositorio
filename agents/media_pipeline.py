from __future__ import annotations

import asyncio
import difflib
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unicodedata
from pathlib import Path
from typing import Any, Callable

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from agents.elevenlabs_adapter import ElevenLabsAdapter  # noqa: E402
from agents.brand_system import get_brand_system  # noqa: E402
from agents.hyperframes_renderer import (  # noqa: E402
    HyperFramesUnavailableError,
    build_dynamic_caption_groups,
    render_hyperframes_video,
)

TICKS_PER_SECOND = 10_000_000  # edge-tts WordBoundary offsets are 100-ns ticks
WIDE = (1920, 1080)
VERTICAL = (1080, 1920)
WINGET_FFMPEG_COMMAND = "winget install --id Gyan.FFmpeg -e"


def _slug(value: str) -> str:
    value = re.sub(r"[^a-z0-9]+", "-", value.casefold().encode("ascii", "ignore").decode()).strip("-")
    return value[:64] or "video"


def _candidate_binary(name: str, env_name: str) -> str | None:
    configured = os.getenv(env_name, "").strip().strip('"')
    if configured:
        resolved = shutil.which(configured) or (configured if Path(configured).is_file() else None)
        if resolved:
            return str(resolved)

    on_windows = os.name == "nt"
    filename = name + (".exe" if on_windows else "")
    resolved = shutil.which(name)
    if resolved:
        return resolved

    candidates: list[Path] = []
    local_app_data = os.getenv("LOCALAPPDATA")
    if local_app_data:
        win_get = Path(local_app_data) / "Microsoft" / "WinGet"
        candidates.extend((win_get / "Links" / filename, win_get / "Packages" / "Gyan.FFmpeg" / filename))
        packages = win_get / "Packages"
        if packages.is_dir():
            for package_dir in packages.glob("Gyan.FFmpeg*"):
                candidates.extend((package_dir / filename, package_dir / "bin" / filename))
                for version_dir in package_dir.glob("*"):
                    candidates.extend((version_dir / filename, version_dir / "bin" / filename))
                try:
                    nested_binary = next(package_dir.rglob(filename), None)
                except OSError:
                    nested_binary = None
                if nested_binary is not None:
                    candidates.append(nested_binary)
    candidates.extend((
        Path("C:/ffmpeg/bin") / filename,
        Path("C:/Program Files/ffmpeg/bin") / filename,
    ))
    for candidate in candidates:
        if candidate.is_file():
            return str(candidate)
    return None


def _require_tools() -> tuple[str, str]:
    ffmpeg = _candidate_binary("ffmpeg", "FFMPEG_BINARY")
    ffprobe = _candidate_binary("ffprobe", "FFPROBE_BINARY")
    if ffmpeg is None:
        raise RuntimeError(
            "FFmpeg não foi encontrado. Instale-o no Windows com `" + WINGET_FFMPEG_COMMAND +
            "`, feche e reabra o terminal, ou configure FFMPEG_BINARY."
        )
    if ffprobe is None:
        raise RuntimeError(
            "ffprobe não foi encontrado. Instale o pacote FFmpeg (" + WINGET_FFMPEG_COMMAND +
            ") ou configure FFPROBE_BINARY."
        )
    return ffmpeg, ffprobe


def _run(command: list[str], *, stage: str, timeout: int = 3600) -> subprocess.CompletedProcess[str]:
    try:
        result = subprocess.run(
            command, check=False, capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=timeout,
        )
    except FileNotFoundError as exc:
        raise RuntimeError(f"Executável ausente durante {stage}: {command[0]}") from exc
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError(f"Tempo limite excedido durante {stage}.") from exc
    if result.returncode != 0:
        message = (result.stderr or result.stdout or "sem detalhe do FFmpeg").strip()
        raise RuntimeError(f"Falha em {stage} (código {result.returncode}): {message[-2400:]}")
    return result


def _probe(ffprobe: str, path: Path) -> dict[str, Any]:
    result = _run([
        ffprobe, "-v", "error", "-show_entries",
        "format=duration:stream=codec_type,codec_name,width,height:stream_disposition=default",
        "-of", "json", str(path),
    ], stage=f"ffprobe de {path.name}")
    try:
        return json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"ffprobe retornou JSON inválido para {path.name}.") from exc


def _audio_duration(path: Path, ffprobe: str) -> float:
    try:
        from mutagen.mp3 import MP3
        duration = float(MP3(path).info.length)
        if math.isfinite(duration) and duration > 0:
            return duration
    except Exception:
        pass
    probe = _probe(ffprobe, path)
    duration = float(probe.get("format", {}).get("duration", 0))
    if not math.isfinite(duration) or duration <= 0:
        raise RuntimeError(f"Não foi possível medir a duração real do áudio {path.name}.")
    return duration


def _character_alignment_to_boundaries(alignment: dict[str, Any]) -> list[dict[str, Any]]:
    characters = alignment.get("characters")
    starts = alignment.get("character_start_times_seconds")
    ends = alignment.get("character_end_times_seconds")
    if not isinstance(characters, list) or not isinstance(starts, list) or not isinstance(ends, list):
        return []
    count = min(len(characters), len(starts), len(ends))
    boundaries: list[dict[str, Any]] = []
    token: list[str] = []
    token_start: float | None = None
    token_end = 0.0

    def flush() -> None:
        nonlocal token, token_start, token_end
        word = "".join(token).strip()
        if word and token_start is not None and token_end > token_start:
            boundaries.append({"offset": token_start, "duration": token_end - token_start, "text": word})
        token = []
        token_start = None
        token_end = 0.0

    for index in range(count):
        character = str(characters[index])
        try:
            start = float(starts[index])
            end = float(ends[index])
        except (TypeError, ValueError):
            flush()
            continue
        if not math.isfinite(start) or not math.isfinite(end) or end <= start:
            flush()
            continue
        if character.isspace():
            flush()
            continue
        if token_start is None:
            token_start = max(0.0, start)
        token.append(character)
        token_end = max(token_end, end)
    flush()
    return boundaries


async def _synthesize_scene(
    text: str,
    destination: Path,
    voice: str,
    *,
    voice_mode: str = "edge",
    elevenlabs_adapter: ElevenLabsAdapter | None = None,
) -> list[dict[str, Any]]:
    if voice_mode == "clonado":
        if elevenlabs_adapter is None:
            raise RuntimeError("O adaptador ElevenLabs não foi configurado para a voz clonada.")
        audio, alignment = await asyncio.to_thread(elevenlabs_adapter.synthesize_with_timestamps, text)
        if not audio:
            raise RuntimeError("ElevenLabs não retornou áudio para uma cena.")
        destination.write_bytes(audio)
        if destination.stat().st_size == 0:
            raise RuntimeError("ElevenLabs não retornou áudio utilizável para uma cena.")
        return _character_alignment_to_boundaries(alignment)
    if voice_mode != "edge":
        raise ValueError("A síntese por cena aceita apenas os modos edge e clonado.")
    try:
        import edge_tts
    except ImportError as exc:
        raise RuntimeError("edge-tts não está instalado; execute rodar_pipeline.bat ou instale agents/requirements.txt.") from exc

    communicate = edge_tts.Communicate(text=text, voice=voice, rate="+0%")
    boundaries: list[dict[str, Any]] = []
    wrote_audio = False
    with destination.open("wb") as audio_file:
        async for packet in communicate.stream():
            packet_type = packet.get("type")
            data = packet.get("data", {})
            if packet_type == "audio" and data:
                audio_file.write(data)
                wrote_audio = True
            elif packet_type == "WordBoundary":
                try:
                    boundaries.append({
                        "offset": max(0.0, float(data.get("offset", 0)) / TICKS_PER_SECOND),
                        "duration": max(0.0, float(data.get("duration", 0)) / TICKS_PER_SECOND),
                        "text": str(data.get("text", "")).strip(),
                    })
                except (TypeError, ValueError):
                    continue
    if not wrote_audio or destination.stat().st_size == 0:
        raise RuntimeError("Edge TTS não retornou áudio para uma cena.")
    return [item for item in boundaries if item["text"]]


def _approximate_boundaries(text: str, duration: float) -> list[dict[str, Any]]:
    tokens = re.findall(r"\S+", text)
    weights = [max(1, len(token)) for token in tokens]
    total = sum(weights) or 1
    position = 0.0
    result = []
    for token, weight in zip(tokens, weights):
        span = duration * weight / total
        result.append({"offset": position, "duration": span, "text": token})
        position += span
    return result


def _srt_time(seconds: float) -> str:
    ms = max(0, int(round(seconds * 1000)))
    hours, ms = divmod(ms, 3_600_000)
    minutes, ms = divmod(ms, 60_000)
    secs, ms = divmod(ms, 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d},{ms:03d}"


def _caption_groups(boundaries: list[dict[str, Any]], max_chars: int) -> list[dict[str, Any]]:
    groups: list[dict[str, Any]] = []
    current: list[dict[str, Any]] = []
    current_length = 0
    for word in boundaries:
        token = word["text"].strip()
        if not token:
            continue
        extra = len(token) + (1 if current else 0)
        if current and current_length + extra > max_chars:
            groups.append(_make_group(current))
            current, current_length = [], 0
        current.append(word)
        current_length += len(token) + (1 if len(current) > 1 else 0)
        if re.search(r"[.!?…][\"'»)]?$", token) and current_length >= max_chars * 0.55:
            groups.append(_make_group(current))
            current, current_length = [], 0
    if current:
        groups.append(_make_group(current))
    return groups


def _make_group(words: list[dict[str, Any]]) -> dict[str, Any]:
    start = min(float(item["offset"]) for item in words)
    end = max(float(item["offset"]) + float(item["duration"]) for item in words)
    return {"start": start, "end": end, "text": " ".join(item["text"] for item in words)}


def _write_srt(scenes: list[dict[str, Any]], segment_boundaries: list[list[dict[str, Any]]],
               segment_durations: list[float], destination: Path, aspect: str) -> None:
    if len(scenes) != len(segment_boundaries) or len(scenes) != len(segment_durations):
        raise RuntimeError("As cenas, os timestamps e as durações precisam ter o mesmo tamanho.")
    try:
        durations = [float(duration) for duration in segment_durations]
    except (TypeError, ValueError) as exc:
        raise RuntimeError("As durações das cenas precisam ser números positivos.") from exc
    if any(not math.isfinite(duration) or duration <= 0 for duration in durations):
        raise RuntimeError("As durações das cenas precisam ser números positivos.")
    max_chars = 42 if aspect == "9:16" else 58
    entries: list[tuple[float, float, str]] = []
    scene_offset = 0.0
    for scene, boundaries, duration in zip(scenes, segment_boundaries, durations):
        cues = _caption_groups(boundaries, max_chars)
        for cue in cues:
            start = scene_offset + min(duration, max(0.0, cue["start"]))
            end = scene_offset + min(duration, max(cue["end"], cue["start"] + 0.18))
            if end <= start:
                end = min(scene_offset + duration, start + 0.18)
            if end > start:
                entries.append((start, end, cue["text"].strip()))
        scene_offset += duration

    if not entries:
        raise RuntimeError("Não foi possível gerar cues de legenda a partir dos timestamps de fala.")
    lines: list[str] = []
    previous_end = 0.0
    for index, (start, end, text) in enumerate(entries, start=1):
        start = max(start, previous_end)
        end = max(start + 0.10, end)
        previous_end = end
        lines.extend((str(index), f"{_srt_time(start)} --> {_srt_time(end)}", text, ""))
    destination.write_text("\n".join(lines), encoding="utf-8-sig")


def _normalize_recorded_audio(ffmpeg: str, source: Path, destination: Path) -> None:
    if not source.is_file() or source.stat().st_size == 0:
        raise RuntimeError("O arquivo de áudio gravado não existe ou está vazio.")
    _run([
        ffmpeg, "-y", "-i", str(source), "-vn", "-af",
        "loudnorm=I=-16:TP=-1.5:LRA=11", "-ar", "24000", "-ac", "1",
        "-c:a", "libmp3lame", "-q:a", "3", str(destination),
    ], stage="normalização do áudio gravado")
    if not destination.is_file() or destination.stat().st_size == 0:
        raise RuntimeError("A normalização não produziu áudio utilizável.")


def _transcribe_recorded_audio(audio_path: Path, model_size: str, scenes: list[dict[str, Any]],
                              audio_duration: float) -> tuple[list[dict[str, Any]], float]:
    try:
        from faster_whisper import WhisperModel
    except ImportError as exc:
        raise RuntimeError(
            "O modo gravado requer faster-whisper. Instale com "
            "`python -m pip install -r agents/requirements-voice.txt`."
        ) from exc
    model = WhisperModel(model_size, device="cpu", compute_type="int8")
    segments, _info = model.transcribe(
        str(audio_path), language="pt", task="transcribe", word_timestamps=True,
        vad_filter=True, beam_size=5, temperature=0,
    )
    boundaries: list[dict[str, Any]] = []
    for segment in segments:
        words = getattr(segment, "words", None) or []
        if words:
            for word in words:
                token = str(getattr(word, "word", "")).strip()
                try:
                    start = max(0.0, float(word.start))
                    end = max(start + 0.03, float(word.end))
                except (TypeError, ValueError):
                    continue
                if token:
                    boundaries.append({"offset": start, "duration": end - start, "text": token})
            continue
        tokens = re.findall(r"\S+", str(getattr(segment, "text", "")))
        start = max(0.0, float(getattr(segment, "start", 0.0)))
        end = max(start + 0.1, float(getattr(segment, "end", start + 0.1)))
        weights = [max(1, len(token)) for token in tokens]
        total = sum(weights) or 1
        cursor = start
        for token, weight in zip(tokens, weights):
            span = (end - start) * weight / total
            boundaries.append({"offset": cursor, "duration": span, "text": token})
            cursor += span
    boundaries.sort(key=lambda item: (item["offset"], item["duration"]))
    if not boundaries:
        raise RuntimeError("O Whisper não identificou fala no áudio gravado; confira o arquivo e o idioma.")
    return _align_recording_to_script(scenes, boundaries, audio_duration)


def _align_recording_to_script(scenes: list[dict[str, Any]], recognized: list[dict[str, Any]],
                              audio_duration: float) -> tuple[list[dict[str, Any]], float]:
    expected = [token for scene in scenes for token in re.findall(r"\S+", str(scene.get("narration", "")))]
    recognized_tokens = [str(item.get("text", "")).strip() for item in recognized]

    def normalize(value: str) -> str:
        return "".join(
            char for char in unicodedata.normalize("NFKD", value.casefold())
            if char.isalnum()
        )

    expected_keys = [normalize(token) for token in expected]
    recognized_keys = [normalize(token) for token in recognized_tokens]
    matcher = difflib.SequenceMatcher(None, expected_keys, recognized_keys, autojunk=False)
    match_blocks = matcher.get_matching_blocks()
    matched_count = sum(block.size for block in match_blocks)
    match_ratio = matched_count / max(1, len(expected))
    if match_ratio < 0.25:
        return recognized, round(match_ratio, 3)

    anchors: dict[int, tuple[float, float]] = {}
    for block in match_blocks:
        for offset in range(block.size):
            expected_index = block.a + offset
            rec_index = block.b + offset
            item = recognized[rec_index]
            start = max(0.0, min(audio_duration, float(item["offset"])))
            end = max(start, min(audio_duration, start + float(item["duration"])))
            anchors[expected_index] = (start, end)

    aligned: list[dict[str, Any] | None] = [None] * len(expected)
    for index, (start, end) in anchors.items():
        aligned[index] = {"offset": start, "duration": max(0.03, end - start), "text": expected[index]}

    anchor_indices = sorted(anchors)
    previous_index = -1
    previous_end = 0.0
    for next_index in anchor_indices + [len(expected)]:
        if next_index > previous_index + 1:
            next_start = anchors[next_index][0] if next_index < len(expected) else audio_duration
            gap_start = min(previous_end, audio_duration)
            gap_end = max(gap_start, min(next_start, audio_duration))
            missing = list(range(previous_index + 1, next_index))
            weights = [max(1, len(expected[index])) for index in missing]
            total_weight = sum(weights)
            cursor = gap_start
            for index, weight in zip(missing, weights):
                span = (gap_end - gap_start) * weight / total_weight
                aligned[index] = {"offset": cursor, "duration": max(0.02, span), "text": expected[index]}
                cursor += span
        if next_index < len(expected):
            previous_end = max(previous_end, anchors[next_index][1])
        previous_index = next_index

    completed = [item for item in aligned if item is not None]
    if len(completed) != len(expected):
        raise RuntimeError("Não foi possível alinhar o texto aprovado à gravação.")
    return completed, round(match_ratio, 3)


def _allocate_scene_durations(scenes: list[dict[str, Any]], total_duration: float) -> list[float]:
    try:
        total_duration = float(total_duration)
    except (TypeError, ValueError) as exc:
        raise RuntimeError("Não foi possível repartir a duração do áudio entre as cenas.") from exc
    weights = [max(1, len(re.findall(r"\S+", str(scene.get("narration", ""))))) for scene in scenes]
    total_weight = sum(weights)
    if not scenes or not math.isfinite(total_duration) or total_duration <= 0 or total_weight <= 0:
        raise RuntimeError("Não foi possível repartir a duração do áudio entre as cenas.")
    result: list[float] = []
    consumed = 0.0
    for index, weight in enumerate(weights):
        if index == len(weights) - 1:
            duration = total_duration - consumed
        else:
            duration = total_duration * weight / total_weight
            consumed += duration
        result.append(duration)
    if any(duration <= 0 for duration in result):
        raise RuntimeError("O áudio gravado é curto demais para distribuir pelas cenas.")
    return result


def _write_srt_from_boundaries(boundaries: list[dict[str, Any]], destination: Path,
                               aspect: str, audio_duration: float) -> None:
    try:
        audio_duration = float(audio_duration)
    except (TypeError, ValueError) as exc:
        raise RuntimeError("A duração do áudio precisa ser um número positivo.") from exc
    if not math.isfinite(audio_duration) or audio_duration <= 0:
        raise RuntimeError("A duração do áudio precisa ser um número positivo.")
    max_chars = 42 if aspect == "9:16" else 58
    clean: list[dict[str, Any]] = []
    for item in boundaries:
        token = str(item.get("text", "")).strip()
        start = max(0.0, float(item.get("offset", 0.0)))
        end = min(audio_duration, start + max(0.03, float(item.get("duration", 0.03))))
        if token and start < audio_duration and end > start:
            clean.append({"offset": start, "duration": end - start, "text": token})
    groups = _caption_groups(clean, max_chars)
    lines: list[str] = []
    previous_end = 0.0
    cue_index = 0
    for cue in groups:
        start = max(previous_end, float(cue["start"]))
        end = min(audio_duration, max(float(cue["end"]), start + 0.10))
        if end <= start:
            continue
        cue_index += 1
        lines.extend((str(cue_index), f"{_srt_time(start)} --> {_srt_time(end)}", cue["text"].strip(), ""))
        previous_end = end
    if not cue_index:
        raise RuntimeError("Não foi possível gerar cues sincronizados para o áudio gravado.")
    destination.write_text("\n".join(lines), encoding="utf-8-sig")


def _srt_seconds(value: str) -> float:
    match = re.fullmatch(r"(\d{2,}):(\d{2}):(\d{2}),(\d{3})", value)
    if not match:
        raise RuntimeError(f"Timestamp SRT inválido: {value}")
    hours, minutes, seconds, milliseconds = (int(part) for part in match.groups())
    if minutes >= 60 or seconds >= 60:
        raise RuntimeError(f"Timestamp SRT inválido: {value}")
    return hours * 3600 + minutes * 60 + seconds + milliseconds / 1000


def _validate_srt(path: Path, audio_duration: float) -> None:
    try:
        audio_duration = float(audio_duration)
    except (TypeError, ValueError) as exc:
        raise RuntimeError("A duração do áudio precisa ser um número positivo.") from exc
    if not math.isfinite(audio_duration) or audio_duration <= 0:
        raise RuntimeError("A duração do áudio precisa ser um número positivo.")
    text = path.read_text(encoding="utf-8-sig")
    pattern = re.compile(r"(?m)^\d+\s*\n(\d{2,}:\d{2}:\d{2},\d{3}) --> (\d{2,}:\d{2}:\d{2},\d{3})\s*$")
    cues = pattern.findall(text)
    if not cues:
        raise RuntimeError("O SRT não contém cues de legenda válidos.")
    previous_end = 0.0
    for start_text, end_text in cues:
        start, end = _srt_seconds(start_text), _srt_seconds(end_text)
        if start < previous_end - 0.01 or end <= start:
            raise RuntimeError("Os cues do SRT estão fora de ordem ou têm duração inválida.")
        if end > audio_duration + 0.35:
            raise RuntimeError("Um cue do SRT ultrapassa a duração medida do áudio.")
        previous_end = end


def _font(size: int, bold: bool = False):
    from PIL import ImageFont
    candidates = []
    if os.name == "nt":
        fonts = Path(os.getenv("WINDIR", "C:/Windows")) / "Fonts"
        candidates.extend((fonts / ("segoeuib.ttf" if bold else "segoeui.ttf"),
                           fonts / ("arialbd.ttf" if bold else "arial.ttf")))
    for candidate in candidates:
        if candidate.is_file():
            return ImageFont.truetype(str(candidate), size=size)
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()


def _wrap_text(draw, text: str, font, max_width: int) -> list[str]:
    words = text.split()
    if not words:
        return [""]
    lines: list[str] = []
    line = words[0]
    for word in words[1:]:
        candidate = line + " " + word
        if draw.textbbox((0, 0), candidate, font=font)[2] <= max_width:
            line = candidate
        else:
            lines.append(line)
            line = word
    lines.append(line)
    return lines


def _draw_motif(draw, box: tuple[int, int, int, int], channel: str, accent: str,
                analogy: str, scene_index: int) -> None:
    left, top, right, bottom = box
    cx, cy = (left + right) // 2, (top + bottom) // 2
    width, height = right - left, bottom - top
    scale = min(width, height) / 620.0
    ink = "#25313C" if channel == "Finanças Explicadas" else "#1E2A36"
    pale = "#FFFFFF"
    topic = analogy.casefold()

    if any(word in topic for word in ("moeda", "juros", "saldo", "preço", "etiqueta", "custo", "balança")):
        radius = int(74 * scale)
        stack_count = 2 + (scene_index % 3)
        for stack in range(2):
            x = cx + (stack - 0.5) * 210 * scale
            base_y = cy + 120 * scale
            for level in range(stack_count if stack == 0 else max(1, stack_count - 1)):
                y = base_y - level * 42 * scale
                draw.rounded_rectangle((x - radius, y - radius * 0.48, x + radius, y + radius * 0.48),
                                       radius=int(16 * scale), fill=accent if level == 0 else "#D7D1C2",
                                       outline=ink, width=max(2, int(5 * scale)))
            draw.ellipse((x - radius, base_y - stack_count * 42 * scale - radius,
                          x + radius, base_y - stack_count * 42 * scale + radius),
                         fill=accent if stack == 0 else pale, outline=ink, width=max(2, int(5 * scale)))
        draw.line((cx - 235 * scale, cy + 185 * scale, cx + 235 * scale, cy + 185 * scale),
                  fill=ink, width=max(3, int(8 * scale)))
    elif any(word in topic for word in ("chip", "memória", "gpu", "processador", "núcleo", "semicondutor")):
        size = 285 * scale
        draw.rounded_rectangle((cx - size / 2, cy - size / 2, cx + size / 2, cy + size / 2),
                               radius=int(28 * scale), fill="#DDE9EC", outline=ink, width=max(3, int(8 * scale)))
        draw.rounded_rectangle((cx - size * .29, cy - size * .29, cx + size * .29, cy + size * .29),
                               radius=int(18 * scale), fill=accent, outline=ink, width=max(3, int(7 * scale)))
        for index in range(7):
            delta = (index - 3) * size * .105
            for sign in (-1, 1):
                x = cx + sign * size * .62
                draw.line((x, cy + delta, x + sign * size * .19, cy + delta), fill=ink, width=max(2, int(6 * scale)))
                y = cy + sign * size * .62
                draw.line((cx + delta, y, cx + delta, y + sign * size * .19), fill=ink, width=max(2, int(6 * scale)))
    elif any(word in topic for word in ("fluxo", "caminho", "fila", "conex", "dados", "rodovia", "estreita")):
        node_count = 5
        points = []
        for index in range(node_count):
            x = left + width * (0.12 + 0.19 * index)
            y = cy + ((-1) ** index) * height * 0.14
            points.append((int(x), int(y)))
        draw.line(points, fill=ink, width=max(5, int(14 * scale)), joint="curve")
        for index, (x, y) in enumerate(points):
            r = int(34 * scale)
            draw.ellipse((x-r, y-r, x+r, y+r), fill=accent if index in (0, node_count-1) else pale,
                         outline=ink, width=max(3, int(7 * scale)))
    else:
        bars = 4
        bar_width = int(width * 0.13)
        gap = int(width * 0.055)
        total = bars * bar_width + (bars - 1) * gap
        x0 = cx - total // 2
        base = cy + int(height * 0.25)
        for index in range(bars):
            bar_height = int(height * (0.25 + 0.12 * ((index + scene_index) % bars)))
            x = x0 + index * (bar_width + gap)
            draw.rounded_rectangle((x, base - bar_height, x + bar_width, base), radius=int(14 * scale),
                                   fill=accent if index == scene_index % bars else "#D7D1C2",
                                   outline=ink, width=max(2, int(5 * scale)))


def _render_frame(scene: dict[str, Any], channel: str, aspect: str, index: int,
                  total: int, destination: Path) -> None:
    try:
        from PIL import Image, ImageDraw
    except ImportError as exc:
        raise RuntimeError("Pillow não está instalado; inclua Pillow em agents/requirements.txt.") from exc

    size = VERTICAL if aspect == "9:16" else WIDE
    width, height = size
    tech = channel == "Tech & Chips"
    accent = "#F59E0B" if tech else "#10B981"
    second = "#22D3EE" if tech else "#F4B740"
    bg_top = (9, 13, 22) if tech else (20, 29, 40)
    bg_bottom = (18, 30, 43) if tech else (24, 39, 47)
    gradient = Image.new("RGB", (1, height))
    gradient.putdata([
        tuple(round(bg_top[i] * (1 - y / max(1, height - 1)) + bg_bottom[i] * (y / max(1, height - 1)))
              for i in range(3))
        for y in range(height)
    ])
    image = gradient.resize(size)
    draw = ImageDraw.Draw(image)

    vertical = aspect == "9:16"
    margin = 96 if vertical else 110
    # Fine paper grain is deliberately quiet so it never competes with text.
    for row in range(8):
        for col in range(6):
            x = int(width * (0.035 + col * 0.185))
            y = int(height * (0.035 + row * 0.13))
            radius = max(1, width // 720)
            draw.ellipse((x-radius, y-radius, x+radius, y+radius), fill=(31, 43, 56))

    header_top, header_bottom = (72, 142) if vertical else (42, 100)
    draw.rounded_rectangle((margin, header_top, width-margin, header_bottom), radius=24,
                           fill="#14202C", outline=second, width=3)
    header_size = 26 if vertical else 22
    draw.text((margin+22, header_top+16),
              f"{channel.upper()}   /   {index+1:02d} — {total:02d}",
              font=_font(header_size, True), fill=second)

    title_size = 72 if vertical else 66
    min_title_size = 48 if vertical else 42
    max_title_lines = 3 if vertical else 2
    title_y = 190 if vertical else 128
    title_width = width - 2*margin - 12
    while True:
        title_font = _font(title_size, True)
        title_lines = _wrap_text(draw, scene["top_title"], title_font, title_width)
        if len(title_lines) <= max_title_lines or title_size <= min_title_size:
            break
        title_size -= 2
    if len(title_lines) > max_title_lines:
        raise ValueError(f"Título longo demais para a área segura: {scene['top_title']}")
    draw.multiline_text((margin, title_y), "\n".join(title_lines), font=title_font,
                        fill="#F7F4EC", spacing=8)
    title_bottom = title_y + int(title_size * 1.12 * len(title_lines))
    draw.rounded_rectangle((margin, title_bottom+10, margin+164, title_bottom+20),
                           radius=5, fill=accent)

    progress_label_y = title_bottom + (30 if vertical else 26)
    progress_y = title_bottom + (55 if vertical else 49)
    progress_right = width - margin
    draw.text((margin, progress_label_y), f"PROGRESSO   {index+1:02d}/{total:02d}",
              font=_font(20 if vertical else 17, True), fill=second)
    draw.rounded_rectangle((margin, progress_y, progress_right, progress_y+12),
                           radius=6, fill="#263544")
    progress_end = margin + max(18, int((progress_right-margin) * (index+1) / max(1, total)))
    draw.rounded_rectangle((margin, progress_y, progress_end, progress_y+12),
                           radius=6, fill=accent)

    if vertical:
        card_top, card_bottom = 500, 1225
        panel_top, panel_bottom = 1260, 1460
        draw.rounded_rectangle((margin+7, card_top+9, width-margin+7, card_bottom+9), radius=42,
                               fill="#05090F")
        draw.rounded_rectangle((margin, card_top, width-margin, card_bottom), radius=42,
                               fill="#E8E4D9", outline=accent, width=5)
        _draw_motif(draw, (margin+30, card_top+32, width-margin-30, card_bottom-32), channel, accent,
                    scene.get("analogy_visual", ""), index)
        draw.rounded_rectangle((margin, panel_top, width-margin, panel_bottom), radius=32,
                               fill="#14202C", outline=second, width=3)
        draw.rounded_rectangle((margin+20, panel_top+24, margin+29, panel_bottom-24),
                               radius=4, fill=accent)
        draw.text((margin+50, panel_top+19), "DESTAQUE EM FOCO", font=_font(23, True), fill=second)
        highlight = scene.get("caption_highlights", [""])[0]
        highlight_size = 44
        highlight_width = width - 2*margin - 104
        while True:
            highlight_font = _font(highlight_size, True)
            highlight_lines = _wrap_text(draw, highlight, highlight_font, highlight_width)
            if len(highlight_lines) <= 3 or highlight_size <= 30:
                break
            highlight_size -= 2
        if len(highlight_lines) > 3:
            raise ValueError(f"Destaque longo demais para a área segura: {highlight}")
        draw.multiline_text((margin+50, panel_top+67), "\n".join(highlight_lines),
                            font=highlight_font, fill=second, spacing=4)
    else:
        card_top, card_bottom = 350, 755
        panel_top, panel_bottom = 780, 885
        draw.rounded_rectangle((margin+7, card_top+9, width-margin+7, card_bottom+9), radius=38,
                               fill="#05090F")
        draw.rounded_rectangle((margin, card_top, width-margin, card_bottom), radius=38,
                               fill="#E8E4D9", outline=accent, width=5)
        _draw_motif(draw, (margin+35, card_top+20, width-margin-35, card_bottom-20), channel, accent,
                    scene.get("analogy_visual", ""), index)
        draw.rounded_rectangle((margin, panel_top, width-margin, panel_bottom), radius=26,
                               fill="#14202C", outline=second, width=2)
        draw.text((margin+20, panel_top+12), "DESTAQUE", font=_font(18, True), fill=second)
        highlight = scene.get("caption_highlights", [""])[0]
        highlight_size = 31
        highlight_width = width - 2*margin - 40
        while True:
            highlight_font = _font(highlight_size, True)
            highlight_lines = _wrap_text(draw, highlight, highlight_font, highlight_width)
            if len(highlight_lines) <= 2 or highlight_size <= 22:
                break
            highlight_size -= 1
        if len(highlight_lines) > 2:
            raise ValueError(f"Destaque longo demais para a área segura: {highlight}")
        draw.multiline_text((margin+20, panel_top+37), "\n".join(highlight_lines),
                            font=highlight_font, fill=second, spacing=2)

    image.save(destination, format="PNG", optimize=True)


def _ffmpeg_concat_quote(path: Path) -> str:
    return path.resolve().as_posix().replace("'", "'\\''")


def _ffmpeg_filter_quote(path: Path) -> str:
    """Quote an absolute subtitle path for FFmpeg's filtergraph option parser."""
    return path.resolve().as_posix().replace("\\", "\\\\").replace(":", r"\:").replace("'", r"\'").replace(",", r"\,")


def _validate_video(ffmpeg: str, ffprobe: str, video: Path, expected: tuple[int, int],
                    audio_duration: float) -> dict[str, Any]:
    metadata = _probe(ffprobe, video)
    streams = metadata.get("streams", [])
    video_streams = [stream for stream in streams if stream.get("codec_type") == "video"]
    audio_streams = [stream for stream in streams if stream.get("codec_type") == "audio"]
    subtitle_streams = [stream for stream in streams if stream.get("codec_type") == "subtitle"]
    if not video_streams or not audio_streams or not subtitle_streams:
        raise RuntimeError("O MP4 precisa conter vídeo, áudio e faixa sincronizada de legenda mov_text.")
    nondefault_mov_text = [
        stream for stream in subtitle_streams
        if stream.get("codec_name") == "mov_text" and not stream.get("disposition", {}).get("default", 0)
    ]
    if not nondefault_mov_text:
        raise RuntimeError("A faixa mov_text da legenda precisa estar marcada como não padrão.")
    actual_size = (int(video_streams[0].get("width", 0)), int(video_streams[0].get("height", 0)))
    if actual_size != expected:
        raise RuntimeError(f"Resolução inesperada no MP4: {actual_size[0]}x{actual_size[1]}.")
    duration = float(metadata.get("format", {}).get("duration", 0))
    if duration <= 0 or abs(duration - audio_duration) > 0.75:
        raise RuntimeError(f"Duração de vídeo/áudio divergente: vídeo={duration:.2f}s, áudio={audio_duration:.2f}s.")
    _run([ffmpeg, "-v", "error", "-i", str(video), "-f", "null", "-"], stage="decodificação integral do MP4")
    return {
        "duration_sec": round(duration, 3),
        "resolution": f"{actual_size[0]}x{actual_size[1]}",
        "video_codec": video_streams[0].get("codec_name", ""),
        "audio_codec": audio_streams[0].get("codec_name", ""),
        "subtitle_codec": subtitle_streams[0].get("codec_name", ""),
    }


def _notify_progress(callback: Callable[[str, int, str], None] | None,
                     stage: str, percent: int, message: str) -> None:
    if callback is None:
        return
    try:
        callback(stage, percent, message)
    except Exception:
        # Progress reporting must not invalidate otherwise successful media output.
        return


def _render_with_pillow_and_ffmpeg(
    *,
    ffmpeg: str,
    scenes: list[dict[str, Any]],
    channel: str,
    aspect: str,
    expected: tuple[int, int],
    segment_durations: list[float],
    total_duration: float,
    work: Path,
    temp_audio: Path,
    subtitle_output: Path,
    blank_default_srt: Path,
    temp_video: Path,
    progress_callback: Callable[[str, int, str], None] | None,
) -> None:
    frame_paths: list[Path] = []
    for index, scene in enumerate(scenes):
        frame = work / f"frame_{index + 1:02d}.png"
        _render_frame(scene, channel, aspect, index, len(scenes), frame)
        frame_paths.append(frame)
        percent = 82 + round(5 * (index + 1) / len(scenes))
        _notify_progress(
            progress_callback, "rendering", percent,
            f"Quadro visual {index + 1} de {len(scenes)} preparado.",
        )
    frame_manifest = work / "frames.txt"
    manifest_lines = []
    for frame, duration in zip(frame_paths, segment_durations):
        manifest_lines.extend((f"file '{_ffmpeg_concat_quote(frame)}'", f"duration {duration:.6f}"))
    manifest_lines.append(f"file '{_ffmpeg_concat_quote(frame_paths[-1])}'")
    frame_manifest.write_text("\n".join(manifest_lines) + "\n", encoding="utf-8")

    subtitle_path = _ffmpeg_filter_quote(subtitle_output)
    # SRT/libass uses a 384x288 virtual canvas unless explicit ASS metadata is supplied.
    subtitle_font_px = 42 if aspect == "9:16" else 38
    subtitle_size = max(1, round(subtitle_font_px * 384 / expected[0]))
    subtitle_side_px = 96 if aspect == "9:16" else 120
    subtitle_side_margin = max(1, round(subtitle_side_px * 384 / expected[0]))
    subtitle_bottom_px = 190 if aspect == "9:16" else 78
    subtitle_bottom_margin = max(1, round(subtitle_bottom_px * 288 / expected[1]))
    subtitle_style = (
        f"FontName=Segoe UI,FontSize={subtitle_size},Bold=1,"
        "PrimaryColour=&H00F7F4EC,OutlineColour=&H00101824,"
        "BackColour=&H70101824,BorderStyle=3,Outline=2,Shadow=1,Alignment=2,"
        f"MarginL={subtitle_side_margin},MarginR={subtitle_side_margin},MarginV={subtitle_bottom_margin}"
    )
    video_filter = (
        f"fps=30,subtitles=filename='{subtitle_path}':force_style='{subtitle_style}',format=yuv420p"
    )
    _notify_progress(progress_callback, "rendering", 92, "FFmpeg renderizando o MP4 com áudio e legendas.")
    _run([
        ffmpeg, "-y", "-f", "concat", "-safe", "0", "-i", str(frame_manifest),
        "-i", str(temp_audio), "-i", str(subtitle_output), "-i", str(blank_default_srt),
        "-map", "0:v:0", "-map", "1:a:0", "-map", "2:0", "-map", "3:0",
        "-vf", video_filter, "-r", "30",
        "-c:v", "libx264", "-preset", "medium", "-crf", "22",
        "-c:a", "aac", "-b:a", "160k", "-c:s", "mov_text",
        "-metadata:s:s:0", "language=por", "-disposition:s:0", "0",
        "-metadata:s:s:1", "language=und", "-disposition:s:1", "default", "-movflags", "+faststart",
        "-t", f"{total_duration:.6f}", str(temp_video),
    ], stage="renderização do MP4 com áudio e faixa SRT")


def _mux_hyperframes_video(
    *,
    ffmpeg: str,
    hf_video: Path,
    temp_audio: Path,
    subtitle_output: Path,
    blank_default_srt: Path,
    total_duration: float,
    temp_video: Path,
) -> None:
    _run([
        ffmpeg, "-y", "-i", str(hf_video),
        "-i", str(temp_audio), "-i", str(subtitle_output), "-i", str(blank_default_srt),
        "-map", "0:v:0", "-map", "1:a:0", "-map", "2:0", "-map", "3:0",
        "-vf", "fps=30,format=yuv420p", "-r", "30",
        "-c:v", "libx264", "-preset", "medium", "-crf", "20",
        "-c:a", "aac", "-b:a", "160k", "-c:s", "mov_text",
        "-metadata:s:s:0", "language=por", "-disposition:s:0", "0",
        "-metadata:s:s:1", "language=und", "-disposition:s:1", "default", "-movflags", "+faststart",
        "-t", f"{total_duration:.6f}", str(temp_video),
    ], stage="muxing HyperFrames MP4 com áudio e faixa SRT")


def render_media(script: dict[str, Any], *, audio_dir: Path, video_dir: Path, base_name: str,
                 voice: str = "pt-BR-FranciscaNeural", audio_path: Path | None = None,
                 voice_mode: str = "edge", elevenlabs_adapter: ElevenLabsAdapter | None = None,
                 whisper_model: str = "base",
                 renderer: str = "auto",
                 progress_callback: Callable[[str, int, str], None] | None = None) -> dict[str, Any]:
    """Build PT-BR scene audio, word-timed SRT, HyperFrames (or Pillow fallback) visuals and a validated MP4."""
    ffmpeg, ffprobe = _require_tools()
    try:
        from PIL import Image, ImageDraw  # noqa: F401
        from mutagen.mp3 import MP3  # noqa: F401
    except ImportError as exc:
        raise RuntimeError("Dependências de mídia ausentes; execute pip install -r agents/requirements.txt.") from exc
    if not isinstance(script, dict) or not isinstance(script.get("scenes"), list) or not script["scenes"]:
        raise ValueError("O roteiro não contém cenas renderizáveis.")
    aspect = script.get("aspect_ratio")
    if aspect not in ("9:16", "16:9"):
        raise ValueError("aspect_ratio precisa ser 9:16 ou 16:9.")
    channel = str(script.get("channel", ""))
    scenes = script["scenes"]
    if any(not isinstance(scene, dict) for scene in scenes):
        raise ValueError("Cada cena precisa ser um objeto JSON.")
    if any(not str(scene.get("narration", "")).strip() for scene in scenes):
        raise ValueError("Toda cena precisa conter narração para gerar áudio e legenda.")
    if voice_mode not in {"edge", "gravado", "clonado"}:
        raise ValueError("voice_mode precisa ser edge, gravado ou clonado.")
    if audio_path is not None and voice_mode == "clonado":
        raise ValueError("Escolha áudio gravado ou voz clonada, não ambos.")
    effective_voice_mode = "gravado" if audio_path is not None else voice_mode
    if effective_voice_mode == "gravado" and audio_path is None:
        raise ValueError("O modo gravado exige audio_path.")
    if effective_voice_mode == "clonado" and elevenlabs_adapter is None:
        elevenlabs_adapter = ElevenLabsAdapter.from_environment()

    requested_renderer = (renderer or "auto").strip().casefold()
    if requested_renderer == "auto":
        env_renderer = os.getenv("MOTIONSTUDIO_RENDERER", "").strip().casefold()
        if env_renderer in {"hyperframes", "pillow"}:
            requested_renderer = env_renderer
    if requested_renderer not in {"auto", "hyperframes", "pillow"}:
        raise ValueError("renderer precisa ser auto, hyperframes ou pillow.")

    audio_dir.mkdir(parents=True, exist_ok=True)
    video_dir.mkdir(parents=True, exist_ok=True)
    audio_final = audio_dir / f"{_slug(base_name)}.mp3"
    video_final = video_dir / f"{_slug(base_name)}.mp4"
    srt_final = video_dir / f"{_slug(base_name)}.srt"
    if any(path.exists() for path in (audio_final, video_final, srt_final)):
        raise FileExistsError("Um ou mais arquivos de mídia de destino já existem; use outro base_name.")

    with tempfile.TemporaryDirectory(prefix="motionstudio_media_") as temp_name:
        work = Path(temp_name)
        segment_durations: list[float] = []
        temp_audio = work / "narration.mp3"
        subtitle_output = work / "subtitles.srt"
        boundaries_by_scene: list[list[dict[str, Any]]] | None = None
        recorded_boundaries: list[dict[str, Any]] | None = None
        if audio_path is None:
            _notify_progress(progress_callback, "generating_audio", 67, "Sintetizando a narração por cena.")
            raw_segments: list[Path] = []
            boundaries_by_scene = []
            source_durations: list[float] = []
            for index, scene in enumerate(scenes, start=1):
                raw_path = work / f"scene_{index:02d}_tts.mp3"
                boundaries = asyncio.run(_synthesize_scene(
                    str(scene["narration"]), raw_path, voice,
                    voice_mode=effective_voice_mode, elevenlabs_adapter=elevenlabs_adapter,
                ))
                duration = _audio_duration(raw_path, ffprobe)
                if not boundaries:
                    boundaries = _approximate_boundaries(str(scene["narration"]), duration)
                raw_segments.append(raw_path)
                boundaries_by_scene.append(boundaries)
                source_durations.append(duration)
                percent = 67 + round(9 * index / len(scenes))
                _notify_progress(progress_callback, "generating_audio", percent,
                                 f"Narração sintetizada para a cena {index} de {len(scenes)}.")

            normalized_segments: list[Path] = []
            for index, (scene, raw_path, source_duration) in enumerate(zip(scenes, raw_segments, source_durations), start=1):
                try:
                    declared = max(0.5, float(scene.get("duration_sec", 0.5)))
                except (TypeError, ValueError):
                    declared = 0.5
                target = max(declared, source_duration)
                normalized_path = work / f"scene_{index:02d}_normalized.mp3"
                graph = f"apad=whole_dur={target:.6f},atrim=duration={target:.6f},asetpts=PTS-STARTPTS"
                _run([
                    ffmpeg, "-y", "-i", str(raw_path), "-af", graph, "-t", f"{target:.6f}",
                    "-ar", "48000", "-ac", "2", "-c:a", "libmp3lame", "-q:a", "3", str(normalized_path),
                ], stage=f"normalização da fala da cena {index}")
                measured = _audio_duration(normalized_path, ffprobe)
                normalized_segments.append(normalized_path)
                segment_durations.append(measured)

            concat_path = work / "audio_concat.txt"
            concat_path.write_text("".join(f"file '{_ffmpeg_concat_quote(path)}'\n" for path in normalized_segments), encoding="utf-8")
            _run([ffmpeg, "-y", "-f", "concat", "-safe", "0", "-i", str(concat_path), "-c:a", "copy", str(temp_audio)],
                 stage="concatenação da narração")
            total_duration = _audio_duration(temp_audio, ffprobe)
            _write_srt(scenes, boundaries_by_scene, segment_durations, subtitle_output, aspect)
        else:
            _notify_progress(progress_callback, "generating_audio", 68, "Normalizando a narração gravada e alinhando a fala.")
            source_audio = Path(audio_path).expanduser().resolve()
            _normalize_recorded_audio(ffmpeg, source_audio, temp_audio)
            total_duration = _audio_duration(temp_audio, ffprobe)
            segment_durations = _allocate_scene_durations(scenes, total_duration)
            recorded_boundaries, transcript_match_ratio = _transcribe_recorded_audio(
                temp_audio, whisper_model, scenes, total_duration
            )
            _write_srt_from_boundaries(recorded_boundaries, subtitle_output, aspect, total_duration)
        _validate_srt(subtitle_output, total_duration)
        _notify_progress(progress_callback, "rendering", 82, "Áudio e SRT prontos; compondo cenas visuais.")

        expected = VERTICAL if aspect == "9:16" else WIDE
        temp_video = work / "render.mp4"
        # FFmpeg 9 auto-marks a sole subtitle stream as default even when given disposition 0.
        # A zero-width blank default track prevents that fallback; the real captions stay non-default.
        blank_default_srt = work / "blank_default.srt"
        blank_default_srt.write_text(
            "1\n00:00:00,000 --> 00:00:00,100\n\u200b\n", encoding="utf-8-sig"
        )

        renderer_used = "pillow"
        brand_aesthetic: str | None = None
        hf_fallback_reason: str | None = None

        if requested_renderer in {"auto", "hyperframes"}:
            try:
                brand = get_brand_system(channel)
                brand_aesthetic = brand.aesthetic_name
                caption_groups = build_dynamic_caption_groups(
                    scenes,
                    boundaries_by_scene=boundaries_by_scene,
                    segment_durations=segment_durations,
                    flat_boundaries=recorded_boundaries,
                    brand=brand,
                    aspect=aspect,
                )
                hf_raw = work / "hyperframes_raw.mp4"
                _notify_progress(progress_callback, "rendering", 85, "Renderizando cenas e legendas dinâmicas com HyperFrames.")
                render_hyperframes_video(
                    script=script,
                    segment_durations=segment_durations,
                    caption_groups=caption_groups,
                    work_dir=work,
                    output_mp4=hf_raw,
                )
                _notify_progress(progress_callback, "rendering", 93, "Compondo MP4 final com áudio e faixa SRT.")
                _mux_hyperframes_video(
                    ffmpeg=ffmpeg,
                    hf_video=hf_raw,
                    temp_audio=temp_audio,
                    subtitle_output=subtitle_output,
                    blank_default_srt=blank_default_srt,
                    total_duration=total_duration,
                    temp_video=temp_video,
                )
                renderer_used = "hyperframes"
            except (HyperFramesUnavailableError, RuntimeError, subprocess.SubprocessError, OSError, ValueError) as exc:
                if requested_renderer == "hyperframes":
                    raise
                hf_fallback_reason = str(exc)[:240]
                _notify_progress(
                    progress_callback, "rendering", 84,
                    "HyperFrames indisponível nesta execução; usando motor visual Pillow como fallback.",
                )

        if renderer_used != "hyperframes":
            _render_with_pillow_and_ffmpeg(
                ffmpeg=ffmpeg,
                scenes=scenes,
                channel=channel,
                aspect=aspect,
                expected=expected,
                segment_durations=segment_durations,
                total_duration=total_duration,
                work=work,
                temp_audio=temp_audio,
                subtitle_output=subtitle_output,
                blank_default_srt=blank_default_srt,
                temp_video=temp_video,
                progress_callback=progress_callback,
            )

        _notify_progress(progress_callback, "rendering", 97, "Render concluído; validando faixas e decodificação integral.")
        report = _validate_video(ffmpeg, ffprobe, temp_video, expected, total_duration)
        if not (work / "subtitles.srt").is_file() or (work / "subtitles.srt").stat().st_size == 0:
            raise RuntimeError("O arquivo SRT não foi gerado ou está vazio.")
        shutil.move(str(temp_audio), str(audio_final))
        shutil.move(str(subtitle_output), str(srt_final))
        shutil.move(str(temp_video), str(video_final))
        _notify_progress(progress_callback, "rendering", 99, "QA técnico aprovado; artefatos de mídia salvos.")

    return {
        "audio_path": str(audio_final),
        "srt_path": str(srt_final),
        "video_path": str(video_final),
        "voice": voice if effective_voice_mode == "edge" else (
            "ElevenLabs voice clone" if effective_voice_mode == "clonado" else "gravado"
        ),
        "audio_mode": effective_voice_mode,
        "whisper_model": whisper_model if audio_path is not None else None,
        "transcript_script_match_ratio": transcript_match_ratio if audio_path is not None else None,
        "aspect_ratio": aspect,
        "renderer_used": renderer_used,
        "brand_aesthetic": brand_aesthetic,
        "hyperframes_fallback_reason": hf_fallback_reason,
        **report,
    }
