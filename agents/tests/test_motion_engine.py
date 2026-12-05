from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from pydantic import ValidationError

from agents import media_pipeline as media
from agents import pipeline_runner as runner
from agents.brand_system import get_brand_system
from agents.hyperframes_components import build_hyperframes_project_files, infer_scene_component
from agents.hyperframes_renderer import HyperFramesUnavailableError, build_dynamic_caption_groups
from agents.llm_router import ModelRouter, is_fallback_worthy_error
from agents.script_enrichment import adapt_script_to_shorts, enrich_script_components, review_scene_timestamps
from backend.app.schemas import VideoScript


def _sample_legacy_script(aspect: str = "9:16") -> dict:
    return {
        "channel": "Tech & Chips",
        "aspect_ratio": aspect,
        "project_title": "Como a memória HBM acelera a IA",
        "fontes": [
            {"titulo": "AMD MI300X", "url": "https://www.amd.com/en/products/accelerators/instinct/mi300/mi300x.html"},
            {"titulo": "Micron HBM", "url": "https://www.micron.com/products/memory/hbm"},
        ],
        "scenes": [
            {
                "scene_id": "s1",
                "role": "hook",
                "top_title": "O GARGALO DA GPU",
                "bg_theme": "paper_dark_amber_alert",
                "character_preset": "blocker_cutout_character",
                "analogy_visual": "chip_memory_queue",
                "narration": "Sem largura de banda suficiente, os núcleos de cálculo ficam esperando novos dados.",
                "caption_highlights": ["largura de banda", "novos dados"],
                "duration_sec": 12.0,
            },
            {
                "scene_id": "s2",
                "role": "explanation",
                "top_title": "EMPILHAMENTO VERTICAL",
                "bg_theme": "paper_slate_cyan_flow",
                "character_preset": "inspector_cutout_character",
                "analogy_visual": "stacked_hbm_memory",
                "narration": "A memória HBM entrega até 5.3 TB/s de pico publicado com 192 GB próximos ao chip.",
                "caption_highlights": ["5.3 TB/s", "192 GB"],
                "duration_sec": 13.0,
            },
            {
                "scene_id": "s3",
                "role": "payoff",
                "top_title": "SISTEMA EQUILIBRADO",
                "bg_theme": "paper_charcoal_emerald_tip",
                "character_preset": "guide_cutout_character",
                "analogy_visual": "balanced_flow",
                "narration": "Comparado a arquiteturas antigas, o caminho menor reduz a espera em cargas pesadas.",
                "caption_highlights": ["caminho menor", "reduz a espera"],
                "duration_sec": 12.0,
            },
        ],
    }


class BrandSystemTests(unittest.TestCase):
    def test_channels_have_distinct_fixed_design_systems(self) -> None:
        tech = get_brand_system("Tech & Chips")
        fin = get_brand_system("Finanças Explicadas")

        self.assertEqual(tech.palette.bg_primary, "#090D16")
        self.assertEqual(tech.palette.accent_primary, "#22D3EE")
        self.assertEqual(tech.palette.accent_secondary, "#F59E0B")
        self.assertEqual(fin.palette.bg_primary, "#F7F4EC")
        self.assertEqual(fin.palette.accent_primary, "#059669")
        self.assertEqual(fin.palette.accent_secondary, "#D97706")
        self.assertGreaterEqual(tech.margins_vertical.bottom, 672)
        self.assertGreaterEqual(tech.margins_vertical.lower_rail_right, 300)
        self.assertNotEqual(tech.typography.display_font, fin.typography.display_font)


