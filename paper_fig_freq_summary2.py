#!/usr/bin/env python3
"""
Paper figure (Fig. 8, version asked for on 2026-11-27): frequency response of the two screens, 100-500 kHz, two panels
one above the other at print size for one column (3.5 in):
  a  maXTouch tablet: panel a of paper_fig_freq_summary.py WITHOUT the direct-contact line (within agar, on body
     belly, on body heart - see that file's header for where each comes from; WITHIN AGAR is since 2026-11-28 the
     long agar block recorded with the MSP430 board, see AGAR_LONG below, on both panels the same block; the heart
     curve is the run whose folder is named shoulder2finger, see the LABEL CORRECTION there)
     + on body ankle (added 2026-11-27): stent_probe_onbody_ankle2finger_nognd_1mA_20261122_192723, the ungrounded
     ankle-to-finger sweep of 2026-11-22 19:27 (1 mA, same evening and grid as the heart curve; the "Ungrounded"
     curve of panel b of the old figure). No ankle sweep exists on the OnePlus.
  b  the same four set-ups on the OnePlus Pad (since 2026-11-28): the sweeps of 2026-11-28 20:01-20:30 listed in
     ONEPLUS below - agar (the LONG agar block, run longblockagar_20261128_205722, since 2026-11-28 21:35; before
     that the 30 cm block, agar_20261128_200154), gut2finger (shown as belly), heart2finger, ankle2finger - recorded with
     screen-bloodflow-core-main/pad_body_sweep.py --board msp: the MSP430 board, SQUARE wave 3.3 Vpp through 820 Ohm
     (level 1A: 2.5 mApp into 500 Ohm at most 4 mApp), 34 carriers 100-501 kHz (16 MHz / N, about 5 % apart), 2 on
     / off blocks of 2 s each. Same colours and markers as panel a, one legend for both panels.
     Until then panel b held the hand-to-finger sweep of 2026-11-14 (0.1 mA, Teensy; ONEPLUS_1114, not drawn now).
     THE "OFF" BLOCKS OF THESE SWEEPS ARE NOT CARRIER-FREE: in an off step this board keeps the carrier running on
     P1.3 and only moves the switch to VREF (residual at E+ about -36 dB, 'levels' of the same day), and the Pad's map
     keeps running in the off blocks of 100-115 and 198-373 kHz. Only the on blocks are used here, against the
     control run of 2026-11-14 - which was recorded with ANOTHER Pad unit (adb T8UC..., the sweeps: DM5D...); no
     control exists yet for this unit (pad_body_sweep.py run --no-tx).
The ground panel (old b) is not shown. paper_fig_freq_summary.py and its figure stay as they are.

   python paper_fig_freq_summary2.py                  y = SNR (dB)                      -> fig_freq_summary2.*
   python paper_fig_freq_summary2.py --y amplitude    y = amplitude in sensor counts    -> fig_freq_summary2_amplitude.*
   python paper_fig_freq_summary2.py --pad-carrier 184.3   also mark the OnePlus BER carrier on panel b (the
                                                      159.6 kHz mark is on the maXTouch panel only) -> ..._padmark.*
   python paper_fig_freq_summary2.py --heart-1124     the other heart sweep, of 2026-11-24 (stent_probe_onbody_
                                                      heart2finger_nognd_1mA_20261124_135555, +10.4 dB), in place of
                                                      the 2026-11-22 one           -> fig_freq_summary2_heart1124*.*

   python paper_fig_freq_summary2.py --pad-metric roi [--pad-roi 4]      OnePlus panel = the change inside a FIXED
                                                      region of interest (ROI) around the touch -> ..._roi*.*

OnePlus measure (--pad-metric), 2026-11-29:
  median (the figure so far)  rms frame-to-frame change of the MEDIAN node of the map. A node away from the touch
          only tells whether the map is refreshing (about 2 counts) or standing still (0): this measure is close to
          two-valued. That is a property of the measure, NOT of the Pad (my wording before 2026-11-29 was wrong).
  roi     rms frame-to-frame change inside the ROI = a square of (2 x --pad-roi + 1) nodes a side (default 9 x 9),
          centred on the touch = the node with the highest median value over the whole recording. One ROI per
          recording, the same for all its carriers (the finger is at another place in every recording). The touched
          nodes answer the carrier in levels: 78-276 counts at the peak (100-122 kHz), 4-9 counts at 156-434 kHz
          (median), 0 above ~450 kHz, the two repetitions of a carrier within 1-2.4 dB of each other.
          The control run (finger on, nothing transmitted, 2026-11-14, another Pad unit) gets its own ROI the same
          way; its rms over the carriers (3.2 counts: 62 of 66 blocks read 0, four hold a finger movement) is the
          0 dB level.

   python paper_fig_freq_summary2.py --separate --pad-metric roi         ONE FIGURE PER DEVICE (asked for on
                                                      2026-11-29): fig_freq_maxtouch.* and fig_freq_oneplus_roi.*,
                                                      no panel letters, no device name in the panel, LINEAR
                                                      frequency axis, SNR axis 0-60 dB on both (--ya / --yb change
                                                      it), each with its own key INSIDE the plot (top, at the first
                                                      place from the right where it touches no curve), plain lines
                                                      without markers, 3.5 in wide, type 1.6 x the paper look
                                                      (--width / --height / --scale change that).
                                                      The OnePlus figure marks its
                                                      strongest carrier = the one with the highest mean SNR over
                                                      the curves drawn; the maXTouch one keeps the 159.6 kHz mark.
                                                      A value below 0 dB is drawn on the axis line.

Nothing is re-recorded. What each axis means:
  SNR        maXTouch: scan-to-scan change of the node, carrier on over carrier off, best node of Y0-Y3 (as before).
             OnePlus:  20 log10 (map activity with the carrier on / rms of the same measure over the carriers of the
                       control run: finger on, nothing transmitted), not below 0 dB (as panel c of the old figure).
                       The Pad's debug map stands still without a carrier, so its own off blocks read 0 and an
                       on / off ratio does not exist; the curve is close to two-valued (the map runs, or it does not).
  amplitude  maXTouch: rms scan-to-scan change in the carrier-on blocks, same node [counts] (log axis).
             OnePlus:  map activity = rms frame-to-frame change of a node in the carrier-on blocks, median node
                       [counts] (phone_body_sweep.activity_curve).
The two panels are still not on one footing: the maXTouch sweeps are a 1 mA sine (Teensy + AD9833) on a 2.5 % grid,
the OnePlus sweeps a square wave of the MSP430 board at its top level on a 5 % grid; and the OnePlus measure is close
to two-valued (map runs / stands still), so its dB are not the maXTouch dB.

Output: data_maxtouch/paper_fig_freq_sweep/ (fig_freq_summary2[_amplitude].{pdf,png,svg}, fig_freq_summary2_a.csv,
fig_freq_summary2_b.csv)
"""
from __future__ import annotations

