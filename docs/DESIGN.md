# Stenopad — design system

The one document every UI change answers to. If a change cannot be justified
from this file, it is decoration.

## The name

**Stenopad.** A steno pad is the reporter's notebook: narrow, ruled down the
middle, made for shorthand taken at the speed of speech. That is the whole
product in one object — it sits on the table, it keeps up, and what you leave
with is the record. Spellable and pronounceable in German and English, and it
survives being said out loud in a standup.

It replaces "Schwätzle" and every trace of the old corporate visual identity:
the brand yellow `#FFD000`, the house display/text faces, and the angular
yellow left-accent motif. It also replaces "Parley", which named the
conversation rather than the artefact — see ADR-0008.

## Design read

> Reading this as: a **local-first desktop-class productivity tool** for people
> who live in back-to-back meetings, with a **Linear × Things 3** language —
> near-monochrome, typographically led, almost no chrome — leaning toward
> system fonts, a single cold accent, and motion reserved for state change.

Grounded in three real references, not vibe words:

| Reference | What we take | What we do not take |
| --- | --- | --- |
| **Linear** | Density without noise; keyboard-first; one accent; state carried by weight and spacing, not boxes | Its purple; its marketing-site gradients |
| **Things 3** | Calm, generous whitespace; content-first pages with no visible panel borders | Its skeuomorphic paper texture |
| **Raycast** | Command-palette navigation; monospace for machine facts | Its heavy glassmorphism |

## Anti-slop constraints — these are hard

Straight from `design-taste-frontend §0.D`, plus what this app specifically
must not become:

- **No AI-purple.** No `#7C3AED`, no violet-to-indigo gradient, anywhere.
- **No mesh-gradient hero**, no centered marketing hero at all. This is a tool,
  not a landing page.
- **No three equal feature cards.** No card grid used as a default layout.
- **No glassmorphism.** Blur is not a substitute for hierarchy.
- **No Inter + slate-900.** That pairing is the LLM default.
- **No infinite-loop micro-animations.** A thing that moves forever reads as
  broken, not alive.
- **No emoji as iconography.**
- **No network fonts.** This app must work with the Wi-Fi off; a Google Fonts
  `<link>` is both a broken offline state and a phone-home.

## Palette

Warm neutrals, not blue-grey. One accent. Red is reserved and never decorative.

```
--ink-900  #14120F   near-black, warm            body text on light
--ink-700  #3A362F
--ink-500  #6B655A                               secondary text
--ink-300  #A8A196                               tertiary / disabled
--ink-100  #E3DFD6                               hairlines
--paper    #FAF8F4   warm white                  light-mode ground
--paper-2  #F1EDE5                               raised surface, light

--night-900 #0F0E0C  warm near-black             dark-mode ground
--night-800 #17150F
--night-700 #201D17                              raised surface, dark
--night-500 #38342B                              hairlines, dark

--accent        #2B5FD9  cobalt                  links, focus, primary action
--accent-on-dark #7FA0F0                         accent on dark ground
--record        #C8352B  signal red              ONLY live recording state
--warn          #9A6B00  amber                   warnings only
--ok            #2F7D32  green                   success only
```

Contrast floor is **WCAG AA (4.5:1 body, 3:1 large)**. Not aspirational — a
failing pair is a bug.

The three status hues are tuned as **fills** — a dot, a bar, a 3px rule — which
owe only 3:1. As *text* none of them clears 4.5:1 on either ground: `--warn` is
4.02:1 on light raised, `--record` 3.48:1 on dark raised. So each has a
text-safe twin per theme, and one semantic token that resolves to the right
one:

```
--record-text   →  --record-ink #AE2C22 (light)  |  --record-on-dark #E8776B (dark)
--warn-text     →  --warn-ink   #7D5600 (light)  |  --warn-on-dark   #D99B2E (dark)
--ok-text       →  --ok-ink     #256428 (light)  |  --ok-on-dark     #5FB865 (dark)
```

**A status colour on a word uses `--*-text`. Never the raw hue** — and never a
hand-rolled `color-mix(var(--warn) 85%, var(--ink-900))`, which darkens toward
black and disappears on the dark ground it was meant to fix.

## Type

