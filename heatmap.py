#!/usr/bin/env python3
"""AI-tell heat map: paint a reviewer's per-sentence AI scores onto the real proposal PDF.
Usage: heatmap.py <proposal.pdf> <segs.json> <scores.json> <out.pdf>
segs.json = [{"id","page","text"}] (split from the same PDF); scores.json = {"overall":{...},"scores":[{"id","score","why"}]}.
Scores 0-3: 1 pale yellow, 2 orange, 3 red. Or {"scale": "0-100"}: coloured by z-score against the
document's own mean (+0.5 sd pale yellow .. +2.5 sd red). Reasons go in hover notes; page 1 gets a legend."""
import json, sys
if len(sys.argv) < 5:
    sys.exit(__doc__)
import pymupdf  # pip install pymupdf

pdf, segs_p, scores_p, out = sys.argv[1:5]
doc = pymupdf.open(pdf)
segs = {s["id"]: s for s in json.load(open(segs_p, encoding="utf-8"))}
res = json.load(open(scores_p, encoding="utf-8"))
COL = {1: (1, 0.95, 0.55), 2: (1, 0.72, 0.35), 3: (1, 0.45, 0.45)}
BELL = res.get("scale") == "0-100"  # fine scale, colored by z-score against the document's own bell curve
if BELL:
    import statistics
    vals = [s["score"] for s in res["scores"]]
    MU, SD = statistics.mean(vals), statistics.pstdev(vals) or 1
def colour(v):
    if not BELL:
        return COL.get(v) if v >= 1 else None
    z = (v - MU) / SD
    if z < 0.5:
        return None
    t = min(1.0, (z - 0.5) / 2.0)          # z 0.5 = pale yellow ... z 2.5+ = red
    return (1, 0.95 - 0.55 * t, 0.55 - 0.15 * t)
missed = []
for sc in res["scores"]:
    if sc["id"] not in segs or colour(sc["score"]) is None:
        continue
    seg = segs[sc["id"]]
    page = doc[seg["page"] - 1]
    words = seg["text"].split()
    quads = page.search_for(seg["text"], quads=True)
    if not quads:  # long or wrapped sentence: mark its first and last few words
        quads = page.search_for(" ".join(words[:6]), quads=True) + page.search_for(" ".join(words[-5:]), quads=True)
        if quads and len(words) > 11:  # fill the lines between with the block's text lines
            ys = [q.rect.y0 for q in quads]
            for blk in page.get_text("dict")["blocks"]:
                for ln in blk.get("lines", []):
                    r = pymupdf.Rect(ln["bbox"])
                    if min(ys) < r.y0 < max(ys) and any(abs(r.x0 - q.rect.x0) < 60 for q in quads):
                        quads.append(r.quad)
    if not quads:
        missed.append(sc["id"])
        continue
    a = page.add_highlight_annot(quads)
    a.set_colors(stroke=colour(sc["score"]))
    if sc.get("why"):
        a.set_info(content=(f'{sc["score"]}/100, z {(sc["score"]-MU)/SD:+.1f}: ' if BELL else f'{sc["score"]}/3: ') + sc["why"])
    a.update()
p1 = doc[0]
o = res["overall"]
legend = (f'scores 0-100, mean {MU:.0f}, sd {SD:.0f}; marked from +0.5 sd (pale yellow) to +2.5 sd (red)' if BELL else 'yellow = mild, orange = clear, red = strong tell')
p1.insert_text((40, 22), f'AI heat map (blind reviewer): {o["verdict"]}, {o["confidence"]}%.  {legend}.  Hover a mark for the reason.',
               fontsize=7.5, color=(0.6, 0, 0))
doc.save(out)
print(out, "missed segments:", missed)
