#!/usr/bin/env python3
"""
The first wave-generator amplitude test (2026-11-24, direct contact, 168 kHz sine): maXTouch response against the
generator amplitude, x = amplitude [Vpp], y = screen rms [counts], linear axes and log-log side by side.
Data: the response.csv of the two wavegen_response.py runs that make up wavegen_summary_agar_168kHz.png.

   python wavegen_amplitude_plot.py [run folders ...]       (default: the two runs of 2026-11-24 12:30 and 12:40)
Output: data_maxtouch/wavegen_amplitude_plot/amplitude_response.{png,pdf,csv}
"""
import csv
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
D = os.path.join(HERE, "data_maxtouch")
RUNS = ["wavegen_agar_168kHz_20261124_123000", "wavegen_agar_168kHz_20261124_124033"]


def load(dirs):
    pts, off = [], []
    for d in dirs:
        for r in csv.DictReader(open(os.path.join(d, "response.csv"))):
            if r["amplitude_Vpp"] == "off":
                off.append(float(r["rms_counts"]))
            else:
                pts.append((float(r["amplitude_Vpp"]), float(r["rms_counts"]), os.path.basename(d)))
    return sorted(pts), float(np.sqrt(np.mean(np.square(off))))


def main():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    dirs = sys.argv[1:] or [os.path.join(D, r) for r in RUNS]
    pts, F = load(dirs)
    a = np.array([p[0] for p in pts])
    y = np.array([p[1] for p in pts])
    net = np.sqrt(np.maximum(y ** 2 - F ** 2, 0))
    clear = y >= 2 * F                          # 6 dB over the off level, as wavegen_response.py summary
    gain = float(np.exp(np.mean(np.log(net[clear] / a[clear]))))
    blue, ink, ink2, grid = "#2a78d6", "#0b0b0b", "#52514e", "#e4e3df"
    fig, axs = plt.subplots(1, 2, figsize=(11, 4.6))
    for ax, log in zip(axs, (False, True)):
        xs = np.geomspace(a.min() / 1.3, a.max() * 1.15, 300) if log else np.linspace(0, a.max() * 1.05, 300)
        ax.plot(xs, gain * xs, color=ink2, lw=1, label=f"linear, {gain:.0f} counts per Vpp")
        ax.plot(xs, np.sqrt((gain * xs) ** 2 + F ** 2), color=ink2, lw=1, ls=":", label="linear on top of the off level")
        ax.axhline(F, color=ink2, lw=1, ls="--", label=f"generator off, {F:.0f} counts")
        ax.plot(a, y, "o", color=blue, ms=7, mec="white", mew=1, zorder=3, label=f"measured, {len(a)} amplitudes")
        for i, (ai, yi) in enumerate(zip(a, y)):
            if log or ai >= 0.5:                # linear axes: the small ones sit on top of each other near 0
                up = log and i + 1 < len(a) and a[i + 1] < 1.3 * ai     # first of two close neighbours: above left
                ax.annotate(f"{yi:.0f}", (ai, yi), xytext=(-6, 4) if up else (6, -4), textcoords="offset points",
                            ha="right" if up else "left", va="bottom" if up else "top", fontsize=8, color=ink,
                            bbox=dict(boxstyle="square,pad=0.1", fc="white", ec="none"), zorder=2.5)
        if log:
            ax.set_xscale("log"); ax.set_yscale("log")
            ax.set_xticks(a); ax.set_xticks([], minor=True)
            ax.set_xticklabels([f"{v:g}" for v in a], rotation=90)
            ax.yaxis.set_major_formatter(plt.FuncFormatter(lambda v, _: f"{v:g}"))
            ax.set_xlim(xs[0], xs[-1])
            ax.set_title("Log-log (every amplitude visible)", fontsize=10, loc="left", color=ink)
        else:
            ax.set_xlim(0, xs[-1]); ax.set_ylim(0, y.max() * 1.1)
            ax.set_title("Linear axes", fontsize=10, loc="left", color=ink)
            ax.legend(fontsize=8, frameon=False, loc="upper left")
        ax.set_xlabel("generator amplitude [Vpp]", color=ink2)
        ax.set_ylabel("screen response, rms [counts]", color=ink2)
        ax.grid(color=grid, lw=0.6, which="major"); ax.set_axisbelow(True)
        ax.tick_params(colors=ink2, labelsize=9)
        for sp in ("top", "right"):
            ax.spines[sp].set_visible(False)
    fig.suptitle("maXTouch response to the wave generator, 168 kHz sine, direct contact (2026-11-24)", x=0.01,
                 ha="left", fontsize=12, color=ink)
    fig.tight_layout()
    out = os.path.join(D, "wavegen_amplitude_plot")
    os.makedirs(out, exist_ok=True)
    for ext in ("png", "pdf"):
        fig.savefig(os.path.join(out, f"amplitude_response.{ext}"), dpi=160)
    with open(os.path.join(out, "amplitude_response.csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["amplitude_Vpp", "rms_counts", "net_counts", "run"])
        for (ai, yi, run), ni in zip(pts, net):
            w.writerow([f"{ai:g}", f"{yi:.3f}", f"{ni:.3f}", run])
        w.writerow(["off", f"{F:.3f}", "", "rms of the off recordings"])
    print(f"{len(a)} amplitudes, off level {F:.1f} counts, {gain:.0f} counts per Vpp over the {int(clear.sum())} "
          f"amplitudes >= 6 dB over the off level\nsaved {os.path.relpath(out, HERE)}/amplitude_response.png/.pdf/.csv")


if __name__ == "__main__":
    main()
