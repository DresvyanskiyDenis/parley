/**
 * AuditTable - pure presentational component for audit log entries
 */
import React, { useState } from 'react';
import type { AuditEntry } from '../state/audit';
import '../styles/audit.css';

interface AuditTableProps {
  entries: AuditEntry[];
  loading?: boolean;
}

export const AuditTable: React.FC<AuditTableProps> = ({ entries, loading = false }) => {
  const [expandedRows, setExpandedRows] = useState<Set<number>>(new Set());

  const toggleRow = (id: number) => {
    setExpandedRows((prev) => {
      const next = new Set(prev);
      if (next.has(id)) {
        next.delete(id);
      } else {
        next.add(id);
      }
      return next;
    });
  };

  const formatTimestamp = (iso: string) => {
    const date = new Date(iso);
    return date.toLocaleString('en-GB', {
      year: 'numeric',
      month: '2-digit',
      day: '2-digit',
      hour: '2-digit',
      minute: '2-digit',
      second: '2-digit',
    });
  };

  if (loading) {
    return (
      <div className="audit-table-loading">
        <p>Loading audit log...</p>
      </div>
    );
  }

  if (entries.length === 0) {
    return (
      <div className="audit-table-empty">
        <p>No audit entries found. They will appear here once you record, summarize, or export a meeting.</p>
      </div>
    );
  }

  return (
    <div className="audit-table-scroll">
      <table className="audit-table">
        <thead>
          <tr>
            <th>Timestamp</th>
            <th>Event Type</th>
            <th>Meeting</th>
            <th>User</th>
            <th>Details</th>
          </tr>
        </thead>
        <tbody>
          {entries.map((entry) => {
            const isExpanded = expandedRows.has(entry.id);
            return (
              <tr key={entry.id} className="audit-row">
                <td className="timestamp-cell">{formatTimestamp(entry.timestamp)}</td>
                <td className="event-type-cell">{entry.event_type}</td>
                <td className="meeting-cell">
                  {entry.meeting_id ? (
                    <a href={`/meeting/${entry.meeting_id}`} className="meeting-link">
                      {entry.meeting_id}
                    </a>
                  ) : (
                    <span className="no-meeting">—</span>
                  )}
                </td>
                <td className="user-cell">{entry.user}</td>
                <td className="details-cell">
                  <button
                    className="details-toggle"
                    onClick={() => toggleRow(entry.id)}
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
  );
};
