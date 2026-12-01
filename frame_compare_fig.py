"""Figure of frame_compare.py: PER and payload goodput per bit rate, version 2 (rate 2/3) against version 3 (rate 1/2),
decoder = adapt-2 with its own acquisition. Reads data_maxtouch/frame_compare/runs.json (offline)."""
import json
import os

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

import frame_compare as FC

SER = (("i2o_r23_c8", "version 2: rate 2/3 (26 symbols)", "#eb6834", "o"),
       ("i2o_r12_c8", "version 3: rate 1/2 (34 symbols)", "#2a78d6", "s"),
       ("i2o_np", "recorded frame: rate 1/2, CRC-16 (48 symbols)", "#8a8f98", "^"))
INK, MUTED, GRID = "#1f2328", "#59636e", "#e3e6ea"


def main(dec="a2acq"):
    import adapt2_eval as AE
    cache, tg = json.load(open(FC.CACHE)), FC.tag()
    fig, axes = plt.subplots(2, 2, figsize=(10.5, 7.0), dpi=160, sharex="col")
    for c, (cond, sess) in enumerate(AE.COND[:2]):
        rates = sorted({r["bit_rate"] for r in FC.rows_of(cache, tg, "i2o_np", dec, sess)})
        for key, label, col, mk in SER:
            per, gp = [], []
            for br in rates:
                b = FC.pooled(FC.rows_of(cache, tg, key, dec, sess, br))
                per.append(100.0 * b["per"] / b["frames"])
                gp.append(b["payload"] * b["good"] / b["air_s"])
            kw = dict(color=col, marker=mk, lw=2, ms=7, mec="white", mew=1.2, label=label, zorder=3 if key != "i2o_np" else 2,
                      ls="-" if key != "i2o_np" else (0, (4, 2)))
            axes[0, c].plot(range(len(rates)), per, **kw)
            axes[1, c].plot(range(len(rates)), gp, **kw)
            if key == "i2o_r23_c8" and max(per) >= 99:              # the one point that is not a decoding result
                x = per.index(max(per))
                axes[0, c].annotate("no synchronisation:\nno frame found", (x, per[x]), textcoords="offset points", xytext=(-12, -4),
                                    ha="right", va="top", fontsize=9, color=INK)
        n = sum(r["frames"] for r in FC.rows_of(cache, tg, "i2o_np", dec, sess))
        axes[0, c].set_title(f"{cond.capitalize()} ({len(sess)} sessions, {n} recorded frames re-framed)", fontsize=11, color=INK, loc="left")
        axes[1, c].set_xticks(range(len(rates)))
        axes[1, c].set_xticklabels([f"{r:g}" for r in rates])
        axes[1, c].set_xlabel("bit rate on air (bit/s)", color=INK)
    axes[0, 0].set_ylabel("packet error rate (%)", color=INK)
    axes[1, 0].set_ylabel("payload goodput (bit/s)", color=INK)
    for ax in axes.flat:
        ax.grid(axis="y", color=GRID, lw=0.8)
        ax.set_axisbelow(True)
        for s in ("top", "right"):
            ax.spines[s].set_visible(False)
        for s in ("left", "bottom"):
            ax.spines[s].set_color(GRID)
        ax.tick_params(colors=MUTED, labelsize=9)
        ax.set_ylim(0, ax.get_ylim()[1] * 1.06)
    axes[0, 0].legend(frameon=False, fontsize=9, loc="upper left")
    fig.suptitle("Rate 2/3 against rate 1/2 with the same header, payload (16 bits) and CRC-8 - adapt-2 with its own acquisition",
                 fontsize=11.5, color=INK, x=0.01, ha="left")
    fig.text(0.01, 0.005, "Existing recordings re-framed offline (frame_compare.py); development data, no recording of these frames exists. "
             "PER counts undetected frames.", fontsize=8, color=MUTED)
    fig.tight_layout(rect=(0, 0.02, 1, 0.96))
    out = os.path.join(FC.OUT, "compare.png")
    fig.savefig(out, facecolor="white")
    print(out)


