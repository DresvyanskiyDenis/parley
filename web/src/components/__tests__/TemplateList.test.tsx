import { describe, it, expect, beforeEach, vi } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import { userEvent } from '@testing-library/user-event';

const { mockIpc } = vi.hoisted(() => ({
  mockIpc: {
    listTemplates: vi.fn(),
    saveTemplate: vi.fn(),
    deleteTemplate: vi.fn(),
    resetTemplates: vi.fn(),
  },
}));

vi.mock('../../lib/ipc', () => ({ ipc: mockIpc }));

import { TemplateList } from '../TemplateList';
import { useTemplates } from '../../state/templates';

const seed = (templates: Array<Partial<{ id: string; name: string; description: string; is_builtin: boolean }>>) => {
  useTemplates.setState({
    templates: templates.map((t) => ({
      id: t.id ?? 'T',
      name: t.name ?? 'T',
      description: t.description ?? '',
      language: 'en',
      system_prompt: '',
      model_id: null,
      backend: null,
      is_builtin: t.is_builtin ?? false,
    })) as never,
    selectedId: null,
    loading: false,
    error: null,
  } as never);
};

describe('TemplateList', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mockIpc.listTemplates.mockResolvedValue({ templates: [] });
    mockIpc.saveTemplate.mockResolvedValue({ template_id: 'new' });
    mockIpc.deleteTemplate.mockResolvedValue({ template_id: 'gone' });
    mockIpc.resetTemplates.mockResolvedValue({ count: 2 });
  });

  it('shows "+ New template" and "Reset built-ins" buttons', () => {
    seed([]);
    render(<TemplateList />);
    expect(
      screen.getByRole('button', { name: /\+ New template/i }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole('button', { name: /Reset built-ins/i }),
    ).toBeInTheDocument();
  });

  it('renders one row per template with name + description + chip', () => {
    seed([
      { id: 'a', name: 'Standard minutes', description: 'Default', is_builtin: true },
      { id: 'b', name: 'My custom', description: 'Mine', is_builtin: false },
    ]);
    render(<TemplateList />);
    expect(screen.getByText('Standard minutes')).toBeInTheDocument();
    expect(screen.getByText('My custom')).toBeInTheDocument();
    expect(screen.getByText('Built-in')).toBeInTheDocument();
    expect(screen.getByText('Custom')).toBeInTheDocument();
  });

  it('"+ New template" prompts then calls saveTemplate (via state)', async () => {
    const user = userEvent.setup();
    seed([]);
    vi.spyOn(window, 'prompt').mockReturnValue('Brand new template');
    render(<TemplateList />);

    await user.click(screen.getByRole('button', { name: /\+ New template/i }));

    await waitFor(() =>
      expect(mockIpc.saveTemplate).toHaveBeenCalledWith(
        expect.objectContaining({
          template: expect.objectContaining({ name: 'Brand new template' }),
        }),
      ),
    );
  });

  it('"+ New template" with empty prompt does nothing', async () => {
    const user = userEvent.setup();
    seed([]);
    vi.spyOn(window, 'prompt').mockReturnValue('');
    render(<TemplateList />);

    await user.click(screen.getByRole('button', { name: /\+ New template/i }));

    expect(mockIpc.saveTemplate).not.toHaveBeenCalled();
  });

  it('"Reset built-ins" confirms then calls resetTemplates', async () => {
    const user = userEvent.setup();
    seed([{ id: 'a', name: 'Standard', is_builtin: true }]);
    vi.spyOn(window, 'confirm').mockReturnValue(true);
    render(<TemplateList />);

    await user.click(screen.getByRole('button', { name: /Reset built-ins/i }));

    await waitFor(() =>
      expect(mockIpc.resetTemplates).toHaveBeenCalled(),
    );
  });

  it('"Reset built-ins" cancel does NOT call resetTemplates', async () => {
    const user = userEvent.setup();
    seed([{ id: 'a', name: 'Standard', is_builtin: true }]);
    vi.spyOn(window, 'confirm').mockReturnValue(false);
    render(<TemplateList />);

    await user.click(screen.getByRole('button', { name: /Reset built-ins/i }));

    expect(mockIpc.resetTemplates).not.toHaveBeenCalled();
  });

  it('Delete on a custom template confirms then calls deleteTemplate', async () => {
    const user = userEvent.setup();
    seed([{ id: 'cust', name: 'Mine', is_builtin: false }]);
    vi.spyOn(window, 'confirm').mockReturnValue(true);
    render(<TemplateList />);

    const deleteBtns = screen.getAllByRole('button', { name: /Delete/i });
    await user.click(deleteBtns[0]);

    await waitFor(() =>
      expect(mockIpc.deleteTemplate).toHaveBeenCalledWith(
        expect.objectContaining({ template_id: 'cust' }),
      ),
    );
  });

  it('clicking a row selects the template', async () => {
    const user = userEvent.setup();
    seed([
      { id: 'a', name: 'First' },
      { id: 'b', name: 'Second' },
    ]);
    render(<TemplateList />);

    await user.click(screen.getByText('Second'));

    expect(useTemplates.getState().selectedId).toBe('b');
  });

  it('Duplicate button on a row calls duplicateTemplate (state action)', async () => {
    const user = userEvent.setup();
    seed([{ id: 'orig', name: 'Original' }]);
    render(<TemplateList />);

    const dups = screen.getAllByRole('button', { name: /Duplicate/i });
    await user.click(dups[0]);

    // duplicateTemplate is a store action that calls ipc.saveTemplate with a copy
    await waitFor(() =>
      expect(mockIpc.saveTemplate).toHaveBeenCalled(),
    );
  });
});
