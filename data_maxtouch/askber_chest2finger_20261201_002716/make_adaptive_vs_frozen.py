#!/usr/bin/env python3
"""
adaptive_vs_frozen.png / .pdf: the through-body session chest2finger of 2026-12-01 00:21-00:27 (4-ASK, 50 frames
per bit rate) decoded by the frozen decoder trx-nopre-2 and by the locked adaptive candidate trx-adapt-1.

   python make_adaptive_vs_frozen.py

Draws what adapt_compare.py stored for this session (data_maxtouch/adapt_eval/locked_20261201_003038/compare.json,
the first run of the locked candidate on recordings made after the lock; nothing is decoded again here).
PER = frames whose CRC fails or that hold a wrong info bit / frames sent, with its 95 % Wilson interval.
Raw BER = wrong code bits before FEC / code bits; BER after FEC = wrong info bits / info bits. Both over ALL 50
frames of a bit rate - a frame that fails keeps its decoded bits and counts.
"""
from __future__ import annotations

import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.normpath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, REPO)
import matplotlib                       # noqa: E402
matplotlib.use("Agg")
import matplotlib.pyplot as plt         # noqa: E402
import paper_style as PS                # noqa: E402

SRC = os.path.join(REPO, "data_maxtouch", "adapt_eval", "locked_20261201_003038", "compare.json")
COL = {"frozen": "#8a8a86", "candidate": "#6250d6"}          # grey = the reference decoder
NAME = {"frozen": "frozen decoder (trx-nopre-2)", "candidate": "adaptive candidate (trx-adapt-1, locked)"}
S = 1.3


def wilson(k, n, z=1.96):
    p = k / n
    c = (p + z * z / (2 * n)) / (1 + z * z / n)
    h = z * np.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return 100 * max(c - h, 0), 100 * min(c + h, 1)


def main():
    rec = json.load(open(SRC))
    rows = {(t["group"].split()[1], t["decoder"]): t for t in rec["pooled"] if t["group"].startswith("ask4")}
    rates = ["30", "60", "90"]
    plt.rcParams.update(PS.rc(S))
    fig, axs = plt.subplots(1, 3, figsize=(12.6, 4.6), layout="constrained")
    panels = [("packets wrong (%)", lambda t: 100 * t["per"] / t["frames"], lambda t: f"{t['per']}/{t['frames']}"),
              ("raw BER, before FEC (%)", lambda t: 100 * t["pre"] / t["code"], lambda t: f"{100 * t['pre'] / t['code']:.2f}"),
              ("BER after FEC (%)", lambda t: 100 * t["info_err"] / t["info"], lambda t: f"{100 * t['info_err'] / t['info']:.2f}")]
    for ax, (lab, val, txt), letter in zip(axs, panels, "abc"):
        top = 0
        for di, dec in enumerate(("frozen", "candidate")):
            xs = np.arange(3) + (di - 0.5) * 0.38
            v = [val(rows[(b, dec)]) for b in rates]
            ax.bar(xs, v, width=0.34, color=COL[dec], label=NAME[dec] if letter == "a" else None)
            for xx, vv, b in zip(xs, v, rates):
                t = rows[(b, dec)]
                hi = vv
                if letter == "a":
                    lo, hi = wilson(t["per"], t["frames"])
                    ax.plot([xx, xx], [lo, hi], color=PS.INK, lw=1.0)
                ax.text(xx, hi + 0.02 * max(1, hi), txt(t), ha="center", va="bottom", fontsize=PS.FS_TICK * S, color=PS.INK)
                top = max(top, hi)
        ax.set_xticks(range(3), rates)
        ax.set_xlabel("bit rate (bit/s)")
        ax.set_ylabel(lab)
        ax.set_ylim(0, top * 1.18 + 0.2)
        ax.set_title(f"{letter}  {lab.split(' (')[0]}", loc="left")
    fig.legend(loc="outside lower center", ncols=2)
    fig.suptitle("Through body (chest to finger), 4-ASK, session of 1 Dec 00:21-00:27: 50 frames per bit rate, both decoders on the same recordings",
                 x=0.012, ha="left", fontsize=PS.FS_PANEL * S * 1.05)
    for ext in ("png", "pdf"):
        out = os.path.join(HERE, f"adaptive_vs_frozen.{ext}")
        fig.savefig(out, dpi=180)
        print("saved", out)


if __name__ == "__main__":
    main()
