import { useEffect, useState } from 'react';
import { useNavigate } from '@tanstack/react-router';
import { useLibrary } from '../state/library';

export function SearchBox() {
  const navigate = useNavigate();
  const { searchQuery, searchHits, setSearchQuery, selectMeeting, meetings } = useLibrary();
  const [inputValue, setInputValue] = useState(searchQuery);

  useEffect(() => {
    const timer = setTimeout(() => {
      setSearchQuery(inputValue);
    }, 200);

    return () => clearTimeout(timer);
  }, [inputValue, setSearchQuery]);

  const handleHitClick = (meetingId: string) => {
    selectMeeting(meetingId);
    navigate({ to: '/meeting/$id', params: { id: meetingId } });
    setInputValue('');
    setSearchQuery('');
  };

  const highlightSnippet = (snippet: string, query: string) => {
    if (!query) return snippet;

    const parts = snippet.split(new RegExp(`(${query})`, 'gi'));
    return parts.map((part, i) =>
      part.toLowerCase() === query.toLowerCase() ? <mark key={i}>{part}</mark> : part
    );
  };

  const getMeetingTitle = (meetingId: string): string => {
    const meeting = meetings.find((m) => m.meeting_id === meetingId);
    return meeting?.title || meetingId;
  };

  const getMeetingDate = (meetingId: string): string => {
    const meeting = meetings.find((m) => m.meeting_id === meetingId);
    if (!meeting) return '';
    const date = new Date(meeting.created_at);
    return date.toLocaleDateString('en-US', { month: 'short', day: 'numeric' });
  };

  return (
    <div className="search-box">
      <div className="search-input-wrapper">
        <svg
          className="search-icon"
          width="16"
          height="16"
          viewBox="0 0 16 16"
          fill="none"
          xmlns="http://www.w3.org/2000/svg"
        >
          <circle cx="7" cy="7" r="5.5" stroke="currentColor" strokeWidth="1.5" />
          <path d="M11 11L14 14" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" />
        </svg>
        <input
          type="text"
          placeholder="Search meetings..."
          value={inputValue}
          onChange={(e) => setInputValue(e.target.value)}
          className="search-input"
        />
      </div>

      {searchQuery && (
        <div className="search-hits">
          {searchHits.length > 0 ? (
            searchHits.map((hit, idx) => (
              <button
                key={`${hit.meeting_id}-${idx}`}
                className="search-hit-card"
                onClick={() => handleHitClick(hit.meeting_id)}
              >
                <div className="search-hit-header">
                  <span className="search-hit-title">{getMeetingTitle(hit.meeting_id)}</span>
                  <span className="search-hit-date">{getMeetingDate(hit.meeting_id)}</span>
                </div>
                <div className="search-hit-snippet">
                  {highlightSnippet(hit.snippet, searchQuery)}
                </div>
                <div className="search-hit-type">{hit.type}</div>
              </button>
            ))
          ) : (
            <div className="search-empty">
              No results for "{searchQuery}". Try a different search term.
            </div>
          )}
        </div>
      )}
    </div>
  );
}
