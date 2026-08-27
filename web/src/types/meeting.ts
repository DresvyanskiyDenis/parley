export interface MeetingInfo {
  meeting_id: string;
  title: string;
  created_at: string;
  duration_seconds: number;
  is_anonymised?: boolean;
  has_summary?: boolean;
}

export interface Word {
  text: string;
  start: number;
  end: number;
  speaker?: string;
}

export interface Speaker {
  id: string;
  label?: string;
}

export interface SummaryEntry {
  template_id: string;
  content: string;
  model_used?: string;
  generated_at?: string;
}

export interface MeetingDetail {
  meeting: MeetingInfo;
  transcript_words: Word[];
  speakers: Speaker[];
  summaries: SummaryEntry[];
  audio_url?: string;
  // The on-disk path, kept alongside audio_url because re-running diarisation
  // needs a file path, not a media URL.
  audio_path?: string;
}

export interface SearchHit {
  meeting_id: string;
  type: 'transcript' | 'summary';
  snippet: string;
  rank: number;
}
