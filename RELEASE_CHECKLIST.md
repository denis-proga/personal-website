# Portfolio release safety

A working animation or feature is a protected baseline, not a candidate for replacement during an unrelated fix.

Before any release:

1. Fetch and identify the current production commit for **both** Render services. Create a narrow branch from the intended baseline; inspect the entire diff. Do not mix unrelated fallback or visual changes into a release.
2. Run `cd front-end && npm test && npm run build`. When Python Playwright is installed (`pip install playwright && playwright install chromium`), run `npm run preview -- --host 127.0.0.1 --port 4173` in one terminal and `python tests/intro_smoke.py` followed by `python tests/smoke.py` in another. The smoke test uses synthetic API responses, not real customer data. It requires WebGL in Chromium (software WebGL is sufficient). Run backend tests if backend code or migrations changed.
3. Inspect the normal site on desktop, tablet and phone: all five languages, dark/light themes, skull and fire, lava, curtains, navigation, CV paper/magnifier, documents, support dialog, lessons and IT. Repeat with API failures (503, timeout, empty/unpublished response); confirm recovery without reload, and confirm writes are never automatically repeated.

Push only after the relevant checks pass; check the deployed commit in Render and smoke-test the live public routes. Keep the previous verified commit available for rollback. Never confuse a successful local build or a Git commit with a completed deployment.

## API outage behavior

- Transient GET failures are retried for up to 100 seconds per read. Navigation cancels requests. A permanent failure is not automatically replayed; users can retry and failed pages can reconnect when the tab becomes visible or connectivity returns.
- Public IT and language catalogue descriptions can be viewed from a browser-local copy for up to 24 hours since the last successful read. They are labelled as previously loaded; account, booking and submission actions require live data. The cache is deliberately limited to public description fields and is replaced by a successful response, even an empty one.
- A separate Cloudinary catalogue copy also supports first-time IT and lesson visitors while Django is unavailable, including in browsers with empty storage. It contains only public descriptions, not exercises, and is read-only. The live API remains authoritative. See the [frontend README](front-end/README.md#independent-public-it-and-language-catalogues) for the one-time admin publication and republishing procedure. A failed publication may leave an older CDN copy available.
- CV, document files/titles, donation details, reviews, credentials, booking times and private account information are **not** persisted in the new cache. The existing public portfolio snapshot for projects and stacks remains unchanged.
- Do not automatically replay writes in response to timeouts. A confirmed successful write followed by a failed read is not a failed submission. An actual server outage still blocks new secure writes and access to uncached, revocable records.

## Automatic release checks and monitoring

There are three blocking jobs in **GitHub → Actions → Release checks** (on every push to main, pull request to main, and manual run):

- Frontend: clean lockfile install, unit tests, production build and Chromium browser regression against synthetic API responses. No calls to the live API.
- Backend: install the backend requirements, Django system check, migration drift check and tests against an isolated in-memory SQLite database. `core.ci_settings` uses test-only secrets, local mail and memory storage; never use that settings module in Render.
- Diagnostics: unit tests of the read-only health probe, including cold start, inappropriate HTML responses, CORS, unpublished content and permanent versus transient failures.

### Enable the deployment gate once

1. Push the workflow commit and open the repository's **Actions** tab. Wait for all three **Release checks** jobs to pass. If Actions is disabled, enable it for this repository first. If a check fails, fix the check or code before enabling the gate.
2. On Render, open **personal-website → Settings → Auto-Deploy**. Select **After CI Checks Pass** and save. Repeat for **personal-website-frontend**. Do not select **Off**.
3. On the next real code change, confirm that GitHub checks succeed before Render deploys. Confirm both matching deploys in Render (for changed services) and run the live diagnostics.
4. Reserve the `[skip render]` commit message for infrastructure-only changes that do not alter application runtime. Runtime changes must deploy normally after CI passes.

Render documentation: https://render.com/docs/deploys#integrating-with-ci

### Diagnose production independently

From the repository root:

```sh
python scripts/check_production.py
```

The command checks the five public pages, same-origin JS/CSS bundles, the binary skull model, public API response shapes, credentialed CORS, no-store headers for revocable/live content and the admin **login form**. It uses GET only, never authenticates, stores no response bodies and prints only status/timings. Empty or unpublished data is a valid response. It returns nonzero on any failure. A cold start is given time to recover, with bounded retries; if the API cannot even serve the initial stack request, subsequent API probes are deliberately not sent.

**GitHub → Actions → Production health → Run workflow** provides a manual report. It also runs roughly every two hours; an API probe may wake the free Render service once, not keep it awake continuously. A failed check now fails this separate health run (not the isolated release checks). The live booking policy probe requires scheduleRevision=2, a valid Barcelona-time bookingPaused flag and no public starts during 00:00–06:00. An HTTP 200 from old deployed code is not sufficient. Run the workflow manually after both Render deploys and inspect the failed row if it is red. It is not a real-time alerting or external uptime service, and scheduled jobs can be delayed or disabled by GitHub.

If the live diagnostic fails, inspect the matching Render service and logs first; do not start changing application code until it is clear which layer is failing. A failure during an upstream outage does not undo the current deployment.

## Quiet hours and client updates

- Client bookings and transfers (including callback registrations) are closed
  from 00:00 inclusive until 06:00 exclusive in Europe/Madrid. The normal lead
  time and appointment/travel constraints still apply. Read-only access,
  cancellations, login and administrator changes remain available.
- Private unread updates are independent of mail; there is no public counter
  or background polling. They are scoped to the current account and service.
  Opening a specific appointment acknowledges only the changes displayed;
  profile-reset notices can be acknowledged in the profile. Existing records
  are not backfilled as unread.
- The initial booking sends a client receipt and an owner notice; the existing
  mail policy and quota still apply. Client-initiated changes notify the owner,
  while administrator date/start changes and cancellations notify clients by
  default (client-configurable). Duration-only edits are cabinet-only and
  preserve the original reminder. Replies are cabinet-only unless opted in.
  Completion is cabinet-only except the optional review invitation. Review
  invitations default off for a new preference; existing choices are kept.
- Reminders default on at 24 hours for confirmed appointments booked before
  that window. In the Django mail policy choose 24 hours and enable reminders.
  The existing GitHub Actions `Notification mail` workflow requires an
  identical private `MAIL_JOB_TOKEN` in Render environment and the repository
  Actions secret, plus repository variable `MAIL_JOB_ENABLED=true`. No
  provider expansion is needed. It runs every two hours; receipt is normally
  around 22–24 hours before the meeting, not an exact delivery guarantee.
  Never expose tokens or API keys. Review delivery failures in the private
  mail journal. Migration lessons 0014 creates the unread table and preference
  fields; it does not generate messages or retroactive unread counts.
