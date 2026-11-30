#!/usr/bin/env python3
"""
Root-free receive path: do our frames show up in a phone's ordinary TOUCH EVENTS? (feasibility kit, 2026-11-29)

Idea (a colleague; Nguyen et al., "Battery-Free Identification Token for Touch Sensing Devices", SenSys 2016): instead of
the raw capacitance map (root, a debug node), read what every Android app gets - touch down / up / move events with
time stamps, coordinates, pointer ids, pressure and size - and see whether the transmitter's on / off keying changes
them. That paper switches a capacitor under a pad lying on the screen and reads MotionEvents (30-46 bit/s); ours
injects a carrier through the body while the user's own finger rests on the screen, which is a different mechanism:
whether it makes events at all is what this kit is for.
FIRST run touch_event_probe.py (2026-11-30): a 28 s slow on / off pattern and a no-transmission control, to see which
event property responds at all; the frames below come after that.

The transmit side is unchanged: the same frames, schedule and command as every BER test,
      python msp_trx_ber.py tx --label <x> --current-ma 2.5 --schemes ook --bitrates 5 --rounds 10 [--carrier HZ]
(the other laptop; start it by hand once the logger runs). Nothing here talks to the board or the tablet tools.

Two root-free ways to log the events, same analysis:
  the app   screen-bloodflow-core-main/touch-event-logger (TouchEventLogger.apk, standard MotionEvent API):
              adb install -r screen-bloodflow-core-main/touch-event-logger/build/TouchEventLogger.apk     (once)
              open it, rest the finger on its black screen, run the transmission, then
              python touch_event_ber.py pull --label direct_ook5
  getevent  no app, the kernel's own multi-touch reports over adb (works without root on most devices):
              python touch_event_ber.py record --label direct_ook5 --seconds 240
Then, with the SAME --bitrates / --rounds / --seed / --send as the tx command:
      python touch_event_ber.py analyse data_touchevents/<run> --bitrates 5 --rounds 10
      python touch_event_ber.py synth                          a made-up phone, to check this script (no hardware)

What 'analyse' does: (1) plain counts - downs, ups, extra pointers, samples per second; (2) the frame start: the
known on / off sequence of the recording's symbols is slid over the event stream in 1 ms steps (the phone's clock
and the transmitter's are unrelated) for each FEATURE below, and the best match is taken - so, as in every BER
test here, the timing is found with the sent sequence ('known-timing'), and here the polarity too; (3) per
feature: its value in every symbol, on against off; two clusters -> one decision per symbol -> symbol errors; the
decisions go through the frames' own decoder (trx rate-1/2 code + CRC) -> BER before / after FEC and PER.
Features per symbol: samples (all event samples), transitions (down / up / pointer down / pointer up), pointers
(mean number of pointers on the screen), major (mean touch size of the first pointer), pressure, jitter (path
length of the first pointer). A control recording without the transmitter must give no match (r near 0, errors
near 50 %): run it once.

Output: data_touchevents/<label>_<time>/ (events.csv or getevent.txt, meta.json, result.json).
"""
from __future__ import annotations

import argparse
import csv
import datetime
import glob
import json
import os
import re
import subprocess
import sys
import time
import types

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
OUT = os.path.join(HERE, "data_touchevents")
PKG = "com.screenbloodflow.touchlog"
FEATURES = ("samples", "transitions", "pointers", "major", "pressure", "jitter")
TRANS = ("DOWN", "UP", "POINTER_DOWN", "POINTER_UP")


# ================================================================ event logs -> one table
def read_app_csv(path):
    """TouchEventLogger CSV -> dict of arrays (one row per pointer per sample)"""
    head, rows = "", []
    with open(path) as f:
        for ln in f:
            if ln.startswith("#"):
                head = ln.strip()
            elif ln.startswith("t_event_ns"):
                continue
            else:
                p = ln.rstrip("\n").split(",")
                if len(p) >= 14:
                    rows.append(p)
    if not rows:
        raise SystemExit(f"{path}: no event rows")
    wide = min(len(p) for p in rows) >= 17       # log format 2 (2026-11-30): + orientation, tool major / minor
    a = np.array([p[:17 if wide else 14] for p in rows], dtype=object)
    nan = np.full(len(a), np.nan)
    ev = dict(t=a[:, 0].astype(np.int64) / 1e9, action=a[:, 3].astype(str), action_id=a[:, 4].astype(int),
              npointers=a[:, 5].astype(int), id=a[:, 6].astype(int), x=a[:, 7].astype(float), y=a[:, 8].astype(float),
              pressure=a[:, 9].astype(float), size=a[:, 10].astype(float), major=a[:, 11].astype(float),
              minor=a[:, 12].astype(float), tool=a[:, 13].astype(float),
              orientation=a[:, 14].astype(float) if wide else nan, tool_major=a[:, 15].astype(float) if wide else nan,
              tool_minor=a[:, 16].astype(float) if wide else nan, recv=a[:, 1].astype(float) / 1e3)
    return ev, dict(source="app", header=head)


