from __future__ import annotations

import asyncio
import json
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any
from urllib.parse import quote

import httpx

from mongo_table_connecters.audio_profiles import decrypt_audio_api_key

MAX_AUDIO_INPUT_BYTES = 25 * 1024 * 1024
MAX_SPEECH_TEXT_CHARACTERS = 20_000
MAX_AUDIO_OUTPUT_BYTES = 25 * 1024 * 1024
SUPPORTED_AUDIO_TYPES = {
    "audio/mpeg": {".mp3"},
    "audio/mp3": {".mp3"},
    "audio/mp4": {".m4a", ".mp4"},
    "video/mp4": {".mp4"},
    "audio/ogg": {".ogg", ".oga"},
    "application/ogg": {".ogg", ".oga"},
    "audio/wav": {".wav"},
    "audio/x-wav": {".wav"},
    "audio/vnd.wave": {".wav"},
    "audio/webm": {".webm"},
    "audio/x-m4a": {".m4a"},
    "application/octet-stream": {".mp3", ".m4a", ".mp4", ".ogg", ".oga", ".wav", ".webm"},
}

CANONICAL_AUDIO_TYPES = {
    ".mp3": "audio/mpeg",
    ".m4a": "audio/mp4",
    ".mp4": "audio/mp4",
    ".ogg": "audio/ogg",
    ".oga": "audio/ogg",
    ".wav": "audio/wav",
    ".webm": "audio/webm",
}


class AudioServiceError(ValueError):
    def __init__(
        self,
        message: str,
        *,
        error_code: str = "audio_error",
        measured_seconds: float = 0,
        duration_source: str = "unknown",
        input_bytes: int = 0,
        latency_ms: int = 0,
    ) -> None:
        super().__init__(message)
        self.error_code = error_code
        self.measured_seconds = max(0.0, float(measured_seconds or 0))
        self.duration_source = duration_source
        self.input_bytes = max(0, int(input_bytes or 0))
        self.latency_ms = max(0, int(latency_ms or 0))


def _probe_audio_duration(content: bytes, extension: str) -> tuple[float, str]:
    """Measure untrusted media with a bounded local ffprobe process."""
    executable = shutil.which("ffprobe")
    if not executable:
        return 0.0, "unknown"
    path = ""
    try:
        with tempfile.NamedTemporaryFile(suffix=extension, delete=False) as handle:
            handle.write(content)
            path = handle.name
        completed = subprocess.run(
            [
                executable,
                "-v",
                "error",
                "-show_entries",
                "format=duration",
                "-of",
                "json",
                path,
            ],
            capture_output=True,
            check=False,
            timeout=10,
        )
        if completed.returncode != 0 or len(completed.stdout) > 64_000:
            return 0.0, "unknown"
        payload = json.loads(completed.stdout.decode("utf-8", errors="replace"))
        duration = float((payload.get("format") or {}).get("duration") or 0)
        return (round(duration, 3), "ffprobe") if duration > 0 else (0.0, "unknown")
    except (OSError, ValueError, subprocess.SubprocessError, json.JSONDecodeError):
        return 0.0, "unknown"
    finally:
        if path:
            try:
                Path(path).unlink(missing_ok=True)
            except OSError:
                pass


def _audio_signature(content: bytes, extension: str) -> bool:
    if extension == ".wav":
        return len(content) >= 12 and content[:4] == b"RIFF" and content[8:12] == b"WAVE"
    if extension == ".mp3":
        return content.startswith(b"ID3") or (len(content) > 1 and content[0] == 0xFF and content[1] & 0xE0 == 0xE0)
    if extension in {".ogg", ".oga"}:
        return content.startswith(b"OggS")
    if extension == ".webm":
        return content.startswith(b"\x1aE\xdf\xa3")
    if extension in {".m4a", ".mp4"}:
        return len(content) >= 12 and content[4:8] == b"ftyp"
    return False


