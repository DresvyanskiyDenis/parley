import '@testing-library/jest-dom';
import { vi, beforeEach } from 'vitest';

// Mock localStorage for Zustand persist middleware
// Always ensure a complete localStorage implementation
const createLocalStorageMock = () => {
  let store: Record<string, string> = {};
  return {
    getItem: (key: string) => store[key] || null,
    setItem: (key: string, value: string) => {
      store[key] = value;
    },
    removeItem: (key: string) => {
      delete store[key];
    },
    clear: () => {
      store = {};
    },
    get length() {
      return Object.keys(store).length;
    },
    key: (index: number) => {
      const keys = Object.keys(store);
      return keys[index] || null;
    },
  };
};

if (typeof window !== 'undefined') {
  Object.defineProperty(window, 'localStorage', {
    value: createLocalStorageMock(),
    writable: true,
    configurable: true,
  });
}

// Mock the WebSocket transport. Every IPC call, event subscription and
// broadcast in the app goes through this one module, so mocking it here is
// the browser equivalent of the old `@tauri-apps/api` mocks.
const mockCall = vi.fn();
const mockListen = vi.fn();
const mockEmit = vi.fn();

beforeEach(() => {
  mockCall.mockReset();
  mockListen.mockReset();
  mockEmit.mockReset();

  mockListen.mockImplementation((_eventName: string, _handler: unknown) =>
    // Resolve with an unlisten function, the way the real transport does.
    Promise.resolve(() => {}),
  );
  mockCall.mockResolvedValue({});
  mockEmit.mockResolvedValue(undefined);

  if (typeof window !== 'undefined' && window.localStorage) {
    window.localStorage.clear();
  }
});

vi.mock('./lib/transport', () => ({
  call: mockCall,
  listen: mockListen,
  emit: mockEmit,
  sessionToken: () => 'test-token',
  mediaUrl: (absolutePath: string) =>
    `/media?path=${encodeURIComponent(absolutePath)}&t=test-token`,
  transport: {
    call: mockCall,
    on: (event: string, cb: unknown) => mockListen(event, cb),
    emit: mockEmit,
    connect: () => {},
  },
}));

export { mockCall, mockListen, mockEmit };
