import type { RecordingState } from '../types/recording';

interface Props {
  state: RecordingState;
}

export function RecordingIndicator({ state }: Props) {
  const getClassName = () => {
    if (state === 'recording') return 'rec-indicator rec-indicator--recording';
    if (state === 'paused') return 'rec-indicator rec-indicator--paused';
    return 'rec-indicator rec-indicator--idle';
  };

  return <div className={getClassName()} />;
}
