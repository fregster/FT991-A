# ADR 0010: Browser build page: the same Python build, run locally in the browser

- Status: proposed
- Date: 2026-12-04

## Context

ADR 0008 makes the user build their image on their own PC with
`ft991a release build`. That needs Python 3.12+, a terminal and a wheel install. For many
FT-991A owners that is the hardest step of the whole process, harder than flashing with
Yaesu's updater.

A static web page that does the build is more portable. It needs no install, runs on any
desktop OS, and can be hosted (GitHub Pages) or served from a clone. Other projects
already do this: SQ9PD's FTX-1 mod ships a browser patcher next to its Python one, and
checks that the two produce byte-identical output. That repository has no licence, so we
take the idea only, and none of its code or data.

The constraints from earlier decisions still apply:

- **No firmware leaves the user's machine, and none is in the page** (ADR 0001, rule 1).
  The user supplies the stock file; the page carries only our tool and our patch sets.
- **One implementation.** The build is covered by the quality gates (ADR 0002, 0003):
  mypy --strict, 100 % branch coverage, mutation testing and golden tests against the
  real stock files. A second implementation would sit outside all of that.
- **Byte identity** (ADR 0008): the user gets exactly the bench-tested image and is told
  so before flashing.

The tool is pure Python and standard-library only, and the build entry point is already a
pure function: `release.build_product(bundle_zip, name, stock) -> BuildResult` takes bytes
and returns bytes. It refuses a wrong stock file, a patch set with the wrong hash and an
output whose SHA-256 is not the released `output_sha256`.

### Options

1. **Run the real package in Pyodide** (CPython compiled to WebAssembly). The page loads
   our wheel into Pyodide and calls `build_product`. JavaScript is glue only: file
   pickers, a product list, the call, and a download link. Cost: a runtime download of
   several megabytes, and a pinned third-party runtime to keep current.
2. **Reimplement the build in JavaScript.** Small and fast to load, but it duplicates the
   three codecs (`.SFL`, DSP `.dat`, TFT), patch-set parsing, typed values and generated
   TFT images, all outside the gates. Every change would have to be made twice, and drift
   would be caught only by a cross-check.
3. **Precompute a copy/add delta per product** from stock file to released file, and ship
   a tiny JavaScript applier. No duplication and no runtime, but it only covers released
   products, not "build from a clone". The delta's "add" runs are generated from
   firmware, so proving that they never contain Yaesu bytes needs a new guard check that
   only runs where the firmware is.

## Decision

**Option 1: a static page that runs the published `ft991a` wheel in Pyodide.** No build
logic is written in JavaScript.

### The page

- Lives in `web/` (HTML, CSS and one hand-written JavaScript module, no framework, no npm
  dependencies, no build step).
- Flow: pick a release bundle (preloaded on the hosted page), pick a product, choose the
  stock file, Build. The page shows the expected and actual SHA-256 of the stock file and
  the result, the product's README and `SAFETY.md` notes (for example extended TX), and
  offers the image for download only when `build_product` returns.
- It calls into Python and nothing else: errors are the tool's own `Ft991aError` messages,
  shown verbatim.
- The wheel is loaded by unpacking it into Pyodide's file system. No micropip and no PyPI
  access at run time.
- It never flashes, never talks to the radio and never sends CAT. Flashing stays with
  Yaesu's updater and the bench procedure's flash steps (ADR 0008).

### Privacy and supply chain

- **Files stay local.** The page makes no network requests after it loads: no analytics,
  no fonts, no CDNs. A Content-Security-Policy restricts `connect-src` and `script-src` to
  `'self'` (plus whatever WebAssembly compilation Pyodide needs, confirmed in the spike).
- **Pyodide is self-hosted, not committed.** The Pages workflow downloads one pinned
  Pyodide release, checks its SHA-256 and deploys it beside the page. It is never added
  to the repository, in line with "never vendor toolchains into the repo". Running it in
  the user's browser is not "executing a vendor binary" in ADR 0001's sense: it is a
  Python runtime, like the CPython a user installs today, and it never sees anything but
  our wheel, our bundle and the user's own stock file.
- Pyodide's Python version must satisfy `requires-python`. Dependabot or an equivalent
  check keeps the pin current.

### Two ways to use it

- **Hosted:** a release workflow deploys `web/`, Pyodide, the release wheel and the
  release bundle to GitHub Pages at each version tag. The hosted page offers released
  (bench-passed) products only, exactly as ADR 0008.
- **From a clone:** `ft991a web serve` (or a short documented script) builds the wheel and
  a bundle from the working tree, stages them with the page and serves them on
  `127.0.0.1`. WebAssembly does not load from `file://`, so a local server is needed.
  Products without a passing bench log appear only in an **advanced mode** view (see
  below).

### Advanced mode (untested products)

- Off by default, and offered only in clone mode. The hosted page never carries
  untested products.
- Turning it on lists products without a passing bench log, each marked
  "not bench-tested".
- Building one needs an explicit acknowledgment: the user ticks a box stating that the
  image has not been bench-tested, that they flash it at their own risk, and that the way
  back is the official Yaesu file through Yaesu's updater. The tick applies to that one
  build, and is not remembered.
- The image is still checked against its `output_sha256`, so the user gets the image the
  repository describes, just not one the maintainer has flashed. The download's file name
  carries an `UNTESTED` marker.

### Why the output can be trusted

`build_product` already refuses any output whose SHA-256 is not the released
`output_sha256`. A fault in Pyodide, a browser or the page therefore cannot yield a
different image that the page accepts: the user sees the refusal, not a bad image.

### Tests and gates

- A CI test builds every released product in a headless browser (Playwright) from the
  real stock files and checks that the browser's output equals the CPython output
  byte for byte. It runs where the golden tests run, since it needs firmware.
- The JavaScript is linted and kept to glue (no parsing, hashing or patching). The page
  passes the firmware guard like any other file.
- zizmor and actionlint cover the new Pages workflow.

## Consequences

- One build implementation stays under the gates; the page is a thin shell around it.
- Non-developers can build and verify an image without installing anything, and the
  hosted page gives the project a simple front door.
- First load costs several megabytes (Pyodide). Browsers cache it afterwards.
- A new third-party runtime (Pyodide) enters the supply chain, pinned and hash-checked
  at deploy time.
- The Pages workflow and `web/` are new shared paths; WS9 owns them.
- Everything ADR 0008 guarantees still holds: the user can only get a bench-tested,
  byte-identical image on the hosted page.

## Open questions for the maintainer

1. Accept option 1 (Pyodide), or prefer option 3 (precomputed deltas, no runtime, released
   products only)?
2. Is Playwright acceptable as a dev dependency for the browser byte-identity test?

## Decisions taken with this ADR (maintainer, 2026-12-04)

- **Hosting:** GitHub Pages on this repository. Pages is free for public repositories.
  GitHub's documented limits are 1 GB per published site and a soft 100 GB per month of
  bandwidth. The deploy carries only Pyodide's core runtime and our files, not the full
  Pyodide package distribution.
- **Untested products:** allowed in clone mode only, behind the advanced mode view and a
  per-build acknowledgment (see "Advanced mode").