import argparse
import contextlib
import csv
import io
import json
import os
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.ticker import FixedFormatter, FixedLocator, NullFormatter

import body_current_sweeps as BC
import paper_style as PS
from paper_fig_freq_summary import A, over_control
from paper_fig_freq_sweep import CARRIER, D

HERE = Path(__file__).resolve().parent
PAD_DIR = HERE.parent / "screen-bloodflow-core-main"
sys.path.append(str(PAD_DIR))
import phone_body_sweep as PBS                  # noqa: E402  (activity_curve only)

PAD_RUNS = PAD_DIR / "data_oneplus" / "body_sweep"
# (label, run folder under PAD_RUNS, colour, marker). For the panel-a set-ups use panel a's colours and markers:
#   ("Within agar", "<run>", "#222222", "D"), ("On body, belly", "<run>", "#D55E00", "^"),
#   ("On body, heart", "<run>", "#009E73", "s")
ONEPLUS = [("Within agar", "agar_20261128_200154", "#222222", "D"),     # the 30 cm agar block (site agar_30cm) -
           # again since 2026-11-29 (user: "replace the long agar block with the 30 cm agar block" on both devices);
           # 2026-11-28 21:35 to then the LONG block, PAD_AGAR_LONG, still drawn with --agar-long
           ("On body, belly", "gut2finger_20261128_201703", "#D55E00", "^"),          # site recorded as 'gut'
           # the Chest curve = the heart-to-finger sweep of 2026-11-28 (the user's choice, 2026-11-29 evening, after
           # the chest-to-finger sweep of 2026-11-29 16:02 had stood here for an hour). --pad-chest-1129 draws that
           # one (PAD_CHEST_1129: the first OnePlus sweep with carrier-free off blocks, 33 carriers 100-471 kHz; its
           # meta.json says phantom / no current although a person was connected - run with --phantom, not changed).
           ("On body, heart", "heart2finger_20261128_201000", "#009E73", "s"),
           ("On body, ankle", "ankle2finger_20261128_202533", "#6a4fb5", "o")]
