#!/usr/bin/env python3
"""
Touch-event FEASIBILITY PROBE: which property of a phone's ordinary touch events follows the transmitter? (2026-11-30)

The step before touch_event_ber.py (frames, BER / PER): a 28 s slow ON / OFF pattern from the MSP430 board at
121.5 kHz, the finger resting on the logger app, and one table - every MotionEvent property, carrier on against
carrier off - plus the same analysis of a recording made WITHOUT transmission. The decoder is designed afterwards,
for the property that responds.

The pattern (PATTERN below, 1 s per step, 14 s on / 14 s off, runs of 1-3 s, starts with 3 s on):
      1110001010111001101100010010
It is not a plain square wave on purpose: a square wave matches itself again one period later and matches its
inverse half a period later, so neither the start nor the sign of an effect could be read from the event log (the
phone's clock and the board's are unrelated). This pattern fits in one place only: against itself at any other shift,
either sign, the correlation stays below 0.27.

The signal is the OOK of every BER test, slowed down: msp_trx_ber's own schedule builder with the pattern as the
states - on = carrier at the max level, off = switch on VREF (the off of the OOK frames, about -27 dB at a panel).
Nothing in msp_trx_ber.py / ask_trx_ber.py / touch_event_ber.py's BER path / the firmware is changed; MspTRX rev 2.

  transmitter laptop (the board), prompt-free: counts down --delay s (default 8), sends 28 s, switches off
      python touch_event_probe.py tx --current-ma 2.5 --label direct            [--carrier 121500] [--unit 1.0]
      python touch_event_probe.py tx --control --label direct_control           same countdown, NOTHING is sent and
                                                                                the board is not opened
  laptop with the tablet / phone on adb
      adb install -r ../screen-bloodflow-core-main/touch-event-logger/build/TouchEventLogger.apk      (once)
      open TouchEventLogger, VOLUME DOWN = new file, rest the finger on the black screen, run 'tx', then
      python touch_event_probe.py pull --label direct            [--control]    the app's newest log -> a run folder
    or without the app (kernel touch reports over adb; start it BEFORE 'tx'):
      python touch_event_probe.py record --label direct --seconds 50 [--control]
  analysis (any laptop; give the control folder together with the run, the table then shows both)
      python touch_event_probe.py analyse 'data_touchevents/probe_direct_*'      [--unit as the tx]
      python touch_event_probe.py synth                                          made-up logs, checks this script

What 'analyse' does
  properties (10 ms grid)  touch state: touching (a pointer is down), pointers (how many), transitions (down / up /
      pointer down / pointer up per s), rate (event samples per s - a panel that only reports changes goes quiet);
      level of the first pointer: x, y, pressure, size, touch major / minor, orientation, tool major / minor;
      roughness = summed |change| between successive samples per s: of the position (jitter), pressure, size, major.
      Roughness is there because a carrier that beats with the panel scan can shake a reading without moving its mean.
  per property  the 28 step means, a straight line removed (finger creep); the pattern is slid over the log in 10 ms
      steps, both signs -> r at the best place; p = how often 2000 other patterns with the same run lengths (shuffled)
      reach that r somewhere in the same log - so the search for the start and the log's own drift are paid for.
      'steps right' = steps on the correct side of the midpoint between the on and the off mean.
  verdict  RESPONDS = p <= 0.002 and >= 26 of 28 steps right; weak = p <= 0.002 only. 18 properties are tested, so
      p <= 0.002 keeps the chance of one false 'responds' in a log near 4 %; the control recording is the second guard.
  figure  probe.png: every property over time with the on steps shaded at the common start (the start of the best
      responding property; no shading if nothing responds) and its mean change around switch-on / switch-off.
A 28 s log cannot show effects weaker than about |r| 0.55: shuffled patterns reach that by chance.

Output: data_touchevents/probe_<label>_<time>/ (the log, meta.json, probe_result.json, probe.png);
        data_touchevents/probe_tx_<label>_<time>.json (transmit log).
"""
from __future__ import annotations

import argparse
import datetime
import glob
import json
import os
import subprocess
import sys
import time
import types

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import touch_event_ber as TE                    # noqa: E402  (the event-log readers; nothing there talks to hardware)

PATTERN = np.array([int(c) for c in "1110001010111001101100010010"])     # never change: recordings refer to it
CARRIER = 121500.0                              # where the OnePlus Pad answers most (11-28 / 11-29 sweeps)
DT = 0.01                                       # analysis grid [s]
PAD = 1.5                                       # grid before the first / after the last event [s] (the pattern ends with an off step)
N_SUR = 2000                                    # shuffled patterns of the significance test
P_MAX = 0.002
RIGHT_MIN = 26                                  # of 28 steps
LEVELS = ("x", "y", "pressure", "size", "major", "minor", "orientation", "tool_major", "tool_minor")
ROUGH = dict(jitter=("x", "y"), pressure_rough=("pressure",), size_rough=("size",), major_rough=("major",))
STATE = ("touching", "pointers", "transitions", "rate")
ORDER = STATE + LEVELS + tuple(ROUGH)
UNITS = dict(touching="fraction", pointers="count", transitions="per s", rate="per s", jitter="px per s",
             pressure_rough="per s", size_rough="per s", major_rough="per s")
