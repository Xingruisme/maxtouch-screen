#!/usr/bin/env python3
"""
Two (or more) BER sessions side by side - e.g. the same frame without and with bit interleaving
(--send i2o_r12_c8 vs --send i2o_r12_c8_il, 2026-12-01). Reads each session's summary.csv (no re-decoding) and draws
one figure, a column per measure against bit rate, a line per session:

  PER (packet error rate, frames lost or wrong / frames sent), as measured (--interval adds the 95 % Wilson interval)
  BER before FEC (code-bit errors / code bits of the frames received)
  BER after FEC (info-bit errors / info bits of the frames received)

  python frame_ab_compare.py "no interleaving=data_maxtouch/askber_<label>_<time>" \
                             "interleaved=data_maxtouch/askber_<label>_<time>" [--scheme ask4] [--decoder frozen|adapt2|both]
                             [--out data_maxtouch/frame_ab_<time>] [--title ...]

Output: <out>/compare.png + .pdf, compare.csv (the rows used, one per session x decoder x bit rate), and the table
printed. Axes linear (the user's choice for BER figures). Rows with the same session, scheme and bit rate but another
frame type are not mixed: each session must hold one frame type (the tools enforce that).
"""
from __future__ import annotations

import argparse
import csv
import datetime
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
SCHEME_PREFIX = dict(ask4="4-ASK", ask2="2-ASK", ook="OOK", fsk="FSK")
COLORS = ("#2a78d6", "#eb6834", "#1baf7a", "#eda100")       # categorical slots 1-4, fixed order
INK, MUTED, GRID = "#222222", "#6b6b6b", "#e4e4e4"


def decoder_of(scheme):
    return "adapt2" if "adapt-2" in scheme else "frozen"


def load(path, scheme, decoder):
    """one session folder, or several joined by '+' (e.g. the same frame at 30-90 and at 100-120 bit/s): their rows
    together; a bit rate that is in two of them stops it (no silent averaging)"""
    if "+" in path:
        rows = [dict(r, _session=os.path.basename(os.path.normpath(p))) for p in path.split("+")
                for r in load(p, scheme, decoder)]
        frames = sorted({r["frame"] for r in rows})
        if len(frames) > 1:
            raise SystemExit(f"{path}: more than one frame type {frames}")
        seen = {}
        for r in rows:
            key = (r["scheme"], r["bit_rate"])
            if key in seen:
                raise SystemExit(f"{path}: {r['bit_rate']} bit/s is in {seen[key]} and {r['_session']}")
            seen[key] = r["_session"]
        return rows
    f = os.path.join(path, "summary.csv")
    if not os.path.exists(f):
        raise SystemExit(f"{path}: no summary.csv (analyse the session first)")
    rows = [r for r in csv.DictReader(open(f))
            if r["scheme"].startswith(SCHEME_PREFIX[scheme]) and (decoder == "both" or decoder_of(r["scheme"]) == decoder)
            and "nopre-1" not in r["scheme"]]
    if not rows:
        raise SystemExit(f"{path}: no {SCHEME_PREFIX[scheme]} rows for decoder {decoder}")
    frames = sorted({r["frame"] for r in rows})
    if len(frames) > 1:
        raise SystemExit(f"{path}: more than one frame type {frames}")
    return rows


