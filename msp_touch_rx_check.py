#!/usr/bin/env python3
"""
Is the sampling / the frequency analysis of  msp_touch_rx.py raw  the reason the MSP430 board did not show the
tablet's touch drive signal (2026-11-30)?  NO HARDWARE: nothing here opens a serial port.

   python msp_touch_rx_check.py window  [--stamps <msptd run>]     what the fit at the drive frequency also answers to
   python msp_touch_rx_check.py noise   [--stamps ...]             the pipeline on noise only, and on mains hum
   python msp_touch_rx_check.py replay  [--stamps ...] [--floor 16.7]
                                                                   the Teensy 1 MS/s recordings, sampled at the MSP430's
                                                                   sample times, through the unchanged pipeline
   python msp_touch_rx_check.py floor   data_touchdrive/msptd_*    real 'raw' runs: what their floor is made of
   python msp_touch_rx_check.py acq                                the bias network and the ADC's acquisition time
   python msp_touch_rx_check.py all     [--stamps ...]             window + noise + replay

Sample times.  --stamps <run> takes them from the timer counts stored in that run's raw.npz (the real ones).
Without it they are rebuilt from the firmware that is on the board (MspTRX msp1 rev 2, hw_cap in the disassembly of
build/MspTRX.elf): between two samples the loop waits (5 k mod 32) x 5 clock ticks (k = sample number; one pass of
the wait loop is nop / add / cmp / jnz = 5 cycles of the 16 MHz clock), on top of a fixed part (ADC conversion on
its own ~4.8 MHz clock + loop overhead) that is set so that the mean rate is --rate (72 kS/s, as measured on the
board), and of 0 or 10 ticks from the loop that waits for the conversion (the ADC clock is not synchronous).
The pipeline itself (msp_touch_rx.cap_times / line_amp / raw_analyse) is imported and used as it is.

Teensy recordings (touch_detector.RUNS, data_touchdrive/td_*): A0 at 1 MS/s, 12 bit of 3.3 V - the same count size
as the MSP430's ADC. Each "capture" = 512 values read off the recording at the MSP430 sample times (the recording
is first brought to 8 MS/s, band-limited, then read by linear interpolation; rounded to whole counts). What this
can and cannot say: it puts the Teensy front end's waveform through the MSP430's sampling and analysis - it does not
contain the MSP430 input's own noise or gain. --floor adds white noise until the pipeline's floor is the one the
board showed.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from pathlib import Path

import numpy as np
from scipy.signal import resample_poly

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import msp_touch_rx as M                        # noqa: E402  (the pipeline under test, unchanged)

D = HERE / "data_touchdrive"
SMCLK = 16033936.0                              # the board's measured clock (asklevels_msp_20261128_192738.json)
PERIOD = 16034                                  # 'cw 1000' in dry mode: the timer wraps every 1 ms
FREQS = np.arange(55e3, 85.01e3, 500.0)         # as raw_analyse
NEAR = np.abs(FREQS - M.F0) <= 1500
OFF = ((FREQS >= 57e3) & (FREQS <= 65e3)) | ((FREQS >= 76e3) & (FREQS <= 84e3))
N = 512
TEENSY = [("EVK unplugged", "td_ctl_evk_unplugged_20261118_163339", "all"),
          ("EVK on, no touch", "td_ctl_notouch_20261118_163617", "all"),
          ("finger on screen, run A", "td_touch_20261118_165506", "touch"),
          ("finger on screen, run C", "td_touch2_20261118_171250", "touch"),
          ("same runs, finger off", "td_touch2_20261118_171250", "rest"),
          ("direct contact 11-23", "td_directcontact_20261123_202615", "all")]


# ---------------------------------------------------------------- sample times
class Stamps:
    def __init__(self, a, rng):
        self.rng, self.real, self.k = rng, None, 0
        self.rate, self.uniform = a.rate, a.uniform
        if a.stamps:
            z = np.load(os.path.join(a.stamps, "raw.npz"))
            self.real = [np.round(M.cap_times(ph, int(z["period"]), float(z["smclk"])) * SMCLK) for ph in z["ph"]]
            self.what = f"real timer counts of {os.path.basename(os.path.normpath(a.stamps))} ({len(self.real)} captures)"
        elif a.uniform:
            self.what = f"UNIFORM {a.rate / 1e3:g} kS/s (for comparison only)"
        else:
            self.what = f"rebuilt from the firmware: wait (5k mod 32) x 5 ticks, mean {a.rate / 1e3:g} kS/s"

    def ticks(self):
        """-> sample times of one capture [SMCLK ticks from its first sample]"""
        if self.real is not None:
            self.k += 1
            return self.real[(self.k - 1) % len(self.real)]
        mean = SMCLK / self.rate
        if self.uniform:
            return np.round(np.arange(N) * mean)
        k = np.arange(1, N)
        wait = ((k * 5) & 31) * 5.0
        base = mean - 77.5 - 5.0                # fixed part; the conversion-wait loop adds 0 or 10 ticks
        return np.concatenate([[0.0], np.cumsum(np.round(base) + wait + 10.0 * self.rng.integers(0, 2, N - 1))])

    def capture(self, v):
        """ticks + values -> (ph, v) as MspTX.cap gives them"""
        return None


def analyse(caps, f0=M.F0):
    """[(ticks, v)] -> the unchanged pipeline's result (raw.npz + meta.json in a temporary folder -> raw_analyse)"""
    with tempfile.TemporaryDirectory() as d:
        L = min(len(v) for _, v in caps)
        np.savez(os.path.join(d, "raw.npz"), t=np.arange(len(caps)) * 0.35, ph=np.array([np.mod(t[:L], PERIOD) for t, _ in caps]),
                 v=np.array([v[:L] for _, v in caps]), period=PERIOD, smclk=SMCLK)
        json.dump(dict(label="check", f0=f0), open(os.path.join(d, "meta.json"), "w"))
        r = M.raw_analyse(d)
    return r


