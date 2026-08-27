import { create } from 'zustand';
import type { RecordingState, LevelSample, RecordingError } from '../types/recording';
import { recorder } from '../lib/capture';
import { useSettings } from './settings';
import { onAudioLevel, onAudioComplete, onAudioError } from '../lib/events';
import type { Unlisten as UnlistenFn } from '../lib/transport';

interface RecordingStore {
  state: RecordingState;
  elapsedSec: number;
  mic: number;
  system: number;
  anonymise: boolean;
  glossary: string[];
  error: RecordingError | null;
  wavPath: string | null;

  setState: (s: RecordingState) => void;
  setLevel: (l: LevelSample) => void;
  setError: (e: RecordingError | null) => void;
  toggleAnonymise: () => void;
  setGlossary: (g: string[]) => void;
  tickElapsed: () => void;
  setWavPath: (path: string | null) => void;
  reset: () => void;
}

export const useRecording = create<RecordingStore>((set) => ({
  state: 'idle',
  elapsedSec: 0,
  mic: 0,
  system: 0,
  anonymise: false,
  glossary: [],
  error: null,
  wavPath: null,

  setState: (s) => set({ state: s }),
  setLevel: (l) => set({ mic: l.mic, system: l.system }),
  setError: (e) => set({ error: e, state: e ? 'error' : 'idle' }),
  toggleAnonymise: () => set((state) => ({ anonymise: !state.anonymise })),
  setGlossary: (g) => set({ glossary: g }),
  tickElapsed: () => set((state) => ({ elapsedSec: state.elapsedSec + 1 })),
  setWavPath: (path) => set({ wavPath: path }),
  reset: () => set({
    state: 'idle',
    elapsedSec: 0,
    mic: 0,
    system: 0,
    error: null,
    wavPath: null,
  }),
}));

// Real recording implementation
let elapsedTimerId: ReturnType<typeof setInterval> | null = null;
let startTimeMs: number | null = null;
let unlistenLevel: UnlistenFn | null = null;
let unlistenComplete: UnlistenFn | null = null;
let unlistenError: UnlistenFn | null = null;

export async function startRecording(meetingId?: string): Promise<string | null> {
  const store = useRecording.getState();

  if (store.state !== 'idle' && store.state !== 'stopped') {
    return null;
  }

  // Reset state
  store.reset();
  store.setState('recording');

  // Set up event listeners
  unlistenLevel = await onAudioLevel((event) => {
    const current = useRecording.getState();
    if (current.state === 'recording') {
      current.setLevel({ mic: event.mic, system: event.system });
    } else if (current.state === 'paused' || current.state === 'stopped') {
      current.setLevel({ mic: 0, system: 0 });
    }
  });

  unlistenComplete = await onAudioComplete((event) => {
    const current = useRecording.getState();
    current.setState('stopped');
    current.setWavPath(event.path);
    current.setLevel({ mic: 0, system: 0 });
    stopElapsedTimer();
  });

  unlistenError = await onAudioError((event) => {
    const current = useRecording.getState();
    current.setError({
      code: event.code,
      message: event.message,
      hint: event.hint,
    });
    current.setLevel({ mic: 0, system: 0 });
    stopElapsedTimer();
  });

  // Start elapsed timer
  startTimeMs = Date.now();
  elapsedTimerId = setInterval(() => {
    const current = useRecording.getState();
    if (current.state === 'recording') {
      const nowMs = Date.now();
      const elapsedSec = Math.floor((nowMs - (startTimeMs || nowMs)) / 1000);
      useRecording.setState({ elapsedSec });
    }
  }, 1000);

  // Start the recording. Read the input device from the settings store at
  // call time (not import time) so the user's most-recent picker selection is
  // what reaches the capture helper.
  try {
    const deviceId = useSettings.getState().settings.audio_input_device_id;
    return await recorder.start(meetingId, deviceId);
  } catch (err) {
    store.setError({
      code: 'START_FAILED',
      message: err instanceof Error ? err.message : String(err),
    });
    stopElapsedTimer();
    cleanupListeners();
    return null;
  }
}

export async function pauseRecording() {
  const store = useRecording.getState();
  if (store.state !== 'recording') {
    return;
  }

  try {
    await recorder.pause();
    store.setState('paused');
  } catch (err) {
    store.setError({
      code: 'PAUSE_FAILED',
      message: err instanceof Error ? err.message : String(err),
    });
  }
}

export async function resumeRecording() {
  const store = useRecording.getState();
  if (store.state !== 'paused') {
    return;
  }

  try {
    await recorder.resume();
    store.setState('recording');
  } catch (err) {
    store.setError({
      code: 'RESUME_FAILED',
      message: err instanceof Error ? err.message : String(err),
    });
  }
}

export async function stopRecording() {
  const store = useRecording.getState();
  if (store.state !== 'recording' && store.state !== 'paused') {
    return;
  }

  try {
    await recorder.stop();
    // State will transition to 'stopped' when we receive the 'complete' event
  } catch (err) {
    store.setError({
      code: 'STOP_FAILED',
      message: err instanceof Error ? err.message : String(err),
    });
    stopElapsedTimer();
  }
}

function stopElapsedTimer() {
  if (elapsedTimerId) {
    clearInterval(elapsedTimerId);
    elapsedTimerId = null;
  }
  startTimeMs = null;
}

function cleanupListeners() {
  if (unlistenLevel) {
    unlistenLevel();
    unlistenLevel = null;
  }
  if (unlistenComplete) {
    unlistenComplete();
    unlistenComplete = null;
  }
  if (unlistenError) {
    unlistenError();
    unlistenError = null;
  }
}
