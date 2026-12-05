# Nivasa / Wren Electric — handoff

## Run and build
- Existing stack retained: HTML, CSS, JavaScript + Python WSGI/SQLite backend.
- `python server.py` runs the complete original backend and website at http://127.0.0.1:8000. Follow `.env.example` and the existing backend documentation for production authentication, storage and email settings.
- `python build.py` creates `dist/`, a static preview without private backend code or data. Static hosting alone cannot receive enquiries.
- Homepage: `index.html`, `nivasa.css`, `nivasa.js`. Asset and endpoint settings: `nivasa-config.js`.
- All 150 original disassembly frames are preserved. Existing admin, enquiry API, waitlist API, shock absorber page and legal pages remain in the repository. The homepage's main CTA is Explore Nivasa, as requested in the new brief.

## Implemented
- Immediate high-priority poster, muted inline looping CAD film, pause/play and autoplay rejection fallback. Film pauses offscreen. Reduced-motion visitors see a still and an unpinned engineering story.
- Fixed compact navigation, full-screen modal menu, section links, native focus trapping, Escape dismissal and keyboard focus indicators.
- Scroll-linked 150-frame exploded view, reversible in either direction, nearby frames loaded on demand.
- Exterior and cabin-study gallery, swipe/pointer gestures, previous/next controls and keyboard-operable tabs.
- Conditional drag rotation: add all 36 real turntable paths to `NIVASA.turntable`. They are not requested until 360 is selected. No fake 360 is made from the disassembly sequence.
- Battery, motor/drivetrain, chassis, driver controls/display, dimensions, story, team, careers, feedback, service, maintenance and warranty sections.
- Interactive generic suspension principle illustration, explicitly not a verified Wren product diagram. No recovery, range or performance figures invented.
- Careers, feedback and contact dialogs post to the existing `/api/enquiries`; type is recorded in the message prefix. API acknowledgement and reference are required before success. On failure, the form keeps the user's text. Privacy consent is mandatory. No submission is saved merely by opening a form.

## Exact replacement assets
Existing, replace directly:
| File | Purpose |
| --- | --- |
| `assets/nivasa-poster.jpg` | Opening still, current supplied CAD image |
| `assets/nivasa-hero.mp4` | Muted opening film, currently encoded from the supplied 150 CAD frames |
| `Product_disassembly_animation_c250bee6-ezgif-split/ezgif-frame-001.jpg` through `ezgif-frame-150.jpg` | Original scroll sequence |

Missing, add at these recommended paths and enable in `nivasa-config.js`:
| File | Configuration |
| --- | --- |
| `assets/nivasa-hero-mobile.mp4` | `mobileVideo` |
| `assets/nivasa-front-three-quarter.jpg` | `exterior` array |
| `assets/nivasa-side.jpg` | `exterior` array |
| `assets/nivasa-rear-three-quarter.jpg` | `exterior` array |
| `assets/nivasa-interior.jpg` | `interior` array |
| `assets/nivasa-dashboard.jpg` | `interior` array |
| `assets/nivasa-suspension.jpg` | Gallery/engineering imagery |
| `assets/nivasa-in-setting.jpg` | `exterior` array |
| `assets/turntable/nivasa-001.jpg` through `nivasa-036.jpg` | `turntable` array; 10° intervals, matching camera/lighting |
| `assets/nivasa-dimensions.svg` | `dimensionsDrawing`; fill approved values with units in `dimensions` |

Additional content needing implementation once supplied:
- `assets/nivasa.glb`: alternative to turntable; no GLB viewer dependency installed. The implemented rotation path uses 36 images.
- `assets/nivasa-shock-cutaway.svg`: actual product diagram replacing the generic inline SVG in `index.html`, plus approved mechanism description and concept/prototype/tested status.
- `assets/wren-logo.svg`: verified official logo artwork; current header uses a typographic wordmark, not an invented logo claim.
- Approved founding timeline, team bios, vacancies, service information, maintenance intervals and warranty terms. Present sections intentionally keep these details unfilled.

## Reference and verification
- Studied Scout homepage and Traveler content and the one available 108-second portrait reference recording, sampled across its timeline. No separate desktop recording was available.
- Reference sequence: playing opening scene, large scene-led story sections, story/history content and full-page navigation. Nivasa uses original CAD imagery instead of Scout media. Exact footage/timing parity is not claimed.
- Desktop browser inspection at 1348px; responsive iframe inspections at 390px and 320px. Corrected an overly tight mobile crop.
- Browser verified: autoplay on desktop, pause, full-page menu, mobile menu, CTA navigation, gallery change, keyboard tab navigation, careers dialog, Escape close and frame reversal while scrolling.
- Automated checks: Python suite 55 tests; retained calculator suite 5 tests; JavaScript syntax and git whitespace checks.
- Browser autoplay-denial injection, OS reduced-motion emulation and physical touch-device testing were not available through the browser interface; fallbacks are implemented, but those scenarios need device verification. Real rotation cannot be visually verified without its assets.
- Static preview cannot deliver forms. Deploy the Python service on the same origin or configure an HTTPS enquiry endpoint with appropriate CORS; email delivery also requires the original backend's email settings. No external recipient address was supplied.
