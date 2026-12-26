# proposal-engine

Proposals as data. Each proposal is a JSON document rendered through Jinja2 templates into a
self-contained HTML page and a PDF. Every figure (phase hours, weeks, milestone payments, monthly
retainers, first-year totals) is computed from the document's own line items, so the summary, the
plan and the price can never disagree.

The PDF is a build artifact. The document and the templates are the truth.

The bundled example renders this sheet:

![The demo proposal](docs/demo.png)

## The version line is a git ref

Every sheet carries a stamp like `v1a2b3c4-acme-2027-01`: a hash of the resolved document, the
renderer, the assets and only the templates that document loads. A change to one document type's
template never re-stamps a proposal that doesn't use it.

Pass `--commit` and the stamp also becomes a git tag. The engine commits your project's
`documents/`, `templates/`, `assets/`, `services/` and `engine/`, nothing else, and tags that
commit with the exact line, so

    git checkout v1a2b3c4-acme-2027-01

brings back the source of any sheet you ever sent. It only does this when `--root` is the top of
its own git repo, so it never commits into a repo that holds more than your proposals. If the
commit fails (a hook, signing, no `user.email`), it stops with git's error and tags nothing.

## Layout

The engine holds no client data. To start your own, make a private repo, add this one as a
submodule at `engine/`, and copy `example/` beside it:

    your-proposals/            (private)
      engine/                  (this repo, as a submodule)
      documents/<id>.json      one per proposal
      templates/<type>.html.j2 layout + boilerplate; <type> is the document's "document" field
      assets/                  images, available in templates as assets.<file stem> (data: URIs)
      services/book.tsv        optional book of repeatable, fixed-hour services
      out/                     build artifacts (ignore it in git)
      .commit-trailer          optional lines appended to every auto-commit message

The project root is `--root DIR` (or `--root=DIR`), else `$PROPOSALS_ROOT`, else the directory that
contains `engine/`. With none of those, the tools stop and say so.

## Tools

| | |
|---|---|
| `render.py <id> [--pdf] [--commit]` | render `out/<id>.html` (and `.pdf` via headless Chrome) and stamp it; `--commit` also commits and tags it |
| `bites.py <id> [label] [--no-pdf]` | internal sheet: every line of a fixed-price proposal priced on its own at the hourly rate |
| `heatmap.py <pdf> <segs.json> <scores.json> <out.pdf>` | paint per-sentence review scores onto a PDF. `segs.json` is `[{"id","page","text"}]`, `scores.json` is `{"overall":{"verdict","confidence"},"scores":[{"id","score","why"}]}`, scores 0-3 (or 0-100 with `"scale": "0-100"`) |
| `services/score.py [--project X]` | score delivered work against the services book |

## Document types

- **fixed**: one price paid in equal milestones, one per phase. Lines carry hours (`"h"`, default one
  block), optional lines (`"opt": true`) sort last, add-on phases (`"addon": true`) are priced on their
  own, `extras` are priced at `hourly_rate`.
- **retainer** (any other type name using `tiers`): monthly minimum-hour tiers; build months and the
  first-year total are computed from the hours and the upkeep each month carries.

## The services book

`services/book.tsv` lists repeatable services with a done-when test and fixed hours. A line that
names a book id (`"book": "KICK"`) renders as a book service (templates can show it solid); anything
else is custom. Remove a service by deleting its row and adding its id to `services/removed.txt`;
lines that still use it render as custom. An unknown id stops the render.
`services/scorecard.tsv` logs each delivery's estimated and actual hours; `score.py` reports accuracy
and flags services to re-price.

## Try it

    pip install jinja2 pymupdf
    python3 render.py demo-fixed --root example --pdf
    python3 bites.py demo-fixed --root example
    python3 services/score.py --root example

The output lands in `example/out/`. None of these commands touch git.

PDFs need Chrome or Chromium. The engine looks for `$CHROME`, then `google-chrome`, `chromium` and
`chrome` on the PATH, then the usual install folders on macOS and Windows. If it can't find one,
set `CHROME` to the browser's path, or leave out `--pdf` and open the HTML.

## License

MIT
