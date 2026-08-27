import { useRef, useState, useEffect } from 'react';

interface AudioPlayerProps {
  src: string | undefined;
  seekRef?: React.MutableRefObject<((sec: number) => void) | undefined>;
}

export function AudioPlayer({ src, seekRef }: AudioPlayerProps) {
  const audioRef = useRef<HTMLAudioElement>(null);
  const [currentTime, setCurrentTime] = useState(0);
  const [duration, setDuration] = useState(0);
  const [isDragging, setIsDragging] = useState(false);

  useEffect(() => {
    if (seekRef) {
      seekRef.current = (sec: number) => {
        if (audioRef.current) {
          audioRef.current.currentTime = sec;
          setCurrentTime(sec);
        }
      };
    }
  }, [seekRef]);

  const handleTimeUpdate = () => {
    if (audioRef.current && !isDragging) {
      setCurrentTime(audioRef.current.currentTime);
    }
  };

  const handleLoadedMetadata = () => {
    if (audioRef.current) {
      setDuration(audioRef.current.duration);
    }
  };

  const handleScrubberChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const newTime = parseFloat(e.target.value);
    setCurrentTime(newTime);
    if (audioRef.current) {
      audioRef.current.currentTime = newTime;
    }
  };

  const handleScrubberMouseDown = () => {
    setIsDragging(true);
  };

  const handleScrubberMouseUp = () => {
    setIsDragging(false);
  };

  const formatTime = (seconds: number): string => {
    if (!isFinite(seconds)) return '0:00';
    const mins = Math.floor(seconds / 60);
    const secs = Math.floor(seconds % 60);
    return `${mins}:${secs.toString().padStart(2, '0')}`;
  };

  if (!src) {
    return (
      <div className="audio-player empty-state">
        <p>No audio was saved for this meeting.</p>
      </div>
    );
  }

  return (
    <div className="audio-player">
      <audio
        ref={audioRef}
        src={src}
        controls
        onTimeUpdate={handleTimeUpdate}
        onLoadedMetadata={handleLoadedMetadata}
        className="audio-native-controls"
      />

      <div className="audio-timeline">
        <span className="audio-time">{formatTime(currentTime)}</span>
        <input
          type="range"
          min="0"
          max={duration || 0}
          value={currentTime}
          onChange={handleScrubberChange}
          onMouseDown={handleScrubberMouseDown}
          onMouseUp={handleScrubberMouseUp}
          onTouchStart={handleScrubberMouseDown}
          onTouchEnd={handleScrubberMouseUp}
          className="audio-scrubber"
        />
        <span className="audio-time">{formatTime(duration)}</span>
      </div>
    </div>
  );
}
