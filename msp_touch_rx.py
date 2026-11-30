#!/usr/bin/env python3
"""
Can the MSP430 board hear the tablet's touch drive signal (maXTouch: about 70.6 kHz)? RECEIVE ONLY (2026-11-29).

For the touch-triggered link ("o2i") on the MSP430 board. With the Teensy this exists (touch_detector.py: 1 MS/s
A0 stream, detector frozen 87fc749001d6). The MSP430 cannot stream raw samples (115200 baud), so:

  stage 1  firmware as it is on the board (MspTRX msp1 rev 2) - is the signal there at all?
     python msp_touch_rx.py bias                           the receive pin's DC level with everything off (wiring check)
     python msp_touch_rx.py raw --label notouch            ~20 s of 512-sample captures with exact sample times
     python msp_touch_rx.py raw --label touch              ... finger on the screen the whole time
     python msp_touch_rx.py raw --label evk_unplugged      ... control: tablet unplugged
     python msp_touch_rx.py show data_touchdrive/msptd_*   the runs side by side
  stage 2  firmware rev 3 (firmware/MspTRX, 'td' commands) - the band energy every 10 ms, computed on the chip
     python msp_touch_rx.py listen --label touch --seconds 40      touch / release as you like; lists the chip's events
     python msp_touch_rx.py listen ... [--m 5] [--thr 16,8] [--deb 2,20] [--hold 100] [--f0 70600]
  no hardware
     python msp_touch_rx.py model                          the chip's detector, integer for integer, on the Teensy
                                                           1 MS/s touch recordings of 2026-11-18 (data_touchdrive/td_*)

Nothing here can transmit. Every line written to the board is checked against SAFE below: ? | ~id | off | ka | sstat |
dry 0|1 | cap <n> | td ... | and 'cw 1000' ONLY after the board has confirmed 'dry 1' (rehearsal mode: P1.3 stays
released and no level switch closes - the command then only starts the timer whose count stamps each sample).

How stage 1 gets a spectrum out of 'cap': the firmware stores the carrier timer's count with every sample. In dry
mode 'cw 1000' runs that timer with a 1 ms period and drives nothing, so the counts are the sample times (62.5 ns
steps, unwrapped). The samples are unevenly spaced (about 80 kS/s), which a least-squares sine fit does not mind:
per 1 ms window the amplitude at each frequency of 55-85 kHz; the drive signal comes in ~1 ms bursts every ~9 ms, so
per capture the strongest window counts.

How the chip does it (stage 2; MspTRX.ino header, mirrored below in block_energy / Detector): ADC paced at
fs = 4 f0 / m (m = 3: 94 kHz) so the drive folds to fs / 4; I += x0 - x2, Q += x1 - x3 over 24 samples (0.25 ms) =
one piece; block energy = sum of I^2 + Q^2 over 39 pieces (9.9 ms). Level = median of 3 blocks; baseline = mean of
the first 128 blocks, then tracked while not touched; TOUCH above x4 (6 dB) for 2 blocks, RELEASE below x2 (3 dB) for
20 blocks, HOLD after 100 blocks (1 s) of touch. The chip only REPORTS events in this firmware revision.
What the model run on the Teensy recordings says about these rules is printed by 'model' - those recordings are a
Teensy front end at 1 MS/s resampled, not the MSP430's ADC: noise and levels on the real board are not known yet.

Output: data_touchdrive/msptd_<label>_<time>/ (meta.json, raw.npz or blocks.npz, result.json).
"""
from __future__ import annotations

import argparse
import datetime
import glob
import json
import os
import re
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import msp_tx as MTX                            # noqa: E402

OUT = os.path.join(HERE, "data_touchdrive")
SAFE = re.compile(r"^(\?|~id|off|ka|sstat|dry [01]|cap \d+|td|td (on( \d+)?|off|m [357]|piece \d+ \d+|thr \d+ \d+|"
                  r"deb \d+ \d+|hold \d+|rep [01]))$")
F0 = 70600
MV = 3300 / 4096


