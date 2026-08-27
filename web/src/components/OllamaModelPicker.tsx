import { useEffect, useState, FormEvent } from 'react';
import { listen } from '../lib/transport';
import { ipc } from '../lib/ipc';
import { useDownloads, HfKind } from '../state/downloads';
import { useSettings } from '../state/settings';
import '../styles/ollama-model-picker.css';

interface OllamaModel {
  name: string;
  size?: number;
  modified_at?: string;
}

interface PullProgress {
  status: string;
  completed?: number;
  total?: number;
}

// ML-side models (mlx-whisper, parakeet-mlx, pyannote, gliner) and the
// summariser's GGUF — these live in the HuggingFace cache, not Ollama. The
// shipped app carries no weights at all, so this panel is what turns a
// fresh install into a working one. `approxBytes` drives both the per-row
// size badge and the "Download all" total, so the two numbers can never
// drift apart.
interface MlModelKind {
  id: HfKind;
  label: string;
  description: string;
  approxBytes: number;
  /** True when approxBytes is an estimate rather than a published figure —
   *  shown with a footnote instead of asserted as fact. */
  estimated?: boolean;
}

const ML_MODELS: MlModelKind[] = [
  {
    id: 'stt_whisper',
    label: 'Whisper STT',
    description: 'mlx-whisper-large-v3 — primary speech-to-text model.',
    approxBytes: 3_000_000_000,
  },
  {
    id: 'stt_parakeet',
    label: 'Parakeet STT',
    description: 'NVIDIA Parakeet TDT 0.6B (mlx) — used for the live transcript.',
    approxBytes: 600_000_000,
  },
  {
    id: 'diarization',
    label: 'Pyannote diarization',
    description: 'Speaker separation. Requires a HuggingFace token for pyannote/* models.',
    approxBytes: 100_000_000,
    estimated: true,
  },
  {
    id: 'ner',
    label: 'GLiNER NER',
    description: 'Person-name detection for anonymisation.',
    approxBytes: 250_000_000,
  },
  {
    id: 'llm',
    label: 'Summariser LLM',
    description: "Qwen3.5-4B GGUF — served by the app's own llama-server.",
    approxBytes: 2_800_000_000,
  },
];

const TOTAL_APPROX_BYTES = ML_MODELS.reduce((sum, m) => sum + m.approxBytes, 0);
const HAS_ESTIMATE = ML_MODELS.some((m) => m.estimated);

function formatBytes(n: number): string {
  if (n >= 1e9) return `${(n / 1e9).toFixed(1)} GB`;
  if (n >= 1e6) return `${(n / 1e6).toFixed(1)} MB`;
  if (n >= 1e3) return `${(n / 1e3).toFixed(0)} KB`;
  return `${n} B`;
}

function statusLabel(status: string | undefined): string {
  switch (status) {
    case 'starting':
      return 'Starting…';
    case 'resolved-from-cache':
      return 'Loading from cache…';
    case 'downloading':
      return 'Downloading…';
    default:
      return status || 'Working…';
  }
}

// Shared progress treatment for both the ML-model rows and ad-hoc Ollama
// pulls. Determinate bar with a byte fraction when total is known;
// otherwise a static (non-animated) indeterminate bar plus ticking elapsed
// seconds — never a bare spinner. See docs/DESIGN.md structural rule 4.
function ProgressRow({
  completed,
  total,
  status,
  elapsedSeconds,
}: {
  completed?: number | null;
  total?: number | null;
  status?: string;
  elapsedSeconds?: number | null;
}) {
  const determinate = total != null && completed != null && total > 0;
  return (
    <div className="ollama-picker__progress">
      {determinate ? (
        <div className="ollama-picker__progress-bar">
          <div
            className="ollama-picker__progress-fill"
            style={{ width: `${Math.min(100, (completed! / total!) * 100)}%` }}
          />
        </div>
      ) : (
        <div className="ollama-picker__progress-bar ollama-picker__progress-bar--indet" />
      )}
      <span className="ollama-picker__progress-text">
        {determinate ? (
          <span className="mono">
            {formatBytes(completed!)} / {formatBytes(total!)}
          </span>
        ) : (
          <>
            {statusLabel(status)}
            {elapsedSeconds != null && <span className="mono"> · {elapsedSeconds}s</span>}
          </>
        )}
      </span>
    </div>
  );
}