class HyperFramesComponentTests(unittest.TestCase):
    def test_all_component_types_generate_valid_hyperframes_project_files(self) -> None:
        brand = get_brand_system("Finanças Explicadas")
        script = {
            "channel": "Finanças Explicadas",
            "aspect_ratio": "16:9",
            "project_title": "Juros compostos e inflação",
            "fontes": [],
            "scenes": [
                {
                    "scene_id": "c1",
                    "role": "hook",
                    "top_title": "O PESO DOS JUROS",
                    "bg_theme": "paper",
                    "character_preset": "guide",
                    "analogy_visual": "moedas",
                    "narration": "Entenda como os juros afetam seu orçamento.",
                    "caption_highlights": ["juros afetam"],
                    "duration_sec": 5.0,
                    "component_type": "title_card",
                    "component_props": {"title": "O Peso dos Juros", "subtitle": "Impacto real", "badge": "ABERTURA"},
                    "lower_third": {"title": "Educação Financeira", "subtitle": "Série Didática", "tag": "GUIA"},
                },
                {
                    "scene_id": "c2",
                    "role": "data",
                    "top_title": "TAXA ANUAL",
                    "bg_theme": "paper",
                    "character_preset": "guide",
                    "analogy_visual": "bars",
                    "narration": "A taxa subiu para 12% ao ano.",
                    "caption_highlights": ["12% ao ano"],
                    "duration_sec": 5.0,
                    "component_type": "bar_chart",
                    "component_props": {
                        "chart_title": "Comparativo de Taxas",
                        "unit": "%",
                        "items": [{"label": "2024", "value": 9.5}, {"label": "2025", "value": 12.0, "highlight": True}],
                    },
                },
                {
                    "scene_id": "c3",
                    "role": "trend",
                    "top_title": "CURVA DE CUSTO",
                    "bg_theme": "paper",
                    "character_preset": "guide",
                    "analogy_visual": "flow",
                    "narration": "O custo cresce ao longo dos meses.",
                    "caption_highlights": ["custo cresce"],
                    "duration_sec": 5.0,
                    "component_type": "line_chart",
                    "component_props": {
                        "chart_title": "Evolução Mensal",
                        "unit": "%",
                        "points": [{"label": "M1", "value": 2}, {"label": "M6", "value": 6}, {"label": "M12", "value": 12}],
                    },
                },
                {
                    "scene_id": "c4",
                    "role": "kpi",
                    "top_title": "IMPACTO NO SALDO",
                    "bg_theme": "paper",
                    "character_preset": "guide",
                    "analogy_visual": "coins",
                    "narration": "O ganho real chegou a +4,5% no período.",
                    "caption_highlights": ["+4,5%"],
                    "duration_sec": 5.0,
                    "component_type": "kpi_card",
                    "component_props": {"label": "GANHO REAL", "value": "+4,5%", "delta": "Acima da inflação"},
                },
                {
                    "scene_id": "c5",
                    "role": "payoff",
                    "top_title": "ANTES E DEPOIS",
                    "bg_theme": "paper",
                    "character_preset": "guide",
                    "analogy_visual": "coins",
                    "narration": "Planejar reduz custos desnecessários.",
                    "caption_highlights": ["reduz custos"],
                    "duration_sec": 5.0,
                    "component_type": "comparison",
                    "component_props": {
                        "title": "Parcelado vs À Vista",
                        "left": {"title": "Sem Planejar", "points": ["Juros altos"]},
                        "right": {"title": "Com Reserva", "points": ["Desconto à vista"]},
                    },
                },
            ],
        }
        groups = build_dynamic_caption_groups(
            script["scenes"],
            boundaries_by_scene=[
                [{"offset": 0.1, "duration": 0.4, "text": "Entenda"}, {"offset": 0.6, "duration": 0.4, "text": "juros"}],
                [{"offset": 0.1, "duration": 0.4, "text": "Taxa"}],
                [{"offset": 0.1, "duration": 0.4, "text": "Custo"}],
                [{"offset": 0.1, "duration": 0.4, "text": "Ganho"}],
                [{"offset": 0.1, "duration": 0.4, "text": "Planejar"}],
            ],
            segment_durations=[5.0] * 5,
            brand=brand,
            aspect="16:9",
        )
        files = build_hyperframes_project_files(
            script=script, brand=brand, segment_durations=[5.0] * 5, caption_groups=groups,
        )

        self.assertIn("index.html", files)
        self.assertIn("hyperframes.json", files)
        self.assertIn("compositions/captions.html", files)
        self.assertIn('data-track-kind="captions"', files["index.html"])
        self.assertIn("lt-bar", files["compositions/c1.html"])
        self.assertIn("bar-grid", files["compositions/c2.html"])
        self.assertIn("strokeDashoffset", files["compositions/c3.html"])
        self.assertIn("kpi-value", files["compositions/c4.html"])
        self.assertIn("cmp-grid", files["compositions/c5.html"])
        # Ensure we animate child pills, never .clip visibility directly
        self.assertIn("#cap-grp-000-pill", files["compositions/captions.html"])

    def test_legacy_scene_infers_kpi_comparison_and_title_components(self) -> None:
        script = _sample_legacy_script()
        t0, _ = infer_scene_component(script["scenes"][0], scene_index=0, total_scenes=3, channel="Tech & Chips")
        t1, p1 = infer_scene_component(script["scenes"][1], scene_index=1, total_scenes=3, channel="Tech & Chips")
        t2, _ = infer_scene_component(script["scenes"][2], scene_index=2, total_scenes=3, channel="Tech & Chips")

        self.assertEqual(t0, "title_card")
        self.assertEqual(t1, "kpi_card")
        self.assertIn("5.3 TB/s", p1["value"])
        self.assertEqual(t2, "comparison")


