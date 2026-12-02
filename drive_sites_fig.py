#!/usr/bin/env python3
"""
The touch drive of the two screens picked up by the TeensyTRX receiver (A0) at several BODY LOCATIONS, one panel per
screen ("External screen" = the maXTouch tablet, "OnePlus" = the OnePlus tablet), the locations overlaid in one colour
each on one time axis - the layout of the slide of 2026-11-26 (10 ms, one scan burst 2 ms after the left edge).

Recordings (receive only, the AD9833 stays off; the finger of the person wearing the electrode touches the screen):
   OnePlus tablet (EVK unplugged from USB):
      python touch_drive_rx.py run --label oneplus_<site> --site <site> --free 15 --no-evk --yes
   maXTouch tablet (EVK on USB):
      python touch_drive_rx.py run --label mxt_<site> --site <site> --free 15 --yes
   <site> = shoulder, back, knee, ankle (or any other name); hold the finger on the screen, or tap a few times.
Figure:
   python drive_sites_fig.py                      newest td_mxt_<site>_* / td_oneplus_<site>_* of every site found
   python drive_sites_fig.py --mxt Shoulder=data_touchdrive/td_... Ankle=... --oneplus "Direct contact"=...
   options: --win 10 (ms)  --pre 2 (ms before the burst)  --raw / --filtered (both panels raw / band-passed)
            --out <folder>

What is drawn: A0 samples (12 bit, 3.3 V full scale; 1 MS/s), median removed. External screen: RAW, no filtering.
OnePlus: band-passed to its drive band (88-104 kHz, 4th-order Butterworth, zero phase) and the panel title says so -
its raw trace is mostly a steady 22.95 kHz comb that does not change with the finger (--raw shows it). The comb's
4th line (91.8 kHz) lies inside that band; it is removed with a narrow notch (+-0.4 kHz at the line's measured
frequency, zero phase) - say so in the caption.
Which 10 ms: the scan bursts are found in the envelope (0.1 ms blocks) of a band where that screen's drive sits -
   maXTouch 5-490 kHz (its bursts are far above everything else), OnePlus 88-104 kHz (lines at 93.9 / 95.9 / 98.5 kHz
   appear with the finger on, bursts every 8.3 ms; the raw OnePlus trace also carries a steady 22.95 kHz comb that does
   NOT change with the finger, 2026-11-26). Finger-on time first: where the band level (0.1 s steps) clearly switches,
   only the steps above the geometric mean of its 10th and 95th percentile are used. Typical burst height = 75th percentile of the envelope maxima of 12 ms
   pieces (one-off events and finger-off time drop out); a burst = envelope over half of it after >= 1 ms below it,
   peak within 0.7-1.4x of it, and - a scan can hold several bursts - only the burst after the longest pause of the
   cycle (the scan's first burst), so every trace starts at the same point of the scan; of those, the one whose
   window has the MEDIAN peak-to-peak is shown (a typical one, not the best), starting --pre ms before it.
A recording without bursts (typical height under 3x the envelope median) is drawn from its middle and marked
"no burst found" in the printed table - then that location shows no drive, it is not hidden.
Output: data_touchdrive/drive_sites/drive_sites.{png,pdf,svg} + drive_sites_<screen>.csv + drive_sites.json.
"""
from __future__ import annotations

import argparse
import glob
import json
import os
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from scipy.signal import butter, iirnotch, sosfiltfilt, tf2sos

import paper_style as PS

HERE = Path(__file__).resolve().parent
TD = HERE / "data_touchdrive"
MV = 3300 / 4096                                    # mV per ADC count
BAND = {"mxt": (5e3, 490e3), "oneplus": (88e3, 104e3)}
# a steady interference line inside the band, taken out with a narrow notch: the 4th line of the 22.95 kHz comb, which
# is there with or without the finger and made most of the finger-off level in the band (heart 3.4 of 4.0 mV rms)
NOTCH = {"oneplus": 91.8e3}
TITLE = {"mxt": "maXTouch", "oneplus": "OnePlus"}     # "External screen" on the slide; renamed 2026-11-26 (user)
# what a panel draws by default: the maXTouch bursts stand far above everything in the raw samples; the OnePlus
# drive is a few mV under a steady 22.95 kHz comb that is not the touch drive, so its panel shows the drive band
FILTERED = {"mxt": False, "oneplus": True}
NOT_A_SITE = {"finger", "ctl", "stylus"}          # labels of the first direct-contact tests, not body locations
# a location keeps its colour in both panels - the colours of the locations figure of the paper
# (paper_fig_tablet_locations_trx.LOC: ankle, gut, heart, shoulder, knee, back waist)
COLOR = {"ankle": "#0072B2", "gut": "#E69F00", "belly": "#E69F00", "heart": "#D55E00", "shoulder": "#009E73",
         "knee": "#CC79A7", "back": "#56B4E9", "direct contact": "#555555", "directcontact": "#555555",
         "wrist": "#444444", "within agar": "#882255", "agar": "#882255"}