def per_capture(caps):
    """per capture: strongest window near the drive frequency, median of the off bands' strongest windows"""
    near, off = [], []
    for t, v in caps:
        A = M.line_amp(t / SMCLK, np.asarray(v, float), FREQS)
        pk = A.max(0)
        near.append(pk[NEAR].max()); off.append(np.median(pk[OFF]))
    return np.array(near), np.array(off)


def row(name, r, near, off, extra=""):
    print(f"  {name:30s} line {r['line_counts']:6.1f} at {r['line_hz'] / 1e3:4.1f} kHz | off bands {r['offband_counts']:6.1f} | "
          f"{r['line_over_offband_db']:+5.1f} dB | captures with line > 2 x off: {int((near > 2 * off).sum()):3d} / {len(near)}"
          f" | sample rms {r['noise_counts']:5.1f}{extra}")


# ---------------------------------------------------------------- 1: what the fit answers to
def weights(t, f):
    """least-squares fit of [cos, sin, 1] at f on times t -> complex row w with amplitude = |w . v|"""
    A = np.c_[np.cos(2 * np.pi * f * t), np.sin(2 * np.pi * f * t), np.ones(len(t))]
    P = np.linalg.pinv(A)
    return P[0] + 1j * P[1]


def response(tk, f_fit, f_in):
    """rms amplitude (over phase and over the 1 ms windows of the captures) the fit at f_fit returns for a unit sine
    at each f_in.  tk: list of tick arrays"""
    acc, n = np.zeros(len(f_in)), 0
    for ticks in tk:
        t = ticks / SMCLK
        s = 0.0
        while s + 1e-3 <= t[-1] + 1e-9:
            m = (t >= s) & (t < s + 1e-3)
            if m.sum() >= 24:
                tt = t[m]
                w = weights(tt, f_fit)
                E = np.exp(2j * np.pi * np.outer(tt, f_in))
                a, b = w @ E, w @ E.conj()
                acc += (np.abs(a) ** 2 + np.abs(b) ** 2) / 4
                n += 1
            s += 2e-3
    return np.sqrt(acc / n)