# ================================================================ the chip's arithmetic (mirror of MspTRX.ino rev 3)
def sample_period(smclk, f0=F0, m=3):
    """ticks per sample, as td_start: (m smclk + 2 f0) / (4 f0), integers"""
    return (m * int(round(smclk)) + 2 * int(f0)) // (4 * int(f0))


def block_energy(x, quads=6, pieces=39):
    """x: ADC samples (n,) -> energy per block (uint32 saturating), td_block: per piece I = sum(x0 - x2),
    Q = sum(x1 - x3) over `quads` groups of 4, block = sum over `pieces` of I^2 + Q^2"""
    per = 4 * quads * pieces
    nb = len(x) // per
    g = np.asarray(x[:nb * per], np.int64).reshape(nb, pieces, quads, 4)
    i = (g[..., 0] - g[..., 2]).sum(-1)
    q = (g[..., 1] - g[..., 3]).sum(-1)
    return np.minimum((i * i + q * q).sum(-1), 0xFFFFFFFF)


class Detector:
    """td_detect, line by line. feed(e) -> the events of this block: [] or some of 'touch' / 'hold' / 'release'"""
    INIT = 128

    def __init__(self, onq=16, offq=8, onb=2, offb=20, holdb=100):
        self.onq, self.offq, self.onb, self.offb, self.holdb = onq, offq, onb, offb, holdb
        self.w, self.state, self.cnt, self.held, self.base, self.acc, self.k = [], 0, 0, 0, 0, 0, 0

    def feed(self, e):
        e, ev = int(e), []
        self.w = (self.w + [e])[-3:]
        lvl = sorted(self.w)[1] if len(self.w) == 3 else e
        if self.state == 0:
            self.acc += lvl
            if self.k + 1 >= self.INIT:
                self.base, self.state = max(self.acc >> 7, 1), 1
        elif self.state == 1:
            if 4 * lvl > self.onq * self.base:
                self.cnt += 1
                if self.cnt >= self.onb:
                    self.state, self.cnt, self.held = 2, 0, 0
                    ev.append("touch")
            else:
                self.cnt = 0
                if 4 * lvl < self.offq * self.base:
                    st = max(self.base >> 6, 1)
                    self.base = self.base + st if lvl > self.base else (self.base - st if self.base > st else 1)
        else:
            self.held = min(self.held + 1, 0xFFFF)
            if self.held == self.holdb:
                ev.append("hold")
            if 4 * lvl < self.offq * self.base:
                self.cnt += 1
                if self.cnt >= self.offb:
                    self.state, self.cnt = 1, 0
                    ev.append("release")
            else:
                self.cnt = 0
        self.k += 1
        return ev


def detect(E, **kw):
    """-> [(block, event)], states (n,), baselines (n,)"""
    d = Detector(**kw)
    ev, st, base = [], np.zeros(len(E), int), np.zeros(len(E))
    for k, e in enumerate(E):
        ev += [(k, n) for n in d.feed(e)]
        st[k], base[k] = d.state, d.base
    return ev, st, base


def db(e):
    return 10 * np.log10(np.maximum(np.asarray(e, float), 1.0))


# ================================================================ the board, receive only
class RxOnly(MTX.MspTX):
    """MspTX that can only say what SAFE allows; 'cw 1000' only in confirmed dry mode"""
    dry_ok = False

    def send(self, line):
        line = line.strip()
        if line == "cw 1000":
            if not self.dry_ok:
                raise RuntimeError("refusing 'cw': the board has not confirmed dry mode")
        elif not SAFE.match(line):
            raise RuntimeError(f"refusing to send {line!r}: not a receive-only command")
        super().send(line)

    def close(self):                            # leave the board as the BER tools expect it: listener off, dry 0
        for cmd, want in (("td off", r"^# td"), ("off", r"^# off"), ("dry 0", r"^# dry 0")):
            try:
                self.ask(cmd, want, timeout=1.0)
            except Exception as e:              # noqa: BLE001  (rev 2 has no 'td': no answer is fine)
                if cmd != "td off":
                    print(f"  ! no answer to {cmd!r} ({e})")
        self.dry_ok = False
        try:
            self.dev.close()
        except Exception:                       # noqa: BLE001
            pass


