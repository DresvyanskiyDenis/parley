export interface Settings {
  storage_path: string;
  llm_backend: 'ollama' | 'mlx_lm' | 'openai_compat';
  ollama_host: string;
  /** Any OpenAI-compatible server: llama.cpp, llama-swap, vLLM. */
  openai_base_url: string;
  openai_api_key: string;
  default_small_model: string;
  default_large_model: string;
  stt_model: string;
  stt_engine_live: 'whisper' | 'parakeet';
  stt_engine_final: 'whisper' | 'parakeet';
  language: 'en' | 'de';
  parakeet_model: string;
  diarization_model: string;
  ner_gliner_model: string;
  enable_diarization: boolean;
  vocab_boost: string[];
  retention_days: number | null;
  theme: 'dark' | 'light';
  // Core Audio device UID for mic input. "default" / "" → system default.
  // Persisted to localStorage so the chosen device survives app restarts.
  audio_input_device_id: string;
}
