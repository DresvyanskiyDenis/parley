import { describe, it, expect } from 'vitest';
import { render, screen } from '@testing-library/react';
import { userEvent } from '@testing-library/user-event';
import { AuditTable } from '../AuditTable';
import type { AuditEntry } from '../../state/audit';

const mockEntries: AuditEntry[] = [
  {
    id: 1,
    timestamp: '2026-05-18T10:00:00Z',
    event_type: 'transcribe',
    meeting_id: 'meeting-123',
    user: 'denis',
    details: { duration_sec: 3600, language: 'en' },
  },
  {
    id: 2,
    timestamp: '2026-05-18T11:00:00Z',
    event_type: 'summarize',
    meeting_id: null,
    user: 'denis',
    details: { model: 'qwen3.5:27b' },
  },
];

describe('AuditTable component', () => {
  it('should render loading state', () => {
    render(<AuditTable entries={[]} loading={true} />);
    expect(screen.getByText(/loading audit log/i)).toBeInTheDocument();
  });

  it('should render empty state', () => {
    render(<AuditTable entries={[]} loading={false} />);
    expect(screen.getByText(/no audit entries found/i)).toBeInTheDocument();
  });

  it('should render table headers', () => {
    render(<AuditTable entries={mockEntries} />);
    expect(screen.getByText('Timestamp')).toBeInTheDocument();
    expect(screen.getByText('Event Type')).toBeInTheDocument();
    expect(screen.getByText('Meeting')).toBeInTheDocument();
    expect(screen.getByText('User')).toBeInTheDocument();
    expect(screen.getByText('Details')).toBeInTheDocument();
  });

  it('should render entry rows', () => {
    render(<AuditTable entries={mockEntries} />);
    expect(screen.getByText('transcribe')).toBeInTheDocument();
    expect(screen.getByText('summarize')).toBeInTheDocument();
    expect(screen.getAllByText('denis')).toHaveLength(2);
  });

  it('should render meeting ID as link', () => {
    render(<AuditTable entries={mockEntries} />);
    const link = screen.getByRole('link', { name: /meeting-123/i });
    expect(link).toHaveAttribute('href', '/meeting/meeting-123');
  });

  it('should show dash for null meeting ID', () => {
    render(<AuditTable entries={mockEntries} />);
    const noMeetingCells = screen.getAllByText('—');
    expect(noMeetingCells.length).toBeGreaterThan(0);
  });

  it('should toggle details expansion', async () => {
    const user = userEvent.setup();
    render(<AuditTable entries={mockEntries} />);

    const showButtons = screen.getAllByRole('button', { name: /show/i });
    await user.click(showButtons[0]);

    expect(screen.getByText(/duration_sec/i)).toBeInTheDocument();

    const hideButton = screen.getByRole('button', { name: /hide/i });
    await user.click(hideButton);

    expect(screen.queryByText(/duration_sec/i)).not.toBeInTheDocument();
  });

  it('should render details as JSON when expanded', async () => {
    const user = userEvent.setup();
    render(<AuditTable entries={mockEntries} />);

    const showButtons = screen.getAllByRole('button', { name: /show/i });
    await user.click(showButtons[0]);

    const jsonElement = screen.getByText(/"duration_sec": 3600/);
    expect(jsonElement).toBeInTheDocument();
  });

  it('should format timestamp correctly', () => {
    render(<AuditTable entries={mockEntries} />);
    // Timestamp format: DD/MM/YYYY, HH:MM:SS
    // Depending on locale, format might vary, so just check presence
    const timestamps = screen.getAllByText(/18\/05\/2026/);
    expect(timestamps.length).toBeGreaterThan(0);
  });
});
