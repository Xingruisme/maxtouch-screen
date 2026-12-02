#!/usr/bin/env python3
"""
One CLEANED scan period of the touch drive out of a long oscilloscope capture that carries a large slow background
(2026-11-28: the ankle captures T0019 = maXTouch, T0020 = OnePlus - files maxtouch_ankle.csv / oneplus_ankle.csv
since 2026-11-29; Tektronix DPO2014B, x10 probe, 1 V/div, 8 bit =
40 mV per step, 125 000 points). Used by drive_scope_fig.py for its "Ankle" traces; the other traces of that figure
are single scans, unfiltered.

What is in these captures besides the drive: a 60 Hz wave of about 4 V p-p (T0019: mains pick-up; T0020: a triangle
whose slope turns at every long drive burst - half the tablet's 120 Hz scan rate, see NOTE), wide-band noise of
about 30 mV rms and the 40 mV steps of the converter. The drive bursts are 0.5-0.9 V p-p.

The clean-up separates what REPEATS WITH EVERY SCAN of the screen (the drive) from what does not:
  1. the capture is split at SPLIT_HZ into a slow part (background + the slow part of the drive) and a fast part
     (the bursts; the background has nothing there).
  2. scans: bursts = 50 us blocks whose fast part is over 3 x the median block; a scan starts at the burst after
     the longest pause; every scan is aligned on scan 1 to a fraction of a sample (cross-correlation of the fast
     part in the 2 ms after the start, 16 x interpolated; cubic-spline resampling).
  3. background: ONE least-squares fit of the slow part over the complete scans =
         a waveform that repeats with every scan (free shape, a point every 25 us)
       + harmonics of ~60 Hz up to HUM_FMAX (frequency fitted) + a straight line.
     The harmonics + line are the background and are subtracted. A harmonic closer than 0.1 / (fitted time) to a
     multiple of the scan rate cannot be told from the drive and is LEFT IN the waveform (OnePlus: 120, 240 ... Hz,
     because its scan rate is 2 x the background's; maXTouch: none below 2.5 kHz - 300, 600 ... Hz are 2.4 Hz
     beside the scan multiples and are separated, but only weakly: about 3 x the noise of the other harmonics).
  4. average over the complete scans of the capture: the slow part over all of them, the fast part over the scans
     whose bursts match those of scan 1 (the OnePlus alternates between two patterns in its long burst, scan by
     scan: only every second scan is averaged there).
  5. a capture sampled faster than 1.25 MS/s (the OnePlus one, 3.125 MS/s) is limited to LIMIT_HZ, about the
     bandwidth the maXTouch capture has by its sample rate, which takes out the noise above it.
The result is the scan-repeating waveform, median removed: noise and background that do not repeat with the scan
are reduced by the averaging, not removed. What the numbers in the returned info say:
  noise_single_scan_mv / noise_mv   rms of the fast part outside the bursts: scan-to-scan differences of single
                                    scans / in the cleaned trace
  slow_mv       rms difference of the slow part between the two halves of the scans (/ 2 = its uncertainty)

NOTE (T0020): its 60 Hz triangle turns its slope at the long burst of all four scans of the capture and its period
is two scans, so it looks locked to the scan, i.e. coming from the tablet side and not from the oscilloscope or
the mains (one 40 ms capture: not proven). It goes into the background either way: it changes sign from scan to
scan while the drive repeats. What it leaves at 120, 240 ... Hz stays in the trace (see 3).
"""
from __future__ import annotations

import numpy as np
from scipy import signal
from scipy.interpolate import CubicSpline

BLK = 50e-6            # burst detection block [s]
SPLIT_HZ = 20e3        # slow part / fast part of the waveform
HUM_FMAX = 3000.0      # background harmonics up to here [Hz]
LIMIT_HZ = 600e3       # bandwidth limit of a capture sampled faster than 1.25 MS/s
PRE_MS = 0.5           # the trace starts this long before the scan's first burst
UP = 16                # interpolation of the alignment
GRID = 25e-6           # the background fit works on the slow part every 25 us
SEPARABLE = 0.1        # x 1 / fitted time: a background harmonic this close to a scan multiple is left in


def load_tek(path):
    """-> volts, dt, header of a Tektronix DPO2000 spreadsheet export (column CH1; 'CH1 Peak Detect' is not used)"""
    head = {}
    with open(path) as fh:
        for i, line in enumerate(fh):
            if line.startswith("TIME"):
                skip = i + 1
                break
            k, _, v = line.partition(",")
            head[k] = v.strip().strip(",")
    d = np.loadtxt(path, delimiter=",", skiprows=skip, usecols=(0, 1))
    return d[:, 1], float(head["Sample Interval"]), head