export function OllamaModelPicker() {
  const { settings } = useSettings();
  const { hfStatus, hfProgress, setHfStatus, setHfProgress } = useDownloads();
  const [installedModels, setInstalledModels] = useState<OllamaModel[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  // Keyed by model name (one active pull per model is enough).
  const [pulling, setPulling] = useState<
    Map<string, { requestId: string; startedAt: number; progress: PullProgress }>
  >(new Map());
  const [pullInput, setPullInput] = useState('');
  const [mlError, setMlError] = useState<Map<HfKind, string>>(new Map());
  const [bulkRunning, setBulkRunning] = useState(false);
  // Disk-truth size once confirmed installed, keyed by kind — overrides the
  // approximate badge with the real cached size.
  const [diskSize, setDiskSize] = useState<Map<HfKind, number | null>>(new Map());
  // When a kind entered an indeterminate "loading" state, so we can show
  // elapsed seconds instead of a bare spinner.
  const [loadStartedAt, setLoadStartedAt] = useState<Map<HfKind, number>>(new Map());
  const [nowTick, setNowTick] = useState(() => Date.now());

  const loadInstalledModels = async () => {
    setLoading(true);
    setError(null);
    try {
      const response = await ipc.ollamaListModels();
      setInstalledModels(response.models as OllamaModel[]);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load Ollama models');
    } finally {
      setLoading(false);
    }
  };

  const checkHfDiskTruth = async () => {
    const kinds: HfKind[] = ['stt_whisper', 'stt_parakeet', 'diarization', 'ner', 'llm'];
    for (const kind of kinds) {
      setHfStatus(kind, 'checking');
      try {
        const r = await ipc.modelInstalled({ kind });
        setHfStatus(kind, r.installed ? 'ok' : 'idle');
        setDiskSize((prev) => new Map(prev).set(kind, r.installed ? r.size_bytes ?? null : null));
      } catch {
        setHfStatus(kind, 'idle');
      }
    }
  };

  useEffect(() => {
    (async () => {
      await loadInstalledModels();
      await checkHfDiskTruth();
    })();
  }, []);

  // Re-check HF models when llm_backend toggles (the picker unmounts/remounts
  // in the shipped app, since Settings only renders it for 'ollama', but this
  // keeps disk-truth correct for any host that reuses the component).
  useEffect(() => {
    checkHfDiskTruth();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [settings.llm_backend]);

  // Map request_id -> model_name so the listener can update the right row.
  const requestToModel = useState<Map<string, string>>(new Map())[0];

  useEffect(() => {
    const unlistenProgress = listen<{ type: string; [k: string]: unknown }>('ml-progress', (data) => {
      if (data.type === 'ollama_pull_progress') {
        const modelName = requestToModel.get(data.request_id as string);
        if (!modelName) return;
        setPulling((prev) => {
          const newMap = new Map(prev);
          const existing = newMap.get(modelName);
          newMap.set(modelName, {
            requestId: data.request_id as string,
            startedAt: existing?.startedAt ?? Date.now(),
            progress: {
              status: data.status as string,
              completed: (data.completed as number | undefined) ?? undefined,
              total: (data.total as number | undefined) ?? undefined,
            },
          });
          return newMap;
        });
      } else if (data.type === 'prefetch_model_progress') {
        const kind = data.kind as HfKind;
        const status = (data.status as string) || 'downloading';
        setHfProgress(kind, {
          completed: (data.completed as number | null) ?? null,
          total: (data.total as number | null) ?? null,
          status,
        });
        if (status === 'done') {
          setHfStatus(kind, 'ok');
          setLoadStartedAt((prev) => {
            const m = new Map(prev);
            m.delete(kind);
            return m;
          });
        } else if (
          status === 'starting' ||
          status === 'loading' ||
          status === 'downloading' ||
          status === 'resolved-from-cache'
        ) {
          // A cache-hit still emits no bytes — it must visibly be doing
          // something rather than sitting on the previous state.
          setHfStatus(kind, 'loading');
          setLoadStartedAt((prev) => (prev.has(kind) ? prev : new Map(prev).set(kind, Date.now())));
        }
      }
    });

    return () => {
      unlistenProgress.then((fn) => fn());
    };
  }, [requestToModel, setHfProgress, setHfStatus]);

  // Tick once a second, but only while something is actually in an
  // indeterminate download — a ticking number is information, not a
  // decorative infinite animation.
  useEffect(() => {
    const anyIndeterminateLoading =
      ML_MODELS.some((m) => {
        const st = hfStatus[m.id] ?? 'idle';
        const p = hfProgress[m.id];
        return st === 'loading' && (!p || p.total == null);
      }) ||
      Array.from(pulling.values()).some((p) => p.progress.total == null);
    if (!anyIndeterminateLoading) return;
    const id = window.setInterval(() => setNowTick(Date.now()), 1000);
    return () => window.clearInterval(id);
  }, [hfStatus, hfProgress, pulling]);

  const elapsedFor = (kind: HfKind): number | null => {
    const start = loadStartedAt.get(kind);
    if (start == null) return null;
    return Math.max(0, Math.floor((nowTick - start) / 1000));
  };

  const handlePull = async (modelName: string): Promise<void> => {
    const requestId = `pull-${Date.now()}-${modelName.replace(/[^a-z0-9]/gi, '')}`;
    requestToModel.set(requestId, modelName);
    setPulling((prev) =>
      new Map(prev).set(modelName, { requestId, startedAt: Date.now(), progress: { status: 'starting' } }),
    );
    try {
      // Resolves only when ollama_pull_complete is sent by the sidecar.
      await ipc.ollamaPull({ request_id: requestId, model: modelName });
      await loadInstalledModels();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to pull model');
    } finally {
      requestToModel.delete(requestId);
      setPulling((prev) => {
        const newMap = new Map(prev);
        newMap.delete(modelName);
        return newMap;
      });
    }
  };

  const handlePullSubmit = (e: FormEvent) => {
    e.preventDefault();
    const name = pullInput.trim();
    if (!name || pulling.has(name)) return;
    setPullInput('');
    void handlePull(name);
  };

  const handlePrefetch = async (kind: HfKind): Promise<void> => {
    setHfStatus(kind, 'loading');
    setLoadStartedAt((prev) => new Map(prev).set(kind, Date.now()));
    setMlError((prev) => {
      const m = new Map(prev);
      m.delete(kind);
      return m;
    });
    try {
      const result = await ipc.prefetchModel({
        request_id: `prefetch-${Date.now()}-${kind}`,
        kind,
      });
      if (result.ok) {
        setHfStatus(kind, 'ok');
        // Belt-and-suspenders: confirm disk-truth.
        try {
          const r = await ipc.modelInstalled({ kind });
          setHfStatus(kind, r.installed ? 'ok' : 'idle');
          setDiskSize((prev) => new Map(prev).set(kind, r.installed ? r.size_bytes ?? null : null));
        } catch {
          // Ignore disk-check errors after successful prefetch.
        }
      } else {
        setHfStatus(kind, 'error');
        setMlError((prev) => new Map(prev).set(kind, result.message || 'Unknown error'));
      }
    } catch (err) {
      setHfStatus(kind, 'error');
      setMlError((prev) => new Map(prev).set(kind, err instanceof Error ? err.message : String(err)));
    } finally {
      setLoadStartedAt((prev) => {
        const m = new Map(prev);
        m.delete(kind);
        return m;
      });
    }
  };

  const handleRecheck = async (kind: HfKind): Promise<void> => {
    setHfStatus(kind, 'checking');
    try {
      const r = await ipc.modelInstalled({ kind });
      setHfStatus(kind, r.installed ? 'ok' : 'idle');
      setDiskSize((prev) => new Map(prev).set(kind, r.installed ? r.size_bytes ?? null : null));
    } catch {
      setHfStatus(kind, 'idle');
    }
  };

  const handleDownloadAll = async (): Promise<void> => {
    setBulkRunning(true);
    try {
      await Promise.all(ML_MODELS.map((m) => handlePrefetch(m.id)));
    } finally {
      setBulkRunning(false);
    }
  };

  return (
    <div className="ollama-picker">
      <div className="ollama-picker__intro">
        <h3 className="ollama-picker__heading">Get everything running locally</h3>
        <p className="ollama-picker__intro-text">
          Stenopad ships with no model weights. Speech-to-text, diarization, anonymisation and the
          summariser download once into your Hugging Face cache — either as each is first used, or
          all at once here.
        </p>
      </div>

      {error && (
        <div className="ollama-picker__error">
          <strong>Error:</strong> {error}
        </div>
      )}

      <section className="ollama-picker__section">
        <div className="ollama-picker__header">
          <h4 className="ollama-picker__section-title">ML models</h4>
          <span className="ollama-picker__bulk-total mono">
            ~{formatBytes(TOTAL_APPROX_BYTES)} total{HAS_ESTIMATE ? '*' : ''}
          </span>
          <button className="ollama-picker__bulk-btn" onClick={handleDownloadAll} disabled={bulkRunning}>
            {bulkRunning ? 'Downloading…' : 'Download all models'}
          </button>
        </div>
        <ul className="ollama-picker__model-list">
          {ML_MODELS.map((m) => {
            const status = hfStatus[m.id] ?? 'idle';
            const errMsg = mlError.get(m.id);
            const progress = hfProgress[m.id];
            const disk = diskSize.get(m.id);
            const sizeText =
              disk != null
                ? formatBytes(disk)
                : `~${formatBytes(m.approxBytes)}${m.estimated ? '*' : ''}`;
            return (
              <li key={m.id} className="ollama-picker__model-item">
                <div className="ollama-picker__model-meta">
                  <div className="ollama-picker__model-heading">
                    <strong className="ollama-picker__model-name">{m.label}</strong>
                    <span className="ollama-picker__model-size mono">{sizeText}</span>
                  </div>
                  <span className="ollama-picker__model-desc">{m.description}</span>
                  {errMsg && <span className="ollama-picker__model-err">{errMsg}</span>}
                </div>
                {status === 'checking' ? (
                  <span className="ollama-picker__checking-badge">Checking…</span>
                ) : status === 'loading' ? (
                  <ProgressRow
                    completed={progress?.completed}
                    total={progress?.total}
                    status={progress?.status}
                    elapsedSeconds={elapsedFor(m.id)}
                  />
                ) : status === 'ok' ? (
                  <div className="ollama-picker__ok-group">
                    <span className="ollama-picker__installed-badge">Installed</span>
                    <button
                      className="ollama-picker__recheck-btn"
                      onClick={() => handleRecheck(m.id)}
                      title="Re-check disk status"
                    >
                      Re-check
                    </button>
                  </div>
                ) : status === 'error' ? (
                  <button className="ollama-picker__pull-btn" onClick={() => handlePrefetch(m.id)}>
                    Retry
                  </button>
                ) : (
                  <button className="ollama-picker__pull-btn" onClick={() => handlePrefetch(m.id)}>
                    Download
                  </button>
                )}
              </li>
            );
          })}
        </ul>
        {HAS_ESTIMATE && (
          <p className="ollama-picker__footnote">* estimated — confirmed against disk once installed.</p>
        )}
      </section>

      <section className="ollama-picker__section">
        <h4 className="ollama-picker__section-title">Ollama models</h4>
        {loading ? (
          <p className="ollama-picker__empty">Loading…</p>
        ) : installedModels.length === 0 ? (
          <p className="ollama-picker__empty">No Ollama models installed yet.</p>
        ) : (
          <table className="ollama-picker__table">
            <thead>
              <tr>
                <th>Name</th>
                <th>Size</th>
                <th>Modified</th>
              </tr>
            </thead>
            <tbody>
              {installedModels.map((model) => (
                <tr key={model.name}>
                  <td>
                    <code>{model.name}</code>
                  </td>
                  <td className="mono">{model.size ? formatBytes(model.size) : '—'}</td>
                  <td>
                    {model.modified_at ? new Date(model.modified_at).toLocaleDateString() : '—'}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}

        <form className="ollama-picker__pull-form" onSubmit={handlePullSubmit}>
          <input
            type="text"
            className="ollama-picker__pull-input mono"
            placeholder="Pull a model by tag, e.g. qwen3:8b"
            value={pullInput}
            onChange={(e) => setPullInput(e.target.value)}
            aria-label="Ollama model tag to pull"
          />
          <button type="submit" className="ollama-picker__pull-btn" disabled={!pullInput.trim()}>
            Pull
          </button>
        </form>

        {Array.from(pulling.entries()).map(([name, { progress, startedAt }]) => (
          <div key={name} className="ollama-picker__pull-status">
            <code className="ollama-picker__pull-status-name">{name}</code>
            <ProgressRow
              completed={progress.completed}
              total={progress.total}
              status={progress.status}
              elapsedSeconds={
                progress.total == null ? Math.max(0, Math.floor((nowTick - startedAt) / 1000)) : null
              }
            />
          </div>
        ))}
      </section>
    </div>
  );
}
