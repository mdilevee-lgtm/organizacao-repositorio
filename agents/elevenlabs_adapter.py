"""ElevenLabs adapter with secret-safe handling and explicit voice-upload consent.

No request/response bodies, narration text, local paths, API keys, or voice IDs are
written to logs. Billable calls are never retried automatically because a timeout
can happen after the provider has already processed a request.
"""
from __future__ import annotations

import base64
import binascii
import mimetypes
import os
from pathlib import Path
from typing import Any
from urllib.parse import quote

import requests

API_ROOT = "https://api.elevenlabs.io/v1"
DEFAULT_MODEL_ID = "eleven_multilingual_v2"
OUTPUT_FORMAT = "mp3_44100_128"
MAX_REFERENCE_BYTES = 100 * 1024 * 1024
MAX_GENERATED_AUDIO_BYTES = 50 * 1024 * 1024
_ALLOWED_AUDIO_SUFFIXES = {".aac", ".flac", ".m4a", ".mp3", ".ogg", ".wav", ".webm"}


class ElevenLabsAdapterError(RuntimeError):
    """Sanitized provider/configuration error; never includes response bodies."""

    def __init__(self, message: str, *, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


class ElevenLabsAdapter:
    """Small synchronous API client for cloned-voice TTS and explicit IVC setup."""

    def __init__(
        self,
        api_key: str,
        voice_id: str | None = None,
        *,
        model_id: str = DEFAULT_MODEL_ID,
        session: Any | None = None,
    ) -> None:
        key = str(api_key).strip()
        if not key or "\n" in key or "\r" in key:
            raise ElevenLabsAdapterError("Configure ELEVENLABS_API_KEY no .env local.")
        self._api_key = key
        self.voice_id = self._validate_voice_id(voice_id) if voice_id else None
        self.model_id = self._validate_model_id(model_id)
        self._session = session or requests.Session()

    @classmethod
    def from_environment(
        cls, *, voice_id: str | None = None, require_voice_id: bool = True,
        session: Any | None = None,
    ) -> "ElevenLabsAdapter":
        """Read credentials only from process environment; never prints values."""
        api_key = os.environ.get("ELEVENLABS_API_KEY", "")
        configured_voice_id = voice_id or os.environ.get("ELEVENLABS_VOICE_ID", "")
        if require_voice_id and not configured_voice_id.strip():
            raise ElevenLabsAdapterError("Configure ELEVENLABS_VOICE_ID no .env local antes de usar voz clonada.")
        model_id = os.environ.get("ELEVENLABS_MODEL_ID", DEFAULT_MODEL_ID).strip() or DEFAULT_MODEL_ID
        return cls(api_key, configured_voice_id or None, model_id=model_id, session=session)

    @staticmethod
    def _validate_voice_id(value: str | None) -> str:
        cleaned = str(value or "").strip()
        if not cleaned or len(cleaned) > 128 or any(char in cleaned for char in "\r\n/\\?#"):
            raise ElevenLabsAdapterError("ELEVENLABS_VOICE_ID está vazio ou tem formato inválido.")
        return cleaned

    @staticmethod
    def _validate_model_id(value: str) -> str:
        cleaned = str(value).strip()
        if not cleaned or len(cleaned) > 100 or any(char in cleaned for char in "\r\n"):
            raise ElevenLabsAdapterError("ELEVENLABS_MODEL_ID está vazio ou tem formato inválido.")
        return cleaned

    def _post(
        self,
        endpoint: str,
        *,
        json_body: dict[str, Any] | None = None,
        form_data: dict[str, str] | None = None,
        files: list[tuple[str, tuple[str, Any, str]]] | None = None,
        output_format: str | None = None,
    ) -> Any:
        headers = {"xi-api-key": self._api_key, "Accept": "application/json"}
        if json_body is not None:
            headers["Content-Type"] = "application/json"
        params = {"output_format": output_format or OUTPUT_FORMAT} if output_format else None
        try:
            response = self._session.post(
                f"{API_ROOT}{endpoint}", headers=headers, json=json_body,
                data=form_data, files=files, params=params, timeout=(10, 120),
                allow_redirects=False,
            )
        except requests.exceptions.RequestException as exc:
            # Do not propagate exception text: it can include request details or proxy URLs.
            raise ElevenLabsAdapterError(
                f"Falha de rede no ElevenLabs ({type(exc).__name__}); solicitação não repetida."
            ) from None
        except Exception as exc:
            raise ElevenLabsAdapterError(
                f"Falha inesperada no adaptador ElevenLabs ({type(exc).__name__}); solicitação não repetida."
            ) from None

        status = int(getattr(response, "status_code", 0) or 0)
        if not 200 <= status < 300:
            reasons = {
                401: "credencial recusada; confira ELEVENLABS_API_KEY",
                403: "operação não permitida para a conta/plano atual",
                404: "voz ou endpoint não encontrado; confira ELEVENLABS_VOICE_ID",
                422: "parâmetros ou arquivo de áudio rejeitados pelo provedor",
                429: "limite do provedor atingido; a solicitação não foi repetida",
            }
            reason = reasons.get(status, "resposta não aceita; a solicitação não foi repetida")
            raise ElevenLabsAdapterError(f"ElevenLabs HTTP {status}: {reason}.", status_code=status)
        return response

    def synthesize_with_timestamps(self, text: str) -> tuple[bytes, dict[str, Any]]:
        """Return MP3 bytes and provider character alignment for one scene."""
        if self.voice_id is None:
            raise ElevenLabsAdapterError("Configure ELEVENLABS_VOICE_ID para sintetizar a voz clonada.")
        narration = str(text).strip()
        if not narration:
            raise ElevenLabsAdapterError("A narração enviada ao ElevenLabs está vazia.")
        response = self._post(
            f"/text-to-speech/{quote(self.voice_id, safe='')}/with-timestamps",
            json_body={"text": narration, "model_id": self.model_id},
            output_format=OUTPUT_FORMAT,
        )
        try:
            payload = response.json()
        except (ValueError, TypeError):
            raise ElevenLabsAdapterError("ElevenLabs retornou resposta de áudio/timestamps inválida.") from None
        if not isinstance(payload, dict):
            raise ElevenLabsAdapterError("ElevenLabs retornou resposta de áudio/timestamps inválida.")
        encoded_audio = payload.get("audio_base64")
        if not isinstance(encoded_audio, str) or not encoded_audio:
            raise ElevenLabsAdapterError("ElevenLabs não retornou áudio para a narração.")
        try:
            audio = base64.b64decode(encoded_audio, validate=True)
        except (binascii.Error, ValueError):
            raise ElevenLabsAdapterError("ElevenLabs retornou áudio codificado inválido.") from None
        if not audio or len(audio) > MAX_GENERATED_AUDIO_BYTES:
            raise ElevenLabsAdapterError("Tamanho do áudio retornado pelo ElevenLabs fora do limite permitido.")
        alignment = payload.get("alignment")
        if not isinstance(alignment, dict):
            alignment = payload.get("normalized_alignment")
        return audio, alignment if isinstance(alignment, dict) else {}

    def create_instant_voice_clone(
        self,
        reference_audio: Path,
        name: str,
        *,
        confirm_own_voice: bool,
        confirm_cloud_upload: bool,
    ) -> dict[str, Any]:
        """Upload one reference sample only when both explicit confirmations are true."""
        if confirm_own_voice is not True or confirm_cloud_upload is not True:
            raise ElevenLabsAdapterError(
                "O cadastro exige confirmação de que a voz é sua/autorizada e de que aceita enviar a amostra ao ElevenLabs."
            )
        clean_name = str(name).strip()
        if not clean_name or len(clean_name) > 80 or any(char in clean_name for char in "\r\n"):
            raise ElevenLabsAdapterError("Informe um nome de voz com até 80 caracteres.")
        try:
            path = Path(reference_audio).expanduser().resolve(strict=True)
            size = path.stat().st_size
        except (OSError, RuntimeError, ValueError):
            raise ElevenLabsAdapterError("Arquivo de referência ausente ou inacessível.") from None
        if not path.is_file() or path.suffix.casefold() not in _ALLOWED_AUDIO_SUFFIXES:
            raise ElevenLabsAdapterError("O arquivo de referência precisa ser áudio em formato aceito.")
        if size <= 0 or size > MAX_REFERENCE_BYTES:
            raise ElevenLabsAdapterError("A amostra de voz está vazia ou excede o limite local de 100 MiB.")
        content_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        try:
            with path.open("rb") as audio_file:
                response = self._post(
                    "/voices/add",
                    form_data={"name": clean_name},
                    files=[("files", (path.name, audio_file, content_type))],
                )
        except OSError:
            raise ElevenLabsAdapterError("Não foi possível ler a amostra de voz local.") from None
        try:
            payload = response.json()
        except (ValueError, TypeError):
            raise ElevenLabsAdapterError("ElevenLabs retornou resposta inválida ao cadastrar a voz.") from None
        if not isinstance(payload, dict) or not isinstance(payload.get("voice_id"), str):
            raise ElevenLabsAdapterError("ElevenLabs não retornou um identificador de voz válido.")
        return {
            "voice_id": self._validate_voice_id(payload["voice_id"]),
            "requires_verification": bool(payload.get("requires_verification", False)),
        }
