// Model warmup — fires ipc.prefetchModel on app boot for the model kinds
// that current settings will actually use, so the first real call doesn't
// block on cold-loading the weights.
//
// Scope decisions (UAT 2026-05-20, §5.5+§5.6):
//   - stt_parakeet: always warm. Live preview uses it regardless of final
//     STT backend, and the polling loop (every 2.5s) is what the user sees
//     blank on a cold start.
//   - stt_whisper: only when settings.stt_engine_final === 'whisper'. No
//     point loading ~3GB of weights if Parakeet is the final-stage engine.
//   - diarization: warm when settings.enable_diarization is true (default).
//     §5.10 wired diarize+align into the auto-pipeline; pyannote cold-load
//     (~30s first run, ~5-10s warm) is now on the user-visible Stop→Done
//     path. Toggling the setting off (e.g. single-speaker recordings) skips
//     the prefetch and avoids the ~1GB weight download on first launch.
//   - ner: SKIPPED from boot warmup. Anonymise is a per-recording toggle
//     (useRecording.anonymise) that defaults off — not a global setting.
//     We don't preemptively load GLiNER on the chance the user might flip
//     the toggle later. First anonymise call cold-loads it.
//
// TODO(future): If we ever add a global "diarize on" setting, gate
// diarization prefetch on it here. Same for a global "always anonymise".
import { create } from 'zustand';
import { ipc } from './ipc';
import { listen } from './transport';
import { useSettings } from '../state/settings';

export type WarmupKind = 'stt_parakeet' | 'stt_whisper' | 'diarization' | 'ner';
export type WarmupStatus = 'pending' | 'loading' | 'ready' | 'failed';

/**
 * Byte-level progress for one warming model, sourced from the
 * `prefetch_model_progress` message on the `ml-progress` transport event
 * (`{kind, completed, total, file, status}` — `completed`/`total` are bytes,
 * either may be null). `startedAt` is what a determinate-free row leans on:
 * a model already sitting in the local cache never streams a single byte,
 * so the elapsed clock is the only thing that proves the app is still
 * working rather than hung. See docs/DESIGN.md structural rule 4.
 */
export interface WarmupProgress {
  completed: number | null;
  total: number | null;
  file?: string;
  status?: string;
  startedAt: number;
}

interface WarmupState {
  statuses: Partial<Record<WarmupKind, WarmupStatus>>;
  progress: Partial<Record<WarmupKind, WarmupProgress>>;
  /**
   * Why a kind failed, straight from the backend's `prefetch_model_result`
   * message (or the transport error, when the call never got that far). The
   * panel used to substitute a fixed "check your connection" line for every
   * failure, which made a missing dependency, a gated repo and an actual
   * network outage all read the same — and left nothing to act on.
   */
  errors: Partial<Record<WarmupKind, string>>;
  /** Aggregate human-readable label, e.g. "Loading parakeet, whisper" or "All models ready". */
  summary: () => string;
  /** Whether anything is still loading. */
  isLoading: () => boolean;
  /** Whether every dispatched kind finished (ready OR failed). */
  isDone: () => boolean;
  setStatus: (kind: WarmupKind, status: WarmupStatus, error?: string) => void;
  setProgress: (kind: WarmupKind, progress: WarmupProgress) => void;
  reset: () => void;
}

export const useWarmup = create<WarmupState>((set, get) => ({
  statuses: {},
  progress: {},
  errors: {},
  setStatus: (kind, status, error) =>
    set((s) => ({
      statuses: { ...s.statuses, [kind]: status },
      errors: error ? { ...s.errors, [kind]: error } : s.errors,
    })),
  setProgress: (kind, progress) =>
    set((s) => ({ progress: { ...s.progress, [kind]: progress } })),
  reset: () => set({ statuses: {}, progress: {}, errors: {} }),
  summary: () => {
    const { statuses } = get();
    const kinds = Object.keys(statuses) as WarmupKind[];
    if (kinds.length === 0) return '';
    const loading = kinds.filter((k) => statuses[k] === 'loading' || statuses[k] === 'pending');
    const failed = kinds.filter((k) => statuses[k] === 'failed');
    if (loading.length === 0 && failed.length === 0) {
      return 'All models ready';
    }
    const parts: string[] = [];
    if (loading.length > 0) {
      parts.push(`Loading: ${loading.map(shortLabel).join(', ')}`);
    }
    if (failed.length > 0) {
      parts.push(`Failed: ${failed.map(shortLabel).join(', ')}`);
    }
    return parts.join(' · ');
  },
  isLoading: () => {
    const { statuses } = get();
    return Object.values(statuses).some((s) => s === 'loading' || s === 'pending');
  },
  isDone: () => {
    const { statuses } = get();
    const values = Object.values(statuses);
    if (values.length === 0) return false;
    return values.every((s) => s === 'ready' || s === 'failed');
  },
}));

