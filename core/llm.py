"""LLM client wrapper with multi-provider support via LiteLLM."""
import os

import litellm
from dotenv import load_dotenv
from core.i18n import t

load_dotenv()

DEFAULT_OPENROUTER_BASE = "https://openrouter.ai/api/v1"
DEFAULT_OLLAMA_BASE = "http://localhost:11434"
KNOWN_PREFIXES = ("openrouter/", "anthropic/", "gemini/", "deepseek/", "ollama/")


class LLMClient:
    def __init__(self):
        self.provider = os.getenv("LLM_PROVIDER", "openai").strip().lower()
        self.model = os.getenv("LLM_MODEL", "gpt-4o-mini").strip()
        self.api_key = os.getenv("LLM_API_KEY", "").strip()
        self.api_base = os.getenv("LLM_API_BASE", "").strip() or None
        self.max_tokens = int(os.getenv("MAX_TOKENS", 4096))
        self.temperature = self._load_temperature()
        self.extra_headers = self._build_extra_headers()

        if self.provider == "openrouter" and not self.api_base:
            self.api_base = DEFAULT_OPENROUTER_BASE
        if self.provider == "ollama" and not self.api_base:
            self.api_base = DEFAULT_OLLAMA_BASE

    def _load_temperature(self) -> float | None:
        value = os.getenv("TEMPERATURE")
        if value is None or value == "":
            return None
        try:
            return float(value)
        except ValueError:
            return None

    def _build_extra_headers(self) -> dict:
        headers = {}
        site_url = os.getenv("OPENROUTER_SITE_URL", "").strip()
        if site_url:
            headers["HTTP-Referer"] = site_url
        app_name = os.getenv("OPENROUTER_APP_NAME", "").strip()
        if app_name:
            headers["X-Title"] = app_name
        return headers

    def _ensure_api_key(self):
        if self.provider != "ollama" and not self.api_key:
            raise ValueError(t("LLM_API_KEY 未配置", "LLM_API_KEY not configured"))

    def _normalize_api_base(self) -> str | None:
        if not self.api_base:
            return None

        base = self.api_base.strip().rstrip("/")
        if not base:
            return None

        if self.provider in ("anthropic", "gemini") and base.endswith("/v1"):
            base = base[: -len("/v1")].rstrip("/")

        return base or None

    def _get_model_name(self) -> str:
        if self.provider == "openrouter":
            if self.model.startswith("openrouter/"):
                return self.model
            return f"openrouter/{self.model}"

        if self.model.startswith(KNOWN_PREFIXES):
            return self.model

        prefix_map = {
            "openai": "",
            "anthropic": "anthropic/",
            "gemini": "gemini/",
            "deepseek": "deepseek/",
            "ollama": "ollama/",
        }
        prefix = prefix_map.get(self.provider, "")
        return f"{prefix}{self.model}" if prefix else self.model

    def _build_kwargs(self) -> dict:
        self._ensure_api_key()
        kwargs = {
            "model": self._get_model_name(),
            "max_tokens": self.max_tokens,
            "api_base": self._normalize_api_base(),
        }
        if self.api_key:
            kwargs["api_key"] = self.api_key
        if self.temperature is not None:
            kwargs["temperature"] = self.temperature
        if self.extra_headers and self.provider == "openrouter":
            kwargs["extra_headers"] = self.extra_headers
        return kwargs

    def chat(self, system_prompt: str, user_message: str) -> str:
        """单轮对话 / Single-turn chat."""
        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_message},
        ]
        kwargs = self._build_kwargs()
        response = litellm.completion(messages=messages, **kwargs)
        content = response.choices[0].message.content
        return content.strip() if content else ""

    def chat_with_history(self, system_prompt: str, messages: list) -> str:
        """多轮对话 / Multi-turn chat."""
        all_messages = [{"role": "system", "content": system_prompt}, *messages]
        kwargs = self._build_kwargs()
        response = litellm.completion(messages=all_messages, **kwargs)
        content = response.choices[0].message.content
        return content.strip() if content else ""


# 全局实例
llm_client = LLMClient()
