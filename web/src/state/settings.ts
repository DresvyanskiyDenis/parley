import { create } from 'zustand';
import { Settings } from '../types/settings';
import { ipc } from '../lib/ipc';

const STORAGE_KEY = 'stenopad.settings.v1';

// Debounce map for per-key IPC calls
const debounceTimers: Record<string, number> = {};

// Python sidecar Settings schema fields. JS-only fields (theme, language,
// audio_input_device_id, storage_path) are excluded — sending them would
// trigger ValueError("unknown settings fields") in apply_updates().
export const PYTHON_SETTINGS_KEYS = [
  'llm_backend',
  'ollama_host',
  'openai_base_url',
  'openai_api_key',
  'default_small_model',
  'default_large_model',
  'stt_model',
  'stt_engine_live',
  'stt_engine_final',
  'parakeet_model',
  'diarization_model',
  'ner_gliner_model',
  'enable_diarization',
  'vocab_boost',
  'retention_days',
] as const;

const DEFAULT_SETTINGS: Settings = {
  storage_path: '~/Library/Application Support/Stenopad',
  // Mirrors src/stenopad/config/settings.py — the shipped default is the
  // OpenAI-compatible server, not Ollama.
  llm_backend: 'openai_compat',
  ollama_host: 'http://localhost:11434',
  openai_base_url: 'http://127.0.0.1:8888/v1',
  openai_api_key: 'not-needed',
  default_small_model: 'unsloth/Qwen3.5-4B-MTP-GGUF',
  default_large_model: 'unsloth/Qwen3.5-4B-MTP-GGUF',
  stt_model: 'mlx-community/whisper-large-v3-turbo',
  stt_engine_live: 'parakeet',
  stt_engine_final: 'whisper',
  language: 'en',
  parakeet_model: 'mlx-community/parakeet-tdt-0.6b-v2',
  diarization_model: 'pyannote/speaker-diarization-3.1',
  ner_gliner_model: 'knowledgator/gliner-pii-base-v1.0',
  enable_diarization: true,
  vocab_boost: [],
  retention_days: null,
  theme: 'dark',
  audio_input_device_id: 'default',
};

const loadSettings = (): Settings => {
  try {
    const stored = localStorage.getItem(STORAGE_KEY);
    if (stored) {
      return { ...DEFAULT_SETTINGS, ...JSON.parse(stored) };
    }
  } catch (err) {
    console.warn('Failed to load settings from localStorage:', err);
  }
  return DEFAULT_SETTINGS;
};

const saveSettings = (settings: Settings) => {
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(settings));
  } catch (err) {
    console.warn('Failed to save settings to localStorage:', err);
  }
};

interface SettingsState {
  settings: Settings;
  updateSetting: <K extends keyof Settings>(key: K, value: Settings[K]) => void;
  resetToDefaults: () => void;
}

export const useSettings = create<SettingsState>((set) => ({
  settings: loadSettings(),

  updateSetting: (key, value) =>
    set((state) => {
      const updated = { ...state.settings, [key]: value };
      saveSettings(updated);

      // Apply theme immediately
      if (key === 'theme') {
        document.documentElement.dataset.theme = value as string;
      }

      // Debounced IPC call to sidecar (250ms per key) — only for Python-known fields
      if (PYTHON_SETTINGS_KEYS.includes(key as any)) {
        if (debounceTimers[key]) {
          clearTimeout(debounceTimers[key]);
        }
        debounceTimers[key] = window.setTimeout(() => {
          ipc
            .updateSettings({ updates: { [key]: value } })
            .catch((err) => console.error(`Failed to sync setting '${key}' to sidecar:`, err));
          delete debounceTimers[key];
        }, 250);
      }

      return { settings: updated };
    }),

  resetToDefaults: () =>
    set(() => {
      saveSettings(DEFAULT_SETTINGS);
      document.documentElement.dataset.theme = DEFAULT_SETTINGS.theme;

      // Push the Python-known subset of defaults to the sidecar
      const updates: Record<string, unknown> = {};
      for (const k of PYTHON_SETTINGS_KEYS) updates[k] = DEFAULT_SETTINGS[k];
      ipc
        .updateSettings({ updates })
        .catch((err) => console.error('Failed to sync reset-to-defaults to sidecar:', err));

      return { settings: DEFAULT_SETTINGS };
    }),
}));

// Apply theme on load
document.documentElement.dataset.theme = loadSettings().theme;
