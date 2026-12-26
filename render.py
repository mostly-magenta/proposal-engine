#!/usr/bin/env python3
"""proposal-engine renderer.

A project ROOT holds the private parts; the engine holds none:
  ROOT/documents/<id>.json   the proposal's data: words, phases, rates. One truth per proposal.
  ROOT/templates/*.j2        layout + boilerplate (Jinja2)
  ROOT/assets/*              images embedded into the page (as data: URIs, by file stem)
  ROOT/services/book.tsv     optional book of repeatable services (+ removed.txt)
  ROOT/out/                  build artifacts (HTML, PDF): never the truth

render.py <id> [--pdf] [--commit] [--root DIR] -> ROOT/out/<id>.html, stamped v<hash>-<id>.
ROOT = --root DIR (or --root=DIR), else $PROPOSALS_ROOT, else the directory that contains this
engine when the engine is mounted as engine/ inside a project (submodule use). Anything else refuses.

Every number (phase hours, months, costs, first-year total) is COMPUTED from the document's
items and rate tiers, so the summary, plan and rates table can never disagree.
With --commit, and only when ROOT is the top of a git repo, each new version is committed and
tagged with its version line, so `git checkout v<hash>-<id>` brings back the source of any sheet.
"""
import base64, hashlib, json, math, os, shutil, subprocess, sys
from datetime import date
from pathlib import Path

ENGINE = Path(__file__).resolve().parent
UTF8 = {"encoding": "utf-8"}                         # never the platform default (cp1252 on Windows)


def root_flag():
    """The value of --root DIR or --root=DIR, or None."""
    for n, a in enumerate(sys.argv):
        if a == "--root":
            if n + 1 >= len(sys.argv):
                sys.exit("--root needs a directory")
            return sys.argv[n + 1]
        if a.startswith("--root="):
            return a.split("=", 1)[1]
    return None


def find_root():
    if root_flag():
        return Path(root_flag()).resolve()
    if os.environ.get("PROPOSALS_ROOT"):
        return Path(os.environ["PROPOSALS_ROOT"]).resolve()
    if ENGINE.name == "engine" and (ENGINE.parent / "documents").is_dir():
        return ENGINE.parent
    sys.exit("no project root: pass --root DIR, set $PROPOSALS_ROOT, or mount this engine as engine/ "
             "inside a project that has a documents/ folder")


def plain_args():
    """Arguments that are neither flags nor the value of --root, in order."""
    skip = sys.argv.index("--root") + 1 if "--root" in sys.argv else -1
    return [a for n, a in enumerate(sys.argv[1:], 1) if n != skip and not a.startswith("--")]


def doc_arg():
    """The first plain argument: the document id."""
    args = plain_args()
    if not args:
        sys.exit("usage: render.py <id> [--pdf] [--commit] [--root DIR]")
    return args[0]


