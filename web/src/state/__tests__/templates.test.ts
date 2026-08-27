import { describe, it, expect, beforeEach, vi } from 'vitest';

const { mockIpc } = vi.hoisted(() => ({
  mockIpc: {
    listTemplates: vi.fn(),
    saveTemplate: vi.fn(),
    deleteTemplate: vi.fn(),
    resetTemplates: vi.fn(),
  },
}));

vi.mock('../../lib/ipc', () => ({ ipc: mockIpc }));

import { useTemplates } from '../templates';

const builtinFromBackend = [
  {
    id: 'standard-minutes',
    name: 'Standard minutes',
    description: 'Default',
    language: 'en',
    system_prompt: 'standard',
    model_id: null,
    backend: null,
    is_builtin: true,
  },
  {
    id: 'action-items-only',
    name: 'Action items only',
    description: 'Default',
    language: 'en',
    system_prompt: 'actions',
    model_id: null,
    backend: null,
    is_builtin: true,
  },
];

describe('templates store', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mockIpc.listTemplates.mockResolvedValue({ templates: builtinFromBackend });
    mockIpc.saveTemplate.mockResolvedValue({ template_id: 'saved' });
    mockIpc.deleteTemplate.mockResolvedValue({ template_id: 'deleted' });
    mockIpc.resetTemplates.mockResolvedValue({ count: 2 });
  });

  it('starts with an empty templates list', () => {
    const { templates, selectedId } = useTemplates.getState();
    expect(templates).toEqual([]);
    expect(selectedId).toBeNull();
  });

  it('populates templates and selects first after loadFromBackend', async () => {
    await useTemplates.getState().loadFromBackend();
    const { templates, selectedId } = useTemplates.getState();
    expect(templates).toHaveLength(2);
    expect(selectedId).toBe('standard-minutes');
    expect(mockIpc.listTemplates).toHaveBeenCalled();
  });

  describe('loadFromBackend', () => {
    it('replaces the in-memory list with the backend response', async () => {
      await useTemplates.getState().loadFromBackend();
      const { templates } = useTemplates.getState();
      expect(templates).toHaveLength(2);
      expect(templates.map((t) => t.id).sort()).toEqual([
        'action-items-only',
        'standard-minutes',
      ]);
    });

    it('captures errors into state.error and clears loading', async () => {
      mockIpc.listTemplates.mockRejectedValue(new Error('Sidecar down'));
      await useTemplates.getState().loadFromBackend();
      const s = useTemplates.getState();
      expect(s.loading).toBe(false);
      expect(s.error).toContain('Sidecar down');
    });
  });

  describe('selectTemplate', () => {
    it('updates selectedId', () => {
      useTemplates.getState().selectTemplate('standard-minutes');
      expect(useTemplates.getState().selectedId).toBe('standard-minutes');
    });
  });

  describe('createTemplate', () => {
    it('persists via ipc.saveTemplate and appends to the list', async () => {
      await useTemplates.getState().loadFromBackend();
      const initial = useTemplates.getState().templates.length;

      await useTemplates.getState().createTemplate({
        name: 'My Template',
        description: 'd',
        language: 'en',
        system_prompt: 'p',
        model_id: null,
        backend: null,
        is_builtin: false,
      });

      expect(mockIpc.saveTemplate).toHaveBeenCalledWith(
        expect.objectContaining({
          template: expect.objectContaining({ name: 'My Template' }),
        }),
      );
      expect(useTemplates.getState().templates).toHaveLength(initial + 1);
    });

    it('selects the newly created template', async () => {
      await useTemplates.getState().createTemplate({
        name: 'X',
        description: '',
        language: 'en',
        system_prompt: '',
        model_id: null,
        backend: null,
        is_builtin: false,
      });
      const s = useTemplates.getState();
      expect(s.selectedId).toBe(s.templates[s.templates.length - 1].id);
    });
  });

  describe('updateTemplate', () => {
    it('updates a custom template via ipc.saveTemplate', async () => {
      await useTemplates.getState().createTemplate({
        name: 'Orig',
        description: '',
        language: 'en',
        system_prompt: 'p',
        model_id: null,
        backend: null,
        is_builtin: false,
      });
      const all = useTemplates.getState().templates;
      const id = all[all.length - 1].id;
      mockIpc.saveTemplate.mockClear();

      await useTemplates.getState().updateTemplate(id, { name: 'New' });

      expect(mockIpc.saveTemplate).toHaveBeenCalled();
      expect(
        useTemplates.getState().templates.find((t) => t.id === id)!.name,
      ).toBe('New');
    });

    it('rejects updates to built-in templates without calling ipc', async () => {
      await useTemplates.getState().loadFromBackend();
      mockIpc.saveTemplate.mockClear();

      await useTemplates
        .getState()
        .updateTemplate('standard-minutes', { name: 'Hack' });

      expect(mockIpc.saveTemplate).not.toHaveBeenCalled();
      expect(
        useTemplates
          .getState()
          .templates.find((t) => t.id === 'standard-minutes')!.name,
      ).toBe('Standard minutes');
    });
  });

  describe('deleteTemplate', () => {
    it('deletes a custom template via ipc and removes from list', async () => {
      await useTemplates.getState().createTemplate({
        name: 'Tmp',
        description: '',
        language: 'en',
        system_prompt: '',
        model_id: null,
        backend: null,
        is_builtin: false,
      });
      const all = useTemplates.getState().templates;
      const id = all[all.length - 1].id;
      const before = useTemplates.getState().templates.length;

      await useTemplates.getState().deleteTemplate(id);

      expect(mockIpc.deleteTemplate).toHaveBeenCalledWith({ template_id: id });
      expect(useTemplates.getState().templates).toHaveLength(before - 1);
    });

    it('rejects deletion of built-in templates', async () => {
      await useTemplates.getState().loadFromBackend();
      mockIpc.deleteTemplate.mockClear();

      await useTemplates.getState().deleteTemplate('standard-minutes');

      expect(mockIpc.deleteTemplate).not.toHaveBeenCalled();
    });
  });

  describe('duplicateTemplate', () => {
    it('creates a "(copy)" of an existing template', async () => {
      await useTemplates.getState().loadFromBackend();
      const before = useTemplates.getState().templates.length;

      await useTemplates.getState().duplicateTemplate('standard-minutes');

      const after = useTemplates.getState().templates;
      expect(after).toHaveLength(before + 1);
      const copy = after[after.length - 1];
      expect(copy.name).toMatch(/copy/i);
      expect(copy.is_builtin).toBe(false);
      expect(mockIpc.saveTemplate).toHaveBeenCalled();
    });
  });

  describe('resetBuiltins', () => {
    it('calls ipc.resetTemplates then refetches', async () => {
      await useTemplates.getState().resetBuiltins();
      expect(mockIpc.resetTemplates).toHaveBeenCalled();
      // loadFromBackend is invoked, which re-calls listTemplates
      expect(mockIpc.listTemplates).toHaveBeenCalled();
    });
  });
});
