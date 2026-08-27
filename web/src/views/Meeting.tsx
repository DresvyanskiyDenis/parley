import { useParams, useNavigate } from '@tanstack/react-router';
import { useEffect, useState, useRef } from 'react';
import { useLibrary } from '../state/library';
import { useTemplates } from '../state/templates';
import { usePipeline } from '../state/pipeline';
import { useSettings } from '../state/settings';
import { ipc } from '../lib/ipc';
import { SummaryView } from '../components/SummaryView';
import { TranscriptView } from '../components/TranscriptView';
import { AudioPlayer } from '../components/AudioPlayer';
import '../styles/meeting.css';

type Tab = 'summary' | 'transcript' | 'audio';

export default function Meeting() {
  const { id } = useParams({ strict: false });
  const navigate = useNavigate();
  const { meetingDetails, loadMeeting, updateTranscriptWord, setSpeakerLabel } = useLibrary();
  const templatesStore = useTemplates();
  const pipeline = usePipeline();
  const settings = useSettings((s) => s.settings);
  const [activeTab, setActiveTab] = useState<Tab>('summary');
  const [modelMissing, setModelMissing] = useState<{
    model_id: string;
    backend: 'ollama' | 'mlx_lm';
  } | null>(null);
  const [isPullingModel, setIsPullingModel] = useState(false);
  const [installedOllamaModels, setInstalledOllamaModels] = useState<string[]>([]);
  const [exportMenuOpen, setExportMenuOpen] = useState(false);
  const [rediarising, setRediarising] = useState(false);
  const [rediariseError, setRediariseError] = useState<string | null>(null);
  const [exportStatus, setExportStatus] = useState<{ type: 'success' | 'error'; message: string } | null>(null);
  const seekRef = useRef<((sec: number) => void) | undefined>(undefined);

  useEffect(() => {
    if (id) {
      loadMeeting(id);
    }
  }, [id, loadMeeting]);

  // Pull the authoritative template list from the sidecar on first mount so the
  // dropdown reflects what the user actually has saved (built-ins + custom).
  useEffect(() => {
    if (templatesStore.templates.length === 0 || templatesStore.templates.every((t) => t.is_builtin)) {
      templatesStore.loadFromBackend().catch(() => {
        // Fall back silently to whatever's already in the store.
      });
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Fetch installed Ollama models so the SummaryView can show a per-meeting
  // model picker. Silent-fail: if Ollama isn't reachable, the picker just
  // shows the resolved default and the pre-flight model-missing card handles
  // the unhappy path.
  useEffect(() => {
    if (settings.llm_backend !== 'ollama') {
      setInstalledOllamaModels([]);
      return;
    }
    ipc
      .ollamaListModels()
      .then((r) => setInstalledOllamaModels(r.models.map((m) => m.name)))
      .catch(() => setInstalledOllamaModels([]));
  }, [settings.llm_backend]);

  // When a summarise run completes for this meeting, reload to pick up the
  // new summary row and refresh the badges.
  useEffect(() => {
    if (pipeline.state === 'done' && pipeline.meetingId === id) {
      loadMeeting(id!, true);
      pipeline.reset();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [pipeline.state, pipeline.meetingId, id]);

  if (!id) {
    return (
      <section className="meeting-view meeting-view--empty">
        <p className="meeting-view-empty-text">No meeting selected.</p>
        <button
          className="meeting-view-empty-action"
          onClick={() => navigate({ to: '/library' })}
        >
          Go to Library
        </button>
      </section>
    );
  }

  const detail = meetingDetails[id];

  if (!detail) {
    return (
      <section className="meeting-view meeting-view--empty">
        <p className="meeting-view-empty-text">Loading…</p>
      </section>
    );
  }

  const handleJumpAudio = (seconds: number) => {
    if (seekRef.current) {
      seekRef.current(seconds);
    }
  };

  const handleWordEdit = (wordIndex: number, newText: string) => {
    updateTranscriptWord(id, wordIndex, newText);
  };

  const handleSpeakerLabelChange = (speakerId: string, label: string) => {
    setSpeakerLabel(id, speakerId, label);
  };

  // Pick the model the sidecar will actually use for summarise. The dropdown
  // exposes only template id/name, so we ask the Python sidecar (single source
  // of truth) which model maps to that template — or, when no per-template
  // override exists, fall back to the user's default_small_model setting.
  const resolveSummaryModel = (templateId: string): string => {
    const tpl = templatesStore.templates.find((t) => t.id === templateId);
    return tpl?.model_id || settings.default_small_model;
  };

  const handleSummarise = async (templateId: string, modelOverride: string) => {
    if (!id) return;
    const text = detail.transcript_words.map((w) => w.text).join(' ').trim();
    if (!text) return;

    // Pre-flight: catch MODEL_NOT_FOUND before firing summarize so the user
    // gets an actionable card instead of a cryptic error (§5.4 fix). We gate on
    // the LLM backends here — local STT/NER models are pre-loaded by the
    // prefetch path on app start. Honour per-template backend override: a
    // template can pin itself to Ollama even when the global default is mlx_lm
    // (and vice versa). Ollama models are pullable (kind 'ollama'); mlx_lm
    // models live in the HF cache (kind 'llm_mlx_lm') and need a manual install.
    setModelMissing(null);
    const tpl = templatesStore.templates.find((t) => t.id === templateId);
    const effectiveBackend = tpl?.backend ?? settings.llm_backend;
    // Resolution priority matches the Python side:
    //   request.model_id (inline picker) > template.model_id > settings.default_small_model
    const modelId = modelOverride || resolveSummaryModel(templateId);
    if (effectiveBackend === 'ollama' || effectiveBackend === 'mlx_lm') {
      const kind = effectiveBackend === 'ollama' ? 'ollama' : 'llm_mlx_lm';
      try {
        const r = await ipc.modelInstalled({ kind, model_id: modelId });
        if (!r.installed) {
          setModelMissing({ model_id: modelId, backend: effectiveBackend });
          return;
        }
      } catch (err) {
        // Pre-flight failure shouldn't block the user — fall through to the
        // actual summarise call, which will surface the error if any.
        console.warn('modelInstalled pre-flight failed:', err);
      }
    }

    // Only forward modelOverride (not the resolved fallback): the Python
    // handler reads `request.model_id or template.model_id or default_small_model`,
    // so passing the resolved value would clobber the template's intent if
    // the user picked "Default".
    pipeline.summarise(id, templateId, text, undefined, modelOverride || undefined);
  };

  const handlePullModel = async () => {
    if (!modelMissing || isPullingModel) return;
    setIsPullingModel(true);
    try {
      await ipc.ollamaPull({
        request_id: `pull-${Date.now()}`,
        model: modelMissing.model_id,
      });
      // After pull completes, clear the missing-state so the user can hit
      // Summarise. We don't auto-fire summarise — explicit click is clearer.
      setModelMissing(null);
    } catch (err) {
      console.error('Ollama pull failed:', err);
    } finally {
      setIsPullingModel(false);
    }
  };

  // Diarisation is the one stage worth re-running on its own: it is the
  // slowest, the least reliable, and the only one whose result the user can
  // judge at a glance. Everything it needs is already on disk.
  const handleRediarise = async () => {
    if (!id || !detail?.audio_path) return;
    setRediarising(true);
    setRediariseError(null);
    try {
      const stamp = Date.now();
      const diar = await ipc.diarize({
        job_id: `rediarize-${stamp}`,
        audio_path: detail.audio_path,
        meeting_id: id,
      });
      // meeting_id set: unlike the recording pipeline there is no anonymise
      // step waiting to write the redacted version, so align persists here.
      await ipc.align({
        job_id: `realign-${stamp}`,
        words: detail.transcript_words,
        segments: diar.segments,
        meeting_id: id,
      });
      await loadMeeting(id, true);
    } catch (error) {
      setRediariseError(error instanceof Error ? error.message : String(error));
    } finally {
      setRediarising(false);
    }
  };

  const handleExport = async (format: 'txt' | 'json' | 'docx') => {
    if (!id) return;
    setExportStatus(null);
    setExportMenuOpen(false);
    try {
      const result = await ipc.export({ meeting_id: id, format });
      setExportStatus({ type: 'success', message: `Exported to ${result.path}` });
      setTimeout(() => setExportStatus(null), 5000);
    } catch (err) {
      const message = err instanceof Error ? err.message : 'Export failed';
      setExportStatus({ type: 'error', message });
      setTimeout(() => setExportStatus(null), 5000);
    }
  };

  const templateOptions = templatesStore.templates.map((t) => ({
    id: t.id,
    name: t.name,
    // Pre-resolve so SummaryView can label the "Default (…)" option per template.
    resolvedModel: t.model_id || settings.default_small_model,
  }));
  const isSummarising = pipeline.state === 'summarising' && pipeline.meetingId === id;
  const summariseError =
    pipeline.state === 'error' && pipeline.meetingId === id ? pipeline.errorMessage : null;

  const formatDuration = (seconds: number): string => {
    // Older rows carry no duration. "0m" would read as a zero-length
    // recording; an em dash reads as what it is — unknown.
    if (!seconds) {
      return '—';
    }
    const hours = Math.floor(seconds / 3600);
    const minutes = Math.floor((seconds % 3600) / 60);
    if (hours > 0) {
      return `${hours}h ${minutes}m`;
    }
    if (minutes > 0) {
      return `${minutes}m`;
    }
    return `${Math.round(seconds)}s`;
  };

  const formatDate = (dateStr: string): string => {
    const date = new Date(dateStr);
    return date.toLocaleDateString('en-US', {
      month: 'long',
      day: 'numeric',
      year: 'numeric',
    });
  };

  return (
    <section className="meeting-view">
      <div className="meeting-breadcrumb">
        <button onClick={() => navigate({ to: '/library' })} className="breadcrumb-link">
          Library
        </button>
        <span className="breadcrumb-separator">/</span>
        <span className="breadcrumb-current">{detail.meeting.title}</span>
      </div>

      <div className="meeting-layout">
        <div className="meeting-content">
          <div className="meeting-tabs">
            <button
              className={`meeting-tab ${activeTab === 'summary' ? 'active' : ''}`}
              onClick={() => setActiveTab('summary')}
            >
              Summary
            </button>
            <button
              className={`meeting-tab ${activeTab === 'transcript' ? 'active' : ''}`}
              onClick={() => setActiveTab('transcript')}
            >
              Transcript
            </button>
            <button
              className={`meeting-tab ${activeTab === 'audio' ? 'active' : ''}`}
              onClick={() => setActiveTab('audio')}
            >
              Audio
            </button>
          </div>

          <div className="meeting-tab-content">
            {activeTab === 'summary' && (
              <SummaryView
                summary={detail.summaries[0] || null}
                templates={templateOptions}
                streamingTokens={isSummarising ? pipeline.summaryTokens : undefined}
                isGenerating={isSummarising}
                errorMessage={summariseError}
                onGenerate={handleSummarise}
                hasTranscript={detail.transcript_words.length > 0}
                modelMissing={modelMissing}
                onPullModel={handlePullModel}
                isPulling={isPullingModel}
                installedModels={installedOllamaModels}
                onSelectionChange={() => {
                  // User reconfigured — dismiss any stale error from a prior
                  // attempt so the toast doesn't contradict the new picker
                  // selection. modelMissing card is also cleared since the
                  // user may have picked an installed model.
                  if (pipeline.state === 'error' && pipeline.meetingId === id) {
                    pipeline.reset();
                  }
                  setModelMissing(null);
                }}
              />
            )}
            {activeTab === 'transcript' && (
              <div data-testid="transcript-final">
                <TranscriptView
                  words={detail.transcript_words}
                  speakers={detail.speakers}
                  onWordEdit={handleWordEdit}
                  onJumpAudio={handleJumpAudio}
                  onSpeakerLabelChange={handleSpeakerLabelChange}
                />
              </div>
            )}
            {activeTab === 'audio' && <AudioPlayer src={detail.audio_url} seekRef={seekRef} />}
          </div>
        </div>

        <details className="meeting-metadata" open>
          <summary>Meeting Details</summary>

          <div className="metadata-row">
            <span className="metadata-label">Date</span>
            <span className="metadata-value">{formatDate(detail.meeting.created_at)}</span>
          </div>

          <div className="metadata-row">
            <span className="metadata-label">Duration</span>
            <span className="metadata-value">
              {formatDuration(detail.meeting.duration_seconds)}
            </span>
          </div>

          {detail.summaries[0]?.model_used && (
            <div className="metadata-row">
              <span className="metadata-label">Model</span>
              <span className="metadata-value">{detail.summaries[0].model_used}</span>
            </div>
          )}

          {detail.meeting.is_anonymised && (
            <div className="metadata-row">
              <span className="metadata-label">Status</span>
              <span className="metadata-value metadata-anonymised">Anonymised</span>
            </div>
          )}

          <div className="metadata-section">
            <h4 className="metadata-section-title">Speakers</h4>
            <ul className="metadata-speakers-list">
              {detail.speakers.map((speaker) => (
                <li key={speaker.id} className="metadata-speaker">
                  {speaker.label || speaker.id}
                </li>
              ))}
            </ul>
            {detail.speakers.length === 0 && (
              <p className="metadata-speakers-empty">Not diarised yet.</p>
            )}
            <button
              className="metadata-rediarise"
              onClick={handleRediarise}
              disabled={rediarising || !detail.audio_path || detail.transcript_words.length === 0}
              data-testid="rediarise-button"
            >
              {rediarising
                ? 'Detecting speakers…'
                : detail.speakers.length > 0
                  ? 'Re-run diarisation'
                  : 'Run diarisation'}
            </button>
            {rediariseError && (
              <p className="metadata-rediarise-error">{rediariseError}</p>
            )}
          </div>

          <div className="metadata-section">
            <h4 className="metadata-section-title">Export</h4>
            <div className="export-controls">
              <button
                className="export-button"
                onClick={() => setExportMenuOpen(!exportMenuOpen)}
                disabled={detail.transcript_words.length === 0 && !detail.summaries[0]}
                data-testid="export-button"
              >
                Export
              </button>
              {exportMenuOpen && (
                <div className="export-menu" data-testid="export-menu">
                  <button
                    className="export-menu-item"
                    onClick={() => handleExport('txt')}
                    data-testid="export-txt"
                  >
                    Text
                  </button>
                  <button
                    className="export-menu-item"
                    onClick={() => handleExport('docx')}
                    data-testid="export-docx"
                  >
                    DOCX
                  </button>
                  <button
                    className="export-menu-item"
                    onClick={() => handleExport('json')}
                    data-testid="export-json"
                  >
                    JSON
                  </button>
                </div>
              )}
              {exportStatus && (
                <div
                  className={`export-status export-status--${exportStatus.type}`}
                  data-testid="export-status"
                >
                  {exportStatus.message}
                </div>
              )}
            </div>
          </div>
        </details>
      </div>
    </section>
  );
}
