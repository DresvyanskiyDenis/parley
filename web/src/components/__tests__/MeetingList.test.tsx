import { describe, it, expect, beforeEach, vi } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import { userEvent } from '@testing-library/user-event';

const { mockNavigate } = vi.hoisted(() => ({ mockNavigate: vi.fn() }));

vi.mock('@tanstack/react-router', () => ({
  useNavigate: () => mockNavigate,
}));

import { MeetingList } from '../MeetingList';
import { useLibrary } from '../../state/library';

const seed = (...rows: Array<Partial<{ meeting_id: string; title: string; created_at: string; duration_seconds: number; is_anonymised: boolean }>>) =>
  useLibrary.setState({
    meetings: rows.map((r, i) => ({
      meeting_id: r.meeting_id ?? `m${i}`,
      title: r.title ?? `M ${i}`,
      created_at: r.created_at ?? new Date().toISOString(),
      duration_seconds: r.duration_seconds ?? 60,
      is_anonymised: r.is_anonymised ?? false,
    })) as never,
    selectedMeetingId: null,
    searchQuery: '',
    searchHits: [],
    meetingDetails: {} as never,
  } as never);

describe('MeetingList', () => {
  beforeEach(() => {
    mockNavigate.mockClear();
  });

  it('renders one button per meeting with its title', () => {
    seed(
      { meeting_id: 'a', title: 'A meeting' },
      { meeting_id: 'b', title: 'B meeting' },
    );
    render(<MeetingList />);
    expect(screen.getByText('A meeting')).toBeInTheDocument();
    expect(screen.getByText('B meeting')).toBeInTheDocument();
  });

  it('renders empty (no rows) when no meetings', () => {
    seed();
    render(<MeetingList />);
    const rows = screen
      .queryAllByRole('button')
      .filter((b) => b.classList.contains('meeting-row'));
    expect(rows.length).toBe(0);
  });

  it('shows an actionable empty state when no meetings', () => {
    seed();
    render(<MeetingList />);
    expect(screen.getByText(/no meetings yet/i)).toBeInTheDocument();
    expect(
      screen.getByRole('button', { name: /record your first meeting/i }),
    ).toBeInTheDocument();
  });

  it('clicking a row selects the meeting + navigates to /meeting/$id', async () => {
    seed({ meeting_id: 'mtg-1', title: 'Pickme' });
    const user = userEvent.setup();
    render(<MeetingList />);

    await user.click(screen.getByText('Pickme'));

    await waitFor(() =>
      expect(mockNavigate).toHaveBeenCalledWith(
        expect.objectContaining({
          to: '/meeting/$id',
          params: { id: 'mtg-1' },
        }),
      ),
    );
    expect(useLibrary.getState().selectedMeetingId).toBe('mtg-1');
  });

  it('formats "Today" for a same-day meeting', () => {
    seed({
      meeting_id: 'today',
      title: 'Now',
      created_at: new Date().toISOString(),
    });
    render(<MeetingList />);
    expect(screen.getByText('Today')).toBeInTheDocument();
  });

  it('renders the anonymised dot for anonymised meetings', () => {
    seed({
      meeting_id: 'a',
      title: 'Hidden',
      is_anonymised: true,
    });
    render(<MeetingList />);
    const row = screen.getByText('Hidden').closest('button');
    expect(row?.querySelector('.anonymised-dot')).toBeInTheDocument();
  });

  it('sorts meetings by created_at descending', () => {
    seed(
      { meeting_id: 'old', title: 'Old', created_at: '2026-01-01T00:00:00Z' },
      { meeting_id: 'new', title: 'New', created_at: '2026-05-01T00:00:00Z' },
    );
    render(<MeetingList />);
    const rows = screen
      .getAllByRole('button')
      .filter((b) => b.classList.contains('meeting-row'));
    expect(rows[0]).toHaveTextContent('New');
    expect(rows[1]).toHaveTextContent('Old');
  });

  it('keeps the seconds on a sub-minute recording', () => {
    seed({ meeting_id: 'short', title: 'Short', duration_seconds: 5.8 });
    render(<MeetingList />);
    expect(screen.getByText('0:05')).toBeInTheDocument();
  });

  it('shows hours only once there are hours', () => {
    seed({ meeting_id: 'long', title: 'Long', duration_seconds: 3725 });
    render(<MeetingList />);
    expect(screen.getByText('1:02:05')).toBeInTheDocument();
  });

  it('says nothing at all when the duration is unknown', () => {
    seed({ meeting_id: 'nodur', title: 'No duration', duration_seconds: 0 });
    render(<MeetingList />);
    const row = screen.getByText('No duration').closest('button');
    expect(row?.querySelector('.meeting-row-duration')).toBeNull();
  });
});