def window(a, st):
    print(f"\n1  WHAT THE FIT AT THE DRIVE FREQUENCY ALSO ANSWERS TO   (sample times: {st.what})")
    tk = [st.ticks() for _ in range(12)]
    dt = np.concatenate([np.diff(t) for t in tk]) / SMCLK * 1e6
    fs = 1e6 / dt.mean()
    print(f"   sample spacing {dt.min():.2f} .. {dt.max():.2f} us, mean {dt.mean():.2f} us = {fs / 1e3:.2f} kS/s; "
          f"{np.mean([((t / SMCLK) < 1e-3).sum() for t in tk]):.0f} samples per 1 ms window")
    f_in = np.arange(50.0, 300e3, 50.0)
    for f0 in a.drive:
        R = response(tk, f0, f_in)
        k0 = int(np.argmin(np.abs(f_in - f0)))
        print(f"   fit at {f0 / 1e3:.1f} kHz: a sine of 1 count at {f0 / 1e3:.1f} kHz reads {R[k0]:.2f}. Other input frequencies that read "
              f"> 0.25 (strongest of each group):")
        hot = R > 0.25
        hot[max(0, k0 - 40):k0 + 41] = False            # the line itself, +- 2 kHz
        grp, i = [], 0
        idx = np.flatnonzero(hot)
        while i < len(idx):
            j = i
            while j + 1 < len(idx) and idx[j + 1] - idx[j] <= 20:
                j += 1
            g = idx[i:j + 1]
            p = g[np.argmax(R[g])]
            grp.append((f_in[p], R[p], f_in[g[0]], f_in[g[-1]]))
            i = j + 1
        for f, r, lo, hi in sorted(grp, key=lambda x: -x[1])[:8]:
            print(f"        {f / 1e3:7.2f} kHz reads {r:.2f}   ({lo / 1e3:.2f}-{hi / 1e3:.2f} kHz above 0.25)")
        lf = R[f_in <= 3000]
        print(f"        0-3 kHz (hum harmonics, drift): rms {np.sqrt((lf ** 2).mean()):.2f}, largest {lf.max():.2f}")
    # a clean line at the drive frequency, read at the off-band frequencies
    f0 = a.drive[0]
    leak = np.array([response(tk[:4], f, np.array([f0]))[0] for f in FREQS[OFF]])
    print(f"   a clean line at {f0 / 1e3:.1f} kHz as the off bands see it (57-65, 76-84 kHz): median {np.median(leak):.2f}, "
          f"largest {leak.max():.2f} of its amplitude")


# ---------------------------------------------------------------- 2: noise and hum only
def noise(a, st):
    print(f"\n2  THE PIPELINE ON NOISE ONLY - no drive signal anywhere   (sample times: {st.what})")
    rng = st.rng
    print(f"   {a.captures} captures of {N} samples each, as a 'raw' run")

    def run(name, gen):
        caps = [(t, np.round(2048 + gen(t / SMCLK))) for t in (st.ticks() for _ in range(a.captures))]
        r = analyse(caps)
        nr, of = per_capture(caps)
        row(name, r, nr, of)
        return r

    r1 = run("white noise, 10 counts rms", lambda t: 10 * rng.standard_normal(len(t)))
    print(f"      -> white noise of s counts rms per sample reads {r1['line_counts'] / 10:.2f} s as 'line' and "
          f"{r1['offband_counts'] / 10:.2f} s in the off bands: {r1['line_over_offband_db']:+.1f} dB 'line over neighbours' with no "
          f"line at all\n         (the line is the LARGEST of 7 frequencies, the off bands are a MEDIAN of 34)")
    for hum in (50, 200, 800):
        run(f"hum 60 Hz {hum} counts + white 10", lambda t, h=hum: h * np.sin(2 * np.pi * 60 * t + rng.uniform(0, 6.283))
            + 0.1 * h * np.sin(2 * np.pi * 180 * t + rng.uniform(0, 6.283)) + 10 * rng.standard_normal(len(t)))
    run("1 kHz 20 counts + white 10", lambda t: 20 * np.sin(2 * np.pi * 1000 * t + rng.uniform(0, 6.283)) + 10 * rng.standard_normal(len(t)))
    for f in a.drive:
        run(f"{f / 1e3:.1f} kHz bursts 20 counts + white 10",
            lambda t, f=f: (np.mod(t + rng.uniform(0, 9e-3), 9e-3) < 1e-3) * 20 * np.sin(2 * np.pi * f * t) + 10 * rng.standard_normal(len(t)))
    return r1["line_counts"] / 10


