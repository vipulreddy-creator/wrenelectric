# Phase 6F Progress

## Scope

Security and functional verification of Phases 6A-6E. Use fictional data and
local email capture only. Preserve the current public design and all 150
vehicle frames. Do not deploy or push.

## Completed

- Read `PROJECT_RULES.md`, backend documentation, current Git status, and the
  existing server, schema, frontend, privacy policy, email service, and tests.
- Baseline suite: `python3 -m unittest discover -s tests -v` passed 40 tests.
- Confirmed the suite's SQLite `ResourceWarning`s come from test helpers using
  `with sqlite3.connect(...)`; that context manager does not close the
  connection. Fix and re-run with ResourceWarnings enabled.
- Confirmed authenticated admin APIs, same-origin/CSRF checks, private static
  path handling, bound database parameters, HTML escaping, email outbox,
  session expiry, CSV neutralization, and additive schema migrations exist.
- Confirmed there are exactly 150 source vehicle frames.
- Made waitlist marketing consent optional and unchecked by default; server
  accepts only explicit booleans and stores `false` as opted out.
- Updated the waitlist FAQ and backend docs; revised privacy copy to describe
  transactional events, local non-sending capture, restricted admin access,
  and unapproved retention/contact terms without claiming legal compliance.
- Waitlist API tests pass with the new optional-consent behavior.
- Fixed the test-only SQLite handle leak with explicit connection closing;
  waitlist and enquiry API suites pass with `ResourceWarning` treated as an
  error.
- Added concurrent duplicate submission tests. Both waitlist and enquiry
  requests preserve a single lead and create a single outbox event.
- Added oversized-input, invalid phone, SQL-like query, traversal, admin
  no-cache/noindex, CSV formula-prefix, email-HTML escaping, and product-form
  consent regression cases.
- Removed the remaining `innerHTML` sink from the scroll chapter renderer;
  chapter copy now uses DOM text nodes.
- Added `database_maintenance.py`; isolated backup/restore and integrity tests
  pass, destination overwrite is refused, and files are mode 0600.
- Added a controlled recovery path for email events left `sending` over five
  minutes; authenticated event listing marks them failed for manual retry.
- Added end-to-end local-capture journeys for waitlist and five enquiry
  categories through storage, notifications, and authenticated admin listing.
- Restored the homepage running-cost calculator using retained Wren styles.
  Markup test passes and confirms bounded input ranges, editable illustrative
  comparison defaults, and no default or required Wren energy-use figure.
- Added a browser-side renderer and pure calculation module for monthly
  energy-cost estimates. Node tests verify formulas, custom inputs, optional
  blank Wren consumption, bounds, required values, integer fields, decimal
  increments and allowed boundaries; all 5 calculator tests pass.
- Associated the live calculator validation message with each input via
  `aria-describedby`; the focused markup/accessibility suite passes (5 tests).
- Browser automation is not yet available: the Tabbit launcher reports no
  available Browser instances. Do not claim real viewport/browser testing
  until a local browser instance is available.

## Remaining

- Browser instance is unavailable; real interactive/viewport tests at the
  requested widths cannot be claimed in this session.
- Wren must approve legal privacy wording, retention/deletion timelines and a
  privacy contact before any real customer data is collected.
- Production SMTP, sender/domain verification, and deployment proxy settings
  remain unconfigured and unverified.

## Final Verification

- `python3 -W error::ResourceWarning -m unittest discover -s tests -v`:
  55 passed, 0 failed, 0 skipped. Error log lines are from deliberate,
  asserted email/database failure-path tests.
- `node --test tests/*.test.js`: 5 passed, 0 failed, 0 skipped.
- `node --check` passed for `script.js`, `admin.js` and
  `cost-calculator.js`; `git diff --check` passed.
- The animation directory contains exactly 150 files, all 150 tracked by Git;
  no animation frame changes are present in the worktree.
- Changes remain local and uncommitted. No deployment or push was performed.
