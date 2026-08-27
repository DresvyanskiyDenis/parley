import { describe, it, expect, beforeEach, vi, type Mock } from 'vitest';
import { act, render, screen } from '@testing-library/react';
import { userEvent } from '@testing-library/user-event';

// --- Tauri runtime stubs ----------------------------------------------------
// We capture the registered listeners by event name so each test can drive the
// Overlay through state transitions by simulating the audio:* / live-* events
// that the real backend would emit.
const eventListeners = new Map<string, (payload: any) => void>();
const emitMock = vi.fn((..._args: unknown[]) => Promise.resolve());

vi.mock('../../lib/transport', () => ({
  emit: (name: string, payload?: unknown) => emitMock(name, payload),
  listen: vi.fn((name: string, cb: (payload: any) => void) => {
    eventListeners.set(name, cb);
    return Promise.resolve(() => {
      eventListeners.delete(name);
    });
  }),
}));

// Mock the IPC wrappers — Overlay calls ipc.pauseRecording / ipc.resumeRecording /
// ipc.stopRecording directly (NOT the state/recording.ts wrappers), because the
// overlay lives in a separate browser window with its own Zustand store that's
// always 'idle' — the state-aware wrappers would early-return. See §5.7 in
// docs/HANDOFF.md and the comment in Overlay.tsx.
const { ipcMocks } = vi.hoisted(() => ({
  ipcMocks: {
    pauseRecording: vi.fn(() => Promise.resolve()),
    resumeRecording: vi.fn(() => Promise.resolve()),
    stopRecording: vi.fn(() => Promise.resolve()),
  },
}));

vi.mock('../../lib/ipc', async () => {
  const actual = await vi.importActual<typeof import('../../lib/ipc')>('../../lib/ipc');
  return {
    ...actual,
    ipc: {
      ...actual.ipc,
      ...ipcMocks,
    },
  };
});

import Overlay from '../Overlay';

// Helpers to drive the Overlay's event subscriptions.
function fireState(state: 'recording' | 'paused' | 'stopped') {
  const cb = eventListeners.get('audio:state');
  if (!cb) throw new Error('audio:state listener not registered');
  act(() => cb({ state }));
}

function fireWords(words: Array<{ text: string; start: number; end: number }>) {
  const cb = eventListeners.get('live-words');
  if (!cb) throw new Error('live-words listener not registered');
  act(() =>
    cb({
      request_id: 'live-1',
      words,
      warming: false,
    }),
  );
}

function fireWarming() {
  const cb = eventListeners.get('live-warming');
  if (!cb) throw new Error('live-warming listener not registered');
  act(() => cb({ request_id: 'live-1' }));
}

function fireComplete(path = '/tmp/test.wav') {
  const cb = eventListeners.get('audio:complete');
  if (!cb) throw new Error('audio:complete listener not registered');
  act(() => cb({ path }));
}

function fireError() {
  const cb = eventListeners.get('audio:error');
  if (!cb) throw new Error('audio:error listener not registered');
  act(() =>
    cb({
      code: 'TEST',
      message: 'Boom',
      hint: 'Try again',
    }),
  );
}

