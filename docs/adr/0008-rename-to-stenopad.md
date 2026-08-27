# 0008 — The app is called Stenopad, and the rename bridge became a chain

**Status:** accepted · 2026-08-27 · supersedes the naming half of [0007](0007-rename-to-parley.md)

## Context

ADR-0007 renamed the app from *Schwätzle* to *Parley* the same day this was
written. Parley lasted a few hours of use before the objection that killed it:
it names the **conversation**, not the **artefact**. A parley is a talk held to
reach an understanding — a fine metaphor for a meeting, and a poor label for a
tool whose entire value is the document you leave with. Dictionary words chosen
for their metaphor read as either twee or vague in a product slot; nobody
seeing `parley` in a terminal learns anything about what it does.

The name was also being decided at the cheapest possible moment. The repo had
gone public under `DresvyanskiyDenis/parley` twenty minutes earlier: one
commit, no stars, no dependents, no PyPI release. Every hour after that raises
the cost of changing it.

## Decision

The app is **Stenopad**.

A steno pad is the reporter's notebook — narrow, ruled down the middle, made
for shorthand taken at the speed of speech. It names the artefact and the
method in one object, it is spellable and pronounceable in German and English,
and it stays accurate if the models underneath are swapped out.

Candidates and why they lost:

- **Phonon**, **Audion** — the best semantic fits (a quantum of sound; the
  first audio amplifier tube). Both dead on arrival: PyPI names taken, and
  each already belongs to well-known software (KDE's multimedia framework,
  Panic's Mac player).
- **ParakON**, **WhispON** — the only true structural parallels to the `PiON`
  naming pattern this was modelled on, and rejected for it: naming the product
  after a model dates it the moment the model is replaced, and `Whisper` is
  OpenAI's name to defend.
- **Tacet** — conceptually the sharpest (the musical direction meaning *this
  voice stays silent*, for a tool where nothing leaves the machine). Lost to a
  permanent legibility tax: one letter from *tacit*, so the repo URL and the
  pip install get mistyped forever.
- **Tironian** — the best story (Tiro invented shorthand in the first century
  BC to take Cicero down verbatim, live) and a near-empty namespace. Nobody can
  spell or say it on first contact.

## Consequences

**The library bridge is now a chain, not a step.** ADR-0007 added a one-hop
adoption from `Schwätzle` because `platformdirs` derives the data directory
from the application name. A second rename means a real install can have *two*
orphaned trees, and the naive fix — bumping `_LEGACY_APP_NAME` from `Schwätzle`
to `Parley` — silently strands anyone who skipped the Parley release, while
leaving `Schwätzle` in place silently strands everyone who did not. So
`_PREDECESSORS` is an ordered tuple, newest first, and `adopt_legacy_library`
walks it and takes the first database it finds:

```python
_PREDECESSORS = (
    ("Parley", "parley.sqlite"),
    ("Schwätzle", "schwaetzle.sqlite"),
)
```

Order is the correctness property, not a detail. An install that lived through
both renames has a live Parley library and a stale Schwätzle one it already
superseded; adopting the older tree would restore months-old meetings over
current ones and look like data loss in the other direction. The test
`test_prefers_the_most_recent_former_name` exists to hold that order in place,
and `test_knows_both_former_names` asserts against the real chain rather than a
fixture, because the failure mode here is a predecessor quietly dropped from
the list.

The nothing-is-deleted, nothing-is-overwritten rule from 0007 carries over
unchanged, and now matters more: three named trees can coexist, an older build
still finds its own library, and a downgrade keeps working.

**Everything derived from the name moved with it**, in one commit rather than
in a trickle: the PyPI distribution, the three console scripts
(`stenopad`/`stenopad-sidecar`/`stenopad-web`), all ten `PARLEY_*` environment
variables, the SQLite filename, the log filename, the socket prefix, the
PyInstaller spec, the `.icns`, the bundle identifier `com.stenopad.app`, the
SPA title, and the Swift helper down to its product and target names.

**The Swift helper had to be rebuilt, not renamed.** The checked-in binary
carried `Parley` in seven strings, and the first rebuild failed outright —
SwiftPM's module cache records absolute paths, so a `.build` directory
inherited from `native/parley-audio/` rejects being compiled under
`native/stenopad-audio/`. Deleting `.build` fixes it. Worth knowing before
someone spends an afternoon on `missing required module 'SwiftShims'`.

**ADR-0007 is left exactly as written.** It records a decision that was
genuinely made and genuinely acted on; rewriting it to say *Stenopad* would
turn a decision log into a forgery, and the value of an ADR trail is precisely
that it shows the turns. This one supersedes its naming half and leaves its
migration reasoning standing.
