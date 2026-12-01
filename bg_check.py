#!/usr/bin/env python3
"""
What does the maXTouch panel read while NOTHING is transmitted? Receive-only background check (2026-11-30).

Why: in the session direct_msp4 (2026-11-30) the panel read a fast-changing background of 300-420 counts on the
node with the strongest signal with the transmitter off, before and after every recording - about 1/6 of the full
level. On 2026-11-29 (same board, same two laptops) and in every Teensy session it was 4-6 counts, the panel's own
noise. That background is what made the 4-ASK levels overlap. This tool measures it by itself, so that one thing
in the set-up can be changed at a time and the effect seen at once.

   python bg_check.py record --label <what is different now> [--note "..."]      (the user runs it; about 40 s)
        RECEIVE ONLY. Set the bench up as for a BER run (electrode on the glass, wires, laptops), keep still.
        20 s of X line 0, Y0-27 (the nodes and the read-out of the BER receiver, ~118 scans/s), then 16 frames
        of the whole matrix (every X / Y node, ~1 frame/s). Prints the report, the change against the baseline of
        2026-11-29 and against the recording before, and saves data_maxtouch/bgcheck_<label>_<time>/.
   python bg_check.py analyse <folders>     the same report for recordings already made: bgcheck_* folders, or BER
                                            run folders (stent_trx_*): their 4 s before the transmission
                                            (--part tail: the seconds after it, --part both)
   python bg_check.py compare <folders> [--out DIR]    one table and one figure over several recordings
   python bg_check.py baseline              the 2026-11-29 baseline this tool compares with
   python bg_check.py synth                 simulated panel (no hardware): quiet, then with a background

What 'record' does to the hardware - the tablet only, and exactly what the BER receiver does before a recording
(maxtouch_stent_rx.Chip, unchanged): noise suppression T72 off, touch reports off, one calibration with whatever
is on the glass at that moment, the delta read-out; both settings are put back at the end. It opens NO serial port
(they are blocked in this process), talks to no transmitter board, sends nothing, and imports none of the
decoders, the frame code, the ladder / level tools or their checks. Before it touches the tablet it looks for a
running BER / touch tool on this laptop and stops if there is one (two programs on the EVK's control interface
garble each other).
So the transmitter board has to be left as it would be between two recordings of a BER session: connected, idle.

The quantities (all in panel counts; a count is one unit of the chip's delta read-out)
  background of a node     standard deviation of its readings over the recording (its mean is given separately)
  panel's own noise        the median of that over the 10 quietest nodes of the recording (3.3-3.6 counts so far)
  carrier-equivalent       sqrt(2 (background^2 - own noise^2)): the amplitude of a carrier that, read at a random
                           phase in every scan as the panel reads ours, would give this background - the figure to
                           hold against a transmit level (full level of direct_msp4: about 3200 counts)
  over time                the background of the strongest node in 1 s pieces
  moving together          correlation of the nodes' readings scan by scan, among the nodes above 3 x own noise;
                           and how much of their variance one common waveform explains
  periodic components      Lomb-Scargle spectrum of the strongest node, of its readings and of their size
                           |reading - median| (a carrier whose strength goes up and down shows in the second);
                           from 3 / length to half the scan rate (about 59 Hz; a straight-line drift is taken out first). A line is reported if noise alone
                           would give it less than once in 100 recordings. Anything faster than half the scan rate
                           folds back: the report says where 50 / 60 / 100 / 120 Hz would land.
  whole matrix             the same background per node from the full frames (fewer readings: 16 by default; the
                           pages of one frame come from successive scans)
  baseline 2026-11-29      per node, the median background of the 4 s before the transmission in the recordings
                           of direct_msp (bg_baseline_20261129.json). Those recordings hold X line 0, Y0-27 only:
                           there is no baseline for the rest of the matrix, it is held against the own-noise level.
"""
from __future__ import annotations

import argparse
import datetime
import glob
import json
import math
import os
import re
import sys
import time
import types

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
DATADIR = os.path.join(HERE, "data_maxtouch")
BASELINE = os.path.join(HERE, "bg_baseline_20261129.json")
VERSION = "bgcheck-1"
QUIET_N = 10                    # nodes that define the panel's own noise
RAISED = 3.0                    # a node is 'above' at 3 x own noise
REF_FULL = 3200.0               # full transmit level on the strongest node in direct_msp4 [counts]
MAINS = (50.0, 60.0, 100.0, 120.0)
P_FALSE = 0.01                  # a spectral line is reported below this chance for noise alone
OTHER_TOOLS = ("msp_trx_ber", "ask_trx_ber", "stent_trx_ber", "fsk4_trx_ber", "split_sweep", "touch_ber",
               "touch_event_hold", "touch_drive_rx", "touch_detector", "maxtouch_stent_rx", "maxtouch_map",
               "maxtouch_hid", "wavegen_response", "bg_check")
# one colour per group of recordings, in this order (colour-blind checked as neighbours); grey = the baseline
COLORS = ("#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#e87ba4", "#008300", "#6250d6", "#e34948")
REF_COL = "#8a8a86"


def block_serial():
    """receive only: nothing in this process can open a serial port"""
    try:
        import serial
    except ImportError:
        return

    def blocked(*_a, **_k):
        raise RuntimeError("bg_check.py is receive only: it opens no serial port")
    serial.Serial = blocked


