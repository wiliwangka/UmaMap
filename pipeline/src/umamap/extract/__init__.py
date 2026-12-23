"""Extractors turn source text into restaurant candidates. Their output is never published directly:
every candidate goes through the same resolution and publishing gate."""

from __future__ import annotations

from typing import Protocol

from ..config import Config
from ..http import Http
from ..models import Candidate


class ExtractorDisabled(Exception):
    pass


class Extractor(Protocol):
    name: str

    def extract(self, text: str) -> list[Candidate]: ...


def choose(cfg: Config, http: Http) -> Extractor:
    """Rule-based unless OLLAMA_MODEL is set."""
    from .ollama import OllamaExtractor
    from .rules import RuleExtractor

    model = cfg.env.get("OLLAMA_MODEL", "").strip()
    if model:
        return OllamaExtractor(model, http, cfg.env.get("OLLAMA_URL", "").strip() or None)
    return RuleExtractor()
