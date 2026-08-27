import { create } from 'zustand';
import { emit } from '../lib/transport';
import { ipc } from '../lib/ipc';
import { onMlProgress } from '../lib/events';
import type { Word } from '../types/meeting';
import type { Unlisten as UnlistenFn } from '../lib/transport';

interface LiveTranscriptStore {
  active: boolean;
  requestId: string | null;
  words: Word[];
  error: string | null;
  /**
   * True while the sidecar is cold-loading the Parakeet model (the first
   * transcribe_window call after process start). Set by an ml:progress event
   * whose job_id matches our requestId; cleared when we get a real result.
   * Live overlay shows "Loading model..." instead of "Listening..." while true.
   */
  warming: boolean;

  start: (filePath: string, backend: 'whisper' | 'parakeet', language?: string) => void;
  stop: () => void;
}

let pollHandle: ReturnType<typeof setInterval> | null = null;
let inFlight = false;
let consecutiveErrors = 0;
let unlistenWarming: UnlistenFn | null = null;

// Compare two word lists by joined-text content. A new poll that returns
// the exact same words as the previous one would still produce a fresh
// array reference (and trigger React reconciliation against new objects)
// — short-circuiting on equal content keeps the rendered DOM stable.
function wordsEqual(a: Word[], b: Word[]): boolean {
  if (a.length !== b.length) return false;
  for (let i = 0; i < a.length; i++) {
    if (a[i].text !== b[i].text) return false;
    if (a[i].start !== b[i].start) return false;
    if (a[i].end !== b[i].end) return false;
  }
  return true;
}

// Stop polling after this many consecutive failures. The first run when
// Parakeet isn't downloaded will fail repeatedly — we'd rather surface one
// clear error than spam the overlay and the user's CPU.
const MAX_CONSECUTIVE_ERRORS = 2;

export const useLiveTranscript = create<LiveTranscriptStore>((set, get) => ({
  active: false,
  requestId: null,
  words: [],
  error: null,
  warming: false,

  start: (filePath, backend, language = 'en') => {
    if (get().active) return;

    const requestId = `live-${Date.now()}`;
    consecutiveErrors = 0;
    set({ active: true, requestId, words: [], error: null, warming: false });

    // Subscribe to ml:progress to catch the "Loading Parakeet model..." event
    // emitted from handle_transcribe_window when the singleton is cold. The
    // sidecar routes that event via request_id (set as job_id on the Progress
    // envelope) so we filter by our requestId — pipeline.ts filters by its
    // own currentJobId (transcribe-<ts>) so the two listeners don't collide.
    onMlProgress((event) => {
      const s = get();
      if (!s.active || s.requestId !== event.job_id) return;
      // Heuristic: any progress event matching our requestId during the cold
      // window is a "warming" signal. Real per-window decode progress is not
      // emitted from transcribe_window today.
      set({ warming: true });
      // Mirror to the overlay window so its "Loading model..." text appears
      // even though the overlay doesn't subscribe to ml:progress directly.
      emit('live-warming', { request_id: requestId, message: event.message }).catch(() => {});
    })
      .then((unlisten) => {
        // Only stash if start() is still active — if stop() ran first, drop it.
        if (get().active && get().requestId === requestId) {
          unlistenWarming = unlisten;
        } else {
          unlisten();
        }
      })
      .catch(() => {});

    const poll = async () => {
      if (inFlight) return;
      const s = get();
      if (!s.active || !s.requestId) return;
      inFlight = true;
      try {
        const result = await ipc.transcribeWindow({
          request_id: s.requestId,
          file_path: filePath,
          window_s: 8.0,
          language,
          stt_backend: backend,
        });
        consecutiveErrors = 0;
        if (get().active && get().requestId === s.requestId) {
          const accumulated = get().words;
          const windowStart = result?.window_start_s ?? 0;
          const windowWords = result?.words ?? [];
          // First successful result clears the cold-load placeholder.
          if (get().warming) {
            set({ warming: false });
          }
          // Merge: drop any previously-emitted words that overlap with the new
          // window (they get superseded by fresher decode), then append new words.
          // A word overlaps if its end time is after the window starts.
          const cumulative = accumulated.filter((w) => w.end <= windowStart).concat(windowWords);
          // Only update when the word content actually changed. Polling the
          // same window twice can return an identical decoding — re-setting
          // the array would force every <span> to re-mount even though no
          // visible character changed.
          if (!wordsEqual(get().words, cumulative)) {
            set({ words: cumulative, error: null });
            emit('live-words', { request_id: s.requestId, words: cumulative, warming: false }).catch(() => {});
          } else if (get().error !== null) {
            set({ error: null });
          }
        }
      } catch (err) {
        consecutiveErrors += 1;
        const message = err instanceof Error ? err.message : String(err);
        set({
          error:
            consecutiveErrors >= MAX_CONSECUTIVE_ERRORS
              ? `Live transcript disabled — ${message}. Download the Parakeet model in Settings.`
              : message,
        });
        if (consecutiveErrors >= MAX_CONSECUTIVE_ERRORS) {
          // Give up polling — recording itself continues, only the live
          // preview is disabled. The user can still see the final transcript
          // after stopping the recording.
          if (pollHandle) {
            clearInterval(pollHandle);
            pollHandle = null;
          }
          set({ active: false });
          emit('live-stop', {}).catch(() => {});
        }
      } finally {
        inFlight = false;
      }
    };

    pollHandle = setInterval(poll, 2500);
  },

  stop: () => {
    if (pollHandle) {
      clearInterval(pollHandle);
      pollHandle = null;
    }
    if (unlistenWarming) {
      unlistenWarming();
      unlistenWarming = null;
    }
    inFlight = false;
    set({ active: false, requestId: null, warming: false });
    emit('live-stop', {}).catch(() => {});
  },
}));
