import { useEffect, useRef, useState } from 'react';
import { listen, emit } from '../lib/transport';
import type { Word } from '../types/meeting';
// Call raw IPC wrappers directly (not state/recording.ts) because those
// guard on the overlay's OWN Zustand store, which is always 'idle' here
// (the overlay tracks state via local React useState off audio:state events).
// The Rust shell + main window handle the actual state transitions.
import { ipc } from '../lib/ipc';
import '../styles/overlay.css';

interface LiveWordsPayload {
  request_id: string;
  words: Word[];
  warming?: boolean;
}

interface LiveWarmingPayload {
  request_id: string;
  message?: string;
}

interface AudioLevelPayload {
  mic: number;
  system: number;
}

interface AudioStatePayload {
  state: string; // "recording" | "paused" | "stopped" | …
}

interface AudioCompletePayload {
  path: string;
  duration_sec?: number;
  durationSec?: number;
}

interface AudioErrorPayload {
  code: string;
  message: string;
  hint?: string;
}

type OverlayState = 'recording' | 'paused' | 'stopped' | 'error';

// Floating window opened from the main app while recording. Now hosts the
// full session: Pause/Resume/Stop/Finish controls, live transcript, elapsed
// timer, and compact VU meters (§5.7 unified recording window).
//
// State sync: this is a separate browser window with its own Zustand
// container, so it cannot read `useRecording` from the main window
// directly. Tauri's `emit()` broadcasts to ALL webviews by default, so we
// subscribe to the same audio:* events the main window's recording store
// listens to. The recording IPC commands (pause/resume/stop) can be
// invoked from any window — the Rust handler talks to the singleton
// AudioHelperHandle in AppState. The main window will also receive the
// resulting audio:state / audio:complete events and update its own store
// in parallel.
export default function Overlay() {
  const [words, setWords] = useState<Word[]>([]);
  const [warming, setWarming] = useState(false);
  const [state, setState] = useState<OverlayState>('recording');
  const [mic, setMic] = useState(0);
  const [system, setSystem] = useState(0);
  const [elapsedSec, setElapsedSec] = useState(0);
  const [error, setError] = useState<{ code: string; message: string; hint?: string } | null>(null);
  // True while the user clicked Finish — when the recording transitions to
  // stopped, we tell the main window to auto-navigate to the new meeting
  // once the pipeline reaches "done".
  const finishRequestedRef = useRef(false);

  // --- event subscriptions ---
  useEffect(() => {
    const unlistens: Array<Promise<() => void>> = [];

    unlistens.push(
      listen<LiveWordsPayload>('live-words', (payload) => {
        setWords(payload?.words ?? []);
        setWarming(false);
      }),
    );
    unlistens.push(
      listen<LiveWarmingPayload>('live-warming', () => {
        setWarming(true);
      }),
    );
    unlistens.push(
      listen('live-stop', () => {
        setWarming(false);
      }),
    );

    unlistens.push(
      listen<AudioLevelPayload>('audio:level', (payload) => {
        setMic(payload?.mic ?? 0);
        setSystem(payload?.system ?? 0);
      }),
    );
    unlistens.push(
      listen<AudioStatePayload>('audio:state', (payload) => {
        const next = payload?.state;
        if (next === 'recording' || next === 'paused' || next === 'stopped') {
          setState(next);
          if (next !== 'recording') {
            setMic(0);
            setSystem(0);
          }
        }
      }),
    );
    unlistens.push(
      listen<AudioCompletePayload>('audio:complete', () => {
        setState('stopped');
        setMic(0);
        setSystem(0);
        if (finishRequestedRef.current) {
          // Defer-navigate: main window listens for this and routes to the
          // new meeting once the pipeline reaches done. Send the flag now
          // so the main window can arm itself even if the pipeline finishes
          // milliseconds later.
          emit('overlay-finish-requested', {}).catch(() => {});
        }
      }),
    );
    unlistens.push(
      listen<AudioErrorPayload>('audio:error', (payload) => {
        setState('error');
        setError({
          code: payload?.code ?? 'unknown',
          message: payload?.message ?? '',
          hint: payload?.hint,
        });
        setMic(0);
        setSystem(0);
      }),
    );

    return () => {
      unlistens.forEach((p) => p.then((fn) => fn()).catch(() => {}));
    };
  }, []);

  // --- local elapsed timer ---
  // Independent of the main window's timer so we don't depend on
  // cross-window state. Ticks every second while state==='recording'.
  useEffect(() => {
    if (state !== 'recording') return;
    const id = setInterval(() => {
      setElapsedSec((s) => s + 1);
    }, 1000);
    return () => clearInterval(id);
  }, [state]);

  // Reset elapsed when we restart (recording event after a stopped/error).
  useEffect(() => {
    if (state === 'recording' && elapsedSec === 0) return;
    if (state === 'stopped' || state === 'error') {
      // Leave elapsed visible at the value reached, don't zero it.
    }
  }, [state, elapsedSec]);

  // Format elapsed time as HH:MM:SS (tabular figures via mono font).
  const formatElapsed = (sec: number) => {
    const h = Math.floor(sec / 3600);
    const m = Math.floor((sec % 3600) / 60);
    const s = sec % 60;
    return `${h.toString().padStart(2, '0')}:${m.toString().padStart(2, '0')}:${s.toString().padStart(2, '0')}`;
  };

  // --- handlers ---
  const handlePause = async () => {
    try {
      await ipc.pauseRecording();
    } catch {
      // pauseRecording already pushes errors into the main window's store.
    }
  };
  const handleResume = async () => {
    try {
      await ipc.resumeRecording();
    } catch {
      /* see above */
    }
  };
  const handleStop = async () => {
    finishRequestedRef.current = false;
    try {
      await ipc.stopRecording();
    } catch {
      /* see above */
    }
  };
  const handleFinish = async () => {
    // Finish === Stop + auto-navigate the main window to the resulting
    // meeting page once the pipeline reaches "done". The auto-nav itself
    // is implemented in Record.tsx (it listens for `overlay-finish-requested`
    // and gates navigation on pipeline.state === 'done').
    finishRequestedRef.current = true;
    try {
      await ipc.stopRecording();
    } catch {
      /* see above */
    }
  };

  const rolling = words.slice(-40);
  const active = state === 'recording' || state === 'paused';
  const stateLabel =
    state === 'recording'
      ? 'Recording'
      : state === 'paused'
        ? 'Paused'
        : state === 'stopped'
          ? 'Stopped'
          : 'Error';

  // Compact mono bar — unlabelled-by-value (header context makes the label
  // redundant). Stays neutral ink until a channel is hot enough to clip;
  // --record is reserved for the live-recording state alone, so this never
  // reaches for red (see overlay.css).
  const VuBar = ({ value }: { value: number }) => {
    const clamped = Math.max(0, Math.min(1, value));
    return (
      <div className="overlay-vu__bar">
        <div
          className="overlay-vu__fill"
          data-hot={clamped >= 0.85}
          style={{ width: `${clamped * 100}%` }}
        />
      </div>
    );
  };

  return (
    <div className="overlay">
      <div className="overlay__header">
        <span
          className="overlay__dot"
          data-active={active}
          data-paused={state === 'paused'}
        />
        <span className="overlay__title">{stateLabel}</span>
        <span className="overlay__elapsed mono">{formatElapsed(elapsedSec)}</span>
      </div>

      <div className="overlay-vu" aria-hidden="true">
        <div className="overlay-vu__row">
          <span className="overlay-vu__label mono">MIC</span>
          <VuBar value={mic} />
        </div>
        <div className="overlay-vu__row">
          <span className="overlay-vu__label mono">SYS</span>
          <VuBar value={system} />
        </div>
      </div>

      <div data-testid="transcript-live" className="overlay__words" aria-live="polite">
        {rolling.length === 0 ? (
          <span className="overlay__empty">
            {warming
              ? 'Loading model…'
              : state === 'recording'
                ? 'Listening…'
                : state === 'paused'
                  ? 'Paused'
                  : state === 'stopped'
                    ? 'Recording finished'
                    : 'Waiting for audio'}
          </span>
        ) : (
          rolling.map((w) => (
            <span key={`${w.start.toFixed(3)}-${w.text}`} className="overlay__word">
              {w.text}
            </span>
          ))
        )}
      </div>

      {error && (
        <div className="overlay__error" role="alert">
          {error.message}
          {error.hint && <span className="overlay__error-hint"> · {error.hint}</span>}
        </div>
      )}

      <div className="overlay__controls">
        {state === 'recording' && (
          <button
            data-testid="btn-pause"
            className="overlay-btn overlay-btn--secondary"
            onClick={handlePause}
          >
            Pause
          </button>
        )}
        {state === 'paused' && (
          <button
            data-testid="btn-resume"
            className="overlay-btn overlay-btn--secondary"
            onClick={handleResume}
          >
            Resume
          </button>
        )}
        {(state === 'recording' || state === 'paused') && (
          <>
            <button
              data-testid="btn-stop"
              className="overlay-btn overlay-btn--ghost"
              onClick={handleStop}
              title="Stop the recording and stay here"
            >
              Stop
            </button>
            <button
              data-testid="btn-finish"
              className="overlay-btn overlay-btn--primary"
              onClick={handleFinish}
              title="Stop and open the meeting when processing is done"
            >
              Finish
            </button>
          </>
        )}
        {state === 'stopped' && (
          <span className="overlay__hint">
            Recording stopped — check the main window.
          </span>
        )}
        {state === 'error' && (
          <span className="overlay__hint overlay__hint--error">
            Recording failed — check the main window.
          </span>
        )}
      </div>
    </div>
  );
}
