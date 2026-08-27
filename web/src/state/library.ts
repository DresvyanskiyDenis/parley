import { create } from 'zustand';
import { call, mediaUrl } from '../lib/transport';
import { ipc } from '../lib/ipc';
import type { MeetingInfo, MeetingDetail, SearchHit, Word, Speaker } from '../types/meeting';

interface LibraryState {
  meetings: MeetingInfo[];
  selectedMeetingId: string | null;
  searchQuery: string;
  searchHits: SearchHit[];
  meetingDetails: Record<string, MeetingDetail>;

  loadMeetings: () => Promise<void>;
  setSearchQuery: (query: string) => void;
  selectMeeting: (id: string | null) => void;
  loadMeeting: (id: string, force?: boolean) => Promise<void>;
  updateTranscriptWord: (meetingId: string, wordIndex: number, newText: string) => Promise<void>;
  setSpeakerLabel: (meetingId: string, speakerId: string, label: string) => Promise<void>;
}


export const useLibrary = create<LibraryState>((set, get) => ({
  meetings: [],
  selectedMeetingId: null,
  searchQuery: '',
  searchHits: [],
  meetingDetails: {},

  loadMeetings: async () => {
    try {
      const response = await call<{ type: 'meetings_list'; meetings: MeetingInfo[]; total: number }>('list_meetings', {});
      set({ meetings: response.meetings });
    } catch (e) {
      console.error('Failed to load meetings:', e);
    }
  },

  setSearchQuery: async (query: string) => {
    const normalized = query.trim().toLowerCase();
    if (!normalized) {
      set({ searchQuery: query, searchHits: [] });
      return;
    }

    try {
      const response = await call<{ type: 'search_results'; hits: SearchHit[] }>(
        'search',
        { query, limit: 20 }
      );
      set({ searchQuery: query, searchHits: response.hits });
    } catch (error) {
      console.error('Search failed:', error);
      set({ searchQuery: query, searchHits: [] });
    }
  },

  selectMeeting: (id: string | null) => {
    set({ selectedMeetingId: id });
  },

  loadMeeting: async (id: string, force: boolean = false) => {
    const details = get().meetingDetails;
    if (details[id] && !force) return;

    try {
      const response = await call<{
        type: 'meeting_detail';
        meeting: MeetingInfo;
        transcript?: string;
        transcript_words?: Word[];
        summaries: Array<{ template_id: string; content: string; model_used?: string; generated_at?: string }>;
        audio_path?: string;
        speakers?: Speaker[];
      }>('get_meeting', { meeting_id: id });

      const detail: MeetingDetail = {
        meeting: response.meeting,
        speakers: response.speakers ?? [],
        transcript_words: response.transcript_words ?? [],
        summaries: response.summaries.map(s => ({
          template_id: s.template_id,
          content: s.content,
          model_used: s.model_used || '',
          generated_at: s.generated_at || new Date().toISOString(),
        })),
        // mediaUrl points <audio src> at the server's /media endpoint, which
        // streams the file with Range support — the browser's answer to
        // Tauri's convertFileSrc.
        audio_url: response.audio_path ? mediaUrl(response.audio_path) : undefined,
        audio_path: response.audio_path,
      };

      set((state) => ({
        meetingDetails: { ...state.meetingDetails, [id]: detail },
      }));
    } catch (error) {
      console.error('Failed to load meeting:', error);
    }
  },

  updateTranscriptWord: async (meetingId: string, wordIndex: number, newText: string) => {
    const detail = get().meetingDetails[meetingId];
    if (!detail) return;

    const updatedWords = [...detail.transcript_words];
    updatedWords[wordIndex] = { ...updatedWords[wordIndex], text: newText };

    // Optimistic store update so the edit shows immediately.
    set((state) => ({
      meetingDetails: {
        ...state.meetingDetails,
        [meetingId]: { ...detail, transcript_words: updatedWords },
      },
    }));

    // Persist to the sidecar DB so the edit survives reload/restart.
    try {
      await ipc.updateTranscriptWord({ meeting_id: meetingId, word_index: wordIndex, new_text: newText });
    } catch (error) {
      console.error('Failed to persist transcript word edit:', error);
    }
  },

  setSpeakerLabel: async (meetingId: string, speakerId: string, label: string) => {
    const detail = get().meetingDetails[meetingId];
    if (!detail) return;

    const updatedSpeakers = detail.speakers.map((s) =>
      s.id === speakerId ? { ...s, label } : s
    );

    // Optimistic store update so the rename shows immediately.
    set((state) => ({
      meetingDetails: {
        ...state.meetingDetails,
        [meetingId]: { ...detail, speakers: updatedSpeakers },
      },
    }));

    // Persist to the sidecar DB so the rename survives reload/restart.
    try {
      await ipc.updateSpeakerLabel({ meeting_id: meetingId, speaker_id: speakerId, label });
    } catch (error) {
      console.error('Failed to persist speaker label rename:', error);
    }
  },
}));
