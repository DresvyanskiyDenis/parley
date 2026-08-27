import { Link, useRouterState } from '@tanstack/react-router';
import { useSettings } from '../state/settings';

// The nav rail — the app's only chrome (docs/DESIGN.md §Layout: "a fixed
// 240px left rail ... and nothing else — no top bar, no breadcrumbs, no
// secondary nav"). It absorbs what TopBar used to own: the wordmark and the
// theme toggle. Icons are hand-drawn inline SVG, 1.5px stroke, currentColor
// — no icon font, no icon library, so the app still renders with the
// network off.

interface NavItem {
  path: string;
  label: string;
  icon: JSX.Element;
}

const ICON_PROPS = {
  viewBox: '0 0 24 24',
  fill: 'none',
  stroke: 'currentColor',
  strokeWidth: 1.5,
  strokeLinecap: 'round' as const,
  strokeLinejoin: 'round' as const,
  'aria-hidden': true,
};

const NAV_ITEMS: NavItem[] = [
  {
    path: '/',
    label: 'Record',
    icon: (
      <svg {...ICON_PROPS}>
        <rect x="9" y="3" width="6" height="11" rx="3" />
        <path d="M5 11a7 7 0 0 0 14 0" />
        <path d="M12 18v3M8.5 21h7" />
      </svg>
    ),
  },
  {
    path: '/library',
    label: 'Library',
    icon: (
      <svg {...ICON_PROPS}>
        <path d="M4 6.5h16M4 12h16M4 17.5h10" />
      </svg>
    ),
  },
  {
    path: '/templates',
    label: 'Templates',
    icon: (
      <svg {...ICON_PROPS}>
        <path d="M7 3h7l4 4v13a1 1 0 0 1-1 1H7a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1Z" />
        <path d="M14 3v4h4" />
        <path d="M9 13h6M9 17h6" />
      </svg>
    ),
  },
  {
    path: '/settings',
    label: 'Settings',
    icon: (
      <svg {...ICON_PROPS}>
        <circle cx="12" cy="12" r="3.2" />
        <circle cx="12" cy="12" r="7.6" strokeDasharray="2 3" />
      </svg>
    ),
  },
  {
    path: '/audit',
    label: 'Audit',
    icon: (
      <svg {...ICON_PROPS}>
        <path d="M12 3l7 3v6c0 4.5-3 8-7 9-4-1-7-4.5-7-9V6l7-3Z" />
        <path d="m9 12 2 2 4-4" />
      </svg>
    ),
  },
];

const SUN_ICON = (
  <svg {...ICON_PROPS}>
    <circle cx="12" cy="12" r="4" />
    <path d="M12 2v2.5M12 19.5V22M4.2 4.2l1.8 1.8M18 18l1.8 1.8M2 12h2.5M19.5 12H22M4.2 19.8 6 18M18 6l1.8-1.8" />
  </svg>
);

const MOON_ICON = (
  <svg {...ICON_PROPS}>
    <path d="M20 14.5A8.5 8.5 0 1 1 9.5 4a7 7 0 0 0 10.5 10.5Z" />
  </svg>
);

export function Sidebar() {
  const router = useRouterState();
  const currentPath = router.location.pathname;
  const { settings, updateSetting } = useSettings();
  const isDark = settings.theme === 'dark';

  const toggleTheme = () => {
    updateSetting('theme', isDark ? 'light' : 'dark');
  };

  return (
    <aside className="rail">
      <div className="rail__brand">Stenopad</div>

      <nav className="rail__nav" aria-label="Primary">
        {NAV_ITEMS.map((item) => {
          const isActive = currentPath === item.path;
          return (
            <Link
              key={item.path}
              to={item.path}
              className={`rail__link${isActive ? ' rail__link--active' : ''}`}
              aria-current={isActive ? 'page' : undefined}
              title={item.label}
            >
              {item.icon}
              <span className="rail__link-label">{item.label}</span>
            </Link>
          );
        })}
      </nav>

      <div className="rail__footer">
        <button
          type="button"
          className="rail__theme-toggle"
          onClick={toggleTheme}
          aria-label={isDark ? 'Switch to light theme' : 'Switch to dark theme'}
          title={isDark ? 'Switch to light theme' : 'Switch to dark theme'}
        >
          {isDark ? SUN_ICON : MOON_ICON}
        </button>
      </div>
    </aside>
  );
}
