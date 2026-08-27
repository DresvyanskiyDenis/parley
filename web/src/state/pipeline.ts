import { create } from 'zustand';
import { ipc } from '../lib/ipc';
import { onMlProgress, onMlToken, onMlError } from '../lib/events';
import { useSettings } from './settings';
import type { Word } from '../types/meeting';
import type { Unlisten as UnlistenFn } from '../lib/transport';

// Pipeline phases:
//   - The auto-pipeline (start) runs after the user stops a recording.
//     transcribe persists nothing when anonymise=on; the follow-up anonymise
//     call writes the redacted transcript instead. Summarise is NOT automatic.
//   - The on-demand summarise step is triggered from Meeting.tsx with a chosen
//     template — it reuses this store so the event listener cleanup logic stays
//     in one place.
type PipelineState =
  | 'idle'
  | 'creating_meeting'
  | 'transcribing'
  | 'diarizing'
  | 'aligning'
  | 'anonymising'
  | 'summarising'
  | 'done'
  | 'error';

interface PipelineStore {
  state: PipelineState;
  meetingId: string | null;
  transcriptProgress: number;
  summaryTokens: string;
  errorMessage: string | null;
  currentJobId: string | null;

  /** Auto-pipeline run on stop: create meeting + transcribe (+ anonymise). */
  start: (
    wavPath: string,
    sttBackend: 'whisper' | 'parakeet',
    language: string,
    anonymise: boolean,
  ) => Promise<void>;

  /** On-demand summarisation triggered from the Meeting view. */
  summarise: (
    meetingId: string,
    templateId: string,
    text: string,
    language?: string,
    modelId?: string,
  ) => Promise<void>;

  reset: () => void;
}

let unlistenProgress: UnlistenFn | null = null;
let unlistenToken: UnlistenFn | null = null;
let unlistenError: UnlistenFn | null = null;

function cleanupListeners() {
  if (unlistenProgress) {
    unlistenProgress();
    unlistenProgress = null;
  }
  if (unlistenToken) {
    unlistenToken();
    unlistenToken = null;
  }
  if (unlistenError) {
    unlistenError();
    unlistenError = null;
  }
}

