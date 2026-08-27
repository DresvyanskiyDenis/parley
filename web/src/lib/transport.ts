/**
 * WebSocket transport — the browser's replacement for Tauri's IPC.
 *
 * Three primitives cover everything the Tauri shell provided:
 *
 *   call(type, args)   ← `invoke('ipc_type', { args })`
 *   on(event, cb)      ← `listen(event, cb)`
 *   emit(event, data)  ← `emit(event, data)`, relayed by the server to every
 *                         open tab so the recording popup and the main window
 *                         stay in sync the way two WebviewWindows used to.
 *
 * The wire format is the sidecar's own protocol: what goes out is an
 * `IncomingMessage` from `stenopad/models/messages.py`, what comes back is
 * an `OutgoingMessage`. Requests are correlated by `job_id`.
 */

import type { MlErrorEvent, MlProgressEvent, MlTokenEvent } from '../types/ipc-events';

export type Unlisten = () => void;

const TOKEN_STORAGE_KEY = 'stenopad.session-token';

/** Responses that report progress and are followed by a terminal message. */
const STREAMING_TYPES = new Set([
  'progress',
  'token_stream',
  'ollama_pull_progress',
  'prefetch_model_progress',
  'transcribe_stream_partial',
]);

/**
 * Streaming responses that consumers subscribe to as named events. The names
 * are the ones the Tauri shell emitted, so the React listeners are unchanged:
 * `progress`/`token_stream` are normalised onto `ml:progress`/`ml:token`,
 * while the two download channels share the singular `ml-progress` and carry
 * the raw message so OllamaModelPicker can switch on `type` itself.
 * `transcribe_stream_partial` has no listener; it is streaming only so that it
 * does not settle the pending call.
 */
const STREAM_EVENT_NAMES: Record<string, string> = {
  progress: 'ml:progress',
  token_stream: 'ml:token',
  ollama_pull_progress: 'ml-progress',
  prefetch_model_progress: 'ml-progress',
};

/**
 * Python's ErrorEvent (error_code + message + details dict) flattened into the
 * MlErrorEvent shape the UI listens for: `error` is the short machine code,
 * `details` the human message, falling back to the serialised details dict.
 */
function toErrorEvent(message: Record<string, unknown>): MlErrorEvent {
  const humanMessage = (message.message as string) ?? '';
  let details = humanMessage;
  if (!details) {
    const extra = message.details;
    if (typeof extra === 'string') {
      details = extra;
    } else if (extra && typeof extra === 'object') {
      const serialised = JSON.stringify(extra);
      details = serialised === '{}' || serialised === '[]' ? '' : serialised;
    }
  }
  return {
    job_id: message.job_id as string | undefined,
    error: (message.error_code as string) ?? 'Unknown error',
    details,
  };
}

/** `CODE: human message` — the string the Tauri commands rejected with. */
function buildErrorMessage(event: MlErrorEvent): string {
  return event.details ? `${event.error}: ${event.details}` : event.error;
}

interface Pending {
  resolve: (value: unknown) => void;
  reject: (reason: Error) => void;
}

/**
 * The launcher opens `/?t=<token>`. Stash it so a reload — or the recording
 * popup, which is opened without the query string — can still authenticate.
 */
function readToken(): string {
  if (typeof window === 'undefined') return '';
  const fromUrl = new URLSearchParams(window.location.search).get('t');
  if (fromUrl) {
    try {
      window.sessionStorage.setItem(TOKEN_STORAGE_KEY, fromUrl);
    } catch {
      // Private-mode storage refusal is survivable: the token stays in memory.
    }
    return fromUrl;
  }
  try {
    return window.sessionStorage.getItem(TOKEN_STORAGE_KEY) ?? '';
  } catch {
    return '';
  }
}

class Transport {
  private socket: WebSocket | null = null;
  private readonly pending = new Map<string, Pending>();
  private readonly listeners = new Map<string, Set<(payload: never) => void>>();
  /** Buffers calls made before the socket finishes opening. */
  private readonly outbox: string[] = [];
  private reconnectDelayMs = 250;
  private counter = 0;

  private nextJobId(): string {
    this.counter += 1;
    return `${Date.now().toString(36)}-${this.counter.toString(36)}`;
  }

  connect(): void {
    if (typeof window === 'undefined') return;
    if (this.socket && this.socket.readyState <= WebSocket.OPEN) return;

    const socket = new WebSocket(
      `ws://${window.location.host}/ws?t=${encodeURIComponent(readToken())}`,
    );
    this.socket = socket;

    socket.onopen = () => {
      this.reconnectDelayMs = 250;
      while (this.outbox.length > 0) socket.send(this.outbox.shift() as string);
      this.dispatchEvent('transport:open', {});
    };

    socket.onmessage = (event) => {
      let message: Record<string, unknown>;
      try {
        message = JSON.parse(event.data as string);
      } catch {
        return;
      }
      this.route(message);
    };

    socket.onclose = () => {
      this.socket = null;
      this.dispatchEvent('transport:closed', {});
      // The server is on this machine; a close almost always means it was
      // restarted, so keep trying rather than stranding the UI.
      window.setTimeout(() => this.connect(), this.reconnectDelayMs);
      this.reconnectDelayMs = Math.min(this.reconnectDelayMs * 2, 5000);
    };
  }

