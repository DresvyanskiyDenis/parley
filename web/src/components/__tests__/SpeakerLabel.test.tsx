import { describe, it, expect, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import { userEvent } from '@testing-library/user-event';
import { SpeakerLabel } from '../SpeakerLabel';

describe('SpeakerLabel component', () => {
  it('should render with speaker label', () => {
    render(
      <SpeakerLabel speakerId="SPEAKER_00" label="John" onLabelChange={vi.fn()} />
    );
    expect(screen.getByText('John')).toBeInTheDocument();
  });

  it('should render with speaker ID when no label', () => {
    render(
      <SpeakerLabel speakerId="SPEAKER_00" onLabelChange={vi.fn()} />
    );
    expect(screen.getByText('SPEAKER_00')).toBeInTheDocument();
  });

  it('should become editable on click', async () => {
    const user = userEvent.setup();
    render(
      <SpeakerLabel speakerId="SPEAKER_00" label="John" onLabelChange={vi.fn()} />
    );

    const button = screen.getByRole('button', { name: /john/i });
    await user.click(button);

    const input = screen.getByRole('textbox');
    expect(input).toBeInTheDocument();
    expect(input).toHaveValue('John');
  });

  it('should call onLabelChange when saving', async () => {
    const user = userEvent.setup();
    const onLabelChange = vi.fn();

    render(
      <SpeakerLabel speakerId="SPEAKER_00" label="John" onLabelChange={onLabelChange} />
    );

    const button = screen.getByRole('button');
    await user.click(button);

    const input = screen.getByRole('textbox');
    await user.clear(input);
    await user.type(input, 'Jane');
    await user.keyboard('{Enter}');

    expect(onLabelChange).toHaveBeenCalledWith('SPEAKER_00', 'Jane');
  });

  it('should cancel editing on Escape key', async () => {
    const user = userEvent.setup();
    const onLabelChange = vi.fn();

    render(
      <SpeakerLabel speakerId="SPEAKER_00" label="John" onLabelChange={onLabelChange} />
    );

    const button = screen.getByRole('button');
    await user.click(button);

    const input = screen.getByRole('textbox');
    await user.clear(input);
    await user.type(input, 'Jane');
    await user.keyboard('{Escape}');

    expect(onLabelChange).not.toHaveBeenCalled();
    expect(screen.getByText('John')).toBeInTheDocument();
  });

  it('should save on blur', async () => {
    const user = userEvent.setup();
    const onLabelChange = vi.fn();

    render(
      <SpeakerLabel speakerId="SPEAKER_00" label="John" onLabelChange={onLabelChange} />
    );

    const button = screen.getByRole('button');
    await user.click(button);

    const input = screen.getByRole('textbox');
    await user.clear(input);
    await user.type(input, 'Jane');
    await user.tab();

    expect(onLabelChange).toHaveBeenCalledWith('SPEAKER_00', 'Jane');
  });

  it('should not save empty labels', async () => {
    const user = userEvent.setup();
    const onLabelChange = vi.fn();

    render(
      <SpeakerLabel speakerId="SPEAKER_00" label="John" onLabelChange={onLabelChange} />
    );

    const button = screen.getByRole('button');
    await user.click(button);

    const input = screen.getByRole('textbox');
    await user.clear(input);
    await user.keyboard('{Enter}');

    expect(onLabelChange).not.toHaveBeenCalled();
  });
});