export const usePipeline = create<PipelineStore>((set, get) => ({
  state: 'idle',
  meetingId: null,
  transcriptProgress: 0,
  summaryTokens: '',
  errorMessage: null,
  currentJobId: null,

  start: async (
    wavPath: string,
    sttBackend: 'whisper' | 'parakeet',
    language: string,
    anonymise: boolean,
  ) => {
    if (get().state !== 'idle') {
      return;
    }

    set({
      state: 'creating_meeting',
      meetingId: null,
      transcriptProgress: 0,
      summaryTokens: '',
      errorMessage: null,
      currentJobId: null,
    });

    unlistenProgress = await onMlProgress((event) => {
      const current = get();
      if (current.currentJobId === event.job_id && current.state === 'transcribing') {
        set({ transcriptProgress: event.percent });
      }
    });

    unlistenError = await onMlError((event) => {
      const current = get();
      if (current.currentJobId === event.job_id) {
        set({
          state: 'error',
          errorMessage: `${event.error}: ${event.details}`,
        });
        cleanupListeners();
      }
    });

    try {
      const timestamp = new Date().toISOString().replace(/[:.]/g, '-').split('T')[0];
      const meetingId = `meeting-${timestamp}-${Date.now()}`;
      const title = `Meeting ${new Date().toLocaleDateString()}`;

      await ipc.createMeeting({
        meeting_id: meetingId,
        title,
        audio_path: wavPath,
      });

      set({ meetingId, state: 'transcribing' });

      const transcribeJobId = `transcribe-${Date.now()}`;
      set({ currentJobId: transcribeJobId });

      const transcribeResult = await ipc.transcribe({
        job_id: transcribeJobId,
        audio_path: wavPath,
        meeting_id: meetingId,
        stt_backend: sttBackend,
        language,
        anonymise,
      });

      const words: Word[] = transcribeResult?.words ?? [];

      let pipelineWords: Word[] = words;
      let speakersForAnonymize: Array<{ id: string; label?: string }> | undefined;

      if (useSettings.getState().settings.enable_diarization) {
        set({ state: 'diarizing', transcriptProgress: 100 });
        const diarJobId = `diarize-${Date.now()}`;
        set({ currentJobId: diarJobId });
        const diarResult = await ipc.diarize({
          job_id: diarJobId,
          audio_path: wavPath,
          meeting_id: meetingId,
        });

        set({ state: 'aligning' });
        const alignJobId = `align-${Date.now()}`;
        set({ currentJobId: alignJobId });
        // When anonymise follows, the redacted transcript is the only one that
        // should hit disk — leave meeting_id off the align call so it stays
        // ephemeral. Anonymize will persist the redacted version directly.
        const alignResult = await ipc.align({
          job_id: alignJobId,
          words: pipelineWords,
          segments: diarResult.segments,
          meeting_id: anonymise ? undefined : meetingId,
        });
        pipelineWords = alignResult.words;

        const uniqueSpeakerIds = Array.from(
          new Set(diarResult.segments.map((s) => s.speaker_id)),
        );
        speakersForAnonymize = uniqueSpeakerIds.map((id) => ({ id }));
      }

      if (anonymise) {
        set({ state: 'anonymising' });
        const anonymizeJobId = `anonymize-${Date.now()}`;
        set({ currentJobId: anonymizeJobId });
        await ipc.anonymize({
          job_id: anonymizeJobId,
          meeting_id: meetingId,
          words: pipelineWords,
          speakers: speakersForAnonymize,
        });
      }

      // Defensive: if an ml:error event fired during the await and set state
      // to 'error', don't clobber it with 'done'. Same race in summarise() below.
      const after = get().state;
      if (
        after === 'transcribing'
        || after === 'diarizing'
        || after === 'aligning'
        || after === 'anonymising'
      ) {
        set({ state: 'done', transcriptProgress: 100, currentJobId: null });
      } else {
        set({ currentJobId: null });
      }
      cleanupListeners();
    } catch (err) {
      const message = err instanceof Error ? err.message : String(err);
      set({
        state: 'error',
        errorMessage: message,
        currentJobId: null,
      });
      cleanupListeners();
    }
  },

  summarise: async (
    meetingId: string,
    templateId: string,
    text: string,
    language: string = 'en',
    modelId?: string,
  ) => {
    const current = get();
    if (current.state === 'summarising' || current.state === 'transcribing') {
      return;
    }

    set({
      state: 'summarising',
      meetingId,
      summaryTokens: '',
      errorMessage: null,
    });

    unlistenToken = await onMlToken((event) => {
      const c = get();
      if (c.currentJobId === event.job_id && c.state === 'summarising') {
        set({ summaryTokens: c.summaryTokens + event.token });
      }
    });

    unlistenError = await onMlError((event) => {
      const c = get();
      if (c.currentJobId === event.job_id) {
        set({
          state: 'error',
          errorMessage: `${event.error}: ${event.details}`,
        });
        cleanupListeners();
      }
    });

    try {
      const summarizeJobId = `summarize-${Date.now()}`;
      set({ currentJobId: summarizeJobId });
      await ipc.summarize({
        job_id: summarizeJobId,
        meeting_id: meetingId,
        template_id: templateId,
        text,
        language,
        model_id: modelId,
      });
      // Defensive: an ml:error event may have fired during the await and
      // transitioned state to 'error'. Don't overwrite it.
      const after = get().state;
      if (after === 'summarising') {
        set({ state: 'done', currentJobId: null });
      } else {
        set({ currentJobId: null });
      }
      cleanupListeners();
    } catch (err) {
      const message = err instanceof Error ? err.message : String(err);
      set({
        state: 'error',
        errorMessage: message,
        currentJobId: null,
      });
      cleanupListeners();
    }
  },

  reset: () => {
    cleanupListeners();
    set({
      state: 'idle',
      meetingId: null,
      transcriptProgress: 0,
      summaryTokens: '',
      errorMessage: null,
      currentJobId: null,
    });
  },
}));
