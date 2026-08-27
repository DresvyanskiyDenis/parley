import { useEffect } from 'react';
import { RouterProvider } from '@tanstack/react-router';
import { router } from './router';
import Overlay from './views/Overlay';
import { startWarmup } from './lib/warmup';
import { useSettings, PYTHON_SETTINGS_KEYS } from './state/settings';
import { ipc } from './lib/ipc';

function App() {
  // The recording popup is opened with `?overlay=1` for the floating live
  // transcript. Same bundle, different root component — avoids shipping a
  // second HTML entry point.
  const isOverlay =
    typeof window !== 'undefined' && window.location.search.includes('overlay=1');

  // Main window only — kick off model warmup so the first recording's live
  // preview isn't blocked on Parakeet's cold-load (§5.5+§5.6 UAT 2026-05-20).
  // The overlay window must NOT trigger warmup; it's a satellite that mirrors
  // the main window's state. Hook called unconditionally to satisfy React's
  // Rules of Hooks — the body guards on `isOverlay`.
  useEffect(() => {
    if (isOverlay) return;
    startWarmup().catch((err) => console.warn('startWarmup failed:', err));
  }, [isOverlay]);

  // Push the persisted JS settings to the Python sidecar on boot. JS hydrates
  // from localStorage but the sidecar singleton restarts with hardcoded
  // defaults every launch (e.g. default_small_model="qwen3.5:9b"). Without
  // this sync, summarise/anonymise read stale defaults until the user
  // re-touches a field in Settings (which triggers an incremental sync).
  // Main window only — overlay shouldn't drive sidecar config.
  //
  // Only send keys the Python `Settings` schema knows; JS-only fields
  // (storage_path, theme, audio_input_device_id) would make apply_updates
  // raise ValueError("unknown settings fields").
  useEffect(() => {
    if (isOverlay) return;
    const current = useSettings.getState().settings;
    const updates: Record<string, unknown> = {};
    for (const k of PYTHON_SETTINGS_KEYS) updates[k] = current[k];
    ipc
      .updateSettings({ updates })
      .catch((err) => console.warn('boot settings sync failed:', err));
  }, [isOverlay]);

  if (isOverlay) {
    return <Overlay />;
  }
  return <RouterProvider router={router} />;
}

export default App;
