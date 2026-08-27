"""LLM-as-NER second-pass verifier for missed person names."""

from __future__ import annotations

import json
import logging
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ..summarize.backend import SummarizerBackend

logger = logging.getLogger(__name__)


VERIFICATION_PROMPT_TEMPLATE = """You are a privacy compliance assistant. Detect ALL person names in the
transcript below that are NOT in the already-redacted list. Output a JSON
array of objects {{"name": "..."}} — nothing else. If none remain, output [].

Already redacted: {known_names}

Transcript:
{text}"""


class LLMVerifier:
    """LLM-based second-pass verifier to find person names missed by GLiNER."""

    def __init__(self, backend: SummarizerBackend, model_id: str) -> None:
        self._backend = backend
        self._model_id = model_id

    async def find_missed_names(self, text: str, known_names: set[str]) -> list[str]:
        """
        Ask the LLM to identify person names in the text that are not in known_names.

        Returns a list of additional names to redact.
        """
        if not text.strip():
            return []

        known_list = ", ".join(sorted(known_names)) if known_names else "(none)"
        prompt = VERIFICATION_PROMPT_TEMPLATE.format(known_names=known_list, text=text)

        try:
            from ..summarize.backend import GenerateParams

            params = GenerateParams(temperature=0.7, max_tokens=512)
            response = await self._backend.generate(self._model_id, prompt, params)
            # Parse JSON array
            parsed = json.loads(response.strip())
            if not isinstance(parsed, list):
                logger.warning("LLM verifier returned non-list: %s", type(parsed))
                return []

            # Extract names, filter out already-known
            additional = []
            for item in parsed:
                if isinstance(item, dict) and "name" in item:
                    name = str(item["name"]).strip()
                    if name and name not in known_names:
                        additional.append(name)
            return additional
        except json.JSONDecodeError as e:
            logger.warning("LLM verifier JSON parse failed: %s", e)
            return []
        except Exception as e:  # pragma: no cover
            logger.error("LLM verifier error: %s", e)
            return []