UPS = ("UP", "POINTER_UP")


# ================================================================ event log -> property series on a 10 ms grid
def series(ev):
    """-> t0 (event-clock time of grid index 0), dict property -> series. Counts and roughness are sums per grid
    step; levels and states are held between samples."""
    keep = ev["action"] != "MARK"
    t, act, npnt, pid = ev["t"][keep], ev["action"][keep], ev["npointers"][keep], ev["id"][keep]
    o = np.lexsort((pid, t))                    # by time, the lowest pointer id first
    t, act, npnt, pid = t[o], act[o], npnt[o], pid[o]
    t0 = float(t[0]) - PAD
    n = int(np.ceil((t[-1] - t0 + PAD) / DT))
    k = np.minimum(((t - t0) / DT).astype(int), n - 1)
    first = np.r_[True, (np.diff(t) > 0) | (act[1:] != act[:-1])]            # one per event sample, not per pointer
    g = {}

    def hold(vals, kk):
        s = np.full(n, np.nan)
        s[kk] = vals
        idx = np.where(~np.isnan(s), np.arange(n), 0)
        np.maximum.accumulate(idx, out=idx)
        s = s[idx]
        ok = ~np.isnan(s)
        return np.where(ok, s, s[ok][0] if ok.any() else 0.0)                # before the first sample: its value

    after = np.where(np.isin(act, UPS), npnt - 1, npnt).astype(float)        # pointers on the screen after the event
    after[act == "CANCEL"] = 0
    g["pointers"] = hold(after, k)
    g["touching"] = (g["pointers"] > 0).astype(float)
    g["transitions"] = np.bincount(k[first & np.isin(act, TE.TRANS)], minlength=n).astype(float)
    g["rate"] = np.bincount(k[first], minlength=n).astype(float)
    live = ~np.isin(act, UPS + ("CANCEL",))
    prim = live & np.r_[True, np.diff(t) > 0 | ~live[:-1]]                   # first live row of each time stamp
    idx = np.where(prim)[0]
    new = np.r_[True, (pid[idx][1:] != pid[idx][:-1]) | np.isin(act[idx][1:], ("DOWN", "POINTER_DOWN"))]
    val = {}
    for key in LEVELS:
        v = np.asarray(ev.get(key, np.full(len(keep), np.nan)), float)[keep][o][idx]
        val[key] = v
        ok = ~np.isnan(v)
        g[key] = hold(v[ok], k[idx][ok]) if ok.any() else np.zeros(n)
    for key, parts in ROUGH.items():
        d = np.zeros(len(idx))
        if len(idx) > 1:
            d[1:] = np.sqrt(sum(np.diff(val[p]) ** 2 for p in parts))
        d[new | np.isnan(d)] = 0.0                                           # not across a lift / another pointer
        g[key] = np.bincount(k[idx], weights=d, minlength=n).astype(float)
    return t0, g


def per_second(name):
    return name in ("transitions", "rate") or name in ROUGH


# ================================================================ the pattern against one series
def detrend_rows(V):
    j = np.arange(V.shape[1]) - (V.shape[1] - 1) / 2
    V = V - V.mean(1, keepdims=True)
    return V - np.outer(V @ j / (j @ j), j)


def step_matrix(s, L, nstep):
    """V[k, j] = mean of the series over step j of a pattern starting at grid index k (every k that fits)"""
    c = np.concatenate([[0.0], np.cumsum(s)])
    K = len(s) - nstep * L + 1
    i = np.arange(K)[:, None] + np.arange(nstep + 1)[None, :] * L
    return (c[i[:, 1:]] - c[i[:, :-1]]) / L


def surrogates(pattern, rng, n=N_SUR):
    """other patterns with the same run lengths: on runs and off runs shuffled, started on or off"""
    edges = np.flatnonzero(np.diff(pattern)) + 1
    runs = np.split(pattern, edges)
    on, off = [len(r) for r in runs if r[0] == 1], [len(r) for r in runs if r[0] == 0]
    out, tries = [], 0
    while len(out) < n and tries < 50 * n:
        tries += 1
        a, b = rng.permutation(on), rng.permutation(off)
        lead = rng.integers(2)
        seq, ia, ib, cur = [], 0, 0, int(lead)
        while ia < len(a) or ib < len(b):
            if cur == 1 and ia < len(a):
                seq += [1] * int(a[ia]); ia += 1
            elif cur == 0 and ib < len(b):
                seq += [0] * int(b[ib]); ib += 1
            cur = 1 - cur
        s = np.array(seq)
        if len(s) == len(pattern) and not np.array_equal(s, pattern) and not np.array_equal(1 - s, pattern):
            out.append(s)
    return np.array(out, float)