# ---------------------------------------------------------------- 3: the Teensy recordings at the MSP430's sample times
def spans(name, which):
    """-> [(start, end)] in seconds of the recording"""
    x = np.load(D / name / "rx.npy", mmap_mode="r")
    dur = len(x) / 1e6
    if which == "all":
        return [(1.0, dur - 1.0)]
    import touch_detector as TD
    R = TD.replay_run(D / name)
    tch = [e["t"] for e in R["events"] if e["event"] == "TOUCH"]
    rel = [e["t"] for e in R["events"] if e["event"] == "RELEASE"]
    on = [(s, min([r for r in rel if r > s], default=dur)) for s in tch]
    if which == "touch":
        return [(s + 0.5, e - 0.5) for s, e in on if e - s > 2]
    return [(e + 1.0, min(e + 4.0, dur - 1)) for s, e in on if e + 4.5 < dur and not any(e < s2 < e + 4.5 for s2, _ in on)]


def read_at(x, t0, ticks):
    """the recording x (1 MS/s) at t0 + ticks / SMCLK seconds, band-limited"""
    i0 = int(t0 * 1e6) - 64
    n = int(ticks[-1] / SMCLK * 1e6) + 192
    seg = np.asarray(x[i0:i0 + n], float)
    m = seg.mean()
    up = resample_poly(seg - m, 8, 1)
    return m + np.interp((t0 * 1e6 - i0 + ticks / SMCLK * 1e6) * 8, np.arange(len(up)), up), seg[64:-128]


def full_rate(segs):
    """the same estimate on every sample of the recording (1 MS/s, 1000 samples per window)"""
    pk = []
    for s in segs:
        pk.append(M.line_amp(np.arange(len(s)) / 1e6, s, FREQS).max(0))
    pk = np.array(pk)
    S = np.median(pk, 0)
    k = int(np.argmax(np.where(NEAR, S, 0)))
    return S[k], FREQS[k], np.median(S[OFF]), int((pk[:, NEAR].max(1) > 2 * np.median(pk[:, OFF], 1)).sum())


def replay(a, st, per_sigma=None):
    print(f"\n3  THE TEENSY RECORDINGS THROUGH THE MSP430'S SAMPLING AND ANALYSIS   (sample times: {st.what})")
    rng = st.rng
    sig = 0.0
    if a.floor:
        if per_sigma is None:
            caps = [(t, np.round(2048 + 10 * rng.standard_normal(len(t)))) for t in (st.ticks() for _ in range(a.captures))]
            per_sigma = analyse(caps)["line_counts"] / 10
        sig = a.floor / per_sigma
    print(f"   {a.captures} captures per condition at random moments; counts are 0.81 mV on both boards")
    out = []
    for cond, name, which in TEENSY:
        if not (D / name / "rx.npy").exists():
            print(f"  {cond}: {name} not here - skipped")
            continue
        x = np.load(D / name / "rx.npy", mmap_mode="r")
        sp = spans(name, which)
        w = np.array([e - s for s, e in sp])
        caps, segs = [], []
        for _ in range(a.captures):
            s, e = sp[rng.choice(len(sp), p=w / w.sum())]
            ticks = st.ticks()
            v, seg = read_at(x, rng.uniform(s, e - 0.01), ticks)
            caps.append((ticks, np.round(v))); segs.append(seg)
        fl, ff, fo, fn = full_rate(segs)
        r = analyse(caps)
        nr, of = per_capture(caps)
        print(f"  {cond}  ({name})")
        print(f"  {'   every sample (1 MS/s)':30s} line {fl:6.1f} at {ff / 1e3:4.1f} kHz | off bands {fo:6.1f} | "
              f"{20 * np.log10(fl / fo):+5.1f} dB | captures with line > 2 x off: {fn:3d} / {len(segs)}")
        row("   at the MSP430 sample times", r, nr, of)
        rec = dict(condition=cond, run=name, full=dict(line=fl, hz=ff, off=fo, over2=fn),
                   msp=dict(line=r["line_counts"], hz=r["line_hz"], off=r["offband_counts"], over2=int((nr > 2 * of).sum())))
        if sig:
            capn = [(t, np.round(v + sig * rng.standard_normal(len(v)))) for t, v in caps]
            rn = analyse(capn)
            nn, on = per_capture(capn)
            row(f"   + noise {sig:.0f} counts rms", rn, nn, on)
            rec["msp_noise"] = dict(sigma=sig, line=rn["line_counts"], off=rn["offband_counts"], over2=int((nn > 2 * on).sum()))
        out.append(rec)
    return out


# ---------------------------------------------------------------- 4: real runs - what is their floor made of
MAINS = 60.0


