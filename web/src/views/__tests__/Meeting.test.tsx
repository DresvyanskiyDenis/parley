import { describe, it, expect, beforeEach, vi } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import { userEvent } from '@testing-library/user-event';
import Meeting from '../Meeting';
import { useLibrary } from '../../state/library';
import * as ReactRouter from '@tanstack/react-router';
import { mockCall } from '../../setupTests';

// Mock router
vi.mock('@tanstack/react-router', () => ({
  useParams: vi.fn(),
  useNavigate: vi.fn(() => vi.fn()),
}));

const mockUseParams = vi.mocked(ReactRouter.useParams);

const mockMeetingDetail = {
  meeting: {
    meeting_id: 'standup-2026-05-12',
    title: 'Standup 2026-05-12',
    created_at: '2026-05-12T09:00:00Z',
    duration_seconds: 24 * 60,
    is_anonymised: false,
  },
  speakers: [
    { id: 'SPEAKER_00', label: 'Alice' },
    { id: 'SPEAKER_01', label: 'Bob' },
  ],
  transcript_words: [
    { text: 'Good', start: 0.0, end: 0.3, speaker: 'SPEAKER_00' },
    { text: 'morning', start: 0.3, end: 0.7, speaker: 'SPEAKER_00' },
  ],
  summaries: [
    {
      template_id: 'default',
      content: '# Daily Standup Summary\n\n**Date:** 2026-05-12',
      model_used: 'claude-3-5-sonnet-20241022',
      generated_at: '2026-05-12T09:25:00Z',
    },
  ],
  audio_url: undefined,
};

const mockAnonymisedMeetingDetail = {
  meeting: {
    meeting_id: 'customer-demo-tower-cranes',
    title: 'Customer demo — Acme Tower Cranes',
    created_at: '2026-05-05T10:00:00Z',
    duration_seconds: 45 * 60,
    is_anonymised: true,
  },
  speakers: [
    { id: 'SPEAKER_00' },
    { id: 'SPEAKER_01' },
  ],
  transcript_words: [],
  summaries: [],
  audio_url: undefined,
};

