import { describe, it, expect, beforeEach, vi } from 'vitest';
import { usePipeline } from '../pipeline';
import { useSettings } from '../settings';

vi.mock('../../lib/ipc', () => ({
  ipc: {
    createMeeting: vi.fn().mockResolvedValue(undefined),
    transcribe: vi.fn().mockResolvedValue({
      words: [
        { text: 'hello', start: 0, end: 0.5 },
        { text: 'world', start: 0.5, end: 1.0 },
      ],
    }),
    diarize: vi.fn().mockResolvedValue({
      segments: [
        { start: 0, end: 0.5, speaker_id: 'SPEAKER_00' },
        { start: 0.5, end: 1.0, speaker_id: 'SPEAKER_01' },
      ],
    }),
    align: vi.fn().mockResolvedValue({
      words: [
        { text: 'hello', start: 0, end: 0.5, speaker: 'SPEAKER_00' },
        { text: 'world', start: 0.5, end: 1.0, speaker: 'SPEAKER_01' },
      ],
    }),
    anonymize: vi.fn().mockResolvedValue({ text: 'redacted', mapping: {} }),
    summarize: vi.fn().mockResolvedValue({ summary: 'Mock summary' }),
  },
}));

vi.mock('../../lib/events', () => ({
  onMlProgress: vi.fn().mockResolvedValue(vi.fn()),
  onMlToken: vi.fn().mockResolvedValue(vi.fn()),
  onMlError: vi.fn().mockResolvedValue(vi.fn()),
}));