def _lp(x, dt, hz, order=4):
    return signal.sosfiltfilt(signal.butter(order, hz, "lp", fs=1 / dt, output="sos"), x)


def scan_starts(xf, dt):
    """-> sample index of the first burst of every scan, burst mask per block, block length; xf = content > 20 kHz"""
    b = int(round(BLK / dt))
    n = len(xf) // b
    rms = np.sqrt((xf[:n * b] ** 2).reshape(n, b).mean(1))
    hi = rms > 3 * np.median(rms)
    last = np.maximum.accumulate(np.where(hi, np.arange(n), -1))
    on = np.flatnonzero(hi[1:] & ~hi[:-1]) + 1
    on = on[[(o - 1 - last[o - 1]) >= 4 for o in on]]                 # a burst starts after >= 0.2 ms of quiet
    gap = np.array([o - 1 - last[o - 1] for o in on])
    known = np.array([last[o - 1] >= 0 for o in on])                  # the pause before it is inside the record
    if not known.any():
        raise SystemExit("no scan found in this capture")
    return on[(gap >= 0.85 * gap[known].max()) & known] * b, hi, b


def _segments(x, starts, n):
    """x resampled on n samples from every (fractional) start"""
    cs = CubicSpline(np.arange(len(x)), x)
    return np.array([cs(s + np.arange(n)) for s in starts])


def background(xs, dt, starts, n):
    """joint fit of the slow part -> background on the samples of the complete scans, info"""
    dec = max(1, int(round(GRID / dt)))
    idx = np.arange(int(np.ceil(starts[0])), int(starts[-1]) + n, dec)
    y, t = xs[idx], idx * dt
    nd = int(np.ceil(n / dec)) + 1
    D = np.zeros((len(idx), nd))                                      # the scan-repeating waveform, linear between
    for s in starts:                                                  # its points
        u = (idx - s) / dec
        r = np.flatnonzero((u >= 0) & (u < n / dec))
        k = np.floor(u[r]).astype(int)
        D[r, k] += 1 - (u[r] - k)
        D[r, np.minimum(k + 1, nd - 1)] += u[r] - k
    f_scan, sep = 1 / (np.median(np.diff(starts)) * dt), SEPARABLE / (t[-1] - t[0])
    best = None
    for f0 in np.arange(59.5, 60.501, 0.02):
        ks = np.arange(1, int(HUM_FMAX / f0) + 1)
        ks = ks[np.abs(ks * f0 / f_scan - np.round(ks * f0 / f_scan)) * f_scan > sep]
        ph = 2 * np.pi * f0 * np.outer(t, ks)
        H = np.c_[t - t.mean(), np.cos(ph), np.sin(ph)]
        c = np.linalg.lstsq(np.c_[D, H], y, rcond=1e-6)[0]
        r = float(np.sum((y - D @ c[:nd] - H @ c[nd:]) ** 2))
        if best is None or r < best[0]:
            best = (r, f0, ks, H @ c[nd:])
    r, f0, ks, hum = best
    full = np.arange(idx[0], idx[-1] + 1)
    left = np.setdiff1d(np.arange(1, int(HUM_FMAX / f0) + 1), ks)
    return full, CubicSpline(idx, hum)(full), dict(
        background_hz=float(f0), background_harmonics=int(len(ks)), background_pp_v=float(np.ptp(hum)),
        harmonics_left_in_hz=[round(float(k * f0), 1) for k in left][:8], fit_residual_mv=float(np.sqrt(r / len(y)) * 1e3))