describe('Meeting view', () => {
  beforeEach(() => {
    mockUseParams.mockReturnValue({ id: 'standup-2026-05-12' });
    useLibrary.setState({
      meetings: [],
      selectedMeetingId: null,
      searchQuery: '',
      searchHits: [],
      meetingDetails: {},
    });
  });

  it('should render without crashing', () => {
    mockUseParams.mockReturnValue({ id: 'non-existent-meeting' });
    render(<Meeting />);
    // Component renders loading for unknown meeting
    expect(screen.getByText(/loading/i)).toBeInTheDocument();
  });

  it('should show "No meeting selected" when no ID', () => {
    mockUseParams.mockReturnValue({ id: undefined } as any);

    render(<Meeting />);
    expect(screen.getByText(/no meeting selected/i)).toBeInTheDocument();
  });

  it('should display loading state when meeting details not loaded', () => {
    mockUseParams.mockReturnValue({ id: 'unknown-meeting-id' });

    render(<Meeting />);
    expect(screen.getByText(/loading/i)).toBeInTheDocument();
  });

  it('should display meeting details when loaded', () => {
    useLibrary.setState({
      meetingDetails: {
        'standup-2026-05-12': mockMeetingDetail,
      },
    });

    render(<Meeting />);

    expect(screen.getByText('Standup 2026-05-12')).toBeInTheDocument();
  });

  it('should display three tabs', () => {
    useLibrary.setState({
      meetingDetails: {
        'standup-2026-05-12': mockMeetingDetail,
      },
    });

    render(<Meeting />);

    expect(screen.getByRole('button', { name: /summary/i })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /transcript/i })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /audio/i })).toBeInTheDocument();
  });

  it('should switch tabs', async () => {
    const user = userEvent.setup();
    useLibrary.setState({
      meetingDetails: {
        'standup-2026-05-12': mockMeetingDetail,
      },
    });

    render(<Meeting />);

    const summaryTab = screen.getByRole('button', { name: /summary/i });
    const transcriptTab = screen.getByRole('button', { name: /transcript/i });

    expect(summaryTab).toHaveClass('active');

    await user.click(transcriptTab);
    expect(transcriptTab).toHaveClass('active');
    expect(summaryTab).not.toHaveClass('active');
  });

  it('should display meeting metadata', () => {
    useLibrary.setState({
      meetingDetails: {
        'standup-2026-05-12': mockMeetingDetail,
      },
    });

    render(<Meeting />);

    expect(screen.getByText('Meeting Details')).toBeInTheDocument();
    expect(screen.getByText('Date')).toBeInTheDocument();
    expect(screen.getByText('Duration')).toBeInTheDocument();
    expect(screen.getByText('Speakers')).toBeInTheDocument();
  });

  it('should display speaker labels', () => {
    mockUseParams.mockReturnValue({ id: 'standup-2026-05-12' });

    useLibrary.setState({
      meetingDetails: {
        'standup-2026-05-12': mockMeetingDetail,
      },
    });

    render(<Meeting />);

    expect(screen.getAllByText('Alice').length).toBeGreaterThan(0);
    expect(screen.getAllByText('Bob').length).toBeGreaterThan(0);
  });

  it('should show anonymised badge if meeting is anonymised', () => {
    mockUseParams.mockReturnValue({ id: 'customer-demo-tower-cranes' });

    useLibrary.setState({
      meetingDetails: {
        'customer-demo-tower-cranes': mockAnonymisedMeetingDetail,
      },
    });

    render(<Meeting />);

    expect(screen.getByText('Anonymised')).toBeInTheDocument();
  });

  it('should display export button and allow format selection', async () => {
    const user = userEvent.setup();
    mockUseParams.mockReturnValue({ id: 'standup-2026-05-12' });

    useLibrary.setState({
      meetingDetails: {
        'standup-2026-05-12': mockMeetingDetail,
      },
    });

    // Mock successful export
    mockCall.mockImplementation(async (cmd: string) => {
      if (cmd === 'export') {
        return {
          type: 'export_complete',
          path: '/fake/path/export.docx',
        };
      }
      return {};
    });

    render(<Meeting />);

    const exportButton = screen.getByTestId('export-button');
    expect(exportButton).toBeInTheDocument();
    expect(exportButton).not.toBeDisabled();

    // Open the menu
    await user.click(exportButton);
    expect(screen.getByTestId('export-menu')).toBeInTheDocument();

    // Select DOCX format
    const docxOption = screen.getByTestId('export-docx');
    await user.click(docxOption);

    // Wait for export to complete
    await waitFor(() => {
      expect(mockCall).toHaveBeenCalledWith('export', {
        meeting_id: 'standup-2026-05-12',
        format: 'docx',
      });
    });

    // Verify success status appears
    await waitFor(() => {
      const status = screen.getByTestId('export-status');
      expect(status).toBeInTheDocument();
      expect(status).toHaveTextContent('/fake/path/export.docx');
    });
  });

  it('should disable export button when no content available', () => {
    mockUseParams.mockReturnValue({ id: 'customer-demo-tower-cranes' });

    useLibrary.setState({
      meetingDetails: {
        'customer-demo-tower-cranes': mockAnonymisedMeetingDetail,
      },
    });

    render(<Meeting />);

    const exportButton = screen.getByTestId('export-button');
    expect(exportButton).toBeDisabled();
  });

  it('should display error message when export fails', async () => {
    const user = userEvent.setup();
    mockUseParams.mockReturnValue({ id: 'standup-2026-05-12' });

    useLibrary.setState({
      meetingDetails: {
        'standup-2026-05-12': mockMeetingDetail,
      },
    });

    // Mock export failure
    mockCall.mockImplementation(async (cmd: string) => {
      if (cmd === 'export') {
        throw new Error('Export service unavailable');
      }
      return {};
    });

    render(<Meeting />);

    const exportButton = screen.getByTestId('export-button');
    await user.click(exportButton);

    const txtOption = screen.getByTestId('export-txt');
    await user.click(txtOption);

    // Wait for error status to appear
    await waitFor(() => {
      const status = screen.getByTestId('export-status');
      expect(status).toBeInTheDocument();
      expect(status).toHaveTextContent('Export service unavailable');
    });
  });
});

describe('Meeting view — re-run diarisation', () => {
  beforeEach(() => {
    mockUseParams.mockReturnValue({ id: 'standup-2026-05-12' });
    mockCall.mockReset();
  });

  it('runs diarize then align and reloads the meeting', async () => {
    const user = userEvent.setup();
    useLibrary.setState({
      meetingDetails: {
        'standup-2026-05-12': { ...mockMeetingDetail, audio_path: '/tmp/a.wav' },
      },
    });
    mockCall.mockImplementation(async (cmd: string) => {
      if (cmd === 'diarize') return { segments: [{ start: 0, end: 1, speaker_id: 'SPEAKER_00' }] };
      if (cmd === 'align') return { words: [] };
      return {};
    });

    render(<Meeting />);
    await user.click(screen.getByTestId('rediarise-button'));

    await waitFor(() => {
      const commands = mockCall.mock.calls.map((c) => c[0]);
      expect(commands).toContain('diarize');
      expect(commands).toContain('align');
    });
  });

  it('is disabled when the meeting has no audio on disk', () => {
    useLibrary.setState({
      meetingDetails: { 'standup-2026-05-12': mockMeetingDetail },
    });

    render(<Meeting />);

    expect(screen.getByTestId('rediarise-button')).toBeDisabled();
  });

  it('offers to run diarisation when none has happened', () => {
    useLibrary.setState({
      meetingDetails: {
        'standup-2026-05-12': {
          ...mockMeetingDetail,
          speakers: [],
          audio_path: '/tmp/a.wav',
        },
      },
    });

    render(<Meeting />);

    expect(screen.getByTestId('rediarise-button')).toHaveTextContent('Run diarisation');
    expect(screen.getByText('Not diarised yet.')).toBeInTheDocument();
  });
});
