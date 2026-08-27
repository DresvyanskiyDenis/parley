import { describe, it, expect, beforeEach, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import { userEvent } from '@testing-library/user-event';

vi.mock('@tanstack/react-router', () => ({
  Link: ({ to, children, ...rest }: { to: string; children: React.ReactNode }) => (
    <a href={to} {...rest}>{children}</a>
  ),
  useRouterState: () => ({ location: { pathname: '/' } }),
}));

import { Sidebar } from '../Sidebar';
import { useSettings } from '../../state/settings';

// Mock localStorage — Sidebar now owns the theme toggle that used to live
// in TopBar, so it reads/writes settings the same way TopBar's test did.
const localStorageMock = (() => {
  let store: Record<string, string> = {};
  return {
    getItem: (key: string) => store[key] || null,
    setItem: (key: string, value: string) => {
      store[key] = value;
    },
    clear: () => {
      store = {};
    },
  };
})();

Object.defineProperty(window, 'localStorage', {
  value: localStorageMock,
});

describe('Sidebar', () => {
  beforeEach(() => {
    localStorageMock.clear();
    useSettings.getState().resetToDefaults();
  });

  it('renders the wordmark', () => {
    render(<Sidebar />);
    expect(screen.getByText('Stenopad')).toBeInTheDocument();
  });

  it('renders all five nav links', () => {
    render(<Sidebar />);
    expect(screen.getByText('Record')).toBeInTheDocument();
    expect(screen.getByText('Library')).toBeInTheDocument();
    expect(screen.getByText('Templates')).toBeInTheDocument();
    expect(screen.getByText('Settings')).toBeInTheDocument();
    expect(screen.getByText('Audit')).toBeInTheDocument();
  });

  it('Record link points to /', () => {
    render(<Sidebar />);
    expect(screen.getByText('Record').closest('a')).toHaveAttribute('href', '/');
  });

  it('Library link points to /library', () => {
    render(<Sidebar />);
    expect(screen.getByText('Library').closest('a')).toHaveAttribute(
      'href',
      '/library',
    );
  });

  it('Templates link points to /templates', () => {
    render(<Sidebar />);
    expect(screen.getByText('Templates').closest('a')).toHaveAttribute(
      'href',
      '/templates',
    );
  });

  it('Settings link points to /settings', () => {
    render(<Sidebar />);
    expect(screen.getByText('Settings').closest('a')).toHaveAttribute(
      'href',
      '/settings',
    );
  });

  it('Audit link points to /audit', () => {
    render(<Sidebar />);
    expect(screen.getByText('Audit').closest('a')).toHaveAttribute(
      'href',
      '/audit',
    );
  });

  it('should toggle theme from dark to light when clicking the theme button', async () => {
    const user = userEvent.setup();
    render(<Sidebar />);

    expect(useSettings.getState().settings.theme).toBe('dark');

    const themeButton = screen.getByRole('button', { name: /switch to light theme/i });
    await user.click(themeButton);

    expect(useSettings.getState().settings.theme).toBe('light');
  });

  it('should toggle theme from light to dark when clicking the theme button', async () => {
    const user = userEvent.setup();
    useSettings.getState().updateSetting('theme', 'light');
    render(<Sidebar />);

    expect(useSettings.getState().settings.theme).toBe('light');

    const themeButton = screen.getByRole('button', { name: /switch to dark theme/i });
    await user.click(themeButton);

    expect(useSettings.getState().settings.theme).toBe('dark');
  });
});
