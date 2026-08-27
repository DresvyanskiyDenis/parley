/**
 * Integration test for the Summarise click path on the Meeting view.
 *
 * Bug we're catching (§5.4, UAT 2026-05-20 12:29 DMG): the user clicks
 * Summarise, the Python sidecar emits an `ml:error` event (or `ipc.summarize`
 * rejects), and the frontend shows NOTHING — no toast, no inline error, no
 * state change. The error is swallowed.
 *
 * This file exercises three paths through SummaryView via the real Meeting
 * component, real pipeline store, and real templates store:
 *   A. `ipc.summarize` rejects → error must surface in `data-testid="error-toast"`.
 *   B. `ipc.summarize` hangs; an `ml:error` event arrives → error must surface.
 *   C. Happy path: `ipc.summarize` resolves → pipeline reaches `done`.
 *
 * Project mocking convention: `setupTests.ts` already mocks
 * `@tauri-apps/api/core` (call) and `@tauri-apps/api/event` (listen/emit)
 * with shared `vi.fn()`s. We dispatch call responses by command name and
 * capture listen handlers from `mockListen.mock.calls`.
 */
import { describe, it, expect, beforeEach, vi } from 'vitest';
import { render, screen, waitFor, act } from '@testing-library/react';
import { userEvent } from '@testing-library/user-event';
import Meeting from '../Meeting';
import { useLibrary } from '../../state/library';
import { useTemplates } from '../../state/templates';
import { useSettings } from '../../state/settings';
import { usePipeline } from '../../state/pipeline';
import { mockCall, mockListen } from '../../setupTests';
import * as ReactRouter from '@tanstack/react-router';

vi.mock('@tanstack/react-router', () => ({
  useParams: vi.fn(),
  useNavigate: vi.fn(() => vi.fn()),
}));

const mockUseParams = vi.mocked(ReactRouter.useParams);

const MEETING_ID = 'summary-bug-2026-05-20';

const baseDetail = {
  meeting: {
    meeting_id: MEETING_ID,
    title: 'Summary Bug Repro',
    created_at: '2026-05-20T12:00:00Z',
    duration_seconds: 60,
    is_anonymised: false,
  },
  speakers: [{ id: 'SPEAKER_00', label: 'Alice' }],
  transcript_words: [
    { text: 'Hello', start: 0.0, end: 0.3, speaker: 'SPEAKER_00' },
    { text: 'world', start: 0.3, end: 0.6, speaker: 'SPEAKER_00' },
  ],
  summaries: [], // empty so Summarise (not Regenerate) is rendered
  audio_url: undefined,
};

const templateOption = {
  id: 'standard-minutes',
  name: 'Standard minutes',
  description: 'test',
  language: 'en',
  system_prompt: '...',
  model_id: null,
  backend: null,
  is_builtin: true,
};

/**
 * Dispatch call calls by command name. Per-test overrides for `summarize`
 * (and friends) get supplied via the `overrides` map.
 */
function installInvokeRouter(overrides: Record<string, (args: any) => unknown>) {
  mockCall.mockImplementation(async (cmd: string, args: any) => {
    if (cmd in overrides) {
      return overrides[cmd](args);
    }
    // Sensible defaults for commands the Meeting flow happens to fire.
    if (cmd === 'list_templates') {
      return { type: 'templates_list', templates: [templateOption] };
    }
    if (cmd === 'get_meeting') {
      // Default no-op: Library only calls this when meetingDetails[id] is
      // missing. We pre-seed the store, so this shouldn't fire — but if it
      // does, return the seeded detail.
      return { type: 'meeting_detail', ...baseDetail };
    }
    if (cmd === 'model_installed') {
      // Default for pre-flight: pretend the model is installed so existing
      // tests (A, B, C) reach ipc.summarize unchanged. Test D overrides this.
      const inner = args ?? {};
      return {
        kind: inner.kind ?? 'ollama',
        model_id: inner.model_id ?? 'qwen3.5:9b',
        installed: true,
        path: '/fake/path',
        size_bytes: 1234,
      };
    }
    if (cmd === 'ollama_pull') {
      return undefined;
    }
    return {};
  });
}

/**
 * Capture the most recent listener registered for `eventName` via mockListen.
 * The transport hands the payload straight to the callback, so the returned
 * function takes the payload itself.
 */
function getLastListener(eventName: string): ((payload: any) => void) | null {
  const calls = mockListen.mock.calls.filter((c) => c[0] === eventName);
  if (calls.length === 0) return null;
  return calls[calls.length - 1][1] as (payload: any) => void;
}

