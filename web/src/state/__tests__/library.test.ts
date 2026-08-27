import { describe, it, expect, beforeEach, vi } from 'vitest';
import { useLibrary } from '../library';
import { call } from '../../lib/transport';

vi.mock('../../lib/transport');

const mockCall = vi.mocked(call);

describe('library store', () => {
  beforeEach(() => {
    mockCall.mockReset();
    // Reset store (spread currentState to preserve action methods)
    const currentState = useLibrary.getState();
    useLibrary.setState({
      ...currentState,
      meetings: [],
      selectedMeetingId: null,
      searchQuery: '',
      searchHits: [],
      meetingDetails: {},
    });
  });

  it('should have initial state', () => {
    const state = useLibrary.getState();
    expect(state.selectedMeetingId).toBeNull();
    expect(state.searchQuery).toBe('');
    expect(state.searchHits).toEqual([]);
  });

  describe('selectMeeting', () => {
    it('should set selected meeting ID', () => {
      const { selectMeeting } = useLibrary.getState();
      selectMeeting('meeting-123');
      expect(useLibrary.getState().selectedMeetingId).toBe('meeting-123');
    });

    it('should clear selection', () => {
      const { selectMeeting } = useLibrary.getState();
      selectMeeting('meeting-123');
      selectMeeting(null);
      expect(useLibrary.getState().selectedMeetingId).toBeNull();
    });
  });

  describe('setSearchQuery', () => {
    it('should clear search hits when query is empty', async () => {
      const { setSearchQuery } = useLibrary.getState();
      await setSearchQuery('');

      const state = useLibrary.getState();
      expect(state.searchQuery).toBe('');
      expect(state.searchHits).toEqual([]);
    });

    it('should call ipc_search when query is non-empty', async () => {
      mockCall.mockResolvedValue({
        type: 'search_results',
        hits: [
          { meeting_id: 'meeting-1', type: 'transcript', snippet: 'standup meeting', rank: 10 },
        ],
      });

      const { setSearchQuery } = useLibrary.getState();
      await setSearchQuery('standup');

      const state = useLibrary.getState();
      expect(state.searchQuery).toBe('standup');
      expect(state.searchHits.length).toBe(1);
      expect(mockCall).toHaveBeenCalledWith('search', { query: 'standup', limit: 20 });
    });
  });

  describe('loadMeeting', () => {
    it('should load meeting details from IPC', async () => {
      mockCall.mockResolvedValue({
        type: 'meeting_detail',
        meeting: {
          meeting_id: 'meeting-123',
          title: 'Test Meeting',
          created_at: '2026-05-18T10:00:00Z',
          duration_seconds: 600,
          is_anonymised: false,
        },
        summaries: [],
      });

      await useLibrary.getState().loadMeeting('meeting-123');

      const details = useLibrary.getState().meetingDetails['meeting-123'];
      expect(details).toBeDefined();
      expect(details.meeting.meeting_id).toBe('meeting-123');
      expect(mockCall).toHaveBeenCalledWith('get_meeting', { meeting_id: 'meeting-123' });
    });

    it('should not reload if details already exist', async () => {
      useLibrary.setState({
        meetingDetails: {
          'meeting-123': {
            meeting: {
              meeting_id: 'meeting-123',
              title: 'Test',
              created_at: '',
              duration_seconds: 0,
              is_anonymised: false,
            },
            speakers: [],
            transcript_words: [],
            summaries: [],
            audio_url: undefined,
          },
        },
      });

      const { loadMeeting } = useLibrary.getState();
      await loadMeeting('meeting-123');

      expect(mockCall).not.toHaveBeenCalled();
    });
  });

  describe('updateTranscriptWord', () => {
    it('should update the store and persist via IPC', async () => {
      mockCall.mockResolvedValue({
        type: 'update_transcript_word_complete',
        meeting_id: 'meeting-123',
        word_index: 0,
        new_text: 'Hello',
      });

      useLibrary.setState({
        meetingDetails: {
          'meeting-123': {
            meeting: {
              meeting_id: 'meeting-123',
              title: 'Test',
              created_at: '',
              duration_seconds: 0,
              is_anonymised: false,
            },
            speakers: [],
            transcript_words: [{ text: 'Original', start: 0, end: 1, speaker: 'SPEAKER_00' }],
            summaries: [],
            audio_url: undefined,
          },
        },
      });

      const { updateTranscriptWord } = useLibrary.getState();
      await updateTranscriptWord('meeting-123', 0, 'Hello');

      // Store updated optimistically.
      const words = useLibrary.getState().meetingDetails['meeting-123'].transcript_words;
      expect(words[0].text).toBe('Hello');

      // Persisted to the sidecar DB via IPC with matching payload keys.
      expect(mockCall).toHaveBeenCalledWith('update_transcript_word', {
        meeting_id: 'meeting-123',
        word_index: 0,
        new_text: 'Hello',
      });
    });
  });

  describe('setSpeakerLabel', () => {
    it('should update speaker label', () => {
      useLibrary.setState({
        meetingDetails: {
          'meeting-123': {
            meeting: {
              meeting_id: 'meeting-123',
              title: 'Test',
              created_at: '',
              duration_seconds: 0,
              is_anonymised: false,
            },
            speakers: [{ id: 'SPEAKER_00', label: 'Alice' }],
            transcript_words: [],
            summaries: [],
            audio_url: undefined,
          },
        },
      });

      const { setSpeakerLabel } = useLibrary.getState();
      setSpeakerLabel('meeting-123', 'SPEAKER_00', 'John');

      const speakers = useLibrary.getState().meetingDetails['meeting-123'].speakers;
      const speaker = speakers.find((s) => s.id === 'SPEAKER_00');
      expect(speaker?.label).toBe('John');
    });
  });

  describe('loadMeetings', () => {
    it('should load meetings from IPC', async () => {
      mockCall.mockResolvedValue({
        type: 'meetings_list',
        meetings: [
          {
            meeting_id: 'meeting-1',
            title: 'Test Meeting',
            created_at: '2026-05-18T10:00:00Z',
            duration_seconds: 600,
            is_anonymised: false,
          },
        ],
        total: 1,
      });

      const { loadMeetings } = useLibrary.getState();
      await loadMeetings();

      const state = useLibrary.getState();
      expect(state.meetings.length).toBe(1);
      expect(state.meetings[0].meeting_id).toBe('meeting-1');
      expect(mockCall).toHaveBeenCalledWith('list_meetings', {});
    });
  });
});
