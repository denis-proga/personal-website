# Portfolio release safety

A working animation or feature is a protected baseline, not a candidate for replacement during an unrelated fix.

Before any release:

1. Fetch and identify the current production commit for **both** Render services. Create a narrow branch from the intended baseline; inspect the entire diff. Do not mix unrelated fallback or visual changes into a release.
2. Run `cd front-end && npm test && npm run build`. When Python Playwright is installed (`pip install playwright && playwright install chromium`), run `npm run preview -- --host 127.0.0.1 --port 4173` in one terminal and `python tests/smoke.py` in another. The smoke test uses synthetic API responses, not real customer data. It requires WebGL in Chromium (software WebGL is sufficient). Run backend tests if backend code or migrations changed.
3. Inspect the normal site on desktop, tablet and phone: all five languages, dark/light themes, skull and fire, lava, curtains, navigation, CV paper/magnifier, documents, support dialog, lessons and IT. Repeat with API failures (503, timeout, empty/unpublished response); confirm recovery without reload, and confirm writes are never automatically repeated.

Push only after the relevant checks pass; check the deployed commit in Render and smoke-test the live public routes. Keep the previous verified commit available for rollback. Never confuse a successful local build or a Git commit with a completed deployment.

## API outage behavior

- Transient GET failures are retried for up to 100 seconds per read. Navigation cancels requests. A permanent failure is not automatically replayed; users can retry and failed pages can reconnect when the tab becomes visible or connectivity returns.
- Public IT and language catalogue descriptions can be viewed from a browser-local copy for up to 24 hours since the last successful read. They are labelled as previously loaded; account, booking and submission actions require live data. The cache is deliberately limited to public description fields and is replaced by a successful response, even an empty one.
- CV, document files/titles, donation details, reviews, credentials, booking times and private account information are **not** persisted in the new cache. The existing public portfolio snapshot for projects and stacks remains unchanged.
- Do not automatically replay writes in response to timeouts. A confirmed successful write followed by a failed read is not a failed submission. An actual server outage still blocks new secure writes and access to uncached, revocable records.
