/**
 * Chooses the recorder, once, and presents one interface to the rest of the app.
 *
 * The native Swift helper is preferred wherever the server can find it: it is
 * the only path on macOS that captures another application's audio. The
 * browser recorder is the zero-install fallback. Callers do not branch — they
 * call `recorder.start()` and get a WAV path back either way.
 */

import { ipc } from './ipc';
import { call } from './transport';
import { browserRecorder } from './browserCapture';

export type CaptureMode = 'native' | 'browser';

interface CaptureModeResponse {
  mode: CaptureMode;
  reason?: string;
  binary?: string;
}

let modePromise: Promise<CaptureModeResponse> | null = null;

/**
 * Resolved eagerly and cached, because `getDisplayMedia` must be called inside
 * the click that started the recording — an await for this on the way there
 * would spend the browser's user activation.
 */
export function captureMode(): Promise<CaptureModeResponse> {
  if (!modePromise) {
    modePromise = call<CaptureModeResponse>('capture_mode').catch((error) => {
      modePromise = null;
      throw error;
    });
  }
  return modePromise;
}

async function currentMode(): Promise<CaptureMode> {
  try {
    return (await captureMode()).mode;
  } catch {
    // Never block recording on a failed probe; the native path reports its own
    // errors clearly enough.
    return 'native';
  }
}

export const recorder = {
  /** Returns the path the WAV will land at (native) or the meeting id (browser). */
  start: async (meetingId?: string, inputDeviceId?: string): Promise<string> => {
    if ((await currentMode()) === 'browser') {
      return browserRecorder.start(meetingId, inputDeviceId);
    }
    const { path } = await ipc.startRecording({
      meeting_id: meetingId,
      input_device_uid: inputDeviceId,
    });
    return path;
  },

  pause: async (): Promise<void> => {
    if (browserRecorder.active) {
      browserRecorder.pause();
      return;
    }
    await ipc.pauseRecording();
  },

  resume: async (): Promise<void> => {
    if (browserRecorder.active) {
      browserRecorder.resume();
      return;
    }
    await ipc.resumeRecording();
  },

  stop: async (): Promise<void> => {
    if (browserRecorder.active) {
      await browserRecorder.stop();
      return;
    }
    await ipc.stopRecording();
  },
};
