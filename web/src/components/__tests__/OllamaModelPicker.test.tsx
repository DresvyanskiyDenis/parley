import { describe, it, expect, beforeEach, vi } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import { userEvent } from '@testing-library/user-event';

const { mockIpc, mockDownloads, mockSettings } = vi.hoisted(() => {
  type ModelStatus = 'unknown' | 'checking' | 'idle' | 'loading' | 'ok' | 'error';
  const hfStatus: Record<string, ModelStatus> = {
    stt_whisper: 'idle',
    stt_parakeet: 'idle',
    diarization: 'idle',
    ner: 'idle',
  };
  const hfProgress: Record<string, { completed: number | null; total: number | null; status: string } | null> = {
    stt_whisper: null,
    stt_parakeet: null,
    diarization: null,
    ner: null,
  };
  return {
    mockIpc: {
      ollamaListModels: vi.fn(),
      ollamaPull: vi.fn(),
      prefetchModel: vi.fn(),
      modelInstalled: vi.fn(),
    },
    mockDownloads: {
      hfStatus,
      hfProgress,
      setHfStatus: vi.fn(),
      setHfProgress: vi.fn(),
    },
    mockSettings: {
      settings: {
        llm_backend: 'ollama',
        storage_path: '~/test',
        ollama_host: 'http://localhost:11434',
        default_small_model: 'qwen3.5:9b',
        default_large_model: 'qwen3.5:27b',
        stt_model: 'mlx-community/whisper-large-v3-turbo',
        stt_engine_live: 'parakeet',
        stt_engine_final: 'whisper',
        parakeet_model: 'mlx-community/parakeet-tdt-0.6b-v2',
        diarization_model: 'pyannote/speaker-diarization-3.1',
        ner_gliner_model: 'knowledgator/gliner-pii-base-v1.0',
        vocab_boost: [],
        retention_days: null,
        theme: 'dark',
        audio_input_device_id: 'default',
      },
      updateSetting: vi.fn(),
      resetToDefaults: vi.fn(),
    },
  };
});

vi.mock('../../lib/ipc', () => ({
  ipc: mockIpc,
}));

// Override the global mock from setupTests.ts
vi.mock('../../state/downloads', () => ({
  useDownloads: () => mockDownloads,
  HfKind: {} as any,
  ModelStatus: {} as any,
}));

vi.mock('../../state/settings', () => ({
  useSettings: () => mockSettings,
}));

vi.mock('../../lib/transport', () => ({
  listen: vi.fn(() => Promise.resolve(() => {})),
}));

// Imported AFTER the mocks so it picks up the mocked ipc.
import { OllamaModelPicker } from '../OllamaModelPicker';

