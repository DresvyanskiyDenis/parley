/**
 * Zero-install capture: record in the browser, upload the result.
 *
 * This is the fallback for when the native helper is unavailable. It is
 * genuinely weaker and the UI says so: `getUserMedia` gives us the microphone,
 * and `getDisplayMedia` can give us a tab's or screen's audio only if the user
 * picks one *and* ticks "Share audio". macOS will not hand a browser the audio
 * of another application the way the Swift process tap does.
 *
 * What it does guarantee is that the recording survives a crashed tab: chunks
 * are POSTed as MediaRecorder produces them, so the server always holds the
 * audio up to the last few seconds.
 */

import { sessionToken, transport } from './transport';

/** Long enough to keep request overhead low, short enough to lose little. */
const TIMESLICE_MS = 3000;
const LEVEL_INTERVAL_MS = 100;
const MIME_TYPE = 'audio/webm;codecs=opus';

interface StartResult {
  session_id: string;
  meeting_id: string;
}

async function post<T>(path: string, body?: BodyInit, contentType?: string): Promise<T> {
  const headers: Record<string, string> = { 'x-stenopad-token': sessionToken() };
  if (contentType) headers['content-type'] = contentType;
  const response = await fetch(path, { method: 'POST', headers, body });
  if (!response.ok) {
    const detail = await response.text().catch(() => '');
    throw new Error(detail || `${path} failed with ${response.status}`);
  }
  return (await response.json()) as T;
}

/** Peak-normalised RMS in 0..1, the same scale the Swift helper reports. */
function levelOf(analyser: AnalyserNode, buffer: Float32Array<ArrayBuffer>): number {
  analyser.getFloatTimeDomainData(buffer);
  let sum = 0;
  for (let i = 0; i < buffer.length; i += 1) sum += buffer[i] * buffer[i];
  return Math.min(1, Math.sqrt(sum / buffer.length) * 3);
}

class BrowserRecorder {
  private recorder: MediaRecorder | null = null;
  private streams: MediaStream[] = [];
  private context: AudioContext | null = null;
  private levelTimer: ReturnType<typeof setInterval> | null = null;
  private sessionId: string | null = null;
  /** Chunk POSTs are chained so they reach the server in recording order. */
  private uploadChain: Promise<unknown> = Promise.resolve();

  get active(): boolean {
    return this.recorder !== null;
  }

  async start(meetingId?: string, inputDeviceId?: string): Promise<string> {
    if (this.recorder) throw new Error('A browser recording is already running.');

    const mic = await navigator.mediaDevices.getUserMedia({
      audio: {
        // Meeting audio, not a phone call: the browser's cleanup would chew
        // through exactly the detail the transcriber needs.
        echoCancellation: false,
        noiseSuppression: false,
        autoGainControl: false,
        ...(inputDeviceId && inputDeviceId !== 'default'
          ? { deviceId: { exact: inputDeviceId } }
          : {}),
      },
      video: false,
    });
    this.streams.push(mic);

    // Optional and best-effort: the user may cancel the picker, or share a
    // surface with no audio at all. Neither is fatal — we still get the mic.
    let system: MediaStream | null = null;
    try {
      system = await navigator.mediaDevices.getDisplayMedia({ video: true, audio: true });
      if (system.getAudioTracks().length === 0) {
        system.getTracks().forEach((track) => track.stop());
        system = null;
      } else {
        // The video track exists only because getDisplayMedia demands it.
        system.getVideoTracks().forEach((track) => track.stop());
        this.streams.push(system);
      }
    } catch {
      system = null;
    }

    const context = new AudioContext();
    this.context = context;
    const destination = context.createMediaStreamDestination();

    const micAnalyser = context.createAnalyser();
    context.createMediaStreamSource(mic).connect(micAnalyser);
    micAnalyser.connect(destination);

    let systemAnalyser: AnalyserNode | null = null;
    if (system) {
      systemAnalyser = context.createAnalyser();
      context.createMediaStreamSource(system).connect(systemAnalyser);
      systemAnalyser.connect(destination);
    }

    const started = await post<StartResult>(
      '/api/upload/start',
      JSON.stringify({ meeting_id: meetingId }),
      'application/json',
    );
    this.sessionId = started.session_id;

    const recorder = new MediaRecorder(destination.stream, {
      mimeType: MediaRecorder.isTypeSupported(MIME_TYPE) ? MIME_TYPE : undefined,
    });
    recorder.ondataavailable = (event) => {
      if (event.data.size === 0 || !this.sessionId) return;
      const sessionId = this.sessionId;
      this.uploadChain = this.uploadChain
        .then(() =>
          post(
            `/api/upload/chunk?session=${encodeURIComponent(sessionId)}`,
            event.data,
            'application/octet-stream',
          ),
        )
        .catch((error) => {
          transport.deliver('audio:error', {
            code: 'UPLOAD_FAILED',
            message: error instanceof Error ? error.message : String(error),
            hint: 'The recording so far is still on disk.',
          });
        });
    };
    recorder.start(TIMESLICE_MS);
    this.recorder = recorder;

    this.startLevelMetering(micAnalyser, systemAnalyser);
    transport.deliver('audio:state', { state: 'recording' });
    return started.meeting_id;
  }

  pause(): void {
    this.recorder?.pause();
    transport.deliver('audio:state', { state: 'paused' });
    transport.deliver('audio:level', { mic: 0, system: 0 });
  }

  resume(): void {
    this.recorder?.resume();
    transport.deliver('audio:state', { state: 'recording' });
  }

  async stop(): Promise<void> {
    const recorder = this.recorder;
    const sessionId = this.sessionId;
    if (!recorder || !sessionId) return;

    await new Promise<void>((resolve) => {
      recorder.addEventListener('stop', () => resolve(), { once: true });
      recorder.stop();
    });
    this.teardown();
    // Wait for the last chunk's POST before asking the server to finalise,
    // otherwise ffmpeg would transcode a truncated file.
    await this.uploadChain;
    await post(`/api/upload/finish?session=${encodeURIComponent(sessionId)}`);
  }

  /** Give up on the recording without finalising it. */
  async abort(): Promise<void> {
    const sessionId = this.sessionId;
    this.recorder?.stop();
    this.teardown();
    if (sessionId) {
      await post(`/api/upload/abort?session=${encodeURIComponent(sessionId)}`).catch(() => {});
    }
  }

  private startLevelMetering(mic: AnalyserNode, system: AnalyserNode | null): void {
    const micBuffer = new Float32Array(new ArrayBuffer(mic.fftSize * 4));
    const systemBuffer = system ? new Float32Array(new ArrayBuffer(system.fftSize * 4)) : null;
    this.levelTimer = setInterval(() => {
      transport.deliver('audio:level', {
        mic: levelOf(mic, micBuffer),
        system: system && systemBuffer ? levelOf(system, systemBuffer) : 0,
      });
    }, LEVEL_INTERVAL_MS);
  }

  private teardown(): void {
    if (this.levelTimer !== null) {
      clearInterval(this.levelTimer);
      this.levelTimer = null;
    }
    this.streams.forEach((stream) => stream.getTracks().forEach((track) => track.stop()));
    this.streams = [];
    this.context?.close().catch(() => {});
    this.context = null;
    this.recorder = null;
    this.sessionId = null;
  }
}

export const browserRecorder = new BrowserRecorder();
