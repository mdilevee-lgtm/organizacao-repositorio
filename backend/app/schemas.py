from __future__ import annotations

import re
from typing import Any, Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

ChannelName = Literal["Tech & Chips", "Finanças Explicadas"]
AspectRatio = Literal["9:16", "16:9"]
ComponentType = Literal["title_card", "bar_chart", "line_chart", "kpi_card", "comparison", "lower_third"]
TransitionType = Literal["whip", "morph", "blur_swap", "colour_flood", "dip_cut", "cut"]

_FORBIDDEN = re.compile(
    r"(?i)(?:\bN\s*/\s*D\b|\bnão\s+informado\b|\bTODO\b|\bTBD\b|"
    r"\bplaceholder\b|\[[^\]\r\n]{1,100}\]|\{\{[^{}\r\n]{1,100}\}\})"
)
_MID_VIDEO_CTA = re.compile(
    r"(?i)\b(?:inscreva(?:-se)?|se inscreva|assine o canal|deixe seu like|"
    r"curta o vídeo|comente(?: aqui)?|deixe um comentário|subscribe|like and subscribe)\b"
)


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Source(StrictModel):
    titulo: str = Field(min_length=1, max_length=300)
    url: str = Field(min_length=8, max_length=2048)

    @field_validator("url")
    @classmethod
    def public_http_url(cls, value: str) -> str:
        parsed = urlsplit(value)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            raise ValueError("A fonte precisa ser uma URL pública http(s).")
        if parsed.username or parsed.password:
            raise ValueError("URL de fonte não pode conter credenciais embutidas.")
        return value


class LowerThirdSpec(StrictModel):
    title: str = Field(min_length=1, max_length=120)
    subtitle: str | None = Field(default=None, max_length=160)
    tag: str | None = Field(default=None, max_length=40)


class Scene(StrictModel):
    scene_id: str = Field(min_length=1, max_length=80)
    role: str = Field(min_length=1, max_length=80)
    top_title: str = Field(min_length=1, max_length=180)
    bg_theme: str = Field(min_length=1, max_length=120)
    character_preset: str = Field(min_length=1, max_length=120)
    analogy_visual: str = Field(min_length=1, max_length=500)
    narration: str = Field(min_length=1, max_length=6000)
    caption_highlights: list[str] = Field(min_length=1, max_length=12)
    duration_sec: float = Field(ge=0.5, le=300)
    component_type: ComponentType | None = None
    component_props: dict[str, Any] | None = None
    lower_third: LowerThirdSpec | None = None
    transition: TransitionType | None = None

    @field_validator("caption_highlights")
    @classmethod
    def highlights_nonempty(cls, values: list[str]) -> list[str]:
        if any(not value.strip() for value in values):
            raise ValueError("Destaques não podem estar vazios.")
        return values


def _nested_strings(value: Any) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        items: list[str] = []
        for item in value.values():
            items.extend(_nested_strings(item))
        return items
    if isinstance(value, list):
        items = []
        for item in value:
            items.extend(_nested_strings(item))
        return items
    return []


class VideoScript(StrictModel):
    channel: ChannelName
    aspect_ratio: AspectRatio
    project_title: str = Field(min_length=1, max_length=240)
    fontes: list[Source] = Field(max_length=30)
    scenes: list[Scene] = Field(min_length=1, max_length=12)

    @model_validator(mode="after")
    def enforce_editorial_basics(self) -> "VideoScript":
        if len({scene.scene_id for scene in self.scenes}) != len(self.scenes):
            raise ValueError("scene_id precisa ser único dentro do roteiro.")

        visible_fields = [self.project_title]
        for scene in self.scenes:
            visible_fields.extend((scene.top_title, scene.bg_theme, scene.character_preset,
                                   scene.analogy_visual, scene.narration, *scene.caption_highlights,
                                   *_nested_strings(scene.component_props),
                                   *_nested_strings(scene.lower_third.model_dump() if scene.lower_third else None)))
            narration = scene.narration.casefold()
            for highlight in scene.caption_highlights:
                if highlight.casefold() not in narration:
                    raise ValueError(
                        f"O destaque '{highlight}' não aparece literalmente na narração de {scene.scene_id}."
                    )

        if any(_FORBIDDEN.search(value) for value in visible_fields):
            raise ValueError("Roteiro contém placeholder proibido em fala ou conteúdo visual.")

        for scene in self.scenes[:-1]:
            scene_text = [
                scene.top_title, scene.analogy_visual, scene.narration, *scene.caption_highlights,
                *_nested_strings(scene.component_props),
                *_nested_strings(scene.lower_third.model_dump() if scene.lower_third else None),
            ]
            if any(_MID_VIDEO_CTA.search(value) for value in scene_text):
                raise ValueError("Pedidos promocionais só podem aparecer no encerramento, não no meio do vídeo.")
        return self


class VideoJobMetadata(StrictModel):
    channel: str = Field(min_length=2, max_length=80)
    topic: str = Field(min_length=3, max_length=500)
    aspect_ratio: AspectRatio = "9:16"

    @field_validator("channel")
    @classmethod
    def channel_name_is_normalized(cls, value: str) -> str:
        normalized = " ".join(value.split())
        if len(normalized) < 2:
            raise ValueError("Informe o nome de um canal.")
        return normalized

    @field_validator("topic")
    @classmethod
    def topic_is_meaningful(cls, value: str) -> str:
        normalized = " ".join(value.split())
        if len(normalized) < 3:
            raise ValueError("Informe um tema com pelo menos três caracteres úteis.")
        return normalized


class VideoJobCreate(VideoJobMetadata):
    voice_mode: Literal["edge", "clonado"] = "edge"
    voice_authorized: Literal[True] | None = None

    @model_validator(mode="after")
    def require_cloud_voice_consent(self) -> "VideoJobCreate":
        if self.voice_mode == "clonado" and self.voice_authorized is not True:
            raise ValueError("O modo clonado exige consentimento explícito para enviar a narração ao ElevenLabs.")
        if self.voice_mode == "edge" and self.voice_authorized is not None:
            raise ValueError("voice_authorized só pode ser enviado para o modo clonado.")
        return self


class RecordedVideoJobCreate(VideoJobMetadata):
    """Validated job metadata for a local browser-recorded narration upload."""

    voice_authorized: Literal[True]
