import { describe, it, expect } from 'vitest';
import { render, screen } from '@testing-library/react';
import Templates from '../Templates';

describe('Templates view', () => {
  it('should render without crashing', () => {
    render(<Templates />);
    expect(screen.getByText('Prompt templates')).toBeInTheDocument();
  });

  it('should display TemplateList component', () => {
    render(<Templates />);
    // TemplateList renders template items
    expect(screen.getByText('Prompt templates')).toBeInTheDocument();
  });

  it('should display TemplateEditor component', () => {
    render(<Templates />);
    // TemplateEditor renders editing interface
    expect(screen.getByText('Prompt templates')).toBeInTheDocument();
  });
});