def find_chrome():
    """Headless Chrome: $CHROME, else a known name on PATH, else the usual install paths."""
    if os.environ.get("CHROME"):
        return os.environ["CHROME"]
    for name in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "chrome", "msedge"):
        if shutil.which(name):
            return shutil.which(name)
    local = os.environ.get("LOCALAPPDATA", "")
    for p in ("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
              "/Applications/Chromium.app/Contents/MacOS/Chromium",
              "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
              r"C:\Program Files\Google\Chrome\Application\chrome.exe",
              r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
              local and os.path.join(local, r"Google\Chrome\Application\chrome.exe"),   # per-user install
              r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",          # on every Windows
              r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"):
        if p and Path(p).exists():
            return p
    return None


def print_pdf(html_path, pdf):
    """Print an HTML file to PDF with headless Chrome. Exits non-zero, with Chrome's own error,
    unless a fresh, non-empty PDF exists afterwards; an old PDF is removed first so it can never
    pass for a new one."""
    chrome = find_chrome()
    if not chrome:
        sys.exit("PDF NOT MADE: no Chrome found. Set $CHROME to the Chrome or Chromium binary.")
    pdf.unlink(missing_ok=True)
    import tempfile
    # a throwaway profile, so a print never touches the user's own browser profile or open windows
    with tempfile.TemporaryDirectory(prefix="proposal-engine-chrome-") as profile:
        try:
            r = subprocess.run([chrome, "--headless=new", "--disable-gpu", "--no-pdf-header-footer",
                                f"--user-data-dir={profile}", f"--print-to-pdf={pdf}", html_path.as_uri()],
                               capture_output=True, text=True, timeout=60)
            err = (r.stderr or "").strip() or f"Chrome exited {r.returncode} and printed nothing ({chrome})"
        except subprocess.TimeoutExpired:
            err = "Chrome did not finish within 60 s"
    if not pdf.exists() or pdf.stat().st_mtime < html_path.stat().st_mtime or pdf.stat().st_size == 0:
        sys.exit(f"PDF NOT MADE: {pdf}\n" + "\n".join(err.splitlines()[-15:]))
    return pdf


ROOT = find_root()


MIME = {".svg": "image/svg+xml", ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif"}


def data_uri(f):
    return f"data:{MIME.get(f.suffix.lower(), 'application/octet-stream')};base64," + base64.b64encode(f.read_bytes()).decode()


BINARY = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico", ".pdf", ".woff", ".woff2", ".ttf", ".otf"}


def stamp_bytes(f):
    """What the stamp hashes for a file: text with CRLF read as LF, so a Windows checkout of the
    same source stamps the same sheet; binary files exactly as they are."""
    b = f.read_bytes()
    return b if f.suffix.lower() in BINARY else b.replace(b"\r\n", b"\n")


def money(n):
    return f"${n:,.0f}"


def compute(d):
    """Derive every figure from the document's items and tiers."""
    blk = d["block_hours"]
    end = d["phase_end_items"]                     # methodology lines every phase ends with
    total = 0
    for ph in d["phases"]:
        norm = []
        for i in ph["items"]:
            if isinstance(i, dict) and "group" in i:   # one bold label, a line per 2 h block under it
                norm += [dict(x, g=i["group"]) if isinstance(x, dict) else {"t": x, "opt": False, "g": i["group"]} for x in i["items"]]
            else:
                norm.append(i if isinstance(i, dict) else {"t": i, "opt": False})
        # urgency order is the document's order; optional (*) items go after the required ones
        ph["all_items"] = ([i for i in norm if not i.get("opt")] + [i for i in norm if i.get("opt")]
                           + [{"t": ph.get("end_rename", {}).get(e, e), "book": d.get("phase_end_book")} for e in end if e not in ph.get("skip_end", [])])
        ph["hours"] = blk * sum(i.get("blocks", 1) for i in ph["all_items"])
        if d.get("end_as_note"):
            # closing lines counted in the hours but shown as one sentence under the phase header
            ends = [ph.get("end_rename", {}).get(e, e) for e in end if e not in ph.get("skip_end", [])]
            ph["end_note"] = ends
            ph["all_items"] = ph["all_items"][:len(ph["all_items"]) - len(ends)]
        rows = []                                    # display rows: a group is one row
        for i in ph["all_items"]:
            if i.get("g") and rows and rows[-1].get("group") == i["g"]:
                rows[-1]["items"].append(i)
            elif i.get("g"):
                rows.append({"group": i["g"], "items": [i]})
            else:
                rows.append(i)
        ph["rows"] = rows
        total += ph["hours"]
        ph["cum"] = total
    tiers = d["tiers"]
    upkeep = d["upkeep_hours"]
    for t in tiers:
        t["monthly"] = t["min_hours"] * t["rate"]
        build_rate = t["min_hours"] - upkeep
        if t["min_hours"] and build_rate > 0:
            t["build_months"] = math.ceil(total / build_rate)
            t["build_cost"] = t["build_months"] * t["monthly"]
        else:
            t["build_months"] = None
    primary = next(t for t in tiers if t["key"] == d["primary_tier"])
    for ph in d["phases"]:
        ph["done_month"] = math.ceil(ph["cum"] / (primary["min_hours"] - upkeep))
    after = next(t for t in tiers if t["key"] == d["after_build_tier"])
    rest = 12 - primary["build_months"]
    subs_low = sum(s.get("year_low", 0) for s in d["subscriptions"])
    subs_high = sum(s.get("year_high", s.get("year_low", 0)) for s in d["subscriptions"])
    after_month = d["after_build_hours"] * after["rate"]
    year = {
        "build_months": primary["build_months"], "build_cost": primary["build_cost"],
        "rest_months": rest, "after_hours": d["after_build_hours"], "after_rate": after["rate"],
        "after_month": after_month, "after_cost": rest * after_month,
        "subs_low": subs_low, "subs_high": subs_high,
    }
    year["low"] = year["build_cost"] + year["after_cost"] + subs_low
    year["high"] = year["build_cost"] + year["after_cost"] + subs_high
    d["calc"] = {"total": total, "primary": primary, "tiers": tiers, "year": year,
                 "phase_by_key": {ph["key"]: ph for ph in d["phases"]},
                 # how many lines are more than one block, so the footnote can never go stale
                 "multi_block": sum(1 for ph in d["phases"] for i in ph["all_items"] if i.get("blocks", 1) > 1)}
    return d


def compute_fixed(d):
    """Fixed-price variant: one price, paid in equal milestones, one per phase."""
    blk = d["block_hours"]
    end = d["phase_end_items"]
    total, week = 0, 0
    pr = d["pricing"]
    core = [p for p in d["phases"] if not p.get("addon")]
    share = pr["price"] / len(core)
    for ph in d["phases"]:
        norm = [i if isinstance(i, dict) else {"t": i, "opt": False} for i in ph["items"]]
        ph["all_items"] = ([i for i in norm if not i.get("opt")] + [i for i in norm if i.get("opt")]
                           + [{"t": e, "book": d.get("phase_end_book")} for e in end if e not in ph.get("skip_end", [])])
        for i in ph["all_items"]:
            i.setdefault("h", blk)  # per-line hours; a line without "h" is one block
        ph["hours"] = sum(i["h"] for i in ph["all_items"])
        if ph.get("addon"):
            # optional add-on phase: its own price, after the core phases, outside the core totals
            ph["payment"] = ph["price"]
            ph["per_hour"] = ph["price"] / ph["hours"]
            ph["when"] = f"+{ph['weeks']} week" + ("s" if ph["weeks"] > 1 else "")
            continue
        total += ph["hours"]
        first, week = week + 1, week + ph["weeks"]
        ph["when"] = f"Week {first}" if first == week else f"Weeks {first}\u2013{week}"
        ph["payment"] = share
    discount = pr["price"] * pr["equity_discount_pct"] / 100
    d["calc"] = {"total": total, "weeks": week, "price": pr["price"],
                 "equity_cash": pr["price"] - discount, "equity_discount": discount,
                 "equity_value": discount * pr["equity_multiple"],
                 "per_hour": pr["price"] / total, "per_week": total / week,
                 "core_count": len(core), "share": share,
                 "has_opt": any(i.get("opt") for p in d["phases"] for i in p["all_items"]),
                 "addons": [p for p in d["phases"] if p.get("addon")]}
    if d.get("extras"):
        # optional extras: priced at the hourly rate from their own hours, never typed twice
        for x in d["extras"]:
            x["price"] = x["h"] * d["hourly_rate"]
        d["calc"]["extras_h"] = sum(x["h"] for x in d["extras"])
        d["calc"]["extras_price"] = sum(x["price"] for x in d["extras"])
    return d


def check_book(d):
    """A task line is SOLID if it is a book service ("book": id), HOLLOW if custom.
    A service removed from the book renders hollow: its id is listed in services/removed.txt.
    An id in neither file is a typo and stops the render."""
    import csv
    if not (ROOT / "services" / "book.tsv").exists():
        return
    with open(ROOT / "services" / "book.tsv", **UTF8) as f:
        ids = {r["id"] for r in csv.DictReader(f, delimiter="\t")}
    rpath = ROOT / "services" / "removed.txt"
    if not rpath.exists():
        sys.exit(f"missing {rpath}: create it (it may hold only # comment lines)")
    removed = {l.strip() for l in rpath.read_text(**UTF8).splitlines() if l.strip() and not l.strip().startswith("#")}
    def one(x, where):
        bid = x.get("book")
        if not bid or bid in ids:
            return
        if bid in removed:
            x["book"] = None
        else:
            sys.exit(f"unknown book id {bid!r} (not in book.tsv or removed.txt) on: {where}")
    for ph in d["phases"]:
        for i in ph["items"]:
            for x in (i["items"] if isinstance(i, dict) and "group" in i else [i]):
                if isinstance(x, dict):
                    one(x, x["t"])
    if d.get("phase_end_book"):
        holder = {"book": d["phase_end_book"]}
        one(holder, "phase_end_book")
        d["phase_end_book"] = holder["book"]
    # "solid_shared_with": [doc ids] = only services this document shares with
    # those documents stay solid; every other line renders hollow. The other document's name
    # never reaches the output (only its book ids are read).
    # A sent proposal must not change when ANOTHER document changes, so a document can
    # freeze its solid set with "solid_ids" (wins over solid_shared_with).
    others = d.get("solid_shared_with")
    frozen = d.get("solid_ids")
    if others or frozen is not None:
        import re
        shared = set(frozen or [])
        for o in ([] if frozen is not None else others):
            shared |= set(re.findall(r'"book":\s*"([A-Za-z0-9-]+)"', (ROOT / "documents" / f"{o}.json").read_text(**UTF8)))
        for ph in d["phases"]:
            for i in ph["items"]:
                for x in (i["items"] if isinstance(i, dict) and "group" in i else [i]):
                    if isinstance(x, dict) and x.get("book") and x["book"] not in shared:
                        x["book"] = None


def main():
    from jinja2 import Environment, FileSystemLoader, StrictUndefined
    doc_id = doc_arg()
    (ROOT / "out").mkdir(exist_ok=True)
    src = ROOT / "documents" / f"{doc_id}.json"
    if not src.exists():
        sys.exit(f"no document {src}")
    d = json.loads(src.read_text(**UTF8))
    check_book(d)
    d = compute_fixed(d) if d["document"] == "fixed" else compute(d)
    # Stamp = the document + render.py + assets + ONLY the templates this document actually loads,
    # so a change to another document type's template never re-stamps a signed-off proposal.
    used = set()
    class Tracking(FileSystemLoader):
        def get_source(self, environment, template):
            src_, fn, up = super().get_source(environment, template)
            used.add(fn)
            return src_, fn, up
    env = Environment(loader=Tracking(ROOT / "templates"), undefined=StrictUndefined,
                      trim_blocks=True, lstrip_blocks=True, autoescape=False)
    env.filters["money"] = money
    env.get_template(f"{d['document']}.html.j2")          # loads the main template...
    probe = dict(d, version="0000000", document_id=doc_id, rendered="",
                 assets={f.stem: "" for f in ((ROOT / "assets").glob("*") if (ROOT / "assets").is_dir() else [])})
    env.get_template(f"{d['document']}.html.j2").render(**probe)   # ...and every include it pulls in
    h = hashlib.sha256()
    # the document as RESOLVED by check_book (a removed id = None), so a dot that flips also moves the stamp,
    # while book edits this proposal doesn't use never do
    h.update(json.dumps(d, sort_keys=True, default=str).encode())
    assets = sorted((ROOT / "assets").glob("*")) if (ROOT / "assets").is_dir() else []
    for f in sorted([Path(__file__), *assets, *map(Path, used)]):
        h.update(stamp_bytes(f))
    stamped = set(used)
    d["version"] = h.hexdigest()[:7]
    d["document_id"] = doc_id
    today = date.today()
    d["rendered"] = f"{today:%B} {today.day}, {today:%Y}"   # no %-d: it raises on Windows
    d["assets"] = {f.stem: data_uri(f) for f in assets}
    html = env.get_template(f"{d['document']}.html.j2").render(**d)
    # Any template loaded by the real render but not by the stamping probe escaped the stamp. Refuse.
    late = sorted(set(used) - stamped)
    if late:
        sys.exit("a template loaded after stamping (it would change the output without changing the stamp): "
                 + ", ".join(Path(x).name for x in late))
    out = ROOT / "out" / f"{doc_id}.html"
    out.parent.mkdir(exist_ok=True)              # out/ is not in git: a fresh checkout has none
    out.write_text(html, **UTF8)
    print(out, f"v{d['version']}", f"total {d['calc']['total']} h")
    if "--pdf" in sys.argv:
        print(print_pdf(out, out.with_suffix(".pdf")))
    if "--commit" in sys.argv:
        git_ref(f"v{d['version']}-{doc_id}")


def git_ref(tag):
    """The version line on the sheet is a git ref: commit the project's source if it changed and
    tag that commit with the sheet's exact version line, so `git checkout v1a2b3c4-<id>` brings it
    back. Only on --commit, only when ROOT is the top of its own git repo (never a folder inside
    someone else's repo, such as this engine's example/), and only ROOT's own files outside out/
    are staged. A commit that fails (a hook, signing, no user.email) stops here and is never tagged."""
    g = lambda *a: subprocess.run(["git", "-C", str(ROOT), *a], capture_output=True, text=True)
    top = g("rev-parse", "--show-toplevel")
    if top.returncode:
        sys.exit(f"--commit: {ROOT} is not in a git repo")
    if Path(top.stdout.strip()).resolve() != ROOT:
        sys.exit(f"--commit: {ROOT} is not the top of its git repo ({top.stdout.strip()}); "
                 "refusing to commit into a repo that holds more than this project")
    if g("rev-parse", "-q", "--verify", f"refs/tags/{tag}").returncode == 0:
        print(f"git: {tag} already tagged")
        return
    paths = ["documents", "templates", "assets", "services", "engine"]
    paths = [p for p in paths if (ROOT / p).exists()]
    if not paths:
        sys.exit("--commit: nothing to commit (no documents/, templates/, assets/, services/ or engine/)")
    a = g("add", "-A", "--", *paths)
    if a.returncode:
        sys.exit(f"git add failed: {a.stderr.strip()}")
    if g("diff", "--cached", "--quiet", "--", *paths).returncode:
        trailer = ROOT / ".commit-trailer"            # optional lines appended to each auto-commit
        msg = tag + ("\n\n" + trailer.read_text(**UTF8).strip() if trailer.exists() else "")
        c = g("commit", "-q", "-m", msg, "--", *paths)
        if c.returncode:
            sys.exit(f"git commit failed, so {tag} was NOT tagged:\n{(c.stderr or c.stdout).strip()}")
    r = g("tag", tag)
    if r.returncode:
        sys.exit(f"git: tag failed: {r.stderr.strip()}")
    print(f"git: committed and tagged {tag}")


if __name__ == "__main__":
    main()