def parse_getevent(text):
    """'adb shell getevent -lt' (multi-touch protocol B) -> the same table. One row per touched slot per SYN_REPORT,
    action DOWN / POINTER_DOWN / UP / POINTER_UP for the slot that changed, MOVE otherwise."""
    pat = re.compile(r"^\[\s*(\d+\.\d+)\]\s+(\S+):\s+(\S+)\s+(\S+)\s+(\S+)")
    slots, cur, dev_slots = {}, {}, {}
    rows, changed = [], []
    for ln in text.splitlines():
        m = pat.match(ln)
        if not m:
            continue
        t, dev, typ, code, val = float(m[1]), m[2], m[3], m[4], m[5]
        st = dev_slots.setdefault(dev, dict(slot=0, slots={}))
        slots = st["slots"]
        if typ == "EV_ABS":
            v = int(val, 16)
            if code == "ABS_MT_SLOT":
                st["slot"] = v
            elif code == "ABS_MT_TRACKING_ID":
                s = st["slot"]
                if v == 0xFFFFFFFF:
                    if s in slots:
                        changed.append(("up", s, dict(slots[s])))
                        del slots[s]
                else:
                    slots[s] = dict(id=v, x=np.nan, y=np.nan, major=np.nan, pressure=np.nan, minor=np.nan,
                                    orientation=np.nan, tool_major=np.nan, tool_minor=np.nan)
                    changed.append(("down", s, None))
            elif st["slot"] in slots:
                key = dict(ABS_MT_POSITION_X="x", ABS_MT_POSITION_Y="y", ABS_MT_TOUCH_MAJOR="major",
                           ABS_MT_PRESSURE="pressure", ABS_MT_TOUCH_MINOR="minor", ABS_MT_ORIENTATION="orientation",
                           ABS_MT_WIDTH_MAJOR="tool_major", ABS_MT_WIDTH_MINOR="tool_minor").get(code)
                if key:
                    slots[st["slot"]][key] = float(v)
        elif typ == "EV_SYN" and code == "SYN_REPORT":
            n = len(slots)
            for kind, s, old in changed:
                if kind == "up":                 # the pointer that left: one row with its last values
                    rows.append((t, "UP" if n == 0 else "POINTER_UP", old["id"], n + 1, old["id"], old["x"], old["y"],
                                 old["pressure"], np.nan, old["major"], old["minor"], old["orientation"],
                                 old["tool_major"], old["tool_minor"]))
            downs = {s for kind, s, _ in changed if kind == "down" and s in slots}
            for s, p in slots.items():
                act = ("DOWN" if n == 1 else "POINTER_DOWN") if s in downs else "MOVE"
                rows.append((t, act, p["id"] if s in downs else -1, n, p["id"], p["x"], p["y"], p["pressure"], np.nan,
                             p["major"], p["minor"], p["orientation"], p["tool_major"], p["tool_minor"]))
            changed = []
    if not rows:
        raise SystemExit("no multi-touch reports in the getevent text (is it 'getevent -lt'? did anything touch?)")
    a = np.array(rows, dtype=object)
    ev = dict(t=a[:, 0].astype(float), action=a[:, 1].astype(str), action_id=a[:, 2].astype(int), npointers=a[:, 3].astype(int),
              id=a[:, 4].astype(int), x=a[:, 5].astype(float), y=a[:, 6].astype(float), pressure=a[:, 7].astype(float),
              size=a[:, 8].astype(float), major=a[:, 9].astype(float), minor=a[:, 10].astype(float),
              orientation=a[:, 11].astype(float), tool_major=a[:, 12].astype(float), tool_minor=a[:, 13].astype(float),
              tool=np.full(len(a), np.nan))
    return ev, dict(source="getevent")


