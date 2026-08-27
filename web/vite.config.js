import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
import tailwindcss from '@tailwindcss/vite';
/** Where `stenopad-web` serves from; override when it picks another port. */
var BACKEND = process.env.STENOPAD_BACKEND || 'http://127.0.0.1:8477';
export default defineConfig({
    plugins: [react(), tailwindcss()],
    clearScreen: false,
    build: {
        // Inline sourcemaps so a production error in the browser console still
        // points at the original file:line without shipping external .map files.
        sourcemap: 'inline',
        minify: false,
    },
    server: {
        port: 1420,
        strictPort: true,
        // In dev the SPA is served by Vite, so the API, the media stream and the
        // WebSocket all have to be proxied through to the Python server —
        // otherwise the token and same-origin checks would see two origins.
        proxy: {
            '/api': BACKEND,
            '/media': BACKEND,
            '/ws': { target: BACKEND, ws: true },
        },
    },
});
