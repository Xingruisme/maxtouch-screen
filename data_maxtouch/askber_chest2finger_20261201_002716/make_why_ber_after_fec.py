#!/usr/bin/env python3
"""
why_ber_after_fec.png / .pdf: why the BER after FEC of this session is lower at 90 bit/s than at 60 bit/s
(chest2finger, 2026-12-01 00:21-00:27, 4-ASK, 50 frames per bit rate, locked candidate trx-adapt-1).

   python make_why_ber_after_fec.py

Per frame, from adapt_residual.analyse (read only; the locked decoder is called, nothing is edited; the per-frame
figures are stored in frames.json next to this script, so a second run only draws):
  raw errors            code bits wrong before FEC, of 96
  info bits wrong       after FEC, of 48 (a frame is failed if its CRC fails or any info bit is wrong)
  resting level moved   range of the true resting level of the node within the frame, in % of the frame's full
                        level. 'True' = read off the symbols that were sent at OFF - it uses the known sequence and is
                        a diagnostic of the recording, not something the decoder has.
"""
from __future__ import annotations

import glob
import json
import multiprocessing as mp
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.normpath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, REPO)
CACHE = os.path.join(HERE, "frames.json")
COL = {30: "#2a78d6", 60: "#eb6834", 90: "#1baf7a"}
S = 1.3


def frames():
    if os.path.exists(CACHE):
        return json.load(open(CACHE))
    import adapt_residual as AR
    ds = sorted(glob.glob(os.path.join(REPO, "data_maxtouch", "stent_trx_chest2finger_ask4_*_20261201_002[1-7]*")), key=lambda x: x[-15:])
    with mp.get_context("fork").Pool(6) as p:
        R = p.map(AR.analyse, ds)
    out = [dict(bit_rate=r["bit_rate"], rec=r["dir"][10:-16], i=f["i"], raw=f["cand"]["code_err"], info=f["cand"]["info_err"],
                failed=bool(not f["cand"]["crc"] or f["cand"]["info_err"] > 0), moved=100 * f["base_move"] / f["gain_counts"],
                base_err=100 * f["base_err_rms"] / f["gain_counts"], longest_run=max(f["bursts"]) if f["bursts"] else 0)
           for r in R for f in r["frames"]]
    json.dump(out, open(CACHE, "w"), indent=1)
    return out


def main():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import paper_style as PS
    F = frames()
    rates = (30, 60, 90)
    plt.rcParams.update(PS.rc(S))
    fig, axs = plt.subplots(1, 3, figsize=(13.6, 5.0), layout="constrained", width_ratios=[1.0, 1.25, 0.9])
    rng = np.random.default_rng(1)
    # a. raw errors of every frame
    ax = axs[0]
    for bi, b in enumerate(rates):
        fs = [f for f in F if f["bit_rate"] == b]
        x = bi + rng.uniform(-0.3, 0.3, len(fs))
        ok = np.array([not f["failed"] for f in fs])
        e = np.array([f["raw"] for f in fs])
        ax.plot(x[ok], e[ok], "o", color=COL[b], ms=6.5, mec="white", mew=0.8, label="frame decoded" if bi == 0 else None)
        ax.plot(x[~ok], e[~ok], "X", color=PS.INK, ms=10, mec="white", mew=0.8, label="frame failed" if bi == 0 else None)
        ax.text(bi, -2.4, f"median {np.median(e):.0f}", ha="center", va="top", fontsize=PS.FS_TICK * S, color=PS.INK2)
    ax.axhline(10, color=PS.RULE, lw=0.8, ls=(0, (4, 3)))
    ax.text(-0.45, 10.3, "about what the code can correct when the errors are scattered", fontsize=PS.FS_TICK * S * 0.95, color=PS.INK2, va="bottom")
    ax.set_xticks(range(3), [str(b) for b in rates])
    ax.set_ylim(-0.8, 21)
    ax.set_xlabel("bit rate (bit/s)", labelpad=16)
    ax.set_ylabel("code bits wrong before FEC (of 96)")
    ax.set_title("a  raw errors of every frame", loc="left")
    ax.legend(loc="upper left")
    # b. the same frames against how far the finger's resting level moved
    ax = axs[1]
    for b in rates:
        fs = [f for f in F if f["bit_rate"] == b]
        ok = np.array([not f["failed"] for f in fs])
        mv = np.array([max(f["moved"], 0.3) for f in fs])
        e = np.array([f["raw"] for f in fs])
        ax.plot(mv[ok], e[ok], "o", color=COL[b], ms=6.5, mec="white", mew=0.8, label=f"{b} bit/s")
        ax.plot(mv[~ok], e[~ok], "X", color=PS.INK, ms=10, mec="white", mew=0.8)
        for f, m_, e_ in zip(fs, mv, e):
            if f["failed"]:
                ax.annotate(f"{b} bit/s: {f['info']} info bits wrong", (m_, e_), xytext=(7, 5), textcoords="offset points",
                            fontsize=PS.FS_TICK * S * 0.95, color=PS.INK)
    ax.set_xscale("log")
    ax.set_xlim(0.3, 200)
    ax.set_ylim(-0.8, 21)
    ax.set_xlabel("resting level of the finger's node moved within the frame (% of full level)")
    ax.set_ylabel("code bits wrong before FEC (of 96)")
    ax.set_title("b  the same frames against finger movement", loc="left")
    ax.legend(loc="upper left")
    # c. where the info-bit errors after FEC come from
    ax = axs[2]
    for bi, b in enumerate(rates):
        fs = sorted([f for f in F if f["bit_rate"] == b and f["failed"]], key=lambda f: -f["info"])
        bottom = 0
        for f in fs:
            ax.bar(bi, f["info"] - 0.35, bottom=bottom + 0.175, width=0.6, color=COL[b])           # gap between the frames
            ax.text(bi, bottom + f["info"] / 2, str(f["info"]), ha="center", va="center", color="white" if f["info"] >= 4 else PS.INK,
                    fontsize=PS.FS_TICK * S)
            bottom += f["info"]
        tot = sum(f["info"] for f in fs)
        ax.text(bi, bottom + 0.8, f"{len(fs)} failed frame{'s' if len(fs) != 1 else ''}\n{tot} bits = {100 * tot / 2400:.2f} %", ha="center", va="bottom",
                fontsize=PS.FS_TICK * S, color=PS.INK)
    ax.set_xticks(range(3), [str(b) for b in rates])
    ax.set_xlim(-0.6, 2.6)
    ax.set_ylim(0, 33)
    ax.set_xlabel("bit rate (bit/s)")
    ax.set_ylabel("info bits wrong after FEC (of 2400)")
    ax.set_title("c  each box = one failed frame", loc="left")
    fig.suptitle("Through body, 4-ASK, 1 Dec 00:21-00:27, adaptive candidate: BER after FEC is decided by a handful of frames, not by the bit rate",
                 x=0.012, ha="left", fontsize=PS.FS_PANEL * S * 1.05)
    for ext in ("png", "pdf"):
        out = os.path.join(HERE, f"why_ber_after_fec.{ext}")
        fig.savefig(out, dpi=180)
        print("saved", out)


if __name__ == "__main__":
    main()
