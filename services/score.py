#!/usr/bin/env python3
"""Score delivered work against the services book.

book.tsv      = the fixed time + price for each service (THE estimate; one truth)
scorecard.tsv = one row per delivery: date, service_id, project, est_hours, actual_hours, done_when_met (y/n), note

Per service:  deliveries, average actual, accuracy (estimate / actual: 1.0 = on the nose, below 1 = we ran over),
hit rate (within +/-25% AND the done-when was met). Three or more deliveries averaging >25% off = RE-PRICE.
Usage: score.py [--project CODE] [--root DIR]   (reads ROOT/services/, ROOT resolved like render.py)
"""
import csv, sys, os
from collections import defaultdict

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from render import ROOT
here = str(ROOT / "services")
with open(os.path.join(here, "book.tsv"), encoding="utf-8") as f:
    book = {r["id"]: r for r in csv.DictReader(f, delimiter="\t")}
with open(os.path.join(here, "scorecard.tsv"), encoding="utf-8") as f:
    rows = list(csv.DictReader(f, delimiter="\t"))
if "--project" in sys.argv:
    p = sys.argv[sys.argv.index("--project") + 1]
    rows = [r for r in rows if r["project"] == p]

unknown = sorted({r["service_id"] for r in rows} - set(book))
by = defaultdict(list)
for r in rows:
    by[r["service_id"]].append(r)

if not rows:
    print("No deliveries scored yet."); sys.exit(0)

# y/n is one bit, so every "n" must name the done-when clause that failed.
bad = [r for r in rows if r["done_when_met"].strip().lower().startswith("n") and not r["note"].strip()]
if bad:
    for r in bad:
        print(f"REFUSED: {r['date']} {r['service_id']} {r['project']}: done_when_met = n with no note naming the failed clause")
    sys.exit(1)

tot_est = tot_act = hits = scored = 0
noest = []
print(f"{'id':12} {'n':>3} {'book h':>7} {'avg act':>8} {'accuracy':>9} {'hit':>5}  flag")
for sid in sorted(by):
    # Only deliveries with actual hours are scored, and each one against the hours QUOTED for it
    # (its own est_hours), so re-pricing the book later never rewrites old scores.
    book_h = float(book[sid]["hours"]) if sid in book and book[sid]["hours"].strip() else 0.0
    done = [r for r in by[sid] if r["actual_hours"].strip() and float(r["actual_hours"]) > 0]
    # no quoted hours and none in the book = nothing to score against: a logging error, listed below
    if any(not r["est_hours"].strip() for r in done) and not book_h:
        noest.append(sid)
    done = [r for r in done if r["est_hours"].strip() or book_h]
    if not done:
        continue
    ests = [float(r["est_hours"]) if r["est_hours"].strip() else book_h for r in done]
    acts = [float(r["actual_hours"]) for r in done]
    avg = sum(acts) / len(acts)
    acc = sum(ests) / sum(acts)
    hit = sum(1 for r, e, a in zip(done, ests, acts)
              if 0.75 <= e / a <= 1.25 and r["done_when_met"].strip().lower().startswith("y"))
    flag = "RE-PRICE" if len(acts) >= 3 and not 0.75 <= acc <= 1.25 else ""
    print(f"{sid:12} {len(acts):>3} {book_h:>7.1f} {avg:>8.1f} {acc:>9.2f} {hit:>2}/{len(acts):<2}  {flag}")
    tot_est += sum(ests); tot_act += sum(acts); hits += hit; scored += len(acts)
n = sum(len(v) for v in by.values())
if noest:
    print("No estimate (not scored, logging error):", ", ".join(sorted(set(noest))))
if not scored:
    print("No deliveries with actual hours yet."); sys.exit(0)
print(f"\nOverall: {scored} scored of {n} logged, quoted {tot_est:.0f} h, actual {tot_act:.0f} h, "
      f"accuracy {tot_est / tot_act:.2f}, hit rate {hits}/{scored}")
if unknown:
    print("Not in the book yet:", ", ".join(unknown))
