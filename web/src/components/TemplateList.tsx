import { useTemplates } from '../state/templates';

export function TemplateList() {
  const { templates, selectedId, selectTemplate, duplicateTemplate, deleteTemplate, resetBuiltins } = useTemplates();

  const handleDelete = (id: string) => {
    if (window.confirm('Delete this template?')) {
      deleteTemplate(id);
    }
  };

  const handleResetBuiltins = () => {
    if (window.confirm('Reset all built-in templates to their original versions?')) {
      resetBuiltins();
    }
  };

  return (
    <div className="template-list">
      <div className="template-list__header">
        <button
          className="template-list__new-btn"
          onClick={() => {
            const name = window.prompt('Template name:');
            if (!name) return;
            const { createTemplate } = useTemplates.getState();
            createTemplate({
              name,
              description: 'Custom template',
              language: 'en',
              system_prompt: 'You are a precise meeting minute taker.\n\nTranscript:\n{{transcript}}',
              model_id: null,
              backend: null,
              is_builtin: false,
            });
          }}
        >
          + New template
        </button>
        <button className="template-list__reset-link" onClick={handleResetBuiltins}>
          Reset built-ins
        </button>
      </div>

      <div className="template-list__items">
        {templates.map((t) => (
          <div
            key={t.id}
            className={`template-list__item ${selectedId === t.id ? 'template-list__item--active' : ''}`}
            onClick={() => selectTemplate(t.id)}
          >
            <div className="template-list__item-content">
              <div className="template-list__item-name">{t.name}</div>
              <div className="template-list__item-description">{t.description}</div>
              <span className={`template-list__chip ${t.is_builtin ? 'template-list__chip--builtin' : 'template-list__chip--custom'}`}>
                {t.is_builtin ? 'Built-in' : 'Custom'}
              </span>
            </div>
            <div className="template-list__item-actions">
              <button
                className="template-list__action-btn"
                onClick={(e) => {
                  e.stopPropagation();
                  selectTemplate(t.id);
                }}
                title="Edit"
              >
                Edit
              </button>
              <button
                className="template-list__action-btn"
                onClick={(e) => {
                  e.stopPropagation();
                  duplicateTemplate(t.id);
                }}
                title="Duplicate"
              >
                Duplicate
              </button>
              <button
                className="template-list__action-btn template-list__action-btn--delete"
                onClick={(e) => {
                  e.stopPropagation();
                  handleDelete(t.id);
                }}
                title="Delete"
              >
                Delete
              </button>
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
