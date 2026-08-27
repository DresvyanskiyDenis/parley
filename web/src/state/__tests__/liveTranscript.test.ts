import { describe, it, expect, beforeEach, afterEach, vi } from 'vitest';
import { useLiveTranscript } from '../liveTranscript';

// Capture the most-recent ml:progress listener so tests can drive it.
const progressListeners: Array<(payload: { job_id?: string; percent: number; message: string }) => void> = [];

vi.mock('../../lib/transport', () => ({
  emit: vi.fn().mockResolvedValue(undefined),
  listen: vi.fn().mockImplementation((eventName: string, cb: (payload: unknown) => void) => {
    if (eventName === 'ml:progress') {
      progressListeners.push(cb);
    }
    return Promise.resolve(() => {});
  }),
}));

vi.mock('../../lib/ipc', () => ({
  ipc: {
    transcribeWindow: vi.fn().mockResolvedValue({
      request_id: 'live-1',
      words: [
        { text: 'hello', start: 0, end: 0.4 },
        { text: 'world', start: 0.4, end: 0.9 },
      ],
    }),
  },
}));

describe('live transcript store', () => {
  beforeEach(() => {
    vi.useFakeTimers();
    useLiveTranscript.getState().stop();
    useLiveTranscript.setState({
      active: false,
      requestId: null,
      words: [],
      error: null,
      warming: false,
    });
    progressListeners.length = 0;
    vi.clearAllMocks();
  });

  afterEach(() => {
    useLiveTranscript.getState().stop();
    vi.useRealTimers();
  });

  it('starts inactive with no words', () => {
    const s = useLiveTranscript.getState();
    expect(s.active).toBe(false);
    expect(s.words).toEqual([]);
  });

  it('start() marks store active and assigns a requestId', () => {
    useLiveTranscript.getState().start('/tmp/m.wav', 'parakeet');
    const s = useLiveTranscript.getState();
    expect(s.active).toBe(true);
    expect(s.requestId).toMatch(/^live-/);
  });

  it('stop() clears active flag', () => {
    useLiveTranscript.getState().start('/tmp/m.wav', 'parakeet');
    useLiveTranscript.getState().stop();
    expect(useLiveTranscript.getState().active).toBe(false);
  });

  it('start() is idempotent — second call while active is a no-op', () => {
    useLiveTranscript.getState().start('/tmp/a.wav', 'parakeet');
    const firstId = useLiveTranscript.getState().requestId;
    useLiveTranscript.getState().start('/tmp/b.wav', 'parakeet');
    expect(useLiveTranscript.getState().requestId).toBe(firstId);
  });

  it('populates words from a successful poll', async () => {
    useLiveTranscript.getState().start('/tmp/m.wav', 'parakeet');
    await vi.advanceTimersByTimeAsync(2600);
    await Promise.resolve();
    useLiveTranscript.getState().stop();

    const s = useLiveTranscript.getState();
    expect(s.words.map((w) => w.text)).toEqual(['hello', 'world']);
  });

  it('does not re-emit when consecutive polls return identical words', async () => {
    const { ipc } = await import('../../lib/ipc');
    const { emit } = await import('../../lib/transport');

    useLiveTranscript.getState().start('/tmp/m.wav', 'parakeet');

    // Drive two consecutive polls returning the same words.
    await vi.advanceTimersByTimeAsync(2600);
    await Promise.resolve();
    await vi.advanceTimersByTimeAsync(2600);
    await Promise.resolve();
    useLiveTranscript.getState().stop();

    expect(vi.mocked(ipc.transcribeWindow)).toHaveBeenCalledTimes(2);
    // Only the first poll should propagate a `live-words` emit; the second
    // poll's identical result must be a no-op.
    const liveWordsCalls = vi
      .mocked(emit)
      .mock.calls.filter(([name]) => name === 'live-words');
    expect(liveWordsCalls).toHaveLength(1);
  });

  it('sets warming=true when an ml:progress event matching our requestId arrives', async () => {
    useLiveTranscript.getState().start('/tmp/m.wav', 'parakeet');
    // Wait for the async listener registration to settle.
    await Promise.resolve();
    await Promise.resolve();

    const requestId = useLiveTranscript.getState().requestId!;
    // Drive the captured ml:progress listener with a matching job_id.
    for (const fn of progressListeners) {
      fn({ job_id: requestId, percent: 0, message: 'Loading Parakeet model...' });
    }

    expect(useLiveTranscript.getState().warming).toBe(true);

    // First real result clears warming.
    await vi.advanceTimersByTimeAsync(2600);
    await Promise.resolve();
    expect(useLiveTranscript.getState().warming).toBe(false);

    useLiveTranscript.getState().stop();
  });

  it('ignores ml:progress events for a different requestId', async () => {
    useLiveTranscript.getState().start('/tmp/m.wav', 'parakeet');
    await Promise.resolve();
    await Promise.resolve();
    for (const fn of progressListeners) {
      fn({ job_id: 'not-our-request', percent: 0, message: 'something else' });
    }
    expect(useLiveTranscript.getState().warming).toBe(false);
    useLiveTranscript.getState().stop();
  });

  it('records error from IPC failure on the first poll', async () => {
    const { ipc } = await import('../../lib/ipc');
    vi.mocked(ipc.transcribeWindow).mockRejectedValueOnce(new Error('boom'));

    useLiveTranscript.getState().start('/tmp/m.wav', 'parakeet');
    // Advance just past the first poll interval (2.5 s) — do not let
    // subsequent polls fire so the test stays deterministic.
    await vi.advanceTimersByTimeAsync(2600);
    await Promise.resolve();
    // Stop polling before more retries run.
    useLiveTranscript.getState().stop();

    expect(useLiveTranscript.getState().error).toContain('boom');
  });

  it('accumulates words across overlapping windows without duplicates', async () => {
    const { ipc } = await import('../../lib/ipc');
    const { emit } = await import('../../lib/transport');

    // First poll: window_start_s=0, two words at 0.5-1.0 and 1.0-1.5
    vi.mocked(ipc.transcribeWindow).mockResolvedValueOnce({
      request_id: 'live-1',
      words: [
        { text: 'one', start: 0.5, end: 1.0, speaker: undefined },
        { text: 'two', start: 1.0, end: 1.5, speaker: undefined },
      ],
      window_start_s: 0,
    });

    useLiveTranscript.getState().start('/tmp/m.wav', 'parakeet');
    await vi.advanceTimersByTimeAsync(2600);
    await Promise.resolve();

    let s = useLiveTranscript.getState();
    expect(s.words.map((w) => w.text)).toEqual(['one', 'two']);

    // Second poll: window_start_s=1.2, overlapping with 'two' (new decode) + 'three'
    vi.mocked(ipc.transcribeWindow).mockResolvedValueOnce({
      request_id: 'live-1',
      words: [
        { text: 'two', start: 1.2, end: 1.7, speaker: undefined },
        { text: 'three', start: 1.7, end: 2.2, speaker: undefined },
      ],
      window_start_s: 1.2,
    });

    await vi.advanceTimersByTimeAsync(2600);
    await Promise.resolve();

    s = useLiveTranscript.getState();
    // Should have: 'one' (start 0.5 < 1.2, kept), 'two' (updated from new window), 'three' (new)
    expect(s.words.map((w) => w.text)).toEqual(['one', 'two', 'three']);
    expect(s.words).toHaveLength(3);

    // Both polls should have emitted live-words (content changed each time).
    const liveWordsCalls = vi.mocked(emit).mock.calls.filter(([name]) => name === 'live-words');
    expect(liveWordsCalls).toHaveLength(2);

    useLiveTranscript.getState().stop();
  });
});
