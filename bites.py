#!/usr/bin/env python3
"""Small-bites sheet (internal, never sent): every line of a fixed-price proposal priced as its
own paid bite at the hourly rate, so the project can be sold piece by piece.
Reads the same document JSON render.py uses; numbers come from the lines' own hours.
Optional ROOT/documents/<id>.crib.json {"alerts": [...]} prints red reminders at the top.
Run: bites.py <id> [version-label] [--root DIR] [--no-pdf]  -> ROOT/out/<id>-bites.html + .pdf"""
import json, sys, html
from pathlib import Path
import render

ROOT = render.ROOT
UTF8 = render.UTF8
doc_id = render.doc_arg()
label = render.plain_args()[1:]
src = ROOT / "documents" / f"{doc_id}.json"
if not src.exists():
    sys.exit(f"no document {src}")
d = json.loads(src.read_text(**UTF8))
d = render.compute_fixed(d)
rate = d["hourly_rate"]
rows, cum = [], 0
for n, ph in enumerate(d["phases"], 1):
    rows.append(f'<tr class="ph"><td colspan="5">Phase {n}: {html.escape(ph["name"])} ({ph["when"]}), {ph["hours"]} h</td></tr>')
    for i in ph["all_items"]:
        cum += i["h"]
        tag = "phase end" if i["t"] in d["phase_end_items"] else ""
        rows.append(f'<tr><td>{html.escape(i["t"])}</td><td>{tag}</td><td>{i["h"]}</td>'
                    f'<td>${i["h"]*rate:,.0f}</td><td>${cum*rate:,.0f}</td></tr>')
core_list = cum * rate
if d.get("extras"):
    rows.append(f'<tr class="ph"><td colspan="5">Extras (each already a bite; {d["calc"]["extras_h"]} h)</td></tr>')
    for x in d["extras"]:
        cum += x["h"]
        rows.append(f'<tr><td><b>{html.escape(x["name"])}</b>: {html.escape(x["text"])}</td><td>extra</td><td>{x["h"]}</td>'
                    f'<td>${x["price"]:,.0f}</td><td>${cum*rate:,.0f}</td></tr>')
extras_line = (f'Extras: {d["calc"]["extras_h"]} h = ${d["calc"]["extras_price"]:,.0f}.' if d.get("extras") else "")
_cp = ROOT / "documents" / f"{doc_id}.crib.json"
alerts = "".join(f'<p class="alert">{html.escape(a)}</p>' for a in (json.loads(_cp.read_text(**UTF8))["alerts"] if _cp.exists() else []))
page = f"""<!DOCTYPE html><html><head><meta charset="utf-8"><title>{doc_id} bites CRIB</title><style>
body{{font-family:Helvetica,Arial,sans-serif;font-size:9.5pt;margin:28px 34px;color:#111}}
h1{{font-size:15pt;margin:0 0 4px}} p{{margin:4px 0}} table{{border-collapse:collapse;width:100%;margin-top:8px}}
td,th{{border-bottom:0.5pt solid #ccc;padding:3px 5px;text-align:left;vertical-align:top}}
td:nth-child(3),td:nth-child(4),td:nth-child(5){{text-align:right;white-space:nowrap}}
tr.ph td{{font-weight:bold;background:#fff;border-bottom:1px solid #333;padding-top:9px}}
.crib{{background:#ffe9a8;padding:4px 6px}} .alert{{color:#c00;font-weight:bold;border:1.5pt solid #c00;padding:5px 7px;margin:6px 0}}</style></head><body>
<h1>{html.escape(d["title"])}: small bites (internal, never send)</h1><p style="color:#888;font-size:8pt">matches proposal {label[0] if label else "(version not given)"}</p>
{alerts}<p class="crib">Every line priced alone at ${rate}/h. Core at list: {d["calc"]["total"]} h = ${core_list:,.0f}; the proposal charges ${d["calc"]["price"]:,.0f}
(${core_list - d["calc"]["price"]:,.0f} off, discount). {extras_line}
Phase-end lines (testing, write-up, report + check-in) belong to whatever bites they close: sell a bite alone and add about 1 h for its own check-in and write-up.
"Running" = the total if the client bought every bite down to that line.</p>
<table><tr><th>Bite</th><th></th><th>h</th><th>Price</th><th>Running</th></tr>
{''.join(rows)}</table></body></html>"""
out = ROOT / "out" / f"{doc_id}-bites.html"
out.parent.mkdir(exist_ok=True)
out.write_text(page, **UTF8)
summary = f"core {d['calc']['total']} h list ${core_list:,.0f}; total {cum} h ${cum*rate:,.0f}"
if "--no-pdf" in sys.argv:
    print(out, summary)
else:
    print(render.print_pdf(out, out.with_suffix(".pdf")), summary)