// Lowercase by design — summary() sentences read as "Loading: parakeet,
// whisper", and the Record view's warmup panel capitalises for display via
// CSS (`.warmup-row__label { text-transform: capitalize }`) rather than a
// second label function, so there is exactly one source of truth per kind.
export function shortLabel(kind: WarmupKind): string {
  switch (kind) {
    case 'stt_parakeet':
      return 'parakeet';
    case 'stt_whisper':
      return 'whisper';
    case 'diarization':
      return 'diarization';
    case 'ner':
      return 'ner';
  }
}

/** Determine which kinds to prefetch based on current settings. */
export function plannedWarmupKinds(): WarmupKind[] {
  const { settings } = useSettings.getState();
  const kinds: WarmupKind[] = ['stt_parakeet'];
  if (settings.stt_engine_final === 'whisper') {
    kinds.push('stt_whisper');
  }
  if (settings.enable_diarization) {
    kinds.push('diarization');
  }
  // See file header for why ner is skipped from boot.
  return kinds;
}

let warmupStarted = false;

/**
 * Kick off warmup for the kinds determined by current settings.
 * Idempotent: subsequent calls are no-ops until `resetWarmupGuard()` is invoked.
 * Each kind dispatches in parallel; per-kind status flows through `useWarmup`.
 */
export async function startWarmup(): Promise<void> {
  if (warmupStarted) return;
  warmupStarted = true;

  const kinds = plannedWarmupKinds();
  const store = useWarmup.getState();
  store.reset();
  for (const k of kinds) {
    store.setStatus(k, 'pending');
  }

  // Registered before dispatch so no early byte-progress event is missed.
  // `data.kind` is an HfKind (a superset that also includes 'llm' — the
  // summariser model prefetched on-demand elsewhere, not at boot) so we
  // filter down to the kinds this run actually planned.
  const unlisten = await listen<{ type: string; [k: string]: unknown }>(
    'ml-progress',
    (data) => {
      if (data.type !== 'prefetch_model_progress') return;
      const kind = data.kind as WarmupKind;
      if (!kinds.includes(kind)) return;
      const prev = useWarmup.getState().progress[kind];
      useWarmup.getState().setProgress(kind, {
        completed: (data.completed as number | null | undefined) ?? null,
        total: (data.total as number | null | undefined) ?? null,
        file: (data.file as string | undefined) ?? undefined,
        status: (data.status as string | undefined) ?? undefined,
        startedAt: prev?.startedAt ?? Date.now(),
      });
    },
  );

  await Promise.all(
    kinds.map(async (kind) => {
      useWarmup.getState().setStatus(kind, 'loading');
      useWarmup.getState().setProgress(kind, { completed: null, total: null, startedAt: Date.now() });
      try {
        const result = await ipc.prefetchModel({
          request_id: `warmup-${kind}-${Date.now()}`,
          kind,
        });
        useWarmup
          .getState()
          .setStatus(kind, result.ok ? 'ready' : 'failed', result.ok ? undefined : result.message);
      } catch (err) {
        // Prefetch handler in Python catches its own errors and returns ok=false,
        // so reaching this catch usually means an IPC/transport failure.
        console.warn(`warmup failed for ${kind}:`, err);
        useWarmup.getState().setStatus(kind, 'failed', String(err));
      }
    }),
  );

  unlisten();
}

/** Test-only: allow re-running warmup in test cases. */
export function resetWarmupGuard(): void {
  warmupStarted = false;
}
