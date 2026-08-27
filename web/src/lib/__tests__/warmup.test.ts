import { describe, it, expect, beforeEach, vi } from 'vitest';

// Hoisted so the doMock factory in beforeEach can reference it.
const { ipcMocks } = vi.hoisted(() => ({
  ipcMocks: {
    prefetchModel: vi.fn(),
  },
}));

vi.mock('../ipc', () => ({
  ipc: ipcMocks,
}));

import { plannedWarmupKinds, startWarmup, useWarmup, resetWarmupGuard } from '../warmup';
import { useSettings } from '../../state/settings';

const baseSettings = {
  storage_path: '~/Library/Application Support/Stenopad',
  llm_backend: 'ollama' as const,
  ollama_host: 'http://localhost:11434',
  openai_base_url: 'http://127.0.0.1:8888/v1',
  openai_api_key: 'not-needed',
  default_small_model: 'qwen3.5:9b',
  default_large_model: 'qwen3.5:27b',
  stt_model: 'mlx-community/whisper-large-v3-turbo',
  stt_engine_live: 'parakeet' as const,
  stt_engine_final: 'whisper' as const,
  language: 'en' as const,
  parakeet_model: 'mlx-community/parakeet-tdt-0.6b-v2',
  diarization_model: 'pyannote/speaker-diarization-3.1',
  ner_gliner_model: 'knowledgator/gliner-pii-base-v1.0',
  enable_diarization: false,
  vocab_boost: [],
  retention_days: null,
  theme: 'dark' as const,
  audio_input_device_id: 'default',
};

