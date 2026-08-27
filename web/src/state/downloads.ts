import { create } from 'zustand';

export type HfKind = 'stt_whisper' | 'stt_parakeet' | 'diarization' | 'ner' | 'llm';
export type ModelStatus = 'unknown' | 'checking' | 'idle' | 'loading' | 'ok' | 'error';

interface DownloadsState {
  hfStatus: Record<HfKind, ModelStatus>;
  hfProgress: Record<HfKind, { completed: number | null; total: number | null; status: string } | null>;
  setHfStatus: (k: HfKind, s: ModelStatus) => void;
  setHfProgress: (k: HfKind, p: DownloadsState['hfProgress'][HfKind]) => void;
}

const DEFAULT_HF: Record<HfKind, ModelStatus> = {
  stt_whisper: 'unknown',
  stt_parakeet: 'unknown',
  diarization: 'unknown',
  ner: 'unknown',
  llm: 'unknown',
};

export const useDownloads = create<DownloadsState>((set) => ({
  hfStatus: { ...DEFAULT_HF },
  hfProgress: {
    stt_whisper: null,
    stt_parakeet: null,
    diarization: null,
    ner: null,
    llm: null,
  },
  setHfStatus: (k, s) => set((st) => ({ hfStatus: { ...st.hfStatus, [k]: s } })),
  setHfProgress: (k, p) => set((st) => ({ hfProgress: { ...st.hfProgress, [k]: p } })),
}));
