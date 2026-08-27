import { useLiveTranscript } from '../state/liveTranscript';

export function LiveTranscript() {
  const { active, words, error } = useLiveTranscript();

  if (!active && words.length === 0 && !error) {
    return null;
  }

  const text = words.map((w) => w.text).join(' ');

  return (
    <div className="record-section live-transcript">
      <h3 className="record-section__title">Live transcript</h3>
      {error && (
        <p className="live-transcript__error">
          Live preview unavailable: {error}
        </p>
      )}
      {!error && words.length === 0 && (
        <p className="live-transcript__hint">Listening — first words appear in ~3 s…</p>
      )}
      {!error && words.length > 0 && (
        // A transcript is a reading surface even mid-recording — the same
        // rule that gives the Meeting view its serif (docs/DESIGN.md §Type).
        <p className="live-transcript__text reading" aria-live="polite">
          {text}
        </p>
      )}
    </div>
  );
}
