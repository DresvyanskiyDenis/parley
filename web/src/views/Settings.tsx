import { useEffect, useState, KeyboardEvent } from 'react';
import { useSettings } from '../state/settings';
import { SettingsField } from '../components/SettingsField';
import { OllamaModelPicker } from '../components/OllamaModelPicker';
import { EnumSelect } from '../components/EnumSelect';
import { ipc } from '../lib/ipc';
import '../styles/settings.css';

const BACKENDS = [
  { value: 'openai_compat', label: 'OpenAI-compatible' },
  { value: 'ollama', label: 'Ollama' },
  { value: 'mlx_lm', label: 'mlx-lm' },
] as const;

export default function Settings() {
  const { settings, updateSetting, resetToDefaults } = useSettings();
  const [vocabInput, setVocabInput] = useState('');
  const [installedOllamaModels, setInstalledOllamaModels] = useState<string[]>([]);

  // Populate the datalist behind the "Default small/large model" fields with
  // installed Ollama model names so the user can pick instead of typing
  // (the input still accepts free text — Ollama might have models the
  // sidecar hasn't observed yet, and mlx_lm users type repo ids directly).
  useEffect(() => {
    if (settings.llm_backend !== 'ollama') {
      setInstalledOllamaModels([]);
      return;
    }
    ipc
      .ollamaListModels()
      .then((r) => setInstalledOllamaModels(r.models.map((m) => m.name)))
      .catch(() => setInstalledOllamaModels([]));
  }, [settings.llm_backend]);

  const handleVocabKeyDown = (e: KeyboardEvent<HTMLInputElement>) => {
    if (e.key === 'Enter' && vocabInput.trim()) {
      e.preventDefault();
      const trimmed = vocabInput.trim();
      if (!settings.vocab_boost.includes(trimmed)) {
        updateSetting('vocab_boost', [...settings.vocab_boost, trimmed]);
      }
      setVocabInput('');
    }
  };

  const handleVocabRemove = (term: string) => {
    updateSetting('vocab_boost', settings.vocab_boost.filter((t) => t !== term));
  };

  const handleRevealInFinder = () => {
    ipc.revealInFinder(settings.storage_path).catch((err) => {
      console.error('Failed to reveal storage path in Finder:', err);
    });
  };

  const handleResetDefaults = () => {
    if (window.confirm('Reset all settings to defaults? This cannot be undone.')) {
      resetToDefaults();
    }
  };

  return (
    <section className="settings-view">
      <h1 className="settings-heading">Settings</h1>

      <div className="settings-section">
        <h2 className="settings-section__title">Storage</h2>

        <SettingsField label="Storage path">
          <div className="settings-path-display">
            <code className="settings-path-display__path">{settings.storage_path}</code>
            <button className="settings-path-display__reveal" onClick={handleRevealInFinder}>
              Reveal in Finder
            </button>
          </div>
        </SettingsField>

        <SettingsField label="Retention policy" help="Delete recordings older than N days. Leave empty for never.">
          <input
            type="number"
            value={settings.retention_days ?? ''}
            onChange={(e) => updateSetting('retention_days', e.target.value ? parseInt(e.target.value, 10) : null)}
            placeholder="Never"
            min="1"
            className="settings-input"
          />
        </SettingsField>
      </div>

      <div className="settings-section">
        <h2 className="settings-section__title">LLM backend</h2>

        <SettingsField
          label="Backend"
          help="Where summaries are generated. Everything stays on this machine."
        >
          <div className="settings-radio-group">
            {BACKENDS.map(({ value, label }) => (
              <label className="settings-radio" key={value}>
                <input
                  type="radio"
                  name="llm_backend"
                  value={value}
                  checked={settings.llm_backend === value}
                  onChange={() => updateSetting('llm_backend', value)}
                />
                <span>{label}</span>
              </label>
            ))}
          </div>
        </SettingsField>

        {settings.llm_backend === 'openai_compat' && (
          <>
            <SettingsField label="Server URL" help="llama.cpp, llama-swap, vLLM — anything speaking the OpenAI API.">
              <input
                type="text"
                value={settings.openai_base_url}
                onChange={(e) => updateSetting('openai_base_url', e.target.value)}
                className="settings-input settings-input--mono"
              />
            </SettingsField>

            <SettingsField label="API key" help="Local servers ignore it; leave it as it is unless yours asks for one.">
              <input
                type="password"
                value={settings.openai_api_key}
                onChange={(e) => updateSetting('openai_api_key', e.target.value)}
                className="settings-input settings-input--mono"
              />
            </SettingsField>
          </>
        )}

        {settings.llm_backend === 'ollama' && (
          <SettingsField label="Ollama host">
            <input
              type="text"
              value={settings.ollama_host}
              onChange={(e) => updateSetting('ollama_host', e.target.value)}
              className="settings-input settings-input--mono"
            />
          </SettingsField>
        )}

        <SettingsField label="Default small model">
          <input
            type="text"
            list="installed-ollama-models"
            value={settings.default_small_model}
            onChange={(e) => updateSetting('default_small_model', e.target.value)}
            placeholder="qwen3.5:9b"
            className="settings-input settings-input--mono"
          />
        </SettingsField>

        <SettingsField label="Default large model">
          <input
            type="text"
            list="installed-ollama-models"
            value={settings.default_large_model}
            onChange={(e) => updateSetting('default_large_model', e.target.value)}
            placeholder="qwen3.5:27b"
            className="settings-input settings-input--mono"
          />
        </SettingsField>

        {/* Shared datalist for both model fields. Browser shows installed
            Ollama models as a dropdown on focus/typing, but the user can
            still type any string (mlx_lm repo ids, freshly pulled models
            the picker hasn't refreshed yet). */}
        <datalist id="installed-ollama-models">
          {installedOllamaModels.map((m) => (
            <option key={m} value={m} />
          ))}
        </datalist>

        {settings.llm_backend === 'ollama' && <OllamaModelPicker />}
      </div>

      <div className="settings-section">
        <h2 className="settings-section__title">Speech-to-Text</h2>

        <SettingsField label="Live transcription engine" help="Used during recording for real-time partial transcript.">
          <EnumSelect
            aria-label="Live transcription engine"
            value={settings.stt_engine_live}
            options={[
              { value: 'parakeet', label: 'Parakeet (default, fast)' },
              { value: 'whisper', label: 'Whisper' },
            ]}
            onChange={(value) => updateSetting('stt_engine_live', value as 'whisper' | 'parakeet')}
          />
        </SettingsField>

        <SettingsField label="Final transcription engine" help="Used after Stop for the final high-accuracy transcript.">
          <EnumSelect
            aria-label="Final transcription engine"
            value={settings.stt_engine_final}
            options={[
              { value: 'whisper', label: 'Whisper (default, accurate)' },
              { value: 'parakeet', label: 'Parakeet' },
            ]}
            onChange={(value) => updateSetting('stt_engine_final', value as 'whisper' | 'parakeet')}
          />
        </SettingsField>

        <SettingsField label="Transcription language" help="Language for both live and final transcription. Parakeet is English-only; German requires Whisper.">
          <EnumSelect
            aria-label="Transcription language"
            value={settings.language}
            options={[
              { value: 'en', label: 'English' },
              { value: 'de', label: 'Deutsch' },
            ]}
            onChange={(value) => updateSetting('language', value as 'en' | 'de')}
          />
        </SettingsField>

        <SettingsField label="Whisper model">
          <EnumSelect
            aria-label="Whisper model"
            value={settings.stt_model}
            options={[
              { value: 'mlx-community/whisper-large-v3-turbo', label: 'Large v3 Turbo (recommended, ~1.6 GB)' },
              { value: 'mlx-community/whisper-large-v3', label: 'Large v3 (~3.1 GB)' },
              { value: 'mlx-community/whisper-medium-mlx', label: 'Medium (~1.5 GB)' },
              { value: 'mlx-community/whisper-small-mlx', label: 'Small (~480 MB)' },
            ]}
            onChange={(value) => updateSetting('stt_model', value)}
          />
        </SettingsField>

        <SettingsField label="Parakeet model">
          <EnumSelect
            aria-label="Parakeet model"
            value={settings.parakeet_model}
            options={[
              { value: 'mlx-community/parakeet-tdt-0.6b-v2', label: 'Parakeet TDT 0.6b v2 (English, recommended)' },
            ]}
            onChange={(value) => updateSetting('parakeet_model', value)}
          />
        </SettingsField>

        <SettingsField label="Vocabulary boost" help="Domain-specific terms to improve transcription accuracy.">
          <div className="settings-vocab">
            <div className="settings-vocab__tags">
              {settings.vocab_boost.map((term) => (
                <div key={term} className="settings-vocab__tag">
                  <span>{term}</span>
                  <button
                    type="button"
                    onClick={() => handleVocabRemove(term)}
                    className="settings-vocab__tag-remove"
                    aria-label={`Remove ${term}`}
                  >
                    ×
                  </button>
                </div>
              ))}
            </div>
            <input
              type="text"
              value={vocabInput}
              onChange={(e) => setVocabInput(e.target.value)}
              onKeyDown={handleVocabKeyDown}
              placeholder="Add terms (press Enter)"
              className="settings-vocab__input"
            />
          </div>
        </SettingsField>
      </div>

      <div className="settings-section">
        <h2 className="settings-section__title">Diarization</h2>

        <SettingsField
          label="Diarization model"
          help="The toggle to enable or disable diarization is on the Record page."
        >
          <EnumSelect
            aria-label="Diarization model"
            value={settings.diarization_model}
            options={[
              { value: 'pyannote/speaker-diarization-3.1', label: 'Pyannote 3.1 (bundled, recommended)' },
            ]}
            onChange={(value) => updateSetting('diarization_model', value)}
          />
        </SettingsField>
      </div>

      <div className="settings-section">
        <h2 className="settings-section__title">Anonymisation (NER)</h2>

        <SettingsField
          label="Anonymization model"
          help="Two-pass: GLiNER PII + LLM verifier. Languages: EN + DE."
        >
          <EnumSelect
            aria-label="Anonymization model"
            value={settings.ner_gliner_model}
            options={[
              { value: 'knowledgator/gliner-pii-base-v1.0', label: 'GLiNER PII Base v1.0 (recommended)' },
              { value: 'knowledgator/gliner-multitask-v0.5', label: 'GLiNER Multitask v0.5' },
            ]}
            onChange={(value) => updateSetting('ner_gliner_model', value)}
          />
        </SettingsField>
      </div>

      <div className="settings-section">
        <h2 className="settings-section__title">Appearance</h2>

        <SettingsField label="Theme">
          <div className="settings-radio-group">
            <label className="settings-radio">
              <input
                type="radio"
                name="theme"
                value="dark"
                checked={settings.theme === 'dark'}
                onChange={(e) => updateSetting('theme', e.target.value as 'dark' | 'light')}
              />
              <span>Dark</span>
            </label>
            <label className="settings-radio">
              <input
                type="radio"
                name="theme"
                value="light"
                checked={settings.theme === 'light'}
                onChange={(e) => updateSetting('theme', e.target.value as 'dark' | 'light')}
              />
              <span>Light</span>
            </label>
          </div>
        </SettingsField>
      </div>

      <div className="settings-reset">
        <button className="settings-reset__btn" onClick={handleResetDefaults}>
          Reset to defaults
        </button>
      </div>
    </section>
  );
}
