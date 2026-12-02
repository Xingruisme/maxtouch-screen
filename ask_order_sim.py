#!/usr/bin/env python3
"""
2-ASK vs 4-ASK vs 8-ASK on OUR receiver, simulated with the calibrated scan model of ber_snr_model.py (2026-12-02).
Purpose: the Modulation paragraph's choice of 4-ASK. Simulation only - no hardware, no decoder change, no transmission.

Model (identical to ber_snr_model.simulate with POOL_KIND 'local_', only the number of levels changes):
  scan of a symbol at level i:  a = | B_i c + n |, c = a single-scan fading value drawn from the measured pool
      (MAX-level scans of the 12-01 calibration blocks, per-frame gain removed: the random carrier phase and the
      amplitude-proportional fluctuation, so the uncertainty grows with the level), n ~ N(0, 1) (sigma0 units)
  scans per symbol: the panel's usable scans, n = SCAN_HZ x (T_sym - 2 GUARD); fitted on the 51 calibration runs
      (124.1 Hz, 4.0 ms, max residual 0.03 scans), floor / ceil mixture with that mean; a symbol with no usable scan
      gets a uniform posterior (coin flip) - the real decoder falls back to the edge scans, which carry ISI
  detector: adapt-2's - per gain block the ML gain (decode_trx_adapt2.gain_ml, kappa 0.12), then
      decode_trx_nopre2.posteriors with that gain, bit = sign of the per-bit posterior (raw BER, before FEC);
      the gain block holds the same number of code bits for every M (68 = one i2o_r12_c8 frame)
  B_MAX / sigma0 = 90 (median of the calibration blocks); 30 = a weak recording, as a sensitivity check
Ladders (amplitude, strongest first, OFF = -40 dB = the calibrated leak):
  uniform: 2-ASK 1 / off, 4-ASK = the calibrated 0 / -3.4 / -9.5 dB / off (100 / 67 / 33 / 0 %), 8-ASK k / 7
  matched (only to give 8-ASK its best case): levels uniform in asinh(0.354 B / sigma0), the variance-stabilising
      transform of a scatter sqrt(1 + (0.354 B)^2) - equal error contribution per gap; applied to 4- and 8-ASK
Gray mapping for every M (the 4-ASK one is the decoder's own MF.state_bits(4)).

  python3 ask_order_sim.py          -> data_maxtouch/ber_vs_snr_20261201/heldout/paper/ask_order_sim.csv + summary
  python3 ask_order_sim.py summary  -> summary of an existing csv
"""
from __future__ import annotations

import os
import sys

import numpy as np

import ber_snr_model as BM

A2, N2, MF = BM.A2, BM.N2, BM.MF
OUT_CSV = os.path.join(BM.OUT, "ask_order_sim.csv")
SCAN_HZ, DEAD_S = 124.14, 3.99e-3              # usable scans per symbol = SCAN_HZ (T_sym - DEAD_S), fitted 12-02
OFF = 10 ** (-40 / 20)
KDET = BM.KAPPA_DET
BLOCK_BITS = 68                                # gain block = one i2o_r12_c8 frame of code bits, for every M
NBITS = 240_000
BAUDS = (10, 15, 20, 22.5, 25, 30, 40, 45, 50, 60, 75, 90, 120)
BMAXES = (90.0, 30.0)


def ladder(M, kind, b_max):
    if M == 2:
        return np.array([1.0, OFF])
    if kind == "uniform":
        return BM.LAD.copy() if M == 4 else np.r_[np.arange(M - 1, 0, -1) / (M - 1), OFF]
    u = np.linspace(np.arcsinh(0.354 * b_max), np.arcsinh(0.354 * b_max * OFF), M)
    return np.sinh(u) / (0.354 * b_max)


def gray_bits(M):
    if M == 4:
        return np.array(MF.state_bits(4))
    k = int(np.log2(M))
    g = [i ^ (i >> 1) for i in range(M)]
    return np.array([[(x >> (k - 1 - j)) & 1 for j in range(k)] for x in g])


def n_scans(baud):
    return max(SCAN_HZ * (1.0 / baud - DEAD_S), 0.0)


def simulate(task):
    i, M, kind, baud, b_max = task
    rng = np.random.default_rng([20261202, 7, i])
    pool = BM._pool()
    lad = ladder(M, kind, b_max); B = b_max * lad; bits_of = gray_bits(M); k = bits_of.shape[1]
    n_eff = n_scans(baud); lo = int(np.floor(n_eff)); fr = n_eff - lo
    blk = int(np.ceil(BLOCK_BITS / k))
    nsym = int(np.ceil(NBITS / k / blk)) * blk
    err = nb = 0; empty = 0
    for c0 in range(0, nsym, blk * 200):
        m = min(blk * 200, nsym - c0)
        lv = rng.integers(0, M, m)
        ns = lo + (rng.random(m) < fr).astype(int)
        empty += int(np.sum(ns == 0))
        idx = np.repeat(np.arange(m), ns)
        amp = B[lv][idx] * np.abs(pool[rng.integers(0, pool.size, idx.size)])
        a = np.abs(amp * np.sign(rng.standard_normal(idx.size)) + rng.standard_normal(idx.size))
        scans = np.split(a, np.cumsum(ns)[:-1])
        post = np.zeros((m, M))
        for f0 in range(0, m, blk):
            sc = scans[f0:f0 + blk]
            g = A2.gain_ml(sc, lad, KDET) or b_max
            post[f0:f0 + blk] = N2.posteriors(sc, g * lad, KDET)
        for b in range(k):
            one = bits_of[:, b] == 1
            p1, p0 = post[:, one].sum(1), post[:, ~one].sum(1)
            tie = np.isclose(p1, p0)
            dec = np.where(tie, rng.random(m) < 0.5, p1 > p0)
            err += int(np.sum(dec != one[lv])); nb += m
    ber = err / nb
    row = (M, kind, b_max, baud, baud * k, n_eff, empty / nsym, ber, err, nb)
    print(f"{M}-ASK {kind:7s} B {b_max:3.0f}  {baud:5.1f} Bd  {baud * k:6.1f} b/s  n {n_eff:5.2f}  BER {ber:.2e} "
          f"({err}/{nb})", flush=True)
    return row


