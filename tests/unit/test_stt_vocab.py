from __future__ import annotations


from stenopad.stt.vocab import _looks_like_name, build_initial_prompt


class TestBuildInitialPrompt:
    """Tests for build_initial_prompt."""

    def test_empty_vocab_returns_empty_string(self) -> None:
        """Empty vocab list should return empty string."""
        assert build_initial_prompt([], "en") == ""
        assert build_initial_prompt([], "de") == ""

    def test_en_prompt_with_mixed_vocab(self) -> None:
        """English prompt with both names and terms."""
        result = build_initial_prompt(["Anna", "Marco", "ACME"], "en")
        assert "Anna, Marco" in result
        assert "ACME" in result
        assert "Participants include" in result

    def test_de_prompt_with_mixed_vocab(self) -> None:
        """German prompt with both names and terms."""
        result = build_initial_prompt(["Anna", "Marco", "ACME"], "de")
        assert "Anna, Marco" in result
        assert "ACME" in result
        assert "Besprechung" in result
        assert "Teilnehmer" in result

    def test_only_terms_no_people(self) -> None:
        """Vocab with only terms (no names)."""
        result = build_initial_prompt(["IEEE", "ACME", "ml-engineering"], "en")
        assert "IEEE" in result or "ACME" in result or "ml-engineering" in result
        assert "team members" in result  # Default people placeholder

    def test_only_people_no_terms(self) -> None:
        """Vocab with only names (no terms)."""
        result = build_initial_prompt(["Alice", "Bob"], "en")
        assert "Alice" in result
        assert "Bob" in result
        assert "various topics" in result  # Default terms placeholder


class TestLooksLikeName:
    """Tests for _looks_like_name heuristic."""

    def test_proper_name_returns_true(self) -> None:
        """Typical person names should be classified as names."""
        assert _looks_like_name("Anna") is True
        assert _looks_like_name("Marco") is True
        assert _looks_like_name("Alice") is True

    def test_all_caps_acronym_returns_false(self) -> None:
        """All-caps terms (acronyms) should NOT be classified as names."""
        assert _looks_like_name("ACME") is False
        assert _looks_like_name("IEEE") is False
        assert _looks_like_name("NASA") is False

    def test_hyphenated_or_apostrophe_name(self) -> None:
        """Names with hyphens or apostrophes should be recognized."""
        assert _looks_like_name("Jean-Luc") is True
        assert _looks_like_name("O'Brien") is True

    def test_contains_space_returns_false(self) -> None:
        """Multi-word terms should not be classified as names."""
        assert _looks_like_name("Denis Dresvyanskiy") is False
        assert _looks_like_name("New York") is False

    def test_lowercase_start_returns_false(self) -> None:
        """Lowercase terms should not be classified as names."""
        assert _looks_like_name("python") is False
        assert _looks_like_name("ml-engineering") is False

    def test_too_short_returns_false(self) -> None:
        """Single character should not be a name."""
        assert _looks_like_name("A") is False

    def test_too_long_returns_false(self) -> None:
        """Very long tokens should not be names."""
        assert _looks_like_name("A" * 21) is False

    def test_contains_digits_returns_false(self) -> None:
        """Tokens with numbers should not be names."""
        assert _looks_like_name("Agent007") is False