# ================================================================ the measures
def lomb(t, y, fs):
    """-> (f, z): z = line strength in units of the level white noise gives (mean 1, exponential)"""
    from scipy.signal import lombscargle
    T = t[-1] - t[0]
    if T <= 0 or np.std(y) == 0:
        return np.array([]), np.array([])
    y = y - np.polyval(np.polyfit(t - t[0], y, 1), t - t[0])     # a slow drift over the recording is not a period
    f = np.arange(3.0 / T, fs / 2, 0.5 / T)
    p = lombscargle(t - t[0], y, 2 * np.pi * f, normalize=True)
    return f, p * (len(y) - 1) / 2


def lines(f, z, n):
    """lines that noise alone gives less than once in 1 / P_FALSE recordings (n / 2 independent frequencies)"""
    if not len(f):
        return []
    thr = math.log((n / 2) / P_FALSE)
    out = []
    zz = z.copy()
    for _ in range(4):
        i = int(np.argmax(zz))
        if zz[i] < thr:
            break
        out.append(dict(hz=float(f[i]), z=float(z[i]), chance=float(min(1.0, (n / 2) * math.exp(-z[i])))))
        zz[np.abs(f - f[i]) < 4 * (f[1] - f[0])] = 0
    return out


def scan_rate(t):
    """the panel scans at a fixed rate and a read now and then skips a scan (the time stamps are coarse, 8 / 10 ms):
    number the scans and fit a line -> (scans per second, reads that skipped a scan)"""
    dt = np.diff(t)
    ok = dt < 1.6 * np.median(dt)
    n = np.concatenate([[0], np.cumsum(np.maximum(np.round(dt / np.mean(dt[ok])), 1))])
    period = np.linalg.lstsq(np.vstack([n, np.ones_like(n)]).T, t - t[0], rcond=None)[0][0]
    return float(1 / period), int(np.sum(~ok))


def mains_of(hz, fs, seconds):
    """multiples of 50 / 60 Hz that would show at this frequency at this scan rate"""
    tol = max(1.0 / max(seconds, 1e-9), 0.08)
    return [f"{base * k:g} Hz ({k} x {base:g})" for base in (60.0, 50.0) for k in range(1, 7) if abs(folded(base * k, fs) - hz) <= tol]


def folded(f0, fs):
    """where a line at f0 lands when sampled at fs"""
    return abs(f0 - round(f0 / fs) * fs)


def measure(t, X, names):
    """every figure of the report from one transmitter-off stretch: t [s], X [scan, node] in counts"""
    X = np.asarray(X, float)
    t = np.asarray(t, float)
    fs, skipped = scan_rate(t)
    mean, std = X.mean(0), X.std(0)
    own = float(np.median(np.sort(std)[:QUIET_N]))
    amp = np.sqrt(np.maximum(2 * (std ** 2 - own ** 2), 0))
    j = int(np.argmax(std))
    above = [int(i) for i in np.where(std > RAISED * own)[0]]
    # over time: 1 s pieces of the strongest node
    k = np.floor(t - t[0]).astype(int)
    pieces = [float(X[k == i, j].std()) for i in range(k.max() + 1) if np.sum(k == i) > 0.5 * fs]
    C = np.corrcoef(X.T) if len(t) > 3 else np.eye(X.shape[1])
    C = np.nan_to_num(C)
    together = common = None
    if len(above) >= 2:
        sub = C[np.ix_(above, above)]
        together = float(np.mean(sub[np.triu_indices(len(above), 1)]))
        Z = (X[:, above] - X[:, above].mean(0)) / np.maximum(X[:, above].std(0), 1e-9)
        s = np.linalg.svd(Z, compute_uv=False) ** 2
        common = float(s[0] / s.sum())
    f, z = lomb(t, X[:, j], fs)
    fe, ze = lomb(t, np.abs(X[:, j] - np.median(X[:, j])), fs)
    return dict(seconds=float(t[-1] - t[0]), scans=int(len(t)), scan_rate=fs, gaps=skipped,
                names=list(names), mean=[float(v) for v in mean], background=[float(v) for v in std],
                carrier_equivalent=[float(v) for v in amp], own_noise=own, strongest=names[j], strongest_index=j,
                above=[names[i] for i in above], pieces=pieces, together=together, common=common,
                corr=C, spectrum=dict(f=f, z=z, fe=fe, ze=ze),
                lines=[dict(x, mains=mains_of(x["hz"], fs, t[-1] - t[0])) for x in lines(f, z, len(t))],
                lines_size=[dict(x, mains=mains_of(x["hz"], fs, t[-1] - t[0])) for x in lines(fe, ze, len(t))],
                folded={f"{m:g}": folded(m, fs) for m in MAINS})


def measure_matrix(F):
    """F [frame, X line, Y line] -> background per node of the whole matrix"""
    F = np.asarray(F, float)
    std = F.std(0)
    own = float(np.median(std))                 # most of the matrix is far from the electrode
    hot = np.argwhere(std > RAISED * own)
    i, j = np.unravel_index(int(np.argmax(std)), std.shape)
    out = dict(frames=int(F.shape[0]), nx=int(F.shape[1]), ny=int(F.shape[2]), own_noise=own, background=std,
               mean=F.mean(0), hottest=f"X{i}Y{j}", hottest_counts=float(std[i, j]), above=int(len(hot)))
    if len(hot):
        out.update(x_range=[int(hot[:, 0].min()), int(hot[:, 0].max())], y_range=[int(hot[:, 1].min()), int(hot[:, 1].max())],
                   x_lines=sorted({int(v) for v in hot[:, 0]}), y_lines=sorted({int(v) for v in hot[:, 1]}))
    return out


def load_baseline():
    return json.load(open(BASELINE)) if os.path.exists(BASELINE) else None