describe('warmup', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    resetWarmupGuard();
    useWarmup.setState({ statuses: {}, errors: {} });
    useSettings.setState({ settings: baseSettings });
    // Default: all prefetches succeed.
    ipcMocks.prefetchModel.mockImplementation(async (args: { kind: string }) => ({
      request_id: 'x',
      kind: args.kind,
      ok: true,
      message: '',
    }));
  });

  it('plans parakeet + whisper when stt_engine_final=whisper', () => {
    useSettings.setState({ settings: { ...baseSettings, stt_engine_final: 'whisper' } });
    expect(plannedWarmupKinds()).toEqual(['stt_parakeet', 'stt_whisper']);
  });

  it('plans only parakeet when stt_engine_final=parakeet', () => {
    useSettings.setState({ settings: { ...baseSettings, stt_engine_final: 'parakeet' } });
    expect(plannedWarmupKinds()).toEqual(['stt_parakeet']);
  });

  it('does NOT plan diarization (when off) or ner from boot', () => {
    for (const engine of ['parakeet', 'whisper'] as const) {
      useSettings.setState({
        settings: { ...baseSettings, stt_engine_final: engine, enable_diarization: false },
      });
      const kinds = plannedWarmupKinds();
      expect(kinds).not.toContain('diarization');
      expect(kinds).not.toContain('ner');
    }
  });

  it('plans diarization when enable_diarization=true', () => {
    useSettings.setState({
      settings: { ...baseSettings, stt_engine_final: 'parakeet', enable_diarization: true },
    });
    expect(plannedWarmupKinds()).toEqual(['stt_parakeet', 'diarization']);
  });

  it('startWarmup dispatches ipc.prefetchModel for each planned kind', async () => {
    useSettings.setState({ settings: { ...baseSettings, stt_engine_final: 'whisper' } });
    await startWarmup();

    expect(ipcMocks.prefetchModel).toHaveBeenCalledTimes(2);
    const calledKinds = ipcMocks.prefetchModel.mock.calls.map((c) => c[0].kind);
    expect(calledKinds.sort()).toEqual(['stt_parakeet', 'stt_whisper']);

    const statuses = useWarmup.getState().statuses;
    expect(statuses.stt_parakeet).toBe('ready');
    expect(statuses.stt_whisper).toBe('ready');
  });

  it('startWarmup with parakeet-final dispatches only parakeet', async () => {
    useSettings.setState({ settings: { ...baseSettings, stt_engine_final: 'parakeet' } });
    await startWarmup();

    expect(ipcMocks.prefetchModel).toHaveBeenCalledTimes(1);
    expect(ipcMocks.prefetchModel.mock.calls[0][0].kind).toBe('stt_parakeet');
    expect(useWarmup.getState().statuses.stt_parakeet).toBe('ready');
  });

  it('marks status=failed when prefetch returns ok=false', async () => {
    useSettings.setState({ settings: { ...baseSettings, stt_engine_final: 'parakeet' } });
    ipcMocks.prefetchModel.mockResolvedValueOnce({
      request_id: 'x',
      kind: 'stt_parakeet',
      ok: false,
      message: 'no internet',
    });
    await startWarmup();
    expect(useWarmup.getState().statuses.stt_parakeet).toBe('failed');
  });

  it('keeps the backend\'s own explanation of the failure', async () => {
    // The panel used to blame the network no matter what actually happened,
    // so a PackageNotFoundError and a flat wifi read identically.
    useSettings.setState({ settings: { ...baseSettings, stt_engine_final: 'parakeet' } });
    ipcMocks.prefetchModel.mockResolvedValueOnce({
      request_id: 'x',
      kind: 'stt_parakeet',
      ok: false,
      message: 'OSError: We couldn\'t connect to huggingface.co',
    });
    await startWarmup();
    expect(useWarmup.getState().errors.stt_parakeet).toBe(
      'OSError: We couldn\'t connect to huggingface.co',
    );
  });

  it('records the transport error when the call rejects outright', async () => {
    useSettings.setState({ settings: { ...baseSettings, stt_engine_final: 'parakeet' } });
    ipcMocks.prefetchModel.mockRejectedValueOnce(new Error('IPC down'));
    await startWarmup();
    expect(useWarmup.getState().errors.stt_parakeet).toContain('IPC down');
  });

  it('clears a previous run\'s errors on reset', async () => {
    useWarmup.setState({ errors: { stt_parakeet: 'stale' } });
    useWarmup.getState().reset();
    expect(useWarmup.getState().errors).toEqual({});
  });

  it('marks status=failed when prefetch rejects', async () => {
    useSettings.setState({ settings: { ...baseSettings, stt_engine_final: 'parakeet' } });
    ipcMocks.prefetchModel.mockRejectedValueOnce(new Error('IPC down'));
    await startWarmup();
    expect(useWarmup.getState().statuses.stt_parakeet).toBe('failed');
  });

  it('is idempotent — second startWarmup is a no-op until resetWarmupGuard', async () => {
    useSettings.setState({ settings: { ...baseSettings, stt_engine_final: 'parakeet' } });
    await startWarmup();
    expect(ipcMocks.prefetchModel).toHaveBeenCalledTimes(1);
    await startWarmup();
    expect(ipcMocks.prefetchModel).toHaveBeenCalledTimes(1);
    resetWarmupGuard();
    await startWarmup();
    expect(ipcMocks.prefetchModel).toHaveBeenCalledTimes(2);
  });

  it('summary() reports "All models ready" once everything succeeds', async () => {
    useSettings.setState({ settings: { ...baseSettings, stt_engine_final: 'whisper' } });
    await startWarmup();
    expect(useWarmup.getState().summary()).toBe('All models ready');
  });

  it('summary() lists failed kinds when some prefetches fail', async () => {
    useSettings.setState({ settings: { ...baseSettings, stt_engine_final: 'whisper' } });
    ipcMocks.prefetchModel.mockImplementation(async (args: { kind: string }) => ({
      request_id: 'x',
      kind: args.kind,
      ok: args.kind === 'stt_parakeet',
      message: '',
    }));
    await startWarmup();
    const summary = useWarmup.getState().summary();
    expect(summary).toContain('Failed');
    expect(summary).toContain('whisper');
  });
});