def open_board(a):
    tx = RxOnly(a.port)
    print(tx.line)
    if "MspTRX" not in (tx.line or ""):
        tx.close()
        raise SystemExit("not an MspTRX board")
    print(tx.ask("off", r"^# off"))
    st = tx.ask("sstat", r"^# sweep state=")
    rev = int((re.search(r"rev=(\d+)", st) or [0, 0])[1])
    smclk = float(re.search(r"smclk=(\d+)", st)[1])
    return tx, rev, smclk, st


def run_dir(label):
    d = os.path.join(OUT, f"msptd_{label}_{datetime.datetime.now():%Y%m%d_%H%M%S}")
    os.makedirs(d, exist_ok=True)
    return d


# ---------------------------------------------------------------- bias
def bias(a):
    tx, rev, smclk, st = open_board(a)
    try:
        vals = np.concatenate([tx.cap(512)[1] for _ in range(4)])
    finally:
        tx.close()
    mean, sd = float(vals.mean()), float(vals.std())
    lo, hi = np.percentile(vals, [1, 99])
    print(f"\nreceive pin A12 with everything off ({len(vals)} samples): mean {mean:.0f} counts = {mean * MV / 1e3:.2f} V, "
          f"noise {sd:.1f} counts rms ({sd * MV:.1f} mV), 1-99 % {lo:.0f}..{hi:.0f}")
    if mean < 600:
        print("  ** near 0 V: the 1 MOhm from the receive node to 3.3 V is not connected (2026-11-28: 238 counts) **")
    elif mean > 3500:
        print("  ** near 3.3 V: the 1 MOhm from the receive node to GND is not connected **")
    elif hi > 4000 or lo < 95:
        print("  ** the signal reaches a rail: it is clipped **")
    else:
        print(f"  bias present (mid-rail is 2048; 2026-11-27 with the divider in place: 2159). Room to the rails: "
              f"{min(lo, 4095 - hi) * MV / 1e3:.2f} V")


# ---------------------------------------------------------------- stage 1: raw captures with sample times
def raw(a):
    tx, rev, smclk, st = open_board(a)
    d, caps = run_dir(a.label), []
    try:
        r = tx.ask("dry 1", r"^# dry")
        if r.strip() != "# dry 1":
            raise SystemExit(f"the board did not confirm dry mode ({r}) - nothing started")
        tx.dry_ok = True
        r = tx.ask("cw 1000", r"^# cw")
        n = int(re.search(r"n=(\d+)", r)[1])
        print(f"{r}\n  (dry mode: P1.3 released, every level switch open - the timer only stamps the samples; period "
              f"{n} ticks = {1e3 * n / smclk:.3f} ms)")
        print(f"capturing for {a.seconds:g} s - {a.label}", flush=True)
        t0 = time.time()
        while time.time() - t0 < a.seconds:
            ph, v, per = tx.cap(512)
            if per != n or len(v) < 256:
                continue
            caps.append((time.time() - t0, ph, v))
            if len(caps) % 10 == 0:
                print(f"  {time.time() - t0:5.1f} s  {len(caps)} captures", flush=True)
    except KeyboardInterrupt:
        print("stopped (Ctrl+C)")
    finally:
        tx.close()
    if not caps:
        raise SystemExit("no capture")
    L = min(len(c[1]) for c in caps)
    np.savez_compressed(os.path.join(d, "raw.npz"), t=np.array([c[0] for c in caps]),
                        ph=np.array([c[1][:L] for c in caps]), v=np.array([c[2][:L] for c in caps]), period=n,
                        smclk=smclk)
    meta = dict(kind="raw", label=a.label, firmware=tx.line, sstat=st, smclk=smclk, period=n, captures=len(caps),
                seconds=a.seconds, f0=a.f0, created=datetime.datetime.now().isoformat(timespec="seconds"))
    json.dump(meta, open(os.path.join(d, "meta.json"), "w"), indent=1)
    res = raw_analyse(d)
    print_raw(res)
    print(f"saved {os.path.relpath(d, HERE)}")