def load_events(d):
    for name in sorted(os.listdir(d)):
        p = os.path.join(d, name)
        if name.endswith(".csv") and name.startswith(("touchlog", "events")):
            return read_app_csv(p)
        if name.startswith("getevent"):
            return parse_getevent(open(p, errors="replace").read())
    raise SystemExit(f"{d}: no touchlog_*.csv / getevent.txt")


# ================================================================ features on a 1 ms grid
def grid(ev):
    """-> t0, dict(feature -> series on a 1 ms grid). Counts are per ms; levels are held between samples."""
    t = ev["t"]
    o = np.argsort(t, kind="stable")
    t = t[o]
    act, npnt, pid = ev["action"][o], ev["npointers"][o], ev["id"][o]
    t0 = float(t[0]) - 0.5
    n = int(np.ceil((t[-1] - t0 + 0.5) * 1000))
    k = np.minimum(((t - t0) * 1000).astype(int), n - 1)
    g = {}
    first = np.r_[True, (np.diff(t) > 0) | (act[1:] != act[:-1])]              # one count per event sample, not per pointer
    g["samples"] = np.bincount(k[first], minlength=n).astype(float)
    tr = np.isin(act, TRANS) & first
    g["transitions"] = np.bincount(k[tr], minlength=n).astype(float)
    after = np.where(np.isin(act, ("UP", "POINTER_UP")), npnt - 1, npnt).astype(float)   # pointers on the screen after it
    after[act == "CANCEL"] = 0

    def hold(vals, kk):
        s = np.full(n, np.nan)
        s[kk] = vals
        idx = np.where(~np.isnan(s), np.arange(n), 0)
        np.maximum.accumulate(idx, out=idx)
        s = s[idx]
        return np.nan_to_num(s, nan=0.0)

    g["pointers"] = hold(after, k)
    prim = pid == (pid[np.isin(act, ("DOWN",))][0] if np.any(act == "DOWN") else pid[0])
    prim &= ~np.isin(act, ("UP", "POINTER_UP", "MARK"))
    for key in ("major", "pressure"):
        v = ev[key][o]
        ok = prim & ~np.isnan(v)
        g[key] = hold(v[ok], k[ok]) if ok.any() else np.zeros(n)
    x, y = ev["x"][o], ev["y"][o]
    ok = prim & ~np.isnan(x) & ~np.isnan(y)
    j = np.zeros(n)
    if ok.sum() > 1:
        step = np.hypot(np.diff(x[ok]), np.diff(y[ok]))
        step[np.diff(t[ok]) > 0.1] = 0.0                                    # not across a lift
        np.add.at(j, k[ok][1:], step)
    g["jitter"] = j
    return t0, g


def symbol_values(s, k0, ms_per_sym, nsym):
    """sum of series s over each symbol starting at grid index k0 (ms_per_sym may be fractional)"""
    c = np.concatenate([[0.0], np.cumsum(s)])
    e = np.clip(np.round(k0 + np.arange(nsym + 1) * ms_per_sym).astype(int), 0, len(s))
    return c[e[1:]] - c[e[:-1]]


def find_start(g, states, Ts):
    """slide the known on / off sequence over every feature (1 ms steps) -> (feature, grid index, r) of the best match"""
    from scipy.signal import fftconvolve
    L = int(round(Ts * 1000))
    tmpl = np.repeat(2.0 * states - 1.0, L)
    best = (None, 0, 0.0)
    for key, s in g.items():
        if len(s) < len(tmpl) or s.std() == 0:
            continue
        c = fftconvolve(s - s.mean(), tmpl[::-1], mode="valid")
        k = int(np.argmax(np.abs(c)))
        v = symbol_values(s, k, Ts * 1000, len(states))
        r = float(np.corrcoef(v, states)[0, 1]) if v.std() > 0 else 0.0
        if abs(r) > abs(best[2]):
            best = (key, k, r)
    return best


# ================================================================ the frames (the BER tools' own)
def plan(a):
    import msp_trx_ber as M                     # (patches ask_trx_ber for this board; nothing is sent from here)
    A, B = M.A, M.B
    ns = types.SimpleNamespace(bitrates=a.bitrates, schemes=["ook"], send=a.send, rounds=a.rounds, seed=a.seed)
    A.frame_mode(B.send_list(ns))
    runs = A.plan_all(ns)
    return A, B, runs