def probe_series(s, pattern, L, sur):
    """-> dict (r, k, p, ...) of the best alignment of the pattern on one series, or None if the series is constant"""
    if np.ptp(s) <= 1e-9 * (abs(float(np.mean(s))) + 1.0):
        return None
    V = step_matrix(s, L, len(pattern))
    Vd = detrend_rows(V)
    nrm = np.linalg.norm(Vd, axis=1)
    okr = nrm > 1e-9 * (np.abs(V).mean() + 1e-12) * np.sqrt(V.shape[1])
    Vn = np.where(okr[:, None], Vd / np.where(okr, nrm, 1.0)[:, None], 0.0)
    pd = detrend_rows(pattern[None, :].astype(float))[0]
    r = Vn @ (pd / np.linalg.norm(pd))
    k = int(np.argmax(np.abs(r)))
    Sd = detrend_rows(sur)
    Sd /= np.linalg.norm(Sd, axis=1, keepdims=True)
    null = np.abs(Vn @ Sd.T).max(0)
    p = float((1 + np.sum(null >= abs(r[k]))) / (1 + len(null)))
    return dict(r=float(r[k]), k=k, p=p, null95=float(np.quantile(null, 0.95)), r_all=r, V=V, Vd=Vd)


def step_stats(v, vd, pattern, sign):
    on, off = pattern == 1, pattern == 0
    mid = 0.5 * (vd[on].mean() + vd[off].mean())
    right = int(np.sum((vd > mid) == (on if sign >= 0 else off)))
    sd = np.sqrt(0.5 * (vd[on].var(ddof=1) + vd[off].var(ddof=1)))
    return dict(on_mean=float(v[on].mean()), off_mean=float(v[off].mean()), steps_right=right,
                dprime=float((vd[on].mean() - vd[off].mean()) / sd) if sd > 0 else float("inf"))


def analyse_events(ev, info, unit, seed=20261130):
    """-> result dict + the series (for the figure)"""
    t0, g = series(ev)
    L = int(round(unit / DT))
    n = len(next(iter(g.values())))
    act = ev["action"]
    uniq = np.r_[True, (np.diff(ev["t"]) != 0) | (act[1:] != act[:-1])]
    counts = {k: int(np.sum((act == k) & uniq)) for k in ("DOWN", "UP", "POINTER_DOWN", "POINTER_UP", "MOVE", "CANCEL", "MARK")}
    span = float(np.ptp(ev["t"][act != "MARK"]))
    tools = sorted({int(x) for x in np.asarray(ev.get("tool", []), float) if not np.isnan(x)})
    res = dict(source=info.get("source"), header=info.get("header"), span_s=span, counts=counts,
               sample_rate_hz=float(g["rate"].sum() / max(span, 1e-9)), max_pointers=int(ev["npointers"].max()),
               tool_types=tools, unit_s=unit, pattern="".join(map(str, PATTERN)), properties={}, common_start_s=None)
    if n < len(PATTERN) * L + 1:
        res["error"] = f"the log spans {span:.1f} s - too short for the {len(PATTERN) * unit:g} s pattern"
        return res, t0, g
    sur = surrogates(PATTERN, np.random.default_rng(seed))
    fits = {}
    for name in ORDER:
        f = probe_series(g[name], PATTERN, L, sur)
        if f is None:
            res["properties"][name] = dict(constant=True, value=float(g[name][0]) * (1 / DT if per_second(name) else 1))
            continue
        sc = 1 / DT if per_second(name) else 1.0
        st = step_stats(f["V"][f["k"]] * sc, f["Vd"][f["k"]] * sc, PATTERN, f["r"])
        verdict = ("RESPONDS" if st["steps_right"] >= RIGHT_MIN else "weak") if f["p"] <= P_MAX else ""
        res["properties"][name] = dict(constant=False, r=f["r"], p=f["p"], null95=f["null95"], start_s=float(f["k"] * DT - PAD),
                                       verdict=verdict, **st)
        fits[name] = f
    hit = [nm for nm in fits if res["properties"][nm]["verdict"]]
    if hit:
        best = max(hit, key=lambda nm: (res["properties"][nm]["verdict"] == "RESPONDS", res["properties"][nm]["steps_right"],
                                        abs(res["properties"][nm]["r"])))
        kc = fits[best]["k"]
        res.update(common_start_s=float(kc * DT - PAD), common_from=best)
        w = int(round(0.1 / DT))
        for nm, f in fits.items():
            seg = f["r_all"][max(kc - w, 0):kc + w + 1]
            res["properties"][nm]["r_common"] = float(seg[np.argmax(np.abs(seg))])
    res["ranking"] = sorted(fits, key=lambda nm: (-(res["properties"][nm]["verdict"] == "RESPONDS"), -bool(res["properties"][nm]["verdict"]),
                                                  -res["properties"][nm]["steps_right"], -abs(res["properties"][nm]["r"])))
    return res, t0, g


# ================================================================ report
def fmt(x):
    ax = abs(x)
    return f"{x:.0f}" if ax >= 1000 else f"{x:.1f}" if ax >= 100 else f"{x:.2f}" if ax >= 1 else f"{x:.4f}"


