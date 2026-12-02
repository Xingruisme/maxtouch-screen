#!/usr/bin/env python3
"""
SPECTRUM of the touch drive captured with the oscilloscope on 2026-11-26 - the captures of drive_scope_fig.py (same
list, same colours, same two panels: maXTouch | OnePlus, the measurement locations overlaid), frequency instead of time.

   python drive_scope_fft.py                     0-500 kHz, amplitude on a log axis (shows the floor and the weak
                                                 lines) -> drive_scope_fft.*      (the version kept, 2026-11-27)
   python drive_scope_fft.py --linear            amplitude on a linear axis -> drive_scope_fft_linear.*
   python drive_scope_fft.py --fmax 1000         another frequency range [kHz]
   python drive_scope_fft.py --db                amplitude in dB re 1 mV

What is drawn: per condition the averaged amplitude spectrum of ALL its captures (2 or 3 x 28 ms at 10 MS/s, median
removed, no filtering): Welch, Hann window, 5 ms pieces with half overlap (bins 200 Hz, line width ~300 Hz),
'spectrum' scaling x sqrt(2) - a steady sine of amplitude A reads A. The drive comes in bursts, so a drive line
reads its amplitude averaged over the whole scan (bursts and pauses together), below the burst's own amplitude in
the time figure.
The exports are 8 bit: one step is 4-8 mV, which puts a floor of about 0.04-0.15 mV under each trace.
Output: data_touchdrive/drive_scope/drive_scope_fft[_linear].{png,pdf,svg}, drive_scope_fft_<screen>.csv,
drive_scope_fft.json.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from scipy.signal import welch

import drive_scope_fig as S
import drive_sites_fig as DS
import paper_style as PS

SEG_S = 5e-3


def spectrum(names):
    """-> f [Hz], amplitude [mV] averaged (in power) over the captures"""
    P = []
    for nm in names:
        x, dt, _ = S.load(nm)
        n = int(round(SEG_S / dt))
        f, p = welch(x, 1 / dt, window="hann", nperseg=n, noverlap=n // 2, scaling="spectrum")
        P.append(p)
    return f, np.sqrt(2 * np.mean(P, 0)) * 1e3


def lines(f, a, fmin, fmax, n=3, apart=8e3):
    """the n strongest lines between fmin and fmax, at least `apart` from each other -> [(Hz, mV)]"""
    sel = np.where((f >= fmin) & (f <= fmax))[0]
    out = []
    for i in sel[np.argsort(a[sel])[::-1]]:
        if all(abs(f[i] - q) > apart for q, _ in out):
            out.append((float(f[i]), float(a[i])))
        if len(out) == n:
            break
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--fmax", type=float, default=500.0, help="right edge [kHz]")
    ap.add_argument("--linear", action="store_true", help="linear amplitude axis (files ..._linear.*) instead of log")
    ap.add_argument("--db", action="store_true", help="dB re 1 mV instead of mV")
    ap.add_argument("--scale", type=float, default=1.8, help="type size over the paper look (as drive_scope_fig.py)")
    ap.add_argument("--palette", choices=("contrast", "locations"), default="contrast",
                    help="the colour scheme, as drive_scope_fig.py --palette (same default): contrast = agar grey, chest "
                         "green, belly orange, ankle violet; locations = the colours of the locations figure")
    ap.add_argument("--titles", action="store_true", help="the screen names (maXTouch, OnePlus) above the panels")
    ap.add_argument("--legend", action="store_true", help="the key above the panels")
    ap.add_argument("--mark", action="store_true", help="mark the strongest drive line with a dashed rule and its frequency")
    ap.add_argument("--layers", help="layer order, bottom first, by the names in the key (default: the time figure's order)")
    ap.add_argument("--original", action="store_true",
                    help="the figure of 2026-11-27: with direct contact, labels Heart / Gut, the colours of the locations "
                         "figure, no ankle (kept in drive_scope/fft_before_20261129/)")
    ap.add_argument("--out", default=str(S.TD / "drive_scope"))
    a = ap.parse_args()
    a.log = not a.linear
    # since 2026-11-29 the set-ups, names and colours of drive_scope_fig.py: within agar, chest (= heart), belly (= gut)
    # and ANKLE (the T3DSO captures of 2026-11-29: 1 MS/s, so their spectrum ends at 500 kHz and anything above it
    # that reached the input is folded back below it - lines that only the ankle curve has can be such folds)
    name_of = (lambda loc: loc) if a.original else (lambda loc: S.LABEL.get(loc, loc))
    col = S.colour_of(a.palette, a.original)             # the colours of drive_scope_fig.py, by the same function
    sets = {k: [c for c in S.CAPTURES[k] if a.original or c[0] not in S.DROP] + ([] if a.original else [S.ANKLE[k]])
            for k in ("mxt", "oneplus")}
    layers = ["Within agar", "Chest", "Ankle", "Belly"]          # bottom to top; the time figure's own order if
    try:                                                                 # it has been drawn into the same folder
        layers = json.load(open(Path(a.out) / "drive_scope.json"))["screens"]["layers_bottom_to_top"]
    except (OSError, KeyError, ValueError):
        pass
    if a.layers:
        layers = [w.strip() for w in a.layers.split(",") if w.strip()]
    if not a.original:
        print("layers, bottom to top (both panels, as the time figure): " + ", ".join(layers))
    stem = "drive_scope_fft_linear" if a.linear else "drive_scope_fft"
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    summary = {}
    with plt.rc_context(PS.rc(a.scale)):
        fig, axes = PS.figure(7.0, 2.6 + 0.55 * (a.scale - 1), 1, 2, wspace=0.06)
        lims = []
        for ax, key in zip(axes, ("mxt", "oneplus")):
            rows = []
            for loc, *names in sets[key]:
                f, amp = spectrum(names)
                k = f <= a.fmax * 1e3                      # every set-up on its own frequency grid (ankle: 1 MS/s)
                rows.append((loc, f[k], amp[k], len(names)))
            keep = slice(None)
            lo = min(float(np.median(r[2])) for r in rows)
            # layer order: the SAME as in the time figure and the same in both panels (2026-11-29, user: with the
            # same colours but another order on top, the two figures did not look alike). --original: as before,
            # the highest floor underneath in each panel.
            order = (lambda r: -np.median(r[2])) if a.original else (
                lambda r: layers.index(name_of(r[0])) if name_of(r[0]) in layers else len(layers))
            for loc, f, amp, _ in sorted(rows, key=order):
                y = 20 * np.log10(np.maximum(amp, 1e-6)) if a.db else amp
                ax.plot(f / 1e3, y, lw=0.5, color=col(loc), solid_capstyle="butt")
            top = max(float(r[2][5:].max()) for r in rows)
            lims.append((lo, top))
            ax.set_ylabel("Amplitude (dB re 1 mV)" if a.db else "Amplitude (mV)")
            if a.log and not a.db:
                ax.set_yscale("log")
            ax.set_xlim(0, a.fmax)
            ax.set_xlabel("Frequency (kHz)")
            ax.set_title(DS.TITLE[key], pad=3)
            ref = max(rows, key=lambda r: r[2][keep][25:].max())                   # the strongest condition names the lines
            pk = lines(ref[1], ref[2], 20e3, a.fmax * 1e3)
            if a.mark:                          # the drive line: a dashed rule at its frequency, named beside its top.
                for q, v in pk[:1]:             # Not drawn by default since 2026-11-29 (user); --mark draws it
                    PS.vmark(ax, q / 1e3, f"{q / 1e3:.1f} kHz", scale=a.scale * 0.9)
            summary[key] = {name_of(loc): dict(captures=n, lines_khz_mv=[(round(q / 1e3, 1), round(v, 2))
                                                                 for q, v in lines(f, amp, 20e3, a.fmax * 1e3, 5)],
                                      floor_mv=float(np.median(amp[keep])))
                            for loc, f, amp, n in rows}
            for loc, f, amp, n in rows:
                print(f"{DS.TITLE[key]:9s} {name_of(loc):19s} {n} captures  lines: "
                      + "  ".join(f"{q:.1f} kHz {v:.1f} mV" for q, v in summary[key][name_of(loc)]["lines_khz_mv"])
                      + f"   floor {summary[key][name_of(loc)]['floor_mv']:.2f} mV")
            m = min(len(r[1]) for r in rows)             # the grids share their 200 Hz step
            np.savetxt(out / f"drive_scope_fft_{key}.csv", np.c_[rows[0][1][:m], *[r[2][:m] for r in rows]],
                       delimiter=",", fmt="%.5g", comments="", header="f_Hz," + ",".join(f"{name_of(r[0])}_mV" for r in rows))
        lo, top = min(l for l, _ in lims), max(t for _, t in lims)          # ONE amplitude range for both screens
        for ax in axes:
            ax.set_ylim((20 * np.log10(lo) - 6, 20 * np.log10(top) + 8) if a.db else (lo / 2, top * 4) if a.log else
                        (0, top * 1.12))
        hs = [plt.Line2D([], [], color=col(loc), lw=1.6 * a.scale, label=name_of(loc)) for loc, *_ in sets["mxt"]]
        lg = fig.legend(handles=hs, loc="outside upper center", ncol=len(hs), handlelength=1.2, columnspacing=1.0,
                        handletextpad=0.4)
        # 2026-11-29 (user): no screen names above the panels and no key; the figure is cut by the height they
        # took, so that the plots keep the size they have with them. --titles / --legend put them back.
        if not (a.original or (a.titles and a.legend)):
            fig.canvas.draw()
            want = axes[0].get_position().height * fig.get_figheight()        # plot height with titles and key [in]
            if not a.titles:
                for ax in axes:
                    ax.set_title("")
            if not a.legend:
                lg.remove()
            for _ in range(4):
                fig.canvas.draw()
                have = axes[0].get_position().height * fig.get_figheight()
                if abs(have - want) < 0.003:
                    break
                fig.set_size_inches(fig.get_figwidth(), fig.get_figheight() - (have - want))
            print(f"figure height {fig.get_figheight():.2f} in (plot {have:.2f} in high, as with titles and key)")
        # 2026-11-29 (user): each plot as WIDE and as HIGH as the plots of the time figure, at the same left edges,
        # so that the two figures line up one above the other. The boxes come from drive_scope.json in the same
        # folder (written by drive_scope_fig.py); without it, or with --titles / --legend / --original, the layout
        # above stays.
        try:
            box = None if (a.original or a.titles or a.legend) else json.load(
                open(Path(a.out) / "drive_scope.json"))["screens"]["axes_in"]
        except (OSError, KeyError, ValueError):
            box = None
        if box:
            W = box["fig"][0]
            y0, h = box["boxes"][0][1], box["boxes"][0][3]
            H = y0 + h + 0.10                    # the time figure's room under the plots, 0.1 in above them
            fig.set_layout_engine("none")
            fig.set_size_inches(W, H)
            for ax, (x0, _, w, _) in zip(axes, box["boxes"]):
                ax.set_position([x0 / W, y0 / H, w / W, h / H])
                ax.set_xticks(np.arange(0, a.fmax + 1, 200 if a.fmax > 300 else 100))     # as the layout above had them
            # the "500" under the right plot's edge would be cut by the figure's edge: the plots keep their size and
            # the pair moves left by what the label overhangs (the label on the left has room to spare)
            fig.canvas.draw()
            over = max(t.get_window_extent().x1 for t in axes[1].get_xticklabels() if t.get_text()) / fig.dpi - (W - 0.03)
            left = min(t.get_window_extent().x0 for t in [axes[0].yaxis.label]) / fig.dpi
            if over > 0:
                shift = min(over, max(0.0, left - 0.03))
                for ax in axes:
                    q = ax.get_position()
                    ax.set_position([q.x0 - shift / W, q.y0, q.width, q.height])
                if shift < over:
                    print(f"  ! the last frequency label is cut by {over - shift:.2f} in at the right edge")
            print(f"plots as in the time figure: {box['boxes'][0][2]:.2f} x {h:.2f} in each, figure {W:.2f} x {H:.2f} in")
        for ext in ("png", "pdf", "svg"):
            fig.savefig(out / f"{stem}.{ext}", dpi=300)
    json.dump(dict(segment_s=SEG_S, fmax_khz=a.fmax, screens=summary), open(out / "drive_scope_fft.json", "w"), indent=1)
    print("->", out / f"{stem}.png")


if __name__ == "__main__":
    main()
