#!/usr/bin/env python3
"""
Paper figure: maXTouch response against the wave generator's amplitude (2026-11-24, direct contact, 168 kHz sine),
linear axes - the left panel of wavegen_amplitude_plot.py in the paper look of paper_fig_ber_snr_final.py
(paper_style.py, 2.7 x 2.19 in, plot box 0.8 x its width, labels 12 pt, ticks and legend 11 pt).
Measured = rms of the screen delta over the 4 strongest nodes at each amplitude (wavegen_response.py); the line is the
linear fit through the origin over the amplitudes at least 6 dB above the generator-off level (437 counts per Vpp).
data() and draw() are also used by paper_fig_freq_drive_row.py (panel d of that row).
2026-12-04 (user: "merge the result in fig d"): run_sets() / draw_sets() put the second amplitude run
(wavegen_agar_168kHz_20261204_000835, 0.65-3.3 Vpp, ~1180 counts per Vpp) next to the 2026-11-24 runs (~437 counts per
Vpp), each with its own fit through the origin - the two gains differ 2.7x, one common fit would describe neither.
wavegen_agar_168kHz_20261204_000329 is left out: only its generator-off step was recorded, at 1525 counts (carrier on).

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


TEAL = PS.STYLE["fsk"]["color"]
RUN2 = ["wavegen_agar_168kHz_20261204_000835"]
RUN_SETS = [("168 kHz", W.RUNS, BLUE, "o"), ("159 kHz", RUN2, TEAL, "s")]   # label, run folders, colour, marker
# run 2 was at 159 kHz (user, 2026-12-04; its meta.json said 168 kHz = the --freq default, corrected with a note)


def data(runs=None):
    """-> amplitudes [Vpp], rms response [counts], generator-off level F, net response, in-fit mask, gain [counts/Vpp]"""
    pts, F = W.load([os.path.join(W.D, r) for r in (runs or W.RUNS)])
    a = np.array([p[0] for p in pts])
    y = np.array([p[1] for p in pts])
    net = np.sqrt(np.maximum(y ** 2 - F ** 2, 0))
    clear = y >= 2 * F
    gain = float(np.exp(np.mean(np.log(net[clear] / a[clear]))))
    return a, y, F, net, clear, gain


def draw(ax, a, y, gain, scale=1.0, fit_ls="-", ms=3.4):
    """fit line, measured points, axes and key on ax; scale = line and marker size over the paper look; fit_ls = the
    fit line's style, ms = marker size at scale 1 (paper_fig_freq_drive_row.py: dotted fit, larger points)"""
    xs = np.array([0.0, 6.3])
    ax.plot(xs, gain * xs, color=PS.INK, lw=PS.LW * scale, ls=fit_ls, label="Linear fit", zorder=2)
    ax.plot(a, y, ls="none", marker="o", ms=ms * scale, mfc=BLUE, mec="white", mew=0.35 * scale, color=BLUE,
            label="Measured", zorder=3)
    ax.set_xlim(0, 6.3)
    ax.set_ylim(0, 3000)
    ax.set_xticks(range(0, 7, 2))
    ax.set_yticks(range(0, 3001, 1000))
    ax.set_xlabel("Amplitude (Vpp)")
    ax.set_ylabel("Response (counts)")
    ax.legend(loc="upper left", handlelength=1.6)


def run_sets():
    """-> [(label, colour, marker, data(runs)), ...] for RUN_SETS"""
    return [(lab, col, mk, data(runs)) for lab, runs, col, mk in RUN_SETS]


def draw_sets(ax, sets, scale=1.0, fit_ls=":", ms=3.4, xmax=3.3, ymax=4000):
    """every run set: its own fit line (same colour, fit_ls) and its points; x 0-xmax Vpp (points beyond are not drawn)"""
    xs = np.array([0.0, xmax])
    for lab, col, mk, (a, y, F, net, clear, gain) in sets:
        ax.plot(xs, gain * xs, color=col, lw=PS.LW * scale, ls=fit_ls, zorder=2)
        k = a <= xmax + 1e-9
        ax.plot(a[k], y[k], ls="none", marker=mk, ms=ms * scale, mfc=col, mec="white", mew=0.35 * scale, color=col,
                label=lab, zorder=3, clip_on=False)
    ax.plot([], [], color=PS.INK, lw=PS.LW * scale, ls=fit_ls, label="Linear fit")
    ax.set_xlim(0, xmax)
    ax.set_ylim(0, ymax)
    ax.set_xticks(range(0, int(xmax) + 1))
    ax.set_yticks(range(0, ymax + 1, 1000))
    ax.set_xlabel("Amplitude (Vpp)")
    ax.set_ylabel("Response (counts)")
    ax.legend(loc="upper left", handlelength=1.6)


def write_sets_csv(path, sets):
    with open(path, "w") as f:
        f.write("set,amplitude_vpp,rms_counts,net_counts,in_fit,fit_counts,gain_counts_per_vpp\n")
        for lab, _, _, (a, y, F, net, clear, gain) in sets:
            for ai, yi, ni, c in zip(a, y, net, clear):
                f.write(f"{lab},{ai:g},{yi:.3f},{ni:.3f},{int(c)},{gain * ai:.3f},{gain:.2f}\n")
            f.write(f"{lab},off,{F:.3f},,,,\n")


def main():
    a, y, F, net, clear, gain = data()

    plt.rcParams.update(PS.RC)
    plt.rcParams.update({"axes.labelsize": 12, "xtick.labelsize": 11, "ytick.labelsize": 11, "legend.fontsize": 11})
    fig, ax = PS.figure(2.7, 2.19)
    ax.set_box_aspect(0.8)
    draw(ax, a, y, gain)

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
