/**
 * Typed wrappers over the transport's event bus.
 *
 * Same seven channels the Tauri build exposed, same payload shapes — only the
 * carrier changed, so every caller in `state/` and `views/` is untouched.
 * Unlike Tauri's `listen`, the transport hands the payload straight to the
 * callback, so there is no `e.payload` to unwrap here.
 */

import { listen } from './transport';
import type {
  AudioLevelEvent,
  AudioStateEvent,
  AudioCompleteEvent,
  AudioErrorEvent,
  MlProgressEvent,
  MlTokenEvent,
  MlErrorEvent,
} from '../types/ipc-events';

/** Mic + system peak levels, ~10 Hz while recording. */
export function onAudioLevel(callback: (event: AudioLevelEvent) => void) {
  return listen<AudioLevelEvent>('audio:level', callback);
}

/** idle | recording | paused | stopping transitions from the capture helper. */
export function onAudioState(callback: (event: AudioStateEvent) => void) {
  return listen<AudioStateEvent>('audio:state', callback);
}

/** Fired once the WAV is closed and flushed to disk. */
export function onAudioComplete(callback: (event: AudioCompleteEvent) => void) {
  return listen<AudioCompleteEvent>('audio:complete', callback);
}

/** Capture failures: permission denied, device lost, helper died. */
export function onAudioError(callback: (event: AudioErrorEvent) => void) {
  return listen<AudioErrorEvent>('audio:error', callback);
}

/** Percent + message updates from long-running ML jobs. */
export function onMlProgress(callback: (event: MlProgressEvent) => void) {
  return listen<MlProgressEvent>('ml:progress', callback);
}

/** Token-by-token LLM output for streaming summaries. */
export function onMlToken(callback: (event: MlTokenEvent) => void) {
  return listen<MlTokenEvent>('ml:token', callback);
}

/** ML failures, also delivered as a rejection to the originating call. */
export function onMlError(callback: (event: MlErrorEvent) => void) {
  return listen<MlErrorEvent>('ml:error', callback);
}
