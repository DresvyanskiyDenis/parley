import { describe, it, expect, beforeEach, vi } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import { userEvent } from '@testing-library/user-event';

const { mockIpc } = vi.hoisted(() => ({
  mockIpc: {
    listTemplates: vi.fn(),
    saveTemplate: vi.fn(),
  },
}));

vi.mock('../../lib/ipc', () => ({ ipc: mockIpc }));

import { TemplateEditor } from '../TemplateEditor';
import { useTemplates } from '../../state/templates';

const seedSelected = () => {
  useTemplates.setState({
    templates: [
      {
        id: 'my-tmpl',
        name: 'My',
        description: 'Test description',
        language: 'en',
        system_prompt: 'Hello {{transcript}}',
        model_id: null,
        backend: null,
        is_builtin: false,
      },
    ] as never,
    selectedId: 'my-tmpl',
  } as never);
};

describe('TemplateEditor', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mockIpc.saveTemplate.mockResolvedValue({ template_id: 'saved' });
    useTemplates.setState({
      templates: [],
      selectedId: null,
    } as never);
  });

  it('renders an empty-state hint when no template is selected', () => {
    render(<TemplateEditor />);
    expect(screen.getByText(/Select a template to edit/i)).toBeInTheDocument();
  });

  it('renders the name, description, and prompt fields for the selected template', () => {
    seedSelected();
    render(<TemplateEditor />);

    expect(screen.getByDisplayValue('My')).toBeInTheDocument();
    expect(screen.getByDisplayValue('Test description')).toBeInTheDocument();
    expect(
      screen.getByDisplayValue('Hello {{transcript}}'),
    ).toBeInTheDocument();
  });

  it('typing into the name input updates the draft and exposes a Save button', async () => {
    const user = userEvent.setup();
    seedSelected();
    render(<TemplateEditor />);

    const nameInput = screen.getByDisplayValue('My');
    await user.type(nameInput, '!');

    expect(nameInput).toHaveValue('My!');
    // Once a change is staged, the Save button should be enabled.
    const saveBtn = screen.getByRole('button', { name: /Save/i });
    expect(saveBtn).toBeEnabled();
  });

  it('Save persists the draft via ipc.saveTemplate', async () => {
    const user = userEvent.setup();
    seedSelected();
    render(<TemplateEditor />);

    const nameInput = screen.getByDisplayValue('My');
    await user.clear(nameInput);
    await user.type(nameInput, 'New name');

    await user.click(screen.getByRole('button', { name: /Save/i }));

    await waitFor(() =>
      expect(mockIpc.saveTemplate).toHaveBeenCalledWith(
        expect.objectContaining({
          template: expect.objectContaining({ name: 'New name' }),
        }),
      ),
    );
  });
});
