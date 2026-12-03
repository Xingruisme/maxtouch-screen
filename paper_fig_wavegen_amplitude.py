#!/usr/bin/env python3
"""
Paper figure: maXTouch response against the wave generator's amplitude (2026-11-24, direct contact, 168 kHz sine),
linear axes - the left panel of wavegen_amplitude_plot.py in the paper look of paper_fig_ber_snr_final.py
(paper_style.py, 2.7 x 2.19 in, plot box 0.8 x its width, labels 12 pt, ticks and legend 11 pt).
Measured = rms of the screen delta over the 4 strongest nodes at each amplitude (wavegen_response.py); the line is the
linear fit through the origin over the amplitudes at least 6 dB above the generator-off level (437 counts per Vpp).

   python paper_fig_wavegen_amplitude.py
Output: data_maxtouch/paper_fig_wavegen_amplitude/fig_wavegen_amplitude.{pdf,svg,png,csv}
"""
import os

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402

import paper_style as PS  # noqa: E402
import wavegen_amplitude_plot as W  # noqa: E402

OUT = os.path.join(W.D, "paper_fig_wavegen_amplitude")
BLUE = PS.STYLE["ook"]["color"]                 # the paper's data blue


def main():
    pts, F = W.load([os.path.join(W.D, r) for r in W.RUNS])
    a = np.array([p[0] for p in pts])
    y = np.array([p[1] for p in pts])
    net = np.sqrt(np.maximum(y ** 2 - F ** 2, 0))
    clear = y >= 2 * F
    gain = float(np.exp(np.mean(np.log(net[clear] / a[clear]))))

    plt.rcParams.update(PS.RC)
    plt.rcParams.update({"axes.labelsize": 12, "xtick.labelsize": 11, "ytick.labelsize": 11, "legend.fontsize": 11})
    fig, ax = PS.figure(2.7, 2.19)
    ax.set_box_aspect(0.8)
    xs = np.array([0.0, 6.3])
    ax.plot(xs, gain * xs, color=PS.INK, lw=PS.LW, label="Linear fit", zorder=2)
    ax.plot(a, y, ls="none", marker="o", ms=3.4, mfc=BLUE, mec="white", mew=0.35, color=BLUE, label="Measured",
            zorder=3)
    ax.set_xlim(0, 6.3)
    ax.set_ylim(0, 3000)
    ax.set_xticks(range(0, 7, 2))
    ax.set_yticks(range(0, 3001, 1000))
    ax.set_xlabel("Amplitude (Vpp)")
    ax.set_ylabel("Response (counts)")
    ax.legend(loc="upper left", handlelength=1.6)

    os.makedirs(OUT, exist_ok=True)
    stem = os.path.join(OUT, "fig_wavegen_amplitude")
    PS.save(fig, stem)
    with open(stem + ".csv", "w") as f:
        f.write("amplitude_vpp,rms_counts,net_counts,in_fit,fit_counts\n")
        for ai, yi, ni, c in zip(a, y, net, clear):
            f.write(f"{ai:g},{yi:.3f},{ni:.3f},{int(c)},{gain * ai:.3f}\n")
        f.write(f"off,{F:.3f},,,\n")
    print(f"{len(a)} amplitudes, fit {gain:.1f} counts per Vpp over {int(clear.sum())} -> {stem}.pdf/.svg/.png/.csv")


if __name__ == "__main__":
    main()
