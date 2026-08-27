import { useState } from 'react';
import { SpeakerLabel } from './SpeakerLabel';
import type { Word, Speaker } from '../types/meeting';

interface TranscriptViewProps {
  words: Word[];
  speakers: Speaker[];
  onWordEdit: (wordIndex: number, newText: string) => void;
  onJumpAudio: (seconds: number) => void;
  onSpeakerLabelChange: (speakerId: string, label: string) => void;
}

interface Bubble {
  speaker: string;
  words: Array<{ word: Word; index: number }>;
  startTime: number;
}

export function TranscriptView({
  words,
  speakers,
  onWordEdit,
  onJumpAudio,
  onSpeakerLabelChange,
}: TranscriptViewProps) {
  const [editingWordIndex, setEditingWordIndex] = useState<number | null>(null);
  const [editValue, setEditValue] = useState('');
  const [copied, setCopied] = useState(false);

  const handleCopyAll = () => {
    // Speaker-prefixed for readability when there are multiple speakers;
    // collapses to plain text when there's only one speaker so single-mic
    // recordings don't get cluttered with "SPEAKER_00:" lines.
    const useSpeakerPrefix = new Set(words.map((w) => w.speaker || '')).size > 1;
    let out = '';
    let currentSpeaker: string | null = null;
    for (const w of words) {
      const sp = w.speaker || 'UNKNOWN';
      if (useSpeakerPrefix && sp !== currentSpeaker) {
        if (out) out += '\n\n';
        out += `${getSpeakerLabel(sp)}: ${w.text}`;
        currentSpeaker = sp;
      } else if (!useSpeakerPrefix && !out) {
        out = w.text;
      } else {
        out += ` ${w.text}`;
      }
    }
    navigator.clipboard.writeText(out).then(
      () => {
        setCopied(true);
        setTimeout(() => setCopied(false), 1500);
      },
      () => {
        // Clipboard failure is rare; fall back silently to avoid a noisy toast.
      },
    );
  };

  const getSpeakerLabel = (speakerId: string): string => {
    const speaker = speakers.find((s) => s.id === speakerId);
    return speaker?.label || speakerId;
  };

  const groupIntoBubbles = (): Bubble[] => {
    const bubbles: Bubble[] = [];
    let currentBubble: Bubble | null = null;

    words.forEach((word, index) => {
      const speaker = word.speaker || 'UNKNOWN';

      if (!currentBubble || currentBubble.speaker !== speaker) {
        if (currentBubble) {
          bubbles.push(currentBubble);
        }
        currentBubble = {
          speaker,
          words: [{ word, index }],
          startTime: word.start,
        };
      } else {
        currentBubble.words.push({ word, index });
      }
    });

    if (currentBubble) {
      bubbles.push(currentBubble);
    }

    return bubbles;
  };

  const handleWordClick = (word: Word) => {
    onJumpAudio(word.start);
  };

  const handleWordDoubleClick = (index: number, word: Word) => {
    setEditingWordIndex(index);
    setEditValue(word.text);
  };

  const handleEditSave = (index: number) => {
    const trimmed = editValue.trim();
    if (trimmed) {
      onWordEdit(index, trimmed);
    }
    setEditingWordIndex(null);
  };

  const handleEditKeyDown = (e: React.KeyboardEvent, index: number) => {
    if (e.key === 'Enter') {
      e.preventDefault();
      handleEditSave(index);
    } else if (e.key === 'Escape') {
      e.preventDefault();
      setEditingWordIndex(null);
    }
  };

  const formatTimestamp = (seconds: number): string => {
    const mins = Math.floor(seconds / 60);
    const secs = Math.floor(seconds % 60);
    return `${mins}:${secs.toString().padStart(2, '0')}`;
  };

  const bubbles = groupIntoBubbles();

  return (
    <div className="transcript-view reading">
      <div className="transcript-toolbar">
        <button
          type="button"
          className="transcript-copy-btn"
          onClick={handleCopyAll}
          disabled={words.length === 0}
          title="Copy the full transcript to the clipboard"
        >
          {copied ? 'Copied' : 'Copy transcript'}
        </button>
      </div>
      {bubbles.map((bubble, bubbleIdx) => (
        <div key={bubbleIdx} className="transcript-bubble">
          <div className="transcript-bubble-header">
            <SpeakerLabel
              speakerId={bubble.speaker}
              label={getSpeakerLabel(bubble.speaker)}
              onLabelChange={onSpeakerLabelChange}
            />
            <span className="transcript-timestamp">{formatTimestamp(bubble.startTime)}</span>
          </div>
          <div className="transcript-bubble-content">
            {bubble.words.map(({ word, index }, posInBubble) => {
              if (editingWordIndex === index) {
                return (
                  <input
                    key={index}
                    type="text"
                    value={editValue}
                    onChange={(e) => setEditValue(e.target.value)}
                    onBlur={() => handleEditSave(index)}
                    onKeyDown={(e) => handleEditKeyDown(e, index)}
                    className="transcript-word-edit"
                    autoFocus
                  />
                );
              }

              // Plain text-node space between adjacent word spans so the
              // browser's clipboard captures whitespace on select-copy.
              // (CSS gaps and ::before content don't make it into copied text.)
              return (
                <span key={index}>
                  {posInBubble > 0 ? ' ' : ''}
                  <span
                    className="transcript-word"
                    onClick={() => handleWordClick(word)}
                    onDoubleClick={() => handleWordDoubleClick(index, word)}
                  >
                    {word.text}
                  </span>
                </span>
              );
            })}
          </div>
        </div>
      ))}
    </div>
  );
}
