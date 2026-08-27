import { useState, useEffect } from 'react';
import { useTemplates } from '../state/templates';
import { Template } from '../types/template';

export function TemplateEditor() {
  const { templates, selectedId, updateTemplate } = useTemplates();
  const template = templates.find((t) => t.id === selectedId);

  const [draft, setDraft] = useState<Partial<Template> | null>(null);

  useEffect(() => {
    setDraft(template ? { ...template } : null);
  }, [template]);

  if (!template || !draft) {
    return (
      <div className="template-editor">
        <p className="template-editor__empty">Select a template to edit</p>
      </div>
    );
  }

  const hasChanges = JSON.stringify(draft) !== JSON.stringify(template);

  const handleSave = () => {
    updateTemplate(template.id, draft);
  };

  const handleDiscard = () => {
    setDraft({ ...template });
  };

  return (
    <div className="template-editor">
      <div className="template-editor__form">
        <div className="template-editor__field">
          <label className="template-editor__label">Name</label>
          <input
            type="text"
            value={draft.name || ''}
            onChange={(e) => setDraft({ ...draft, name: e.target.value })}
            className="template-editor__input"
          />
        </div>

        <div className="template-editor__field">
          <label className="template-editor__label">Description</label>
          <textarea
            value={draft.description || ''}
            onChange={(e) => setDraft({ ...draft, description: e.target.value })}
            rows={2}
            className="template-editor__textarea"
          />
        </div>

        <div className="template-editor__field">
          <label className="template-editor__label">Language</label>
          <select
            value={draft.language || 'en'}
            onChange={(e) => setDraft({ ...draft, language: e.target.value as 'en' | 'de' })}
            className="template-editor__select"
          >
            <option value="en">English</option>
            <option value="de">German</option>
          </select>
        </div>

        <div className="template-editor__field">
          <label className="template-editor__label">Backend override</label>
          <select
            value={draft.backend || ''}
            onChange={(e) => setDraft({ ...draft, backend: (e.target.value || null) as any })}
            className="template-editor__select"
          >
            <option value="">Inherit (settings default)</option>
            <option value="openai_compat">OpenAI-compatible</option>
            <option value="ollama">Ollama</option>
            <option value="mlx_lm">mlx-lm</option>
          </select>
        </div>

        <div className="template-editor__field">
          <label className="template-editor__label">Model override</label>
          <input
            type="text"
            value={draft.model_id || ''}
            onChange={(e) => setDraft({ ...draft, model_id: e.target.value || null })}
            placeholder="qwen3.5:9b"
            className="template-editor__input template-editor__input--mono"
          />
        </div>

        <div className="template-editor__field">
          <label className="template-editor__label">System prompt</label>
          <textarea
            value={draft.system_prompt || ''}
            onChange={(e) => setDraft({ ...draft, system_prompt: e.target.value })}
            rows={15}
            className="template-editor__textarea template-editor__textarea--mono"
          />
          <p className="template-editor__hint">
            Placeholders: <code>{'{'}{'{'} transcript {'}'}{'}'}</code>, <code>{'{'}{'{'} language {'}'}{'}'}</code>
          </p>
        </div>

        <div className="template-editor__actions">
          <button
            className="template-editor__save-btn"
            onClick={handleSave}
            disabled={!hasChanges}
          >
            Save
          </button>
          <button
            className="template-editor__discard-btn"
            onClick={handleDiscard}
            disabled={!hasChanges}
          >
            Discard
          </button>
        </div>
      </div>
    </div>
  );
}
