import { useState, useRef, useEffect } from 'react';

interface SpeakerLabelProps {
  speakerId: string;
  label?: string;
  onLabelChange: (speakerId: string, newLabel: string) => void;
}

export function SpeakerLabel({ speakerId, label, onLabelChange }: SpeakerLabelProps) {
  const [isEditing, setIsEditing] = useState(false);
  const [editValue, setEditValue] = useState(label || speakerId);
  const inputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (isEditing && inputRef.current) {
      inputRef.current.focus();
      inputRef.current.select();
    }
  }, [isEditing]);

  const handleSave = () => {
    const trimmed = editValue.trim();
    if (trimmed && trimmed !== label) {
      onLabelChange(speakerId, trimmed);
    }
    setIsEditing(false);
  };

  const handleCancel = () => {
    setEditValue(label || speakerId);
    setIsEditing(false);
  };

  const handleKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === 'Enter') {
      e.preventDefault();
      handleSave();
    } else if (e.key === 'Escape') {
      e.preventDefault();
      handleCancel();
    }
  };

  if (isEditing) {
    return (
      <input
        ref={inputRef}
        type="text"
        value={editValue}
        onChange={(e) => setEditValue(e.target.value)}
        onBlur={handleSave}
        onKeyDown={handleKeyDown}
        className="speaker-label-input"
      />
    );
  }

  return (
    <button className="speaker-label-chip" onClick={() => setIsEditing(true)}>
      {label || speakerId}
    </button>
  );
}
