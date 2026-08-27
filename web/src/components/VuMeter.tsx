import { useDeferredValue } from 'react';

interface Props {
  label: string;
  value: number; // 0..1
}

// A quiet horizontal field, not a traffic-light toy (docs/DESIGN.md: "the
// VU meter as a quiet horizontal field"). The fill stays one neutral ink
// tone all the way up; --warn only appears once the signal is genuinely
// clipping — a real warning, never decoration.
export function VuMeter({ label, value }: Props) {
  const deferredValue = useDeferredValue(value);
  const clampedValue = Math.max(0, Math.min(1, deferredValue));

  // dBFS calculation: 20 * log10(value), clamped at -60 dB
  const dbfs = clampedValue > 0
    ? Math.max(-60, 20 * Math.log10(clampedValue))
    : -60;

  const clipping = clampedValue >= 0.9;

  return (
    <div className="vu-meter">
      <div className="vu-label mono">{label}</div>
      <div className="vu-bar-container">
        <div
          className={`vu-bar${clipping ? ' vu-bar--clip' : ''}`}
          style={{ width: `${clampedValue * 100}%` }}
        />
      </div>
      <div className="vu-dbfs mono">{dbfs.toFixed(1)} dB</div>
    </div>
  );
}