def decode_frames(A, seq, hard_state):
    """hard decisions (state per symbol) of one recording -> (pre-FEC errors, code bits, info errors, info bits,
    packets wrong, packets, crc ok)"""
    T = A.T
    keys = seq["keys"]
    tot = dict(pre=0, code=0, info=0, bits=0, pkt_err=0, pkt=0, crc_ok=0)
    for i in range(len(seq["enc"])):
        key = keys[seq["enc"][i]]
        s0, L = int(seq["start"][i]), int(seq["length"][i])
        nsync, pair, mapping, _ = T.frame_layout(key)
        if pair or mapping != "bpsk":
            continue
        st = hard_state[s0 + nsync:s0 + L]
        dd = np.where(st > 0, -4.0, 4.0)                                    # code bit = body state; positive = 0
        pre, n_code, out = T.decode_frame(key, dd, seq["u"][i])
        r = out[key]
        tot["pre"] += int(pre); tot["code"] += int(n_code); tot["info"] += int(r["info_err"])
        tot["bits"] += len(seq["u"][i]); tot["pkt"] += 1; tot["pkt_err"] += int(r["info_err"] > 0)
        tot["crc_ok"] += int(r["crc_ok"])
    return tot


def two_means(v):
    lo, hi = float(np.min(v)), float(np.max(v))
    if hi == lo:
        return lo
    for _ in range(50):
        thr = 0.5 * (lo + hi)
        a, b = v[v <= thr], v[v > thr]
        nlo, nhi = (a.mean() if len(a) else lo), (b.mean() if len(b) else hi)
        if nlo == lo and nhi == hi:
            break
        lo, hi = nlo, nhi
    return 0.5 * (lo + hi)


def analyse_events(ev, info, a, quiet=False):
    A, B, runs = plan(a)
    t0, g = grid(ev)
    dur = len(g["samples"]) / 1000
    act = ev["action"]
    uniq = np.r_[True, (np.diff(ev["t"]) != 0) | (act[1:] != act[:-1])]
    counts = {k: int(np.sum((act == k) & uniq)) for k in ("DOWN", "UP", "POINTER_DOWN", "POINTER_UP", "MOVE", "CANCEL")}
    res = dict(source=info.get("source"), duration_s=dur, counts=counts, sample_rate_hz=float(g["samples"].sum() / dur),
               max_pointers=int(ev["npointers"].max()), recordings=[])
    say = (lambda *x: None) if quiet else print
    say(f"{dur:.1f} s of events ({info.get('source')}): " + ", ".join(f"{k} {v}" for k, v in counts.items())
        + f"; {res['sample_rate_hz']:.0f} samples/s, up to {res['max_pointers']} pointers at once")
    for r in runs:
        seq, Ts = r["seq"], B.sym_us(r["rate"]) / 1e6
        states = np.asarray(seq["phase"], float)
        n = len(states)
        if n * Ts > dur:
            say(f"  {r['bit_rate']:g} bit/s chunk {r['chunk']}: {n * Ts:.0f} s of symbols do not fit this recording - skipped")
            continue
        key, k0, rr = find_start(g, states, Ts)
        rec = dict(bit_rate=r["bit_rate"], chunk=r["chunk"], symbols=n, start_s=float(t0 + k0 / 1000), best_feature=key,
                   best_r=rr, features={})
        say(f"\n{r['bit_rate']:g} bit/s OOK, chunk {r['chunk']}: {n} symbols of {Ts * 1e3:g} ms. Best match of the sent on / off "
            f"sequence: feature '{key}', r = {rr:+.2f}, start {k0 / 1000:.3f} s into the log"
            + ("   ** no match: the keying does not show in the events (or other arguments than the tx) **" if abs(rr) < 0.2 else ""))
        say(f"  {'feature':12s} {'r':>6s} {'on symbols':>11s} {'off symbols':>12s} {'symbol err':>12s} {'before FEC':>12s} "
            f"{'after FEC':>11s} {'PER':>9s} {'CRC ok':>7s}")
        for f in FEATURES:
            v = symbol_values(g[f], k0, Ts * 1000, n)
            if f in ("pointers", "major", "pressure"):
                v = v / (Ts * 1000)
            c = float(np.corrcoef(v, states)[0, 1]) if v.std() > 0 else 0.0
            hard = (v > two_means(v)).astype(int)
            if c < 0:
                hard = 1 - hard
            ser = int(np.sum(hard != states))
            d = decode_frames(A, seq, hard)
            rec["features"][f] = dict(r=c, on_mean=float(v[states == 1].mean()), off_mean=float(v[states == 0].mean()),
                                      symbol_errors=ser, **d)
            say(f"  {f:12s} {c:+6.2f} {v[states == 1].mean():11.3f} {v[states == 0].mean():12.3f} {ser:6d}/{n:<5d} "
                f"{d['pre']:6d}/{d['code']:<5d} {d['info']:5d}/{d['bits']:<5d} {d['pkt_err']:4d}/{d['pkt']:<4d} {d['crc_ok']:4d}/{d['pkt']}")
        res["recordings"].append(rec)
    return res


