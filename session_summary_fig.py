#!/usr/bin/env python3
"""
Summary figure over several BER sessions of the same kind (offline; reads the askber_*/summary.json the BER tool
wrote, decodes nothing): PER, BER after FEC and raw BER per bit rate - the sessions pooled (line, value printed)
and every session by itself (small open markers), one colour per decoder.

   python session_summary_fig.py "data_maxtouch/askber_belly2finger_sittingstill_v3_2026*" [--title "..."] [--out file.png]
"""
from __future__ import annotations

import argparse
import glob
import json
import os

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

INK, MUTED, GRID = "#1f2328", "#59636e", "#e3e6ea"
STYLE = (("nopre-2", "frozen decoder (trx-nopre-2), start given", "#eb6834", "o"),
         ("adapt-2", "adapt-2, own synchronisation (experimental)", "#2a78d6", "s"))
PANELS = (("packet error rate (%)", "packet_errors", "packets_sent"), ("BER after FEC (%)", "post_fec_errors", "post_fec_bits"),
          ("raw BER, before FEC (%)", "pre_fec_errors", "pre_fec_bits"))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("sessions", nargs="+", help="askber_* session folders (globs ok)")
    ap.add_argument("--title")
    ap.add_argument("--out")
    a = ap.parse_args()
    dirs = sorted({d for p in a.sessions for d in glob.glob(p) if os.path.exists(os.path.join(d, "summary.json"))})
    if not dirs:
        raise SystemExit("no session folders with a summary.json")
    S = [json.load(open(os.path.join(d, "summary.json")))["summary"] for d in dirs]
    rates = sorted({r["bit_rate"] for s in S for r in s})
    frames = sorted({r["frame"] for s in S for r in s})
    fig, axes = plt.subplots(1, 3, figsize=(13.5, 4.6), dpi=160)
    for ax, (ylab, ke, kn) in zip(axes, PANELS):
        for k, (tag, label, col, mk) in enumerate(STYLE):
            pooled = []
            for xi, br in enumerate(rates):
                rows = [[r for r in s if tag in r["scheme"] and r["bit_rate"] == br] for s in S]
                e = n = 0
                for j, rr in enumerate(rows):
                    if not rr:
                        continue
                    se, sn = sum(r[ke] for r in rr), sum(r[kn] for r in rr)
                    e, n = e + se, n + sn
                    ax.plot(xi + (k - 0.5) * 0.16 + (j - (len(S) - 1) / 2) * 0.045, 100.0 * se / max(sn, 1), ls="none", marker=mk, ms=5,
                            mfc="white", mec=col, mew=1.2, zorder=2)
                pooled.append((xi, 100.0 * e / n if n else None, e, n))
            pts = [(x, v) for x, v, _, _ in pooled if v is not None]
            ax.plot([x for x, _ in pts], [v for _, v in pts], color=col, lw=2, marker=mk, ms=7.5, mec="white", mew=1.2, label=label, zorder=3)
            for x, v, e, n in pooled:
                if v is not None:
                    txt = f"{e}/{n}" if ke == "packet_errors" else (f"{v:.2g} %" if v else "0")
                    ax.annotate(txt, (x, v), textcoords="offset points", xytext=(9, 7 if k == 0 else -13), ha="left", fontsize=8.5,
                                color=col, zorder=4)
        ax.set_xticks(range(len(rates)))
        ax.set_xticklabels([f"{r:g}" for r in rates])
        ax.set_xlim(-0.4, len(rates) - 0.35)
        ax.set_xlabel("bit rate (bit/s)", color=INK)
        ax.set_title(ylab, fontsize=11, color=INK, loc="left")
        ax.grid(axis="y", color=GRID, lw=0.8)
        ax.set_axisbelow(True)
        for sp in ("top", "right"):
            ax.spines[sp].set_visible(False)
        for sp in ("left", "bottom"):
            ax.spines[sp].set_color(GRID)
        ax.tick_params(colors=MUTED, labelsize=9)
        hi = ax.get_ylim()[1]
        ax.set_ylim(-0.04 * hi, hi * 1.12)
    axes[0].legend(frameon=False, fontsize=9, loc="upper left")
    n_per = sum(r["packets_sent"] for s in S for r in s if STYLE[0][0] in r["scheme"] and r["bit_rate"] == rates[0])
    title = a.title or os.path.commonprefix([os.path.basename(d) for d in dirs]).rstrip("_0123456789")
    fig.suptitle(f"{title}: {len(dirs)} sessions, {n_per} frames per bit rate, frame {', '.join(frames)}, 4-ASK", fontsize=11.5, color=INK,
                 x=0.01, ha="left")
    fig.text(0.01, 0.01, "Filled markers and numbers: the sessions pooled. Open markers: each session by itself. "
             "PER counts frames not found as errors; the BERs are over the frames received.", fontsize=8, color=MUTED)
    fig.tight_layout(rect=(0, 0.035, 1, 0.94))
    out = a.out or os.path.join(os.path.dirname(dirs[-1]), f"{os.path.basename(dirs[-1]).rsplit('_', 2)[0]}_summary.png")
    fig.savefig(out, facecolor="white")
    print(out)


if __name__ == "__main__":
    main()
