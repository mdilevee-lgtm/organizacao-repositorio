from __future__ import annotations

from dataclasses import dataclass
import os
from typing import Any, Callable
import urllib.parse

DEFAULT_LOCAL_PLANNER_MODEL = "qwen2.5:7b"
DEFAULT_LOCAL_EXECUTOR_MODEL = "qwen3.5:4b"
DEFAULT_OLLAMA_BASE_URL = "http://127.0.0.1:11434/v1"

PLANNING_ROLES = frozenset({"research", "writer", "plan_script", "supervisor"})
EXECUTION_ROLES = frozenset({
    "fill_templates",
    "review_timestamps",
    "adapt_shorts",
    "compress_script",
    "supervisor_light",
})


@dataclass(frozen=True)
class ModelRoute:
    provider: str
    base_url: str
    api_key: str
    model: str
    tier: str  # "external" | "local"


def _validate_local_ollama_url(url: str) -> str:
    hostname = urllib.parse.urlsplit(url).hostname
    if hostname not in {"localhost", "127.0.0.1", "::1"}:
        raise RuntimeError("O provedor Ollama deve usar um endpoint local em localhost.")
    return url


def _make_openai_client(base_url: str, api_key: str):
    try:
        from openai import OpenAI
    except ImportError as exc:
        raise RuntimeError("Instale as dependências: python -m pip install -r agents/requirements.txt") from exc
    return OpenAI(api_key=api_key, base_url=base_url, timeout=180, max_retries=0)


def is_fallback_worthy_error(exc: BaseException) -> bool:
    """Return True when an external LLM error warrants seamless fallback to local Qwen."""
    status_code = getattr(exc, "status_code", None)
    if isinstance(status_code, int) and (status_code in (401, 402, 403, 404, 408, 429) or status_code >= 500):
        return True
    name = type(exc).__name__.casefold()
    msg = str(exc).casefold()
    markers = (
        "429", "rate limit", "ratelimit", "quota", "insufficient credit", "no credits",
        "single-call budget", "single_call_budget", "timeout", "connection",
        "serviceunavailable", "temporarily unavailable", "502", "503", "504",
        "unauthorized", "invalid api key", "model_not_found", "unsupported model",
    )
    return any(marker in msg or marker in name for marker in markers)


class ModelRouter:
    """Plan Big, Execute Small router with automatic fallback to local Ollama (Qwen)."""

    def __init__(
        self,
        *,
        routing_mode: str | None = None,
        planner_model: str | None = None,
        executor_model: str | None = None,
        client_factory: Callable[[str, str], Any] = _make_openai_client,
        event_recorder: Callable[..., None] | None = None,
    ) -> None:
        raw_provider = (os.getenv("OPENAI_PROVIDER") or "ollama").strip().casefold()
        self.routing_mode = (routing_mode or os.getenv("LLM_ROUTING_MODE") or (
            "local" if raw_provider in {"ollama", "local"} else "hybrid"
        )).strip().casefold()
        self.planner_model_override = (planner_model or "").strip() or None
        self.executor_model_override = (executor_model or "").strip() or None
        self.client_factory = client_factory
        self.event_recorder = event_recorder
        self._clients: dict[tuple[str, str], Any] = {}

    def _external_route(self) -> ModelRoute | None:
        base_url = (os.getenv("OPENAI_API_BASE") or os.getenv("OPENAI_BASE_URL") or "").strip()
        api_key = (os.getenv("OPENAI_API_KEY") or "").strip()
        model = self.planner_model_override or (os.getenv("OPENAI_MODEL") or "").strip()
        if not base_url or not api_key or not model:
            return None
        parsed = urllib.parse.urlsplit(base_url)
        if parsed.hostname in {"localhost", "127.0.0.1", "::1"} and api_key == "ollama":
            return None
        return ModelRoute(provider="external", base_url=base_url, api_key=api_key, model=model, tier="external")

    def _local_route(self, *, role: str) -> ModelRoute:
        ollama_url = _validate_local_ollama_url(
            (os.getenv("OLLAMA_BASE_URL") or DEFAULT_OLLAMA_BASE_URL).strip()
        )
        default_planner = (os.getenv("OLLAMA_MODEL") or DEFAULT_LOCAL_PLANNER_MODEL).strip()
        if role in EXECUTION_ROLES:
            model = (
                self.executor_model_override
                or os.getenv("OLLAMA_EXECUTOR_MODEL")
                or default_planner
                or DEFAULT_LOCAL_EXECUTOR_MODEL
            ).strip()
        else:
            model = (self.planner_model_override if self.routing_mode == "local" else None) or default_planner
        return ModelRoute(provider="ollama", base_url=ollama_url, api_key="ollama", model=model, tier="local")

    def route_for(self, role: str) -> tuple[ModelRoute, ModelRoute | None]:
        """Return (primary_route, fallback_route) according to Plan Big, Execute Small."""
        local_fallback = self._local_route(role=role)
        if self.routing_mode == "local" or role in EXECUTION_ROLES:
            return local_fallback, None
        external = self._external_route()
        if external is None:
            return local_fallback, None
        return external, local_fallback

    def get_client(self, route: ModelRoute) -> Any:
        key = (route.base_url, route.api_key)
        if key not in self._clients:
            self._clients[key] = self.client_factory(route.base_url, route.api_key)
        return self._clients[key]

    def call_with_fallback(
        self,
        *,
        role: str,
        invoke: Callable[[Any, ModelRoute], Any],
        default_client: Any = None,
        default_model: str | None = None,
    ) -> tuple[Any, ModelRoute]:
        """Invoke primary route for `role` and seamlessly fall back to local Qwen on external failures."""
        primary, fallback = self.route_for(role)
        if default_client is not None and primary.tier == "local" and default_model:
            primary = ModelRoute(
                provider=primary.provider,
                base_url=primary.base_url,
                api_key=primary.api_key,
                model=default_model,
                tier=primary.tier,
            )
            client = default_client
        else:
            client = self.get_client(primary)

        try:
            return invoke(client, primary), primary
        except Exception as exc:
            if fallback is None or primary.tier != "external" or not is_fallback_worthy_error(exc):
                raise
            if self.event_recorder is not None:
                self.event_recorder(
                    "router_fallback",
                    role=role,
                    from_model=primary.model,
                    to_model=fallback.model,
                    to_provider=fallback.provider,
                    reason_type=type(exc).__name__,
                )
            fb_client = default_client if default_client is not None else self.get_client(fallback)
            return invoke(fb_client, fallback), fallback
