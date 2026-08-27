import { Outlet } from '@tanstack/react-router';
import { Sidebar } from './Sidebar';
// shell.css is imported globally from global.css, not per-component — it
// styles the rail (Sidebar) too, which has no CSS import of its own.

// The whole of the app's chrome: a fixed nav rail plus one scrollable
// content column, capped at --content-max and centred (docs/DESIGN.md
// §Layout). No top bar, no breadcrumbs — the custom titlebar and its drag
// strip left with Tauri; a browser tab moves its own window.

export function AppShell() {
  return (
    <div className="app-shell">
      <Sidebar />
      <main className="app-shell__main">
        <div className="app-shell__content">
          <Outlet />
        </div>
      </main>
    </div>
  );
}
