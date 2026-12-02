#!/usr/bin/env python3
"""
Paper version of the BER-vs-SNR figure (the scratchpad ber_snr_simple.py of 2026-12-01 restyled; visualization only).

Data and model are taken over unchanged from ber_snr_simple.py:
  measured  = every held-out 5-frame test block of the 12-01 sessions in heldout.json (agar30 removed), x = the
              block's blind residual SNR (snr_blind), y = its BER before FEC (adapt-2);
  reference = the analytical 4-ASK BER (nominal ladder 0 / -3.4 / -9.5 / -40 dB, one Gaussian noise variance for all
              levels, midpoint thresholds, our Gray map), nothing fitted.
Only the drawing changed: house look of paper_style.py (sans serif bold 8 / 7 pt, 0.7 pt open axes, no grid,
single-column 3.5 in), every block as the same filled marker, the blocks with 0 errors drawn on a plotting floor
(ZERO_FLOOR) instead of a separate row; their BER stays 0 in the CSV.

Writes data_maxtouch/ber_vs_snr_20261201/heldout/paper/fig_ber_snr_final.{pdf,svg,png (600 dpi),csv}.
"""
from __future__ import annotations

import json
import math
import os

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.ticker import LogLocator, NullFormatter

import decode_trx_nopre2 as N2
import paper_style as PS

HERE = os.path.dirname(os.path.abspath(__file__))
D = os.path.join(HERE, "data_maxtouch", "ber_vs_snr_20261201", "heldout")
OUT = os.path.join(D, "paper")
ZERO_FLOOR = 1e-4            # where a block with 0 errors is drawn (its BER is 0; the lowest non-zero BER is 1/340)
BLUE = PS.STYLE["ook"]["color"]   # the paper's data blue

# ---- analytical reference: unchanged from ber_snr_simple.py ------------------------------------------------------
MF = N2.MF
LAD = 10 ** (np.array([0.0, -3.4, -9.5, -40.0]) / 20)          # level index 0..3 = MAX, MID, MIN, OFF
BITS = [MF.PAIR_OF_LEVEL[i] for i in range(4)]
order = np.argsort(LAD)                                         # ascending amplitude
amp = LAD[order]
thr = (amp[:-1] + amp[1:]) / 2
Q = lambda z: 0.5 * math.erfc(z / math.sqrt(2))


def ber_analytic(snr_db):
    s = math.sqrt(np.mean(LAD ** 2) / 10 ** (snr_db / 10))
    edges = [-np.inf, *thr, np.inf]
    tot = 0.0
    for i in range(4):                                          # sent level order[i]
        for j in range(4):                                      # decided level order[j]
            if i == j:
                continue
            p = (Q((edges[j] - amp[i]) / s) if np.isfinite(edges[j]) else 1.0) - \
                (Q((edges[j + 1] - amp[i]) / s) if np.isfinite(edges[j + 1]) else 0.0)
            nb = sum(a != b for a, b in zip(BITS[order[i]], BITS[order[j]]))
            tot += p * nb
    return tot / (4 * 2)


def main():
    rows = json.load(open(os.path.join(D, "heldout.json")))["rows"]
    rows = [r for r in rows if r["cond"] != "agar30"]           # same selection as ber_snr_simple.py
    pts = [(r["session"], r["bit_rate"], r["snr_blind"], r["ber"], r["block"], r["err"], r["bits"]) for r in rows]
    snr = np.array([p[2] for p in pts]); ber = np.array([p[3] for p in pts])
    zero = ber == 0
    y_plot = np.where(zero, ZERO_FLOOR, ber)

    plt.rcParams.update(PS.RC)
    # larger type than the house 8 / 7 pt (user, 2026-12-01): labels 10 pt, ticks and legend 9 pt
    plt.rcParams.update({"axes.labelsize": 10, "xtick.labelsize": 9, "ytick.labelsize": 9, "legend.fontsize": 9})
    fig, ax = PS.figure(3.3, 2.0)        # one column, smaller than the 3.5 in default (user)
    xs = np.linspace(0, 26, 521)
    ax.plot(xs, [ber_analytic(x) for x in xs], color=PS.INK, lw=PS.LW, label="Analytical", zorder=2)
    ax.plot(snr, y_plot, ls="none", marker="o", ms=3.4, mfc=BLUE, mec="white", mew=0.35, color=BLUE,
            label="Measured", zorder=3)

    ax.set_yscale("log")
    ax.set_ylim(5e-5, 1); ax.set_xlim(0, 26)
    ax.yaxis.set_major_locator(LogLocator(base=10, numticks=6))
    ax.yaxis.set_minor_locator(LogLocator(base=10, subs=np.arange(2, 10) * 0.1, numticks=12))
    ax.yaxis.set_minor_formatter(NullFormatter())
    ax.set_xticks(range(0, 26, 5))
    ax.set_xlabel("SNR (dB)"); ax.set_ylabel("BER (uncoded)")
    PS.finish(ax)
    ax.legend(loc="lower left", handlelength=1.6)

    os.makedirs(OUT, exist_ok=True)
    stem = os.path.join(OUT, "fig_ber_snr_final")
    PS.save(fig, stem)
    with open(stem + ".csv", "w") as f:
        f.write("session,bit_rate,block,residual_snr_db,bit_errors,bits,ber_before_fec,zero_error,plotted_ber,"
                "analytical_ber_at_that_snr\n")
        for p, z, yp in zip(pts, zero, y_plot):
            f.write(f"{p[0]},{p[1]},{p[4]},{p[2]:.2f},{p[5]},{p[6]},{p[3]:.5f},{int(z)},{yp:.5g},"
                    f"{ber_analytic(p[2]):.5f}\n")
    print(f"{len(pts)} blocks, {int(zero.sum())} with 0 errors (drawn at {ZERO_FLOOR:g}) -> {stem}.pdf/.png/.svg/.csv")


if __name__ == "__main__":
    main()
