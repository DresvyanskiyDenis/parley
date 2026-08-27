import { useEffect, useState } from 'react';
import { Link } from '@tanstack/react-router';
import { useAuditStore } from '../state/audit';
import '../styles/audit.css';

const EVENT_TYPES = ['transcribe', 'summarize', 'export', 'anonymize', 'save_template'];

const formatTimestamp = (iso: string) =>
  new Date(iso).toLocaleString('en-GB', {
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
  });

export default function Audit() {
  const { entries, total, page, pageSize, loading, error, setFilters, setPage, fetchAuditLog } = useAuditStore();
  const [selectedEventTypes, setSelectedEventTypes] = useState<string[]>([]);
  const [sinceDate, setSinceDate] = useState('');
  const [meetingIdFilter, setMeetingIdFilter] = useState('');
  const [expandedIds, setExpandedIds] = useState<Set<number>>(new Set());

  useEffect(() => {
    fetchAuditLog();
  }, [fetchAuditLog]);

  const handleEventTypeToggle = (eventType: string) => {
    const updated = selectedEventTypes.includes(eventType)
      ? selectedEventTypes.filter((t) => t !== eventType)
      : [...selectedEventTypes, eventType];
    setSelectedEventTypes(updated);
    setFilters({ event_types: updated.length > 0 ? updated : null });
  };

  const handleSinceDateChange = (value: string) => {
    setSinceDate(value);
    setFilters({ since: value || null });
  };

  const handleMeetingIdChange = (value: string) => {
    setMeetingIdFilter(value);
    setFilters({ meeting_id: value || null });
  };

  const hasActiveFilters = selectedEventTypes.length > 0 || sinceDate !== '' || meetingIdFilter !== '';

  const handleClearFilters = () => {
    setSelectedEventTypes([]);
    setSinceDate('');
    setMeetingIdFilter('');
    setFilters({ event_types: null, since: null, meeting_id: null });
  };

  const toggleDetails = (id: number) => {
    setExpandedIds((prev) => {
      const next = new Set(prev);
      if (next.has(id)) {
        next.delete(id);
      } else {
        next.add(id);
      }
      return next;
    });
  };

  const totalPages = Math.ceil(total / pageSize);
  const canGoPrev = page > 0;
  const canGoNext = page < totalPages - 1;

  return (
    <section className="audit-page">
      <div className="audit-header">
        <h1 className="audit-title">Audit Log</h1>
        <p className="audit-subtitle">System activity history</p>
      </div>

      <div className="audit-filter-bar">
        <div className="filter-group">
          <span className="filter-group-label">Event Types</span>
          <div className="filter-event-types">
            {EVENT_TYPES.map((type) => (
              <label key={type} className="filter-checkbox">
                <input
                  type="checkbox"
                  checked={selectedEventTypes.includes(type)}
                  onChange={() => handleEventTypeToggle(type)}
                />
                <span>{type}</span>
              </label>
            ))}
          </div>
        </div>

        <div className="filter-group">
          <label htmlFor="since-date">Since</label>
          <input
            id="since-date"
            type="date"
            value={sinceDate}
            onChange={(e) => handleSinceDateChange(e.target.value)}
            className="filter-input"
          />
        </div>

        <div className="filter-group">
          <label htmlFor="meeting-id">Meeting ID</label>
          <input
            id="meeting-id"
            type="text"
            value={meetingIdFilter}
            onChange={(e) => handleMeetingIdChange(e.target.value)}
            placeholder="Filter by meeting ID"
            className="filter-input"
          />
        </div>

        {hasActiveFilters && (
          <button type="button" className="filter-clear" onClick={handleClearFilters}>
            Clear filters
          </button>
        )}
      </div>

      {error && <div className="audit-error">{error}</div>}

      {loading ? (
        <div className="audit-table-loading">Loading...</div>
      ) : entries.length === 0 ? (
        <div className="audit-table-empty">
          {hasActiveFilters ? (
            <p>
              No entries match these filters —{' '}
              <button type="button" onClick={handleClearFilters}>
                clear filters
              </button>{' '}
              to see everything.
            </p>
          ) : (
            <p>
              No audit entries found — <Link to="/">start a recording</Link> and activity will appear here as you
              transcribe, summarize, and export.
            </p>
          )}
        </div>
      ) : (
        <>
          <div className="audit-summary">
            Showing {entries.length} of {total} entries
          </div>
          <div className="audit-table-scroll">
            <table className="audit-table">
              <thead>
                <tr>
                  <th className="is-numeric">ID</th>
                  <th>Timestamp</th>
                  <th>Event Type</th>
                  <th>Meeting ID</th>
                  <th>User</th>
                  <th>Details</th>
                </tr>
              </thead>
              <tbody>
                {entries.map((entry) => {
                  const isExpanded = expandedIds.has(entry.id);
                  return (
                    <tr key={entry.id}>
                      <td className="id-cell is-numeric">{entry.id}</td>
                      <td className="timestamp-cell">{formatTimestamp(entry.timestamp)}</td>
                      <td className="event-type-cell">{entry.event_type}</td>
                      <td className="meeting-cell">
                        {entry.meeting_id ?? <span className="no-meeting">—</span>}
                      </td>
                      <td className="user-cell">{entry.user}</td>
                      <td className="details-cell">
                        <button
                          className="details-toggle"
                          onClick={() => toggleDetails(entry.id)}
                          aria-expanded={isExpanded}
                        >
                          {isExpanded ? 'Hide' : 'Show'}
                        </button>
                        {isExpanded && (
                          <pre className="details-json">{JSON.stringify(entry.details, null, 2)}</pre>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>

          <div className="audit-pagination">
            <button onClick={() => setPage(page - 1)} disabled={!canGoPrev} className="btn">
              Previous
            </button>
            <span className="pagination-info">
              Page {page + 1} of {totalPages || 1}
            </span>
            <button onClick={() => setPage(page + 1)} disabled={!canGoNext} className="btn">
              Next
            </button>
          </div>
        </>
      )}
    </section>
  );
}
