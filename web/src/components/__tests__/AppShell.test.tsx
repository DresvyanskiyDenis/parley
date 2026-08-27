import { describe, it, expect, vi } from 'vitest';
import { render, screen } from '@testing-library/react';

vi.mock('@tanstack/react-router', () => ({
  Outlet: () => <div>main outlet</div>,
}));

vi.mock('../Sidebar', () => ({
  Sidebar: () => <nav>sidebar</nav>,
}));

import { AppShell } from '../AppShell';

// TopBar is gone — docs/DESIGN.md §Layout is explicit: "no top bar, no
// breadcrumbs, no secondary nav". Its wordmark and theme toggle moved into
// Sidebar (see Sidebar.test.tsx); the old brand accent bar went with the
// rest of that motif.
describe('AppShell', () => {
  it('renders the sidebar and the routed main outlet', () => {
    render(<AppShell />);
    expect(screen.getByText('sidebar')).toBeInTheDocument();
    expect(screen.getByText('main outlet')).toBeInTheDocument();
  });
});