def validate_audio_input(filename: object, content_type: object, content: bytes) -> tuple[str, str]:
    safe_name = Path(str(filename or "")).name
    extension = Path(safe_name).suffix.lower()
    normalized_type = str(content_type or "").split(";", 1)[0].strip().lower()
    if normalized_type not in SUPPORTED_AUDIO_TYPES or extension not in SUPPORTED_AUDIO_TYPES[normalized_type]:
        raise AudioServiceError("Supported audio formats are MP3, M4A/MP4, OGG, WAV, and WebM")
    if not content or len(content) > MAX_AUDIO_INPUT_BYTES:
        raise AudioServiceError("Audio input must contain 1 byte to 25 MB")
    if not _audio_signature(content, extension):
        raise AudioServiceError("Audio content does not match its filename and content type")
    # Browsers and operating systems report several MIME aliases for the same
    # audio container. The signature check above is authoritative; send a
    # stable canonical MIME type to the transcription provider.
    return safe_name, CANONICAL_AUDIO_TYPES[extension]


def _headers(profile: dict[str, Any]) -> dict[str, str]:
    api_key = decrypt_audio_api_key(profile)
    auth_type = str(profile.get("auth_type") or ("bearer" if api_key else "none"))
    if auth_type == "none" or not api_key:
        return {}
    if auth_type == "api_key_header":
        return {str(profile.get("api_key_header") or "X-API-Key"): api_key}
    if auth_type == "client_credentials_headers":
        return {
            str(profile.get("client_id_header") or "client_id"): str(profile.get("credential_id") or ""),
            str(profile.get("client_secret_header") or "client_secret"): api_key,
        }
    return {"Authorization": f"Bearer {api_key}"}


def _url(profile: dict[str, Any], path_field: str, model: str) -> str:
    if profile.get("api_style") == "azure_deployment":
        operation = "transcriptions" if path_field == "transcription_path" else "speech"
        deployment = quote(model, safe="")
        return (
            f"{str(profile['base_url']).rstrip('/')}"
            f"/openai/deployments/{deployment}/audio/{operation}"
        )
    return f"{str(profile['base_url']).rstrip('/')}{str(profile[path_field])}"


def _query_params(profile: dict[str, Any]) -> dict[str, str] | None:
    if profile.get("api_style") == "azure_deployment":
        return {"api-version": str(profile.get("azure_api_version") or "")}
    return None


async def transcribe_audio(
    profile: dict[str, Any],
    *,
    filename: str,
    content_type: str,
    content: bytes,
    language: str = "",
    client: httpx.AsyncClient | None = None,
) -> dict[str, Any]:
    if profile.get("enabled") is False or profile.get("supports_input") is False:
        raise AudioServiceError("The selected audio profile does not allow transcription")
    safe_name, normalized_type = validate_audio_input(filename, content_type, content)
    extension = Path(safe_name).suffix.lower()
    measured_seconds, duration_source = await asyncio.to_thread(
        _probe_audio_duration, content, extension
    )
    maximum_seconds = max(10, int(profile.get("max_transcription_seconds") or 600))
    if measured_seconds > maximum_seconds:
        raise AudioServiceError(
            f"Audio duration must not exceed {maximum_seconds} seconds",
            error_code="duration_limit_exceeded",
            measured_seconds=measured_seconds,
            duration_source=duration_source,
            input_bytes=len(content),
        )
    data = {"model": str(profile.get("transcription_model") or "")}
    if language.strip():
        data["language"] = language.strip()[:20]
    owned_client = client is None
    timeout_seconds = max(10, int(profile.get("transcription_timeout_seconds") or 120))
    session = client or httpx.AsyncClient(timeout=httpx.Timeout(timeout_seconds))
    started = time.perf_counter()
    try:
        response = await session.post(
            _url(profile, "transcription_path", str(profile.get("transcription_model") or "")),
            headers=_headers(profile),
            params=_query_params(profile),
            data=data,
            files={"file": (safe_name, content, normalized_type)},
        )
        if response.status_code >= 400:
            raise AudioServiceError(
                f"Audio transcription provider returned HTTP {response.status_code}",
                error_code="provider_http_error",
            )
        payload = response.json()
        if not isinstance(payload, dict):
            raise AudioServiceError("Audio transcription provider returned an invalid response")
        text = str(payload.get("text") or "").strip()
        if not text:
            raise AudioServiceError("Audio transcription provider returned no text")
        usage = payload.get("usage") if isinstance(payload.get("usage"), dict) else {}
        provider_seconds = max(
            0, float(usage.get("seconds") or payload.get("duration") or 0)
        )
        billed_seconds = provider_seconds or measured_seconds
        return {
            "text": text,
            "model": str(payload.get("model") or profile.get("transcription_model") or ""),
            "audio_seconds": measured_seconds or provider_seconds,
            "measured_seconds": measured_seconds,
            "provider_reported_seconds": provider_seconds,
            "billed_seconds": billed_seconds,
            "duration_source": duration_source if measured_seconds else (
                "provider" if provider_seconds else "unknown"
            ),
            "billing_duration_source": (
                "provider" if provider_seconds else "measured_fallback" if measured_seconds else "unknown"
            ),
            "latency_ms": round((time.perf_counter() - started) * 1000),
            "input_bytes": len(content),
        }
    except (httpx.HTTPError, ValueError) as error:
        if isinstance(error, AudioServiceError):
            error.measured_seconds = error.measured_seconds or measured_seconds
            error.duration_source = (
                error.duration_source
                if error.duration_source != "unknown"
                else duration_source
            )
            error.input_bytes = error.input_bytes or len(content)
            error.latency_ms = error.latency_ms or round(
                (time.perf_counter() - started) * 1000
            )
            raise
        error_code = (
            "provider_timeout" if isinstance(error, httpx.TimeoutException)
            else "provider_unavailable"
        )
        raise AudioServiceError(
            "Audio transcription provider is unavailable",
            error_code=error_code,
            measured_seconds=measured_seconds,
            duration_source=duration_source,
            input_bytes=len(content),
            latency_ms=round((time.perf_counter() - started) * 1000),
        ) from error
    finally:
        if owned_client:
            await session.aclose()


