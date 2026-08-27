import { describe, it, expect, beforeEach, vi } from 'vitest';
import { render, screen, fireEvent } from '@testing-library/react';
import Audit from '../Audit';
import { useAuditStore } from '../../state/audit';

// Mock the audit store
vi.mock('../../state/audit', () => ({
  useAuditStore: vi.fn(),
}));

// Audit's empty state links back to Record ("/"). Mock the router the same
// way Sidebar.test.tsx does — Audit is rendered standalone here, with no
// <RouterProvider>, so a real <Link> would throw looking up router context.
vi.mock('@tanstack/react-router', () => ({
  Link: ({ to, children }: { to: string; children: React.ReactNode }) => <a href={to}>{children}</a>,
}));

describe('Audit view', () => {
  const mockFetchAuditLog = vi.fn();
  const mockSetFilters = vi.fn();
  const mockSetPage = vi.fn();

  beforeEach(() => {
    vi.clearAllMocks();

    // Default mock state
    (useAuditStore as any).mockReturnValue({
      entries: [],
      total: 0,
      page: 0,
      pageSize: 50,
      filters: {
        event_types: null,
        meeting_id: null,
        since: null,
      },
      loading: false,
      error: null,
      fetchAuditLog: mockFetchAuditLog,
      setFilters: mockSetFilters,
      setPage: mockSetPage,
    });
  });

  it('should call fetchAuditLog on mount', () => {
    render(<Audit />);
    expect(mockFetchAuditLog).toHaveBeenCalledTimes(1);
  });

  it('should render filter inputs', () => {
    render(<Audit />);

    expect(screen.getByText(/Event Types/i)).toBeInTheDocument();
    expect(screen.getByLabelText(/Since/i)).toBeInTheDocument();
    expect(screen.getByLabelText(/Meeting ID/i)).toBeInTheDocument();
  });

  it('should call setFilters when event type checkbox is toggled', () => {
    render(<Audit />);

    const transcribeCheckbox = screen.getByRole('checkbox', { name: /transcribe/i });
    fireEvent.click(transcribeCheckbox);

    expect(mockSetFilters).toHaveBeenCalledWith({ event_types: ['transcribe'] });
  });

  it('should call setFilters when since date is changed', () => {
    render(<Audit />);

    const sinceInput = screen.getByLabelText(/Since/i);
    fireEvent.change(sinceInput, { target: { value: '2026-06-01' } });

    expect(mockSetFilters).toHaveBeenCalledWith({ since: '2026-06-01' });
  });

  it('should call setFilters when meeting ID is changed', () => {
    render(<Audit />);

    const meetingIdInput = screen.getByLabelText(/Meeting ID/i);
    fireEvent.change(meetingIdInput, { target: { value: 'meeting-abc-123' } });

    expect(mockSetFilters).toHaveBeenCalledWith({ meeting_id: 'meeting-abc-123' });
  });

  it('should render table rows when entries are present', () => {
    (useAuditStore as any).mockReturnValue({
      entries: [
        {
          id: 1,
          timestamp: '2026-06-01T10:00:00Z',
          event_type: 'transcribe',
          meeting_id: 'meeting-abc-123',
          user: 'denis',
          details: { duration_sec: 3600 },
        },
        {
          id: 2,
          timestamp: '2026-06-02T11:00:00Z',
          event_type: 'summarize',
          meeting_id: null,
          user: 'denis',
          details: { model: 'qwen3:14b' },
        },
      ],
      total: 2,
      page: 0,
      pageSize: 50,
      filters: {
        event_types: null,
        meeting_id: null,
        since: null,
      },
      loading: false,
      error: null,
      fetchAuditLog: mockFetchAuditLog,
      setFilters: mockSetFilters,
      setPage: mockSetPage,
    });

    render(<Audit />);

    // Use getAllByText for event types that appear both in the filter checkboxes and table cells
    const transcribeElements = screen.getAllByText('transcribe');
    expect(transcribeElements.length).toBeGreaterThan(0);

    const summarizeElements = screen.getAllByText('summarize');
    expect(summarizeElements.length).toBeGreaterThan(0);

    expect(screen.getByText('meeting-abc-123')).toBeInTheDocument();
  });

  it('should call setPage when next button is clicked', () => {
    (useAuditStore as any).mockReturnValue({
      entries: [
        {
          id: 1,
          timestamp: '2026-06-01T10:00:00Z',
          event_type: 'transcribe',
          meeting_id: 'meeting-abc-123',
          user: 'denis',
          details: {},
        },
      ],
      total: 100,
      page: 0,
      pageSize: 50,
      filters: {
        event_types: null,
        meeting_id: null,
        since: null,
      },
      loading: false,
      error: null,
      fetchAuditLog: mockFetchAuditLog,
      setFilters: mockSetFilters,
      setPage: mockSetPage,
    });

    render(<Audit />);

    const nextButton = screen.getByRole('button', { name: /Next/i });
    fireEvent.click(nextButton);

    expect(mockSetPage).toHaveBeenCalledWith(1);
  });

  it('should display empty state when no entries', () => {
    const { container } = render(<Audit />);
    // The sentence spans an inline <Link>, so assert on the empty-state
    // container's full text rather than a single-node getByText match
    // (which would otherwise ambiguously match both the wrapping <div> and
    // the <p> — both have identical textContent here).
    expect(container.querySelector('.audit-table-empty')?.textContent).toMatch(/No audit entries found/);
    expect(screen.getByText('start a recording')).toBeInTheDocument();
  });

  it('should display loading state', () => {
    (useAuditStore as any).mockReturnValue({
      entries: [],
      total: 0,
      page: 0,
      pageSize: 50,
      filters: {
        event_types: null,
        meeting_id: null,
        since: null,
      },
      loading: true,
      error: null,
      fetchAuditLog: mockFetchAuditLog,
      setFilters: mockSetFilters,
      setPage: mockSetPage,
    });

    render(<Audit />);
    expect(screen.getByText('Loading...')).toBeInTheDocument();
  });

  it('should display error state', () => {
    (useAuditStore as any).mockReturnValue({
      entries: [],
      total: 0,
      page: 0,
      pageSize: 50,
      filters: {
        event_types: null,
        meeting_id: null,
        since: null,
      },
      loading: false,
      error: 'Failed to fetch audit log',
      fetchAuditLog: mockFetchAuditLog,
      setFilters: mockSetFilters,
      setPage: mockSetPage,
    });

    render(<Audit />);
    expect(screen.getByText('Failed to fetch audit log')).toBeInTheDocument();
  });
});
