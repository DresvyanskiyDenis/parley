import { describe, it, expect, beforeEach } from 'vitest';
import { useSettings } from '../settings';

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

describe('settings store', () => {
  beforeEach(() => {
    localStorageMock.clear();
    // Reset document theme
    document.documentElement.dataset.theme = '';
  });

  it('should have default settings', () => {
    const { settings } = useSettings.getState();
    expect(settings.theme).toBe('dark');
    expect(settings.llm_backend).toBe('openai_compat');
    expect(settings.vocab_boost).toEqual([]);
  });

  describe('updateSetting', () => {
    it('should update a setting', () => {
      const { updateSetting } = useSettings.getState();
      updateSetting('llm_backend', 'mlx_lm');

      expect(useSettings.getState().settings.llm_backend).toBe('mlx_lm');
    });

    it('should persist to localStorage', () => {
      const { updateSetting } = useSettings.getState();
      updateSetting('default_small_model', 'qwen2.5:7b');

      const stored = localStorage.getItem('stenopad.settings.v1');
      expect(stored).toBeDefined();
      const parsed = JSON.parse(stored!);
      expect(parsed.default_small_model).toBe('qwen2.5:7b');
    });

    it('should apply theme to document when theme is updated', () => {
      const { updateSetting } = useSettings.getState();
      updateSetting('theme', 'light');

      expect(document.documentElement.dataset.theme).toBe('light');
    });
  });

  describe('resetToDefaults', () => {
    it('should reset all settings to defaults', () => {
      const { updateSetting, resetToDefaults } = useSettings.getState();

      updateSetting('llm_backend', 'mlx_lm');
      updateSetting('theme', 'light');

      resetToDefaults();

      const { settings } = useSettings.getState();
      expect(settings.llm_backend).toBe('openai_compat');
      expect(settings.theme).toBe('dark');
    });

    it('should apply default theme to document', () => {
      const { resetToDefaults } = useSettings.getState();
      document.documentElement.dataset.theme = 'light';

      resetToDefaults();

      expect(document.documentElement.dataset.theme).toBe('dark');
    });
  });
});
