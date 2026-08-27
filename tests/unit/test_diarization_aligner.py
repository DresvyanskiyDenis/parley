from stenopad.diarization.aligner import align_words_to_segments
from stenopad.models.messages import DiarSegment, Word


def test_longest_overlap_wins() -> None:
    words = [
        Word(text="Hello", start=0.0, end=0.5),
        Word(text="world", start=0.4, end=1.2),  # mostly in SPEAKER_01
    ]
    segs = [
        DiarSegment(start=0.0, end=0.6, speaker_id="SPEAKER_00"),
        DiarSegment(start=0.6, end=2.0, speaker_id="SPEAKER_01"),
    ]
    out = align_words_to_segments(words, segs)
    assert out[0].speaker == "SPEAKER_00"
    assert out[1].speaker == "SPEAKER_01"


def test_no_overlap_keeps_speaker_none() -> None:
    words = [Word(text="silence", start=5.0, end=5.5)]
    segs = [DiarSegment(start=10.0, end=12.0, speaker_id="SPEAKER_00")]
    out = align_words_to_segments(words, segs)
    assert out[0].speaker is None


def test_empty_segments_returns_all_none() -> None:
    words = [Word(text="x", start=0.0, end=1.0)]
    assert align_words_to_segments(words, []) == [Word(text="x", start=0.0, end=1.0, speaker=None)]