describe('Meeting › Summarise click path (§5.4 bug catcher)', () => {
  beforeEach(() => {
    mockUseParams.mockReturnValue({ id: MEETING_ID });
    // Pre-seed library so the Meeting view renders content instead of
    // "Loading…". This also prevents loadMeeting from firing an IPC call.
    useLibrary.setState({
      meetings: [],
      selectedMeetingId: null,
      searchQuery: '',
      searchHits: [],
      meetingDetails: { [MEETING_ID]: baseDetail as any },
    });
    // Seed templates so SummaryView renders the controls (hasGenerate = true
    // requires templates.length > 0).
    useTemplates.setState({
      templates: [templateOption as any],
      selectedId: 'standard-minutes',
      loading: false,
      error: null,
    });
    // Reset pipeline between tests so prior error/done states don't leak.
    usePipeline.getState().reset();
  });

  it('Test A: surfaces error when ipc.summarize rejects (MODEL_NOT_FOUND)', async () => {
    const user = userEvent.setup();
    installInvokeRouter({
      summarize: () => {
        throw new Error(
          "MODEL_NOT_FOUND: Model 'qwen3.5:9b' not found in Ollama",
        );
      },
    });

    render(<Meeting />);

    const btn = await screen.findByTestId('btn-summarise');
    await user.click(btn);

    // Assert: the error message becomes visible to the user. If this fails,
    // the swallow-the-error bug from §5.4 is real.
    await waitFor(() => {
      expect(screen.getByTestId('error-toast')).toHaveTextContent(
        /MODEL_NOT_FOUND/i,
      );
    });

    // Assert: button returned to its non-loading label, proving the pipeline
    // moved out of `summarising` (into `error`).
    await waitFor(() => {
      const after = screen.getByTestId('btn-summarise');
      expect(after).not.toBeDisabled();
      expect(after).toHaveTextContent(/^(Summarise|Regenerate)$/);
    });
  });

  it('Test B: surfaces error when an ml:error event arrives during summarise', async () => {
    const user = userEvent.setup();
    // Hang the summarize IPC — the backend will report failure via event.
    installInvokeRouter({
      summarize: () => new Promise(() => {}),
    });

    render(<Meeting />);

    const btn = await screen.findByTestId('btn-summarise');
    await user.click(btn);

    // The `ml:error` listener is registered *inside* pipeline.summarise()
    // after we click — give the async listen() a tick to resolve so
    // mockListen.mock.calls has the entry.
    let mlErrorHandler: ((payload: any) => void) | null = null;
    await waitFor(() => {
      mlErrorHandler = getLastListener('ml:error');
      expect(mlErrorHandler).not.toBeNull();
    });

    const jobId = usePipeline.getState().currentJobId;
    expect(jobId).toMatch(/^summarize-/);

    // Fire the synthetic event matching the in-flight job id.
    act(() => {
      mlErrorHandler!({
        job_id: jobId,
        error: 'MODEL_NOT_FOUND',
        details: "Model 'qwen3.5:9b' not found in Ollama",
      });
    });

    await waitFor(() => {
      expect(screen.getByTestId('error-toast')).toHaveTextContent(
        /MODEL_NOT_FOUND/i,
      );
    });
  });

  it('Test C: happy path — summarise IPC is fired and pipeline does not stick in error', async () => {
    const user = userEvent.setup();
    const summarizeCalls: any[] = [];
    installInvokeRouter({
      summarize: (args) => {
        summarizeCalls.push(args);
        return {
          type: 'summarize_complete',
          summary: '## Test summary\n\n- point one',
          prompt_used: 'p',
          model_used: 'mock',
          backend: 'ollama',
          generated_at: '2026-05-20T12:30:00Z',
        };
      },
    });

    render(<Meeting />);

    const btn = await screen.findByTestId('btn-summarise');
    await user.click(btn);

    // (Option b from the spec) — assert behaviour, not stale state.
    // Meeting.tsx triggers pipeline.reset() in a useEffect once state === 'done',
    // so the state machine briefly visits 'done' then returns to 'idle'.
    // The load-bearing assertions are: the IPC was actually fired with the
    // right shape, and the pipeline did not land in 'error'.
    await waitFor(() => {
      expect(summarizeCalls).toHaveLength(1);
    });
    expect(summarizeCalls[0]).toEqual(
      expect.objectContaining({
        meeting_id: MEETING_ID,
        template_id: 'standard-minutes',
        text: 'Hello world',
      }),
    );

    // After the round-trip, pipeline must not be stuck in error and must not
    // be stuck mid-flight.
    await waitFor(() => {
      const s = usePipeline.getState();
      expect(['idle', 'done']).toContain(s.state);
      expect(s.errorMessage).toBeNull();
    });
  });

  it('Test E: no transcript → no-transcript-card visible, Summarise disabled, click is no-op', async () => {
    // Repro of the silent-failure bug found by tests/e2e/summarise.spec.ts:
    // a meeting with no transcript_words used to render Summarise enabled,
    // and clicking it just silently no-op'd in handleSummarise (Meeting.tsx)
    // because text.trim() was empty. The fix is to gate the button visibly.
    const user = userEvent.setup();
    const summarizeCalls: any[] = [];
    installInvokeRouter({
      summarize: (args) => {
        summarizeCalls.push(args);
        return { type: 'summarize_complete', summary: '', prompt_used: '', model_used: '', backend: '', generated_at: '' };
      },
    });

    // Re-seed the library with a transcript-less meeting (overrides beforeEach).
    useLibrary.setState({
      meetings: [],
      selectedMeetingId: null,
      searchQuery: '',
      searchHits: [],
      meetingDetails: {
        [MEETING_ID]: { ...baseDetail, transcript_words: [] } as any,
      },
    });

    render(<Meeting />);

    // The dedicated card must appear so the user knows why Summarise is off.
    await waitFor(() => {
      expect(screen.getByTestId('no-transcript-card')).toBeInTheDocument();
    });

    // Button must render but be disabled — explicit visual gate, not a hidden control.
    const btn = await screen.findByTestId('btn-summarise');
    expect(btn).toBeDisabled();

    // Even a forced click must not reach the IPC layer.
    await user.click(btn);
    expect(summarizeCalls).toHaveLength(0);
    expect(usePipeline.getState().state).toBe('idle');
  });

  it('Test D: pre-flight reports model missing → shows pull card, skips ipc.summarize', async () => {
    const user = userEvent.setup();
    // The pull-model path only exists for backends that own their weights.
    // The shipped default (openai_compat) talks to a server and has nothing
    // to pull, so this test has to opt into Ollama explicitly.
    useSettings.setState({
      settings: { ...useSettings.getState().settings, llm_backend: 'ollama' },
    });
    const summarizeCalls: any[] = [];
    installInvokeRouter({
      model_installed: (args) => {
        const inner = args ?? {};
        return {
          kind: inner.kind,
          model_id: inner.model_id,
          installed: false,
          path: null,
          size_bytes: null,
        };
      },
      summarize: (args) => {
        summarizeCalls.push(args);
        return { type: 'summarize_complete', summary: '', prompt_used: '', model_used: '', backend: '', generated_at: '' };
      },
    });

    render(<Meeting />);

    const btn = await screen.findByTestId('btn-summarise');
    await user.click(btn);

    // The pre-flight pull-model card must appear, and ipc.summarize must
    // NEVER be fired (we caught the missing-model case before).
    await waitFor(() => {
      expect(screen.getByTestId('model-missing-card')).toBeInTheDocument();
    });
    expect(screen.getByTestId('btn-pull-model')).toBeInTheDocument();
    expect(summarizeCalls).toHaveLength(0);

    // The pipeline must NOT have entered the error state — pre-flight is a
    // UX guard, not a failure.
    const s = usePipeline.getState();
    expect(s.state).toBe('idle');
    expect(s.errorMessage).toBeNull();
  });

  it('Test F: mlx_lm template + model missing → manual-install card, no pull button, kind llm_mlx_lm', async () => {
    const user = userEvent.setup();
    const modelInstalledCalls: any[] = [];
    const summarizeCalls: any[] = [];
    installInvokeRouter({
      model_installed: (args) => {
        const inner = args ?? {};
        modelInstalledCalls.push(inner);
        return {
          kind: inner.kind,
          model_id: inner.model_id,
          installed: false,
          path: null,
          size_bytes: null,
        };
      },
      summarize: (args) => {
        summarizeCalls.push(args);
        return { type: 'summarize_complete', summary: '', prompt_used: '', model_used: '', backend: '', generated_at: '' };
      },
    });

    // An mlx_lm-pinned template with its own HF-hub model id. The backend
    // override drives the pre-flight kind regardless of the global setting.
    // is_builtin:false keeps Meeting's mount effect from refetching templates
    // (which would clobber this override with the default null-backend one).
    const mlxTemplate = {
      ...templateOption,
      backend: 'mlx_lm',
      model_id: 'mlx-community/Qwen3.5-9B-Instruct-4bit',
      is_builtin: false,
    };
    useTemplates.setState({
      templates: [mlxTemplate as any],
      selectedId: 'standard-minutes',
      loading: false,
      error: null,
    });

    render(<Meeting />);

    const btn = await screen.findByTestId('btn-summarise');
    await user.click(btn);

    // The missing-model card appears, but with manual-install guidance instead
    // of a Pull button (mlx_lm models aren't Ollama-pullable).
    await waitFor(() => {
      expect(screen.getByTestId('model-missing-card')).toBeInTheDocument();
    });
    expect(screen.getByTestId('mlx-install-hint')).toBeInTheDocument();
    expect(screen.queryByTestId('btn-pull-model')).not.toBeInTheDocument();
    expect(summarizeCalls).toHaveLength(0);

    // Pre-flight queried the sidecar with the mlx_lm kind + the template model.
    expect(modelInstalledCalls).toEqual([
      expect.objectContaining({
        kind: 'llm_mlx_lm',
        model_id: 'mlx-community/Qwen3.5-9B-Instruct-4bit',
      }),
    ]);

    const s = usePipeline.getState();
    expect(s.state).toBe('idle');
    expect(s.errorMessage).toBeNull();
  });
});