System stacks. Zero network, and on macOS these are genuinely the best faces
available.

```
--font-ui:      -apple-system, "SF Pro Text", system-ui, sans-serif
--font-reading: ui-serif, "New York", Charter, Georgia, serif
--font-mono:    ui-monospace, "SF Mono", "JetBrains Mono", monospace
```

**The serif is a real decision, not decoration.** Transcripts and minutes are
long-form reading — hundreds of lines a user actually reads, not scans. Those
two surfaces get `--font-reading` at a comfortable measure. Everything else —
chrome, controls, labels, tables — is `--font-ui`. Machine facts (timestamps,
durations, model ids, byte counts, file paths) are `--font-mono`.

Scale, 1.25 ratio, and nothing between the steps:

```
--text-xs 12px   labels, metadata
--text-sm 14px   controls, table cells
--text-md 16px   body
--text-lg 20px   section titles
--text-xl 25px   page titles
--text-2xl 31px  the single number on the Record screen
```

Measure caps at `68ch` for reading surfaces. Line height 1.55 for reading, 1.4
for UI, 1.2 for display.

## Space and line

An 8px grid, no exceptions: `4 8 12 16 24 32 48 64 96`.

Radius: `4px` controls, `8px` surfaces, `0` for hairline dividers. Nothing is
a pill except a live status badge.

**Borders are hairlines or nothing.** `1px solid var(--ink-100)`. Shadow is
used once — on genuinely floating layers (overlay, menus, dialogs) — and it is
soft and low: `0 8px 24px -8px rgb(20 18 15 / 0.18)`.

## Motion

Motion exists to explain a state change and for nothing else.

```
--ease: cubic-bezier(0.2, 0, 0, 1)
--dur-fast 120ms   hover, focus, press
--dur-base 200ms   enter/leave, expand
--dur-slow 320ms   route transition
```

Every rule sits inside `@media (prefers-reduced-motion: no-preference)`. The
recording pulse is the one continuous animation in the app, because a
recording light that does not breathe is indistinguishable from a stuck one.

## Structural rules

1. **One accent per screen.** If two things are blue, one of them is wrong.
2. **Hierarchy comes from space and weight**, not from borders, fills or cards.
3. **Empty states say what to do**, in one sentence, with the action next to
   it. Never "No data".
4. **Every long operation shows determinate progress when bytes are known and
   elapsed time when they are not.** A spinner with no number is how a working
   app gets killed by an impatient user — this is the specific complaint that
   prompted the redesign.
5. **Destructive actions are text buttons in `--record`,** never filled
   buttons; filled red invites the accidental click it is warning about.
6. **Focus is always visible**: `2px` accent outline at `2px` offset. Never
   `outline: none` without a replacement.
7. **The transcript is the page.** On the Meeting view nothing competes with
   it for width or contrast.

## Layout

A fixed 240px left rail (Record · Library · Templates · Settings · Audit), a
content column capped at 1120px, and nothing else. No top bar, no breadcrumbs,
no secondary nav. The rail collapses to icons under 900px and to a bottom bar
under 600px.

## Verification — a change is not done until these pass

Per the UI-projects base: *"reference grounding + screenshot-compare-refine
loop, never vibe words alone."*

- `pnpm exec tsc --noEmit` and `pnpm test` green.
- Playwright screenshot of every route at 1440px and 768px, compared against
  this document, at least one refine pass.
- No `#FFD000`, no `#003057`, no `Schwätzle`/`schwaetzle`, no `app-region`
  anywhere in `web/src`, and no trace of the former employer's name.
- Contrast check on every text/ground pair introduced, computed rather than
  eyeballed.

The screenshot half is not optional and not interchangeable with the other
three. On the pass that shipped this design, tsc, the 291 tests, the greps and
hand-computed WCAG maths were **all green while the record timer was rendering
at 12.6px instead of 31px**, every route sat on a different left edge, and
every meeting in the library claimed a duration of `0:00`. Nothing but looking
at the rendered page finds that class of defect.

Run it against the built SPA served by the backend, not `pnpm dev`: Vite serves
from `localhost:1420`, which the origin allowlist rejects, so the WebSocket
never connects and every screen renders empty.
