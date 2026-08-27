import { useNavigate } from '@tanstack/react-router';
import { useLibrary } from '../state/library';
import { ipc } from '../lib/ipc';
import type { MeetingInfo } from '../types/meeting';

export function MeetingList() {
  const navigate = useNavigate();
  const { meetings, selectedMeetingId, selectMeeting, loadMeeting } = useLibrary();

  const sortedMeetings = [...(meetings ?? [])].sort((a, b) =>
    new Date(b.created_at).getTime() - new Date(a.created_at).getTime()
  );

  const formatRelativeDate = (dateStr: string): string => {
    const date = new Date(dateStr);
    const now = new Date();
    const diffMs = now.getTime() - date.getTime();
    const diffDays = Math.floor(diffMs / (1000 * 60 * 60 * 24));

    if (diffDays === 0) return 'Today';
    if (diffDays === 1) return 'Yesterday';
    if (diffDays < 7) return `${diffDays} days ago`;
    if (diffDays < 30) {
      const weeks = Math.floor(diffDays / 7);
      return `${weeks} week${weeks > 1 ? 's' : ''} ago`;
    }
    const months = Math.floor(diffDays / 30);
    return `${months} month${months > 1 ? 's' : ''} ago`;
  };

  const formatDuration = (seconds: number): string => {
    const hours = Math.floor(seconds / 3600);
    const minutes = Math.floor((seconds % 3600) / 60);
    const secs = Math.floor(seconds % 60);
    const pad = (n: number) => n.toString().padStart(2, '0');
    // Seconds matter here: most of these recordings are minutes long, and the
    // old M-only format rendered every short one as a flat "0:00".
    if (hours > 0) {
      return `${hours}:${pad(minutes)}:${pad(secs)}`;
    }
    return `${minutes}:${pad(secs)}`;
  };

  const handleMeetingClick = (meeting: MeetingInfo) => {
    selectMeeting(meeting.meeting_id);
    loadMeeting(meeting.meeting_id);
    navigate({ to: '/meeting/$id', params: { id: meeting.meeting_id } });
  };

  const handleDeleteMeeting = async (
    event: React.MouseEvent,
    meetingId: string,
    title: string
  ) => {
    event.stopPropagation();

    if (!window.confirm(`Delete "${title}"? This cannot be undone.`)) {
      return;
    }

    try {
      await ipc.deleteMeeting({ meeting_id: meetingId });
      // Reload the meeting list by invoking the list_meetings endpoint
      const response = await ipc.listMeetings();
      useLibrary.setState({ meetings: response.meetings });
    } catch (error) {
      console.error('Failed to delete meeting:', error);
      alert(`Failed to delete meeting: ${error}`);
    }
  };

  return (
    <div className="meeting-list">
      {sortedMeetings.length === 0 ? (
        <div className="meeting-list-empty">
          <p>No meetings yet.</p>
          <button
            className="meeting-list-empty-action"
            onClick={() => navigate({ to: '/' })}
          >
            Record your first meeting
          </button>
        </div>
      ) : (
        sortedMeetings.map((meeting) => (
          <div key={meeting.meeting_id} className="meeting-row-container">
            <button
              className={`meeting-row ${selectedMeetingId === meeting.meeting_id ? 'active' : ''}`}
              onClick={() => handleMeetingClick(meeting)}
            >
              <div className="meeting-row-title">
                {meeting.is_anonymised && <span className="anonymised-dot" />}
                {meeting.title}
              </div>
              <div className="meeting-row-meta">
                <span className="meeting-row-date">{formatRelativeDate(meeting.created_at)}</span>
                {/* A recording of unknown length is not a recording of zero
                    length — older rows have no duration, so say nothing. */}
                {meeting.duration_seconds > 0 && (
                  <>
                    <span className="meeting-row-divider">•</span>
                    <span className="meeting-row-duration">
                      {formatDuration(meeting.duration_seconds)}
                    </span>
                  </>
                )}
                {meeting.has_summary && (
                  <>
                    <span className="meeting-row-divider">•</span>
                    <span className="meeting-row-badge" title="Has summary">
                      Summary
                    </span>
                  </>
                )}
              </div>
            </button>
            <button
              className="meeting-row-delete"
              aria-label="Delete meeting"
              onClick={(e) => handleDeleteMeeting(e, meeting.meeting_id, meeting.title)}
            >
              Delete
            </button>
          </div>
        ))
      )}
    </div>
  );
}
