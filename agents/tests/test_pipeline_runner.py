from __future__ import annotations

import sys
import unittest
from contextlib import redirect_stderr
from io import StringIO
from unittest.mock import patch

from agents import pipeline_runner as runner


def valid_script() -> dict:
    return {
        "channel": "Tech & Chips",
        "aspect_ratio": "16:9",
        "project_title": "Como os dados chegam ao processador",
        "scenes": [
            {
                "scene_id": "scene_01",
                "role": "hook",
                "top_title": "O CAMINHO DOS DADOS",
                "bg_theme": "paper_dark_amber_alert",
                "character_preset": "blocker_cutout_character",
                "analogy_visual": "data_flow_to_processor",
                "narration": "HBM aproxima os dados do processador.",
                "caption_highlights": ["aproxima os dados"],
                "duration_sec": 7.0,
            },
            {
                "scene_id": "scene_02",
                "role": "payoff",
                "top_title": "MENOS ESPERA",
                "bg_theme": "paper_slate_cyan_flow",
                "character_preset": "inspector_cutout_character",
                "analogy_visual": "shorter_data_path",
                "narration": "O caminho curto reduz a espera do chip.",
                "caption_highlights": ["reduz a espera"],
                "duration_sec": 7.0,
            },
        ],
    }


class ScriptValidationTests(unittest.TestCase):
    def test_valid_script_passes_local_validation(self) -> None:
        errors = runner.validate_script(valid_script(), "Tech & Chips", "16:9", 2)
        self.assertEqual(errors, [])

    def test_duplicate_scene_id_bad_duration_and_unmatched_highlight_are_reported(self) -> None:
        script = valid_script()
        script["scenes"][1]["scene_id"] = "scene_01"
        script["scenes"][1]["duration_sec"] = 0.1
        script["scenes"][1]["caption_highlights"] = ["informação ausente"]

        errors = runner.validate_script(script, "Tech & Chips", "16:9", 2)

        self.assertTrue(any("ID de cena repetido" in error for error in errors))
        self.assertTrue(any("duration_sec" in error for error in errors))
        self.assertTrue(any("destaque não encontrado" in error for error in errors))

    def test_placeholder_and_mid_video_call_to_action_are_blocked(self) -> None:
        script = valid_script()
        script["scenes"][0]["narration"] = "N/D. Inscreva-se agora para acompanhar os dados."
        script["scenes"][0]["caption_highlights"] = ["Inscreva-se agora"]

        errors = runner.validate_script(script, "Tech & Chips", "16:9", 2)

        self.assertTrue(any("placeholder proibido" in error for error in errors))
        self.assertTrue(any("chamada promocional" in error for error in errors))

    def test_verified_hbm_wording_and_highlights_are_normalized(self) -> None:
        script = valid_script()
        script["scenes"][0]["narration"] = (
            "Trench Single Via Stacks foram desenvolvidas pela Micron, segundo a frase incorreta."
        )
        script["scenes"][0]["caption_highlights"] = ["palavra que não foi falada"]

        corrections = runner.normalize_verified_hbm_phrases(script)
        alignments = runner.align_highlights_to_narration(script)

        self.assertEqual(corrections, 2)
        self.assertIn("through-silicon vias", script["scenes"][0]["narration"])
        self.assertIn("descrita pela Micron", script["scenes"][0]["narration"])
        self.assertEqual(alignments, 1)
        normalized_narration = runner._spoken_words(script["scenes"][0]["narration"])
        normalized_highlight = runner._spoken_words(script["scenes"][0]["caption_highlights"][0])
        self.assertTrue(any(
            normalized_narration[index:index + len(normalized_highlight)] == normalized_highlight
            for index in range(len(normalized_narration) - len(normalized_highlight) + 1)
        ))

    def test_lock_script_sources_replaces_model_citations_with_safe_exact_pairs(self) -> None:
        research = {
            "research_sources": [
                {"title": "Fonte A", "url": "https://a.example/article"},
                {"title": "Duplicata", "url": "https://a.example/article"},
                {"title": "Fonte B", "url": "https://b.example/report"},
                {"title": "URL privada", "url": "file:///private"},
            ],
        }
        script = valid_script()
        script["fontes"] = [{"titulo": "inventada", "url": "https://fake.example"}]

        result = runner.lock_script_sources(script, research)

        self.assertTrue(result["model_sources_replaced"])
        self.assertEqual(result["source_count"], 2)
        self.assertEqual(script["fontes"], [
            {"titulo": "Fonte A", "url": "https://a.example/article"},
            {"titulo": "Fonte B", "url": "https://b.example/report"},
        ])

    def test_source_lock_rejects_fewer_than_two_verified_sources(self) -> None:
        with self.assertRaisesRegex(RuntimeError, "duas fontes verificadas"):
            runner.lock_script_sources(valid_script(), {"research_sources": []})


