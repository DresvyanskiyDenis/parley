from __future__ import annotations

EN_TEMPLATE = "This is a meeting about {terms}. Participants include {people}."
DE_TEMPLATE = "Dies ist eine Besprechung über {terms}. Die Teilnehmer sind {people}."


def build_initial_prompt(vocab_list: list[str], language: str = "en") -> str:
    """Build a natural-language initial_prompt for Whisper vocabulary boost.

    Args:
        vocab_list: List of domain-specific terms and names to boost.
        language: Target language ("en" or "de").

    Returns:
        Formatted prompt string or empty string if vocab_list is empty.
    """
    if not vocab_list:
        return ""

    # Classify: ProperNoun (starts with uppercase, alphabetic, reasonable length)
    # → person. Otherwise → term.
    people = [t for t in vocab_list if _looks_like_name(t)]
    terms = [t for t in vocab_list if t not in people]

    template = DE_TEMPLATE if language.lower().startswith("de") else EN_TEMPLATE

    terms_str = (
        ", ".join(terms)
        if terms
        else ("various topics" if language == "en" else "verschiedene Themen")
    )
    people_str = (
        ", ".join(people) if people else ("team members" if language == "en" else "die Teilnehmer")
    )

    return template.format(terms=terms_str, people=people_str)


def _looks_like_name(token: str) -> bool:
    """Heuristic to identify a person name (proper noun).

    Rules:
    - Length 2-20 characters
    - Starts with uppercase
    - No spaces
    - All alphabetic or hyphen/apostrophe
    - NOT all-caps (acronyms should be terms, not people)
    """
    return (
        len(token) >= 2
        and len(token) <= 20
        and token[0].isupper()
        and not token.isupper()  # Exclude all-caps acronyms
        and " " not in token
        and all(ch.isalpha() or ch in "-'" for ch in token)
    )
