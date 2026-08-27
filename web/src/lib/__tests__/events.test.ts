import { describe, it, expect, vi, beforeEach } from 'vitest';
import {
  onAudioLevel,
  onAudioState,
  onAudioComplete,
  onAudioError,
  onMlProgress,
  onMlToken,
  onMlError,
} from '../events';
import { listen } from '../transport';

vi.mock('../transport');

const mockListen = vi.mocked(listen);

describe('events', () => {
  beforeEach(() => {
    mockListen.mockReset();
  });

  describe('onAudioLevel', () => {
    it('should register listener for audio:level event', async () => {
      const unlistenFn = vi.fn();
      mockListen.mockResolvedValue(unlistenFn);

      const callback = vi.fn();
      const unlisten = await onAudioLevel(callback);

      expect(mockListen).toHaveBeenCalledWith('audio:level', expect.any(Function));
      expect(unlisten).toBe(unlistenFn);
    });

    it('should call callback with payload', async () => {
      mockListen.mockImplementation((_eventName: string, handler: (p: any) => void) => {
        // Simulate event emission
        handler({ mic: 0.5, system: 0.3 });
        return Promise.resolve(() => {});
      });

      const callback = vi.fn();
      await onAudioLevel(callback);

      expect(callback).toHaveBeenCalledWith({ mic: 0.5, system: 0.3 });
    });
  });

  describe('onAudioState', () => {
    it('should register listener for audio:state event', async () => {
      const unlistenFn = vi.fn();
      mockListen.mockResolvedValue(unlistenFn);

      const callback = vi.fn();
      await onAudioState(callback);

      expect(mockListen).toHaveBeenCalledWith('audio:state', expect.any(Function));
    });

    it('should call callback with state payload', async () => {
      mockListen.mockImplementation((_eventName: string, handler: (p: any) => void) => {
        handler({ state: 'recording' });
        return Promise.resolve(() => {});
      });

      const callback = vi.fn();
      await onAudioState(callback);

      expect(callback).toHaveBeenCalledWith({ state: 'recording' });
    });
  });

  describe('onAudioComplete', () => {
    it('should register listener for audio:complete event', async () => {
      const unlistenFn = vi.fn();
      mockListen.mockResolvedValue(unlistenFn);

      const callback = vi.fn();
      await onAudioComplete(callback);

      expect(mockListen).toHaveBeenCalledWith('audio:complete', expect.any(Function));
    });
  });

  describe('onAudioError', () => {
    it('should register listener for audio:error event', async () => {
      const unlistenFn = vi.fn();
      mockListen.mockResolvedValue(unlistenFn);

      const callback = vi.fn();
      await onAudioError(callback);

      expect(mockListen).toHaveBeenCalledWith('audio:error', expect.any(Function));
    });
  });

  describe('onMlProgress', () => {
    it('should register listener for ml:progress event', async () => {
      const unlistenFn = vi.fn();
      mockListen.mockResolvedValue(unlistenFn);

      const callback = vi.fn();
      await onMlProgress(callback);

      expect(mockListen).toHaveBeenCalledWith('ml:progress', expect.any(Function));
    });
  });

  describe('onMlToken', () => {
    it('should register listener for ml:token event', async () => {
      const unlistenFn = vi.fn();
      mockListen.mockResolvedValue(unlistenFn);

      const callback = vi.fn();
      await onMlToken(callback);

      expect(mockListen).toHaveBeenCalledWith('ml:token', expect.any(Function));
    });
  });

  describe('onMlError', () => {
    it('should register listener for ml:error event', async () => {
      const unlistenFn = vi.fn();
      mockListen.mockResolvedValue(unlistenFn);

      const callback = vi.fn();
      await onMlError(callback);

      expect(mockListen).toHaveBeenCalledWith('ml:error', expect.any(Function));
    });
  });

  describe('unlisten cleanup', () => {
    it('should return unlisten function from listen', async () => {
      const unlistenFn = vi.fn();
      mockListen.mockResolvedValue(unlistenFn);

      const callback = vi.fn();
      const unlisten = await onAudioLevel(callback);

      expect(typeof unlisten).toBe('function');
      unlisten();
      expect(unlistenFn).toHaveBeenCalled();
    });
  });
});
