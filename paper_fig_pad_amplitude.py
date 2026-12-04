#!/usr/bin/env python3
"""
OnePlus Pad response vs wave-generator amplitude (2026-12-04, 121.5 kHz sine, within agar), in the look of
paper_fig_wavegen_amplitude.py (the maXTouch panel d). Data: response.csv of the pad_wavegen_response.py runs
(screen-bloodflow-core-main/data_oneplus/wavegen): y = rms frame-to-frame change in the 9 x 9 ROI at the touch.
Steps in which the Pad never refreshed its debug map (distinct_maps = 1) read 0 by construction: drawn as open
markers on the axis ("Map frozen"), not as measurements. No fit: the response is not linear (nothing below ~1 Vpp).

   python paper_fig_pad_amplitude.py
Output: data_maxtouch/paper_fig_pad_amplitude/fig_pad_amplitude.{pdf,svg,png,csv}
"""
import csv
import os
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402

import paper_style as PS  # noqa: E402

HERE = Path(__file__).resolve().parent
PAD = HERE.parent / "screen-bloodflow-core-main" / "data_oneplus" / "wavegen"
RUNS = ["pad_wavegen_agar_121.5kHz_20261204_004427", "pad_wavegen_agar_121.5kHz_20261204_004752"]
OUT = HERE / "data_maxtouch" / "paper_fig_pad_amplitude"
BLUE = PS.STYLE["ook"]["color"]


def load():
    rows = []
    for r in RUNS:
        for x in csv.DictReader(open(PAD / r / "response.csv")):
            if x["amplitude_Vpp"] != "off":
                rows.append((r, float(x["amplitude_Vpp"]), float(x["roi_rms_counts"]), int(x["distinct_maps"]),
                             float(x["changed_fraction"])))
    return rows


def main():
    rows = load()
    a = np.array([r[1] for r in rows]); y = np.array([r[2] for r in rows]); fr = np.array([r[3] == 1 for r in rows])
    plt.rcParams.update(PS.RC)
    plt.rcParams.update({"axes.labelsize": 12, "xtick.labelsize": 11, "ytick.labelsize": 11, "legend.fontsize": 11})
    fig, ax = PS.figure(2.7, 2.19)
    ax.set_box_aspect(0.8)
    ax.plot(a[~fr], y[~fr], ls="none", marker="o", ms=3.4, mfc=BLUE, mec="white", mew=0.35, color=BLUE,
            label="Measured", zorder=3, clip_on=False)
    if fr.any():
        ax.plot(a[fr], y[fr], ls="none", marker="o", ms=3.4, mfc="white", mec=BLUE, mew=0.8, label="Map frozen",
                zorder=3, clip_on=False)
    ax.set_xlim(0, 3.3); ax.set_ylim(0, 60)
    ax.set_xticks(range(0, 4)); ax.set_yticks(range(0, 61, 20))
    ax.set_xlabel("Amplitude (Vpp)"); ax.set_ylabel("Response (counts)")
    ax.legend(loc="upper left", handlelength=1.0)
    OUT.mkdir(parents=True, exist_ok=True)
    stem = OUT / "fig_pad_amplitude"
    PS.save(fig, str(stem))
    with open(str(stem) + ".csv", "w") as f:
        f.write("run,amplitude_vpp,roi_rms_counts,distinct_maps,changed_fraction\n")
        for r in rows:
            f.write(f"{r[0]},{r[1]:g},{r[2]:.3f},{r[3]},{r[4]:.3f}\n")
    print(f"{len(rows)} steps ({int(fr.sum())} map frozen) -> {stem}.png")


if __name__ == "__main__":
    main()