# ================================================================ commands
def run_dir(label):
    d = os.path.join(OUT, f"{label}_{datetime.datetime.now():%Y%m%d_%H%M%S}")
    os.makedirs(d, exist_ok=True)
    return d


def adb(a, *args, **kw):
    return subprocess.run(["adb"] + (["-s", a.serial] if a.serial else []) + list(args), **kw)


def record(a):
    """getevent over adb for --seconds (root-free; reads the kernel's touch reports, changes nothing on the phone)"""
    d = run_dir(a.label)
    print(f"recording 'getevent -lt' for {a.seconds:g} s - {a.label}. Finger on the screen; start the transmitter now.", flush=True)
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
    json.dump(dict(kind="getevent", label=a.label, seconds=time.time() - t0, host_t0=t0,
                   created=datetime.datetime.now().isoformat(timespec="seconds")), open(os.path.join(d, "meta.json"), "w"), indent=1)
    print(f"saved {os.path.relpath(d, HERE)} - analyse it with the tx command's --bitrates / --rounds")


def pull(a):
    """the app's newest log -> a run folder"""
    r = adb(a, "shell", "ls", "-t", f"/sdcard/Android/data/{PKG}/files/", capture_output=True, text=True)
    names = [x for x in r.stdout.split() if x.startswith("touchlog_")]
    if not names:
        raise SystemExit("no touchlog_*.csv on the phone (" + (r.stderr.strip() or "folder empty") + ")")
    d = run_dir(a.label)
    adb(a, "pull", f"/sdcard/Android/data/{PKG}/files/{names[0]}", os.path.join(d, names[0]), check=True)
    json.dump(dict(kind="app", label=a.label, file=names[0], created=datetime.datetime.now().isoformat(timespec="seconds")),
              open(os.path.join(d, "meta.json"), "w"), indent=1)
    print(f"saved {os.path.relpath(d, HERE)}")


def analyse(a):
    dirs = sorted({d for p in a.what for d in glob.glob(p) if os.path.isdir(d)})
    if not dirs:
        raise SystemExit("no run folder")
    for d in dirs:
        print(f"== {os.path.basename(d)}")
        ev, info = load_events(d)
        res = analyse_events(ev, info, a)
        json.dump(dict(res, args=dict(bitrates=a.bitrates, rounds=a.rounds, seed=a.seed, send=a.send)),
                  open(os.path.join(d, "result.json"), "w"), indent=1)


def synth_events(states, Ts, rng, effect, rate=120.0, lead=7.3):
    """a made-up phone: one finger resting (a report every 1 / rate s with a little jitter in position and size).
    effect: None (the carrier does nothing) | 'lift' (while the carrier is on each report drops the touch with
    probability 0.5: UP, then DOWN again at the next report) | 'size' (touch size grows by 20 % while on)"""
    n = len(states)
    T = np.arange(0.0, lead + n * Ts + 3.0, 1 / rate)
    rows, down, pid = [], False, 0
    for t in T:
        k = int((t - lead) / Ts)
        on = 0 <= k < n and states[k] == 1 and t >= lead
        x, y = 500 + rng.normal(0, 0.4), 900 + rng.normal(0, 0.4)
        maj = 9.0 * (1.2 if (on and effect == "size") else 1.0) + rng.normal(0, 0.3)
        if on and effect == "lift" and rng.random() < 0.5:
            if down:
                rows.append((t, "UP", pid, 1, pid, x, y, 0.5, 0.02, maj)); down = False
            continue
        if not down:
            pid += 1
            rows.append((t, "DOWN", pid, 1, pid, x, y, 0.5, 0.02, maj)); down = True
        else:
            rows.append((t, "MOVE", -1, 1, pid, x, y, 0.5, 0.02, maj))
    a = np.array(rows, dtype=object)
    return dict(t=a[:, 0].astype(float) + 4321.0, action=a[:, 1].astype(str), action_id=a[:, 2].astype(int),
                npointers=a[:, 3].astype(int), id=a[:, 4].astype(int), x=a[:, 5].astype(float), y=a[:, 6].astype(float),
                pressure=a[:, 7].astype(float), size=a[:, 8].astype(float), major=a[:, 9].astype(float))


