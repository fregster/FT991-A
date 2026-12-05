# WS9: ADR 0011, browser build page

- In review: ADR 0011 (accepted by the maintainer, 2026-12-04). A static page in `web/`
  runs the published wheel in Pyodide and calls `release.build_product`. It is hosted on
  GitHub Pages for released products only, with clone mode behind an advanced view for
  untested products, and a Playwright byte-identity test.
- Next: the `web/` page, the Pages workflow with a pinned and hash-checked Pyodide, and
  the Playwright test, each in its own PR.
- Blocked: nothing.