def clean_scan(x, dt):
    """-> t [ms], v [V], info, parts (for the check figure): the scan-repeating waveform of this capture"""
    xs = _lp(x, dt, SPLIT_HZ)
    xf = x - xs
    first, hi, b = scan_starts(xf, dt)
    npre = int(round(PRE_MS * 1e-3 / dt))
    period = float(np.median(np.diff(first)))
    n = int(np.min(np.diff(first)))                                   # samples of the shortest scan
    starts = np.array([s - npre for s in first if s - npre >= 0 and s - npre + n + 2 <= len(x)], float)
    if len(starts) < 2:
        raise SystemExit("fewer than two complete scans in this capture")
    w = npre + int(round(2e-3 / dt))                                  # alignment on scan 1
    ref = signal.resample(xf[int(starts[0]):int(starts[0]) + w], UP * w)
    lag = np.arange(-UP * w + 1, UP * w)
    ok = np.abs(lag) <= UP * int(round(0.15e-3 / dt))
    for i in range(1, len(starts)):
        s = int(starts[i])
        c = signal.correlate(signal.resample(xf[s:s + w], UP * w), ref, "full")
        starts[i] += lag[ok][np.argmax(c[ok])] / UP
    starts = starts[(starts >= 0) & (starts + n + 2 <= len(x))]
    full, hum, binfo = background(xs, dt, starts, n)
    slow_all = np.full(len(x), np.nan)
    slow_all[full] = xs[full] - hum
    seg_s = np.array([np.interp(s + np.arange(n), full, slow_all[full]) for s in starts])
    seg_f = _segments(xf, starts, n)
    cc = np.corrcoef(seg_f)[0]
    off = cc[1:]
    same = np.r_[True, off > 0.5 * (off.max() + off.min())] if np.ptp(off) > 0.25 else np.ones(len(starts), bool)
    fast = seg_f[same].mean(0)
    limited = 1 / dt > 1.3e6
    if limited:
        fast = _lp(np.r_[fast[::-1], fast, fast[::-1]], dt, LIMIT_HZ, 6)[n:2 * n]
    slow = seg_s.mean(0)
    v = slow + fast
    v = v - np.median(v)
    nb = n // b                                                       # what is left
    burst = np.sqrt((fast[:nb * b] ** 2).reshape(nb, b).mean(1))
    quiet = np.repeat(burst < 2 * np.median(burst), b)
    single = float(np.sqrt(np.mean((seg_f[same] - seg_f[same].mean(0))[:, :nb * b][:, quiet] ** 2)))
    single *= np.sqrt(same.sum() / max(1, same.sum() - 1))            # deviations from the mean of only a few scans
    h = len(starts) // 2
    info = dict(scans=int(len(starts)), scans_fast=int(same.sum()), period_ms=n * dt * 1e3,
                scan_period_median_ms=period * dt * 1e3, start_ms=float(starts[0] * dt * 1e3),
                pp_mv=float(np.ptp(v) * 1e3), **binfo, burst_match_with_scan1=[round(float(q), 2) for q in cc],
                noise_single_scan_mv=single * 1e3, noise_mv=float(np.std(fast[:nb * b][quiet]) * 1e3),
                slow_mv=float(np.std(seg_s[:h].mean(0) - seg_s[h:2 * h].mean(0)) * 1e3),
                sample_rate_msps=1e-6 / dt, limit_khz=LIMIT_HZ / 1e3 if limited else None,
                processing="scan-repeating waveform: 60 Hz background fitted and subtracted, average over the scans")
    parts = dict(t_ms=full * dt * 1e3, raw=x[full], hum=hum + np.median(x[full] - hum), singles=seg_s + seg_f, same=same)
    return np.arange(n) * dt * 1e3, v, info, parts


def start_at_biggest(v, dt):
    """the cleaned (scan-periodic) waveform turned round so that it starts PRE_MS before its biggest burst
    -> v, info. Before turning, the trace is made to close on itself: the difference between its slow part at the
    end and at the start (seam_mv; T0020: 43 mV) is taken out as a straight line over the period."""
    n = len(v)
    slow = _lp(np.r_[v, v, v], dt, SPLIT_HZ)[n:2 * n]
    k = max(1, int(round(0.1e-3 / dt)))
    seam = float(slow[-k:].mean() - slow[:k].mean())
    v = v - seam * (np.arange(n) / n - 0.5)
    fast = v - _lp(np.r_[v, v, v], dt, SPLIT_HZ)[n:2 * n]
    b = int(round(BLK / dt))
    nb = n // b
    env = np.abs(fast[:nb * b]).reshape(nb, b).max(1)
    hi = env > 0.4 * np.percentile(env, 99.5)
    on = np.flatnonzero(hi & ~np.roll(hi, 1))
    on = on[[not hi[np.arange(o - 4, o) % nb].any() for o in on]]     # a burst starts after >= 0.2 ms of quiet
    size = [env[np.arange(o, o + ((e - o) % nb or nb)) % nb][hi[np.arange(o, o + ((e - o) % nb or nb)) % nb]].sum()
            for o, e in zip(on, np.roll(on, -1))]
    shift = int(on[int(np.argmax(size))]) * b - int(round(PRE_MS * 1e-3 / dt))
    v = np.roll(v, -shift)
    return v - np.median(v), dict(turned_by_ms=shift * dt * 1e3, seam_mv=seam * 1e3, starts_at="biggest burst")
