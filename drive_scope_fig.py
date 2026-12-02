#!/usr/bin/env python3
"""
The touch drive of the two screens captured with the OSCILLOSCOPE (T3DSO1302A, CSV export, 2026-11-26), in the layout of
the slide: one panel per screen ("External screen" = the maXTouch tablet, "OnePlus"), the measurement locations
overlaid in one colour each on one time axis, exactly ONE scan period per trace, starting 0.5 ms before the first
burst of a scan.

   python drive_scope_fig.py                    the captures listed in CAPTURES below (the user's notes of 2026-11-26)
   python drive_scope_fig.py --capture 2        the second capture of every condition instead of the first
   python drive_scope_fig.py --zoom             also the zoomed bursts (direct contact) as a second figure
   python drive_scope_fig.py --original         with the direct-contact traces and the labels Heart / Gut
   python drive_scope_fig.py --original --no-ankle --oneplus-start pause      the figure as it was before 2026-11-28

Since 2026-11-29 (user) the figure is drawn WITHOUT the direct-contact traces and with the labels Chest (= the
heart location, electrode over the heart), Belly (= gut) and Ankle; colours stay with the location. CAPTURES keeps
the names of the notes (drive_scope_fft.py reads it).
   python drive_scope_fig.py --oneplus-start pause                 the OnePlus period from its three short bursts

Where a period starts: 0.5 ms before the burst after the longest pause (maXTouch: its one burst train). The OnePlus
panel starts 0.5 ms before its BIGGEST burst instead - the long one, ~0.5 ms, the fourth of a scan - since
2026-11-29 (user); every OnePlus trace is then one period of its own capture from there, the same samples as before
in another window. The ankle trace, being the average over the scans, is that periodic waveform turned round.

What is drawn: the oscilloscope samples as exported (10 MS/s, 28 ms per capture), median removed, NO filtering.
One scan period: bursts = stretches where the envelope (largest |v| per 50 us) is over 40 % of its 99.5th percentile;
the scan's first burst = the one after the longest pause; the period T = spacing of two such bursts (else the first
strong repeat of the envelope between 6 and 13 ms). The trace runs from 0.5 ms before that burst to 0.5 ms before
the first burst of the NEXT scan - one scan of its own: the maXTouch scan period differs between captures and even
between scans of one capture (8.25-9.3 ms), so a trace can end before the right edge of its panel.
Vertical resolution of the exports (8 bit): the OnePlus direct-contact captures were taken at 1 V/div = 40 mV per
step, the others at 100 or 200 mV/div = 4 or 8 mV per step - printed per capture.

ANKLE, since 2026-11-29 17:05: the captures recorded that afternoon with the SAME oscilloscope as the other
locations (T3DSO1302A; maxtouch_ankle_1 / _2 and oneplus_ankle_1 / _2, the oscilloscope's SDS00001-04), drawn as the
others are: one scan period of one capture, median removed, no filtering. They are 28 ms at 1 MS/s (28 000 points;
the 11-26 captures: 10 MS/s) - 14 samples per cycle of the maXTouch drive, 10 of the OnePlus one, so a burst's
peaks read a few per cent low. Their own CSV: drive_scope_<screen>_ankle.csv (another time step than the rest).

--ankle-tek draws the EARLIER ankle captures instead (2026-11-28, the user's T0019 = maXTouch, T0020 = OnePlus, now
maxtouch_ankle_tek.csv and oneplus_ankle_tek.csv), which are NOT drawn like the others. Those
captures come from another oscilloscope (Tektronix DPO2014B, x10 probe, 1 V/div = 40 mV per step, 1.25 / 3.125 MS/s,
100 / 40 ms) and carry a 60 Hz wave of about 4 V p-p under bursts of 0.5-0.9 V, plus ~30 mV rms of noise. The ankle
trace is therefore the CLEANED scan of drive_scope_clean.py: the 60 Hz background fitted and subtracted, then the
average over the scans of the capture (maXTouch 8; OnePlus 4 for the slow part, 2 for the bursts) - what repeats
with every scan. See that file for the method and its limits. Its amplitude is not on one footing with the other
four traces unless the probe set-up was the same (the 11-26 exports do not record theirs).
The figure of 2026-11-26 without the ankle is kept in drive_scope/before_ankle_20261128/.
Output: data_touchdrive/drive_scope/drive_scope.{png,pdf,svg} (+ _zoom), drive_scope_<screen>.csv (the four single
scans), drive_scope_<screen>_ankle.csv, drive_scope_ankle_cleanup.png (capture, fitted background, single scans and
the cleaned trace), drive_scope.json.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

import drive_scope_clean as CL
import drive_sites_fig as DS
import paper_style as PS

TD = DS.TD
# screen -> [(location, captures...)]; the user's list of 2026-11-26 evening (second session: the SDS numbers were
# reused, the files of the first session that are still valid were renamed max000NN / oneplus000NN)
# FILE NAMES: on 2026-11-29 (user) the capture files were renamed to <device>_<condition>_<capture no.>.csv; the
# oscilloscope's own names (SDS000NN / max000NN / oneplus000NN / T00NN) are listed against the new ones in
# data_touchdrive/RENAMED_20261129.csv. 'chest' = the captures noted as Heart, 'belly' = Gut. The copies the user
# keeps in data_touchdrive/drivingsignal/ and drive_response/ still carry the oscilloscope's names.
CAPTURES = {"mxt": [("Direct contact", "maxtouch_directcontact_1", "maxtouch_directcontact_2"),
                    ("Within agar, 30 cm", "maxtouch_agar30cm_1", "maxtouch_agar30cm_2"),
                    ("Heart", "maxtouch_chest_1", "maxtouch_chest_2"), ("Gut", "maxtouch_belly_1", "maxtouch_belly_2")],
            "oneplus": [("Direct contact", "oneplus_directcontact_1", "oneplus_directcontact_2"),
                        ("Within agar, 30 cm", "oneplus_agar30cm_1", "oneplus_agar30cm_2", "oneplus_agar30cm_3"),
                        ("Heart", "oneplus_chest_1", "oneplus_chest_2"), ("Gut", "oneplus_belly_1", "oneplus_belly_2")]}
# one burst, direct contact. The OnePlus zooms are from the FIRST session (1.5-1.8 V p-p at 1 V/div), when its direct
# contact read 1.6 V p-p; in the second session it reads 0.93 V p-p
ZOOM = {"mxt": ("maxtouch_directcontact_zoom_1", "maxtouch_directcontact_zoom_2"),
        "oneplus": ("oneplus_directcontact_zoom_1", "oneplus_directcontact_zoom_2")}
# the ankle captures of 2026-11-28 (Tektronix export, 60 Hz background): drawn as the cleaned scan, see the header
ANKLE = {"mxt": ("Ankle", "maxtouch_ankle_1", "maxtouch_ankle_2"), "oneplus": ("Ankle", "oneplus_ankle_1", "oneplus_ankle_2")}
ANKLE_TEK = {"mxt": ("Ankle", "maxtouch_ankle_tek.csv"), "oneplus": ("Ankle", "oneplus_ankle_tek.csv")}     # T0019 / T0020
LABEL = {"Heart": "Chest", "Gut": "Belly",      # what the figure calls the locations (2026-11-29)
         "Within agar, 30 cm": "Within agar"}   # ", 30 cm" dropped from the key (2026-11-29, user); it is the 30 cm block
# COLOURS of this figure since 2026-11-29 (user: chest and belly could not be told apart - they were vermillion and
# orange, 20 apart where 15 is the floor for normal vision, and blended into one tone at 70 % opacity). Now the SAME
# hue per set-up as in the frequency-sweep figure (paper_fig_freq_summary2.py: agar dark neutral, chest green, belly
# orange, ankle violet), in the steps of the validated chart palette: chest / belly / ankle are 27.6 or more apart
# for normal vision and 9.2 or more for colour-blind vision (all pairs; validate_palette.py, light surface). The
# agar trace, the largest and the lowest layer, is a neutral grey so that the three body locations stand on it.
# --original keeps the colours of the locations figure (drive_sites_fig.COLOR); drive_scope_fft.py still uses those.
# 2026-11-29 evening (user: "use the same colors as in the frequency response figure"): EXACTLY that figure's
# colours now (paper_fig_freq_summary2.py: Within agar #222222, Chest #009E73, Belly #D55E00, Ankle #6a4fb5); the
# palette steps tried an hour before were #5f5e59 / #1baf7a / #eb6834 / #6250d6.
COLOUR = {"within agar": "#222222", "heart": "#009E73", "gut": "#D55E00", "ankle": "#6a4fb5"}
DROP = {"Direct contact"}                       # not drawn (2026-11-29); --original draws it


def colour(loc):
    return DS.COLOR[loc.lower().split(",")[0]]


def colour_of(palette="contrast", original=False):
    """-> the function location -> colour that BOTH figures use (this one and drive_scope_fft.py), so that the time
    traces and the spectra of a set-up always carry the same colour"""
    if original or palette == "locations":
        return colour
    return lambda loc: COLOUR.get(loc.lower().split(",")[0]) or colour(loc)


def load(name):
    f = TD / f"{name}.csv"
    head = {}
    with open(f) as fh:
        for i, line in enumerate(fh):
            if line.startswith("Second"):
                skip = i + 1
                break
            k, _, v = line.partition(",")
            head[k] = v.strip().strip(",")
    d = np.loadtxt(f, delimiter=",", skiprows=skip)
    dt = float(head["Sample Interval"].split(":")[1])
    u = np.unique(d[:, 1])
    return d[:, 1] - np.median(d[:, 1]), dt, dict(file=f.name, volts_per_div=float(head["Vertical Scale"].split(":")[1]),
                                                  step_mv=float(np.min(np.diff(u)) * 1e3) if len(u) > 1 else 0.0)


def one_period(x, dt, pre_ms=0.5, anchor="pause"):
    """-> t [ms], v [V], info: one scan period from pre_ms before the scan's first burst (anchor 'pause': the burst
    after the longest pause; 'biggest': the burst with the most envelope in it, i.e. the long OnePlus burst)"""
    b = int(round(50e-6 / dt))
    env = np.abs(x[:len(x) // b * b]).reshape(-1, b).max(1)
    hi = env > 0.4 * np.percentile(env, 99.5)
    last = np.maximum.accumulate(np.where(hi, np.arange(len(hi)), -1))
    on = np.flatnonzero(hi[1:] & ~hi[:-1]) + 1
    on = on[[(o - 1 - last[o - 1]) >= 6 for o in on]]                      # a burst starts after >= 0.3 ms below
    gap = np.array([o - 1 - last[o - 1] for o in on]) * 0.05                # ms of quiet before each burst
    known = np.array([last[o - 1] >= 0 for o in on])                        # the pause is inside the record
    first = on[(gap >= 0.85 * gap[known].max()) & known] if known.any() else on[:0]
    if anchor == "biggest":
        size = np.array([env[o:e][hi[o:e]].sum() for o, e in zip(on, np.r_[on[1:], len(env)])])
        first = on[size >= 0.6 * size.max()]
    e = env - env.mean()
    f = np.fft.rfft(e, 2 * len(e))
    ac = np.fft.irfft(f * np.conj(f))
    j = 120 + int(np.argmax(ac[120:260]))
    period = float(np.median(np.diff(first)) * 0.05) if len(first) >= 2 else j * 0.05
    npre, nper = int(pre_ms * 1e-3 / dt), int(period * 1e-3 / dt)
    ok = [o for o in first if o * b - npre >= 0 and o * b - npre + nper <= len(x)]
    if not ok:
        raise SystemExit("no complete scan period in this capture")
    s0 = int(ok[0]) * b - npre
    nxt = [o for o in first if o > ok[0]]
    if nxt and nxt[0] * b - npre <= len(x):         # THIS scan: up to the first burst of the next one (the maXTouch
        nper = (int(nxt[0]) - int(ok[0])) * b       # period is not the same from scan to scan)
        period = nper * dt * 1e3
    seg = x[s0:s0 + nper]
    return np.arange(nper) * dt * 1e3, seg, dict(period_ms=period, start_ms=s0 * dt * 1e3, pp_mv=float(np.ptp(seg) * 1e3),
                                                 bursts_ms=[round(float(o * 0.05), 2) for o in on])


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--capture", type=int, default=1, help="which capture of each condition (1 = first; 2, 3)")
    ap.add_argument("--zoom", action="store_true", help="also the zoomed direct-contact bursts")
    ap.add_argument("--no-ankle", action="store_true", help="without the ankle traces")
    ap.add_argument("--ylim", type=lambda t: tuple(float(x) for x in t.split(":")), default=(-300.0, 450.0), metavar="LO:HI",
                    help="voltage axis of both panels [mV] (default -300:450; '--ylim auto' is not needed: --original keeps "
                         "the earlier axes that follow the data)")
    ap.add_argument("--alpha", type=float, default=1.0,
                    help="opacity of the traces (default 1 = solid, the original way - back to it on 2026-11-29 evening "
                         "(user) after 0.7 and 0.3 with outlines had been tried; in every layer order one body trace is "
                         "at least 94 %% covered by the others, so the lower layers show only where they are larger)")
    ap.add_argument("--outline", type=float, default=0.0, metavar="PT",
                    help="each trace's outline (highest / lowest sample per 50 us) as a solid line of this width [pt] over "
                         "all the traces (default 0 = none; 0.6 with --alpha 0.3 shows every layer)")
    ap.add_argument("--palette", choices=("contrast", "locations"), default="contrast",
                    help="contrast (default): agar grey, chest green, belly orange, ankle violet - the hues of the "
                         "frequency-sweep figure; locations: the colours of the locations figure, as before 2026-11-29 "
                         "(agar wine, chest vermillion, belly orange, ankle blue)")
    ap.add_argument("--layers", help="layer order of the traces in BOTH panels, bottom first, e.g. 'within agar,chest,belly,ankle' "
                                     "(default: largest peak-to-peak, averaged over the two screens, underneath)")
    ap.add_argument("--ankle-tek", action="store_true",
                    help="the ankle traces from the Tektronix captures of 2026-11-28 (cleaned: 60 Hz background removed, "
                         "scans averaged) instead of the T3DSO captures of 2026-11-29")
    ap.add_argument("--original", action="store_true", help="with the direct-contact traces and the labels Heart / Gut")
    ap.add_argument("--oneplus-start", choices=("biggest", "pause"), default="biggest",
                    help="the OnePlus period starts at its biggest (long) burst (default) or, as the maXTouch one, at "
                         "the burst after the longest pause (the figure of 2026-11-26)")
    ap.add_argument("--scale", type=float, default=1.8,
                    help="type size over the paper look (1 = labels 8 pt, ticks and key 7 pt; 1.8 = 14.4 / 12.6 pt)")
    ap.add_argument("--out", default=str(TD / "drive_scope"))
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    summary, checks, panels = {}, [], []
    name_of = (lambda loc: loc) if a.original else (lambda loc: LABEL.get(loc, loc))
    with plt.rc_context(PS.rc(a.scale)):
        fig, axes = PS.figure(7.0, 2.6 + 0.55 * (a.scale - 1), 1, 2, wspace=0.06)
        for ax, key in zip(axes, ("mxt", "oneplus")):
            rows = []
            anchor = a.oneplus_start if key == "oneplus" else "pause"
            for loc, *names in CAPTURES[key]:
                if loc in DROP and not a.original:
                    continue
                x, dt, meta = load(names[min(a.capture, len(names)) - 1])
                t, v, info = one_period(x, dt, anchor=anchor)
                rows.append((loc, t, v * 1e3, {**meta, **info}))
                print(f"{DS.TITLE[key]:15s} {name_of(loc):15s} {meta['file']}  {meta['volts_per_div'] * 1e3:5.0f} mV/div (step "
                      f"{meta['step_mv']:.0f} mV)  T {info['period_ms']:.2f} ms, from {info['start_ms']:.2f} ms, "
                      f"p-p {info['pp_mv']:.0f} mV")
            single = list(rows)
            if not a.no_ankle and not a.ankle_tek:      # the same oscilloscope: one scan of one capture, as the others
                loc, *names = ANKLE[key]
                x, dt, meta = load(names[min(a.capture, len(names)) - 1])
                try:
                    t, v, info = one_period(x, dt, anchor=anchor)
                except SystemExit:              # maxtouch_ankle_1: its small mid-scan bursts are caught in some scans
                    t, v, info = one_period(x, dt, anchor="biggest")    # only, so the longest pause does not mark the
                    info["start_rule"] = "biggest burst (the longest-pause rule found no complete scan)"      # scan
                    bb = int(round(50e-6 / dt))                  # a 50 us blip just before the burst train was taken
                    e = np.abs(v[:len(v) // bb * bb]).reshape(-1, bb).max(1)        # as its start: move the window so that
                    h = e > 0.4 * np.percentile(e, 99.5)                           # the train itself starts at 0.5 ms
                    j = next((i for i in range(len(h) - 4) if h[i:i + 4].all()), None)
                    s0 = int(round(info["start_ms"] * 1e-3 / dt))
                    if j is not None and j * bb != int(round(0.5e-3 / dt)):
                        s1 = s0 + j * bb - int(round(0.5e-3 / dt))
                        if 0 <= s1 and s1 + len(v) <= len(x):
                            v = x[s1:s1 + len(v)]
                            info.update(start_ms=s1 * dt * 1e3, pp_mv=float(np.ptp(v) * 1e3))
                rows.append((loc, t, v * 1e3, {**meta, **info, "sample_rate_msps": 1e-6 / dt}))
                print(f"{DS.TITLE[key]:15s} {loc:15s} {meta['file']}  {meta['volts_per_div'] * 1e3:5.0f} mV/div (step "
                      f"{meta['step_mv']:.0f} mV)  T {info['period_ms']:.2f} ms, from {info['start_ms']:.2f} ms, "
                      f"p-p {info['pp_mv']:.0f} mV  [{1e-6 / dt:g} MS/s]")
                np.savetxt(out / f"drive_scope_{key}_ankle.csv", np.c_[t, v * 1e3], delimiter=",", fmt="%.4f", comments="",
                           header=f"t_ms,{loc}_mV")
            if not a.no_ankle and a.ankle_tek:
                loc, name = ANKLE_TEK[key]
                x, dt, head = CL.load_tek(TD / name)
                t, v, info, parts = CL.clean_scan(x, dt)
                meta = dict(file=name, volts_per_div=float(head["Vertical Scale"]), step_mv=float(np.min(np.diff(np.unique(x))) * 1e3),
                            scope=head.get("Model", ""), probe_attenuation=head.get("Probe Attenuation", ""), cleaned=True)
                checks.append((key, loc, name, t, v * 1e3, parts))
                if anchor == "biggest":
                    v, turn = CL.start_at_biggest(v, dt)
                    info.update(turn)
                rows.append((loc, t, v * 1e3, {**meta, **info}))
                print(f"{DS.TITLE[key]:15s} {loc:15s} {name}  {meta['volts_per_div'] * 1e3:5.0f} mV/div (step "
                      f"{meta['step_mv']:.0f} mV)  T {info['period_ms']:.2f} ms, from {info['start_ms']:.2f} ms, "
                      f"p-p {info['pp_mv']:.0f} mV  CLEANED: {info['background_pp_v']:.1f} V p-p of {info['background_hz']:.2f} Hz "
                      f"background taken out, average of {info['scans']} scans (bursts: {info['scans_fast']}), noise "
                      f"{info['noise_single_scan_mv']:.0f} -> {info['noise_mv']:.0f} mV rms, slow part +-{info['slow_mv'] / 2:.0f} mV")
                np.savetxt(out / f"drive_scope_{key}_ankle.csv", np.c_[t, v * 1e3], delimiter=",", fmt="%.4f", comments="",
                           header=f"t_ms,{loc}_cleaned_mV")
            summary[key] = {name_of(loc): (info if name_of(loc) == loc else {"location": loc, **info}) for loc, _, _, info in rows}
            panels.append((ax, rows))            # drawn after both panels are read: one layer order for both
            m = 1.08 * max(float(np.abs(r[2]).max()) for r in rows)
            ax.set_ylim(-m, m)
            if not a.no_ankle and a.ankle_tek:       # the cleaned bursts stand on one side of zero: the axis follows the
                ax.set_ylim(1.08 * min(float(r[2].min()) for r in rows), 1.08 * max(float(r[2].max()) for r in rows))  # data
            if a.ylim and not a.original:            # one voltage axis for both panels (2026-11-29, user: -300 to ~400)
                lo, hi = a.ylim
                over = [name_of(r[0]) for r in rows if r[2].min() < lo or r[2].max() > hi]
                if over:
                    print(f"  ! {DS.TITLE[key]}: {', '.join(over)} goes outside {lo:g}..{hi:g} mV and is cut by the axis")
                ax.set_ylim(lo, hi)
                ax.set_yticks(np.arange(np.ceil(lo / 200) * 200, hi + 1, 200))
            ax.set_xlim(0, max(r[1][-1] for r in rows))          # every trace = one period of ITS OWN scan
            ax.axhline(0, color=PS.RULE, lw=0.5, zorder=0)
            ax.set_xlabel("Time (ms)")
            ax.set_ylabel("Voltage (mV)")
            ax.set_title(DS.TITLE[key], pad=3)
            n = max(len(r[2]) for r in single)                    # shorter periods are padded with empty cells
            cols = [np.r_[r[2], np.full(n - len(r[2]), np.nan)] for r in single]
            np.savetxt(out / f"drive_scope_{key}.csv", np.c_[max(single, key=lambda r: len(r[1]))[1], *cols], delimiter=",",
                       fmt="%.4f", comments="", header="t_ms," + ",".join(f"{name_of(r[0])}_mV" for r in single))
        # THE SAME LAYER ORDER IN BOTH PANELS (2026-11-29, user): the location with the largest peak-to-peak, averaged
        # over the two screens, underneath, the smallest on top. (Before: largest underneath in each panel by itself,
        # which put the locations in a different order in the two panels.)
        size = {}
        for _, rows in panels:
            for loc, _, v, _ in rows:
                size.setdefault(loc, []).append(float(np.ptp(v)))
        layers = sorted(size, key=lambda loc: -np.mean(size[loc]))
        if a.layers:                            # an order given by hand, bottom first; what is not named keeps its place
            want = [w.strip().lower() for w in a.layers.split(",") if w.strip()]
            named = [next((l for l in layers if name_of(l).lower().startswith(w) or l.lower().startswith(w)), None) for w in want]
            if None in named:
                raise SystemExit(f"--layers: no location starts with {want[named.index(None)]!r} (have: "
                                 + ", ".join(name_of(l) for l in layers) + ")")
            layers = named + [l for l in layers if l not in named]
        print("layers, bottom to top (both panels): " + ", ".join(f"{name_of(l)} ({np.mean(size[l]):.0f} mV)" for l in layers))
        col = colour_of(a.palette, a.original)
        for ax, rows in panels:
            for loc, t, v, _ in sorted(rows, key=lambda r: layers.index(r[0])):
                ax.plot(t, v, lw=0.45, color=col(loc), solid_capstyle="butt", alpha=a.alpha, zorder=2)
            if a.outline:                       # the outline of every trace (highest and lowest sample per 50 us), solid,
                for loc, t, v, _ in sorted(rows, key=lambda r: layers.index(r[0])):       # over all the fills: a trace
                    k = max(1, int(round(50e-3 / (t[1] - t[0]))))                         # that lies under another one
                    n = len(v) // k                                                        # still shows its edge
                    tc = t[:n * k].reshape(n, k).mean(1)
                    for e in (v[:n * k].reshape(n, k).max(1), v[:n * k].reshape(n, k).min(1)):
                        ax.plot(tc, e, lw=a.outline, color=col(loc), zorder=3, solid_joinstyle="round")
        summary["layers_bottom_to_top"] = [name_of(l) for l in layers]
        hs = [plt.Line2D([], [], color=col(loc), lw=1.6 * a.scale, label=name_of(loc))
              for loc, *_ in CAPTURES["mxt"] + ([] if a.no_ankle else [ANKLE["mxt"]]) if a.original or loc not in DROP]
        fig.legend(handles=hs, loc="outside upper center", ncol=len(hs), handlelength=1.2, columnspacing=1.0,
                   handletextpad=0.4)
        for ext in ("png", "pdf", "svg"):
            fig.savefig(out / f"drive_scope.{ext}", dpi=300)
        fig.canvas.draw()                       # where the two plots sit [in]: drive_scope_fft.py gives its plots the
        W, Hh = fig.get_size_inches()           # same width, height and left edges
        summary["axes_in"] = dict(fig=[float(W), float(Hh)],
                                  boxes=[[float(q.x0 * W), float(q.y0 * Hh), float(q.width * W), float(q.height * Hh)]
                                         for q in (ax.get_position() for ax in axes)])
    if checks:                                       # how the ankle traces were made: one row per capture
        fig, axes = plt.subplots(len(checks), 2, figsize=(13, 3.6 * len(checks)), constrained_layout=True, squeeze=False)
        for (key, loc, name, t, v, p), (a0, a1) in zip(checks, axes):
            a0.plot(p["t_ms"], p["raw"], lw=0.3, color="0.45", label="capture (the complete scans)")
            a0.plot(p["t_ms"], p["hum"], lw=0.9, color="#D55E00", label="fitted background")
            a0.set_title(f"{DS.TITLE[key]}, {loc.lower()}: {name}", loc="left", fontsize=10)
            a0.set_xlabel("Time in the capture (ms)")
            a0.set_ylabel("Voltage (V)")
            a0.legend(fontsize=8, frameon=False, loc="upper right")
            for s, same in zip(p["singles"], p["same"]):
                a1.plot(t, (s - np.median(s)) * 1e3, lw=0.2, color="0.72" if same else "0.88")
            a1.plot(t, v, lw=0.4, color=colour(loc))
            a1.plot([], [], color="0.72", label=f"single scans, background removed ({len(p['singles'])})")
            a1.plot([], [], color=colour(loc), label="cleaned trace (the figure)")
            a1.set_title("one scan period (from the burst after the longest pause)", loc="left", fontsize=10)
            a1.set_xlabel("Time (ms)")
            a1.set_ylabel("Voltage (mV)")
            a1.set_xlim(0, t[-1])
            a1.legend(fontsize=8, frameon=False, loc="upper right")
        fig.savefig(out / "drive_scope_ankle_cleanup.png", dpi=150)
        plt.close(fig)
    with plt.rc_context(PS.rc(a.scale)):
        if a.zoom:
            fig, axes = PS.figure(7.0, 2.4 + 0.55 * (a.scale - 1), 1, 2, wspace=0.06)
            for ax, key in zip(axes, ("mxt", "oneplus")):
                x, dt, meta = load(ZOOM[key][min(a.capture, 2) - 1])
                ax.plot(np.arange(len(x)) * dt * 1e6, x * 1e3, lw=0.5, color=DS.COLOR["direct contact"])
                ax.set_xlim(0, len(x) * dt * 1e6)
                ax.axhline(0, color=PS.RULE, lw=0.5, zorder=0)
                ax.set_xlabel("Time (µs)")
                ax.set_ylabel("Voltage (mV)")
                ax.set_title(DS.TITLE[key] + ", direct contact", pad=3)
                summary[key]["zoom"] = dict(meta, pp_mv=float(np.ptp(x) * 1e3), span_us=len(x) * dt * 1e6)
                print(f"{DS.TITLE[key]:15s} zoom            {meta['file']}  {len(x) * dt * 1e6:.0f} us, p-p {np.ptp(x) * 1e3:.0f} mV")
            for ext in ("png", "pdf", "svg"):
                fig.savefig(out / f"drive_scope_zoom.{ext}", dpi=300)
    json.dump(dict(capture=a.capture, **({} if a.no_ankle and a.oneplus_start == "pause" and a.original else
                                         {"period_starts_at": {"mxt": "pause", "oneplus": a.oneplus_start}}),
                   screens=summary), open(out / "drive_scope.json", "w"), indent=1)
    print("->", out / "drive_scope.png")


if __name__ == "__main__":
    main()