def split(z):
    """one run -> the parts of its captures and the numbers of the split.
    slow part      = the run's resting level + a 60 / 120 / 180 Hz sine fitted in each capture (mains hum; a 7 ms
                     capture is under half a mains period, so the level is taken from the whole run, not per capture)
                     + what a 3rd-order curve still finds in the rest (drift)
    repeating part = the mean over all captures of what is left at each position in the capture: whatever is the same
                     in every capture comes from the sampling itself (start-up of a capture, a reading that depends on
                     how long the firmware waited before it), not from outside. Hum has a different phase in every
                     capture and averages out of it.
    The two are fitted in turn, three times."""
    smclk, per = float(z["smclk"]), int(z["period"])
    V = np.asarray(z["v"], float)
    level = float(np.median(V))
    T = [M.cap_times(ph, per, smclk) for ph in z["ph"]]
    rep = np.zeros(V.shape[1])
    for _ in range(3):
        hum, slow = [], []
        for t, v in zip(T, V):
            A = np.column_stack([f(2 * np.pi * h * MAINS * t) for h in (1, 2, 3) for f in (np.cos, np.sin)])
            y = v - level - rep
            c, *_ = np.linalg.lstsq(A, y, rcond=None)
            s1 = A @ c
            u = (t - t.mean()) / t[-1]
            s2 = np.polyval(np.polyfit(u, y - s1, 3), u)
            hum.append(np.ptp(s1) / 2); slow.append(level + s1 + s2)
        slow = np.array(slow)
        rep = (V - slow).mean(0)
    W = V - slow - rep
    k32 = np.arange(V.shape[1]) % 32
    body = np.arange(V.shape[1]) >= 64
    pat = np.array([rep[body & (k32 == i)].mean() for i in range(32)]) - rep[body].mean()
    wait = ((np.arange(32) * 5) & 31) * 5 / smclk * 1e6             # us the firmware waited before position i
    return dict(T=T, V=V, slow=slow, rep=rep, level=level, hum=np.array(hum), pat=pat, wait=wait,
                first=float(rep[:4].mean() - rep[body].mean()), rest=W, se=float(W.std() / np.sqrt(len(V))),
                lag1=float(np.corrcoef(W[:, 1:].ravel(), W[:, :-1].ravel())[0, 1]), smclk=smclk)


def floor(a):
    print("\n4  REAL 'raw' RUNS: WHAT THE FLOOR IS MADE OF")
    print("   Each capture is split into  slow part (resting level + mains hum + drift)  +  repeating part (the same in every\n"
          "   capture: start-up of a capture, readings that follow the firmware's wait pattern)  +  the rest (sample-to-sample\n"
          "   noise).  The unchanged pipeline is then run on the captures, without the slow part, and without both.")
    for d in a.what:
        z = np.load(os.path.join(d, "raw.npz"))
        s = split(z)
        V, n = s["V"], len(s["V"])
        dt = np.concatenate([np.diff(t) for t in s["T"]]) * 1e6
        tk = [np.round(t * SMCLK) for t in s["T"]]
        print(f"\n  {os.path.basename(os.path.normpath(d))}: {n} captures, {1e3 / dt.mean():.2f} kS/s, spacing {dt.min():.2f}-{dt.max():.2f} us")
        rail = float(((V <= 2) | (V >= 4093)).mean())
        print(f"     resting level {s['level']:.0f} counts = {s['level'] * M.MV / 1e3:.2f} V (the 1 MOhm / 1 MOhm divider should give 2048 = 1.65 V); "
              f"readings {V.min():.0f} .. {V.max():.0f}; at a rail {100 * rail:.2f} %")
        if s["level"] < 600 or s["level"] > 3500:
            print("     ** the resting level is near a rail: half of every signal is cut off - the bias divider is not working **")
        slope = float(np.polyfit(s["wait"], s["pat"], 1)[0])
        print(f"     per-sample rms: whole capture {np.median(V.std(1)):.1f} counts | slow part {np.median((s['slow'] - s['slow'].mean(1, keepdims=True)).std(1)):.1f} "
              f"(mains hum amplitude, median {np.median(s['hum']):.0f}, largest {s['hum'].max():.0f} counts) | repeating part {s['rep'].std():.1f} | "
              f"rest {s['rest'].std():.1f}")
        print(f"     repeating part: first 4 readings of a capture {s['first']:+.1f} counts against the later ones; by wait "
              f"{s['pat'].min():+.1f} .. {s['pat'].max():+.1f} counts, trend {slope:+.2f} counts per us of wait (chance alone: about +-{2 * s['se']:.1f})")
        print(f"     rest: neighbour correlation {s['lag1']:+.2f} (0 = each reading independent)")
        rng = np.random.default_rng(3)
        for name, X in (("as recorded", V), ("without the slow part", V - s["slow"] + s["level"]),
                        ("without slow and repeating", s["rest"] + s["level"]),
                        ("white noise of the rest's rms", s["level"] + s["rest"].std() * rng.standard_normal(V.shape))):
            caps = [(t, np.round(x)) for t, x in zip(tk, X)]
            r = analyse(caps)
            nr, of = per_capture(caps)
            row("   " + name, r, nr, of)


