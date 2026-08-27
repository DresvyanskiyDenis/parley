import { useState, KeyboardEvent } from 'react';

interface Props {
  glossary: string[];
  onChange: (g: string[]) => void;
}

export function GlossaryInput({ glossary, onChange }: Props) {
  const [input, setInput] = useState('');

  const handleKeyDown = (e: KeyboardEvent<HTMLInputElement>) => {
    if (e.key === 'Enter' && input.trim()) {
      e.preventDefault();
      const trimmed = input.trim();
      if (!glossary.includes(trimmed)) {
        onChange([...glossary, trimmed]);
      }
      setInput('');
    }
  };

  const handleRemove = (term: string) => {
    onChange(glossary.filter(t => t !== term));
  };

  return (
    <div className="glossary-input">
      <div className="glossary-tags">
        {glossary.map(term => (
          <div key={term} className="glossary-tag">
            <span>{term}</span>
            <button
              type="button"
              onClick={() => handleRemove(term)}
              className="glossary-tag__remove"
              aria-label={`Remove ${term}`}
            >
              ×
            </button>
          </div>
        ))}
      </div>
      <input
        type="text"
        value={input}
        onChange={e => setInput(e.target.value)}
        onKeyDown={handleKeyDown}
        placeholder="Add domain terms or names to boost transcription accuracy"
        className="glossary-input__field"
      />
    </div>
  );
}