def num(r, k):
    return float(r[k]) if r.get(k) not in (None, "") else float("nan")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("sessions", nargs="+", help="NAME=session folder (askber_...), 1-4 of them; folders joined by '+' "
                                                "are one line (the same frame at other bit rates)")
    ap.add_argument("--scheme", default="ask4", choices=tuple(SCHEME_PREFIX))
    ap.add_argument("--decoder", default="frozen", choices=("frozen", "adapt2", "both"),
                    help="frozen = trx-nopre-2 rows (default); adapt2 = the experimental decoder's rows; both")
    ap.add_argument("--interval", action="store_true",
                    help="draw the 95 %% Wilson interval on the PER (off by default: the measured PER only)")
    ap.add_argument("--no-values", action="store_true", help="leave out the numbers written above the points")
    ap.add_argument("--out", default=None)
    ap.add_argument("--title", default=None)
    a = ap.parse_args()
    if not 1 <= len(a.sessions) <= 4:
        raise SystemExit("give 1-4 sessions")
    series = []                                  # (label, colour, dashed, rows sorted by bit rate)
    for i, sp in enumerate(a.sessions):
        if "=" not in sp:
            raise SystemExit(f"{sp!r}: expected NAME=folder")
        name, path = sp.split("=", 1)
        rows = load(path, a.scheme, a.decoder)
        for dec in ("frozen", "adapt2"):
            rr = sorted([r for r in rows if decoder_of(r["scheme"]) == dec], key=lambda r: num(r, "bit_rate"))
            if rr:
                lab = name + (f" ({'adapt-2' if dec == 'adapt2' else 'frozen'})" if a.decoder == "both" else "")
                series.append(dict(label=lab, color=COLORS[i], dashed=dec == "adapt2" and a.decoder == "both", rows=rr, session=path,
                                   frame=rr[0]["frame"], decoder=dec))

    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams.update({"font.size": 10, "axes.edgecolor": MUTED, "axes.labelcolor": INK, "xtick.color": MUTED,
                         "ytick.color": MUTED, "axes.spines.top": False, "axes.spines.right": False})
    fig, axs = plt.subplots(1, 3, figsize=(12.5, 4.0), constrained_layout=True)
    panels = (("Packet error rate", "per", "per_lo", "per_hi", "packet_errors", "packets_sent"),
              ("BER before FEC", "pre_fec_ber", None, None, "pre_fec_errors", "pre_fec_bits"),
              ("BER after FEC", "post_fec_ber", None, None, "post_fec_errors", "post_fec_bits"))
    rates = sorted({num(r, "bit_rate") for s in series for r in s["rows"]})
    nser = len(series)
    for ax, (title, k, lo, hi, e, n) in zip(axs, panels):
        for j, s in enumerate(series):
            x = np.array([rates.index(num(r, "bit_rate")) for r in s["rows"]], float)   # tested rates evenly spaced
            x = x + (j - (nser - 1) / 2) * 0.04                # small sideways offset: equal values stay visible
            y = np.array([100 * num(r, k) for r in s["rows"]])
            kw = dict(color=s["color"], lw=2, marker="o", ms=7, mec="white", mew=1.5, ls="--" if s["dashed"] else "-",
                      label=s["label"], zorder=3)
            if lo and a.interval:
                ylo = np.array([100 * num(r, lo) for r in s["rows"]])
                yhi = np.array([100 * num(r, hi) for r in s["rows"]])
                ax.errorbar(x, y, yerr=[y - ylo, yhi - y], capsize=3, elinewidth=1.2, **kw)
            else:
                ax.plot(x, y, **kw)
            if not a.no_values:                        # the plotted number above each point, stacked per series;
                for xi, yi, r in zip(x, y, s["rows"]):  # text in the line's colour = which line it is
                    txt = "0 %" if yi == 0 else f"{yi:.2f} %" if yi < 10 else f"{yi:.1f} %"
                    if k == "per":
                        txt = f"{yi:.0f} %"                  # PER of 50 frames: whole percent (counts in the table)
                    ax.annotate(txt, (xi, yi), xytext=(0, 8 + 13 * j), textcoords="offset points", ha="center",
                                va="bottom", fontsize=8.5, color=s["color"], fontweight="bold",
                                annotation_clip=False, zorder=4)     # plain text in the line's colour, no box
        ax.set_title(title, color=INK, fontsize=11, loc="left")
        ax.set_xlabel("bit rate [bit/s]")
        ax.set_ylabel("%")
        ax.set_xticks(range(len(rates)))
        ax.set_xlim(-0.5, len(rates) - 0.5)
        ax.set_xticklabels([f"{r:g}" for r in rates])
        ax.set_ylim(0, 100)                             # percent axis: always the full 0-100 % (user, 2026-12-01)
        ax.grid(axis="y", color=GRID, lw=0.8)
        ax.set_axisbelow(True)
    axs[0].legend(frameon=False, loc="upper left", fontsize=9)
    frames = ", ".join(sorted({s["frame"] for s in series}))
    fig.suptitle(a.title or f"{SCHEME_PREFIX[a.scheme]}: {' vs '.join(dict.fromkeys(s['label'] for s in series))}  "
                 f"(frames {frames})", color=INK, fontsize=12, x=0.01, ha="left")

    out = a.out or os.path.join(HERE, "data_maxtouch", f"frame_ab_{datetime.datetime.now():%Y%m%d_%H%M%S}")
    os.makedirs(out, exist_ok=True)
    fig.savefig(os.path.join(out, "compare.png"), dpi=160)
    fig.savefig(os.path.join(out, "compare.pdf"))
    cols = ["series", "session", "frame", "decoder", "bit_rate", "packets_sent", "packet_errors", "per", "per_lo",
            "per_hi", "pre_fec_errors", "pre_fec_bits", "pre_fec_ber", "post_fec_errors", "post_fec_bits",
            "post_fec_ber", "symbol_errors", "symbols", "timing_r"]
    with open(os.path.join(out, "compare.csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(cols)
        for s in series:
            for r in s["rows"]:
                w.writerow([s["label"], r.get("_session") or os.path.basename(os.path.normpath(s["session"])), s["frame"],
                            s["decoder"]]
                           + [r.get(c, "") for c in cols[4:]])
    print(f"{'series':32s} {'frame':15s} {'bit/s':>5}  {'PER':>12}  {'BER before FEC':>20}  {'BER after FEC':>20}")
    for s in series:
        for r in s["rows"]:
            print(f"{s['label'][:32]:32s} {s['frame']:15s} {num(r, 'bit_rate'):5g}  "
                  f"{r['packet_errors']:>4}/{r['packets_sent']:<4} {100 * num(r, 'per'):4.1f}%  "
                  f"{r['pre_fec_errors']:>6}/{r['pre_fec_bits']:<6} {100 * num(r, 'pre_fec_ber'):5.2f}%  "
                  f"{r['post_fec_errors']:>6}/{r['post_fec_bits']:<6} {100 * num(r, 'post_fec_ber'):5.2f}%")
    print(f"saved {os.path.relpath(out, os.getcwd())}/compare.png (.pdf, .csv)")


if __name__ == "__main__":
    sys.exit(main())
