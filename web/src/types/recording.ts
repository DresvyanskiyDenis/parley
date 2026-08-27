export type RecordingState = 'idle' | 'recording' | 'paused' | 'stopped' | 'error';

export interface LevelSample {
  mic: number;
  system: number;
}

export interface RecordingError {
  code: string;
  message: string;
  hint?: string;
}
