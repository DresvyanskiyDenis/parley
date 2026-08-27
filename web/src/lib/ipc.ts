import { call } from './transport';
import type { Word, MeetingInfo, SearchHit } from '../types/meeting';
import type { Template } from '../types/template';

// Python sidecar IPC message types
export interface PongResponse {
  type: 'pong';
  job_id?: string;
}

export interface TranscribeCompleteResponse {
  type: 'transcribe_complete';
  job_id?: string;
  words: Word[];
}

export interface DiarSegment {
  start: number;
  end: number;
  speaker_id: string;
}

export interface DiarizeCompleteResponse {
  type: 'diarize_complete';
  job_id?: string;
  segments: DiarSegment[];
}

export interface AlignCompleteResponse {
  type: 'align_complete';
  job_id?: string;
  words: Word[];
}

export interface SummarizeCompleteResponse {
  type: 'summarize_complete';
  job_id?: string;
  summary: string;
  prompt_used: string;
  model_used: string;
  backend: string;
  generated_at: string;
}

export interface AnonymizeCompleteResponse {
  type: 'anonymize_complete';
  job_id?: string;
  text: string;
  mapping: Record<string, string>;
}

export interface TemplatesListResponse {
  type: 'templates_list';
  job_id?: string;
  templates: Template[];
}

export interface TemplateDetailResponse {
  type: 'template_detail';
  job_id?: string;
  template: Template;
}

export interface TemplateSavedResponse {
  type: 'template_saved';
  job_id?: string;
  template_id: string;
}

export interface TemplateDeletedResponse {
  type: 'template_deleted';
  job_id?: string;
  template_id: string;
}

export interface TemplatesResetResponse {
  type: 'templates_reset';
  job_id?: string;
  count: number;
}

export interface ModelInfo {
  id: string;
  type: 'stt' | 'diarization' | 'llm' | 'ner';
  name: string;
  backend: string;
  size_mb?: number;
}

export interface ModelsListResponse {
  type: 'models_list';
  job_id?: string;
  models: ModelInfo[];
}

export interface CancelAckResponse {
  type: 'cancel_ack';
  job_id: string;
  cancelled: boolean;
}

export interface MeetingsListResponse {
  type: 'meetings_list';
  job_id?: string;
  meetings: MeetingInfo[];
  total: number;
}

export interface MeetingDetailResponse {
  type: 'meeting_detail';
  job_id?: string;
  meeting: MeetingInfo;
  transcript?: string;
  summaries: Array<{ template_id: string; content: string }>;
}

export interface MeetingCreatedResponse {
  type: 'meeting_created';
  job_id?: string;
  meeting_id: string;
}

export interface SearchResultsResponse {
  type: 'search_results';
  job_id?: string;
  query: string;
  hits: SearchHit[];
}

export interface ExportCompleteResponse {
  type: 'export_complete';
  job_id?: string;
  path: string;
}

export interface UpdateTranscriptWordCompleteResponse {
  type: 'update_transcript_word_complete';
  job_id?: string;
  meeting_id: string;
  word_index: number;
  new_text: string;
}

export interface UpdateSpeakerLabelCompleteResponse {
  type: 'update_speaker_label_complete';
  job_id?: string;
  meeting_id: string;
  speaker_id: string;
  label: string | null;
}

export interface AuditEntry {
  id: number;
  timestamp: string;
  event_type: string;
  meeting_id: string | null;
  user: string;
  details: Record<string, any>;
}

export interface AuditListResponse {
  type: 'audit_list';
  job_id?: string;
  entries: AuditEntry[];
  total: number;
}

export interface OllamaListModelsResponse {
  type: 'ollama_list_models_response';
  job_id?: string;
  models: Array<Record<string, any>>;
}

export interface OllamaPullProgressResponse {
  type: 'ollama_pull_progress';
  job_id?: string;
  request_id: string;
  status: string;
  completed?: number;
  total?: number;
}

export interface OllamaPullCompleteResponse {
  type: 'ollama_pull_complete';
  job_id?: string;
  request_id: string;
  model: string;
}

export interface AudioInputDevice {
  id: string;
  name: string;
  isDefault: boolean;
  isBluetooth: boolean;
}

export interface ErrorResponse {
  type: 'error';
  job_id?: string;
  error: string;
  details: string;
}

