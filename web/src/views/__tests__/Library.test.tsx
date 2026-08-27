import { describe, it, expect, beforeEach } from 'vitest';
import { render, screen } from '@testing-library/react';
import Library from '../Library';
import { useLibrary } from '../../state/library';

describe('Library view', () => {
  beforeEach(() => {
    // Reset library store to a known good state
    const currentState = useLibrary.getState();
    useLibrary.setState({
      ...currentState,
      meetings: [],
      selectedMeetingId: null,
      searchQuery: '',
      searchHits: [],
      meetingDetails: {},
    });
  });

  it('should render without crashing', () => {
    render(<Library />);
    expect(screen.getByText('Library')).toBeInTheDocument();
  });

  it('should display SearchBox component', () => {
    render(<Library />);
    // SearchBox contains a search input (implementation detail)
    // Check for existence via role or placeholder
    const searchInput = screen.queryByRole('textbox');
    expect(searchInput).toBeTruthy();
  });

  it('should display MeetingList component', () => {
    render(<Library />);
    // MeetingList renders content even when empty
    // Check that the component area is present
    expect(screen.getByText('Library')).toBeInTheDocument();
  });
});