def report(name, res, control):
    c = res["counts"]
    print(f"\n== {name}" + ("   (CONTROL: recorded without transmission)" if control else ""))
    print(f"  {res['span_s']:.1f} s of events ({res['source']}): DOWN {c['DOWN']}, UP {c['UP']}, POINTER_DOWN {c['POINTER_DOWN']}, "
          f"POINTER_UP {c['POINTER_UP']}, MOVE {c['MOVE']}, CANCEL {c['CANCEL']}; {res['sample_rate_hz']:.0f} samples/s, "
          f"up to {res['max_pointers']} pointer(s) at once" + (f", tool type(s) {res['tool_types']}" if res["tool_types"] else ""))
    if res.get("error"):
        print("  ** " + res["error"] + " **")
        return
    print(f"  {'property':15s} {'r':>6s} {'p':>7s} {'on':>10s} {'off':>10s} {'change':>8s} {'steps right':>12s} {'start s':>8s} "
          f"{'r at common':>12s}  verdict")
    for nm in res["ranking"]:
        q = res["properties"][nm]
        ch = 100 * (q["on_mean"] - q["off_mean"]) / abs(q["off_mean"]) if abs(q["off_mean"]) > 1e-12 else float("nan")
        rc = f"{q['r_common']:+.2f}" if "r_common" in q else "-"
        print(f"  {nm:15s} {q['r']:+6.2f} {q['p']:7.4f} {fmt(q['on_mean']):>10s} {fmt(q['off_mean']):>10s} "
              f"{(f'{ch:+.1f} %' if np.isfinite(ch) else '-'):>8s} {q['steps_right']:6d}/{len(PATTERN):<5d} {q['start_s']:8.2f} {rc:>12s}  {q['verdict']}")
    const = [f"{nm} = {fmt(q['value'])}" for nm, q in res["properties"].items() if q.get("constant")]
    if const:
        print("  constant over the whole log: " + ", ".join(const))
    resp = [nm for nm in res["ranking"] if res["properties"][nm]["verdict"] == "RESPONDS"]
    weak = [nm for nm in res["ranking"] if res["properties"][nm]["verdict"] == "weak"]
    if control:
        print("  -> " + ("** the CONTROL shows a response in " + ", ".join(resp + weak) + ": something other than the carrier "
                         "follows the pattern, or this is not a control **" if resp + weak else
                         "control clean: no property follows the pattern"))
    elif resp:
        q = res["properties"][resp[0]]
        print(f"  -> responds most reliably: {resp[0]} ({q['steps_right']}/{len(PATTERN)} steps right, r {q['r']:+.2f}, "
              f"{'higher' if q['r'] > 0 else 'lower'} with the carrier on)"
              + (f"; also {', '.join(resp[1:])}" if resp[1:] else "") + (f"; weak: {', '.join(weak)}" if weak else "")
              + f". Pattern start {res['common_start_s']:.2f} s after the first event.")
    elif weak:
        print("  -> weak response only (p <= %.3g but too few steps right): %s" % (P_MAX, ", ".join(weak)))
    else:
        print(f"  -> no property follows the pattern (best |r| {max(abs(res['properties'][n]['r']) for n in res['ranking']):.2f}; "
              "shuffled patterns reach about 0.55 by chance)")


def compare(rows):
    """the run(s) next to the control(s), property by property"""
    runs = [(n, r) for n, r, c in rows if not c and not r.get("error")]
    ctrl = [(n, r) for n, r, c in rows if c and not r.get("error")]
    if not runs or not ctrl:
        return
    print("\n== transmission against control (|r| of the best alignment, p)")
    head = "  property       " + "".join(f"  {('TX ' + n)[-26:]:>26s}" for n, _ in runs) + "".join(f"  {('CTRL ' + n)[-26:]:>26s}" for n, _ in ctrl)
    print(head)
    for nm in ORDER:
        cells = []
        for _, r in runs + ctrl:
            q = r["properties"].get(nm, {})
            cells.append(f"{'constant':>26s}" if q.get("constant", True) else f"{abs(q['r']):14.2f}  p {q['p']:.4f} {q['verdict'][:1] or ' '}")
        print(f"  {nm:15s}" + "".join("  " + c for c in cells))
    print("  (R = responds, w = weak. A property counts only if it responds in the transmission and not in the control.)")


