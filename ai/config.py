"""Settings for the assistant, read from the environment. Change models here or in .env, not in the agents."""

import os
from dataclasses import dataclass

# LangGraph can report runs to an outside service. Financial questions must never go there.
os.environ["LANGSMITH_TRACING"] = os.environ["LANGCHAIN_TRACING_V2"] = "false"


@dataclass(frozen=True)
class Settings:
    provider: str         # "ollama" (on this computer), "anthropic" (outside) or "none" (rules only)
    url: str
    model: str
    embed_model: str
    vision_model: str
    timeout: int          # seconds for one request to a model
    per_hour: int         # questions per person
    claude_model: str     # used only with "anthropic"
    claude_daily: int     # requests to Claude per person per day, because each one costs money
    keep_days: int        # conversations older than this are deleted
    translate_model: str = ""  # puts questions about a document into English
    web: bool = False     # may general questions be looked up on Wikipedia and similar? Only search words are sent

    @property
    def outside(self):
        """Does using it send financial details to another company?"""
        return self.provider == "anthropic"


def load():
    provider = (os.environ.get("AI_PROVIDER") or "ollama").strip().lower()
    if provider not in ("ollama", "anthropic", "none"):
        raise RuntimeError("AI_PROVIDER must be ollama, anthropic or none.")
    return Settings(
        provider=provider,
        url=(os.environ.get("OLLAMA_URL") or "http://127.0.0.1:11434").rstrip("/"),
        model=os.environ.get("AI_MODEL") or "gemma3:4b",
        embed_model=os.environ.get("AI_EMBED_MODEL") or "nomic-embed-text",
        vision_model=os.environ.get("AI_VISION_MODEL") or "gemma3:4b",
        timeout=int(os.environ.get("AI_TIMEOUT") or 90),
        per_hour=int(os.environ.get("AI_PER_HOUR") or 60),
        claude_model=os.environ.get("AI_CLAUDE_MODEL") or "claude-haiku-5-5",
        claude_daily=int(os.environ.get("AI_CLAUDE_DAILY") or 20),
        keep_days=int(os.environ.get("AI_KEEP_DAYS") or 365),
        translate_model=os.environ.get("AI_TRANSLATE_MODEL") or "translategemma:4b",
        web=(os.environ.get("AI_WEB") or "yes").strip().lower() != "no")