// IPC API
export const ipc = {
  ping: async (): Promise<PongResponse> => {
    return call<PongResponse>('ping');
  },

  transcribe: async (args: {
    job_id?: string;
    audio_path: string;
    meeting_id: string;
    language?: string;
    vocab_boost?: string[];
    stt_backend?: 'whisper' | 'parakeet';
    // When true, transcribe skips persistence so the follow-up anonymize call
    // can write the redacted version directly — raw text never lands on disk.
    anonymise?: boolean;
  }): Promise<TranscribeCompleteResponse> => {
    return call<TranscribeCompleteResponse>('transcribe', args);
  },

  diarize: async (args: {
    job_id?: string;
    audio_path: string;
    meeting_id: string;
  }): Promise<DiarizeCompleteResponse> => {
    return call<DiarizeCompleteResponse>('diarize', args);
  },

  align: async (args: {
    job_id?: string;
    words: Word[];
    segments: DiarSegment[];
    // When set, the sidecar persists aligned words to this meeting's transcript
    // and upserts each unique speaker_id into the speakers table. Omit on the
    // anonymise-following path so anonymize handles the persist instead.
    meeting_id?: string;
  }): Promise<AlignCompleteResponse> => {
    return call<AlignCompleteResponse>('align', args);
  },

  summarize: async (args: {
    job_id?: string;
    meeting_id: string;
    template_id: string;
    text: string;
    language?: string;
    model_id?: string;
  }): Promise<SummarizeCompleteResponse> => {
    return call<SummarizeCompleteResponse>('summarize', args);
  },

  anonymize: async (args: {
    job_id?: string;
    text?: string;
    words?: Word[];
    speakers?: Array<{ id: string; label?: string }>;
    // When set, the sidecar persists the redacted transcript to this meeting
    // and flips meetings.is_anonymised. Without it, anonymize is ephemeral.
    meeting_id?: string;
    language?: string;
    model_id?: string;
  }): Promise<AnonymizeCompleteResponse> => {
    return call<AnonymizeCompleteResponse>('anonymize', args);
  },

  listTemplates: async (job_id?: string): Promise<TemplatesListResponse> => {
    return call<TemplatesListResponse>('list_templates', { job_id });
  },

  getTemplate: async (args: {
    job_id?: string;
    template_id: string;
  }): Promise<TemplateDetailResponse> => {
    return call<TemplateDetailResponse>('get_template', args);
  },

  saveTemplate: async (args: {
    job_id?: string;
    template: Template;
  }): Promise<TemplateSavedResponse> => {
    return call<TemplateSavedResponse>('save_template', args);
  },

  deleteTemplate: async (args: {
    job_id?: string;
    template_id: string;
  }): Promise<TemplateDeletedResponse> => {
    return call<TemplateDeletedResponse>('delete_template', args);
  },

  resetTemplates: async (job_id?: string): Promise<TemplatesResetResponse> => {
    return call<TemplatesResetResponse>('reset_templates', { job_id });
  },

  listModels: async (job_id?: string): Promise<ModelsListResponse> => {
    return call<ModelsListResponse>('list_models', { job_id });
  },

  cancel: async (args: { job_id: string }): Promise<CancelAckResponse> => {
    return call<CancelAckResponse>('cancel', args);
  },

  listMeetings: async (args?: {
    job_id?: string;
    limit?: number;
    offset?: number;
  }): Promise<MeetingsListResponse> => {
    return call<MeetingsListResponse>('list_meetings', args || {});
  },

  createMeeting: async (args: {
    job_id?: string;
    meeting_id: string;
    title: string;
    metadata?: Record<string, any>;
    audio_path?: string;
    duration_seconds?: number;
  }): Promise<MeetingCreatedResponse> => {
    return call<MeetingCreatedResponse>('create_meeting', args);
  },

  deleteMeeting: async (args: {
    meeting_id: string;
    job_id?: string;
  }): Promise<{ meeting_id: string }> => {
    return call<{ meeting_id: string }>('delete_meeting', args);
  },

  updateSettings: async (args: {
    updates: Record<string, unknown>;
    job_id?: string;
  }): Promise<{ applied: string[] }> => {
    const res = (await call('update_settings', args)) as { applied: string[] };
    return res;
  },

  getMeeting: async (args: {
    job_id?: string;
    meeting_id: string;
  }): Promise<MeetingDetailResponse> => {
    return call<MeetingDetailResponse>('get_meeting', args);
  },

  search: async (args: {
    job_id?: string;
    query: string;
    limit?: number;
  }): Promise<SearchResultsResponse> => {
    return call<SearchResultsResponse>('search', args);
  },

  export: async (args: {
    job_id?: string;
    meeting_id: string;
    format: 'txt' | 'json' | 'docx';
  }): Promise<ExportCompleteResponse> => {
    return call<ExportCompleteResponse>('export', args);
  },

  updateTranscriptWord: async (args: {
    job_id?: string;
    meeting_id: string;
    word_index: number;
    new_text: string;
  }): Promise<UpdateTranscriptWordCompleteResponse> => {
    return call<UpdateTranscriptWordCompleteResponse>('update_transcript_word', args);
  },

  updateSpeakerLabel: async (args: {
    job_id?: string;
    meeting_id: string;
    speaker_id: string;
    label: string | null;
  }): Promise<UpdateSpeakerLabelCompleteResponse> => {
    return call<UpdateSpeakerLabelCompleteResponse>('update_speaker_label', args);
  },

  auditQuery: async (args: {
    job_id?: string;
    limit?: number;
    offset?: number;
    event_types?: string[] | null;
    meeting_id?: string | null;
    since?: string | null;
  }): Promise<AuditListResponse> => {
    return call<AuditListResponse>('audit_query', args);
  },

  ollamaListModels: async (job_id?: string): Promise<OllamaListModelsResponse> => {
    return call<OllamaListModelsResponse>('ollama_list_models', { job_id });
  },

  ollamaPull: async (args: {
    job_id?: string;
    request_id: string;
    model: string;
  }): Promise<void> => {
    return call('ollama_pull', {
      request_id: args.request_id,
      model: args.model,
      job_id: args.job_id,
    });
  },

  // Live-transcript poll: ephemeral single-shot, no DB persist.
  // NOTE: Uses flat params, not struct wrapper (see Rust command signature)
  transcribeWindow: async (args: {
    job_id?: string;
    request_id: string;
    file_path: string;
    window_s?: number;
    language?: string;
    stt_backend?: 'whisper' | 'parakeet';
  }): Promise<{ request_id: string; words: Word[]; window_start_s: number }> => {
    return call<{ request_id: string; words: Word[]; window_start_s: number }>('transcribe_window', {
      request_id: args.request_id,
      file_path: args.file_path,
      window_s: args.window_s,
      language: args.language,
      stt_backend: args.stt_backend,
      job_id: args.job_id,
    });
  },

  // Eagerly download/load a model so the first real call is fast.
  // NOTE: Uses flat params, not struct wrapper (see Rust command signature)
  prefetchModel: async (args: {
    job_id?: string;
    request_id: string;
    kind: 'stt_whisper' | 'stt_parakeet' | 'diarization' | 'ner' | 'llm';
  }): Promise<{ request_id: string; kind: string; ok: boolean; message: string }> => {
    return call<{ request_id: string; kind: string; ok: boolean; message: string }>(
      'prefetch_model',
      {
        request_id: args.request_id,
        kind: args.kind,
        job_id: args.job_id,
      }
    );
  },

  // Check if a model is installed on disk. From T8.
  modelInstalled: async (args: {
    kind:
      | 'stt_whisper'
      | 'stt_parakeet'
      | 'diarization'
      | 'ner'
      | 'ollama'
      | 'llm_mlx_lm'
      | 'llm';
    model_id?: string;
  }): Promise<{
    kind: string;
    model_id: string | null;
    installed: boolean;
    path: string | null;
    size_bytes: number | null;
  }> => {
    return call<{
      kind: string;
      model_id: string | null;
      installed: boolean;
      path: string | null;
      size_bytes: number | null;
    }>('model_installed', args);
  },

  // Recording commands
  startRecording: async (args: {
    // The server owns the filesystem layout and derives the output path from
    // this id — the browser never names a location on disk. Defaults to a
    // UTC timestamp when omitted.
    meeting_id?: string;
    // Core Audio device UID. Omit / "default" / "" → system default input.
    input_device_uid?: string;
  }): Promise<{ path: string }> => {
    return call<{ path: string }>('recording_start', args);
  },

  // List available macOS input devices (laptop mic, AirPods/BT, USB, virtual).
  // Single-shot: spawns the Swift helper with the `list-input-devices`
  // subcommand. Safe to call while a recording is in progress (separate
  // process from the long-running recorder).
  listInputDevices: async (): Promise<AudioInputDevice[]> => {
    return call<AudioInputDevice[]>('list_input_devices');
  },

  pauseRecording: async (): Promise<void> => {
    return call('recording_pause');
  },

  resumeRecording: async (): Promise<void> => {
    return call('recording_resume');
  },

  stopRecording: async (): Promise<void> => {
    return call('recording_stop');
  },

  // Reveal a file/directory in the macOS Finder (selects it).
  revealInFinder: (path: string): Promise<void> => {
    return call<void>('reveal_in_finder', { path });
  },
};
