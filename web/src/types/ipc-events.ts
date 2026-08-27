// Event types emitted by Rust backend

export interface AudioLevelEvent {
  mic: number;
  system: number;
}

export interface AudioStateEvent {
  state: string;
}

export interface AudioCompleteEvent {
  path: string;
  durationSec: number;
}

export interface AudioErrorEvent {
  code: string;
  message: string;
  hint?: string;
}

export interface MlProgressEvent {
  job_id?: string;
  percent: number;
  message: string;
}

export interface MlTokenEvent {
  job_id?: string;
  token: string;
}

export interface MlErrorEvent {
  job_id?: string;
  error: string;
  details: string;
}
