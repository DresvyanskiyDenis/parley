import { useEffect } from 'react';
import { TemplateList } from '../components/TemplateList';
import { TemplateEditor } from '../components/TemplateEditor';
import { useTemplates } from '../state/templates';
import '../styles/templates.css';

export default function Templates() {
  const loadFromBackend = useTemplates((s) => s.loadFromBackend);

  // Fetch the authoritative template set from the sidecar on mount, so the
  // page reflects what `reconcile_builtins()` left in the DB instead of the
  // stale hardcoded fallback in the store.
  useEffect(() => {
    void loadFromBackend();
  }, [loadFromBackend]);

  return (
    <section className="templates-view">
      <h1 className="templates-heading">Prompt templates</h1>

      <div className="templates-layout">
        <div className="templates-layout__list">
          <TemplateList />
        </div>
        <div className="templates-layout__editor">
          <TemplateEditor />
        </div>
      </div>
    </section>
  );
}