PAD_CHEST_1129 = "chest2finger_20261129_160237"
PAD_AGAR_LONG = "longblockagar_20261128_205722"
ONEPLUS_1114 = [("On body, hand (0.1 mA)", "hand_1k_500k_20261114_211114", "#0072B2", "o")]   # panel b until 2026-11-28
ONEPLUS_CONTROL = "ctl_20261114_210534"         # finger on, nothing transmitted
F0, F1 = 100e3, 500e3
# panel a's agar curve since 2026-11-28 21:45: the LONG agar block, recorded that evening with the MSP430 board
# (msp_maxtouch_probe.py: square wave, level 1A, off blocks with the carrier off the pin, 61 carriers on 16 MHz / N).
# The three body curves of panel a are still the 1 mA sine sweeps of the Teensy board - NOT the same transmitter.
# --agar-1023 draws the earlier agar sweep (stent_probe_phantom_sweep_20261023_151820, Teensy, 1 mA) instead.
AGAR_LONG = ("Within agar", "stent_probe_longblockagar_msp_20261128_212415", "#222222", "D")
# 2026-11-29 (user): the long block is no longer the default on either panel. Default again = the agar sweeps used
# before 2026-11-28: maXTouch stent_probe_phantom_sweep_20261023_151820 (list A of paper_fig_freq_summary.py; the
# user's choice of 2026-11-26 over the two 11-22 distance sweeps - the one NAMED 30 cm, stent_probe_withinagar_
# distance30cm_nognd_1mA_20261122_123127, peaks at only 15.6 dB), OnePlus agar_20261128_200154 (site agar_30cm).
# --agar-long draws the long block on both panels (files ..._agarlong).
ANKLE = ("On body, ankle", "stent_probe_onbody_ankle2finger_nognd_1mA_20261122_192723", "#6a4fb5", "o")
HEART_1124 = ("On body, heart", "stent_probe_onbody_heart2finger_nognd_1mA_20261124_135555", "#009E73", "s")
YB = (-10, 40)                                  # SNR axis of the OnePlus panel [dB]
# what the legend and the CSV files call the set-ups (asked for on 2026-11-29: "chest, belly, ankle"). The lists
# above and paper_fig_freq_summary.py keep their names; 'Chest' is the heart location (electrode over the heart).
LABEL = {"On body, heart": "Chest", "On body, belly": "Belly", "On body, ankle": "Ankle"}
LEGEND_ORDER = ["Within agar", "Chest", "Belly", "Ankle"]
SCALE = 1.25
H = 4.1


def maxtouch(d):
    """-> carriers [Hz], SNR [dB], amplitude [counts] (carrier-on rms of the best Y0-Y3 node)"""
    with contextlib.redirect_stdout(io.StringIO()):
        meta, _, aux = BC.load(os.path.join(D, d))
    car = np.array(aux["car"])
    rows = [BC.block_rms(aux, meta, f) for f in aux["car"]]
    return car, np.array([r[2] for r in rows]), np.array([r[0] for r in rows])


def roi_curve(d, half):
    """-> carriers [Hz], rms frame-to-frame change inside the ROI in the carrier-on blocks [counts], ROI (r0, r1,
    c0, c1; ends exclusive). ROI = square of 2 * half + 1 nodes centred on the touch (highest median node of the
    recording), fixed for the whole recording; blocks and guards as phone_body_sweep.activity_curve."""
    z = np.load(d / "frames.npz")
    F, t = z["F"].astype(float), z["t"]
    m = json.loads((d / "meta.json").read_text())
    r, c = np.unravel_index(np.median(F, 0).argmax(), F.shape[1:])
    roi = (max(0, r - half), min(F.shape[1], r + half + 1), max(0, c - half), min(F.shape[2], c + half + 1))
    dF = np.diff(F[:, roi[0]:roi[1], roi[2]:roi[3]], axis=0).reshape(len(F) - 1, -1)
    t0, b = m["t_first"], m["args"]["block"]
    f, on = [], []
    for ci, hz in enumerate(m["carriers_hz_actual"]):
        idx = [np.where((t[:-1] >= t0 + bl["on"] + PBS.SW.GUARD_START_S) & (t[1:] <= t0 + bl["on"] + b - PBS.SW.GUARD_END_S))[0]
               for bl in m["blocks"] if bl["carrier"] == ci]
        idx = np.concatenate(idx) if idx else np.array([], int)
        if len(idx):
            f.append(float(hz)); on.append(float(np.sqrt((dF[idx] ** 2).mean())))
    return np.array(f), np.array(on), roi