def against_baseline(m, base):
    """-> (ratio of the strongest node's background to that node's baseline, the baseline value) or (None, None)"""
    if not base or m["strongest"] not in base["names"]:
        return None, None
    b = base["background"][base["names"].index(m["strongest"])]
    return m["background"][m["strongest_index"]] / b, b


# ================================================================ recordings on disk
def node_names(meta):
    if meta.get("patch"):
        x0, y0, w, h = meta["patch"]
        return [f"X{x0 + i}Y{y0 + j}" for i in range(w) for j in range(h)]
    return [f"Y{meta['y0'] + i}" for i in range(meta["ny"])]


def stretches(d, part):
    """the transmitter-off stretches of a folder -> [(name, t, X)], meta, full-matrix frames or None"""
    meta = json.load(open(os.path.join(d, "meta.json")))
    z = np.load(os.path.join(d, "capture.npz"))
    t, X = z["t"].astype(float), z["X"].astype(float)
    if meta.get("mode") == "bg_check":
        F = None
        if os.path.exists(os.path.join(d, "matrix.npz")):
            F = np.load(os.path.join(d, "matrix.npz"))["F"]
        return [("", t, X)], meta, F
    if "t_prompt" not in meta or meta["t_prompt"] is None:
        raise ValueError("no transmitter-off stretch on record (no t_prompt in meta.json)")
    out = []
    lead = t < meta["t_prompt"]
    if part in ("lead", "both") and lead.sum() > 50:
        out.append(("before", t[lead], X[lead]))
    if part in ("tail", "both") and meta.get("t_first"):
        total = meta["plan"].get("total_s") or meta.get("seconds_planned") or 0
        tail = t > meta["t_first"] + total + 1.0
        if tail.sum() > 50:
            out.append(("after", t[tail], X[tail]))
    if not out:
        raise ValueError(f"no transmitter-off stretch of more than 50 scans ({part})")
    return out, meta, None


def stamp_of(d):
    m = re.search(r"(\d{8})_(\d{6})$", os.path.basename(os.path.normpath(d)))
    return f"{m.group(1)}_{m.group(2)}" if m else ""


def when(d):
    try:
        return datetime.datetime.strptime(stamp_of(d), "%Y%m%d_%H%M%S").strftime("%d %b %H:%M")
    except ValueError:
        return ""


def title_of(d, meta, name):
    b = os.path.basename(os.path.normpath(d))
    if meta.get("mode") == "bg_check":
        return f"{meta['label']}, {when(d)}"
    short = re.sub(r"^stent_trx_|_\d{8}_\d{6}$", "", b)
    return f"{short}, {when(d)}" + (f" ({name} the transmission)" if name else "")


def group_of(d, meta):
    lab = meta.get("label") or meta.get("args", {}).get("label") or "?"
    return f"{when(d)[:6]} {lab}"


def collect(patterns, part):
    dirs = sorted({d for p in patterns for d in glob.glob(p) if os.path.exists(os.path.join(d, "meta.json"))}, key=stamp_of)
    rows = []
    for d in dirs:
        try:
            parts, meta, F = stretches(d, part)
        except (ValueError, OSError, KeyError) as e:
            print(f"  skipped {os.path.basename(d)}: {e}")
            continue
        names = node_names(meta)
        for name, t, X in parts:
            rows.append(dict(dir=d, meta=meta, part=name, t=t, X=X, m=measure(t, X, names),
                             mx=measure_matrix(F) if F is not None and len(F) >= 4 else None,
                             title=title_of(d, meta, name), group=group_of(d, meta)))
    return rows


# ================================================================ the report
def verdict(ratio):
    if ratio is None:
        return "no baseline for this node"
    return ("AT THE BASELINE" if ratio <= 2 else "slightly raised" if ratio <= 5 else "ELEVATED") + f" ({ratio:.3g} x the 2026-11-29 baseline)"