def cap_times(ph, period, smclk):
    """sample times [s] from the timer counts (unwrapped; consecutive samples are far less than one period apart)"""
    dph = np.mod(np.diff(ph), period)
    return np.concatenate([[0.0], np.cumsum(dph)]) / smclk


def line_amp(t, v, freqs, win=1e-3, hop=0.5e-3):
    """-> amplitude [counts] (n_windows, n_freqs): least-squares sine at each frequency in each window"""
    out = []
    s = 0.0
    while s + win <= t[-1] + 1e-9:
        m = (t >= s) & (t < s + win)
        if m.sum() >= 24:
            tt, vv = t[m], v[m] - v[m].mean()
            row = []
            for f in freqs:
                A = np.c_[np.cos(2 * np.pi * f * tt), np.sin(2 * np.pi * f * tt), np.ones(m.sum())]
                c, *_ = np.linalg.lstsq(A, vv, rcond=None)
                row.append(np.hypot(c[0], c[1]))
            out.append(row)
        s += hop
    return np.array(out)


def raw_analyse(d):
    z = np.load(os.path.join(d, "raw.npz"))
    meta = json.load(open(os.path.join(d, "meta.json")))
    smclk, period, f0 = float(z["smclk"]), int(z["period"]), float(meta.get("f0", F0))
    freqs = np.arange(55e3, 85.01e3, 500.0)
    peak, med, dts, sd = [], [], [], []
    for ph, v in zip(z["ph"], z["v"]):
        t = cap_times(ph, period, smclk)
        A = line_amp(t, v, freqs)
        if not len(A):
            continue
        peak.append(A.max(0)); med.append(np.median(A, 0))
        dts.append(np.diff(t)); sd.append(v.std())
    peak, med = np.array(peak), np.array(med)
    S = np.median(peak, 0)                          # per frequency: the strongest 1 ms window, median over captures
    near = np.abs(freqs - f0) <= 1500
    off = ((freqs >= 57e3) & (freqs <= 65e3)) | ((freqs >= 76e3) & (freqs <= 84e3))
    k = int(np.argmax(np.where(near, S, 0)))
    if not dts:
        raise SystemExit("no capture with usable sample times (was the timer running? 'cw 1000' in dry mode)")
    dt = np.concatenate(dts)
    res = dict(run=os.path.basename(os.path.normpath(d)), label=meta["label"], captures=int(len(peak)),
               sample_us=[float(x) for x in np.percentile(dt, [5, 50, 95]) * 1e6], rate_ksps=float(1e-3 / dt.mean()),
               noise_counts=float(np.median(sd)), dc_counts=float(np.mean(z["v"])),
               line_hz=float(freqs[k]), line_counts=float(S[k]), offband_counts=float(np.median(S[off])),
               line_over_offband_db=float(20 * np.log10(S[k] / max(np.median(S[off]), 1e-9))),
               line_quiet_window_counts=float(np.median(med, 0)[k]),
               spectrum=dict(hz=[float(f) for f in freqs], counts=[float(x) for x in S]))
    json.dump(res, open(os.path.join(d, "result.json"), "w"), indent=1)
    return res


def print_raw(r):
    print(f"\n{r['label']}: {r['captures']} captures, {r['rate_ksps']:.0f} kS/s (sample spacing {r['sample_us'][0]:.1f}-"
          f"{r['sample_us'][2]:.1f} us), DC {r['dc_counts']:.0f} counts, noise {r['noise_counts']:.1f} counts rms")
    print(f"  strongest line within 1.5 kHz of the drive frequency: {r['line_hz'] / 1e3:.1f} kHz, {r['line_counts']:.1f} counts "
          f"({r['line_counts'] * MV:.1f} mV) in the strongest 1 ms window; neighbouring bands (57-65, 76-84 kHz) "
          f"{r['offband_counts']:.1f} counts -> {r['line_over_offband_db']:+.1f} dB")
    s = r["spectrum"]
    top = max(s["counts"])
    for f, c in zip(s["hz"][::2], s["counts"][::2]):
        print(f"   {f / 1e3:5.1f} kHz {c:7.1f} " + "#" * int(round(40 * c / top)))