  private route(message: Record<string, unknown>): void {
    const type = message.type as string | undefined;
    if (!type) return;
    const jobId = message.job_id as string | undefined;

    if (type === 'audio_event') {
      this.dispatchEvent(`audio:${message.event as string}`, message.data ?? {});
      return;
    }
    if (type === 'app_event') {
      this.dispatchEvent(message.event as string, message.payload ?? {});
      return;
    }
    if (type === 'web_ack') {
      this.settle(jobId, message.result);
      return;
    }
    if (STREAMING_TYPES.has(type)) {
      const name = STREAM_EVENT_NAMES[type];
      if (!name) return;
      if (type === 'progress') {
        // Drop malformed progress the way the Rust extractor did, rather than
        // handing the progress bar a NaN.
        if (typeof message.percent !== 'number') return;
        this.dispatchEvent(name, {
          job_id: jobId,
          percent: message.percent,
          message: (message.message as string) ?? '',
        } satisfies MlProgressEvent);
      } else if (type === 'token_stream') {
        if (typeof message.token !== 'string') return;
        this.dispatchEvent(name, { job_id: jobId, token: message.token } satisfies MlTokenEvent);
      } else {
        this.dispatchEvent(name, message);
      }
      return;
    }
    if (type === 'error') {
      // The Tauri shell did both: broadcast the error so the global banner
      // sees it, *and* reject the caller's promise. Views rely on both halves.
      const event = toErrorEvent(message);
      this.dispatchEvent('ml:error', event);
      if (jobId && this.pending.has(jobId)) {
        this.pending.get(jobId)?.reject(new Error(buildErrorMessage(event)));
        this.pending.delete(jobId);
      }
      return;
    }
    this.settle(jobId, message);
  }

  private settle(jobId: string | undefined, value: unknown): void {
    if (!jobId) return;
    const pending = this.pending.get(jobId);
    if (!pending) return;
    this.pending.delete(jobId);
    pending.resolve(value);
  }

  /**
   * Fire an event locally, without a server round trip. The browser recorder
   * produces level and state events itself; routing them through the socket
   * would cost a round trip per frame for information that never leaves the
   * tab that made it.
   */
  deliver(name: string, payload: unknown): void {
    this.dispatchEvent(name, payload);
  }

  private dispatchEvent(name: string, payload: unknown): void {
    const subscribers = this.listeners.get(name);
    if (!subscribers) return;
    for (const subscriber of subscribers) {
      (subscriber as (value: unknown) => void)(payload);
    }
  }

  private send(payload: Record<string, unknown>): void {
    const line = JSON.stringify(payload);
    if (this.socket && this.socket.readyState === WebSocket.OPEN) {
      this.socket.send(line);
    } else {
      this.outbox.push(line);
      this.connect();
    }
  }

  /** Issue a request and resolve with its terminal response. */
  call<T>(type: string, args: Record<string, unknown> = {}): Promise<T> {
    const jobId = (args.job_id as string | undefined) ?? this.nextJobId();
    return new Promise<T>((resolve, reject) => {
      this.pending.set(jobId, { resolve: resolve as (value: unknown) => void, reject });
      this.send({ ...args, type, job_id: jobId });
    });
  }

  on<T>(event: string, callback: (payload: T) => void): Unlisten {
    let subscribers = this.listeners.get(event);
    if (!subscribers) {
      subscribers = new Set();
      this.listeners.set(event, subscribers);
    }
    subscribers.add(callback as (payload: never) => void);
    return () => {
      subscribers?.delete(callback as (payload: never) => void);
    };
  }

  /** Broadcast to every open tab, including this one (Tauri `emit` semantics). */
  emit(event: string, payload: unknown = {}): void {
    this.send({ type: 'broadcast', event, payload });
  }
}

export const transport = new Transport();

export const call = <T>(type: string, args?: Record<string, unknown>): Promise<T> =>
  transport.call<T>(type, args);

/** Mirrors Tauri's `listen`: async, resolving to an unlisten function. */
export const listen = <T>(event: string, callback: (payload: T) => void): Promise<Unlisten> =>
  Promise.resolve(transport.on<T>(event, callback));

export const emit = (event: string, payload?: unknown): Promise<void> => {
  transport.emit(event, payload);
  return Promise.resolve();
};

/** Absolute URL for a recording, replacing Tauri's `convertFileSrc`. */
/** The current session token, for URLs built outside this module. */
export const sessionToken = (): string => readToken();

export function mediaUrl(absolutePath: string): string {
  const params = new URLSearchParams({ path: absolutePath, t: readToken() });
  return `/media?${params.toString()}`;
}