class LLMRouterAndEnrichmentTests(unittest.TestCase):
    def test_hybrid_router_routes_execution_to_local_and_falls_back_on_429(self) -> None:
        class RateLimitError(RuntimeError):
            status_code = 429

        calls: list[tuple[str, str]] = []
        events: list[tuple[str, dict]] = []

        def fake_factory(base_url: str, api_key: str):
            return {"base_url": base_url, "api_key": api_key}

        with patch.dict("os.environ", {
            "OPENAI_PROVIDER": "openai",
            "OPENAI_API_KEY": "sk-test-123",
            "OPENAI_API_BASE": "https://api.example.com/v1",
            "OPENAI_MODEL": "gpt-4o-mini",
            "OLLAMA_MODEL": "qwen2.5:7b",
            "OLLAMA_EXECUTOR_MODEL": "qwen3.5:4b",
        }, clear=False):
            router = ModelRouter(
                routing_mode="hybrid",
                client_factory=fake_factory,
                event_recorder=lambda name, **kw: events.append((name, kw)),
            )

            def invoke(client, route):
                calls.append((route.tier, route.model))
                if route.tier == "external":
                    raise RateLimitError("Error 429: quota exceeded")
                return {"ok": True, "used": route.model}

            res_plan, route_plan = router.call_with_fallback(role="writer", invoke=invoke)
            res_exec, route_exec = router.call_with_fallback(role="fill_templates", invoke=invoke)

        self.assertEqual(res_plan["used"], "gpt-4o-mini" if False else "qwen2.5:7b")
        self.assertEqual(route_plan.tier, "local")
        self.assertEqual(route_exec.tier, "local")
        self.assertEqual(route_exec.model, "qwen3.5:4b")
        self.assertEqual(calls[0], ("external", "gpt-4o-mini"))
        self.assertEqual(calls[1], ("local", "qwen2.5:7b"))
        self.assertEqual(calls[2], ("local", "qwen3.5:4b"))
        self.assertEqual(events[0][0], "router_fallback")
        self.assertTrue(is_fallback_worthy_error(RateLimitError("429")))

    def test_script_enrichment_timestamps_and_shorts_adaptation_preserve_validation(self) -> None:
        wide_script = _sample_legacy_script(aspect="16:9")
        wide_script["scenes"].append({
            **wide_script["scenes"][1],
            "scene_id": "s4",
            "narration": "Em cargas de treinamento de IA, manter o fluxo reduz gargalos.",
            "caption_highlights": ["reduz gargalos"],
            "duration_sec": 9.0,
        })
        shorts = adapt_script_to_shorts(wide_script, scene_count=3)
        enriched = enrich_script_components(shorts)
        reviewed = review_scene_timestamps(enriched)

        self.assertEqual(reviewed["aspect_ratio"], "9:16")
        self.assertEqual(len(reviewed["scenes"]), 3)
        self.assertTrue(all("component_type" in s and "component_props" in s for s in reviewed["scenes"]))
        errors = runner.validate_script(reviewed, "Tech & Chips", "9:16", 3)
        # Validate no schema or component errors; word count depends on fixture length
        self.assertFalse(any("component_" in e or "chaves ausentes" in e for e in errors))

    def test_video_script_schema_accepts_components_and_blocks_nested_placeholders(self) -> None:
        valid = _sample_legacy_script()
        valid["scenes"][0]["component_type"] = "title_card"
        valid["scenes"][0]["component_props"] = {"title": "O Gargalo", "badge": "CHIP"}
        valid["scenes"][0]["transition"] = "whip"
        model = VideoScript.model_validate(valid)
        self.assertEqual(model.scenes[0].component_type, "title_card")

        invalid = json.loads(json.dumps(valid))
        invalid["scenes"][0]["component_props"] = {"title": "[TODO preencher]"}
        with self.assertRaises(ValidationError):
            VideoScript.model_validate(invalid)

    def test_media_pipeline_auto_falls_back_to_pillow_when_hyperframes_unavailable(self) -> None:
        script = _sample_legacy_script()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with patch.object(media, "_require_tools", return_value=("ffmpeg", "ffprobe")), \
                 patch.object(media, "_synthesize_scene", return_value=[]), \
                 patch.object(media, "_audio_duration", return_value=12.0), \
                 patch.object(media, "_run"), \
                 patch.object(media, "_validate_srt"), \
                 patch.object(media, "_validate_video", return_value={"duration_sec": 36.0, "resolution": "1080x1920"}), \
                 patch.object(media, "_render_with_pillow_and_ffmpeg") as pillow_mock, \
                 patch.object(media, "render_hyperframes_video", side_effect=HyperFramesUnavailableError("no node")), \
                 patch.object(media.shutil, "move"):
                # Create dummy files that shutil.move expects if needed — instead mock _validate_srt & write subtitle file
                def create_srt(*args, **kwargs):
                    args[3].write_text("1\n00:00:00,000 --> 00:00:01,000\nOi\n", encoding="utf-8-sig")

                with patch.object(media, "_write_srt", side_effect=create_srt):
                    result = media.render_media(
                        script, audio_dir=root / "a", video_dir=root / "v", base_name="fallback_test", renderer="auto",
                    )

        pillow_mock.assert_called_once()
        self.assertEqual(result["renderer_used"], "pillow")
        self.assertIn("no node", result["hyperframes_fallback_reason"])


if __name__ == "__main__":
    unittest.main()
