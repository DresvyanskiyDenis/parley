import { describe, it, expect, beforeEach, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import { userEvent } from '@testing-library/user-event';
import Settings from '../Settings';
import { useSettings } from '../../state/settings';
import { ipc } from '../../lib/ipc';

// Mock Tauri API
vi.mock('../../lib/transport', () => ({
  call: vi.fn(),
  listen: vi.fn(() => Promise.resolve(() => {})),
}));

// Mock localStorage
const localStorageMock = (() => {
  let store: Record<string, string> = {};
  return {
    getItem: (key: string) => store[key] || null,
    setItem: (key: string, value: string) => {
      store[key] = value;
    },
    clear: () => {
      store = {};
    },
  };
})();

Object.defineProperty(window, 'localStorage', {
  value: localStorageMock,
});

describe('Settings view', () => {
  beforeEach(() => {
    localStorageMock.clear();
    useSettings.getState().resetToDefaults();
  });

  it('should render without crashing', () => {
    render(<Settings />);
    expect(screen.getByText('Settings')).toBeInTheDocument();
  });

  it('should display all sections', () => {
    render(<Settings />);

    expect(screen.getByText('Storage')).toBeInTheDocument();
    expect(screen.getByText('LLM backend')).toBeInTheDocument();
    expect(screen.getByText('Speech-to-Text')).toBeInTheDocument();
    expect(screen.getByText('Diarization')).toBeInTheDocument();
    expect(screen.getByText('Anonymisation (NER)')).toBeInTheDocument();
    expect(screen.getByText('Appearance')).toBeInTheDocument();
  });

  it('should display storage path', () => {
    render(<Settings />);
    const { settings } = useSettings.getState();
    expect(screen.getByText(settings.storage_path)).toBeInTheDocument();
  });

  it('should reveal storage path in Finder when clicked', async () => {
    const user = userEvent.setup();
    const spy = vi.spyOn(ipc, 'revealInFinder').mockResolvedValue(undefined);

    render(<Settings />);
    const { settings } = useSettings.getState();

    const revealButton = screen.getByRole('button', { name: /reveal in finder/i });
    expect(revealButton).not.toBeDisabled();

    await user.click(revealButton);
    expect(spy).toHaveBeenCalledWith(settings.storage_path);

    spy.mockRestore();
  });

  it('should allow changing LLM backend', async () => {
    const user = userEvent.setup();
    render(<Settings />);

    const compatRadio = screen.getByRole('radio', { name: /openai-compatible/i });
    const ollamaRadio = screen.getByRole('radio', { name: /^ollama$/i });
    const mlxRadio = screen.getByRole('radio', { name: /mlx-lm/i });

    // The shipped default is the OpenAI-compatible server, not Ollama.
    expect(compatRadio).toBeChecked();

    await user.click(mlxRadio);
    expect(mlxRadio).toBeChecked();
    expect(useSettings.getState().settings.llm_backend).toBe('mlx_lm');

    await user.click(ollamaRadio);
    expect(useSettings.getState().settings.llm_backend).toBe('ollama');
  });

  it('should allow changing theme', async () => {
    const user = userEvent.setup();
    render(<Settings />);

    const darkRadio = screen.getByRole('radio', { name: /dark/i });
    const lightRadio = screen.getByRole('radio', { name: /light/i });

    expect(darkRadio).toBeChecked();

    await user.click(lightRadio);
    expect(lightRadio).toBeChecked();
    expect(useSettings.getState().settings.theme).toBe('light');
  });

  it('should allow changing default models', async () => {
    const user = userEvent.setup();
    render(<Settings />);

    // By its current value, not a hardcoded model name — both tiers ship the
    // same default, so the query has to be positional.
    const smallModelInput = screen.getAllByDisplayValue(
      useSettings.getState().settings.default_small_model,
    )[0];
    await user.clear(smallModelInput);
    await user.type(smallModelInput, 'qwen2.5:7b');

    expect(useSettings.getState().settings.default_small_model).toBe('qwen2.5:7b');
  });

  it('should display vocab boost tags', () => {
    // The shipped default is an empty glossary, so seed one — otherwise this
    // test passes without rendering anything.
    useSettings.getState().updateSetting('vocab_boost', ['Acme', 'Contoso']);
    render(<Settings />);

    useSettings.getState().settings.vocab_boost.forEach((term) => {
      expect(screen.getByText(term)).toBeInTheDocument();
    });
  });

  it('should allow adding vocab boost terms', async () => {
    const user = userEvent.setup();
    render(<Settings />);

    const vocabInput = screen.getByPlaceholderText(/add terms/i);
    await user.type(vocabInput, 'NewTerm{Enter}');

    expect(useSettings.getState().settings.vocab_boost).toContain('NewTerm');
  });

  it('should allow removing vocab boost terms', async () => {
    const user = userEvent.setup();
    useSettings.getState().updateSetting('vocab_boost', ['Acme', 'Contoso']);
    render(<Settings />);

    const removeButtons = screen.getAllByLabelText(/remove/i);
    const firstTerm = useSettings.getState().settings.vocab_boost[0];

    await user.click(removeButtons[0]);

    expect(useSettings.getState().settings.vocab_boost).not.toContain(firstTerm);
  });

  it('should show reset to defaults button', () => {
    render(<Settings />);
    expect(screen.getByRole('button', { name: /reset to defaults/i })).toBeInTheDocument();
  });

  it('should confirm before resetting to defaults', async () => {
    const user = userEvent.setup();
    window.confirm = vi.fn(() => false);

    render(<Settings />);

    const resetButton = screen.getByRole('button', { name: /reset to defaults/i });
    await user.click(resetButton);

    expect(window.confirm).toHaveBeenCalled();
  });

  it('should render Ollama model picker when Ollama backend is selected', () => {
    const { updateSetting } = useSettings.getState();
    updateSetting('llm_backend', 'ollama');

    render(<Settings />);

    expect(screen.getByRole('button', { name: /Download all models/i })).toBeInTheDocument();
  });

  it('should not render Ollama model picker when mlx_lm backend is selected', () => {
    const { updateSetting } = useSettings.getState();
    updateSetting('llm_backend', 'mlx_lm');

    render(<Settings />);

    expect(screen.queryByRole('button', { name: /Download all models/i })).not.toBeInTheDocument();
  });

  describe('STT Engine dropdowns', () => {
    it('should render Live transcription engine dropdown with parakeet as default', () => {
      render(<Settings />);
      const liveSelect = screen.getByLabelText(/Live transcription engine/i);
      expect(liveSelect).toHaveValue('parakeet');
    });

    it('should render Final transcription engine dropdown with whisper as default', () => {
      render(<Settings />);
      const finalSelect = screen.getByLabelText(/Final transcription engine/i);
      expect(finalSelect).toHaveValue('whisper');
    });

    it('should render Transcription language dropdown with English as default', () => {
      render(<Settings />);
      const langSelect = screen.getByLabelText(/Transcription language/i);
      expect(langSelect).toHaveValue('en');
    });

    it('should allow changing Live transcription engine to whisper', async () => {
      const user = userEvent.setup();
      render(<Settings />);

      const liveSelect = screen.getByLabelText(/Live transcription engine/i);
      await user.selectOptions(liveSelect, 'whisper');

      expect(useSettings.getState().settings.stt_engine_live).toBe('whisper');
    });

    it('should allow changing Final transcription engine to parakeet', async () => {
      const user = userEvent.setup();
      render(<Settings />);

      const finalSelect = screen.getByLabelText(/Final transcription engine/i);
      await user.selectOptions(finalSelect, 'parakeet');

      expect(useSettings.getState().settings.stt_engine_final).toBe('parakeet');
    });

    it('should allow changing Transcription language to Deutsch', async () => {
      const user = userEvent.setup();
      render(<Settings />);

      const langSelect = screen.getByLabelText(/Transcription language/i);
      await user.selectOptions(langSelect, 'de');

      expect(useSettings.getState().settings.language).toBe('de');
    });
  });

  describe('Model dropdowns', () => {
    it('should render Whisper model dropdown with all options', () => {
      render(<Settings />);
      expect(screen.getByText(/Large v3 Turbo \(recommended, ~1.6 GB\)/i)).toBeInTheDocument();
      expect(screen.getByText(/Large v3 \(~3.1 GB\)/i)).toBeInTheDocument();
      expect(screen.getByText(/Medium \(~1.5 GB\)/i)).toBeInTheDocument();
      expect(screen.getByText(/Small \(~480 MB\)/i)).toBeInTheDocument();
    });

    it('should render Parakeet model dropdown', () => {
      render(<Settings />);
      expect(screen.getByText(/Parakeet TDT 0.6b v2 \(English, recommended\)/i)).toBeInTheDocument();
    });

    it('should render Diarization model dropdown with bundled option', () => {
      render(<Settings />);
      const select = screen.getByLabelText(/Diarization model/i);
      expect(select).toHaveValue('pyannote/speaker-diarization-3.1');
      expect(screen.getByText(/Pyannote 3.1 \(bundled, recommended\)/i)).toBeInTheDocument();
      // The enable toggle is now on the Record page
      expect(screen.getByText(/The toggle to enable or disable diarization is on the Record page/i)).toBeInTheDocument();
    });

    it('should render Anonymization model dropdown with two options', () => {
      render(<Settings />);
      expect(screen.getByText(/GLiNER PII Base v1.0 \(recommended\)/i)).toBeInTheDocument();
      expect(screen.getByText(/GLiNER Multitask v0.5/i)).toBeInTheDocument();
    });

    it('should allow changing Anonymization model', async () => {
      const user = userEvent.setup();
      render(<Settings />);

      const anonSelect = screen.getByLabelText(/Anonymization model/i);
      await user.selectOptions(anonSelect, 'knowledgator/gliner-multitask-v0.5');

      expect(useSettings.getState().settings.ner_gliner_model).toBe('knowledgator/gliner-multitask-v0.5');
    });
  });
});
