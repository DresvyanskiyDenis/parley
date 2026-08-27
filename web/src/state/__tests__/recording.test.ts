import { describe, it, expect, beforeEach, afterEach, vi } from 'vitest';
import { useRecording } from '../recording';

// Mock the ipc module
vi.mock('../../lib/ipc', () => ({
  ipc: {
    startRecording: vi.fn().mockResolvedValue(undefined),
    pauseRecording: vi.fn().mockResolvedValue(undefined),
    resumeRecording: vi.fn().mockResolvedValue(undefined),
    stopRecording: vi.fn().mockResolvedValue(undefined),
  },
}));

// Mock the events module
vi.mock('../../lib/events', () => ({
  onAudioLevel: vi.fn().mockResolvedValue(vi.fn()),
  onAudioComplete: vi.fn().mockResolvedValue(vi.fn()),
  onAudioError: vi.fn().mockResolvedValue(vi.fn()),
}));

describe('recording store', () => {
  beforeEach(() => {
    // Reset store to initial state
    useRecording.getState().reset();
    vi.clearAllMocks();
  });

  afterEach(() => {
    vi.clearAllTimers();
  });

  it('should have correct initial state', () => {
    const state = useRecording.getState();
    expect(state.state).toBe('idle');
    expect(state.elapsedSec).toBe(0);
    expect(state.mic).toBe(0);
    expect(state.system).toBe(0);
    expect(state.anonymise).toBe(false);
    expect(state.glossary).toEqual([]);
    expect(state.error).toBeNull();
    expect(state.wavPath).toBeNull();
  });

  describe('setState', () => {
    it('should update state', () => {
      const { setState } = useRecording.getState();
      setState('recording');
      expect(useRecording.getState().state).toBe('recording');
    });
  });

  describe('setLevel', () => {
    it('should update mic and system levels', () => {
      const { setLevel } = useRecording.getState();
      setLevel({ mic: 0.7, system: 0.5 });

      const state = useRecording.getState();
      expect(state.mic).toBe(0.7);
      expect(state.system).toBe(0.5);
    });
  });

  describe('setError', () => {
    it('should set error and state', () => {
      const { setError } = useRecording.getState();
      const error = { code: 'TEST_ERROR', message: 'Test error', hint: 'Details' };
      setError(error);

      const state = useRecording.getState();
      expect(state.error).toEqual(error);
      expect(state.state).toBe('error');
    });

    it('should clear error and reset state to idle', () => {
      const { setError } = useRecording.getState();
      setError({ code: 'TEST_ERROR', message: 'Test error' });
      setError(null);

      const state = useRecording.getState();
      expect(state.error).toBeNull();
      expect(state.state).toBe('idle');
    });
  });

  describe('toggleAnonymise', () => {
    it('should toggle anonymise flag', () => {
      const { toggleAnonymise } = useRecording.getState();

      expect(useRecording.getState().anonymise).toBe(false);
      toggleAnonymise();
      expect(useRecording.getState().anonymise).toBe(true);
      toggleAnonymise();
      expect(useRecording.getState().anonymise).toBe(false);
    });
  });

  describe('setGlossary', () => {
    it('should update glossary', () => {
      const { setGlossary } = useRecording.getState();
      const glossary = ['Acme', 'Contoso', 'kubernetes'];

      setGlossary(glossary);
      expect(useRecording.getState().glossary).toEqual(glossary);
    });
  });

  describe('tickElapsed', () => {
    it('should increment elapsed time', () => {
      const { tickElapsed } = useRecording.getState();

      expect(useRecording.getState().elapsedSec).toBe(0);
      tickElapsed();
      expect(useRecording.getState().elapsedSec).toBe(1);
      tickElapsed();
      expect(useRecording.getState().elapsedSec).toBe(2);
    });
  });

  describe('reset', () => {
    it('should reset state to defaults', () => {
      const { setState, setLevel, setError, setGlossary, toggleAnonymise, setWavPath, reset } = useRecording.getState();

      setState('recording');
      setLevel({ mic: 0.8, system: 0.6 });
      setError({ code: 'ERROR', message: 'Error' });
      setGlossary(['test']);
      toggleAnonymise();
      setWavPath('/tmp/test.wav');

      reset();

      const state = useRecording.getState();
      expect(state.state).toBe('idle');
      expect(state.elapsedSec).toBe(0);
      expect(state.mic).toBe(0);
      expect(state.system).toBe(0);
      expect(state.error).toBeNull();
      expect(state.wavPath).toBeNull();
      // Note: reset does not clear glossary or anonymise
    });
  });

  describe('setWavPath', () => {
    it('should set wav path', () => {
      const { setWavPath } = useRecording.getState();
      const path = '/tmp/meeting-2026-05-18.wav';

      setWavPath(path);
      expect(useRecording.getState().wavPath).toBe(path);
    });

    it('should clear wav path', () => {
      const { setWavPath } = useRecording.getState();
      setWavPath('/tmp/test.wav');
      setWavPath(null);

      expect(useRecording.getState().wavPath).toBeNull();
    });
  });
});
