#!/usr/bin/env python3
"""dev_per.png: packets wrong per bit rate on the DEVELOPMENT recordings (all sessions of a condition pooled), for the
frozen decoder, the locked candidate and the experimental decoder trx-adapt-2 with its own acquisition (no start
time given). Drawn from runs.json (adapt2_eval.py run); nothing is decoded here. Not an independent evaluation."""
import json, os, sys
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.normpath(os.path.join(HERE, "..", "..", ".."))
sys.path.insert(0, REPO); sys.argv = sys.argv[:1]
import adapt2_eval as V
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import paper_style as PS
S = 1.3
cache = json.load(open(V.CACHE))
decs = [("frozen (trx-nopre-2)", "frozen decoder (start given)", "#8a8a86"), ("candidate (trx-adapt-1, locked)", "locked candidate (start given)", "#6250d6"),
        ("adapt-2, own acquisition", "adapt-2 (finds the start itself)", "#2a78d6")]
plt.rcParams.update(PS.rc(S))
fig, axs = plt.subplots(1, 2, figsize=(12.4, 4.6), layout="constrained", sharey=True, width_ratios=[4, 6])
for ax, (cond, sess) in zip(axs, (("Through body (3 sessions, 350 frames)", ("B1", "B2", "B3")), ("Direct contact (3 sessions, 600 frames)", ("D1", "D2", "D3")))):
    rates = sorted({r["bit_rate"] for s in sess for r in V.cells(cache, s, decs[0][0])})
    for di, (name, lab, col) in enumerate(decs):
        v, txt = [], []
        for r in rates:
            o = V.pooled([x for s in sess for x in V.cells(cache, s, name, r)])
            v.append(100 * o["per"] / o["frames"]); txt.append(f"{o['per']}/{o['frames']}")
        xs = np.arange(len(rates)) + (di - 1) * 0.27
        ax.bar(xs, v, width=0.25, color=col, label=lab if ax is axs[0] else None)
        for xx, vv, t in zip(xs, v, txt):
            ax.text(xx, vv + 0.3, t, ha="center", va="bottom", fontsize=PS.FS_TICK * S * 0.85, color=PS.INK, rotation=90)
    ax.set_xticks(range(len(rates)), [str(r) for r in rates])
    ax.set_xlabel("bit rate (bit/s)")
    ax.set_title(cond, loc="left")
    ax.set_ylim(0, 24)
axs[0].set_ylabel("packets wrong (%)")
fig.legend(loc="outside lower center", ncols=3)
fig.suptitle("4-ASK packet error rate on the development recordings (not an independent evaluation)", x=0.012, ha="left", fontsize=PS.FS_PANEL * S)
out = os.path.join(HERE, "dev_per.png")
fig.savefig(out, dpi=180)
print("saved", out)
