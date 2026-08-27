import { describe, it, expect, vi, beforeEach } from 'vitest';
import { ipc } from '../ipc';
import { call } from '../transport';

vi.mock('../transport');

const mockCall = vi.mocked(call);

describe('ipc', () => {
  beforeEach(() => {
    mockCall.mockReset();
  });

  describe('ping', () => {
    it('should call ipc_ping command', async () => {
      mockCall.mockResolvedValue({ type: 'pong' });
      const result = await ipc.ping();
      expect(mockCall).toHaveBeenCalledWith('ping');
      expect(result.type).toBe('pong');
    });
  });

  describe('transcribe', () => {
    it('should call ipc_transcribe with correct args', async () => {
      const args = {
        audio_path: '/path/to/audio.wav',
        meeting_id: 'meeting-123',
        language: 'en',
      };
      mockCall.mockResolvedValue({ type: 'transcribe_complete', words: [] });

      await ipc.transcribe(args);

      expect(mockCall).toHaveBeenCalledWith('transcribe', args);
    });

    it('should propagate errors', async () => {
      mockCall.mockRejectedValue(new Error('Transcription failed'));

      await expect(ipc.transcribe({
        audio_path: '/path/to/audio.wav',
        meeting_id: 'meeting-123',
      })).rejects.toThrow('Transcription failed');
    });
  });

  describe('diarize', () => {
    it('should call ipc_diarize with correct args', async () => {
      const args = {
        audio_path: '/path/to/audio.wav',
        meeting_id: 'meeting-123',
      };
      mockCall.mockResolvedValue({ type: 'diarize_complete', segments: [] });

      await ipc.diarize(args);

      expect(mockCall).toHaveBeenCalledWith('diarize', args);
    });
  });

  describe('align', () => {
    it('should call ipc_align with words and segments', async () => {
      const args = {
        words: [{ text: 'Hello', start: 0, end: 1, speaker: 'A' }],
        segments: [{ start: 0, end: 1, speaker_id: 'A' }],
      };
      mockCall.mockResolvedValue({ type: 'align_complete', words: [] });

      await ipc.align(args);

      expect(mockCall).toHaveBeenCalledWith('align', args);
    });
  });

  describe('summarize', () => {
    it('should call ipc_summarize with correct args', async () => {
      const args = {
        meeting_id: 'meeting-123',
        template_id: 'default',
        text: 'Meeting transcript here',
      };
      mockCall.mockResolvedValue({
        type: 'summarize_complete',
        summary: 'Summary here',
        prompt_used: '',
        model_used: 'test-model',
        backend: 'ollama',
        generated_at: '2026-05-18T00:00:00Z',
      });

      await ipc.summarize(args);

      expect(mockCall).toHaveBeenCalledWith('summarize', args);
    });
  });

  describe('anonymize', () => {
    it('should call ipc_anonymize with text', async () => {
      const args = { text: 'John met Jane at the office' };
      mockCall.mockResolvedValue({
        type: 'anonymize_complete',
        text: 'PERSON_1 met PERSON_2 at the office',
        mapping: {},
      });

      await ipc.anonymize(args);

      expect(mockCall).toHaveBeenCalledWith('anonymize', args);
    });
  });

  describe('listTemplates', () => {
    it('should call ipc_list_templates', async () => {
      mockCall.mockResolvedValue({ type: 'templates_list', templates: [] });

      await ipc.listTemplates();

      expect(mockCall).toHaveBeenCalledWith('list_templates', { job_id: undefined });
    });
  });

  describe('getTemplate', () => {
    it('should call ipc_get_template with template_id', async () => {
      const args = { template_id: 'default' };
      mockCall.mockResolvedValue({
        type: 'template_detail',
        template: { id: 'default', name: 'Default', description: '', language: 'en', system_prompt: '', model_id: null, backend: null, is_builtin: true },
      });

      await ipc.getTemplate(args);

      expect(mockCall).toHaveBeenCalledWith('get_template', args);
    });
  });

  describe('saveTemplate', () => {
    it('should call ipc_save_template', async () => {
      const args = {
        template: {
          id: 'custom-1',
          name: 'Custom',
          description: '',
          language: 'en' as const,
          system_prompt: 'test',
          model_id: null,
          backend: null,
          is_builtin: false,
        },
      };
      mockCall.mockResolvedValue({ type: 'template_saved', template_id: 'custom-1' });

      await ipc.saveTemplate(args);

      expect(mockCall).toHaveBeenCalledWith('save_template', args);
    });
  });

  describe('deleteTemplate', () => {
    it('should call ipc_delete_template', async () => {
      const args = { template_id: 'custom-1' };
      mockCall.mockResolvedValue({ type: 'template_deleted', template_id: 'custom-1' });

      await ipc.deleteTemplate(args);

      expect(mockCall).toHaveBeenCalledWith('delete_template', args);
    });
  });

  describe('resetTemplates', () => {
    it('should call ipc_reset_templates', async () => {
      mockCall.mockResolvedValue({ type: 'templates_reset', count: 5 });

      await ipc.resetTemplates();

      expect(mockCall).toHaveBeenCalledWith('reset_templates', { job_id: undefined });
    });
  });

  describe('listModels', () => {
    it('should call ipc_list_models', async () => {
      mockCall.mockResolvedValue({ type: 'models_list', models: [] });

      await ipc.listModels();

      expect(mockCall).toHaveBeenCalledWith('list_models', { job_id: undefined });
    });
  });

  describe('cancel', () => {
    it('should call ipc_cancel with job_id', async () => {
      const args = { job_id: 'job-123' };
      mockCall.mockResolvedValue({ type: 'cancel_ack', job_id: 'job-123', cancelled: true });

      await ipc.cancel(args);

      expect(mockCall).toHaveBeenCalledWith('cancel', args);
    });
  });

  describe('listMeetings', () => {
    it('should call ipc_list_meetings', async () => {
      mockCall.mockResolvedValue({ type: 'meetings_list', meetings: [], total: 0 });

      await ipc.listMeetings();

      expect(mockCall).toHaveBeenCalledWith('list_meetings', {});
    });

    it('should accept pagination args', async () => {
      const args = { limit: 10, offset: 20 };
      mockCall.mockResolvedValue({ type: 'meetings_list', meetings: [], total: 0 });

      await ipc.listMeetings(args);

      expect(mockCall).toHaveBeenCalledWith('list_meetings', args);
    });
  });

  describe('getMeeting', () => {
    it('should call ipc_get_meeting with meeting_id', async () => {
      const args = { meeting_id: 'meeting-123' };
      mockCall.mockResolvedValue({
        type: 'meeting_detail',
        meeting: { meeting_id: 'meeting-123', title: 'Test', created_at: '', duration_seconds: 0, is_anonymised: false },
        summaries: [],
      });

      await ipc.getMeeting(args);

      expect(mockCall).toHaveBeenCalledWith('get_meeting', args);
    });
  });

  describe('search', () => {
    it('should call ipc_search with query', async () => {
      const args = { query: 'test query' };
      mockCall.mockResolvedValue({ type: 'search_results', query: 'test query', hits: [] });

      await ipc.search(args);

      expect(mockCall).toHaveBeenCalledWith('search', args);
    });
  });

  describe('export', () => {
    it('should call ipc_export with meeting_id and format', async () => {
      const args = { meeting_id: 'meeting-123', format: 'txt' as const };
      mockCall.mockResolvedValue({ type: 'export_complete', path: '/path/to/export.txt' });

      await ipc.export(args);

      expect(mockCall).toHaveBeenCalledWith('export', args);
    });
  });

  describe('auditQuery', () => {
    it('should call ipc_audit_query with filters', async () => {
      const args = {
        limit: 50,
        offset: 0,
        event_types: ['transcribe', 'summarize'],
      };
      mockCall.mockResolvedValue({ type: 'audit_list', entries: [], total: 0 });

      await ipc.auditQuery(args);

      expect(mockCall).toHaveBeenCalledWith('audit_query', args);
    });
  });

  describe('recording commands', () => {
    it('should call recording_start', async () => {
      mockCall.mockResolvedValue(undefined);

      await ipc.startRecording({ meeting_id: 'meeting-123' });

      expect(mockCall).toHaveBeenCalledWith('recording_start', { meeting_id: 'meeting-123' });
    });

    it('should call recording_pause', async () => {
      mockCall.mockResolvedValue(undefined);

      await ipc.pauseRecording();

      expect(mockCall).toHaveBeenCalledWith('recording_pause');
    });

    it('should call recording_resume', async () => {
      mockCall.mockResolvedValue(undefined);

      await ipc.resumeRecording();

      expect(mockCall).toHaveBeenCalledWith('recording_resume');
    });

    it('should call recording_stop', async () => {
      mockCall.mockResolvedValue(undefined);

      await ipc.stopRecording();

      expect(mockCall).toHaveBeenCalledWith('recording_stop');
    });
  });
});
