/**
 * The floating recording overlay.
 *
 * Tauri gave this its own `WebviewWindow`; a browser gives us a popup. The
 * behaviour that matters is preserved: one instance, reopened by focusing
 * rather than duplicating, closed when recording ends. What a popup cannot do
 * is stay always-on-top or drop its decorations — noted in docs/PORT.md as a
 * deliberate loss.
 *
 * State sync is unaffected: the overlay talks to the same server over its own
 * WebSocket, and `emit` is relayed to every open tab.
 */

import { sessionToken } from './transport';

const OVERLAY_NAME = 'stenopad-live-overlay';
const FEATURES = 'popup=yes,width=480,height=360,menubar=no,toolbar=no,location=no,status=no';

let overlay: Window | null = null;

function alive(): boolean {
  return overlay !== null && !overlay.closed;
}

export function openOverlayWindow(): void {
  if (alive()) {
    overlay?.focus();
    return;
  }
  const params = new URLSearchParams({ overlay: '1', t: sessionToken() });
  // The popup gets its own sessionStorage, so the token has to ride the URL.
  overlay = window.open(`/?${params}`, OVERLAY_NAME, FEATURES);
  if (!overlay) {
    console.warn('Overlay popup blocked; allow pop-ups for this site to use it.');
  }
}

export function focusOverlayWindow(): void {
  if (alive()) overlay?.focus();
}

export function closeOverlayWindow(): void {
  if (alive()) overlay?.close();
  overlay = null;
}
