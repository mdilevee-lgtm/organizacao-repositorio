from __future__ import annotations

import math
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from agents import media_pipeline as media


class MediaTimingTests(unittest.TestCase):
    def test_elevenlabs_character_alignment_is_collapsed_to_word_boundaries(self) -> None:
        alignment = {
            "characters": ["Olá", " ", "mundo", "!"],
            "character_start_times_seconds": [0.0, 0.4, 0.5, 0.9],
            "character_end_times_seconds": [0.4, 0.5, 0.9, 1.0],
        }

        boundaries = media._character_alignment_to_boundaries(alignment)

        self.assertEqual([item["text"] for item in boundaries], ["Olá", "mundo!"])
        self.assertEqual(boundaries[0], {"offset": 0.0, "duration": 0.4, "text": "Olá"})
        self.assertEqual(boundaries[1], {"offset": 0.5, "duration": 0.5, "text": "mundo!"})

    def test_approximate_word_boundaries_cover_the_audio_duration(self) -> None:
        boundaries = media._approximate_boundaries("Memória rápida para IA", 4.0)

        self.assertEqual([item["text"] for item in boundaries], ["Memória", "rápida", "para", "IA"])
        self.assertAlmostEqual(boundaries[0]["offset"], 0.0)
        self.assertAlmostEqual(
            boundaries[-1]["offset"] + boundaries[-1]["duration"], 4.0,
        )

    def test_recording_alignment_uses_matching_words_and_clamps_to_duration(self) -> None:
        scenes = [{"narration": "HBM aproxima os dados do chip."}]
        recognized = [
            {"offset": -0.2, "duration": 0.4, "text": "HBM"},
            {"offset": 0.8, "duration": 0.4, "text": "aproxima"},
            {"offset": 1.6, "duration": 0.4, "text": "os"},
            {"offset": 2.4, "duration": 0.4, "text": "dados"},
            {"offset": 3.2, "duration": 0.3, "text": "do"},
            {"offset": 3.8, "duration": 0.8, "text": "chip."},
        ]

        aligned, ratio = media._align_recording_to_script(scenes, recognized, 4.0)

        self.assertEqual(ratio, 1.0)
        self.assertEqual([item["text"] for item in aligned], ["HBM", "aproxima", "os", "dados", "do", "chip."])
        self.assertTrue(all(item["offset"] >= 0 for item in aligned))
        self.assertLessEqual(aligned[-1]["offset"] + aligned[-1]["duration"], 4.0)

    def test_low_transcript_match_keeps_recognized_boundaries(self) -> None:
        scenes = [{"narration": "Memória HBM aproxima os dados do chip."}]
        recognized = [{"offset": 0.4, "duration": 0.5, "text": "texto diferente"}]

        aligned, ratio = media._align_recording_to_script(scenes, recognized, 2.0)

        self.assertEqual(aligned, recognized)
        self.assertLess(ratio, 0.25)

    def test_scene_durations_are_proportional_to_spoken_words(self) -> None:
        scenes = [
            {"narration": "um dois"},
            {"narration": "um dois três quatro"},
        ]

        durations = media._allocate_scene_durations(scenes, 12.0)

        self.assertEqual(durations, [4.0, 8.0])
        self.assertAlmostEqual(sum(durations), 12.0)

    def test_invalid_scene_duration_inputs_are_rejected(self) -> None:
        for scenes, duration in (([], 2.0), ([{"narration": "fala"}], 0.0),
                                  ([{"narration": "fala"}], math.nan)):
            with self.subTest(scenes=scenes, duration=duration):
                with self.assertRaisesRegex(RuntimeError, "repartir a duração"):
                    media._allocate_scene_durations(scenes, duration)


class SubtitleTests(unittest.TestCase):
    def test_scene_srt_applies_scene_offsets_and_passes_validation(self) -> None:
        scenes = [{"narration": "Bom dia."}, {"narration": "Até logo."}]
        boundaries = [
            [
                {"offset": 0.0, "duration": 0.35, "text": "Bom"},
                {"offset": 0.4, "duration": 0.5, "text": "dia."},
            ],
            [
                {"offset": 0.1, "duration": 0.35, "text": "Até"},
                {"offset": 0.6, "duration": 0.4, "text": "logo."},
            ],
        ]
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "captions.srt"
            media._write_srt(scenes, boundaries, [1.2, 1.2], path, "9:16")

            text = path.read_text(encoding="utf-8-sig")
            media._validate_srt(path, 2.4)

        self.assertIn("00:00:00,000 -->", text)
        self.assertIn("00:00:01,300 -->", text)
        self.assertIn("Bom dia.", text)
        self.assertIn("Até logo.", text)

    def test_srt_from_recorded_boundaries_clips_to_audio_and_validates(self) -> None:
        boundaries = [
            {"offset": -0.5, "duration": 0.4, "text": "Início"},
            {"offset": 2.8, "duration": 1.0, "text": "fim."},
        ]
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "recorded.srt"
            media._write_srt_from_boundaries(boundaries, path, "9:16", 3.0)
            media._validate_srt(path, 3.0)
            text = path.read_text(encoding="utf-8-sig")

        self.assertIn("Início", text)
        self.assertIn("fim.", text)
        self.assertIn("00:00:03,000", text)

    def test_empty_word_boundaries_and_mismatched_scene_arrays_are_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "empty.srt"
            with self.assertRaisesRegex(RuntimeError, "cues de legenda"):
                media._write_srt([], [], [], path, "9:16")
            with self.assertRaisesRegex(RuntimeError, "mesmo tamanho"):
                media._write_srt([{"narration": "fala"}], [], [], path, "9:16")
            with self.assertRaisesRegex(RuntimeError, "cues sincronizados"):
                media._write_srt_from_boundaries([], path, "9:16", 2.0)

    def test_srt_validation_rejects_overlap_and_cues_past_audio_end(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "invalid.srt"
            path.write_text(
                "1\n00:00:00,000 --> 00:00:01,000\nprimeiro\n\n"
                "2\n00:00:00,900 --> 00:00:01,500\nsegundo\n",
                encoding="utf-8-sig",
            )
            with self.assertRaisesRegex(RuntimeError, "fora de ordem"):
                media._validate_srt(path, 2.0)

            path.write_text(
                "1\n00:00:00,000 --> 00:00:03,000\nfora do áudio\n",
                encoding="utf-8-sig",
            )
            with self.assertRaisesRegex(RuntimeError, "ultrapassa a duração"):
                media._validate_srt(path, 2.0)

    def test_srt_timestamp_rejects_out_of_range_minute_and_second(self) -> None:
        for stamp in ("00:60:00,000", "00:00:60,000", "bad"):
            with self.subTest(stamp=stamp):
                with self.assertRaisesRegex(RuntimeError, "Timestamp SRT inválido"):
                    media._srt_seconds(stamp)

    def test_renderer_rejects_invalid_script_before_touching_media_tools(self) -> None:
        with patch.object(media, "_require_tools", return_value=("ffmpeg", "ffprobe")):
            with self.assertRaisesRegex(ValueError, "roteiro não contém cenas renderizáveis"):
                media.render_media(
                    {}, audio_dir=Path("unused-audio"), video_dir=Path("unused-video"),
                    base_name="invalid",
                )


if __name__ == "__main__":
    unittest.main()