def ber(dec="a2"):
    """PER, BER after FEC and raw BER per bit rate, version 2 against version 3; the start is given here, so that the
    difference is the code rate alone (no frame is lost to synchronisation)"""
    import adapt2_eval as AE
    cache, tg = json.load(open(FC.CACHE)), FC.tag()
    rows = (("per", "packet error rate (%)", lambda b: 100.0 * b["per"] / b["frames"]),
            ("post", "BER after FEC (%)", lambda b: 100.0 * b["info_err"] / max(b["info"], 1)),
            ("raw", "raw BER, before FEC (%)", lambda b: 100.0 * b["pre"] / max(b["code"], 1)))
    fig, axes = plt.subplots(3, 2, figsize=(10.5, 9.4), dpi=160, sharex="col")
    for c, (cond, sess) in enumerate(AE.COND[:2]):
        rates = sorted({r["bit_rate"] for r in FC.rows_of(cache, tg, "i2o_np", dec, sess)})
        for r_, (_, ylab, f) in enumerate(rows):
            ax = axes[r_, c]
            ys = {}
            for key, label, col, mk in SER[:2]:
                ys[key] = [f(FC.pooled(FC.rows_of(cache, tg, key, dec, sess, br))) for br in rates]
                ax.plot(range(len(rates)), ys[key], color=col, marker=mk, lw=2, ms=7, mec="white", mew=1.2, label=label)
            for key, label, col, mk in SER[:2]:
                other = ys[[k for k in ys if k != key][0]]
                for x, v in enumerate(ys[key]):
                    up = v > other[x] or (v == other[x] and key == "i2o_r23_c8")       # the larger value is labelled above
                    if (r_ == 2 or v == other[x]) and not up:
                        continue                                    # coinciding points (raw BER, 0 and 0): one label
                    ax.annotate(f"{v:.2g}" if v < 10 else f"{v:.0f}", (x, v), textcoords="offset points",
                                xytext=(0, 8 if up else -14), ha="center", fontsize=8, color=col if (r_ < 2 and v != other[x]) else INK)
            if c == 0:
                ax.set_ylabel(ylab, color=INK)
        n = {k: sum(r["frames"] for r in FC.rows_of(cache, tg, k, dec, sess)) for k, *_ in SER[:2]}
        axes[0, c].set_title(f"{cond.capitalize()}: {n['i2o_r23_c8']} frames at rate 2/3, {n['i2o_r12_c8']} at rate 1/2", fontsize=11,
                             color=INK, loc="left")
        axes[2, c].set_xticks(range(len(rates)))
        axes[2, c].set_xticklabels([f"{r:g}" for r in rates])
        axes[2, c].set_xlabel("bit rate on air (bit/s)", color=INK)
    for ax in axes.flat:
        ax.grid(axis="y", color=GRID, lw=0.8)
        ax.set_axisbelow(True)
        for sp in ("top", "right"):
            ax.spines[sp].set_visible(False)
        for sp in ("left", "bottom"):
            ax.spines[sp].set_color(GRID)
        ax.tick_params(colors=MUTED, labelsize=9)
        lo, hi = ax.get_ylim()
        ax.set_ylim(-0.08 * hi, hi * 1.15)
        ax.set_xlim(-0.35, ax.get_xlim()[1] + 0.1)
    axes[0, 0].legend(frameon=False, fontsize=9, loc="upper left")
    fig.suptitle("Rate 2/3 (version 2) against rate 1/2 (version 3): same header, 16-bit payload and CRC-8 - adapt-2, start given",
                 fontsize=11.5, color=INK, x=0.01, ha="left")
    fig.text(0.01, 0.005, "Existing recordings re-framed offline (frame_compare.py); development data, no recording of these frames exists. "
             "The symbols on air are the same for both, so the raw BER is the same.", fontsize=8, color=MUTED)
    fig.tight_layout(rect=(0, 0.02, 1, 0.96))
    out = os.path.join(FC.OUT, "compare_ber_per.png")
    fig.savefig(out, facecolor="white")
    print(out)


if __name__ == "__main__":
    main()
    ber()