# ---------------------------------------------------------------- stage 2: the chip's block energies
def listen(a):
    tx, rev, smclk, st = open_board(a)
    if rev < 3:
        tx.close()
        raise SystemExit(f"this needs firmware rev 3 (the board runs rev {rev}): flash firmware/MspTRX/build/MspTRX_rev3.hex "
                         "- until then use 'raw'")
    d = run_dir(a.label)
    E, S, T, events, status = [], [], [], [], {}
    lost = 0
    try:
        for cmd in ([f"td m {a.m}"] + ([f"td thr {a.thr.replace(',', ' ')}"] if a.thr else [])
                    + ([f"td deb {a.deb.replace(',', ' ')}"] if a.deb else []) + ([f"td hold {a.hold}"] if a.hold else [])
                    + ["td rep 1"]):
            tx.ask(cmd, r"^# td")
        tx.dev.reset_input_buffer()
        tx.send(f"td on {int(a.f0)}")           # from here every byte is parsed: the block lines start at once
        t0, buf, last = time.time(), b"", None
        while time.time() - t0 < a.seconds:
            buf += tx.dev.read(4096)
            if not status and time.time() - t0 > 2.0:
                raise SystemExit("no answer to 'td on'")
            while b"\n" in buf:
                ln, buf = buf.split(b"\n", 1)
                s = ln.decode(errors="replace").strip()
                if not status:
                    if s.startswith("# td: refused"):
                        raise SystemExit(s)
                    if s.startswith("# td on=1"):
                        status = dict(re.findall(r"(\w+)=(\S+)", s))
                        print(s)
                        print(f"listening for {a.seconds:g} s - {a.label} (touch / release as you like; the first "
                              f"{Detector.INIT * int(status['block_us']) / 1e6:.1f} s set the baseline: no touch then)",
                              flush=True)
                    continue
                m = re.fullmatch(r"e([0-9a-f]{2})([0-9a-f]{8})([012])", s)
                if m:
                    c = int(m[1], 16)
                    lost += (c - (0 if last is None else last + 1)) & 255
                    last = c
                    E.append(int(m[2], 16)); S.append(int(m[3])); T.append(time.time() - t0)
                elif s.startswith("# td "):
                    m = re.match(r"# td (touch|hold|release) b=([0-9a-f]+) e=([0-9a-f]+) base=([0-9a-f]+)", s)
                    if m:
                        events.append(dict(event=m[1], block=int(m[2], 16), level=int(m[3], 16), base=int(m[4], 16),
                                           t=time.time() - t0))
                        print(f"  {time.time() - t0:6.2f} s  {m[1].upper():7s} level {db(int(m[3], 16)):.1f} dB, "
                              f"baseline {db(int(m[4], 16)):.1f} dB", flush=True)
        end = tx.ask("td off", r"^# td on=")
        status.update(re.findall(r"(\w+)=(\S+)", end))
        print(end)
    except KeyboardInterrupt:
        print("stopped (Ctrl+C)")
    finally:
        tx.close()
    if not E:
        raise SystemExit("no block line received")
    E = np.array(E, np.uint64)
    np.savez_compressed(os.path.join(d, "blocks.npz"), e=E, state=np.array(S), t=np.array(T))
    host = detect(E, **det_kw(status))[0]
    chip = [(e["block"], e["event"]) for e in events]
    res = dict(run=os.path.basename(d), label=a.label, blocks=int(len(E)), lost_lines=int(lost), status=status,
               block_ms=float(1e3 * (T[-1] - T[0]) / max(len(T) - 1, 1)), level_db=[float(x) for x in np.percentile(db(E), [5, 50, 95])],
               events=events, host_model_events=[[int(k), n] for k, n in host],
               chip_equals_model=(chip == host) if not lost else None)
    json.dump(dict(kind="listen", label=a.label, firmware=tx.line, sstat=st, smclk=smclk, status=status, seconds=a.seconds,
                   created=datetime.datetime.now().isoformat(timespec="seconds")), open(os.path.join(d, "meta.json"), "w"), indent=1)
    json.dump(res, open(os.path.join(d, "result.json"), "w"), indent=1)
    print_listen(res)
    print(f"saved {os.path.relpath(d, HERE)}")


