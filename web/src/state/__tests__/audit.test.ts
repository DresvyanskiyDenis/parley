import { describe, it, expect, beforeEach } from 'vitest';
import { useAuditStore } from '../audit';

describe('audit store', () => {
  beforeEach(() => {
    // Reset store to initial state
    useAuditStore.setState({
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
    });
  });

  it('should have correct initial state', () => {
    const state = useAuditStore.getState();
    expect(state.entries).toEqual([]);
    expect(state.total).toBe(0);
    expect(state.page).toBe(0);
    expect(state.pageSize).toBe(50);
    expect(state.filters).toEqual({
      event_types: null,
      meeting_id: null,
      since: null,
    });
    expect(state.loading).toBe(false);
    expect(state.error).toBeNull();
  });

  describe('setFilters', () => {
    it('should update filters and reset page', () => {
      const { setPage, setFilters } = useAuditStore.getState();

      setPage(2);
      expect(useAuditStore.getState().page).toBe(2);

      setFilters({ event_types: ['transcribe'] });

      const state = useAuditStore.getState();
      expect(state.filters.event_types).toEqual(['transcribe']);
      expect(state.page).toBe(0);
    });
  });

  describe('setPage', () => {
    it('should update page', () => {
      const { setPage } = useAuditStore.getState();

      setPage(3);
      expect(useAuditStore.getState().page).toBe(3);
    });
  });

  describe('fetchAuditLog', () => {
    it('should set loading state', async () => {
      const { fetchAuditLog } = useAuditStore.getState();

      // The store sets loading synchronously, but we need to check after the Promise resolves
      await fetchAuditLog();
      expect(useAuditStore.getState().loading).toBe(false);
    });

    it('should load mock data when Tauri not available', async () => {
      const { fetchAuditLog } = useAuditStore.getState();

      await fetchAuditLog();

      const state = useAuditStore.getState();
      expect(state.entries.length).toBeGreaterThan(0);
      expect(state.total).toBeGreaterThan(0);
    });

    it('should filter by event_types', async () => {
      const { setFilters, fetchAuditLog } = useAuditStore.getState();

      setFilters({ event_types: ['export'] });
      await fetchAuditLog();

      const state = useAuditStore.getState();
      expect(state.entries.every((e) => e.event_type === 'export')).toBe(true);
    });

    it('should filter by meeting_id', async () => {
      const { setFilters, fetchAuditLog } = useAuditStore.getState();

      setFilters({ meeting_id: 'meeting-abc-123' });
      await fetchAuditLog();

      const state = useAuditStore.getState();
      expect(state.entries.every((e) => e.meeting_id === 'meeting-abc-123')).toBe(true);
    });

    it('should paginate results', async () => {
      const { setPage, fetchAuditLog } = useAuditStore.getState();

      await fetchAuditLog();
      const firstPageEntries = useAuditStore.getState().entries;

      setPage(1);
      await fetchAuditLog();
      const secondPageEntries = useAuditStore.getState().entries;

      // Should have different entries (or empty if not enough data)
      if (firstPageEntries.length > 0 && secondPageEntries.length > 0) {
        expect(firstPageEntries[0].id).not.toBe(secondPageEntries[0].id);
      }
    });
  });
});