async def synthesize_speech(
    profile: dict[str, Any],
    *,
    text: str,
    voice: str = "",
    response_format: str = "mp3",
    client: httpx.AsyncClient | None = None,
) -> dict[str, Any]:
    normalized_text = text.strip()
    if profile.get("enabled") is False or profile.get("supports_output") is False:
        raise AudioServiceError("The selected audio profile does not allow speech output")
    if not normalized_text or len(normalized_text) > MAX_SPEECH_TEXT_CHARACTERS:
        raise AudioServiceError("Speech text must contain 1 to 20,000 characters")
    if response_format not in {"mp3", "wav", "opus", "aac", "flac"}:
        raise AudioServiceError("Unsupported speech response format")
    request_body = {
        "model": str(profile.get("speech_model") or ""),
        "input": normalized_text,
        "voice": (voice or str(profile.get("voice") or "alloy"))[:100],
        "response_format": response_format,
    }
    owned_client = client is None
    session = client or httpx.AsyncClient(timeout=httpx.Timeout(120))
    started = time.perf_counter()
    try:
        response = await session.post(
            _url(profile, "speech_path", str(profile.get("speech_model") or "")),
            headers={**_headers(profile), "Content-Type": "application/json"},
            params=_query_params(profile),
            json=request_body,
        )
        if response.status_code >= 400:
            raise AudioServiceError(
                f"Speech provider returned HTTP {response.status_code}",
                error_code="provider_http_error",
            )
        if not response.content or len(response.content) > MAX_AUDIO_OUTPUT_BYTES:
            raise AudioServiceError(
                "Speech provider returned an empty or oversized audio response",
                error_code="provider_response_invalid",
            )
        return {
            "content": response.content,
            "content_type": response.headers.get("content-type", f"audio/{response_format}").split(";", 1)[0],
            "model": str(profile.get("speech_model") or ""),
            "latency_ms": round((time.perf_counter() - started) * 1000),
            "characters": len(normalized_text),
            "output_bytes": len(response.content),
        }
    except (httpx.HTTPError, AudioServiceError) as error:
        latency_ms = round((time.perf_counter() - started) * 1000)
        if isinstance(error, AudioServiceError):
            error.latency_ms = error.latency_ms or latency_ms
            raise
        raise AudioServiceError(
            "Speech provider is unavailable",
            error_code=(
                "provider_timeout"
                if isinstance(error, httpx.TimeoutException)
                else "provider_unavailable"
            ),
            latency_ms=latency_ms,
        ) from error
    finally:
        if owned_client:
            await session.aclose()