def det_kw(status):
    onq, offq = (int(x) for x in status.get("thr", "16/8").split("/"))
    onb, offb = (int(x) for x in status.get("deb", "2/20").split("/"))
    return dict(onq=onq, offq=offq, onb=onb, offb=offb, holdb=int(status.get("hold", 100)))


def print_listen(r):
    s = r["status"]
    print(f"\n{r['label']}: {r['blocks']} blocks, one every {r['block_ms']:.2f} ms (chip: {int(s.get('block_us', 0)) / 1e3:.2f} ms "
          f"of samples at {int(s.get('fs', 0)) / 1e3:.1f} kS/s), level 5 / 50 / 95 %: "
          + " / ".join(f"{x:.1f}" for x in r["level_db"]) + " dB")
    n = {k: sum(e["event"] == k for e in r["events"]) for k in ("touch", "hold", "release")}
    print(f"  chip events: {n['touch']} touch, {n['hold']} hold (long press), {n['release']} release")
    late = int(s.get("late", 0))
    print(f"  late samples {late} of {r['blocks'] * int(s.get('quads', 6)) * 4 * int(s.get('pieces', 39))}"
          + ("  ** the sampling loop does not keep up: use --m 5 **" if late > r["blocks"] else "")
          + f", saturated blocks {s.get('sat')}, dropped output bytes {s.get('drop')}, ADC time-outs {s.get('adc_to')}, "
          f"block lines lost on the link {r['lost_lines']}")
    if r["chip_equals_model"] is False:
        print("  ** the chip's events differ from this tool's model of the same energies - tell Claude **")
    elif r["chip_equals_model"]:
        print("  the chip's events equal this tool's model run on the same energies")


# ---------------------------------------------------------------- show
def show(a):
    dirs = sorted({d for p in a.what for d in glob.glob(p) if os.path.exists(os.path.join(d, "result.json"))})
    if not dirs:
        raise SystemExit("no run folders with a result")
    rs = [json.load(open(os.path.join(d, "result.json"))) for d in dirs]
    raws = [r for r in rs if "line_counts" in r]
    if raws:
        print(f"{'stage 1 (raw)':28s} {'caps':>4s} {'noise':>7s} {'line':>9s} {'at':>8s} {'neighbours':>10s} {'line/neigh.':>11s}")
        for r in raws:
            print(f"{r['label'][:28]:28s} {r['captures']:4d} {r['noise_counts']:6.1f}c {r['line_counts']:8.1f}c "
                  f"{r['line_hz'] / 1e3:6.1f}k {r['offband_counts']:9.1f}c {r['line_over_offband_db']:+10.1f} dB")
        print("  c = ADC counts (0.81 mV). A drive signal shows as a line near 70.6 kHz that is there with the tablet "
              "on and grows with a touch; 'evk_unplugged' is the floor.")
    for r in [r for r in rs if "blocks" in r]:
        print_listen(r)


# ---------------------------------------------------------------- model on the Teensy recordings (no hardware)
def resample(raw, smclk, f0=F0, m=3, fs_in=1e6, seconds=None):
    """the samples the chip would take: every p SMCLK ticks, nearest sample of the 1 MS/s recording"""
    p = sample_period(smclk, f0, m)
    n = int((len(raw) if seconds is None else min(len(raw), seconds * fs_in)) / fs_in * smclk / p) - 2
    idx = np.round(np.arange(n) * (p / smclk * fs_in)).astype(np.int64)
    return np.asarray(raw[idx], np.int16), p


