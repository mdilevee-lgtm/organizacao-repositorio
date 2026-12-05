from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any


@dataclass(frozen=True)
class SafeMargins:
    top: int
    right: int
    bottom: int
    left: int
    lower_rail_right: int
    caption_bottom: int
    caption_max_width: int


@dataclass(frozen=True)
class ChannelPalette:
    bg_primary: str
    bg_secondary: str
    surface: str
    surface_alt: str
    border: str
    text_primary: str
    text_secondary: str
    text_muted: str
    accent_primary: str
    accent_secondary: str
    accent_positive: str
    accent_danger: str
    grid_line: str
    shadow: str


@dataclass(frozen=True)
class ChannelTypography:
    display_font: str
    body_font: str
    mono_font: str
    title_size_vertical: int
    title_size_wide: int
    body_size_vertical: int
    body_size_wide: int
    caption_size_vertical: int
    caption_size_wide: int


@dataclass(frozen=True)
class AnimationRhythm:
    enter_duration: float
    exit_duration: float
    stagger: float
    enter_ease: str
    exit_ease: str
    default_transition: str
    style_name: str


@dataclass(frozen=True)
class CaptionTheme:
    container_bg: str
    container_border: str
    text_color: str
    active_word_color: str
    active_word_bg: str
    highlight_color: str
    max_words_vertical: int
    max_words_wide: int
    border_radius: int


@dataclass(frozen=True)
class BrandDesignSystem:
    channel: str
    slug: str
    aesthetic_name: str
    palette: ChannelPalette
    typography: ChannelTypography
    rhythm: AnimationRhythm
    captions: CaptionTheme
    margins_vertical: SafeMargins
    margins_wide: SafeMargins

    def margins_for(self, aspect_ratio: str) -> SafeMargins:
        return self.margins_vertical if aspect_ratio == "9:16" else self.margins_wide

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


BRAND_SYSTEMS: dict[str, BrandDesignSystem] = {
    "Tech & Chips": BrandDesignSystem(
        channel="Tech & Chips",
        slug="tech-chips",
        aesthetic_name="Dark Blueprint / Silicon Neon",
        palette=ChannelPalette(
            bg_primary="#090D16",
            bg_secondary="#111827",
            surface="#131F30",
            surface_alt="#0E1726",
            border="#1E3A5F",
            text_primary="#F8FAFC",
            text_secondary="#E2E8F0",
            text_muted="#94A3B8",
            accent_primary="#22D3EE",
            accent_secondary="#F59E0B",
            accent_positive="#34D399",
            accent_danger="#FB7185",
            grid_line="rgba(34, 211, 238, 0.08)",
            shadow="rgba(2, 6, 23, 0.65)",
        ),
        typography=ChannelTypography(
            display_font="Outfit",
            body_font="Inter",
            mono_font="JetBrains Mono",
            title_size_vertical=58,
            title_size_wide=64,
            body_size_vertical=30,
            body_size_wide=28,
            caption_size_vertical=44,
            caption_size_wide=42,
        ),
        rhythm=AnimationRhythm(
            enter_duration=0.28,
            exit_duration=0.16,
            stagger=0.06,
            enter_ease="expo.out",
            exit_ease="power3.in",
            default_transition="whip",
            style_name="snappy-technical",
        ),
        captions=CaptionTheme(
            container_bg="rgba(9, 13, 22, 0.90)",
            container_border="rgba(34, 211, 238, 0.45)",
            text_color="#F8FAFC",
            active_word_color="#090D16",
            active_word_bg="#22D3EE",
            highlight_color="#F59E0B",
            max_words_vertical=4,
            max_words_wide=6,
            border_radius=16,
        ),
        # 1080x1920 Shorts/Reels/TikTok safe zone: x in [120, 888], y in [288, 1248]
        # Below y=840 TikTok/universal action rail narrows x to [120, 780] (right=300).
        margins_vertical=SafeMargins(
            top=288,
            right=192,
            bottom=672,
            left=120,
            lower_rail_right=300,
            caption_bottom=680,
            caption_max_width=650,
        ),
        margins_wide=SafeMargins(
            top=88,
            right=128,
            bottom=150,
            left=128,
            lower_rail_right=128,
            caption_bottom=72,
            caption_max_width=1440,
        ),
    ),
    "Finanças Explicadas": BrandDesignSystem(
        channel="Finanças Explicadas",
        slug="financas-explicadas",
        aesthetic_name="Editorial Papel & Creme",
        palette=ChannelPalette(
            bg_primary="#F7F4EC",
            bg_secondary="#EFE9DA",
            surface="#FFFFFF",
            surface_alt="#E9E2D0",
            border="#D6CEBA",
            text_primary="#14202C",
            text_secondary="#253545",
            text_muted="#5B6978",
            accent_primary="#059669",
            accent_secondary="#D97706",
            accent_positive="#047857",
            accent_danger="#DC2626",
            grid_line="rgba(20, 32, 44, 0.06)",
            shadow="rgba(20, 32, 44, 0.14)",
        ),
        typography=ChannelTypography(
            display_font="Playfair Display",
            body_font="Inter",
            mono_font="IBM Plex Mono",
            title_size_vertical=56,
            title_size_wide=62,
            body_size_vertical=30,
            body_size_wide=28,
            caption_size_vertical=42,
            caption_size_wide=40,
        ),
        rhythm=AnimationRhythm(
            enter_duration=0.42,
            exit_duration=0.22,
            stagger=0.09,
            enter_ease="power3.out",
            exit_ease="power2.in",
            default_transition="blur_swap",
            style_name="editorial-calm",
        ),
        captions=CaptionTheme(
            container_bg="rgba(20, 32, 44, 0.92)",
            container_border="rgba(217, 119, 6, 0.55)",
            text_color="#F7F4EC",
            active_word_color="#0F172A",
            active_word_bg="#10B981",
            highlight_color="#FBBF24",
            max_words_vertical=4,
            max_words_wide=6,
            border_radius=14,
        ),
        margins_vertical=SafeMargins(
            top=288,
            right=192,
            bottom=672,
            left=120,
            lower_rail_right=300,
            caption_bottom=680,
            caption_max_width=650,
        ),
        margins_wide=SafeMargins(
            top=88,
            right=128,
            bottom=150,
            left=128,
            lower_rail_right=128,
            caption_bottom=72,
            caption_max_width=1440,
        ),
    ),
}


def get_brand_system(channel: str) -> BrandDesignSystem:
    """Return the fixed BrandDesignSystem for a supported channel."""
    if channel in BRAND_SYSTEMS:
        return BRAND_SYSTEMS[channel]
    normalized = " ".join(channel.split()).casefold()
    for key, system in BRAND_SYSTEMS.items():
        if key.casefold() == normalized:
            return system
    raise ValueError(f"Canal sem Brand Design System configurado: {channel}")
