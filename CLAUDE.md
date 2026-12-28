# Instructions for Claude

## Pull requests

- **Always open a pull request** when you finish a piece of work: commit, push the
  branch, and open a PR against `main` without being asked. Then watch it (CI and
  reviews) until it merges.
- **Don't wait for CI.** Report as soon as the PR is open; act on CI only if it fails.

## Testing

CI runs every test on every PR, split over several machines. Don't repeat that here:

- **Run only what covers the change**, once the change is done: the test files for the code
  you touched, plus lint and types. A session's tests should take a minute or two, not ten.
  - Backend: `uv run pytest tests/test_x.py` (all of it: `uv run pytest -n auto`, about 1 min).
  - Frontend: `npm run check`, `npx vitest run src/lib/x.test.ts` (or `npm test`, under 1 min).
  - Browser: only for a change you can see, and only the tests that cover it, by name:
    `npx playwright test e2e/x.spec.ts -g "words" --project phone`. Start the server once
    (`bash e2e/serve.sh` in the background) and leave it up; `npm run build` updates it.
- **Never run the whole browser suite here**, even before a PR. That is CI's job.
- **Docs, comments and wording** need no tests.
- **After a merge from `main` or a small fix**, rerun only what the fix touches.
- **A flaky failure in CI** (it passes on its own, in code the PR doesn't touch): say so
  in one line and move on.
- **New tests must be quick:** under 10 s in the browser, 2 s in the backend. Add to a test
  that already loads the page rather than load it again, run it on one screen size unless
  the layout differs, and never let a test reach the network.

## Server access

- **`ssh docker-host`** is the Docker VM that runs the site; **`ssh pve`** is the Proxmox
  host under it. Both names work only from Andrew's Mac, on the home network.
- **Looking around is fine:** status, logs, disk use, config.
- **Ask before changing anything** on either one, unless the user's request names that step.
- **Always ask before** deleting data, resizing disks, or stopping or rebooting a VM.
- Read "The disk pool" in `docs/deploy-notes-home.md` before anything that writes a lot to
  disk: if the pool fills, both VMs freeze.

## Design rules

- **Nothing jumps.** Rows, columns, headers, key rows, readouts and cards keep the same
  size whatever option, metric, view, tab or time is selected. Switching what a page shows
  changes the content in place; the page, and everything below the change, never moves.
  Reserve the space for the largest state (a fixed height or width, tabular numerals,
  reserved slots) rather than letting it follow the content. Check it: measure the
  positions across the options you changed (Playwright bounding boxes) before calling it done.
- **No info text unless asked.** Don't add explanatory lines, captions, notes,
  disclaimers or descriptions ("an estimate: …", "in cloud with snow …", "darker where …").
  Show information as plots, tables, large values and figures, which should read on their
  own. Keep labels to a word or two. Add a sentence of text only when the user asks for it.