describe('Overlay view (§5.7 unified recording window)', () => {
  beforeEach(() => {
    eventListeners.clear();
    emitMock.mockClear();
    (Object.values(ipcMocks) as Mock[]).forEach((m) => m.mockClear());
  });

  it('renders without crashing and registers all required listeners', () => {
    render(<Overlay />);

    // Listener set must include audio + live-* events.
    for (const name of [
      'audio:level',
      'audio:state',
      'audio:complete',
      'audio:error',
      'live-words',
      'live-warming',
      'live-stop',
    ]) {
      expect(eventListeners.has(name)).toBe(true);
    }

    // The rolling word strip mount point is always present.
    expect(screen.getByTestId('transcript-live')).toBeInTheDocument();
  });

  it('initial state shows Pause + Stop + Finish (recording)', () => {
    render(<Overlay />);

    // Default state is "recording" — controls match.
    expect(screen.getByTestId('btn-pause')).toBeInTheDocument();
    expect(screen.getByTestId('btn-stop')).toBeInTheDocument();
    expect(screen.getByTestId('btn-finish')).toBeInTheDocument();
    expect(screen.queryByTestId('btn-resume')).not.toBeInTheDocument();
  });

  it('shows Resume + Stop + Finish when paused', () => {
    render(<Overlay />);
    fireState('paused');

    expect(screen.getByTestId('btn-resume')).toBeInTheDocument();
    expect(screen.getByTestId('btn-stop')).toBeInTheDocument();
    expect(screen.getByTestId('btn-finish')).toBeInTheDocument();
    expect(screen.queryByTestId('btn-pause')).not.toBeInTheDocument();
  });

  it('hides all control buttons once stopped (only hint remains)', () => {
    render(<Overlay />);
    fireState('stopped');

    expect(screen.queryByTestId('btn-pause')).not.toBeInTheDocument();
    expect(screen.queryByTestId('btn-resume')).not.toBeInTheDocument();
    expect(screen.queryByTestId('btn-stop')).not.toBeInTheDocument();
    expect(screen.queryByTestId('btn-finish')).not.toBeInTheDocument();
    expect(
      screen.getByText(/Recording stopped — check the main window\./i),
    ).toBeInTheDocument();
  });

  it('clicking Pause invokes pauseRecording IPC', async () => {
    const user = userEvent.setup();
    render(<Overlay />);

    await user.click(screen.getByTestId('btn-pause'));
    expect(ipcMocks.pauseRecording).toHaveBeenCalledTimes(1);
  });

  it('clicking Resume (after pause) invokes resumeRecording IPC', async () => {
    const user = userEvent.setup();
    render(<Overlay />);
    fireState('paused');

    await user.click(screen.getByTestId('btn-resume'));
    expect(ipcMocks.resumeRecording).toHaveBeenCalledTimes(1);
  });

  it('clicking Stop invokes stopRecording without emitting overlay-finish-requested', async () => {
    const user = userEvent.setup();
    render(<Overlay />);

    await user.click(screen.getByTestId('btn-stop'));
    expect(ipcMocks.stopRecording).toHaveBeenCalledTimes(1);

    // Stop alone must not arm auto-nav. Even after the audio:complete event,
    // the overlay should NOT emit overlay-finish-requested.
    fireComplete();
    const overlayFinishEmits = emitMock.mock.calls.filter(
      (call) => call[0] === 'overlay-finish-requested',
    );
    expect(overlayFinishEmits).toHaveLength(0);
  });

  it('clicking Finish invokes stopRecording AND emits overlay-finish-requested on complete', async () => {
    const user = userEvent.setup();
    render(<Overlay />);

    await user.click(screen.getByTestId('btn-finish'));
    expect(ipcMocks.stopRecording).toHaveBeenCalledTimes(1);

    // The emit doesn't fire on the Finish click itself — it fires once the
    // backend confirms the recording is done via audio:complete. This is the
    // contract Record.tsx relies on (it arms autoNavOnDone).
    expect(emitMock).not.toHaveBeenCalledWith(
      'overlay-finish-requested',
      expect.anything(),
    );

    fireComplete();

    const overlayFinishEmits = emitMock.mock.calls.filter(
      (call) => call[0] === 'overlay-finish-requested',
    );
    expect(overlayFinishEmits).toHaveLength(1);
  });

  it('clicking Stop after Finish (before complete arrives) disarms auto-nav', async () => {
    // User clicks Finish, changes their mind, clicks Stop before the backend's
    // audio:complete arrives. The ref reset inside handleStop must win over the
    // armed finishRequestedRef from the Finish click — otherwise complete would
    // still trigger an auto-nav the user no longer wants.
    const user = userEvent.setup();
    render(<Overlay />);

    await user.click(screen.getByTestId('btn-finish'));
    await user.click(screen.getByTestId('btn-stop'));
    fireComplete();

    const overlayFinishEmits = emitMock.mock.calls.filter(
      (call) => call[0] === 'overlay-finish-requested',
    );
    expect(overlayFinishEmits).toHaveLength(0);
  });

  it('renders live transcript words as they arrive', () => {
    render(<Overlay />);

    fireWords([
      { text: 'Hello', start: 0, end: 0.3 },
      { text: 'world', start: 0.3, end: 0.6 },
    ]);

    const live = screen.getByTestId('transcript-live');
    expect(live).toHaveTextContent('Hello');
    expect(live).toHaveTextContent('world');
  });

  it('shows "Loading model…" while warming, then words once they arrive', () => {
    render(<Overlay />);

    fireWarming();
    expect(screen.getByText(/Loading model…/i)).toBeInTheDocument();

    fireWords([{ text: 'Ready', start: 0, end: 0.2 }]);
    expect(screen.queryByText(/Loading model…/i)).not.toBeInTheDocument();
    expect(screen.getByTestId('transcript-live')).toHaveTextContent('Ready');
  });

  it('renders the inline error band on audio:error', () => {
    render(<Overlay />);

    fireError();

    expect(screen.getByRole('alert')).toHaveTextContent('Boom');
    expect(screen.getByRole('alert')).toHaveTextContent('Try again');
  });
});
