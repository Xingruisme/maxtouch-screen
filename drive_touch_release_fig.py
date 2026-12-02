#!/usr/bin/env python3
"""
One recording of the touch drive at the TeensyTRX receiver (A0), finger ON the screen against finger OFF it, overlaid on
one time axis - the single-panel layout of the slide of 2026-11-26 (10 ms, a scan burst 2 ms after the left edge), with
"Touch" and "Release" in place of "Screen" and "Stylus". Both traces share ONE voltage axis, so the difference in size
is the difference in the recording.

   python drive_touch_release_fig.py data_touchdrive/td_oneplus_shoulder_<time>
          [--screen oneplus|mxt] [--raw | --filtered] [--win 10] [--pre 2] [--out <folder>]
   python drive_touch_release_fig.py <run> <run> ...      several body locations of ONE screen in one panel: touch in
          the location's colour (drive_sites_fig.COLOR), release in a pale tint of it; --no-release = touch only;
          "Name=<run>" names a trace (default: the recording's --site)

The recording must hold both states (touch the screen for a few seconds, lift, repeat). Finger-on / finger-off time and
the burst shown are found exactly as in drive_sites_fig.py (band level in 0.1 s steps; a typical burst = the window with
the median peak-to-peak among the bursts of typical height). Release = a window of the same length from the middle of
the longest finger-off stretch (no alignment: nothing to align on).
What is drawn follows drive_sites_fig.py: maXTouch raw samples; OnePlus band-passed to 88-104 kHz (said in the title)
because its raw trace is mostly a steady 22.95 kHz comb that is there with or without the finger. --raw / --filtered
override. Output: <out>/touch_release_<run>.{png,pdf,svg,csv,json}, out = data_touchdrive/drive_sites by default.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

import drive_sites_fig as DS
import paper_style as PS

TOUCH, RELEASE = "#1f77b4", "#d9681e"               # the slide's blue and orange
RELEASE_ONE = "#8fb8de"                             # the single release trace of a several-location panel (pale blue)


def tint(c, w=0.6):
    """the colour mixed with white (w = share of white): the release trace of a location"""
    r, g, b = matplotlib.colors.to_rgb(c)
    return (r + (1 - r) * w, g + (1 - g) * w, b + (1 - b) * w)


def several(a, runs, labels):
    """two or more recordings of ONE screen in one panel: touch in the location's colour, release in its tint.
    labels = {run: name} for runs given as Name=folder (else the recording's --site)"""
    key = a.screen or ("oneplus" if "oneplus" in runs[0].name else "mxt")
    filt = a.filtered or (DS.FILTERED[key] and not a.raw)
    rows = []
    for run in runs:
        t, raw, flt, info, rel = DS.window(run, DS.BAND[key], a.win, a.pre, release=True, notch=DS.NOTCH.get(key))
        if rel is None or not info["burst_found"]:
            raise SystemExit(f"{run.name}: no clear finger-on / finger-off contrast - nothing drawn")
        site = labels.get(run) or (json.loads((run / "meta.json").read_text()).get("args", {}).get("site")
                                   or run.name).capitalize()
        rows.append((site, t, flt if filt else raw, rel[1] if filt else rel[0], info))
        print(f"{site:10s} {run.name}: touch from {info['window_start_s']:.3f} s, p-p {np.ptp(rows[-1][2]):.1f} mV, rms "
              f"{rows[-1][2].std():.2f} mV;  release from {info['release_start_s']:.3f} s, p-p {np.ptp(rows[-1][3]):.1f} mV, "
              f"rms {rows[-1][3].std():.2f} mV;  scan period T {info['scan_period_ms'] or float('nan'):.2f} ms")
    spare = iter(DS.SPARE)
    col = {site: DS.COLOR.get(site.lower()) or next(spare) for site, *_ in rows}
    title = a.title or (DS.TITLE[key] + (f" ({DS.BAND[key][0] / 1e3:g}–{DS.BAND[key][1] / 1e3:g} kHz band)" if filt else ""))
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    name = f"touch_release_{key}_" + "_".join(site.lower().replace(" ", "") for site, *_ in rows) \
        + ("_oneT" if a.one_period else "") + ("_1release" if a.one_release else "")
    with plt.rc_context(PS.rc()):
        fig, ax = PS.figure(3.5, 2.8 + (0.0 if a.one_release else 0.16 * (len(rows) - 2)))     # room for the key rows
        # release underneath (largest first), then touch on top (largest first): a small touch trace stays visible
        shown = rows
        if a.one_release:
            pick = [r for r in rows if r[0].lower() == a.one_release.lower()] if a.one_release != "largest" else \
                [max(rows, key=lambda r: float(r[3].std()))]
            if not pick:
                raise SystemExit(f"--one-release {a.one_release}: no such location ({', '.join(r[0] for r in rows)})")
            shown = pick
            print(f"release shown: {pick[0][0]} (rms {pick[0][3].std():.2f} mV); the others: "
                  + ", ".join(f"{r[0]} {r[3].std():.2f}" for r in rows if r is not pick[0]) + " mV")
        if not a.no_release:
            for site, t, _, voff, _ in sorted(shown, key=lambda r: -np.ptp(r[3])):
                ax.plot(t[:len(voff)], voff, lw=0.45, color=RELEASE_ONE if a.one_release else tint(col[site]),
                        solid_capstyle="butt")
        for site, t, von, _, _ in sorted(rows, key=lambda r: -np.ptp(r[2])):
            ax.plot(t, von, lw=0.45, color=col[site], solid_capstyle="butt")
        m = 1.08 * max(float(np.abs(r[2]).max()) for r in rows)
        ax.set_ylim(-m, m)
        ax.set_xlim(0, a.win or min(r[4]["win_ms"] for r in rows))
        ax.axhline(0, color=PS.RULE, lw=0.5, zorder=0)
        ax.set_xlabel("Time (ms)")
        ax.set_ylabel("Voltage (mV)")
        ax.set_title(title, pad=3)
        one = bool(a.one_release) and not a.no_release
        hs = [plt.Line2D([], [], color=col[site], lw=1.6, label=site if one else f"{site}, touch") for site, *_ in rows]
        if one:
            hs.append(plt.Line2D([], [], color=RELEASE_ONE, lw=1.6, label="Release"))
        elif not a.no_release:
            hs += [plt.Line2D([], [], color=tint(col[site]), lw=1.6, label=f"{site}, release") for site, *_ in rows]
        # two columns, filled by column: touch on the left, release on the right, one row per location
        fig.legend(handles=hs, loc="outside upper center", ncol=3 if one else len(rows) if a.no_release else 2,
                   handlelength=1.4, columnspacing=1.4)
        for ext in ("png", "pdf", "svg"):
            fig.savefig(out / f"{name}.{ext}", dpi=300)
    n = min(min(len(r[2]), len(r[3])) for r in rows)
    np.savetxt(out / f"{name}.csv", np.c_[rows[0][1][:n], *[r[k][:n] for r in rows for k in (2, 3)]], delimiter=",",
               fmt="%.4f", comments="", header="t_ms," + ",".join(f"{r[0]}_touch_mV,{r[0]}_release_mV" for r in rows))
    json.dump(dict(filtered=bool(filt), release_shown=[r[0] for r in shown], runs={r[0]: r[4] for r in rows}),
              open(out / f"{name}.json", "w"), indent=1)
    print("->", out / f"{name}.png")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("run", nargs="+", help="one recording (Touch / Release), or several of one screen in one panel")
    ap.add_argument("--no-release", action="store_true", help="several recordings: touch traces only")
    ap.add_argument("--one-release", nargs="?", const="largest", metavar="LOCATION",
                    help="several recordings: draw ONE release trace, labelled 'Release' - the named location's, or "
                         "without a name the one with the largest rms (so no location's finger-off level is understated)")
    ap.add_argument("--screen", choices=("oneplus", "mxt"), help="default: oneplus when the folder name says so, else mxt")
    ap.add_argument("--win", type=float, default=10.0)
    ap.add_argument("--pre", type=float, default=2.0)
    ap.add_argument("--one-period", action="store_true",
                    help="show exactly one scan period T (measured per recording from the envelope's repeat); the "
                         "window starts --pre-one ms before the burst used for the alignment")
    ap.add_argument("--pre-one", type=float, default=0.5,
                    help="--one-period: start this long before the first burst of the scan")
    ap.add_argument("--raw", action="store_true")
    ap.add_argument("--filtered", action="store_true")
    ap.add_argument("--title")
    ap.add_argument("--out", default=str(DS.TD / "drive_sites"))
    a = ap.parse_args()
    if a.one_period:
        a.win, a.pre = None, a.pre_one
    if len(a.run) > 1:
        named = [r.partition("=") for r in a.run]                 # "Name=folder" or just the folder
        runs = [Path(d if eq else n) for n, eq, d in named]
        return several(a, runs, {Path(d): n for n, eq, d in named if eq})
    run = Path(a.run[0])
    key = a.screen or ("oneplus" if "oneplus" in run.name else "mxt")
    filt = a.filtered or (DS.FILTERED[key] and not a.raw)
    t, raw, flt, info, rel = DS.window(run, DS.BAND[key], a.win, a.pre, release=True, notch=DS.NOTCH.get(key))
    if rel is None or not info["burst_found"]:
        raise SystemExit(f"{run.name}: no clear finger-on / finger-off contrast in the "
                         f"{DS.BAND[key][0] / 1e3:g}-{DS.BAND[key][1] / 1e3:g} kHz band (level 95th / 10th percentile "
                         f"{info['level_on_off_mv'][0]:.2f} / {info['level_on_off_mv'][1]:.2f} mV) - nothing drawn")
    von, voff = (flt, rel[1]) if filt else (raw, rel[0])
    tag = "_oneT" if a.one_period else ""
    site = json.loads((run / "meta.json").read_text()).get("args", {}).get("site") or ""
    title = a.title or (DS.TITLE[key] + (f", {site}" if site else "")
                        + (f" ({DS.BAND[key][0] / 1e3:g}–{DS.BAND[key][1] / 1e3:g} kHz band)" if filt else ""))
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    with plt.rc_context(PS.rc()):
        fig, ax = PS.figure(3.5, 2.6)
        ax.plot(t, von, lw=0.45, color=TOUCH, solid_capstyle="butt")
        ax.plot(t[:len(voff)], voff, lw=0.45, color=RELEASE, solid_capstyle="butt")
        m = 1.08 * float(max(np.abs(von).max(), np.abs(voff).max()))
        ax.set_ylim(-m, m)
        ax.set_xlim(0, a.win or info["win_ms"])
        ax.axhline(0, color=PS.RULE, lw=0.5, zorder=0)
        ax.set_xlabel("Time (ms)")
        ax.set_ylabel("Voltage (mV)")
        ax.set_title(title, pad=3)
        fig.legend(handles=[plt.Line2D([], [], color=TOUCH, lw=1.6, label="Touch"),
                            plt.Line2D([], [], color=RELEASE, lw=1.6, label="Release")],
                   loc="outside upper center", ncol=2, handlelength=1.4, columnspacing=1.4)
        for ext in ("png", "pdf", "svg"):
            fig.savefig(out / f"touch_release_{run.name}{tag}.{ext}", dpi=300)
    n = min(len(von), len(voff))
    np.savetxt(out / f"touch_release_{run.name}{tag}.csv", np.c_[t[:n], von[:n], voff[:n]], delimiter=",", fmt="%.4f",
               comments="", header="t_ms,touch_mV,release_mV")
    info.update(filtered=bool(filt), touch_pp_mv=float(np.ptp(von)), touch_rms_mv=float(von.std()),
                release_pp_mv=float(np.ptp(voff)), release_rms_mv=float(voff.std()))
    json.dump(info, open(out / f"touch_release_{run.name}{tag}.json", "w"), indent=1)
    print(f"{run.name}: touch window from {info['window_start_s']:.3f} s (finger on {info['finger_on_s']:.1f} s in all), "
          f"release window from {info['release_start_s']:.3f} s (off stretch {info['release_stretch_s'][0]:.1f}-"
          f"{info['release_stretch_s'][1]:.1f} s)")
    print(f"  {'band-passed' if filt else 'raw'}: touch p-p {info['touch_pp_mv']:.1f} mV, rms {info['touch_rms_mv']:.2f} mV;  "
          f"release p-p {info['release_pp_mv']:.1f} mV, rms {info['release_rms_mv']:.2f} mV")
    print("->", out / f"touch_release_{run.name}{tag}.png")


if __name__ == "__main__":
    main()
