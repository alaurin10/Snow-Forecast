# Instructions for Claude

## Pull requests

- **Always open a pull request** when you finish a piece of work: commit, push the
  branch, and open a PR against `main` without being asked. Then watch it (CI and
  reviews) until it merges.

## Design rules

- **Nothing jumps.** Rows, columns, headers, key rows, readouts and cards keep the same
  size whatever option, metric, view, tab or time is selected. Switching what a page shows
  changes the content in place; the page, and everything below the change, never moves.
  Reserve the space for the largest state (a fixed height or width, tabular numerals,
  reserved slots) rather than letting it follow the content. Check it: measure the
  positions across every option (e.g. Playwright bounding boxes) before calling it done.
- **No info text unless asked.** Don't add explanatory lines, captions, notes,
  disclaimers or descriptions ("an estimate: …", "in cloud with snow …", "darker where …").
  Show information as plots, tables, large values and figures, which should read on their
  own. Keep labels to a word or two. Add a sentence of text only when the user asks for it.
