import { describe, it, expect } from 'vitest';
import { render, screen } from '@testing-library/react';
import { VuMeter } from '../VuMeter';

describe('VuMeter component', () => {
  it('should render with label', () => {
    render(<VuMeter label="Test Meter" value={0.5} />);
    expect(screen.getByText('Test Meter')).toBeInTheDocument();
  });

  it('should display dB value', () => {
    render(<VuMeter label="Microphone" value={0.5} />);
    // 20 * log10(0.5) ≈ -6.0 dB
    expect(screen.getByText(/-6\.0 dB/)).toBeInTheDocument();
  });

  it('should clamp value between 0 and 1', () => {
    const { rerender } = render(<VuMeter label="Test" value={1.5} />);
    expect(screen.getByText(/0\.0 dB/)).toBeInTheDocument();

    rerender(<VuMeter label="Test" value={-0.5} />);
    expect(screen.getByText(/-60\.0 dB/)).toBeInTheDocument();
  });

  it('should show -60 dB for zero value', () => {
    render(<VuMeter label="Test" value={0} />);
    expect(screen.getByText(/-60\.0 dB/)).toBeInTheDocument();
  });

  it('should render bar with correct width percentage', () => {
    const { container } = render(<VuMeter label="Test" value={0.7} />);
    const bar = container.querySelector('.vu-bar');
    expect(bar).toHaveStyle({ width: '70%' });
  });
});
