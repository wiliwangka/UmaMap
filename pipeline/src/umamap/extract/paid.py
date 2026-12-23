"""Interface for a paid model provider. Disabled: no provider is implemented and nothing selects it."""

from __future__ import annotations

from ..models import Candidate
from . import ExtractorDisabled


class PaidExtractor:
    name = "paid"

    def __init__(self, enabled: bool = False):
        self.enabled = enabled

    def extract(self, text: str) -> list[Candidate]:
        if not self.enabled:
            raise ExtractorDisabled("paid extraction is disabled; it needs the owner's approval")
        return self._call_provider(text)

    def _call_provider(self, text: str) -> list[Candidate]:
        raise NotImplementedError("implement a provider in a subclass")
