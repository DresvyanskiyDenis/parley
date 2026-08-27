import { create } from 'zustand';
import { ipc } from '../lib/ipc';
import { Template } from '../types/template';

interface TemplatesState {
  templates: Template[];
  selectedId: string | null;
  loading: boolean;
  error: string | null;
  /** Populate from the backend (single source of truth — built-ins live in
   *  src/stenopad/templates/defaults/*.md and are reconciled at sidecar
   *  boot via reconcile_builtins()). */
  loadFromBackend: () => Promise<void>;
  selectTemplate: (id: string) => void;
  createTemplate: (t: Omit<Template, 'id'>) => Promise<void>;
  updateTemplate: (id: string, patch: Partial<Template>) => Promise<void>;
  deleteTemplate: (id: string) => Promise<void>;
  duplicateTemplate: (id: string) => Promise<void>;
  resetBuiltins: () => Promise<void>;
}

// The store starts EMPTY. The Python sidecar is the single source of truth
// for templates (built-ins live in src/stenopad/templates/defaults/*.md and
// are reconciled into the DB on boot). Views call loadFromBackend() on mount
// to populate. Previously the store was seeded with a hardcoded
// BUILTIN_TEMPLATES list (5 entries) that drifted out of sync with Python's
// defaults (2 entries) — users saw 6 templates in the dropdown briefly,
// then the list shrank once the backend responded.
const INITIAL_TEMPLATES: Template[] = [];

export const useTemplates = create<TemplatesState>((set, get) => ({
  templates: INITIAL_TEMPLATES,
  selectedId: null,
  loading: false,
  error: null,

  loadFromBackend: async () => {
    set({ loading: true, error: null });
    try {
      const resp = await ipc.listTemplates();
      const templates = resp.templates as Template[];
      set({
        templates,
        loading: false,
        selectedId: templates[0]?.id ?? null,
      });
    } catch (err) {
      const message = err instanceof Error ? err.message : String(err);
      set({ loading: false, error: message });
    }
  },

  selectTemplate: (id) => set({ selectedId: id }),

  createTemplate: async (t) => {
    const id = `custom-${Date.now()}-${Math.random().toString(36).substring(2, 9)}`;
    const tpl: Template = { ...t, id };
    try {
      await ipc.saveTemplate({ template: tpl });
      set((state) => ({
        templates: [...state.templates, tpl],
        selectedId: id,
      }));
    } catch (err) {
      const message = err instanceof Error ? err.message : String(err);
      set({ error: message });
    }
  },

  updateTemplate: async (id, patch) => {
    const template = get().templates.find((t) => t.id === id);
    if (!template) return;
    if (template.is_builtin) {
      console.warn('Cannot update built-in template');
      return;
    }
    const merged = { ...template, ...patch };
    try {
      await ipc.saveTemplate({ template: merged });
      set((state) => ({
        templates: state.templates.map((t) => (t.id === id ? merged : t)),
      }));
    } catch (err) {
      const message = err instanceof Error ? err.message : String(err);
      set({ error: message });
    }
  },

  deleteTemplate: async (id) => {
    const template = get().templates.find((t) => t.id === id);
    if (!template) return;
    if (template.is_builtin) {
      console.warn('Cannot delete built-in template');
      return;
    }
    try {
      await ipc.deleteTemplate({ template_id: id });
      set((state) => {
        const filtered = state.templates.filter((t) => t.id !== id);
        return {
          templates: filtered,
          selectedId:
            state.selectedId === id ? filtered[0]?.id || null : state.selectedId,
        };
      });
    } catch (err) {
      const message = err instanceof Error ? err.message : String(err);
      set({ error: message });
    }
  },

  duplicateTemplate: async (id) => {
    const template = get().templates.find((t) => t.id === id);
    if (!template) return;
    const newId = `custom-${Date.now()}-${Math.random().toString(36).substring(2, 9)}`;
    const copy: Template = {
      ...template,
      id: newId,
      name: `${template.name} (copy)`,
      is_builtin: false,
    };
    try {
      await ipc.saveTemplate({ template: copy });
      set((state) => ({
        templates: [...state.templates, copy],
        selectedId: newId,
      }));
    } catch (err) {
      const message = err instanceof Error ? err.message : String(err);
      set({ error: message });
    }
  },

  resetBuiltins: async () => {
    try {
      await ipc.resetTemplates();
      // Re-fetch from backend so we get the authoritative list (2 built-ins
      // per current defaults/, plus any custom templates the user has saved).
      await get().loadFromBackend();
    } catch (err) {
      const message = err instanceof Error ? err.message : String(err);
      set({ error: message });
    }
  },
}));