def report(r, base, previous=None):
    m, mx = r["m"], r["mx"]
    j = m["strongest_index"]
    bg, eq = m["background"][j], m["carrier_equivalent"][j]
    ratio, b = against_baseline(m, base)
    print(f"\n{r['title']}")
    print(f"  {m['seconds']:.1f} s, {m['scans']} scans, {m['scan_rate']:.1f} scans/s, nodes {m['names'][0]}-{m['names'][-1]} of X line 0"
          + (f" ({m['gaps']} reads skipped a scan)" if m["gaps"] else "") + f"; panel's own noise {m['own_noise']:.1f} counts")
    print(f"  background, strongest node {m['strongest']}: {bg:.1f} counts (mean {m['mean'][j]:+.0f}); carrier-equivalent "
          f"{eq:.0f} counts = {20 * math.log10(max(eq, 1e-9) / REF_FULL):+.1f} dB of a {REF_FULL:.0f}-count full level")
    print(f"  against 2026-11-29: {verdict(ratio)}" + (f" - that node read {b:.1f} counts then" if b else ""))
    if m["above"]:
        print(f"  nodes above {RAISED:g} x own noise: {len(m['above'])} of {len(m['names'])}: " + " ".join(
            f"{n} {m['background'][m['names'].index(n)]:.0f}" for n in m["above"]))
    else:
        print(f"  no node above {RAISED:g} x own noise")
    p = m["pieces"]
    if len(p) >= 2:
        spread = (max(p) - min(p)) / max(np.median(p), 1e-9)
        print(f"  over time ({m['strongest']}, 1 s pieces): min {min(p):.1f}, median {np.median(p):.1f}, max {max(p):.1f} counts - "
              + ("steady" if spread < 0.35 else "CHANGING during the recording"))
    if m["together"] is not None:
        print(f"  moving together: mean correlation {m['together']:+.2f} among the raised nodes; one common waveform explains "
              f"{100 * m['common']:.0f} % of their variance" + (" - one source, seen by all of them" if m["together"] > 0.6 else ""))
    fs = m["scan_rate"]
    for what, ls in (("readings", m["lines"]), ("size of the readings", m["lines_size"])):
        if ls:
            print(f"  periodic, {what}: " + "; ".join(f"{x['hz']:.2f} Hz ({x['z']:.0f} x the noise level"
                                                      + (", where " + " or ".join(x["mains"]) + " lands" if x["mains"] else "") + ")"
                                                      for x in ls))
        else:
            print(f"  periodic, {what}: no line between {3 / max(m['seconds'], 1e-9):.2f} and {fs / 2:.0f} Hz")
    if m["lines"] or m["lines_size"]:
        hit = any(x["mains"] for x in m["lines"] + m["lines_size"])
        print(f"    (anything faster than {fs / 2:.0f} Hz folds back; at {fs:.2f} scans/s 50 / 60 / 100 / 120 Hz show at "
              + " / ".join(f"{m['folded'][f'{x:g}']:.2f}" for x in MAINS) + " Hz"
              + (" - a line on a multiple of the mains frequency: the background comes from mains-powered equipment, "
                 "e.g. a charger or power supply)" if hit else ")"))
    if mx:
        print(f"  whole matrix ({mx['nx']} x {mx['ny']}, {mx['frames']} frames): own noise {mx['own_noise']:.1f} counts; hottest node "
              f"{mx['hottest']} {mx['hottest_counts']:.0f} counts; {mx['above']} of {mx['nx'] * mx['ny']} nodes above {RAISED:g} x own noise"
              + (f", on X lines {mx['x_range'][0]}-{mx['x_range'][1]}, Y lines {mx['y_range'][0]}-{mx['y_range'][1]}" if mx["above"] else ""))
    if previous is not None:
        pm = previous["m"]
        pv = pm["background"][pm["names"].index(m["strongest"])] if m["strongest"] in pm["names"] else None
        if pv:
            ch = bg / pv
            print(f"  against the recording before ({previous['title']}): {m['strongest']} {pv:.1f} -> {bg:.1f} counts = x {ch:.2f}"
                  + ("  - LOWER" if ch < 0.7 else "  - higher" if ch > 1.4 else "  - unchanged"))


def jsonable(r):
    m = dict(r["m"])
    m.pop("corr")
    sp = m.pop("spectrum")
    m["spectrum_peak"] = dict(hz=float(sp["f"][int(np.argmax(sp["z"]))]), z=float(sp["z"].max())) if len(sp["f"]) else None
    out = dict(version=VERSION, title=r["title"], part=r["part"], line=m)
    if r["mx"]:
        mx = dict(r["mx"])
        mx["background"] = np.round(mx["background"], 2).tolist()
        mx["mean"] = np.round(mx["mean"], 1).tolist()
        out["matrix"] = mx
    return out


# ================================================================ figures
def style():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import paper_style as PS
    plt.rcParams.update(PS.rc(1.25))
    return plt, PS


def draw_series(ax, r, col, ylim, PS):
    m = r["m"]
    j = m["strongest_index"]
    q = int(np.argmin(m["background"]))
    tt = r["t"] - r["t"][0]
    ax.axhline(0, color=PS.RULE, lw=0.7)
    ax.plot(tt, r["X"][:, q], color=REF_COL, lw=0.7, label=f"quietest node {m['names'][q]}")
    ax.plot(tt, r["X"][:, j], color=col, lw=0.8, label=f"strongest node {m['strongest']}")
    ax.set_ylim(-ylim, ylim)
    ax.set_xlim(0, tt[-1])


