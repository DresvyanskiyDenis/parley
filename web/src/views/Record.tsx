import { useEffect, useRef, useState } from 'react';
import { useNavigate } from '@tanstack/react-router';
import { listen } from '../lib/transport';
import { openOverlayWindow, focusOverlayWindow, closeOverlayWindow } from '../lib/overlayWindow';
import { useRecording } from '../state/recording';
import { startRecording } from '../state/recording';
import { usePipeline } from '../state/pipeline';
import { useLiveTranscript } from '../state/liveTranscript';
import { useSettings } from '../state/settings';
import { useWarmup, shortLabel, type WarmupKind } from '../lib/warmup';
import { VuMeter } from '../components/VuMeter';
import { RecordingIndicator } from '../components/RecordingIndicator';
import { AnonymiseBanner } from '../components/AnonymiseBanner';
import { GlossaryInput } from '../components/GlossaryInput';
import { LiveTranscript } from '../components/LiveTranscript';
import { InputDevicePicker } from '../components/InputDevicePicker';
import '../styles/record.css';

function formatBytes(n: number): string {
  if (n < 1024) return `${n} B`;
  const units = ['KB', 'MB', 'GB', 'TB'];
  let value = n / 1024;
  let i = 0;
  while (value >= 1024 && i < units.length - 1) {
    value /= 1024;
    i += 1;
  }
  return `${value.toFixed(value >= 10 ? 0 : 1)} ${units[i]}`;
}

/** Ticks once a second while anything is still loading, so an indeterminate
 * row — no byte total, a model already sitting in the cache never streams a
 * single byte — still visibly proves the app is working rather than hung.
 * See docs/DESIGN.md structural rule 4, the specific bug behind this
 * redesign. */
function useNow(active: boolean): number {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    if (!active) return;
    const id = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(id);
  }, [active]);
  return now;
}

function WarmupPanel() {
  const statuses = useWarmup((s) => s.statuses);
  const progress = useWarmup((s) => s.progress);
  const errors = useWarmup((s) => s.errors);
  const kinds = Object.keys(statuses) as WarmupKind[];
  const anyLoading = kinds.some((k) => statuses[k] === 'loading' || statuses[k] === 'pending');
  const now = useNow(anyLoading);

  if (kinds.length === 0) return null;
  // Hide once everything succeeded; a failure stays visible so the user
  // knows a model is missing rather than assuming it quietly worked.
  if (!anyLoading && kinds.every((k) => statuses[k] === 'ready')) return null;

  const anyFailed = kinds.some((k) => statuses[k] === 'failed');
  const failedWithReason = kinds.filter((k) => statuses[k] === 'failed' && errors[k]);

  return (
    <div className="warmup-panel" data-testid="warmup-panel">
      <p className="warmup-panel__heading">Preparing models</p>
      <ul className="warmup-panel__list">
        {kinds.map((kind) => {
          const status = statuses[kind];
          const p = progress[kind];
          const determinate = p?.total != null && p?.completed != null && p.total > 0;
          const pct = determinate
            ? Math.min(100, ((p!.completed as number) / (p!.total as number)) * 100)
            : 0;
          const elapsedSec = p ? Math.max(0, Math.floor((now - p.startedAt) / 1000)) : 0;

          let meta: string;
          if (status === 'ready') meta = 'Ready';
          else if (status === 'failed') meta = 'Failed';
          else if (determinate) meta = `${formatBytes(p!.completed as number)} / ${formatBytes(p!.total as number)}`;
          else meta = `${p?.status ?? 'loading'} · ${elapsedSec}s`;

          return (
            <li key={kind} className="warmup-row" data-testid={`warmup-row-${kind}`}>
              <div className="warmup-row__top">
                <span className="warmup-row__label">{shortLabel(kind)}</span>
                <span className="warmup-row__meta mono">{meta}</span>
              </div>
              <div
                className={
                  'warmup-row__bar' +
                  (status === 'ready' ? ' warmup-row__bar--ready' : '') +
                  (status === 'failed' ? ' warmup-row__bar--failed' : '') +
                  (!determinate && (status === 'loading' || status === 'pending')
                    ? ' warmup-row__bar--indeterminate'
                    : '')
                }
              >
                {(determinate || status === 'ready') && (
                  <div
                    className="warmup-row__fill"
                    style={{ width: `${status === 'ready' ? 100 : pct}%` }}
                  />
                )}
              </div>
            </li>
          );
        })}
      </ul>
      {anyFailed && !anyLoading && (
        <div className="warmup-panel__hint">
          {/* Whatever the backend said, verbatim. Guessing "check your
              connection" here hid the real cause of every failure that was
              not a network one — and the log line that held it goes to
              /dev/null in a bundle launched from Finder. */}
          {failedWithReason.length > 0 ? (
            <ul className="warmup-panel__errors">
              {failedWithReason.map((kind) => (
                <li key={kind}>
                  <span className="warmup-panel__error-kind">{shortLabel(kind)}</span>{' '}
                  <span className="warmup-panel__error-text mono">{errors[kind]}</span>
                </li>
              ))}
            </ul>
          ) : (
            <p>Couldn't load a model. Retry from Settings.</p>
          )}
        </div>
      )}
    </div>
  );
}