class RunnerDiagnosticsTests(unittest.TestCase):
    def test_rss_timeout_is_reported_without_network_or_query_leak(self) -> None:
        class OfflineRequests:
            @staticmethod
            def get(*_args, **_kwargs):
                raise TimeoutError("offline fixture")

        tools = runner.ResearchTools()
        with patch.object(runner.ResearchTools, "_get_requests", return_value=OfflineRequests()):
            result = tools.search("tema interno de teste")

        summary = tools.diagnostic_summary()
        self.assertIn("tempo esgotado", result["error"])
        self.assertIn("RSS indisponível", summary["failure_summary"])
        self.assertEqual(summary["rss_results"], 0)
        self.assertNotIn("tema interno de teste", str(summary))

    def test_safe_error_text_redacts_credentials_and_url(self) -> None:
        secret = "unit-test-api-key-never-print"
        with patch.dict(runner.os.environ, {"OPENAI_API_KEY": secret}):
            message = runner._safe_error_text(RuntimeError(f"{secret} https://private.example/token"))

        self.assertNotIn(secret, message)
        self.assertNotIn("private.example", message)
        self.assertIn("[REDACTED]", message)
        self.assertIn("[URL REDACTED]", message)

    def test_no_choices_for_budget_error_is_not_retryable(self) -> None:
        with self.assertRaises(runner.UnusableModelResponse) as raised:
            runner._response_message({"error": {"code": "single_call_budget_exceeded"}}, "fake-model")

        self.assertFalse(raised.exception.retryable)

    def test_http_429_is_not_retried(self) -> None:
        class RateLimitError(RuntimeError):
            status_code = 429

        class FakeCompletions:
            def __init__(self) -> None:
                self.calls = 0

            def create(self, **_kwargs):
                self.calls += 1
                raise RateLimitError("HTTP 429: fixture")

        completions = FakeCompletions()
        client = type("FakeClient", (), {
            "chat": type("Chat", (), {"completions": completions})(),
        })()
        with patch.object(runner, "_record_model_event"), patch.object(runner.time, "sleep") as sleep:
            with self.assertRaisesRegex(RuntimeError, "429"):
                runner._create_with_choice_retry(client, "fake-model", {"max_tokens": 100})

        self.assertEqual(completions.calls, 1)
        sleep.assert_not_called()

    def test_transient_model_failure_retries_with_fake_client(self) -> None:
        class FakeCompletions:
            def __init__(self) -> None:
                self.calls = 0

            def create(self, **_kwargs):
                self.calls += 1
                if self.calls == 1:
                    raise TimeoutError("simulated timeout")
                message = type("Message", (), {"content": "{}", "tool_calls": None, "refusal": None})()
                choice = type("Choice", (), {"message": message})()
                return type("Response", (), {"choices": [choice]})()

        completions = FakeCompletions()
        client = type("FakeClient", (), {
            "chat": type("Chat", (), {"completions": completions})(),
        })()
        with patch.object(runner, "_record_model_event"), patch.object(runner.time, "sleep") as sleep:
            message = runner._create_with_choice_retry(client, "fake-model", {"max_tokens": 100})

        self.assertEqual(message.content, "{}")
        self.assertEqual(completions.calls, 2)
        sleep.assert_called_once()


class VoiceModeCliTests(unittest.TestCase):
    def test_cloned_mode_requires_local_elevenlabs_configuration_before_pipeline(self) -> None:
        argv = [
            "pipeline_runner.py", "--channel", "Tech & Chips", "--modo-voz", "clonado",
            "--dry-run",
        ]
        stderr = StringIO()
        with patch.dict(
            runner.os.environ, {"ELEVENLABS_VOICE_ID": "test-voice-id"}, clear=True,
        ), patch.object(sys, "argv", argv):
            with redirect_stderr(stderr), self.assertRaises(SystemExit) as raised:
                runner.main()

        self.assertEqual(raised.exception.code, 2)
        self.assertIn("ELEVENLABS_API_KEY", stderr.getvalue())

    def test_cloned_mode_requires_voice_id_before_pipeline(self) -> None:
        argv = ["pipeline_runner.py", "--channel", "Tech & Chips", "--modo-voz", "clonado"]
        stderr = StringIO()
        with patch.dict(
            runner.os.environ, {"ELEVENLABS_API_KEY": "fixture-api-key"}, clear=True,
        ), patch.object(sys, "argv", argv):
            with redirect_stderr(stderr), self.assertRaises(SystemExit) as raised:
                runner.main()

        self.assertEqual(raised.exception.code, 2)
        self.assertIn("ELEVENLABS_VOICE_ID", stderr.getvalue())

    def test_clone_setup_without_dual_confirmation_stops_before_api_client(self) -> None:
        argv = [
            "pipeline_runner.py", "--create-elevenlabs-clone", "sample.wav",
            "--elevenlabs-clone-name", "Minha voz",
        ]
        stderr = StringIO()
        with patch.object(sys, "argv", argv), patch.object(
            runner.ElevenLabsAdapter, "from_environment",
        ) as from_environment:
            with redirect_stderr(stderr), self.assertRaises(SystemExit) as raised:
                runner.main()

        self.assertEqual(raised.exception.code, 2)
        self.assertIn("--confirm-own-voice", stderr.getvalue())
        from_environment.assert_not_called()


if __name__ == "__main__":
    unittest.main()