def model(a):
    import touch_detector as TD
    from pathlib import Path
    smclk = 16033700.0
    names = [os.path.basename(os.path.normpath(p)) for p in a.what] or list(TD.RUNS)
    kw = dict(onq=16, offq=8, onb=2, offb=20, holdb=100)
    if a.thr:
        kw["onq"], kw["offq"] = (int(x) for x in a.thr.split(","))
    if a.deb:
        kw["onb"], kw["offb"] = (int(x) for x in a.deb.split(","))
    if a.hold:
        kw["holdb"] = a.hold
    print(f"chip model: m = {a.m}, sample period {sample_period(smclk, a.f0, a.m)} ticks, rules {kw}")
    print(f"{'recording (Teensy A0, 1 MS/s)':46s} {'Teensy detector':>24s} | {'chip model':>30s} | long presses found")
    tot = [0, 0, 0]
    for nme in names:
        d = Path(OUT) / nme
        rawx = np.load(d / "rx.npy", mmap_mode="r")
        x, p = resample(rawx, smclk, a.f0, a.m)
        E = block_energy(x)
        bs = 4 * 6 * 39 * p / smclk
        ev, st, base = detect(E, **kw)
        R = TD.replay_run(d)
        iv, t0 = [], None
        for e in R["events"]:
            if e["event"] == "TOUCH":
                t0 = e["t"]
            elif t0 is not None:
                iv.append((t0, e["t"])); t0 = None
        if t0 is not None:
            iv.append((t0, R["duration_s"]))
        long_ = [(s, e) for s, e in iv if e - s >= kw["holdb"] * bs]
        holds = [k * bs for k, n in ev if n == "hold"]
        hit = sum(any(s <= h <= e + 0.3 for h in holds) for s, e in long_)
        stray = sum(not any(s - 0.3 <= h <= e + 0.3 for s, e in iv) for h in holds)
        cond = TD.RUNS.get(nme, (nme,))[0]
        tot[0] += len(long_); tot[1] += hit; tot[2] += stray
        print(f"{cond[:46]:46s} {len(iv):3d} touches, {len(long_):2d} >= 1 s | {sum(n == 'touch' for _, n in ev):3d} touches, "
              f"{len(holds):2d} holds | {hit} of {len(long_)}" + (f", {stray} hold(s) outside any Teensy touch" if stray else "")
              + f"   floor {np.median(db(E)[st == 1]):.1f} dB")
        if a.write:
            x[:int(a.write_seconds * smclk / p)].tofile(a.write)
            print(f"   wrote {a.write} ({a.write_seconds:g} s of samples for the firmware simulation)")
    print(f"long presses (Teensy detector, >= 1 s): {tot[0]}; found by the chip model: {tot[1]}; holds where the Teensy "
          f"detector saw no touch: {tot[2]}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=("bias", "raw", "listen", "show", "model"))
    ap.add_argument("what", nargs="*", help="show: run folders; model: recording folders (default: all of touch_detector.RUNS)")
    ap.add_argument("--label", default="test")
    ap.add_argument("--seconds", type=float, default=None, help="raw: default 20; listen: default 40")
    ap.add_argument("--f0", type=float, default=F0, help="drive frequency [Hz] (maXTouch tablet: 70600)")
    ap.add_argument("--m", type=int, default=3, choices=(3, 5, 7), help="listen / model: fs = 4 f0 / m")
    ap.add_argument("--thr", help="listen / model: on,off thresholds in quarters of the baseline (default 16,8 = x4, x2)")
    ap.add_argument("--deb", help="listen / model: blocks for touch,release (default 2,20)")
    ap.add_argument("--hold", type=int, help="listen / model: blocks of touch for a long press (default 100 = 1 s)")
    ap.add_argument("--write", help="model: write the chip's samples of the (one) recording to this file (firmware simulation)")
    ap.add_argument("--write-seconds", type=float, default=40.0)
    ap.add_argument("--port", help="serial port (default: the Teensy relay, else the LaunchPad's Application UART)")
    ap.add_argument("--outdir", help="where the run folders go (default data_touchdrive; the simulation test uses a temp folder)")
    a = ap.parse_args()
    if a.outdir:
        global OUT
        OUT = a.outdir
    if a.seconds is None:
        a.seconds = 20.0 if a.cmd == "raw" else 40.0
    dict(bias=bias, raw=raw, listen=listen, show=show, model=model)[a.cmd](a)


if __name__ == "__main__":
    main()