export default function Record() {
  const navigate = useNavigate();
  const {
    state,
    elapsedSec,
    mic,
    system,
    anonymise,
    glossary,
    toggleAnonymise,
    setGlossary,
    reset,
    wavPath,
    error,
  } = useRecording();

  const pipeline = usePipeline();
  const liveTranscript = useLiveTranscript();
  const { settings, updateSetting } = useSettings();
  const [showLive, setShowLive] = useState(true);
  const [inFlightPath, setInFlightPath] = useState<string | null>(null);
  // Set when the user clicks "Finish" in the overlay window. Once the
  // pipeline reaches "done", we auto-navigate to the meeting page so the
  // user doesn't have to click "View meeting" themselves. Cleared on reset.
  const autoNavOnDone = useRef(false);

  // Listen for the overlay's "Finish" intent. The overlay can't navigate the
  // main window directly (it's a separate webview), so it broadcasts an
  // event and we arm an auto-nav guard here. The actual navigate() fires
  // from the pipeline.state-watching effect below once state hits 'done'.
  useEffect(() => {
    const unlisten = listen('overlay-finish-requested', () => {
      autoNavOnDone.current = true;
    });
    return () => {
      unlisten.then((fn) => fn()).catch(() => {});
    };
  }, []);

  // Auto-navigate to the meeting when the pipeline finishes IF the user
  // pressed Finish in the overlay. Without that flag, the user stays on
  // Record and can choose View Meeting / New Recording explicitly.
  useEffect(() => {
    if (
      autoNavOnDone.current &&
      pipeline.state === 'done' &&
      pipeline.meetingId
    ) {
      autoNavOnDone.current = false;
      navigate({ to: '/meeting/$id', params: { id: pipeline.meetingId } });
    }
  }, [pipeline.state, pipeline.meetingId, navigate]);

  // Auto-trigger pipeline when recording stops with a wav file.
  // Runs transcribe + (if anonymise toggle is on) anonymise. Summarise is
  // on-demand from the Meeting view, not part of the auto flow.
  useEffect(() => {
    if (state === 'stopped' && wavPath && pipeline.state === 'idle') {
      pipeline.start(wavPath, settings.stt_engine_final, settings.language, anonymise);
    }
  }, [state, wavPath, pipeline, settings.stt_engine_final, settings.language, anonymise]);

  // Start / stop live transcript polling alongside the recording lifecycle,
  // and open / close the floating overlay window in lockstep.
  useEffect(() => {
    if (state === 'recording' && showLive && inFlightPath && !liveTranscript.active) {
      liveTranscript.start(inFlightPath, settings.stt_engine_live, settings.language);
    }
    if ((state === 'stopped' || state === 'idle' || state === 'error' || state === 'paused') && liveTranscript.active) {
      liveTranscript.stop();
      closeOverlayWindow();
    }
  }, [state, showLive, inFlightPath, liveTranscript, settings.stt_engine_live, settings.language]);

  // Format elapsed time as HH:MM:SS
  const formatElapsed = (sec: number) => {
    const h = Math.floor(sec / 3600);
    const m = Math.floor((sec % 3600) / 60);
    const s = sec % 60;
    return `${h.toString().padStart(2, '0')}:${m.toString().padStart(2, '0')}:${s.toString().padStart(2, '0')}`;
  };

  // State label
  const getStateLabel = () => {
    switch (state) {
      case 'idle': return 'Idle';
      case 'recording': return 'Recording';
      case 'paused': return 'Paused';
      case 'stopped': return 'Stopped';
      case 'error': return 'Error';
      default: return 'Unknown';
    }
  };

  // Handlers
  const handleStart = async () => {
    // Open the overlay while the click still counts as user activation:
    // window.open() after an await is blocked as an unsolicited pop-up.
    if (showLive) openOverlayWindow();
    // The server picks the location, under the app's audio directory rather
    // than /tmp, and tells us where it landed.
    const outputPath = await startRecording();
    setInFlightPath(outputPath);
  };

  const handleNew = () => {
    autoNavOnDone.current = false;
    reset();
  };

  // Refocus the overlay window if the user clicks the "Open overlay" link
  // in the recording-in-progress placeholder card. Cheaper than re-opening
  // the recording lifecycle.
  const handleFocusOverlay = () => {
    focusOverlayWindow();
  };

  return (
    <section className="record-view">
      {anonymise && state === 'recording' && <AnonymiseBanner />}

      <p className="record-kicker">Record meeting</p>

      {/* The stage — read at a glance from across a desk: state, the big
          monospace timer, and (while loading) real download progress. */}
      <header className="record-stage">
        <div className="record-stage__status">
          <RecordingIndicator state={state} />
          <span className="record-stage__label">{getStateLabel()}</span>
        </div>
        <div
          className={`record-stage__timer${state === 'idle' ? ' record-stage__timer--idle' : ''}`}
          aria-live="polite"
        >
          {formatElapsed(elapsedSec)}
        </div>

        <WarmupPanel />

        {state === 'error' && error && (
          <div className="record-stage__error-block">
            <p className="pipeline-error">
              {error.code === 'PERMISSION_DENIED'
                ? 'Screen Recording permission required.'
                : error.message}
            </p>
            {error.hint && <p className="pipeline-error pipeline-error--muted">{error.hint}</p>}
            {error.code === 'PERMISSION_DENIED' && (
              <p className="pipeline-error pipeline-error--muted">
                After granting permission, fully quit Stenopad (⌘Q) and reopen it.
              </p>
            )}
          </div>
        )}

        <div className="record-controls">
          {(state === 'idle' || state === 'error') && (
            <button
              data-testid="btn-start"
              className="record-btn record-btn--primary"
              onClick={() => {
                const store = useRecording.getState();
                store.setError(null);
                handleStart();
              }}
            >
              {state === 'error' ? 'Retry' : 'Start Recording'}
            </button>
          )}

          {(state === 'recording' || state === 'paused') && (
            <div className="record-overlay-hint" data-testid="record-overlay-hint">
              <p className="record-overlay-hint__text">
                Pause, Resume, Stop, and Finish controls are in the floating
                overlay window.
              </p>
              <button
                type="button"
                className="record-btn record-btn--secondary"
                onClick={handleFocusOverlay}
              >
                Focus overlay
              </button>
            </div>
          )}

          {state === 'stopped' && pipeline.state === 'idle' && (
            <button
              className="record-btn record-btn--primary"
              onClick={handleNew}
            >
              New Recording
            </button>
          )}

          {state === 'stopped' && pipeline.state !== 'idle' && pipeline.state !== 'done' && pipeline.state !== 'error' && (
            <div className="pipeline-status">
              {pipeline.state === 'creating_meeting' && (
                <p className="pipeline-status__message">Saving audio...</p>
              )}
              {pipeline.state === 'transcribing' && (
                <>
                  <p className="pipeline-status__message">Transcribing...</p>
                  <div className="pipeline-progress">
                    <div
                      className="pipeline-progress__bar"
                      style={{ width: `${pipeline.transcriptProgress}%` }}
                    />
                  </div>
                  <p className="pipeline-status__percent mono">{Math.round(pipeline.transcriptProgress)}%</p>
                </>
              )}
              {pipeline.state === 'anonymising' && (
                <p className="pipeline-status__message">Anonymising transcript...</p>
              )}
            </div>
          )}

          {state === 'stopped' && pipeline.state === 'done' && pipeline.meetingId && (
            <>
              <button
                className="record-btn record-btn--primary"
                onClick={() => navigate({ to: '/meeting/$id', params: { id: pipeline.meetingId! } })}
              >
                View meeting
              </button>
              <button
                className="record-btn record-btn--secondary"
                onClick={() => {
                  handleNew();
                  pipeline.reset();
                }}
              >
                New Recording
              </button>
            </>
          )}

          {state === 'stopped' && pipeline.state === 'error' && (
            <>
              <p className="pipeline-error">{pipeline.errorMessage}</p>
              <button
                className="record-btn record-btn--primary"
                onClick={() => {
                  if (wavPath) {
                    pipeline.reset();
                    pipeline.start(wavPath, settings.stt_engine_final, settings.language, anonymise);
                  }
                }}
              >
                Try again
              </button>
              <button
                className="record-btn record-btn--secondary"
                onClick={() => {
                  handleNew();
                  pipeline.reset();
                }}
              >
                New Recording
              </button>
            </>
          )}
        </div>
      </header>

      {/* Settings + previews — hidden during the active recording session.
          The overlay window owns the in-session UI, so we keep the main
          window focused on pre/post-session concerns. */}
      {state !== 'recording' && state !== 'paused' && (
        <div className="record-sections">
          <section className="record-section">
            <h3 className="record-section__title">Microphone Input</h3>
            <p className="record-section__description">
              Pick a specific input device (e.g. AirPods) or use the system default. macOS doesn't
              always honour Bluetooth mics via the default — select them here explicitly if levels stay
              flat.
            </p>
            <InputDevicePicker disabled={false} />
          </section>

          <section className="record-section">
            <h3 className="record-section__title">Audio Levels</h3>
            <div className="record-vu-meters">
              <VuMeter label="Microphone" value={mic} />
              <VuMeter label="System Audio" value={system} />
            </div>
          </section>

          <section className="record-section">
            <h3 className="record-section__title">Domain Glossary</h3>
            <p className="record-section__description">
              Add domain-specific terms, acronyms, or names to improve transcription accuracy.
            </p>
            <GlossaryInput glossary={glossary} onChange={setGlossary} />
          </section>

          <section className="record-section">
            <h3 className="record-section__title">Privacy Settings</h3>
            <div className="record-toggle">
              <label className="record-toggle__wrapper">
                <input
                  type="checkbox"
                  checked={anonymise}
                  onChange={toggleAnonymise}
                  className="record-toggle__input"
                />
                <span className="record-toggle__slider" />
                <span className="record-toggle__label">Anonymise this meeting</span>
              </label>
            </div>
            {anonymise && (
              <p className="record-toggle__hint">
                Person names will be redacted in the transcript and summary. The raw transcript will not be saved to disk.
              </p>
            )}
            <div className="record-toggle">
              <label className="record-toggle__wrapper">
                <input
                  type="checkbox"
                  checked={settings.enable_diarization}
                  onChange={(e) => updateSetting('enable_diarization', e.target.checked)}
                  className="record-toggle__input"
                />
                <span className="record-toggle__slider" />
                <span className="record-toggle__label">Enable diarization</span>
              </label>
            </div>
            {settings.enable_diarization && (
              <p className="record-toggle__hint">
                Splits the final transcript by speaker. Adds ~10-30s after Stop.
              </p>
            )}
            <div className="record-toggle">
              <label className="record-toggle__wrapper">
                <input
                  type="checkbox"
                  checked={showLive}
                  onChange={(e) => setShowLive(e.target.checked)}
                  className="record-toggle__input"
                />
                <span className="record-toggle__slider" />
                <span className="record-toggle__label">Show live transcript (Parakeet)</span>
              </label>
            </div>
            {showLive && (
              <p className="record-toggle__hint">
                Polls the growing audio file every 2.5 s and runs Parakeet on the latest window. Final transcript still uses your configured STT backend.
              </p>
            )}
          </section>

          <LiveTranscript />
        </div>
      )}

      {/* Keyboard Shortcuts Hint */}
      <div className="record-shortcuts mono">
        <span>⌘⇧R Start/Stop</span>
        <span>·</span>
        <span>⌘⇧P Pause/Resume</span>
      </div>
    </section>
  );
}
