import { useState, useEffect } from 'react';
import type { SummaryEntry } from '../types/meeting';

interface TemplateOption {
  id: string;
  name: string;
  /**
   * Pre-resolved model for this template (template.model_id or, if absent,
   * the settings.default_small_model). Lets the SummaryView label the
   * "Default" option of the model picker accurately when the user changes
   * templates, without duplicating resolution logic on both sides.
   */
  resolvedModel?: string;
}

interface SummaryViewProps {
  summary: SummaryEntry | null;
  templates: TemplateOption[];
  /** Streaming tokens emitted while the LLM is generating. Optional. */
  streamingTokens?: string;
  /** True while a generate request is in flight. */
  isGenerating?: boolean;
  /** Inline error message from the last generate attempt. */
  errorMessage?: string | null;
  /** Triggered when the user clicks Summarise/Regenerate. */
  onGenerate?: (templateId: string, modelId: string) => void;
  /**
   * Installed Ollama model names (e.g. ["qwen3.5:4b", "qwen3.5:9b"]).
   * Empty when the backend is not Ollama or the list hasn't loaded yet.
   */
  installedModels?: string[];
  /**
   * Called when the user changes either the template or model selection.
   * Lets the parent clear any stale errorMessage/modelMissing state from a
   * previous attempt, so reconfiguring visibly dismisses old failures.
   */
  onSelectionChange?: () => void;
  /**
   * Pre-flight result: the configured LLM is not installed locally.
   * When set, the UI shows a pull-model card instead of (or alongside) the
   * generate controls. Prevents the §5.4 silent-failure path by catching the
   * MODEL_NOT_FOUND case before we ever fire ipc.summarize.
   */
  modelMissing?: { model_id: string; backend: 'ollama' | 'mlx_lm' } | null;
  /** Called when the user clicks the inline "Pull it now" button. */
  onPullModel?: () => Promise<void> | void;
  /** True while the pull is in flight; disables the button. */
  isPulling?: boolean;
  /**
   * Whether the meeting has a non-empty transcript to summarise. When false,
   * the Summarise button is disabled and an inline no-transcript card is
   * shown — without this guard the click handler silently no-ops (same UX
   * symptom as §5.4 but a distinct cause: parent's handleSummarise returns
   * early when transcript_words is empty). Defaults to true for callers that
   * never operate on transcript-less meetings.
   */
  hasTranscript?: boolean;
}

function renderMarkdown(content: string): JSX.Element[] {
  const lines = content.split('\n');
  const result: JSX.Element[] = [];
  let listItems: string[] = [];
  let listType: 'ul' | 'ol' | null = null;

  const flushList = () => {
    if (listItems.length > 0 && listType) {
      const ListTag = listType;
      result.push(
        <ListTag key={result.length}>
          {listItems.map((item, i) => (
            <li key={i} dangerouslySetInnerHTML={{ __html: processInlineMarkdown(item) }} />
          ))}
        </ListTag>
      );
      listItems = [];
      listType = null;
    }
  };

  const processInlineMarkdown = (text: string): string => {
    return text
      .replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>')
      .replace(/\*(.+?)\*/g, '<em>$1</em>')
      // The summariser writes empty sections as _None._ — underscore
      // emphasis, which used to reach the page as literal underscores. The
      // lookarounds keep snake_case identifiers out of it.
      .replace(/(?<![\w\\])_(?!\s)(.+?)(?<!\s)_(?![\w])/g, '<em>$1</em>')
      .replace(/`(.+?)`/g, '<code>$1</code>');
  };

  for (let i = 0; i < lines.length; i++) {
    const line = lines[i];

    if (line.startsWith('# ')) {
      flushList();
      result.push(<h1 key={result.length}>{line.slice(2)}</h1>);
    } else if (line.startsWith('## ')) {
      flushList();
      result.push(<h2 key={result.length}>{line.slice(3)}</h2>);
    } else if (line.startsWith('### ')) {
      flushList();
      result.push(<h3 key={result.length}>{line.slice(4)}</h3>);
    } else if (line.startsWith('- ')) {
      if (listType !== 'ul') {
        flushList();
        listType = 'ul';
      }
      listItems.push(line.slice(2));
    } else if (/^\d+\.\s/.test(line)) {
      if (listType !== 'ol') {
        flushList();
        listType = 'ol';
      }
      listItems.push(line.replace(/^\d+\.\s/, ''));
    } else if (line.trim()) {
      flushList();
      result.push(
        <p key={result.length} dangerouslySetInnerHTML={{ __html: processInlineMarkdown(line) }} />
      );
    } else {
      flushList();
    }
  }

  flushList();
  return result;
}

