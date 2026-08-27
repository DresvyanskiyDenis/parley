export interface Template {
  id: string;
  name: string;
  description: string;
  language: 'en' | 'de';
  system_prompt: string;
  model_id: string | null;
  backend: 'ollama' | 'mlx_lm' | 'openai_compat' | null;
  is_builtin: boolean;
}
