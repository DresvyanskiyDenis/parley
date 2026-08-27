/**
 * Zustand store for audit log state
 */
import { create } from 'zustand';
import { ipc } from '../lib/ipc';

export interface AuditEntry {
  id: number;
  timestamp: string;
  event_type: string;
  meeting_id: string | null;
  user: string;
  details: Record<string, any>;
}

interface AuditFilters {
  event_types: string[] | null;
  meeting_id: string | null;
  since: string | null;
}

interface AuditState {
  entries: AuditEntry[];
  total: number;
  page: number;
  pageSize: number;
  filters: AuditFilters;
  loading: boolean;
  error: string | null;

  setFilters: (filters: Partial<AuditFilters>) => void;
  setPage: (page: number) => void;
  fetchAuditLog: () => Promise<void>;
}

// Mock seed data for development (when Tauri not available)
const MOCK_ENTRIES: AuditEntry[] = [
  {
    id: 8,
    timestamp: '2026-05-17T14:32:10.123Z',
    event_type: 'export',
    meeting_id: 'meeting-abc-123',
    user: 'denis',
    details: { format: 'markdown', destination: 'clipboard' },
  },
  {
    id: 7,
    timestamp: '2026-05-17T14:30:05.456Z',
    event_type: 'summarize',
    meeting_id: 'meeting-abc-123',
    user: 'denis',
    details: { model: 'qwen3:14b', duration_ms: 2340, tokens: 1250 },
  },
  {
    id: 6,
    timestamp: '2026-05-17T14:15:22.789Z',
    event_type: 'transcribe',
    meeting_id: 'meeting-abc-123',
    user: 'denis',
    details: { duration_sec: 3600, language: 'en', model: 'whisper-large-v3-turbo' },
  },
  {
    id: 5,
    timestamp: '2026-05-17T10:45:30.111Z',
    event_type: 'anonymize',
    meeting_id: 'meeting-xyz-456',
    user: 'denis',
    details: { entities_redacted: 12, entity_types: ['PERSON', 'ORG'] },
  },
  {
    id: 4,
    timestamp: '2026-05-17T10:10:18.222Z',
    event_type: 'transcribe',
    meeting_id: 'meeting-xyz-456',
    user: 'denis',
    details: { duration_sec: 1800, language: 'de', model: 'whisper-large-v3-turbo' },
  },
  {
    id: 3,
    timestamp: '2026-05-16T16:20:45.333Z',
    event_type: 'save_template',
    meeting_id: null,
    user: 'denis',
    details: { template_name: 'Weekly standup', changes: 'Updated action items section' },
  },
  {
    id: 2,
    timestamp: '2026-05-16T11:05:12.444Z',
    event_type: 'export',
    meeting_id: 'meeting-def-789',
    user: 'denis',
    details: { format: 'pdf', destination: '/Users/denis/Documents/meetings/' },
  },
  {
    id: 1,
    timestamp: '2026-05-16T10:50:00.555Z',
    event_type: 'summarize',
    meeting_id: 'meeting-def-789',
    user: 'denis',
    details: { model: 'llama3.3:70b', duration_ms: 4567, tokens: 2100 },
  },
];

// Check if Tauri is available
const isTauriAvailable = typeof window !== 'undefined' && '__TAURI__' in window;

export const useAuditStore = create<AuditState>((set, get) => ({
  entries: [],
  total: 0,
  page: 0,
  pageSize: 50,
  filters: {
    event_types: null,
    meeting_id: null,
    since: null,
  },
  loading: false,
  error: null,

  setFilters: (filters) => {
    set((state) => ({
      filters: { ...state.filters, ...filters },
      page: 0, // Reset to first page when filters change
    }));
    // Auto-fetch after filter change
    get().fetchAuditLog();
  },

  setPage: (page) => {
    set({ page });
    get().fetchAuditLog();
  },

  fetchAuditLog: async () => {
    const { page, pageSize, filters } = get();
    set({ loading: true, error: null });

    try {
      if (isTauriAvailable) {
        // Use real Tauri IPC when available
        const response = await ipc.auditQuery({
          limit: pageSize,
          offset: page * pageSize,
          event_types: filters.event_types,
          meeting_id: filters.meeting_id,
          since: filters.since,
        });

        set({
          entries: response.entries,
          total: response.total,
          loading: false,
        });
      } else {
        // Mock implementation for development
        console.warn('Tauri not available, using mock audit data');

        let filtered = MOCK_ENTRIES;

        if (filters.event_types && filters.event_types.length > 0) {
          filtered = filtered.filter((e) => filters.event_types!.includes(e.event_type));
        }

        if (filters.meeting_id) {
          filtered = filtered.filter((e) => e.meeting_id === filters.meeting_id);
        }

        if (filters.since) {
          filtered = filtered.filter((e) => e.timestamp >= filters.since!);
        }

        const start = page * pageSize;
        const paginated = filtered.slice(start, start + pageSize);

        set({
          entries: paginated,
          total: filtered.length,
          loading: false,
        });
      }
    } catch (error) {
      set({
        error: error instanceof Error ? error.message : 'Failed to fetch audit log',
        loading: false,
      });
    }
  },
}));