SPARE = ["#000000", "#882255", "#117733", "#999933"]
ORDER = ["direct contact", "directcontact", "within agar", "agar", "shoulder", "heart", "back", "gut", "belly", "wrist", "knee", "ankle"]


def window(run: Path, band, win_ms, pre_ms, release=False, notch=None):
    """win_ms None = one scan period (measured).  -> t [ms], raw [mV], band-passed [mV], info;  release=True: also (raw, band-passed) of a finger-OFF window of the
    same length, from the middle of the longest finger-off stretch (None when the level never clearly switches)"""
    sps = float(json.loads((run / "meta.json").read_text()).get("sps", 1_000_000))
    x = np.asarray(np.load(run / "rx.npy", mmap_mode="r"), np.float32) * MV
    x -= np.median(x[::101])
    y = sosfiltfilt(butter(4, band, btype="band", fs=sps, output="sos"), x).astype(np.float32)
    f_notch = None
    if notch:                                       # the line's own frequency in this recording, then +-0.4 kHz out
        n = min(len(y), 1 << 21)
        sp = np.abs(np.fft.rfft(y[:n] * np.hanning(n)))
        fr = np.fft.rfftfreq(n, 1 / sps)
        m = np.abs(fr - notch) < 600
        f_notch = float(fr[m][np.argmax(sp[m])])
        y = sosfiltfilt(tf2sos(*iirnotch(f_notch, f_notch / 800.0, fs=sps)), y).astype(np.float32)
    blk = int(sps * 1e-4)                           # 0.1 ms
    env = np.sqrt((y[:len(y) // blk * blk].reshape(-1, blk) ** 2).mean(1))
    med = float(np.median(env))
    # finger-on time: the band level in 0.1 s steps; when it clearly switches (95th percentile over twice the 10th), only
    # the steps above the geometric mean of the two count - a recording with a few taps is mostly finger-off time
    step = 1000
    lev = np.sqrt((env[:len(env) // step * step].reshape(-1, step) ** 2).mean(1))
    lo, up = np.percentile(lev, 10), np.percentile(lev, 95)
    on = np.repeat(lev > np.sqrt(lo * up), step) if up > 2 * lo else np.ones(len(lev) * step, bool)
    on = np.r_[on, np.zeros(len(env) - len(on), bool)]
    # scan period T: first strong repeat of the envelope (finger-on time) between 4 and 14 ms
    e = env[on][:60000] - env[on][:60000].mean()
    period_ac = None
    if len(e) > 2000 and e.std() > 0:
        f = np.fft.rfft(e, 2 * len(e))
        ac = np.fft.irfft(f * np.conj(f))[:141]
        j = 40 + int(np.argmax(ac[40:140]))
        if 40 < j < 139 and ac[j] > 0.3 * ac[0]:
            d = ac[j - 1] - 2 * ac[j] + ac[j + 1]
            period_ac = float(0.1 * (j + (0.5 * (ac[j - 1] - ac[j + 1]) / d if d else 0.0)))
    if win_ms is None:                              # one scan period
        if period_ac is None:
            raise SystemExit(f"{run.name}: no scan period found in the envelope - give --win")
        win_ms = period_ac
    seg_n = 120                                     # 12 ms: longer than one scan period of either screen
    k = len(env) // seg_n * seg_n
    smax = env[:k].reshape(-1, seg_n).max(1)[on[:k].reshape(-1, seg_n).all(1)]
    top = float(np.percentile(smax, 75)) if len(smax) else 0.0   # a typical burst height; one-off events drop out
    hi = (env > 0.5 * top) & on
    quiet = np.convolve(hi, np.ones(10, int))[:len(hi)]          # blocks over the threshold in the last 1 ms
    starts = np.flatnonzero(hi[11:] & (quiet[10:-1] == 0)) + 11
    n_win, n_pre = int(win_ms * 1e-3 * sps), int(pre_ms * 1e-3 * sps)
    starts = starts[(starts * blk > n_pre + blk) & (starts * blk + n_win < len(x))]
    peak = np.array([env[s:s + 30].max() for s in starts]) if len(starts) else np.array([np.nan])
    ok = (peak > 0.7 * top) & (peak < 1.4 * top) if len(starts) else np.zeros(0, bool)
    # a scan can hold several bursts (OnePlus: four per 8.33 ms, at 0 / 1.1 / 2.2 / 4.9 ms). Every trace must start at
    # the SAME point of the cycle, so only the burst after the longest pause counts: quiet time before it at least
    # 85 % of the 90th percentile of all the quiet times (one burst per scan: all bursts qualify)
    if ok.sum() >= 3:
        last_hi = np.maximum.accumulate(np.where(hi, np.arange(len(hi)), -1))
        gap = np.array([s - 1 - last_hi[s - 1] for s in starts])              # 0.1 ms blocks
        ok &= gap >= 0.85 * np.percentile(gap[ok], 90)
    found = top > 3 * med and ok.sum() >= 3
    if found:
        cand = starts[ok]
        pp = np.array([np.ptp(x[c * blk - n_pre:c * blk - n_pre + n_win]) for c in cand[:400]])
        s0 = int(cand[np.argsort(pp)[len(pp) // 2]]) * blk - n_pre       # the window with the median peak-to-peak
        gaps = np.diff(starts) * 0.1
        period = float(np.median(gaps[gaps < 50])) if (gaps < 50).any() else None
    else:
        s0, period = len(x) // 2, None
    seg, segf = x[s0:s0 + n_win], y[s0:s0 + n_win]
    info = dict(run=run.name, burst_found=bool(found), bursts=int(len(starts)) if found else 0, period_ms=period,
                window_start_s=s0 / sps, raw_pp_mv=float(np.ptp(seg)), raw_rms_mv=float(seg.std()),
                band_khz=[band[0] / 1e3, band[1] / 1e3], band_burst_peak_mv=top, finger_on_s=float(on.sum() * 1e-4),
                level_on_off_mv=[float(up), float(lo)], scan_period_ms=period_ac, win_ms=float(win_ms),
                notch_hz=f_notch,
                band_floor_mv=med)
    if release:
        rel = None
        if up > 2 * lo:
            off = np.r_[False, lev < np.sqrt(lo * up), False]
            edges = np.flatnonzero(np.diff(off.astype(int)))
            a, b = max(zip(edges[::2], edges[1::2]), key=lambda ab: ab[1] - ab[0])     # longest off stretch [0.1 s steps]
            r0 = int((a + b) / 2 * step * blk) - n_win // 2
            rel = (x[r0:r0 + n_win], y[r0:r0 + n_win])
            info.update(release_start_s=r0 / sps, release_stretch_s=[a * 0.1, b * 0.1])
        return np.arange(len(seg)) / sps * 1e3, seg, segf, info, rel
    return np.arange(len(seg)) / sps * 1e3, seg, segf, info


def newest(prefix):
    """{site: newest run folder} of data_touchdrive/td_<prefix>_<site>_<date>_<time>"""
    out = {}
    for d in sorted(glob.glob(str(TD / f"td_{prefix}_*"))):
        site = Path(d).name[len(f"td_{prefix}_"):].rsplit("_", 2)[0]
        try:
            stopped = json.loads((Path(d) / "meta.json").read_text()).get("aborted")     # Ctrl+C: a false start
        except (OSError, ValueError):
            stopped = True
        if (Path(d) / "rx.npy").exists() and site not in NOT_A_SITE and not stopped:
            out[site.replace("_", " ").replace("directcontact", "direct contact").capitalize()] = Path(d)
    return out


def pairs(items):
    out = {}
    for it in items or []:
        lab, _, d = it.partition("=")
        out[lab] = Path(d)
    return out


def rank(label):
    k = label.lower()
    return ORDER.index(k) if k in ORDER else len(ORDER)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--mxt", nargs="*", help="Label=run folder ... (maXTouch tablet)")
    ap.add_argument("--oneplus", nargs="*", help="Label=run folder ... (OnePlus tablet)")
    ap.add_argument("--win", type=float, default=10.0)
    ap.add_argument("--pre", type=float, default=2.0)
    ap.add_argument("--filtered", action="store_true", help="both panels: the band-passed trace")
    ap.add_argument("--raw", action="store_true", help="both panels: the raw samples (OnePlus: mostly the 22.95 kHz comb)")
    ap.add_argument("--out", default=str(TD / "drive_sites"))
    a = ap.parse_args()
    runs = {"mxt": pairs(a.mxt) if a.mxt is not None else newest("mxt"),
            "oneplus": pairs(a.oneplus) if a.oneplus is not None else newest("oneplus")}
    if not any(runs.values()):
        raise SystemExit("no recordings: record td_mxt_<site>_* / td_oneplus_<site>_* first or give --mxt / --oneplus")
    labels = sorted({lab for r in runs.values() for lab in r}, key=lambda s: (rank(s), s.lower()))
    spare = iter(SPARE)
    colour = {lab: COLOR.get(lab.lower()) or next(spare) for lab in labels}
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    summary = {}
    with plt.rc_context(PS.rc()):
        fig, axes = PS.figure(7.0, 2.5, 1, 2, wspace=0.06)
        for ax, key in zip(axes, ("mxt", "oneplus")):
            traces = []
            filt = a.filtered or (FILTERED[key] and not a.raw)
            for lab in labels:
                if lab in runs[key]:
                    t, raw, flt, info = window(runs[key][lab], BAND[key], a.win, a.pre, notch=NOTCH.get(key))
                    traces.append((lab, t, flt if filt else raw, info))
                    print(f"{TITLE[key]:15s} {lab:15s} {info['run']:44s} "
                          + (f"bursts every {info['period_ms'] or float('nan'):.1f} ms" if info["burst_found"] else "NO BURST FOUND    ")
                          + f"  raw p-p {info['raw_pp_mv']:6.1f} mV, rms {info['raw_rms_mv']:5.2f} mV;  band "
                          f"{info['band_khz'][0]:g}-{info['band_khz'][1]:g} kHz: burst {info['band_burst_peak_mv']:.2f} mV "
                          f"over a floor of {info['band_floor_mv']:.2f} mV;  finger on {info['finger_on_s']:.1f} s")
            summary[key] = {lab: info for lab, _, _, info in traces}
            for lab, t, v, _ in sorted(traces, key=lambda r: -np.ptp(r[2])):      # the largest underneath
                ax.plot(t, v, lw=0.45, color=colour[lab], label=lab, solid_capstyle="butt")
            if traces:
                m = 1.08 * max(float(np.abs(v).max()) for _, _, v, _ in traces)
                ax.set_ylim(-m, m)
                n = min(len(v) for _, _, v, _ in traces)
                np.savetxt(out / f"drive_sites_{key}.csv", np.c_[traces[0][1][:n], *[v[:n] for _, _, v, _ in traces]],
                           delimiter=",", fmt="%.4f", comments="",
                           header="t_ms," + ",".join(f"{lab}_mV" for lab, *_ in traces))
            else:
                ax.text(0.5, 0.5, "not recorded yet", transform=ax.transAxes, ha="center", va="center", color=PS.INK2)
                ax.set_yticks([])
            ax.set_xlim(0, a.win)
            ax.set_xlabel("Time (ms)")
            ax.set_ylabel("Voltage (mV)")
            ax.set_title(TITLE[key] + (f" ({BAND[key][0] / 1e3:g}–{BAND[key][1] / 1e3:g} kHz band)" if filt else ""), pad=3)
            ax.axhline(0, color=PS.RULE, lw=0.5, zorder=0)
        handles = [plt.Line2D([], [], color=colour[lab], lw=1.6, label=lab) for lab in labels]
        fig.legend(handles=handles, loc="outside upper center", ncol=len(handles), handlelength=1.4, columnspacing=1.4)
        for ext in ("png", "pdf", "svg"):
            fig.savefig(out / f"drive_sites.{ext}", dpi=300)
    json.dump(dict(win_ms=a.win, pre_ms=a.pre, filtered={k: bool(a.filtered or (FILTERED[k] and not a.raw)) for k in FILTERED},
                   screens=summary), open(out / "drive_sites.json", "w"),
              indent=1)
    print("->", out / "drive_sites.png")


if __name__ == "__main__":
    main()