def figure_one(r, base, path):
    plt, PS = style()
    m, mx = r["m"], r["mx"]
    j = m["strongest_index"]
    col = COLORS[0]
    fig = plt.figure(figsize=(13.6, 10.8), layout="constrained")
    gs = fig.add_gridspec(3, 3, height_ratios=[1.0, 0.95, 1.2], width_ratios=[1.0, 1.0, 1.0])
    # a. the readings
    ax = fig.add_subplot(gs[0, :2])
    lim = 1.15 * max(float(np.max(np.abs(r["X"][:, j]))), 30.0)
    draw_series(ax, r, col, lim, PS)
    ax.set_ylabel("reading (counts)")
    ax.set_xlabel("time (s)")
    ax.set_title("a  readings with the transmitter off", loc="left")
    ax.legend(loc="upper right", ncols=2)
    # b. per node, against the baseline
    ax = fig.add_subplot(gs[0, 2])
    x = np.arange(len(m["names"]))
    if base and base["names"] == m["names"]:
        ax.plot(x, base["background"], color=REF_COL, lw=1.6, label="29 Nov baseline")
    ax.plot(x, m["background"], color=col, lw=1.6, marker="o", ms=4, label="this recording")
    ax.set_yscale("log")
    ax.set_ylim(1, max(3000, 2 * max(m["background"])))
    ax.set_xticks(x[::3], [m["names"][i] for i in x[::3]])
    ax.set_ylabel("background (counts)")
    ax.set_title("b  every node of the line", loc="left")
    ax.legend(loc="upper right")
    # c. over time
    ax = fig.add_subplot(gs[1, 0])
    p = m["pieces"]
    ax.plot(np.arange(len(p)) + 0.5, p, color=col, lw=1.6, marker="o", ms=4)
    ratio, b = against_baseline(m, base)
    if b:
        ax.axhline(b, color=REF_COL, lw=1.4)
        ax.text(0.02, b, " 29 Nov", va="bottom", ha="left", color=PS.INK2, fontsize=PS.FS_TICK * 1.25,
                transform=ax.get_yaxis_transform())
    ax.set_yscale("log")
    ax.set_ylim(1, max(3000, 2 * max(p + [1])))
    ax.set_xlabel("time (s)")
    ax.set_ylabel(f"background of {m['strongest']} per second (counts)")
    ax.set_title("c  over time", loc="left")
    # d. periodic components
    ax = fig.add_subplot(gs[1, 1:])
    sp = m["spectrum"]
    if len(sp["f"]):
        thr = math.log((m["scans"] / 2) / P_FALSE)
        ax.plot(sp["f"], sp["z"], color=col, lw=0.9, label="the readings")
        ax.plot(sp["fe"], sp["ze"], color=COLORS[1], lw=0.9, label="their size |reading - median|")
        ax.axhline(thr, color=PS.INK2, lw=0.8, ls=(0, (4, 3)))
        ax.text(0.995, thr, "noise alone reaches this once in 100 recordings ", ha="right", va="bottom", color=PS.INK2,
                fontsize=PS.FS_TICK * 1.25, transform=ax.get_yaxis_transform())
        top = max(float(sp["z"].max()), float(sp["ze"].max()), thr) * 1.25
        for f0 in MAINS:
            fx = m["folded"][f"{f0:g}"]
            ax.plot([fx, fx], [0, top * 0.06], color=PS.INK2, lw=1.0)
            ax.text(fx, top * 0.075, f"{f0:g}", ha="center", va="bottom", color=PS.INK2, fontsize=PS.FS_TICK * 1.1)
        ax.set_ylim(0, top)
        ax.set_xlim(0, m["scan_rate"] / 2)
        ax.legend(loc="upper right", bbox_to_anchor=(1.0, 0.88))
    ax.set_xlabel("frequency (Hz)   -   ticks at the bottom: where 50 / 60 / 100 / 120 Hz would show at this scan rate")
    ax.set_ylabel("line strength (x noise level)")
    ax.set_title(f"d  periodic components of {m['strongest']}", loc="left")
    # e. the nodes together
    ax = fig.add_subplot(gs[2, 0])
    im = ax.imshow(m["corr"], vmin=-1, vmax=1, cmap="RdBu_r", origin="lower", interpolation="nearest", aspect="auto")
    ax.set_xticks(x[::4], [m["names"][i] for i in x[::4]])
    ax.set_yticks(x[::4], [m["names"][i] for i in x[::4]])
    fig.colorbar(im, ax=ax, shrink=0.85, label="correlation, scan by scan")
    ax.set_title("e  do the nodes move together?", loc="left")
    # f. the whole matrix
    ax = fig.add_subplot(gs[2, 1:])
    if mx:
        from matplotlib.colors import LogNorm
        from matplotlib.patches import Rectangle
        v = np.maximum(mx["background"], 0.5)
        im = ax.imshow(v, norm=LogNorm(vmin=max(mx["own_noise"] * 0.7, 1.0), vmax=max(float(v.max()), mx["own_noise"] * 10)),
                       cmap="Blues", origin="lower", aspect="auto", interpolation="nearest")
        ax.add_patch(Rectangle((-0.5, -0.5), 28, 1, fill=False, ec=PS.INK, lw=1.2))
        ax.text(28.3, 0.0, "the line the BER receiver reads (X0, Y0-27)", va="center", ha="left", color=PS.INK,
                fontsize=PS.FS_TICK * 1.25, bbox=dict(fc="white", ec="none", alpha=0.8, pad=1.5))
        fig.colorbar(im, ax=ax, shrink=0.85, label="background (counts, log scale)")
        ax.set_xlabel("Y line")
        ax.set_ylabel("X line")
        ax.set_title(f"f  the whole matrix ({mx['frames']} frames): hottest node {mx['hottest']}, {mx['hottest_counts']:.0f} counts",
                     loc="left")
    else:
        ax.axis("off")
        ax.text(0.5, 0.5, "no frames of the whole matrix in this recording\n(BER recordings hold X line 0, Y0-27 only;\n"
                "'bg_check.py record' reads the whole matrix as well)", ha="center", va="center", color=PS.INK2,
                transform=ax.transAxes)
        ax.set_title("f  the whole matrix", loc="left")
    fig.suptitle(f"{r['title']}:  {m['strongest']} reads {m['background'][j]:.0f} counts with the transmitter off - "
                 + verdict(ratio), x=0.01, ha="left", fontsize=PS.FS_PANEL * 1.4)
    fig.savefig(path, dpi=170)
    plt.close(fig)


