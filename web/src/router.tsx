import { createRootRoute, createRoute, createRouter } from '@tanstack/react-router';
import { AppShell } from './components/AppShell';
import Record from './views/Record';
import Library from './views/Library';
import Meeting from './views/Meeting';
import Templates from './views/Templates';
import Settings from './views/Settings';
import Audit from './views/Audit';

const rootRoute = createRootRoute({
  component: AppShell,
});

const indexRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: '/',
  component: Record,
});

const libraryRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: '/library',
  component: Library,
});

const meetingRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: '/meeting/$id',
  component: Meeting,
});

const templatesRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: '/templates',
  component: Templates,
});

const settingsRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: '/settings',
  component: Settings,
});

const auditRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: '/audit',
  component: Audit,
});

const routeTree = rootRoute.addChildren([
  indexRoute,
  libraryRoute,
  meetingRoute,
  templatesRoute,
  settingsRoute,
  auditRoute,
]);

export const router = createRouter({ routeTree });

declare module '@tanstack/react-router' {
  interface Register {
    router: typeof router;
  }
}