def synth(a):
    A, B, runs = plan(a)
    rng = np.random.default_rng(20261129)
    r = runs[0]
    Ts = B.sym_us(r["rate"]) / 1e6
    ok = True
    for effect, want in ((None, "no match"), ("lift", "decodes"), ("size", "decodes")):
        print(f"\n===== made-up phone, carrier effect: {effect or 'none (control)'}")
        ev = synth_events(np.asarray(r["seq"]["phase"]), Ts, rng, effect)
        res = analyse_events(ev, dict(source="synthetic"), types.SimpleNamespace(**dict(vars(a), bitrates=f"{r['bit_rate']:g}")))
        rec = res["recordings"][0]
        best = min(rec["features"].values(), key=lambda q: q["pkt_err"])
        good = (abs(rec["best_r"]) < 0.2 and best["pkt_err"] > 0.5 * best["pkt"]) if effect is None else best["pkt_err"] == 0
        print(f"  -> expected '{want}': {'ok' if good else 'NOT AS EXPECTED'}")
        ok &= good
    # the getevent parser on a made-up protocol-B log of the 'lift' case
    ev = synth_events(np.asarray(r["seq"]["phase"]), Ts, rng, "lift")
    lines, down = [], False
    for t, act, pid, x, y, maj in zip(ev["t"], ev["action"], ev["id"], ev["x"], ev["y"], ev["major"]):
        h = f"[{t:14.6f}] /dev/input/event4: "
        if act == "DOWN":
            lines += [h + f"EV_ABS       ABS_MT_TRACKING_ID   {pid:08x}"]
        if act == "UP":
            lines += [h + "EV_ABS       ABS_MT_TRACKING_ID   ffffffff"]
        else:
            lines += [h + f"EV_ABS       ABS_MT_POSITION_X    {int(x):08x}", h + f"EV_ABS       ABS_MT_POSITION_Y    {int(y):08x}",
                      h + f"EV_ABS       ABS_MT_TOUCH_MAJOR   {int(round(maj)):08x}"]
        lines += [h + "EV_SYN       SYN_REPORT           00000000"]
    ev2, _ = parse_getevent("\n".join(lines))
    same = (np.sum(ev2["action"] == "DOWN") == np.sum(ev["action"] == "DOWN")
            and np.sum(ev2["action"] == "UP") == np.sum(ev["action"] == "UP") and np.allclose(ev2["t"][:5], ev["t"][:5]))
    print(f"\ngetevent parser on a made-up protocol-B log: {'ok' if same else 'NOT AS EXPECTED'} "
          f"({int(np.sum(ev2['action'] == 'DOWN'))} downs, {int(np.sum(ev2['action'] == 'UP'))} ups)")
    print("\n" + ("ALL AS EXPECTED" if ok and same else "SOMETHING IS OFF - see above"))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=("record", "pull", "analyse", "synth"))
    ap.add_argument("what", nargs="*", help="analyse: run folders (globs ok)")
    ap.add_argument("--label", default="test")
    ap.add_argument("--seconds", type=float, default=240.0, help="record: how long")
    ap.add_argument("--serial", help="adb serial, if more than one device is connected")
    ap.add_argument("--bitrates", default="5", help="as the tx command (OOK: baud = bit rate)")
    ap.add_argument("--rounds", type=int, default=10, help="as the tx command")
    ap.add_argument("--seed", type=int, default=1027, help="as the tx command")
    ap.add_argument("--send", default="i2o_np", help="as the tx command (frame type)")
    a = ap.parse_args()
    dict(record=record, pull=pull, analyse=analyse, synth=synth)[a.cmd](a)


if __name__ == "__main__":
    main()
