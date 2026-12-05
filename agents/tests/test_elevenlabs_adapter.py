from __future__ import annotations

import base64
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import requests

from agents.elevenlabs_adapter import ElevenLabsAdapter, ElevenLabsAdapterError


SECRET = "test-secret-never-log"
VOICE_ID = "voice-id-fixture"


class FakeResponse:
    def __init__(self, status_code: int = 200, payload: dict | None = None):
        self.status_code = status_code
        self._payload = payload or {}

    def json(self) -> dict:
        return self._payload


class FakeSession:
    def __init__(self, response: FakeResponse | None = None, error: Exception | None = None):
        self.response = response or FakeResponse()
        self.error = error
        self.calls: list[tuple[str, dict]] = []

    def post(self, url: str, **kwargs):
        self.calls.append((url, kwargs))
        if self.error:
            raise self.error
        return self.response


class ElevenLabsAdapterTests(unittest.TestCase):
    def test_environment_configuration_requires_voice_id_only_for_synthesis(self) -> None:
        with patch.dict("os.environ", {"ELEVENLABS_API_KEY": SECRET}, clear=True):
            with self.assertRaisesRegex(ElevenLabsAdapterError, "ELEVENLABS_VOICE_ID"):
                ElevenLabsAdapter.from_environment()
            adapter = ElevenLabsAdapter.from_environment(require_voice_id=False)

        self.assertIsNone(adapter.voice_id)
        self.assertNotIn(SECRET, repr(adapter))

    def test_tts_returns_audio_and_character_alignment_without_leaking_api_key(self) -> None:
        payload = {
            "audio_base64": base64.b64encode(b"ID3-fixture-mp3").decode("ascii"),
            "alignment": {
                "characters": ["O", "i", " ", "á", "!"],
                "character_start_times_seconds": [0.0, 0.1, 0.2, 0.3, 0.4],
                "character_end_times_seconds": [0.1, 0.2, 0.3, 0.4, 0.5],
            },
        }
        session = FakeSession(FakeResponse(payload=payload))
        adapter = ElevenLabsAdapter(SECRET, VOICE_ID, session=session)

        audio, alignment = adapter.synthesize_with_timestamps("Oi, áudio de teste.")

        self.assertEqual(audio, b"ID3-fixture-mp3")
        self.assertEqual(alignment, payload["alignment"])
        url, request = session.calls[0]
        self.assertIn("/text-to-speech/voice-id-fixture/with-timestamps", url)
        self.assertEqual(request["headers"]["xi-api-key"], SECRET)
        self.assertNotIn(SECRET, url)
        self.assertEqual(request["allow_redirects"], False)
        self.assertEqual(request["timeout"], (10, 120))
        self.assertEqual(request["json"]["model_id"], "eleven_multilingual_v2")

    def test_provider_errors_are_sanitized_and_not_retried(self) -> None:
        response = FakeResponse(status_code=429, payload={"detail": SECRET})
        session = FakeSession(response)
        adapter = ElevenLabsAdapter(SECRET, VOICE_ID, session=session)

        with self.assertRaises(ElevenLabsAdapterError) as raised:
            adapter.synthesize_with_timestamps("fala de teste")

        self.assertEqual(raised.exception.status_code, 429)
        self.assertNotIn(SECRET, str(raised.exception))
        self.assertEqual(len(session.calls), 1)

    def test_network_timeout_is_sanitized_and_not_retried(self) -> None:
        session = FakeSession(error=requests.Timeout(f"timeout leaked {SECRET}"))
        adapter = ElevenLabsAdapter(SECRET, VOICE_ID, session=session)

        with self.assertRaises(ElevenLabsAdapterError) as raised:
            adapter.synthesize_with_timestamps("fala de teste")

        self.assertNotIn(SECRET, str(raised.exception))
        self.assertEqual(len(session.calls), 1)

    def test_voice_upload_is_blocked_without_both_explicit_confirmations(self) -> None:
        session = FakeSession()
        adapter = ElevenLabsAdapter(SECRET, session=session)
        with tempfile.TemporaryDirectory() as temp:
            sample = Path(temp) / "sample.wav"
            sample.write_bytes(b"RIFFfixture")
            with self.assertRaisesRegex(ElevenLabsAdapterError, "confirmação"):
                adapter.create_instant_voice_clone(
                    sample, "Minha voz", confirm_own_voice=True, confirm_cloud_upload=False,
                )
        self.assertEqual(session.calls, [])

    def test_voice_upload_uses_multipart_and_returns_id_without_logging_secret(self) -> None:
        session = FakeSession(FakeResponse(payload={"voice_id": VOICE_ID, "requires_verification": False}))
        adapter = ElevenLabsAdapter(SECRET, session=session)
        with tempfile.TemporaryDirectory() as temp:
            sample = Path(temp) / "reference.wav"
            sample.write_bytes(b"RIFFfixture")
            result = adapter.create_instant_voice_clone(
                sample, "Voz própria", confirm_own_voice=True, confirm_cloud_upload=True,
            )

        self.assertEqual(result, {"voice_id": VOICE_ID, "requires_verification": False})
        url, request = session.calls[0]
        self.assertTrue(url.endswith("/voices/add"))
        self.assertEqual(request["headers"]["xi-api-key"], SECRET)
        self.assertEqual(request["data"], {"name": "Voz própria"})
        self.assertIn("files", request)
        self.assertNotIn(SECRET, repr(result))


if __name__ == "__main__":
    unittest.main()
