"""Test that get_settings() returns the live mutable singleton."""

from stenopad.config.settings import get_settings


def test_get_settings_returns_live_singleton():
    """Verify get_settings() always returns the mutated singleton, not a cached copy."""
    # 1. Read default value
    assert get_settings().stt_engine_live == "parakeet"

    # 2. Mutate via apply_updates
    get_settings().apply_updates({"stt_engine_live": "whisper"})

    # 3. Verify fresh call to get_settings() sees the mutation
    assert get_settings().stt_engine_live == "whisper"

    # 4. Verify another fresh call confirms no caching
    settings_ref = get_settings()
    assert settings_ref.stt_engine_live == "whisper"
    assert id(settings_ref) == id(get_settings())  # same object

    # Cleanup: restore default
    get_settings().apply_updates({"stt_engine_live": "parakeet"})


def test_settings_mutation_visible_across_calls():
    """Verify that mutating the singleton is visible to all subsequent get_settings() calls."""
    original = get_settings().stt_engine_final
    assert original == "whisper"  # Default from settings.py

    # Mutate
    get_settings().apply_updates({"stt_engine_final": "parakeet"})

    # Verify multiple fresh calls see the change
    assert get_settings().stt_engine_final == "parakeet"
    assert get_settings().stt_engine_final == "parakeet"

    # Cleanup
    get_settings().apply_updates({"stt_engine_final": original})