def figure(path, title, res, t0, g):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    INK, INK2, MUTED, GRID, SURF, BLUE, SHADE = "#0b0b0b", "#52514e", "#898781", "#e1e0d9", "#fcfcfb", "#2a78d6", "#e9e8e2"
    names = [nm for nm in ORDER if not res["properties"].get(nm, {}).get("constant", True)]
    if not names:
        return False
    L = int(round(res["unit_s"] / DT))
    kc = None if res["common_start_s"] is None else int(round((res["common_start_s"] + PAD) / DT))
    n = len(g[names[0]])
    tt = np.arange(n) * DT - PAD
    fig, axs = plt.subplots(len(names), 3, figsize=(12, 0.95 * len(names) + 1.3), squeeze=False, facecolor=SURF,
                            gridspec_kw=dict(width_ratios=[5, 1, 1], hspace=0.55, wspace=0.16))
    pre, post, rb = int(round(0.5 / DT)), int(round(min(1.0, res["unit_s"]) / DT)), 5
    edges = {1: [j for j in range(len(PATTERN)) if PATTERN[j] == 1 and (j == 0 or PATTERN[j - 1] == 0)],
             0: [j for j in range(len(PATTERN)) if PATTERN[j] == 0 and PATTERN[j - 1] == 1]}
    for i, nm in enumerate(names):
        q, s = res["properties"][nm], g[nm]
        ax = axs[i, 0]
        if per_second(nm):                      # sums: per-second values in 0.1 s bins
            m = n // 10 * 10
            ax.step(tt[:m:10], s[:m].reshape(-1, 10).sum(1) / (10 * DT), where="post", color=BLUE, lw=0.9)
        else:
            ax.plot(tt, s, color=BLUE, lw=0.9)
        if kc is not None:
            for j in np.flatnonzero(PATTERN):
                ax.axvspan((kc + j * L) * DT - PAD, (kc + (j + 1) * L) * DT - PAD, color=SHADE, lw=0, zorder=0)
        ax.set_xlim(tt[0], tt[-1])
        ax.set_title(f"{nm}" + (f" [{UNITS[nm]}]" if nm in UNITS else "") + f"    r {q['r']:+.2f}, p {q['p']:.4f}, "
                     f"{q['steps_right']}/{len(PATTERN)} steps right" + (f"    {q['verdict']}" if q["verdict"] else ""),
                     loc="left", fontsize=8, color=INK if q["verdict"] else INK2, fontweight="bold" if q["verdict"] else "normal", pad=3)
        for e, col in ((1, 1), (0, 2)):
            ae = axs[i, col]
            if kc is not None:
                W = []
                for j in edges[e]:
                    a0 = kc + j * L
                    if a0 - pre >= 0 and a0 + post <= n:
                        w = s[a0 - pre:a0 + post] * (1 / DT if per_second(nm) else 1.0)
                        W.append(w - w[:pre].mean())
                if W:
                    w = np.mean(W, 0)
                    m = len(w) // rb * rb
                    ae.plot((np.arange(m // rb) * rb + rb / 2) * DT - pre * DT, w[:m].reshape(-1, rb).mean(1), color=BLUE, lw=1.2)
                ae.axvline(0, color=MUTED, lw=0.6)
                ae.axhline(0, color=GRID, lw=0.6, zorder=0)
            else:
                ae.text(0.5, 0.5, "no common\nstart", transform=ae.transAxes, ha="center", va="center", fontsize=7, color=MUTED)
                ae.set_yticks([])
            ae.set_xlim(-pre * DT, post * DT)
            if i == 0:
                ae.set_title("mean change at switch-" + ("on" if e else "off"), fontsize=8, color=INK2, pad=3)
        if kc is not None:
            lo = min(axs[i, 1].get_ylim()[0], axs[i, 2].get_ylim()[0]); hi = max(axs[i, 1].get_ylim()[1], axs[i, 2].get_ylim()[1])
            axs[i, 1].set_ylim(lo, hi); axs[i, 2].set_ylim(lo, hi); axs[i, 2].set_yticklabels([])
        for a in axs[i]:
            a.set_facecolor(SURF)
            a.tick_params(labelsize=7, colors=MUTED, length=2.5, width=0.6)
            for sp in ("top", "right"):
                a.spines[sp].set_visible(False)
            for sp in ("left", "bottom"):
                a.spines[sp].set_color(GRID)
            if i < len(names) - 1:
                a.set_xticklabels([])
    axs[-1, 0].set_xlabel("time after the first event [s]", fontsize=8, color=INK2)
    axs[-1, 1].set_xlabel("s after the switch", fontsize=8, color=INK2)
    axs[-1, 2].set_xlabel("s after the switch", fontsize=8, color=INK2)
    fig.suptitle(title + ("\ngrey = carrier on (pattern placed at the best responding property's start)" if kc is not None
                          else "\nno property follows the pattern: the pattern cannot be placed, nothing is shaded"),
                 fontsize=9.5, color=INK, x=0.07, y=1 - 0.25 / (0.95 * len(names) + 1.3), ha="left", va="top")
    fig.subplots_adjust(left=0.07, right=0.985, bottom=0.6 / (0.95 * len(names) + 1.3), top=1 - 1.0 / (0.95 * len(names) + 1.3))
    fig.savefig(path, dpi=140, facecolor=SURF)
    plt.close(fig)
    return True


# ================================================================ commands
def countdown(sec):
    end = time.time() + sec
    while True:
        left = end - time.time()
        if left <= 0:
            break
        print(f"\r  starts in {left:4.1f} s - finger resting on the logger screen, do not move  ", end="", flush=True)
        time.sleep(min(0.1, left))
    print("\r" + " " * 78 + "\r", end="", flush=True)


def follow(t_first, unit):
    """show the step that is on the air until the pattern is over"""
    total = len(PATTERN) * unit
    while True:
        e = time.time() - t_first
        if e >= total:
            break
        j = max(int(e / unit), 0)
        print(f"\r  step {j + 1:2d}/{len(PATTERN)}  {'ON ' if PATTERN[j] else 'off'}  " + "".join("#" if x else "." for x in PATTERN[:j + 1]),
              end="", flush=True)
        time.sleep(0.05)
    print()


def tx(a):
    os.makedirs(TE.OUT, exist_ok=True)
    stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    path = os.path.join(TE.OUT, f"probe_tx_{a.label}_{stamp}.json")
    log = dict(kind="probe_tx", label=a.label, control=bool(a.control), pattern="".join(map(str, PATTERN)), unit_s=a.unit,
               delay_s=a.delay, created=stamp)
    total = len(PATTERN) * a.unit
    if a.control:                               # the same procedure, no board: the port is not even opened
        print(f"CONTROL - nothing is sent and the board is not opened. Same timing: {a.delay:g} s countdown, {total:g} s pattern time.")
        countdown(a.delay)
        t_first = time.time()
        follow_control(t_first, total)
        log.update(t_first_local=t_first)
        json.dump(log, open(path, "w"), indent=1)
        print(f"control over. Keep the finger on 3 s more, then pull the log with --control.  log: {os.path.relpath(path, HERE)}")
        return
    import msp_trx_ber as M                     # the BER tool's own board check, current check and schedule builder
    ns = types.SimpleNamespace(carrier=a.carrier, schemes=["ook"], mods="ook", fsk_zero=M.FSK_ZERO, current_ma=a.current_ma,
                               port=a.port, wave="square", ask2_index=2, ladder_db=None)
    M.need_current(ns)
    if not M.MTX.n_of_hz(a.carrier):
        raise SystemExit("carrier outside what the board can make (16 MHz / N)")
    dev, info = M.open_board(ns)
    print(f"Transmitter: {info['line']}")
    try:
        sched, plan = M.schedule("ook", 1.0 / a.unit, PATTERN, ns)
        got = dev.upload_schedule(sched)
        print(f"pattern {''.join(map(str, PATTERN))}: {len(PATTERN)} steps of {plan['sym_us'] / 1e6:g} s = {plan['total_s']:g} s, "
              f"carrier {plan['carrier_hz']:.1f} Hz, max level, off = switch on VREF. Uploaded {got}.")
        countdown(a.delay)
        t_first, _ = dev.go()
        follow(t_first, a.unit)
        ok = dev.wait_done(5.0)
        st = dev.status()
        dev.off()
        print(f"sent: state {st.get('state')}, steps {st.get('events')}, failed switch writes {st.get('adg_err')}"
              + ("" if ok else "  ** did not finish **"))
        log.update(t_first_local=t_first, carrier_asked_hz=a.carrier, carrier_hz=plan["carrier_hz"], carrier_n=plan["carrier_n"],
                   smclk_hz=plan["smclk_hz"], current_ma=a.current_ma, firmware=info["line"], status=st, finished=bool(ok))
        json.dump(log, open(path, "w"), indent=1)
    except KeyboardInterrupt:
        print("\nstopped (Ctrl+C)")
    finally:
        try:
            dev.off()
        finally:
            dev.close()
    print(f"carrier off. Keep the finger on 3 s more, then pull the log.  log: {os.path.relpath(path, HERE)}")


def follow_control(t_first, total):
    while time.time() - t_first < total:
        print(f"\r  control: {time.time() - t_first:4.1f} / {total:g} s, nothing on the air  ", end="", flush=True)
        time.sleep(0.1)
    print()


def run_dir(a):
    return TE.run_dir("probe_" + a.label)


def pull(a):
    r = TE.adb(a, "shell", "ls", "-t", f"/sdcard/Android/data/{TE.PKG}/files/", capture_output=True, text=True)
    names = [x for x in r.stdout.split() if x.startswith("touchlog_")]
    if not names:
        raise SystemExit("no touchlog_*.csv on the device (" + (r.stderr.strip() or "folder empty - was the app opened?") + ")")
    d = run_dir(a)
    TE.adb(a, "pull", f"/sdcard/Android/data/{TE.PKG}/files/{names[0]}", os.path.join(d, names[0]), check=True)
    json.dump(dict(kind="app", probe=True, control=bool(a.control), label=a.label, file=names[0],
                   created=datetime.datetime.now().isoformat(timespec="seconds")), open(os.path.join(d, "meta.json"), "w"), indent=1)
    print(f"saved {os.path.relpath(d, HERE)}" + ("  (control)" if a.control else "")
          + f"\nnext:  python touch_event_probe.py analyse '{os.path.relpath(os.path.dirname(d), HERE)}/probe_*'")


def record(a):
    d = run_dir(a)
    print(f"recording 'getevent -lt' for {a.seconds:g} s - {a.label}" + (" (control)" if a.control else "")
          + ". Finger on the screen; start the tx command now.", flush=True)
    t0 = time.time()
    p = subprocess.Popen(["adb"] + (["-s", a.serial] if a.serial else []) + ["shell", "getevent", "-lt"],
                         stdout=open(os.path.join(d, "getevent.txt"), "w"), stderr=subprocess.STDOUT)
    try:
        while time.time() - t0 < a.seconds and p.poll() is None:
            time.sleep(0.5)
    except KeyboardInterrupt:
        print("stopped (Ctrl+C)")
    finally:
        p.terminate()
    json.dump(dict(kind="getevent", probe=True, control=bool(a.control), label=a.label, seconds=time.time() - t0, host_t0=t0,
                   created=datetime.datetime.now().isoformat(timespec="seconds")), open(os.path.join(d, "meta.json"), "w"), indent=1)
    print(f"saved {os.path.relpath(d, HERE)}")


def analyse(a):
    dirs = sorted({d for p in a.what for d in glob.glob(p) if os.path.isdir(d)})
    if not dirs:
        raise SystemExit("no run folder (give data_touchevents/probe_<label>_* - quote the pattern)")
    rows = []
    for d in dirs:
        meta = json.load(open(os.path.join(d, "meta.json"))) if os.path.exists(os.path.join(d, "meta.json")) else {}
        control = bool(meta.get("control")) or a.control
        ev, info = TE.load_events(d)
        res, t0, g = analyse_events(ev, info, a.unit)
        res["control"] = control
        report(os.path.basename(d), res, control)
        json.dump(res, open(os.path.join(d, "probe_result.json"), "w"), indent=1, default=float)
        if not res.get("error") and figure(os.path.join(d, "probe.png"),
                                           os.path.basename(d) + ("  -  CONTROL, no transmission" if control else ""), res, t0, g):
            print(f"  figure: {os.path.relpath(os.path.join(d, 'probe.png'), HERE)}")
        rows.append((os.path.basename(d), res, control))
    compare(rows)
    if not any(c for _, _, c in rows):
        print("\n(no control recording among these folders: record one with 'tx --control' + 'pull --control' and analyse both together)")


# ================================================================ synth: made-up logs (no hardware)
def synth_events(rng, effect, unit=1.0, rate=120.0, lead=9.3, tail=4.0):
    """a resting finger reported at `rate` Hz, with slow creep in pressure and size. effect while the carrier is on:
    None | 'size' (touch size +12 %) | 'noise' (position and pressure 4x noisier, means unchanged) |
    'lift' (each report drops the touch with probability 0.3) | 'ghost' (a second pointer appears)"""
    n = len(PATTERN)
    T = np.arange(0.0, lead + n * unit + tail, 1 / rate)
    rows, down, ghost = [], False, False
    for t in T:
        j = int((t - lead) / unit)
        on = t >= lead and j < n and PATTERN[j] == 1
        creep = 1.0 + 0.10 * t / T[-1]
        nz = 4.0 if (on and effect == "noise") else 1.0
        x, y = 500 + rng.normal(0, 0.4 * nz), 900 + rng.normal(0, 0.4 * nz)
        maj = 9.0 * creep * (1.12 if (on and effect == "size") else 1.0) + rng.normal(0, 0.25)
        pr = 0.5 * creep + rng.normal(0, 0.01 * nz)
        base = (x, y, pr, maj / 400, maj, 0.8 * maj, 1.0, 0.3 + rng.normal(0, 0.01), 1.1 * maj, 0.9 * maj)
        if on and effect == "lift" and rng.random() < 0.3:
            if down:
                rows.append((t, "UP", 0, 1, 0) + base); down = False
            continue
        if not down:
            rows.append((t, "DOWN", 0, 1, 0) + base); down = True
            continue
        want = on and effect == "ghost"
        gb = (200 + rng.normal(0, 1), 300 + rng.normal(0, 1), 0.2, 0.01, 4.0, 3.0, 1.0, 0.0, 4.0, 3.0)
        if want and not ghost:
            rows += [(t, "POINTER_DOWN", 1, 2, 0) + base, (t, "POINTER_DOWN", 1, 2, 1) + gb]; ghost = True
        elif ghost and not want:
            rows += [(t, "POINTER_UP", 1, 2, 0) + base, (t, "POINTER_UP", 1, 2, 1) + gb]; ghost = False
        elif ghost:
            rows += [(t, "MOVE", -1, 2, 0) + base, (t, "MOVE", -1, 2, 1) + gb]
        else:
            rows.append((t, "MOVE", -1, 1, 0) + base)
    a = np.array(rows, dtype=object)
    cols = ("x", "y", "pressure", "size", "major", "minor", "tool", "orientation", "tool_major", "tool_minor")
    ev = dict(t=a[:, 0].astype(float) + 7654.0, action=a[:, 1].astype(str), action_id=a[:, 2].astype(int),
              npointers=a[:, 3].astype(int), id=a[:, 4].astype(int))
    ev.update({c: a[:, 5 + i].astype(float) for i, c in enumerate(cols)})
    return ev, 7654.0 + lead


def write_app_csv(path, ev):
    with open(path, "w") as f:
        f.write("# TouchEventLogger 2 device=made-up\n")
        f.write("t_event_ns,t_recv_uptime_ms,hist,action,action_id,npointers,id,x,y,pressure,size,major,minor,tool,orientation,tool_major,tool_minor\n")
        for i in range(len(ev["t"])):
            f.write(f"{int(round(ev['t'][i] * 1e9))},{int(ev['t'][i] * 1e3)},0,{ev['action'][i]},{ev['action_id'][i]},{ev['npointers'][i]},"
                    f"{ev['id'][i]},{float(ev['x'][i])!r},{float(ev['y'][i])!r},{float(ev['pressure'][i])!r},{float(ev['size'][i])!r},{float(ev['major'][i])!r},{float(ev['minor'][i])!r},"
                    f"{int(ev['tool'][i])},{float(ev['orientation'][i])!r},{float(ev['tool_major'][i])!r},{float(ev['tool_minor'][i])!r}\n")


def synth(a):
    import tempfile
    rng = np.random.default_rng(20261130)
    ok = True
    want = dict(size=("major", "minor", "size", "tool_major", "tool_minor"), noise=tuple(ROUGH),
                lift=("transitions", "touching", "pointers", "rate"), ghost=("pointers", "transitions"))
    root = tempfile.mkdtemp(prefix="probe_synth_")
    for effect in (None, "size", "noise", "lift", "ghost"):
        ev, t_true = synth_events(rng, effect, a.unit)
        d = os.path.join(root, f"probe_{effect or 'control'}")
        os.makedirs(d)
        write_app_csv(os.path.join(d, "touchlog_made_up.csv"), ev)          # through the app's file format and its reader
        ev2, info = TE.load_events(d)
        res, t0, g = analyse_events(ev2, info, a.unit)
        report(f"made-up log, carrier effect: {effect or 'none'}", res, effect is None)
        figure(os.path.join(d, "probe.png"), f"MADE-UP log (not a measurement), effect: {effect or 'none'}", res, t0, g)
        hits = [nm for nm in res["ranking"] if res["properties"][nm]["verdict"]]
        if effect is None:
            good = not hits
        else:
            start = res["common_start_s"]
            err = None if start is None else start + float(ev2["t"][0]) - t_true
            good = bool(hits) and hits[0] in want[effect] and res["properties"][hits[0]]["verdict"] == "RESPONDS" \
                and res["properties"][hits[0]]["r"] > 0 and err is not None and abs(err) < 0.1
            print(f"  (true start {t_true - float(ev2['t'][0]):.2f} s after the first event, found "
                  + (f"{start:.2f} s" if start is not None else "none") + ")")
        print(f"  -> {'as expected' if good else 'NOT AS EXPECTED'}")
        ok &= good
    # how often does a log without any effect produce a verdict? (30 made-up controls x the properties that vary)
    false = tests = 0
    for _ in range(30):
        ev, _ = synth_events(rng, None, a.unit)
        res, _, _ = analyse_events(ev, dict(source="synthetic"), a.unit, seed=int(rng.integers(1 << 30)))
        v = [q for q in res["properties"].values() if not q.get("constant")]
        tests += len(v)
        false += sum(bool(q["verdict"]) for q in v)
    print(f"\n30 more made-up controls: {false} verdict(s) in {tests} property tests (expected about {P_MAX * tests:.1f})")
    ok &= false <= 3
    # the transmit schedule, built as 'tx' builds it (no board): on = max level at the carrier, off = the OOK off word
    import msp_trx_ber as M
    ns = types.SimpleNamespace(carrier=a.carrier, schemes=["ook"], mods="ook", fsk_zero=M.FSK_ZERO, ask2_index=2, ladder_db=None)
    sched, plan = M.schedule("ook", 1.0 / a.unit, PATTERN, ns)
    (step_us, reps, words), = sched
    w_on, w_off = M.A.word(0, a.carrier), M.A.word(None, a.carrier)
    good = step_us == int(round(a.unit * 1e6)) and reps == 1 and len(words) == len(PATTERN) and \
        all(w == (w_on if s else w_off) for w, s in zip(words, PATTERN)) and step_us <= 8_000_000
    print(f"transmit schedule: {len(words)} steps of {step_us / 1e6:g} s, {int(PATTERN.sum())} on / {int((1 - PATTERN).sum())} off, "
          f"carrier {a.carrier:g} Hz -> 16 MHz / {plan['carrier_n']} = {plan['carrier_hz']:.1f} Hz at the nominal clock "
          f"-> {'ok' if good else 'NOT AS EXPECTED'}")
    ok &= good
    print(f"figures of the made-up logs: {root}")
    print("\n" + ("ALL AS EXPECTED" if ok else "SOMETHING IS OFF - see above"))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=("tx", "pull", "record", "analyse", "synth"))
    ap.add_argument("what", nargs="*", help="analyse: run folders (globs ok)")
    ap.add_argument("--label", default="test")
    ap.add_argument("--control", action="store_true",
                    help="tx: same countdown and timing, nothing sent, board not opened; pull / record / analyse: mark the recording as the control")
    ap.add_argument("--carrier", type=float, default=CARRIER, help="tx: carrier [Hz]; the board sends the nearest 16 MHz / N (default 121500)")
    ap.add_argument("--unit", type=float, default=1.0, help="seconds per pattern step (default 1.0 -> 28 s); the same for tx and analyse")
    ap.add_argument("--delay", type=float, default=8.0, help="tx: countdown before the first step [s]")
    ap.add_argument("--current-ma", type=float, help="tx: current of the max level (IEC 60601-1 check), e.g. 2.5")
    ap.add_argument("--seconds", type=float, default=50.0, help="record: how long")
    ap.add_argument("--serial", help="adb serial, if more than one device is connected")
    ap.add_argument("--port", help="tx: serial port of the board (default: found by itself)")
    a = ap.parse_args()
    if not 0.2 <= a.unit <= 4.0 or abs(a.unit / DT - round(a.unit / DT)) > 1e-6:
        raise SystemExit("--unit: 0.2 .. 4 s, a multiple of 10 ms")
    dict(tx=tx, pull=pull, record=record, analyse=analyse, synth=synth)[a.cmd](a)


if __name__ == "__main__":
    main()
