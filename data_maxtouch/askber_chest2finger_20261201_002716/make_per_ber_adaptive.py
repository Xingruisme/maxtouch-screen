#!/usr/bin/env python3
"""
per_ber_adaptive.png / .pdf: packet error rate and BER after FEC of the through-body session chest2finger,
2026-12-01 00:21-00:27 (4-ASK, 50 frames per bit rate), decoded by the adaptive decoder (trx-adapt-1, locked).

   python make_per_ber_adaptive.py

Numbers from data_maxtouch/adapt_eval/locked_20261201_003038/compare.json (nothing is decoded again).
PER = frames whose CRC fails or that hold a wrong info bit / 50 frames sent.
BER after FEC = wrong info bits / 2400 info bits sent (failed frames included).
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
COL = "#2a78d6"
S = 1.4


def main():
    rec = json.load(open(SRC))
    rows = {t["group"].split()[1]: t for t in rec["pooled"] if t["group"].startswith("ask4") and t["decoder"] == "candidate"}
    rates = ["30", "60", "90"]
    plt.rcParams.update(PS.rc(S))
    fig, axs = plt.subplots(1, 2, figsize=(9.2, 4.4), layout="constrained")
    per = [100 * rows[b]["per"] / rows[b]["frames"] for b in rates]
    ber = [100 * rows[b]["info_err"] / rows[b]["info"] for b in rates]
    lab_per = [f"{rows[b]['per']} of {rows[b]['frames']}\n= {p:.0f} %" for b, p in zip(rates, per)]
    lab_ber = [f"{rows[b]['info_err']} of {rows[b]['info']} bits\n= {v:.2f} %" for b, v in zip(rates, ber)]
    for ax, v, labs, ylab, title in ((axs[0], per, lab_per, "packet error rate (%)", "Packet error rate"),
                                     (axs[1], ber, lab_ber, "BER after FEC (%)", "BER after FEC")):
        x = np.arange(3)
        ax.bar(x, v, width=0.55, color=COL)
        for xx, vv, t in zip(x, v, labs):
            ax.text(xx, vv + 0.03 * max(v + [1e-9]), t, ha="center", va="bottom", fontsize=PS.FS_TICK * S, color=PS.INK)
        ax.set_xticks(x, rates)
        ax.set_xlabel("bit rate (bit/s)")
        ax.set_ylabel(ylab)
        ax.set_ylim(0, max(v) * 1.45 + 0.05)
        ax.set_title(title, loc="left")
    fig.suptitle("Through body (chest to finger), 4-ASK, adaptive decoder, 1 Dec session", x=0.015, ha="left",
                 fontsize=PS.FS_PANEL * S)
    for ext in ("png", "pdf"):
        out = os.path.join(HERE, f"per_ber_adaptive.{ext}")
        fig.savefig(out, dpi=180)
        print("saved", out)


if __name__ == "__main__":
    main()