export function SummaryView({
  summary,
  templates,
  streamingTokens,
  isGenerating = false,
  errorMessage = null,
  onGenerate,
  modelMissing = null,
  onPullModel,
  isPulling = false,
  installedModels = [],
  onSelectionChange,
  hasTranscript = true,
}: SummaryViewProps) {
  // Default the dropdown to whatever template the existing summary used,
  // otherwise the first available template (typically standard-minutes).
  const [selectedId, setSelectedId] = useState<string>(
    summary?.template_id || templates[0]?.id || 'standard-minutes',
  );
  // Per-meeting model override. Empty string === "use template/settings default"
  // (i.e. fall through to defaultModel). Initialised from the last summary's
  // model if it's still installed, else stays empty so we follow defaultModel.
  const [selectedModel, setSelectedModel] = useState<string>(() => {
    const fromSummary = summary?.model_used;
    if (fromSummary && installedModels.includes(fromSummary)) return fromSummary;
    return '';
  });

  // Keep the dropdown in sync if templates load asynchronously after mount.
  useEffect(() => {
    if (!selectedId && templates.length > 0) {
      setSelectedId(templates[0].id);
    }
  }, [templates, selectedId]);

  // Resolve the "Default (xxx)" label from the currently-selected template.
  // Re-reads on every render so it tracks template changes; cheap because
  // `templates` is short (typically <10 entries).
  const defaultModel = templates.find((t) => t.id === selectedId)?.resolvedModel || '';
  // The model we'd send if the user clicked Summarise right now.
  const effectiveModel = selectedModel || defaultModel;

  const handleCopy = () => {
    if (summary) {
      navigator.clipboard.writeText(summary.content);
    }
  };

  const handleGenerate = () => {
    if (onGenerate && selectedId) {
      onGenerate(selectedId, effectiveModel);
    }
  };

  const hasGenerate = !!onGenerate && templates.length > 0;

  // No-transcript card: shown when the meeting has no transcript rows yet.
  // Without this, the Summarise button was enabled but the parent handler
  // returned silently (Meeting.tsx — empty transcript_words guard) — same
  // silent-failure UX §5.4 was meant to eliminate. Catches the case via a
  // visible card AND a disabled button.
  const noTranscriptCard = !hasTranscript ? (
    <div data-testid="no-transcript-card" className="model-missing-card">
      <p>
        No transcript yet. Record audio and let the pipeline finish, or
        re-transcribe an existing recording, before summarising.
      </p>
    </div>
  ) : null;

  // Pre-flight pull-model card. Surfaces BEFORE the user can click Summarise
  // — see §5.4 fix. Click handler is fire-and-forget; the parent (Meeting.tsx)
  // owns the actual ipc.ollamaPull call + isPulling state. mlx_lm models can't
  // be pulled through Ollama, so that backend gets manual-install guidance
  // instead of a Pull button.
  const modelMissingCard = modelMissing ? (
    <div data-testid="model-missing-card" className="model-missing-card">
      <p>
        Model <code>{modelMissing.model_id}</code> is not installed locally.
      </p>
      {modelMissing.backend === 'mlx_lm' ? (
        <p data-testid="mlx-install-hint">
          Install it manually from the Hugging Face hub (e.g.{' '}
          <code>huggingface-cli download {modelMissing.model_id}</code>), then try again.
        </p>
      ) : (
        <button
          data-testid="btn-pull-model"
          className="summary-toolbar-btn summary-toolbar-btn--primary"
          onClick={() => {
            if (onPullModel && !isPulling) {
              void onPullModel();
            }
          }}
          disabled={isPulling || !onPullModel}
        >
          {isPulling ? 'Pulling…' : 'Pull it now'}
        </button>
      )}
    </div>
  ) : null;

  // Build the model-dropdown option list. Always include the defaultModel even
  // if it's not in installedModels — that way the user sees what the template
  // pins, and the pre-flight model-missing card still has a chance to fire
  // and offer a Pull. Empty string === "use default" — represented as the
  // first option, labelled with the resolved default model name.
  const modelOptions = Array.from(
    new Set([defaultModel, ...installedModels].filter(Boolean)),
  );

  const controls = hasGenerate ? (
    <div className="summary-generate-controls">
      <select
        className="summary-template-select"
        value={selectedId}
        onChange={(e) => {
          setSelectedId(e.target.value);
          onSelectionChange?.();
        }}
        disabled={isGenerating}
        title="Summary template"
      >
        {templates.map((t) => (
          <option key={t.id} value={t.id}>
            {t.name}
          </option>
        ))}
      </select>
      {modelOptions.length > 0 && (
        <select
          data-testid="model-select"
          className="summary-template-select"
          value={selectedModel}
          onChange={(e) => {
            setSelectedModel(e.target.value);
            onSelectionChange?.();
          }}
          disabled={isGenerating}
          title="Model used for this summary (overrides template + settings default)"
        >
          <option value="">Default ({defaultModel || '—'})</option>
          {modelOptions.map((m) => (
            <option key={m} value={m}>
              {m}
            </option>
          ))}
        </select>
      )}
      <button
        data-testid="btn-summarise"
        className="summary-toolbar-btn summary-toolbar-btn--primary"
        onClick={handleGenerate}
        disabled={isGenerating || !selectedId || !hasTranscript}
        title={hasTranscript ? undefined : 'No transcript yet — record or transcribe first.'}
      >
        {isGenerating ? 'Summarising…' : summary ? 'Regenerate' : 'Summarise'}
      </button>
    </div>
  ) : null;

  if (!summary && !isGenerating) {
    return (
      <div className="summary-view summary-view--empty">
        <div className="empty-state">
          <p>No summary yet. Pick a template and click Summarise.</p>
        </div>
        {noTranscriptCard}
        {modelMissingCard}
        {controls}
        {errorMessage && <p data-testid="error-toast" className="pipeline-error">{errorMessage}</p>}
      </div>
    );
  }

  return (
    <div className="summary-view">
      {noTranscriptCard}
      {modelMissingCard}
      <div className="summary-toolbar">
        {controls}
        {summary && (
          <button className="summary-toolbar-btn" onClick={handleCopy} disabled={isGenerating}>
            Copy
          </button>
        )}
      </div>

      {isGenerating && streamingTokens ? (
        <div data-testid="summary-body" className="pipeline-summary-stream mono">{streamingTokens}</div>
      ) : summary ? (
        <div data-testid="summary-body" className="prose reading">{renderMarkdown(summary.content)}</div>
      ) : (
        <div className="empty-state">
          <p>Generating summary…</p>
        </div>
      )}

      {summary && !isGenerating && summary.model_used && (
        <div className="summary-footer">
          Generated by {summary.model_used}
          {summary.generated_at && (
            <> at {new Date(summary.generated_at).toLocaleString()}</>
          )}
        </div>
      )}

      {errorMessage && <p data-testid="error-toast" className="pipeline-error">{errorMessage}</p>}
    </div>
  );
}