describe('pipeline store', () => {
  beforeEach(() => {
    usePipeline.getState().reset();
    // Default off so existing assertions (counts of diarize/align calls)
    // stay deterministic — the diarization-on path has its own test.
    useSettings.setState({
      settings: { ...useSettings.getState().settings, enable_diarization: false },
    });
    vi.clearAllMocks();
  });

  it('has correct initial state', () => {
    const s = usePipeline.getState();
    expect(s.state).toBe('idle');
    expect(s.meetingId).toBeNull();
    expect(s.transcriptProgress).toBe(0);
    expect(s.summaryTokens).toBe('');
    expect(s.errorMessage).toBeNull();
  });

  it('runs create → transcribe → done when anonymise is off', async () => {
    const { ipc } = await import('../../lib/ipc');
    await usePipeline.getState().start('/tmp/test.wav', 'whisper', 'en', false);
    const s = usePipeline.getState();
    expect(s.state).toBe('done');
    expect(s.meetingId).toMatch(/^meeting-/);
    expect(s.errorMessage).toBeNull();
    expect(vi.mocked(ipc.diarize)).not.toHaveBeenCalled();
    expect(vi.mocked(ipc.align)).not.toHaveBeenCalled();
    expect(vi.mocked(ipc.anonymize)).not.toHaveBeenCalled();
    expect(vi.mocked(ipc.summarize)).not.toHaveBeenCalled();
  });

  it('runs create → transcribe → diarize → align → done when diarization is on', async () => {
    useSettings.setState({
      settings: { ...useSettings.getState().settings, enable_diarization: true },
    });
    const { ipc } = await import('../../lib/ipc');
    const states: string[] = [];
    const unsubscribe = usePipeline.subscribe((s) => states.push(s.state));
    await usePipeline.getState().start('/tmp/test.wav', 'whisper', 'en', false);
    unsubscribe();
    const s = usePipeline.getState();
    expect(s.state).toBe('done');
    expect(vi.mocked(ipc.diarize)).toHaveBeenCalledTimes(1);
    expect(vi.mocked(ipc.align)).toHaveBeenCalledTimes(1);
    // align gets meeting_id because anonymise=false → align is the persister.
    expect(vi.mocked(ipc.align)).toHaveBeenCalledWith(
      expect.objectContaining({ meeting_id: s.meetingId }),
    );
    // Phases fire in order. Filter to the ones we care about and dedupe
    // consecutive duplicates — secondary set({ currentJobId }) calls inside
    // the same phase re-emit the unchanged `state` to subscribers.
    const interesting = ['creating_meeting', 'transcribing', 'diarizing', 'aligning', 'done'];
    const phaseStates = states
      .filter((st) => interesting.includes(st))
      .filter((st, i, arr) => st !== arr[i - 1]);
    expect(phaseStates).toEqual([
      'creating_meeting',
      'transcribing',
      'diarizing',
      'aligning',
      'done',
    ]);
    expect(vi.mocked(ipc.anonymize)).not.toHaveBeenCalled();
  });

  it('skips diarize + align when enable_diarization is false', async () => {
    const { ipc } = await import('../../lib/ipc');
    await usePipeline.getState().start('/tmp/test.wav', 'whisper', 'en', false);
    expect(vi.mocked(ipc.diarize)).not.toHaveBeenCalled();
    expect(vi.mocked(ipc.align)).not.toHaveBeenCalled();
    expect(usePipeline.getState().state).toBe('done');
  });

  it('diarization + anonymise: align omits meeting_id (anonymize persists)', async () => {
    useSettings.setState({
      settings: { ...useSettings.getState().settings, enable_diarization: true },
    });
    const { ipc } = await import('../../lib/ipc');
    await usePipeline.getState().start('/tmp/test.wav', 'whisper', 'en', true);
    const s = usePipeline.getState();
    expect(s.state).toBe('done');
    expect(vi.mocked(ipc.align)).toHaveBeenCalledWith(
      expect.objectContaining({ meeting_id: undefined }),
    );
    expect(vi.mocked(ipc.anonymize)).toHaveBeenCalledTimes(1);
    // anonymize gets the diarised words (with speaker labels) and the seeded speakers.
    expect(vi.mocked(ipc.anonymize)).toHaveBeenCalledWith(
      expect.objectContaining({
        meeting_id: s.meetingId,
        words: expect.arrayContaining([
          expect.objectContaining({ speaker: 'SPEAKER_00' }),
        ]),
        speakers: expect.arrayContaining([{ id: 'SPEAKER_00' }, { id: 'SPEAKER_01' }]),
      }),
    );
  });

  it('runs create → transcribe → anonymise → done when anonymise is on', async () => {
    const { ipc } = await import('../../lib/ipc');
    await usePipeline.getState().start('/tmp/test.wav', 'whisper', 'en', true);
    const s = usePipeline.getState();
    expect(s.state).toBe('done');
    expect(vi.mocked(ipc.transcribe)).toHaveBeenCalledWith(
      expect.objectContaining({ anonymise: true }),
    );
    expect(vi.mocked(ipc.anonymize)).toHaveBeenCalledTimes(1);
    expect(vi.mocked(ipc.anonymize)).toHaveBeenCalledWith(
      expect.objectContaining({ meeting_id: s.meetingId }),
    );
    expect(vi.mocked(ipc.summarize)).not.toHaveBeenCalled();
  });

  it('transitions to error state when transcribe rejects', async () => {
    const { ipc } = await import('../../lib/ipc');
    vi.mocked(ipc.transcribe).mockRejectedValueOnce(new Error('whisper boom'));

    await usePipeline.getState().start('/tmp/test.wav', 'whisper', 'en', false);
    const s = usePipeline.getState();
    expect(s.state).toBe('error');
    expect(s.errorMessage).toContain('whisper boom');
  });

  it('summarise() runs only the summarize step and ends in done', async () => {
    const { ipc } = await import('../../lib/ipc');
    await usePipeline.getState().summarise('m-1', 'standard-minutes', 'hello world', 'en');
    const s = usePipeline.getState();
    expect(s.state).toBe('done');
    expect(s.meetingId).toBe('m-1');
    expect(vi.mocked(ipc.summarize)).toHaveBeenCalledWith(
      expect.objectContaining({
        meeting_id: 'm-1',
        template_id: 'standard-minutes',
        text: 'hello world',
      }),
    );
  });

  it('summarise() error path', async () => {
    const { ipc } = await import('../../lib/ipc');
    vi.mocked(ipc.summarize).mockRejectedValueOnce(new Error('ollama boom'));
    await usePipeline.getState().summarise('m-1', 'standard-minutes', 'hello world');
    const s = usePipeline.getState();
    expect(s.state).toBe('error');
    expect(s.errorMessage).toContain('ollama boom');
  });

  it('reset clears all state', async () => {
    await usePipeline.getState().start('/tmp/test.wav', 'whisper', 'en', false);
    usePipeline.getState().reset();
    const s = usePipeline.getState();
    expect(s.state).toBe('idle');
    expect(s.meetingId).toBeNull();
    expect(s.transcriptProgress).toBe(0);
    expect(s.summaryTokens).toBe('');
    expect(s.errorMessage).toBeNull();
  });

  it('start is idempotent — second call while not idle is a no-op', async () => {
    const { ipc } = await import('../../lib/ipc');
    const firstCall = usePipeline.getState().start('/tmp/a.wav', 'whisper', 'en', false);
    await usePipeline.getState().start('/tmp/b.wav', 'whisper', 'en', false);
    await firstCall;
    expect(vi.mocked(ipc.createMeeting)).toHaveBeenCalledTimes(1);
  });
});
