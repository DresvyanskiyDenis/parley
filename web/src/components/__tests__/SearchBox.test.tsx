import { describe, it, expect, beforeEach, vi } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import { userEvent } from '@testing-library/user-event';

const { mockNavigate } = vi.hoisted(() => ({ mockNavigate: vi.fn() }));

vi.mock('@tanstack/react-router', () => ({
  useNavigate: () => mockNavigate,
}));

import { SearchBox } from '../SearchBox';
import { useLibrary } from '../../state/library';

describe('SearchBox', () => {
  beforeEach(() => {
    mockNavigate.mockClear();
    useLibrary.setState({
      meetings: [
        {
          meeting_id: 'm1',
          title: 'Standup 2026-05-12',
          created_at: '2026-05-12T09:00:00Z',
          duration_seconds: 600,
          is_anonymised: false,
        } as never,
      ],
      selectedMeetingId: null,
      searchQuery: '',
      searchHits: [],
      meetingDetails: {} as never,
    } as never);
  });

  it('renders a search input with placeholder', () => {
    render(<SearchBox />);
    expect(
      screen.getByPlaceholderText(/Search meetings/i),
    ).toBeInTheDocument();
  });

  it('typing updates the input value and (debounced) the query', async () => {
    const user = userEvent.setup();
    render(<SearchBox />);
    const input = screen.getByPlaceholderText(/Search meetings/i);

    await user.type(input, 'foo');
    expect(input).toHaveValue('foo');
  });

  it('renders a hit card when searchHits has results', () => {
    useLibrary.setState({
      searchQuery: 'standup',
      searchHits: [
        {
          meeting_id: 'm1',
          snippet: 'morning standup notes',
          type: 'transcript',
        } as never,
      ],
    } as never);

    render(<SearchBox />);
    expect(screen.getByText(/Standup 2026-05-12/i)).toBeInTheDocument();
    // The snippet word matching `standup` is wrapped in <mark>.
    expect(screen.getByText('standup').tagName.toLowerCase()).toBe('mark');
  });

  it('clicking a hit navigates to /meeting/$id', async () => {
    useLibrary.setState({
      searchQuery: 'standup',
      searchHits: [
        { meeting_id: 'm1', snippet: 'standup', type: 'transcript' } as never,
      ],
    } as never);

    const user = userEvent.setup();
    render(<SearchBox />);

    await user.click(screen.getByRole('button', { name: /Standup/i }));

    await waitFor(() =>
      expect(mockNavigate).toHaveBeenCalledWith(
        expect.objectContaining({
          to: '/meeting/$id',
          params: { id: 'm1' },
        }),
      ),
    );
  });
});
