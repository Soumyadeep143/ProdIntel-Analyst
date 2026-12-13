"""Groq client: model discovery, selection and error mapping.

The model name is never hard-coded to something the key might not serve. The
client asks Groq which models the key can use, then picks the first acceptable
one from a preference list. If the configured model is missing, the error is
reported as data instead of being swallowed.
"""
from __future__ import annotations

import threading
import time
from typing import Any, Optional

import httpx

from app.config import Settings, settings as default_settings

GROQ_BASE = "https://api.groq.com/openai/v1"
# Models that cannot answer a chat request (audio, TTS, guardrail classifiers).
NON_CHAT_HINTS = ("whisper", "orpheus", "prompt-guard", "tts", "embed", "safety")


class LLMError(RuntimeError):
    """An LLM failure with a machine-readable code and the HTTP status to return."""

    def __init__(self, code: str, message: str, status_code: int = 502, detail: Optional[str] = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code
        self.detail = detail

    def to_dict(self) -> dict:
        payload = {"code": self.code, "message": self.message}
        if self.detail:
            payload["detail"] = self.detail
        return payload


class LLMClient:
    def __init__(self, config: Settings | None = None):
        self.settings = config or default_settings
        self._lock = threading.RLock()
        self._models: list[str] = []
        self._models_at: float = 0.0
        self._resolved: Optional[str] = None
        self._resolved_at: float = 0.0
        self._last_error: Optional[dict] = None

    # ------------------------------------------------------------- discovery
    @property
    def configured(self) -> bool:
        return bool(self.settings.groq_api_key)

    def _headers(self) -> dict[str, str]:
        if not self.configured:
            raise LLMError(
                "llm_not_configured",
                "GROQ_API_KEY is not set on the server, so no answer can be generated.",
                status_code=503,
            )
        return {"Authorization": f"Bearer {self.settings.groq_api_key}"}

    def list_models(self, force: bool = False, ttl: int = 600) -> list[str]:
        with self._lock:
            fresh = self._models and (time.time() - self._models_at) < ttl
            if fresh and not force:
                return list(self._models)
        try:
            response = httpx.get(f"{GROQ_BASE}/models", headers=self._headers(), timeout=15.0)
        except httpx.HTTPError as exc:
            raise LLMError("llm_unreachable", "Could not reach the Groq API.", 503, str(exc)) from exc
        if response.status_code == 401:
            raise LLMError("invalid_api_key", "Groq rejected the API key (401).", 502,
                           response.text[:300])
        if response.status_code >= 400:
            raise LLMError("llm_models_failed",
                           f"Groq model listing failed with {response.status_code}.", 502,
                           response.text[:300])
        data = response.json().get("data") or []
        models = sorted({item.get("id") for item in data if item.get("id")})
        with self._lock:
            self._models = models
            self._models_at = time.time()
        return models

    @staticmethod
    def _is_chat_model(model_id: str) -> bool:
        return not any(hint in model_id.lower() for hint in NON_CHAT_HINTS)

    def resolve_model(self, force: bool = False, ttl: int = 600) -> str:
        with self._lock:
            fresh = self._resolved and (time.time() - self._resolved_at) < ttl
            if fresh and not force:
                return self._resolved  # type: ignore[return-value]

        available = self.list_models(force=force)
        chat_models = [m for m in available if self._is_chat_model(m)]

        configured = self.settings.groq_model
        if configured and configured in available:
            chosen = configured
        else:
            chosen = next((m for m in self.settings.model_preference if m in available), None)
            if chosen is None:
                chosen = next((m for m in chat_models if "llama" in m), None) or (chat_models[0] if chat_models else None)
        if not chosen:
            raise LLMError(
                "no_usable_model",
                "The Groq key exposes no chat model this app can use.",
                502,
                f"available={available[:20]}",
            )
        with self._lock:
            self._resolved = chosen
            self._resolved_at = time.time()
        return chosen

    # ------------------------------------------------------------ completion
    def complete(
        self,
        messages: list[dict[str, str]],
        max_tokens: int = 900,
        temperature: float = 0.0,
        model: Optional[str] = None,
        timeout: Optional[float] = None,
        retry_with_fallback: bool = True,
    ) -> dict:
        model_name = model or self.resolve_model()
        payload = {
            "model": model_name,
            "messages": messages,
            "max_tokens": max_tokens,
            "temperature": temperature,
        }
        try:
            response = httpx.post(
                f"{GROQ_BASE}/chat/completions",
                headers={**self._headers(), "Content-Type": "application/json"},
                json=payload,
                timeout=timeout or float(self.settings.groq_timeout_seconds),
            )
        except httpx.TimeoutException as exc:
            raise LLMError("llm_timeout", "The model did not answer in time.", 504, str(exc)) from exc
        except httpx.HTTPError as exc:
            raise LLMError("llm_unreachable", "Could not reach the Groq API.", 503, str(exc)) from exc

        if response.status_code == 401:
            raise LLMError("invalid_api_key", "Groq rejected the API key (401).", 502, response.text[:300])
        if response.status_code == 429:
            raise LLMError("rate_limited", "Groq rate limit hit; retry shortly.", 429, response.text[:300])
        if response.status_code >= 400:
            body = response.text[:400]
            if response.status_code == 404 and retry_with_fallback:
                # The model disappeared or is not on this plan: re-resolve and try once.
                with self._lock:
                    self._resolved = None
                    self._resolved_at = 0.0
                    self._models_at = 0.0
                fallback = self.resolve_model(force=True)
                if fallback != model_name:
                    return self.complete(messages, max_tokens, temperature, model=fallback,
                                         timeout=timeout, retry_with_fallback=False)
            code = "model_unavailable" if response.status_code == 404 else "llm_error"
            raise LLMError(code, f"Groq returned {response.status_code} for model '{model_name}'.", 502, body)

        data = response.json()
        choices = data.get("choices") or []
        message = (choices[0].get("message") if choices else {}) or {}
        content = (message.get("content") or "").strip()
        if not content:
            raise LLMError(
                "empty_completion",
                "The model returned an empty answer.",
                502,
                str(data)[:300],
            )
        usage = data.get("usage") or {}
        return {
            "text": content,
            "model": data.get("model") or model_name,
            "usage": {
                "prompt_tokens": usage.get("prompt_tokens"),
                "completion_tokens": usage.get("completion_tokens"),
                "total_tokens": usage.get("total_tokens"),
            },
        }

    # ---------------------------------------------------------------- health
    def health(self, probe: bool = False) -> dict:
        report: dict[str, Any] = {
            "configured": self.configured,
            "model_setting": self.settings.groq_model or None,
            "model_preference": self.settings.model_preference,
            "resolved_model": self._resolved,
        }
        if not self.configured:
            report.update({"status": "not_configured",
                           "detail": "Set GROQ_API_KEY to enable answers."})
            return report
        if not probe and self._resolved:
            cached = [m for m in self._models if self._is_chat_model(m)]
            report.update({
                "status": "ok",
                "resolved_model": self._resolved,
                "models_available": len(self._models) or None,
                "chat_models": cached[:12],
            })
            return report
        try:
            models = self.list_models(force=probe)
            resolved = self.resolve_model(force=probe)
            report.update({
                "status": "ok",
                "resolved_model": resolved,
                "models_available": len(models),
                "chat_models": [m for m in models if self._is_chat_model(m)][:12],
            })
        except LLMError as exc:
            report.update({"status": "error", "error": exc.to_dict()})
        return report


llm = LLMClient()