def run():
    from multiprocessing import Pool
    tasks = []
    for b in BMAXES:
        for M, kind in ((2, "uniform"), (4, "uniform"), (8, "uniform"), (4, "matched"), (8, "matched")):
            for baud in BAUDS:
                tasks.append((len(tasks), M, kind, baud, b))
    with Pool(min(20, os.cpu_count() or 1)) as pp:
        rows = pp.map(simulate, tasks, chunksize=1)
    with open(OUT_CSV, "w") as f:
        f.write(f"# ask_order_sim.py 2026-12-02: ber_snr_model scan model (measured fading pool, adapt-2 detector, "
                f"kappa {KDET}), usable scans = {SCAN_HZ} Hz x (T_sym - {DEAD_S * 1e3:.2f} ms), gain block "
                f"{BLOCK_BITS} code bits, raw BER before FEC\n"
                "M,ladder,b_max_over_sigma0,baud,bit_rate,scans_per_symbol,frac_symbols_no_scan,ber,bit_errors,bits\n")
        for r in rows:
            f.write(f"{r[0]},{r[1]},{r[2]:.0f},{r[3]},{r[4]:.1f},{r[5]:.3f},{r[6]:.4f},{r[7]:.6g},{r[8]},{r[9]}\n")
    summary()


def _rate_at(rs, bers, thr):
    """highest bit rate with BER <= thr, log-BER interpolated between grid points"""
    o = np.argsort(rs); rs, bers = np.asarray(rs)[o], np.maximum(np.asarray(bers)[o], 1e-6)
    ok = bers <= thr
    if not ok.any():
        return 0.0
    j = np.where(ok)[0].max()
    if j == len(rs) - 1:
        return float(rs[j])
    x0, x1, y0, y1 = rs[j], rs[j + 1], np.log10(bers[j]), np.log10(bers[j + 1])
    return float(x0 + (np.log10(thr) - y0) / (y1 - y0) * (x1 - x0))


def summary():
    import csv
    R = [dict(r) for r in csv.DictReader(l for l in open(OUT_CSV) if not l.startswith("#"))]
    for r in R:
        for k in ("M", "b_max_over_sigma0"):
            r[k] = int(float(r[k]))
        for k in ("baud", "bit_rate", "scans_per_symbol", "ber"):
            r[k] = float(r[k])
    for b in BMAXES:
        print(f"\n===== B_MAX / sigma0 = {b:.0f} =====")
        cfgs = [(2, "uniform"), (4, "uniform"), (8, "uniform"), (4, "matched"), (8, "matched")]
        print("same SYMBOL rate: raw BER")
        print("  baud  scans " + "".join(f"{f'{M}-ASK {kd[:3]}':>12s}" for M, kd in cfgs))
        for baud in BAUDS:
            q = {(r["M"], r["ladder"]): r for r in R if r["b_max_over_sigma0"] == b and r["baud"] == baud}
            print(f"  {baud:5.1f} {n_scans(baud):5.2f} " + "".join(f"{q[c]['ber']:12.2e}" for c in cfgs))
        print("same BIT rate: raw BER (symbol rate = bit rate / log2 M)")
        rates = sorted({r["bit_rate"] for r in R if r["M"] == 4})
        print("  b/s   " + "".join(f"{f'{M}-ASK {kd[:3]}':>12s}" for M, kd in cfgs))
        for br in rates:
            cells = []
            for M, kd in cfgs:
                q = [r for r in R if r["b_max_over_sigma0"] == b and r["M"] == M and r["ladder"] == kd
                     and abs(r["bit_rate"] - br) < 1e-6]
                cells.append(f"{q[0]['ber']:12.2e}" if q else f"{'-':>12s}")
            print(f"  {br:5.0f} " + "".join(cells))
        print("highest bit rate with raw BER <= threshold (b/s)")
        for thr in (1e-3, 1e-2, 5e-2):
            s = []
            for M, kd in cfgs:
                q = [r for r in R if r["b_max_over_sigma0"] == b and r["M"] == M and r["ladder"] == kd]
                s.append(f"{_rate_at([r['bit_rate'] for r in q], [r['ber'] for r in q], thr):12.1f}")
            print(f"  {thr:6.0e}" + "".join(s))


if __name__ == "__main__":
    {"run": run, "summary": summary}[sys.argv[1] if len(sys.argv) > 1 else "run"]()