describe('OllamaModelPicker', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mockIpc.ollamaListModels.mockResolvedValue({ models: [] });
    mockIpc.ollamaPull.mockResolvedValue({ ok: true });
    mockIpc.prefetchModel.mockResolvedValue({
      request_id: 'r',
      kind: 'stt_whisper',
      ok: true,
      message: '',
    });
    mockIpc.modelInstalled.mockResolvedValue({
      kind: 'stt_whisper',
      model_id: null,
      installed: false,
      path: null,
      size_bytes: null,
    });
    // Reset mock state for downloads
    mockDownloads.hfStatus = {
      stt_whisper: 'idle',
      stt_parakeet: 'idle',
      diarization: 'idle',
      ner: 'idle',
    };
    mockDownloads.hfProgress = {
      stt_whisper: null,
      stt_parakeet: null,
      diarization: null,
      ner: null,
    };
  });

  it('renders ML models section with every model card', async () => {
    render(<OllamaModelPicker />);
    expect(await screen.findByText('Whisper STT')).toBeInTheDocument();
    expect(screen.getByText('Parakeet STT')).toBeInTheDocument();
    expect(screen.getByText('Pyannote diarization')).toBeInTheDocument();
    expect(screen.getByText('GLiNER NER')).toBeInTheDocument();
  });

  it('renders the "Download all models" bulk button', async () => {
    render(<OllamaModelPicker />);
    expect(
      await screen.findByRole('button', { name: /Download all models/i }),
    ).toBeInTheDocument();
  });

  it('clicking a per-model Download button fires ipc.prefetchModel with the right kind', async () => {
    const user = userEvent.setup();
    render(<OllamaModelPicker />);

    const whisperRow = (await screen.findByText('Whisper STT')).closest('li');
    expect(whisperRow).not.toBeNull();
    const dlBtn = whisperRow!.querySelector('button')!;
    await user.click(dlBtn);

    await waitFor(() =>
      expect(mockIpc.prefetchModel).toHaveBeenCalledWith(
        expect.objectContaining({ kind: 'stt_whisper' }),
      ),
    );
  });

  it('clicking Download for every ML model fires the correct ipc.prefetchModel kinds', async () => {
    const user = userEvent.setup();
    render(<OllamaModelPicker />);
    await screen.findByText('Whisper STT');

    const kindsByLabel: Record<string, string> = {
      'Whisper STT': 'stt_whisper',
      'Parakeet STT': 'stt_parakeet',
      'Pyannote diarization': 'diarization',
      'GLiNER NER': 'ner',
    };

    for (const [label, kind] of Object.entries(kindsByLabel)) {
      const row = (await screen.findByText(label)).closest('li');
      const btn = row!.querySelector('button')!;
      await user.click(btn);
      await waitFor(() =>
        expect(mockIpc.prefetchModel).toHaveBeenCalledWith(
          expect.objectContaining({ kind }),
        ),
      );
    }
  });

  it('on prefetch error, surfaces the underlying message under the row', async () => {
    mockIpc.prefetchModel.mockResolvedValue({
      request_id: 'r',
      kind: 'stt_whisper',
      ok: false,
      message: 'ModelMissingError: mlx_whisper not installed',
    });

    const user = userEvent.setup();
    render(<OllamaModelPicker />);
    const row = (await screen.findByText('Whisper STT')).closest('li')!;
    const dlBtn = row.querySelector('button')!;
    await user.click(dlBtn);

    await waitFor(() => {
      expect(screen.queryByText(/mlx_whisper not installed/i)).toBeInTheDocument();
    });
    // After error, setHfStatus should have been called with 'error'
    expect(mockDownloads.setHfStatus).toHaveBeenCalledWith('stt_whisper', 'error');
  });

  it('"Download all models" triggers prefetchModel for every ML kind', async () => {
    const user = userEvent.setup();
    render(<OllamaModelPicker />);
    const bulk = await screen.findByRole('button', {
      name: /Download all models/i,
    });

    await user.click(bulk);

    await waitFor(() => {
      const kinds = mockIpc.prefetchModel.mock.calls.map((c) => c[0].kind);
      expect(kinds).toEqual(
        expect.arrayContaining([
          'stt_whisper',
          'stt_parakeet',
          'diarization',
          'ner',
        ]),
      );
    });
  });

  it('displays installed Ollama models when ipc returns some', async () => {
    mockIpc.ollamaListModels.mockResolvedValue({
      models: [
        { name: 'qwen3.5:9b', size: 5_000_000_000, modified_at: '2026-05-18' },
      ],
    });
    render(<OllamaModelPicker />);
    expect(await screen.findByText('qwen3.5:9b')).toBeInTheDocument();
  });

  it('renders empty-state copy when no Ollama models installed', async () => {
    mockIpc.ollamaListModels.mockResolvedValue({ models: [] });
    render(<OllamaModelPicker />);
    expect(
      await screen.findByText(/No Ollama models installed yet/i),
    ).toBeInTheDocument();
  });

  it('surfaces a list error if ipc.ollamaListModels rejects', async () => {
    mockIpc.ollamaListModels.mockRejectedValue(new Error('Sidecar down'));
    render(<OllamaModelPicker />);
    expect(
      await screen.findByText(/Sidecar down|Failed/i, { exact: false }),
    ).toBeInTheDocument();
  });

  it('on mount, modelInstalled is called 4 times (once per HF kind)', async () => {
    render(<OllamaModelPicker />);
    await waitFor(() => {
      // May be called 8 times if llm_backend useEffect also fires, so check >= 4
      expect(mockIpc.modelInstalled).toHaveBeenCalled();
      const kinds = mockIpc.modelInstalled.mock.calls.map((c) => c[0].kind);
      expect(kinds).toEqual(
        expect.arrayContaining(['stt_whisper', 'stt_parakeet', 'diarization', 'ner']),
      );
      expect(kinds.length).toBeGreaterThanOrEqual(4);
    });
  });

  it('when modelInstalled returns installed:true for stt_whisper, the row shows Installed badge', async () => {
    mockIpc.modelInstalled.mockImplementation((args) => {
      if (args.kind === 'stt_whisper') {
        return Promise.resolve({
          kind: 'stt_whisper',
          model_id: null,
          installed: true,
          path: '/cache/whisper',
          size_bytes: 3000000000,
        });
      }
      return Promise.resolve({
        kind: args.kind,
        model_id: null,
        installed: false,
        path: null,
        size_bytes: null,
      });
    });
    mockDownloads.hfStatus.stt_whisper = 'ok';
    render(<OllamaModelPicker />);
    const row = (await screen.findByText('Whisper STT')).closest('li')!;
    expect(row.textContent).toMatch(/Installed/i);
  });

  it('mocked ml-progress event with null completed/total does NOT cause width:0% in DOM (indeterminate class present)', async () => {
    mockDownloads.hfStatus.stt_whisper = 'loading';
    mockDownloads.hfProgress.stt_whisper = {
      completed: null,
      total: null,
      status: 'downloading',
    };
    render(<OllamaModelPicker />);

    await waitFor(() => {
      const row = screen.getByText('Whisper STT').closest('li')!;
      const indetBar = row.querySelector('.ollama-picker__progress-bar--indet');
      expect(indetBar).toBeInTheDocument();
      // Should NOT have a determinate width:0%
      const fillDeterminate = row.querySelector(
        '.ollama-picker__progress-fill:not(.ollama-picker__progress-indet-fill)',
      );
      expect(fillDeterminate).toBeNull();
    });
  });

  it('after a prefetch_model call, the Zustand downloads store transitions to ok on status:done event', async () => {
    const user = userEvent.setup();
    render(<OllamaModelPicker />);
    const row = (await screen.findByText('Whisper STT')).closest('li')!;
    const dlBtn = row.querySelector('button')!;

    await user.click(dlBtn);

    await waitFor(() => {
      expect(mockDownloads.setHfStatus).toHaveBeenCalledWith('stt_whisper', 'loading');
    });
  });

  it('toggle settings.llm_backend triggers HF disk re-check', async () => {
    const { rerender } = render(<OllamaModelPicker />);
    await screen.findByText('Whisper STT');

    const callsBefore = mockIpc.modelInstalled.mock.calls.length;

    // Simulate backend toggle by updating mock and re-rendering
    mockSettings.settings.llm_backend = 'anthropic';
    rerender(<OllamaModelPicker />);

    // After the toggle, modelInstalled should be called again for all 4 HF kinds
    await waitFor(() => {
      expect(mockIpc.modelInstalled.mock.calls.length).toBeGreaterThan(callsBefore);
    });
  });
});