# ---------------------------------------------------------------- 5: bias network and acquisition time, by the data sheet
def acq(a, st):
    kT = 1.380649e-23 * 300
    ci, ri, cext, rth = a.ci * 1e-12, a.ri * 1e3, a.cext * 1e-12, 500e3
    fclk = 4.8e6
    print("\n5  THE BIAS NETWORK AND THE ADC'S ACQUISITION TIME   (data sheet SLASE54D 8.12.9, user's guide SLAU367P 34.2.6;"
          "\n   wiring page: 100 nF from E+, 1 MOhm to 3.3 V, 1 MOhm to GND, 100 pF to GND at the pin)")
    print(f"   ADC input: CI 10 pF typ / 15 max, RI 1 kOhm typ / 10 max below 2 V. Firmware: ADC12SHT0_1 = 8 ADC clocks of MODCLK "
          f"(4.0 / 4.8 / 5.4 MHz)\n   = {8 / 5.4e6 * 1e6:.2f} .. {8 / 4.0e6 * 1e6:.2f} us sampling, + 14 clocks conversion; data sheet minimum 1 us for a 400 Ohm source.")
    need = np.log(2 ** 14) * (rth + ri) * (ci + cext)
    print(f"   Data-sheet rule  t >= ln(2^14) x (RS + RI) x (CI + Cpext),  RS < 10 kOhm:  the divider is RS = 500 kOhm -> "
          f"{need * 1e6:.0f} us would be\n   needed to charge the pin THROUGH the divider; the firmware gives {8 / fclk * 1e6:.2f} us. "
          f"So a reading is not the divider's voltage but what the\n   {a.cext:g} pF at the pin holds: CI charges from it through RI in "
          f"{np.log(2 ** 14) * ri * ci * cext / (ci + cext) * 1e6:.2f} us (RI {a.ri:g} kOhm; {np.log(2 ** 14) * 10e3 * ci * cext / (ci + cext) * 1e6:.2f} us at RI max).")
    share = ci / (ci + cext)
    tau = rth * (ci + cext)
    print(f"   Each sample moves a share CI / (CI + C) = {100 * share:.0f} % of (pin - what CI held before) off the pin; the divider puts it back "
          f"with a time constant of\n   {tau * 1e6:.0f} us - against {1e6 / a.rate:.1f} us between samples. At {a.rate / 1e3:g} kS/s the ADC input therefore loads "
          f"the pin like {1 / (a.rate * ci) / 1e6:.1f} MOhm.")
    print(f"   Thermal noise of the 500 kOhm divider on {a.cext + a.ci:g} pF: {np.sqrt(kT / (ci + cext)) * 1e6:.0f} uV rms = "
          f"{np.sqrt(kT / (ci + cext)) / (3.3 / 4096):.3f} counts - not the floor.")
    for f, what in ((60, "mains"), (70.6e3, "drive")):
        zc = 1 / (2 * np.pi * f * (ci + cext))
        zin = rth * zc / np.hypot(rth, zc)
        print(f"   Pin impedance at {f:g} Hz ({what}): {zin / 1e3:.0f} kOhm"
              + (f" -> 1 pF of stray coupling to 120 V mains gives {170 * 2 * np.pi * f * 1e-12 * zin / (3.3 / 4096):.0f} counts of hum amplitude"
                 if f == 60 else f" -> a signal arriving through 1 pF is divided by {1 + (ci + cext) / 1e-12:.0f}"))
    print("\n   What the sampling capacitor holds before a sample is not in TI's documents. The two possibilities, simulated at the\n"
          "   firmware's sample times (pin at its resting level 2048, 3 counts of noise, no hum, no drive), through the pipeline:")
    rng = st.rng

    def sim(reset):
        caps, first, by = [], [], np.zeros((2, 32))
        for _ in range(a.captures):
            t = st.ticks() / SMCLK
            p, held, v = 2048.0, 2048.0, []
            for k in range(len(t)):
                if k:
                    p = 2048 + (p - 2048) * np.exp(-(t[k] - t[k - 1]) / tau)
                p = ((cext) * p + ci * (held if reset is None else reset)) / (cext + ci)
                v.append(p)
                held = p
            v = np.array(v) + 3 * rng.standard_normal(len(v))
            caps.append((np.round(t * SMCLK), np.round(v)))
            first.append(v[:4].mean() - v[64:].mean())
            np.add.at(by[0], np.arange(len(v))[64:] % 32, v[64:] - v[64:].mean()); np.add.at(by[1], np.arange(len(v))[64:] % 32, 1)
        r = analyse(caps)
        nr, of = per_capture(caps)
        pat = by[0] / by[1]
        return r, nr, of, np.mean([c[1][64:].mean() for c in caps]), np.mean(first), pat

    for name, reset in (("CI keeps the last reading", None), ("CI reset to mid-scale (2048)", 2048.0),
                        ("CI reset to 1.2 V (1489)", 1489.0), ("CI reset to 0 V", 0.0), ("CI reset to 3.3 V", 4095.0)):
        r, nr, of, lvl, first, pat = sim(reset)
        row("   " + name, r, nr, of, f" | level {lvl:.0f}, first 4 readings {first:+.0f}, by wait {pat.min():+.0f}..{pat.max():+.0f}")
    print("   -> if the ADC's sampling loaded the pin, a run would show: a resting level away from 2048 that depends on the sample\n"
          "      rate, the first readings of every capture standing off the rest, and readings that follow the wait pattern.\n"
          "      'floor' prints all three for a real run.")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("mode", choices=("window", "noise", "replay", "floor", "acq", "all"))
    ap.add_argument("what", nargs="*", help="floor: msptd_* run folders")
    ap.add_argument("--stamps", help="take the sample times from this msptd_* run's raw.npz (the real timer counts)")
    ap.add_argument("--rate", type=float, default=72e3, help="mean sample rate of the rebuilt sample times [S/s] (default 72000)")
    ap.add_argument("--uniform", action="store_true", help="evenly spaced samples at --rate (comparison)")
    ap.add_argument("--drive", default="70600,71400", help="drive frequencies to look at [Hz] (70.6 kHz Teensy runs of 11-18, 71.4 kHz oscilloscope 11-26)")
    ap.add_argument("--captures", type=int, default=57, help="captures per condition (default 57, as the runs on the board)")
    ap.add_argument("--floor", type=float, default=0.0, help="replay: add white noise until the pipeline's noise-only 'line' is this many counts "
                                                             "(16.7 = the board with the tablet unplugged)")
    ap.add_argument("--ci", type=float, default=12.5, help="acq: ADC input capacitance [pF] (data sheet 10 typ, 15 max)")
    ap.add_argument("--ri", type=float, default=1.0, help="acq: ADC input resistance [kOhm] (1 typ, 10 max below 2 V)")
    ap.add_argument("--cext", type=float, default=100.0, help="acq: capacitance at the pin [pF] (wiring page: 100 pF to GND)")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--json", help="write the replay numbers to this file")
    a = ap.parse_args()
    a.drive = [float(x) for x in a.drive.split(",")]
    st = Stamps(a, np.random.default_rng(a.seed))
    if a.mode == "floor":
        if not a.what:
            raise SystemExit("floor: give msptd_* run folders")
        return floor(a)
    if a.mode == "acq":
        return acq(a, st)
    k = None
    if a.mode in ("window", "all"):
        window(a, st)
    if a.mode in ("noise", "all"):
        k = noise(a, st)
    if a.mode in ("replay", "all"):
        out = replay(a, st, k)
        if a.json:
            json.dump(out, open(a.json, "w"), indent=1)


if __name__ == "__main__":
    main()