def oneplus(run, floor, metric="median", half=4):
    """-> carriers [Hz], dB over the control's quiet level, the measure itself [counts]"""
    if metric == "roi":
        f, on, _ = roi_curve(PAD_RUNS / run, half)
    else:
        rows = PBS.activity_curve(PAD_RUNS / run)
        f, on = np.array([r["f"] for r in rows]), np.array([r["on"] for r in rows])
    return f, 20 * np.log10(np.maximum(on, floor) / floor), on


def separate(a, mx, pad, stem):
    """one figure per device (see the header): linear frequency axis, SNR 0-60 dB, own key, no letters / names"""
    tail = stem[len("fig_freq_summary2"):]
    for dev, rows, ylim in (("maxtouch", mx, a.ya or (0, 60)), ("oneplus", pad, a.yb or (0, 60))):
        with plt.rc_context(PS.rc(a.scale)):
            fig, ax = PS.figure(a.width, a.height, 1, 1)
            fig.get_layout_engine().set(h_pad=0.07, w_pad=0.04)      # room above a curve that reaches the top of the axis
            for i, (n, col, mk, v) in enumerate(rows):
                keep = (v[0] >= F0 * 0.985) & (v[0] <= F1 * 1.015)
                PS.trace(ax, v[0][keep] / 1e3, np.clip(v[1][keep], ylim[0], None), col, "none", 1, label=n,
                         clip_on=False)                              # plain lines, no markers (2026-11-29, user)
            ax.set_xlim(F0 / 1e3 - 12, F1 / 1e3 + 12)
            ax.set_xticks([100, 200, 300, 400, 500])
            ax.set_xlabel("Carrier frequency (kHz)")
            ax.set_ylim(*ylim)
            ax.set_yticks(np.arange(ylim[0], ylim[1] + 1, 20 if ylim[1] - ylim[0] > 40 else 10))
            ax.set_ylabel("SNR (dB)")
            if dev == "maxtouch":
                PS.vmark(ax, CARRIER / 1e3, "159.6 kHz", scale=a.scale)
            else:                               # the strongest carrier: highest mean SNR over the curves drawn
                grid = rows[0][3][0]
                same = [r[3] for r in rows if len(r[3][0]) == len(grid) and np.allclose(r[3][0], grid, rtol=2e-3)]
                mean = np.mean([v[1] for v in same], axis=0)
                k = int(np.argmax(mean))
                PS.vmark(ax, grid[k] / 1e3, f"{grid[k] / 1e3:.1f} kHz", scale=a.scale)
                print(f"OnePlus strongest carrier: {grid[k] / 1e3:.1f} kHz, mean {mean[k]:.1f} dB over {len(same)} curves "
                      f"({', '.join(f'{r[0]} {r[3][1][k]:.1f}' for r in rows if any(r[3] is q for q in same))}); next: "
                      + ", ".join(f"{grid[j] / 1e3:.1f} kHz {mean[j]:.1f} dB" for j in np.argsort(mean)[::-1][1:3]))
            PS.finish(ax)
            hs, ls = ax.get_legend_handles_labels()
            order = sorted(range(len(ls)), key=lambda i: LEGEND_ORDER.index(ls[i]) if ls[i] in LEGEND_ORDER else 99)
            # the key INSIDE the plot, one entry per row (2026-11-29, user), at the top, as far right as it goes
            # without touching a curve or the frequency mark: the first free place from the right edge leftwards
            fig.canvas.draw()
            pts = []
            for ln in ax.get_lines():
                x, y = np.asarray(ln.get_xdata(), float), np.asarray(ln.get_ydata(), float)
                if len(x) > 2:                  # a curve: its points and the segments between them
                    xi = np.linspace(x.min(), x.max(), 3000)
                    pts.append(ax.transData.transform(np.c_[xi, np.interp(xi, x, y)]))
            pts = np.vstack(pts)
            texts = [t.get_window_extent() for t in ax.texts]
            for right in np.arange(1.0, 0.29, -0.01):
                lg = ax.legend([hs[i] for i in order], [ls[i] for i in order], loc="upper right",
                               bbox_to_anchor=(right, 1.0), ncol=1, handlelength=1.2, handletextpad=0.3,
                               labelspacing=0.35, borderaxespad=0.15)
                fig.canvas.draw()
                bb = lg.get_window_extent().expanded(1.04, 1.06)
                hit = ((pts[:, 0] > bb.x0) & (pts[:, 0] < bb.x1) & (pts[:, 1] > bb.y0) & (pts[:, 1] < bb.y1)).any()
                if not hit and not any(bb.overlaps(t) for t in texts):
                    break
            else:
                print(f"  ! {dev}: no free place for the key inside the plot - it overlaps a curve")
            name = f"fig_freq_{dev}" + (tail if dev == "oneplus" else tail.replace("_roi", "").replace("_chest1129", ""))
            PS.save(fig, os.path.join(a.out, name))
            print("->", os.path.join(a.out, name + ".png"))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--y", default="snr", choices=("snr", "amplitude"))
    ap.add_argument("--heart-1124", action="store_true", help="the 2026-11-24 heart sweep in place of the 2026-11-22 one")
    ap.add_argument("--agar-long", action="store_true",
                    help="agar curve of both panels = the long agar block of 2026-11-28 (MSP430 board) instead of the "
                         "30 cm block -> files ..._agarlong")
    ap.add_argument("--agar-1023", action="store_true", help=argparse.SUPPRESS)      # the default again since 2026-11-29
    lim = lambda t: tuple(float(x) for x in t.split(":"))
    ap.add_argument("--ya", type=lim, metavar="LO:HI", help="SNR axis of the maXTouch panel (default -5:80) "
                                                             "-> files ..._ya<lo>_<hi>")
    ap.add_argument("--yb", type=lim, metavar="LO:HI", help=f"SNR axis of the OnePlus panel (default {YB[0]}:{YB[1]}) "
                                                             "-> files ..._yb<lo>_<hi>")
    ap.add_argument("--pad-carrier", type=float, metavar="KHZ",
                    help="mark this carrier on the OnePlus panel (the one chosen for the OnePlus BER, e.g. 184.3) "
                         "-> files ..._padmark")
    ap.add_argument("--pad-chest-1129", action="store_true",
                    help="OnePlus Chest curve = the chest-to-finger sweep of 2026-11-29 16:02 instead of the heart-to-"
                         "finger sweep of 2026-11-28 -> files ..._chest1129")
    ap.add_argument("--pad-metric", choices=("median", "roi"), default="median",
                    help="OnePlus measure: median node of the map (the figure so far) or the change inside a fixed "
                         "ROI around the touch -> files ..._roi")
    ap.add_argument("--pad-roi", type=int, default=4, metavar="N",
                    help="--pad-metric roi: half size of the ROI in nodes (default 4 = 9 x 9 nodes)")
    ap.add_argument("--separate", action="store_true",
                    help="one figure per device: linear frequency axis, SNR 0-60 dB, no panel letters or device names, "
                         "the OnePlus one with its strongest carrier marked -> fig_freq_maxtouch.*, fig_freq_oneplus*.*")
    ap.add_argument("--scale", type=float, default=1.6,
                    help="--separate: type size over the paper look (1 = labels 8 pt, ticks and key 7 pt; default 1.6 = "
                         "12.8 / 11.2 pt; the two-panel figure uses 1.25)")
    ap.add_argument("--width", type=float, default=3.5, help="--separate: figure width [in] (default 3.5, one column)")
    ap.add_argument("--height", type=float, default=2.6, help="--separate: figure height [in] (default 2.6)")
    ap.add_argument("--out", default=os.path.join(D, "paper_fig_freq_sweep"))
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    k = 1 if a.y == "snr" else 2
    stem = ("fig_freq_summary2" + ("_heart1124" if a.heart_1124 else "") + ("_agarlong" if a.agar_long else "")
            + ("_padmark" if a.pad_carrier else "") + ("_chest1129" if a.pad_chest_1129 else "")
            + ("_roi" + (f"{2 * a.pad_roi + 1}" if a.pad_roi != 4 else "") if a.pad_metric == "roi" else "")
            + (f"_ya{a.ya[0]:g}_{a.ya[1]:g}" if a.ya else "") + (f"_yb{a.yb[0]:g}_{a.yb[1]:g}" if a.yb else ""))
    sweeps = [HEART_1124 if (a.heart_1124 and "20261122_195031" in d) else (n, d, col, mk) for n, d, col, mk in A + [ANKLE]]
    if a.agar_long:
        sweeps = [AGAR_LONG if n == "Within agar" else (n, d, col, mk) for n, d, col, mk in sweeps]
        ONEPLUS[:] = [(n, PAD_AGAR_LONG if n == "Within agar" else d, col, mk) for n, d, col, mk in ONEPLUS]
    mx = [(LABEL.get(n, n), col, mk, maxtouch(d)) for n, d, col, mk in sweeps]
    if a.pad_chest_1129:
        ONEPLUS[:] = [(n, PAD_CHEST_1129 if n == "On body, heart" else d, col, mk) for n, d, col, mk in ONEPLUS]
    if a.pad_metric == "roi":
        ctl = roi_curve(PAD_RUNS / ONEPLUS_CONTROL, a.pad_roi)[1]
        rois = {d: roi_curve(PAD_RUNS / d, a.pad_roi)[2] for _, d, *_ in ONEPLUS}
    else:
        ctl = np.array([r["on"] for r in PBS.activity_curve(PAD_RUNS / ONEPLUS_CONTROL)])
    _, floor = over_control(ctl, ctl)
    pad = [(LABEL.get(n, n), col, mk, oneplus(d, floor, a.pad_metric, a.pad_roi)) for n, d, col, mk in ONEPLUS]

    with open(os.path.join(a.out, stem + "_a.csv"), "w", newline="") as f:      # one row per sweep and carrier (the
        w = csv.writer(f); w.writerow(["sweep", "run", "carrier_hz", "snr_db", "amplitude_counts"])   # sweeps no longer
        for (n, _, _, v), (_, d, *_) in zip(mx, sweeps):                                             # share one grid)
            w.writerows([n, d, f"{x:.1f}", f"{y:.3f}", f"{z:.3f}"] for x, y, z in zip(*v))
    with open(os.path.join(a.out, stem + "_b.csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["sweep", "run", "control_rms_counts", "carrier_hz", "db_over_control",
                    "roi_change_counts" if a.pad_metric == "roi" else "activity_counts"] + (["roi_rows", "roi_cols"] if a.pad_metric == "roi" else []))
        for (n, *_), (_, d, *_) in zip(pad, ONEPLUS):
            fx, db, on = next(v[3] for v in pad if v[0] == n)      # n = the label as drawn
            more = [f"{rois[d][0]}-{rois[d][1] - 1}", f"{rois[d][2]}-{rois[d][3] - 1}"] if a.pad_metric == "roi" else []
            w.writerows([n, d, f"{floor:.4f}", f"{x:.1f}", f"{y:.2f}", f"{z:.3f}"] + more for x, y, z in zip(fx, db, on))

    if a.separate:
        separate(a, mx, pad, stem)
        return
    with plt.rc_context(PS.rc(SCALE)):
        fig, (ax1, ax2) = PS.figure(3.5, H, 2, 1, hspace=0.05)
        same = [r[0] for r in mx] == [r[0] for r in pad]              # the same set-ups in both panels: one legend
        for ax, rows, every, name in ((ax1, mx, 8, "maXTouch"), (ax2, pad, 4 if same else 1, "OnePlus")):
            for i, (n, col, mk, v) in enumerate(rows):
                keep = (v[0] >= F0 * 0.985) & (v[0] <= F1 * 1.015)
                PS.trace(ax, v[0][keep] / 1e3, v[k][keep], col, mk, (2 * i, every) if every > 1 else 1, label=n)
            ticks = [100, 200, 300, 400, 500]
            ax.set_xscale("log")
            ax.xaxis.set_major_locator(FixedLocator(ticks))
            ax.xaxis.set_major_formatter(FixedFormatter([str(t) for t in ticks]))
            ax.xaxis.set_minor_formatter(NullFormatter())
            ax.set_xlim(F0 / 1e3 * 0.97, F1 / 1e3 * 1.03)
            ax.set_xlabel("Carrier frequency (kHz)")
            if ax is ax1:                       # the maXTouch carrier; not marked on the OnePlus panel (2026-11-28:
                PS.vmark(ax, CARRIER / 1e3, "159.6 kHz", scale=SCALE)   # the Pad does not answer there - confusing)
            elif a.pad_carrier:
                PS.vmark(ax, a.pad_carrier, f"{a.pad_carrier:g} kHz", scale=SCALE)
            ax.annotate(name, xy=(1, 1), xycoords="axes fraction", xytext=(-2, -2), textcoords="offset points",
                        ha="right", va="top", fontsize=PS.FS_TICK * SCALE, color=PS.INK)
            PS.finish(ax)
            if ax is ax1 or not same:
                hs, ls = ax.get_legend_handles_labels()
                order = sorted(range(len(ls)), key=lambda i: LEGEND_ORDER.index(ls[i]) if ls[i] in LEGEND_ORDER else 99)
                ax.legend([hs[i] for i in order], [ls[i] for i in order], loc="lower left", bbox_to_anchor=(-0.105, 1.0),
                          ncol=4 if all(l in LEGEND_ORDER for l in ls) else 2, handlelength=1.2, columnspacing=0.7,
                          handletextpad=0.3)
        if a.y == "snr":
            top = 80 if max(v[3][1].max() for v in mx) > 62 else 65          # the long-block agar sweep peaks at 71.7 dB
            # OnePlus -10..40 dB (YB, asked for on 2026-11-28 22:05): its curves top out near 24 dB, and a curve at
            # 0 dB (the map stands still) stays visible above the axis line. maXTouch -5..top: every peak inside.
            # The two panels therefore do NOT share one scale.
            for ax, (lo, hi) in ((ax1, a.ya or (-5, top)), (ax2, a.yb or YB)):
                st = 10 if hi - lo <= 60 else 20
                ax.set_ylim(lo, hi); ax.set_yticks(range(int(np.ceil(lo / st)) * st, int(hi) + 1, st))
                ax.set_ylabel("SNR (dB)")
        else:
            ax1.set_yscale("log"); ax1.set_ylabel("Amplitude (counts)")
            if a.pad_metric == "roi":                # 0 (the map stands still) is drawn on the axis line
                for ln in ax2.get_lines():
                    ln.set_ydata(np.maximum(ln.get_ydata(), 0.5))
                ax2.set_yscale("log"); ax2.set_ylim(0.5, 1.6 * max(v[3][2].max() for v in pad))
                ax2.set_ylabel("Change in touch ROI (counts)")
            else:
                ax2.set_ylim(-0.2, max(3.0, 1.15 * max(v[3][2].max() for v in pad))); ax2.set_ylabel("Map activity (counts)")
        one_row = all(n in LEGEND_ORDER for n, *_ in mx)                # the short labels: the key is one row
        PS.panel(ax1, "a", dx=-27, dy=6.6 if one_row else 12.25, scale=SCALE)
        PS.panel(ax2, "b", dx=-27, dy=3, scale=SCALE)
        PS.save(fig, os.path.join(a.out, stem + ("" if a.y == "snr" else "_amplitude")))

    for dev, rows in (("maXTouch", mx), ("OnePlus", pad)):
        for n, _, _, v in rows:
            keep = (v[0] >= F0 * 0.985) & (v[0] <= F1 * 1.015)
            fx, db, amp = v[0][keep], v[1][keep], v[2][keep]
            print(f"{dev:9s} {n:24s} {keep.sum():3d} carriers in range; peak {db.max():5.1f} dB / {amp.max():7.2f} counts at "
                  f"{fx[db.argmax()] / 1e3:6.1f} kHz; nearest to 159.6 kHz: {db[np.argmin(abs(fx - CARRIER))]:5.1f} dB "
                  f"({fx[np.argmin(abs(fx - CARRIER))] / 1e3:.1f} kHz)")
    print(f"OnePlus quiet level (control run, rms over its carriers): {floor:.3f} counts"
          + (f"   [measure: change inside a {2 * a.pad_roi + 1} x {2 * a.pad_roi + 1} ROI at the touch]" if a.pad_metric == "roi" else
             "   [measure: median node of the map]"))
    if a.pad_metric == "roi":
        for n, d, *_ in ONEPLUS:
            r = rois[d]
            print(f"  ROI {LABEL.get(n, n):16s} rows {r[0]}-{r[1] - 1}, columns {r[2]}-{r[3] - 1}  ({d})")
    print("->", os.path.join(a.out, stem + ("" if a.y == "snr" else "_amplitude") + ".png"))


if __name__ == "__main__":
    main()
