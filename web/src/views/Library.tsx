import { useEffect } from 'react';
import { SearchBox } from '../components/SearchBox';
import { MeetingList } from '../components/MeetingList';
import { useLibrary } from '../state/library';
import '../styles/library.css';

export default function Library() {
  const loadMeetings = useLibrary((state) => state.loadMeetings);

  useEffect(() => {
    loadMeetings();
  }, [loadMeetings]);

  return (
    <section className="library-view">
      <h1 className="library-header">Library</h1>
      <SearchBox />
      <MeetingList />
    </section>
  );
}
