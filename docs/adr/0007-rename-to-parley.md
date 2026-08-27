# 0007 — The app is called Parley, and the library comes with it

**Status:** accepted · 2026-08-27

## Context

The app shipped as *Schwätzle* with Liebherr's yellow-on-blue house style. Both
had to go: the name is untypeable outside German keyboards, and the branding
belongs to a company that is not the audience for a general local-first meeting
recorder.

Renaming a macOS app is not a string substitution. `platformdirs` derives the
data directory from the application name, so `APP_NAME = "Parley"` silently
pointed every install at an empty folder. On the machine this was developed on
that was 53 meetings, 31 MB of audio and every stored setting — present on
disk, invisible to the app. To the user that is indistinguishable from data
loss, and it is the kind of bug that is only ever found by running the thing
against a real library rather than a fixture.

## Decision

Rename everything — package, entry points, env prefix (`SCHWAETZLE_*` →
`PARLEY_*`), Swift targets, bundle id, icon — and bridge the data directory on
first run.

`adopt_legacy_library()` runs from `ensure_layout()` and:

- copies only when the Parley database does not already exist, so it is a
  one-shot and never overwrites a live library;
- copies the database through sqlite's backup API rather than as a file,
  because the old build may still hold it open with a WAL that a plain `cp`
  would miss;
- **deletes nothing.** The old tree stays exactly where it is, so an older
  build still finds its own library and the migration is reversible by
  deleting a directory;
- is skipped entirely when `PARLEY_DATA_DIR` is set. An explicit data
  directory means *exactly this directory* — the e2e suite sets it precisely
  to be isolated, and adopting the developer's real meetings into it made two
  tests fail on data they never created.

## Consequences

- Two copies of a small library exist after the migration. At 31 MB that is
  cheaper than the class of bug where a botched move loses both.
- The legacy constants (`Schwätzle`, `schwaetzle.sqlite`) live on in
  `paths.py` forever, or until we are confident no install predates the
  rename. They are three lines and a comment; that is the right price.
- Anyone who ran a Parley build *before* this landed has an empty library
  directory shadowing their real one. Deleting `~/Library/Application
  Support/Parley` and restarting adopts it properly.
- The rebrand deliberately left the licence text and the default `vocab_boost`
  glossary alone: the first was a legal statement, the second
  transcription-accuracy vocabulary, and stripping either in the name of
  branding would have been vandalism dressed as tidiness. Both changed later
  for a different reason — the project was open-sourced under MIT, and the
  default glossary shipped as empty rather than carrying one workplace's
  in-house terms.