def figure_compare(rows, base, path):
    plt, PS = style()
    groups = []
    for r in rows:
        if r["group"] not in groups:
            groups.append(r["group"])
    if len(groups) > len(COLORS):
        raise SystemExit(f"{len(groups)} groups of recordings: at most {len(COLORS)} in one figure - give fewer folders")
    col = {g: COLORS[i] for i, g in enumerate(groups)}
    first = [next(r for r in rows if r["group"] == g) for g in groups]
    n = len(first)
    per = min(n, 4)
    nr = math.ceil(n / per)
    fig = plt.figure(figsize=(13.6, 2.9 * nr + 5.4), layout="constrained")
    gs = fig.add_gridspec(nr + 1, 12, height_ratios=[1.0] * nr + [1.7])
    w = 12 // per
    lim = 1.15 * max(max(float(np.max(np.abs(r["X"][:, r["m"]["strongest_index"]]))) for r in first), 30.0)
    short = lambda g: g if len(g) <= 30 else g[:28] + ".."
    for i, r in enumerate(first):
        ax = fig.add_subplot(gs[i // per, w * (i % per):w * (i % per) + w])
        draw_series(ax, r, col[r["group"]], lim, PS)
        m = r["m"]
        ax.set_title(f"{short(r['group'])}\n{when(r['dir'])[7:]}, {m['strongest']}: {m['background'][m['strongest_index']]:.0f} counts",
                     loc="left", fontsize=PS.FS * 1.2)
        ax.set_xlabel("time (s)")
        if i % per == 0:
            ax.set_ylabel("reading (counts)")
        else:
            ax.tick_params(labelleft=False)
    # every node of the line, every recording
    ax = fig.add_subplot(gs[-1, :8])
    names = rows[0]["m"]["names"]
    x = np.arange(len(names))
    if base and base["names"] == names:
        ax.plot(x, base["background"], color=REF_COL, lw=2.4, label="29 Nov baseline (median)", zorder=1)
    seen = set()
    for r in rows:
        if r["m"]["names"] != names:
            continue
        g = r["group"]
        ax.plot(x, r["m"]["background"], color=col[g], lw=1.0, alpha=0.85, zorder=2,
                label=None if g in seen else f"{g} ({sum(q['group'] == g for q in rows)} recordings)")
        seen.add(g)
    ax.set_yscale("log")
    ax.set_ylim(1, 3000)
    ax.set_xticks(x[::2], [names[i] for i in x[::2]])
    ax.set_ylabel("background with the transmitter off (counts)")
    ax.set_xlabel("node of X line 0")
    ax.set_title("every node of the line the receiver reads, every recording", loc="left")
    ax.legend(loc="upper right")
    # strongest node of every recording
    ax = fig.add_subplot(gs[-1, 8:])
    for gi, g in enumerate(groups):
        v = [max(r["m"]["background"]) for r in rows if r["group"] == g]
        xs = gi + (np.arange(len(v)) - (len(v) - 1) / 2) * min(0.08, 0.6 / max(len(v), 1))
        ax.plot(xs, v, "o", color=col[g], ms=7, mec="white", mew=1.0)
        ax.text(gi, max(v) * 1.35, f"{np.median(v):.0f}" if np.median(v) >= 10 else f"{np.median(v):.1f}", ha="center",
                va="bottom", color=PS.INK)
    if base:
        ax.axhline(float(np.median(base["background"])), color=REF_COL, lw=1.4)
    ax.set_yscale("log")
    ax.set_ylim(1, 3000)
    ax.set_xlim(-0.6, len(groups) - 0.4)
    ax.set_xticks(range(len(groups)), [g[:6] for g in groups])
    ax.set_ylabel("background of the strongest node (counts)")
    ax.set_title("strongest node of each recording\n(number: the median)", loc="left")
    fig.suptitle("What the panel reads with the transmitter off: the strongest node (colour) and the quietest (grey), "
                 "one recording per session", x=0.01, ha="left", fontsize=PS.FS_PANEL * 1.3)
    fig.savefig(path, dpi=170)
    plt.close(fig)


# ================================================================ record (the tablet only)
def other_tools():
    """running programs that use the EVK or the board on this laptop (stopped jobs do not count)"""
    found = []
    me = os.getpid()
    for p in glob.glob("/proc/[0-9]*"):
        pid = int(os.path.basename(p))
        if pid in (me, os.getppid()):
            continue
        try:
            cmd = open(os.path.join(p, "cmdline"), "rb").read().replace(b"\0", b" ").decode(errors="replace")
            state = open(os.path.join(p, "stat")).read().rsplit(")", 1)[1].split()[0]
        except OSError:
            continue
        if "python" in cmd and any(f"{n}.py" in cmd for n in OTHER_TOOLS) and state not in ("T", "Z"):
            found.append(f"{pid}: {cmd.strip()[:110]}")
    return found


class FakeChip:
    """simulated tablet for 'synth' and --simulate: own noise 3.4 counts, and optionally a carrier-like background
    on the nodes near X0 / Y2 whose strength breathes at 2 Hz"""
    def __init__(self, amp=0.0, nx=41, ny_matrix=71, seed=1):
        self.rng = np.random.default_rng(seed)
        self.amp, self.nx, self.nym = amp, nx, ny_matrix
        self.y0, self.ny, self.patch = 0, 28, None
        self.names = [f"Y{i}" for i in range(28)]
        xx, yy = np.meshgrid(np.arange(nx), np.arange(ny_matrix), indexing="ij")
        self.foot = np.exp(-(xx / 3.0) ** 2 - ((yy - 2) / 1.6) ** 2)
        self.t = 0.0

    def setup(self):
        return dict(T72=125, T100=131)

    def restore(self):
        pass

    def _bg(self):
        self.t += 1 / 118.0
        return self.amp * (1 + 0.5 * math.sin(2 * math.pi * 2.0 * self.t)) * math.cos(self.rng.uniform(0, 2 * math.pi))

    def sample(self):
        return np.round(self._bg() * self.foot[0, :28] + self.rng.normal(0, 3.4, 28)).astype(np.int16)

    def matrix(self):
        return np.round(self._bg() * self.foot + self.rng.normal(0, 3.4, self.foot.shape)).astype(np.int16)

    def matrix_shape(self):
        return self.nx, self.nym


def read_matrix(chip, R):
    """one frame of the whole matrix, page by page (the walk of maxtouch_map._read_map / Chip._sample_patch)"""
    idn = chip.m.id_info
    nbytes = idn.matrix_x * idn.matrix_y * 2
    size = chip.m.object_size(37)
    data = bytearray()
    for page in range((nbytes + size - 3) // (size - 2)):
        chip._step(R.DELTAS_MODE if page == 0 else R.PAGE_UP)
        raw = chip.m.read_register(chip.t37, size)
        if len(raw) < 2 or raw[0] != R.DELTAS_MODE or raw[1] != page:
            raise RuntimeError(f"unexpected T37 reply (header {bytes(raw[:2]).hex()}, page {page})")
        data += raw[2:]
    return np.frombuffer(bytes(data[:nbytes]), "<i2").reshape(idn.matrix_x, idn.matrix_y).copy()


def record(a):
    block_serial()
    if not a.simulate:
        busy = other_tools()
        if busy:
            raise SystemExit("another tool that uses the tablet or the board is running on this laptop - nothing was touched:\n  "
                             + "\n  ".join(busy) + "\nlet it finish (or stop it), then run this again")
    stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    d = os.path.join(a.out or DATADIR, f"bgcheck_{a.label}_{stamp}")
    print(f"Background check '{a.label}' - RECEIVE ONLY: the tablet is read, nothing is transmitted, no serial port is opened.\n"
          f"Leave the bench exactly as for a BER recording and keep still for about {a.seconds + 1.3 * a.map_frames + 4:.0f} s.")
    R = None
    if a.simulate:
        chip = FakeChip(a.simulate_amp)
    else:
        import maxtouch_stent_rx as R           # the BER receiver's tablet class, unchanged
        chip = R.Chip(types.SimpleNamespace(patch=None, y0=0, ny=28, keep_noise_suppression=False, keep_touch=False))
    t_list, x_list, frames, t_frames, errors = [], [], [], [], 0
    changed = None
    try:
        changed = chip.setup()                  # T72 off, touch reports off, calibration - as before a BER recording
        t_cal = time.time()
        perf0, unix0 = time.perf_counter(), time.time()
        last = perf0
        while time.perf_counter() - perf0 < a.seconds and not (a.simulate and len(t_list) >= a.seconds * 118):
            try:
                v = chip.sample()
            except Exception as e:              # noqa: BLE001  a dropped HID transfer: count it and carry on
                errors += 1
                if errors > 50:
                    print(f"  ! maXTouch link lost ({e}) - stopping")
                    break
                continue
            if a.simulate:
                unix_t = unix0 + len(t_list) / 118.0
            else:
                unix_t = unix0 + (time.perf_counter() - perf0)
            t_list.append(unix_t)
            x_list.append(v)
            if time.perf_counter() - last >= 2.0 and len(x_list) > 20 and not a.simulate:
                X = np.array(x_list[-200:], float)
                j = int(np.argmax(X.std(0)))
                print(f"  {time.perf_counter() - perf0:5.1f} s   {chip.names[j]} {X[:, j].std():7.1f} counts   "
                      f"(median node {np.median(X.std(0)):.1f})", flush=True)
                last = time.perf_counter()
        if a.map_frames and errors <= 50:
            print(f"  the whole matrix, {a.map_frames} frames ...", flush=True)
            for _ in range(a.map_frames):
                try:
                    frames.append(chip.matrix() if a.simulate else read_matrix(chip, R))
                    t_frames.append(time.time())
                except Exception as e:          # noqa: BLE001
                    errors += 1
                    if errors > 50:
                        print(f"  ! maXTouch link lost ({e}) - stopping")
                        break
    except KeyboardInterrupt:
        print("  stopped (Ctrl+C)")
    finally:
        chip.restore()                          # T100 / T72 back as they were
    if len(t_list) < 200:
        raise SystemExit("too few scans recorded - nothing saved")
    os.makedirs(d, exist_ok=True)
    t, X = np.array(t_list), np.array(x_list, np.int16)
    np.savez_compressed(os.path.join(d, "capture.npz"), t=t, X=X)
    if frames:
        np.savez_compressed(os.path.join(d, "matrix.npz"), F=np.array(frames, np.int16), t=np.array(t_frames))
    meta = dict(mode="bg_check", version=VERSION, label=a.label, note=a.note, y0=0, ny=28, patch=None, t_calibrated=t_cal,
                chip_ctrl_orig=changed, hid_errors=errors, samples=int(len(t)), matrix_frames=len(frames),
                simulated=bool(a.simulate), transmitter="not addressed by this tool (receive only)",
                tool_sha=__import__("hashlib").sha256(open(__file__, "rb").read()).hexdigest()[:12])
    json.dump(meta, open(os.path.join(d, "meta.json"), "w"), indent=1)
    rows = collect([d], "lead")
    prev = None
    if not a.simulate:
        older = sorted((p for p in glob.glob(os.path.join(DATADIR, "bgcheck_*")) if os.path.normpath(p) != os.path.normpath(d)
                        and os.path.exists(os.path.join(p, "capture.npz"))), key=stamp_of)
        if older:
            prev = collect([older[-1]], "lead")
            prev = prev[0] if prev else None
    base = load_baseline()
    report(rows[0], base, prev)
    json.dump(jsonable(rows[0]), open(os.path.join(d, "result.json"), "w"), indent=1)
    figure_one(rows[0], base, os.path.join(d, "report.png"))
    print(f"\nsaved {os.path.relpath(d, HERE)}/  (capture.npz, matrix.npz, meta.json, result.json, report.png)")
    return d


# ================================================================ commands
def analyse(a):
    rows = collect(a.what, a.part)
    if not rows:
        raise SystemExit("no recording with a transmitter-off stretch among these")
    base = load_baseline()
    for i, r in enumerate(rows):
        report(r, base, rows[i - 1] if i and a.cmd == "analyse" and r["meta"].get("mode") == "bg_check" else None)
    if a.cmd == "analyse":
        for r in rows:
            if r["meta"].get("mode") == "bg_check":
                figure_one(r, base, os.path.join(r["dir"], "report.png"))
            elif a.out:
                os.makedirs(a.out, exist_ok=True)
                figure_one(r, base, os.path.join(a.out, f"report_{os.path.basename(os.path.normpath(r['dir']))}"
                                                 + (f"_{r['part']}" if r["part"] else "") + ".png"))
        if a.out:
            print(f"\nfigures in {a.out}/")
        return rows
    out = a.out or os.path.join(DATADIR, f"bgcompare_{datetime.datetime.now():%Y%m%d_%H%M%S}")
    os.makedirs(out, exist_ok=True)
    print(f"\n{'recording':64s} {'node':>4s} {'background':>10s} {'x 29 Nov':>9s} {'carrier-eq.':>11s} {'raised':>6s} {'together':>8s}")
    table = []
    for r in rows:
        m = r["m"]
        j = m["strongest_index"]
        ratio, _ = against_baseline(m, base)
        tog = "" if m["together"] is None else f"{m['together']:+.2f}"
        rat = "" if ratio is None else f"{ratio:.1f}"
        print(f"{r['title'][:64]:64s} {m['strongest']:>4s} {m['background'][j]:10.1f} {rat:>9s} "
              f"{m['carrier_equivalent'][j]:11.0f} {len(m['above']):6d} {tog:>8s}")
        table.append(dict(jsonable(r), dir=os.path.relpath(r["dir"], HERE), group=r["group"], ratio_to_baseline=ratio))
    json.dump(table, open(os.path.join(out, "compare.json"), "w"), indent=1)
    figure_compare(rows, base, os.path.join(out, "compare.png"))
    print(f"\nsaved {os.path.relpath(out, HERE)}/compare.png, compare.json")
    return rows


def make_baseline(a):
    rows = collect(a.what, "lead")
    if not rows:
        raise SystemExit("no recordings")
    names = rows[0]["m"]["names"]
    B = np.array([r["m"]["background"] for r in rows if r["m"]["names"] == names])
    base = dict(version=VERSION, what="median, per node, of the standard deviation of the readings in the 4 s before the "
                "transmission (transmitter off)", names=names, background=[float(v) for v in np.median(B, 0)],
                lowest=[float(v) for v in B.min(0)], highest=[float(v) for v in B.max(0)],
                own_noise=float(np.median([r["m"]["own_noise"] for r in rows])),
                recordings=[os.path.basename(os.path.normpath(r["dir"])) for r in rows])
    json.dump(base, open(BASELINE, "w"), indent=1)
    print(f"saved {os.path.relpath(BASELINE, HERE)}: {len(rows)} recordings, background per node "
          f"{min(base['background']):.1f}-{max(base['background']):.1f} counts")


def show_baseline():
    base = load_baseline()
    if not base:
        raise SystemExit("no baseline file (bg_baseline_20261129.json)")
    print(f"baseline: {base['what']}\n  recordings: " + ", ".join(base["recordings"]))
    print("  per node [counts]: " + "  ".join(f"{n} {v:.1f}" for n, v in zip(base["names"], base["background"])))
    print(f"  panel's own noise then: {base['own_noise']:.1f} counts; no baseline exists for the rest of the matrix")


def synth(a):
    import tempfile
    root = tempfile.mkdtemp(prefix="bgcheck_synth_")
    for label, amp in (("quiet", 0.0), ("background", 480.0)):
        ns = types.SimpleNamespace(label=label, note="simulated", seconds=a.seconds, map_frames=a.map_frames, simulate=True,
                                   simulate_amp=amp, out=root)
        record(ns)
    print(f"\nsimulated recordings in {root} - expect: 'quiet' at the baseline; 'background' elevated on Y0-Y5, moving "
          "together, a 2 Hz line in the size of the readings")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=("record", "analyse", "compare", "baseline", "make-baseline", "synth"))
    ap.add_argument("what", nargs="*", help="analyse / compare: folders (globs ok, quote them)")
    ap.add_argument("--label", help="record: what is different in this recording, e.g. board_laptop_on_battery")
    ap.add_argument("--note", default="", help="record: free text for the record")
    ap.add_argument("--seconds", type=float, default=20.0, help="record: seconds of the X0 line (default 20)")
    ap.add_argument("--map-frames", type=int, default=16, help="record: frames of the whole matrix (default 16; 0 = none)")
    ap.add_argument("--part", choices=("lead", "tail", "both"), default="lead",
                    help="BER run folders: the stretch before the transmission (default), after it, or both")
    ap.add_argument("--out", help="output folder (compare; analyse of BER folders)")
    ap.add_argument("--simulate", action="store_true", help="record: simulated tablet (no hardware)")
    ap.add_argument("--simulate-amp", type=float, default=0.0, help="--simulate: amplitude of the simulated background")
    a = ap.parse_args()
    if a.cmd == "record":
        if not a.label or not re.fullmatch(r"[A-Za-z0-9_.+-]+", a.label):
            raise SystemExit("record needs --label <what is different now> (letters, digits, _ . + -)")
        record(a)
    elif a.cmd in ("analyse", "compare"):
        if not a.what:
            raise SystemExit(f"{a.cmd}: give the folders, e.g. 'data_maxtouch/bgcheck_*'")
        analyse(a)
    elif a.cmd == "make-baseline":
        make_baseline(a)
    elif a.cmd == "baseline":
        show_baseline()
    else:
        synth(a)


if __name__ == "__main__":
    main()
