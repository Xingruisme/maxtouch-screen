#!/usr/bin/env python3
"""
trx-adapt-2: EXPERIMENTAL level decoder for the preamble-free frame (2026-12-01). Development version - not locked,
not frozen, not used by any BER tool. decode_trx_nopre2.py (frozen) and decode_trx_adapt.py (locked candidate
trx-adapt-1) are imported and never edited; the pieces of the candidate that are kept as they are (rolling median,
gain criterion, scan model, soft decoding, blind symbol phase) are called from it.

What it adds to the candidate, each switchable (Config) for the ablation
  baseline     level-aware tracker (`kf`): the resting level of a node is a random walk; every scan measures it with
               a noise that depends on what was sent - a scan of an OFF symbol pins it to a few counts, a scan of a
               MAX symbol says almost nothing (its reading is level x cos(random phase)). The noise of a scan is
               sigma^2 + sum_m P(level m) x level_m^2 / 2, with the symbol probabilities of the decoder's own
               previous pass. A Kalman filter runs forward over the frame from where the frame before left it, a
               Rauch-Tung-Striebel pass smooths it inside the frame. It runs twice, slow (`q0`) and fast (`q_fast`);
               the fast one is used for a frame in which the two differ by more than `switch` of the full level.
  abrupt       change points (`steps`): a sudden change of contact moves the resting level at once. It is found from
               the scans alone (two-sided medians, then a likelihood test that also places it to the scan), the
               first-pass median is computed separately on each side, and the tracker is set free at that scan.
  joint        baseline, gain and symbol probabilities are found together: start from the rolling median, then
               (probabilities -> baseline -> gain -> probabilities) `n_iter` times. The level spacing stays the
               calibrated ladder; the gain is one number per frame.
  detection    the symbol probabilities use the tracker's own uncertainty (`unc`): a symbol decided while the
               baseline was uncertain is passed to the FEC with less confidence. The FEC was soft already (bit
               log-likelihood ratios from the four-level probabilities into the soft Viterbi decoder).
  node         the `n_cand` nodes with the most scan-to-scan power in the frame are each estimated, and the frame is
               decoded on the one with the best quality = gain^2 / (noise + baseline variance + (c_move x how far
               its resting level moved in the frame)^2), changed only for more than `hyst_db`. No fusion: all nodes
               read the carrier with the same polarity and phase (correlation 0.985-1.000 between neighbours), so a
               sum adds no information per scan.
  acquisition  decode_acquired / acquire: onset, symbol phase, frame offset and number of frames from the scans and
               the protocol alone - see acquire(). No sync word: the frame's CRC is the frame marker.
Scan times are the stored time stamps with the 2 ms guard at the symbol edges, as in every earlier decoder (`retime`
is off: see Config).

Two entry points
  decode_recording(t, X, lead, Ts, frames, ladder_db, sched_start, cfg)   start of the transmission and frame
        schedule given (to within a symbol), as the candidate - for the comparison with the earlier decoders
  decode_acquired(t, X, Ts, key, nb, ladder_db, cfg)                      nothing about the start given
Receiver-side only in both: no transmitted bits or levels, no future frames; a frame is decoded from scans up to
2.5 symbol periods after its end; tracker states are carried forward only.
"""
from __future__ import annotations

import os
import sys
from dataclasses import dataclass

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import decode_trx_adapt as A1           # noqa: E402  locked candidate (imported only)

N2 = A1.N2
MF, T = N2.MF, N2.T
VERSION = "trx-adapt-2-dev"
FROZEN = False
LOCKED = False


@dataclass
class Config:
    retime: bool = False                # regular-grid scan times: OFF. The panel changes its scan period when the carrier
                                        # arrives (7.31 -> 7.95 ms, direct contact), so a straight line through the scan
                                        # numbers is 1-1.5 ms off in the first frames of a transmission (found 2026-12-01:
                                        # that was the regression at 95 / 100 bit/s). Kept as a switch for the record.
    guard_ms: float = 2.0               # as every earlier decoder (the stored time stamps step by 2 ms)
    steps: bool = True                  # look for abrupt changes of the resting level (change points)
    step_thr: float = 0.2               # a change point needs the two-sided medians to differ by this share of the full level
    step_ll: float = 30.0               # ... and the two-level description to win by this much log-likelihood
    kf: bool = True
    q0: float = 100.0                   # counts^2 / s: how fast the resting level may wander when nothing happens
    m_max: float = 1.0                  # (> 1: process noise grows on missed precise scans - never triggered when it
                                        # should, kept at 1 = off)
    q_fast: float = 1e4                 # counts^2 / s of the fast filter
    switch: float = 0.04                # use the fast filter when it differs from the slow one by more than this
                                        # (rms over the frame, as a share of the frame's full level); 0 = slow only,
                                        # < 0 = fast only
    n_iter: int = 2
    unc: bool = True
    node: str = "track"                 # track | fixed
    n_cand: int = 3
    c_move: float = 0.02
    hyst_db: float = 1.0
    kappa: float = 0.12
    win: float = 2.0                    # rolling median of the first pass (as the candidate)
    # acquisition (decode_acquired): nothing about the start of the transmission is given
    acq_win: int = 16                   # scans of the onset detector (0.13 s)
    acq_thr: float = 25.0               # onset: scan-to-scan power above this many times the panel's own noise power
    acq_frames: int = 4                 # frames looked at for the frame offset
    acq_need: int = 2                   # CRC passes needed at one and the same offset before a frame offset is accepted


def grid_times(t, fit, out):
    """scan instants of the scans `out` from a straight line through the scan numbers of the scans `fit`"""
    idx = np.where(fit)[0]
    if len(idx) < 20:
        return t[out]
    tt = t[idx]
    d = np.diff(tt)
    T0 = np.mean(d[d < 1.6 * np.median(d)])
    num = np.concatenate([[0], np.cumsum(np.maximum(np.round(d / T0), 1))])
    A = np.vstack([num, np.ones_like(num)]).T
    coef = np.linalg.lstsq(A, tt - tt[0], rcond=None)[0]
    fitted = np.full(len(t), np.nan)
    fitted[idx] = tt[0] + A @ coef
    return np.where(np.isfinite(fitted[out]), fitted[out], t[out])


def sym_of(tt, tau, Ts, k0, nb, guard_ms):
    """symbol number (0 .. nb-1, -1 outside) of every scan and whether it is clear of the symbol edges"""
    k, pos = T.sym_index(tt, tau, Ts, 0.0)
    g = guard_ms / 1e3 / Ts
    ks = k - k0
    inside = (ks >= 0) & (ks < nb)
    return np.where(inside, ks, -1), inside & (pos > g) & (pos < 1 - g)


def scans_of(a, ks, clear, nb):
    out = []
    for j in range(nb):
        idx = np.where(ks == j)[0]
        gi = idx[clear[idx]]
        out.append(a[gi] if len(gi) else a[idx])
    return out


def kalman(x, tt, R, b0, P0, q0, clip=3.0, persist=3, m_max=1000.0, m0=1.0, jump=None):
    """forward filter + smoother of the resting level. R = measurement variance of every scan [counts^2].
    ADAPTIVE TIME CONSTANT: the process noise is q0 x m. Every scan that should be precise (the 30 % with the
    smallest R: probably OFF or MIN symbols) is compared with what the filter expected: if it misses by more than
    2 standard deviations m doubles (up to m_max), if by less than 1 it shrinks by 20 % (down to 1). While nothing
    moves the filter averages over many scans; when the resting level starts to drift it follows within a few scans.
    ROBUST: a miss counts for at most `clip` standard deviations (one mis-read scan cannot drag the level), and
    when `persist` precise scans in a row miss by more than that on the same side the filter is opened at once
    (variance raised by their median miss squared) - an abrupt change of contact.
    -> smoothed level, smoothed variance, filter state at the last scan (level, variance, m)"""
    n = len(x)
    bf, Pf, bp, Pp = np.empty(n), np.empty(n), np.empty(n), np.empty(n)
    b, P, m = b0, P0, m0
    r_small = np.percentile(R, 30) if n else 0.0
    last = tt[0] if n else 0.0
    run = []
    for i in range(n):
        Pm = P + q0 * m * max(tt[i] - last, 0.0) + (jump[i] if jump is not None else 0.0)     # a change point: the level is free to move
        last = tt[i]
        nu = x[i] - b
        sd = np.sqrt(Pm + R[i])
        if R[i] <= r_small:                              # a scan that should be precise
            z = abs(nu) / sd
            m = min(m * 2.0, m_max) if z > 2.0 else max(m * 0.8, 1.0) if z < 1.0 else m
            if z > clip and (not run or np.sign(nu) == np.sign(run[-1])):
                run.append(nu)
            else:
                run = []
            if len(run) >= persist:                      # several in a row, same side: the level has moved
                Pm = Pm + float(np.median(run)) ** 2
                sd = np.sqrt(Pm + R[i])
                run = []
        K = Pm / (Pm + R[i])
        bp[i], Pp[i] = b, Pm
        b = b + K * float(np.clip(nu, -clip * sd, clip * sd))
        P = (1.0 - K) * Pm
        bf[i], Pf[i] = b, P
    bs, Ps = bf.copy(), Pf.copy()
    for i in range(n - 2, -1, -1):
        C = Pf[i] / max(Pp[i + 1], 1e-12)
        bs[i] = bf[i] + C * (bs[i + 1] - bp[i + 1])
        Ps[i] = Pf[i] + C * C * (Ps[i + 1] - Pp[i + 1])
    return bs, np.maximum(Ps, 0.0), (b, P, m)


def gain_ml(scans, ratios, kappa):
    """the candidate's maximum-likelihood gain (same criterion, same +-4 dB span and 0.25 dB final step), searched
    coarse-to-fine: 1 dB steps, then 0.25 dB steps around the best"""
    a = np.concatenate([s for s in scans if len(s)]) if any(len(s) for s in scans) else np.zeros(0)
    if len(a) < 8:
        return None
    g0 = np.sqrt(max(2.0 * (np.mean(a ** 2) - 1.0), 1e-6) / np.mean(ratios ** 2))
    ll = lambda db: N2.mixture_loglik(scans, g0 * 10 ** (db / 20.0) * ratios, kappa)
    coarse = np.arange(-4.0, 4.01, 1.0)
    c = coarse[int(np.argmax([ll(x) for x in coarse]))]
    fine = np.clip(c + np.arange(-0.75, 0.76, 0.25), -4.0, 4.0)
    f = fine[int(np.argmax([ll(x) for x in fine]))]
    return float(g0 * 10 ** (f / 20.0))


def posteriors_unc(scans, B, kappa, s_sym):
    """symbol probabilities with a per-symbol noise scale s (>= 1): readings and levels in units of that noise
    (symbols are grouped by s, rounded to 2 %, so that the scan model is evaluated a few times per frame)"""
    out = np.zeros((len(scans), len(B)))
    B = np.asarray(B, float)
    sq = np.round(np.log(np.maximum(s_sym, 1.0)) / 0.02).astype(int)
    for q in np.unique(sq):
        idx = np.where(sq == q)[0]
        s = float(np.exp(0.02 * q))
        out[idx] = N2.posteriors([np.asarray(scans[n], float) / s for n in idx], B / s, kappa)
    return out


def scan_ll(x, b, g, sigma, ratios, kappa):
    """log-likelihood of every scan for the resting level b when nothing is known about the symbols (the four levels
    equally likely); g = full level in units of the panel's noise"""
    ll = N2.scan_loglik(np.abs(np.asarray(x, float) - b) / sigma, g * ratios, kappa)
    m = ll.max(1)
    return m + np.log(np.exp(ll - m[:, None]).mean(1))


def change_points(x, g, sigma, ratios, cfg, W, depth=0):
    """ABRUPT CHANGES of the resting level in the scans x of one node -> [(scan index of the first scan after the
    change, size in counts)]. No symbol decisions are used.
    1. candidates: the median of the W scans after a scan minus the median of the W scans before it. W covers about
       12 symbols, so both windows nearly always hold OFF symbols, which pin the median to the resting level.
    2. the largest difference, if above `step_thr` of the full level, is checked and placed by likelihood: the scans
       around it are described by 'old level up to scan s, new level from s on' for every s (each scan weighed with
       the reading law of the four levels); the best s must beat the best single level by `step_ll`.
    3. both sides are searched again (at most 3 changes deep)."""
    n = len(x)
    nmin = max(8, W // 4)
    if n < 2 * nmin + 2 or depth > 2:
        return []
    idx = np.arange(nmin, n - nmin + 1, max(1, W // 16))
    d = np.array([np.median(x[i:i + W]) - np.median(x[max(0, i - W):i]) for i in idx])
    k = int(np.argmax(np.abs(d)))
    if abs(d[k]) < cfg.step_thr * g * sigma:
        return []
    i0 = int(idx[k])
    a, b = max(0, i0 - W), min(n, i0 + W)
    mL = float(np.median(x[a:max(a + nmin, i0 - W // 4)]))          # the two levels, from scans away from the suspected change
    mR = float(np.median(x[min(b - nmin, i0 + W // 4):b]))
    seg = x[a:b]
    cL = np.concatenate([[0.0], np.cumsum(scan_ll(seg, mL, g, sigma, ratios, cfg.kappa))])
    cR = np.concatenate([[0.0], np.cumsum(scan_ll(seg, mR, g, sigma, ratios, cfg.kappa))])
    two = cL + (cR[-1] - cR)                                        # old level for the first s scans, new level after
    s = int(np.argmax(two[2:len(seg) - 1])) + 2
    one = max(float(scan_ll(seg, float(np.median(seg)), g, sigma, ratios, cfg.kappa).sum()), float(cL[-1]), float(cR[-1]))
    if two[s] - one < cfg.step_ll:
        return []
    c = a + s
    return (change_points(x[:c], g, sigma, ratios, cfg, W, depth + 1) + [(c, mR - mL)]
            + [(c + i, v) for i, v in change_points(x[c:], g, sigma, ratios, cfg, W, depth + 1)])


def baseline_seg(t, x, t0, t1, win, lead_level, cuts):
    """the candidate's rolling median for the scans in [t0, t1), computed separately between the change points `cuts`
    (times): no window reaches across an abrupt change"""
    if not cuts:
        return A1.baseline_frame(t, x, t0, t1, "rollmed", win, lead_level)
    edges = [-np.inf] + sorted(cuts) + [np.inf]
    out = []
    for a, b in zip(edges[:-1], edges[1:]):
        lo, hi = max(t0, a), min(t1, b)
        m = (t >= a) & (t < b)
        if hi > lo and np.any((t >= lo) & (t < hi)):
            out.append(A1.baseline_frame(t[m], x[m], lo, hi, "rollmed", win, lead_level))
    return np.concatenate(out)


def decode_recording(t, X, lead, Ts, frames, ladder_db, sched_start, cfg):
    X = np.asarray(X, float)
    ratios = A1.ladder_ratios(ladder_db)
    M = len(ratios)
    sigma = A1.own_noise(X, lead)
    lead_level = np.median(X[lead], axis=0)
    slack = 2.5 * Ts
    state = {}                                          # node -> (level, variance, time) of its tracker, forward only
    seen = {}                                           # node -> times of the change points already handled
    acc = None
    cur = None
    shift_last = 0
    out = []
    for (k0, nb, key) in frames:
        t0, t1 = sched_start + k0 * Ts - slack, sched_start + (k0 + nb) * Ts + slack
        sel = (t >= t0) & (t < t1)
        xs = X[sel]
        tt_raw = t[sel]
        tt = grid_times(t, (t >= max(t0 - 2.0, sched_start - 0.2)) & (t < t1), sel) if cfg.retime else tt_raw
        f0 = np.maximum(0.5 * np.mean(np.diff(xs, axis=0) ** 2, axis=0) / sigma ** 2 - 1.0, 0.0) if len(xs) > 3 else np.zeros(X.shape[1])
        cand = [int(j) for j in np.argsort(-f0)[:cfg.n_cand] if f0[j] > 0 and f0[j] >= 0.01 * f0.max()] or [int(np.argmax(f0))]
        if cfg.node == "fixed" and cur is not None:
            cand = [cur]
        # ---- first pass on the strongest candidate: the candidate decoder's baseline, symbol phase and slip
        jref = cand[0] if cur is None or cur not in cand else cur
        cuts, jumps = {j: [] for j in cand}, {j: None for j in cand}
        if cfg.steps:                                   # abrupt changes, looked for in this frame's scans and W scans of history
            fs = 1.0 / np.median(np.diff(tt_raw)) if len(tt_raw) > 3 else 125.0
            W = int(max(12 * Ts, 0.25) * fs)
            hsel = (t >= t0 - W / fs) & (t < t1)
            th = t[hsel]
            for j in cand:
                g_rough = float(np.sqrt(2.0 * max(f0[j], 1e-9) / np.mean(ratios ** 2)))
                cps = change_points(X[hsel, j], g_rough, sigma, ratios, cfg, W)
                cuts[j] = [float(th[c]) for c, _ in cps]
                jv = np.zeros(len(xs))
                for c, size in cps:
                    i = int(np.searchsorted(tt_raw, th[c]))
                    if i >= len(xs):
                        continue
                    jv[i] += size ** 2
                    if i > 0:
                        seen.setdefault(j, []).append(float(th[c]))
                    elif not any(abs(th[c] - u) < 0.15 for u in seen.get(j, [])):
                        # a change before this frame's scans that the frame before did not see: the carried state is stale
                        state.pop((j, cfg.q0), None), state.pop((j, cfg.q_fast), None)
                jumps[j] = jv
        b_med = {j: baseline_seg(t, X[:, j], t0, t1, cfg.win, lead_level[j], cuts[j]) for j in cand}
        a_ref = np.abs(xs[:, jref] - b_med[jref]) / sigma
        ph, c = A1.blind_contrast(tt, a_ref, sched_start + k0 * Ts, Ts, nb)
        acc = c if acc is None else 0.8 * acc + c
        tau = sched_start + float(ph[int(np.argmax(acc))])
        best = None
        for s in [shift_last] + [q for q in (0, -1, 1) if q != shift_last]:
            ks, clear = sym_of(tt, tau, Ts, k0 + s, nb, cfg.guard_ms)
            per_node = {}
            for j in cand:
                inner = ks >= 0

                def estimate(q0):
                    """joint baseline / gain / symbol probabilities of node j with process noise q0 (B2-B4)"""
                    b = b_med[j]
                    P = np.zeros(len(xs))
                    a = np.abs(xs[:, j] - b) / sigma
                    scans = scans_of(a, ks, clear, nb)
                    g = gain_ml(scans, ratios, cfg.kappa) or 1.0
                    post = N2.posteriors(scans, g * ratios, cfg.kappa)
                    st = state.get((j, q0))
                    m_end = 1.0
                    for _ in range(cfg.n_iter if cfg.kf else 0):
                        lev2 = (g * sigma * ratios) ** 2 / 2.0
                        R = np.full(len(xs), sigma ** 2 + float(np.mean(lev2)))
                        inside = ks >= 0
                        R[inside] = sigma ** 2 + post[ks[inside]] @ lev2
                        b0, P0, m0 = (st[0], st[1] + q0 * max(tt[0] - st[2], 0.0), st[3]) if st else (float(b[0]), (10.0 * sigma) ** 2, 1.0)
                        b, P, end = kalman(xs[:, j], tt, R, b0, P0, q0, m_max=cfg.m_max, m0=m0, jump=jumps[j])
                        m_end = end[2]
                        a = np.abs(xs[:, j] - b) / sigma
                        scans = scans_of(a, ks, clear, nb)
                        g = gain_ml(scans, ratios, cfg.kappa) or g
                        if cfg.unc:
                            s_sym = [float(np.sqrt(1.0 + np.mean(P[ks == n]) / sigma ** 2)) if np.any(ks == n) else 1.0 for n in range(nb)]
                            post = posteriors_unc(scans, g * ratios, cfg.kappa, s_sym)
                        else:
                            post = N2.posteriors(scans, g * ratios, cfg.kappa)
                    return dict(b=b, P=P, scans=scans, gain=g, post=post, q0=q0,
                                end=(float(b[-1]), float(P[-1]) if cfg.kf else (10.0 * sigma) ** 2, float(tt[-1]), m_end))

                if not cfg.kf or cfg.switch == 0:
                    r = estimate(cfg.q0)
                    ends = {cfg.q0: r["end"]}
                elif cfg.switch < 0:
                    r = estimate(cfg.q_fast)
                    ends = {cfg.q_fast: r["end"]}
                else:
                    slow, fast = estimate(cfg.q0), estimate(cfg.q_fast)
                    d = float(np.sqrt(np.mean((fast["b"][inner] - slow["b"][inner]) ** 2))) / max(slow["gain"] * sigma, 1e-9) if inner.any() else 0.0
                    r = fast if d > cfg.switch else slow
                    r["disagree"] = d
                    ends = {cfg.q0: slow["end"], cfg.q_fast: fast["end"]}
                move = float(np.ptp(r["b"][inner])) if inner.any() else 0.0
                pvar = float(np.mean(r["P"][inner])) if inner.any() else 0.0
                q = (r["gain"] * sigma) ** 2 / (sigma ** 2 + pvar + (cfg.c_move * move) ** 2)
                r.update(quality=10 * np.log10(max(q, 1e-9)), ends=ends)
                per_node[j] = r
            jb = max(per_node, key=lambda q_: per_node[q_]["quality"])
            j = cur if (cur in per_node and per_node[jb]["quality"] <= per_node[cur]["quality"] + cfg.hyst_db) else jb
            r = per_node[j]
            bits, ok, code = A1.soft_decode(key, r["post"], M)
            res = dict(scans=r["scans"], levels=r["gain"] * ratios, kappa=cfg.kappa, gain=r["gain"], shift=s, post=r["post"], bits=bits,
                       crc_ok=ok, code=code, nodes=[j], tau=tau, key=key, k0=k0, nb=nb, per_node=per_node, quality=r["quality"])
            if ok or best is None:
                best = res
            if ok:
                break
        cur = best["nodes"][0]
        if best["crc_ok"]:
            shift_last = best["shift"]
        for j, r in best["per_node"].items():           # tracker states go forward only
            if cfg.kf:
                for q0, e in r["ends"].items():
                    state[(j, q0)] = e
        best["sym"] = best["post"].argmax(1)
        best["amp"] = np.array([np.sqrt(max(2.0 * (np.mean(sc ** 2) - 1.0), 0.0)) if len(sc) else np.nan for sc in best["scans"]]) / max(best["gain"], 1e-9)
        best["node_quality"] = {int(j): float(r["quality"]) for j, r in best["per_node"].items()}
        best["track"] = dict(tt=tt, t_raw=tt_raw, b=best["per_node"][cur]["b"], P=best["per_node"][cur]["P"], cuts=cuts.get(cur, []),
                             fast=bool(best["per_node"][cur].get("q0") == cfg.q_fast and cfg.switch != 0))             # for diagnostics
        del best["per_node"]
        out.append(best)
    return out


# ================================================================ acquisition: no start time, no known sequence
def idle_noise(X):
    """the panel's own noise without being told when nothing was sent: per node the median absolute scan-to-scan
    step (unaffected by a transmission that fills part of the recording on a few nodes), the quietest nodes"""
    d = np.median(np.abs(np.diff(np.asarray(X, float), axis=0)), axis=0) / (0.6745 * np.sqrt(2.0))
    return float(max(np.median(np.sort(d)[:A1.QUIET_N]), 1.0))


def fast_power(X, sigma, w):
    """per scan and node: half the mean squared scan-to-scan step over the last w scans, in sigma^2, minus 1. A
    carrier read at a random phase is white from scan to scan; a resting or slowly moving finger is not."""
    d2 = np.diff(X, axis=0) ** 2
    c = np.cumsum(np.vstack([np.zeros((1, X.shape[1])), d2]), axis=0)
    out = np.zeros_like(X)
    out[w:] = 0.5 * (c[w:] - c[:-w]) / w / sigma ** 2 - 1.0
    return out


def quick_frame(t, x, sigma, lead_level, start, Ts, nb, key, ratios, cfg):
    """one frame of one node that would begin at `start`, with the plain steps (rolling median, gain, soft decoding)
    -> does its CRC pass"""
    slack = 2.5 * Ts
    t0, t1 = start - slack, start + nb * Ts + slack
    sel = (t >= t0) & (t < t1)
    if sel.sum() < 2 * nb or t1 > t[-1]:
        return False
    b = A1.baseline_frame(t, x, t0, t1, "rollmed", cfg.win, lead_level)
    ks, clear = sym_of(t[sel], start, Ts, 0, nb, cfg.guard_ms)
    scans = scans_of(np.abs(x[sel] - b) / sigma, ks, clear, nb)
    g = gain_ml(scans, ratios, cfg.kappa)
    if g is None:
        return False
    return bool(A1.soft_decode(key, N2.posteriors(scans, g * ratios, cfg.kappa), len(ratios))[1])


def acquire(t, X, Ts, key, nb, ladder_db, cfg):
    """FRAME ACQUISITION for the preamble-free frame, from the scans and the protocol alone (symbol period, frame
    type and length, calibrated ladder, 'frames follow each other without a gap'). Not used: the start time of the
    transmission, the transmitted sequence, the number of frames, when the receiver prompted.
      1 onset    first scan at which the scan-to-scan power of some node, over `acq_win` scans, exceeds `acq_thr`
                 times the panel's noise power. The transmission began within that window or a few symbols before
                 it (a frame can begin with OFF symbols, which carry nothing).
      2 phase    where the symbol edges are: the phase for which the symbols differ most from each other (as the
                 candidate), over the first `acq_frames` frames.
      3 offset   which symbol is the first of a frame: every offset from 6 symbols before the detector's window to
                 2 after its end is tried on the first `acq_frames` frames; the offset at which most frames pass
                 their CRC wins, and it is accepted only with at least `acq_need` passes (one more round of frames
                 is looked at if there is exactly one). The CRC is the only frame marker the protocol has; a wrong
                 offset passes one CRC-16 with probability 2^-16, two at the same offset practically never.
      4 length   frames are counted, forward and backward from the accepted one, for as long as the node keeps its
                 scan-to-scan power (more than a quarter of the median of the frames so far) and the recording holds
                 the whole frame.
    An onset that leads to no accepted offset is dropped (false alarm) and the search goes on from 1 s later.
    -> dict(found, sched_start, lead, n_frames, node, offset, onsets_tried, ...)"""
    X = np.asarray(X, float)
    ratios = A1.ladder_ratios(ladder_db)
    s_idle = idle_noise(X)
    Fm = fast_power(X, s_idle, cfg.acq_win).max(axis=1)
    above = Fm > cfg.acq_thr
    cross = np.where(above[1:] & ~above[:-1])[0] + 1
    fs = 1.0 / np.median(np.diff(t))
    out = dict(found=False, onsets_tried=0, n_frames=0, sigma_idle=s_idle)
    t_next = -np.inf
    for ic in cross:
        if t[ic] < t_next:
            continue
        out["onsets_tried"] += 1
        t_next = t[ic] + 1.0
        t_ref = float(t[max(ic - cfg.acq_win, 0)])               # start of the window that crossed
        lead = t < t_ref - 0.3
        if lead.sum() >= 100:
            sigma, lead_level = A1.own_noise(X, lead), np.median(X[lead], axis=0)
        else:                                                    # (the recording begins inside a transmission)
            sigma, lead_level = s_idle, np.median(X, axis=0)
        w = (t >= t_ref) & (t < t_ref + nb * Ts)
        if w.sum() < 4 * cfg.acq_win:
            break
        j = int(np.argmax(np.mean(np.diff(X[w], axis=0) ** 2, axis=0)))
        x = X[:, j]
        t_end = t_ref + (cfg.acq_frames * nb + 8) * Ts
        span = (t >= t_ref - 1.0) & (t < t_end)
        a = np.abs(x[span] - A1.baseline_frame(t, x, t_ref - 1.0, t_end, "rollmed", cfg.win, lead_level[j])) / sigma
        phs, c = A1.blind_contrast(t[span], a, t_ref, Ts, min(cfg.acq_frames * nb, 400))
        ph = float(phs[int(np.argmax(c))])
        offsets = range(-6, int(np.ceil(cfg.acq_win / fs / Ts)) + 3)
        passes = {d: sum(quick_frame(t, x, sigma, lead_level[j], t_ref + ph + (d + n * nb) * Ts, Ts, nb, key, ratios, cfg)
                         for n in range(cfg.acq_frames)) for d in offsets}
        d = max(passes, key=passes.get)
        n_ok = passes[d]
        if n_ok == 1 and cfg.acq_need > 1:                       # one pass: look at the next round of frames at this offset
            n_ok += sum(quick_frame(t, x, sigma, lead_level[j], t_ref + ph + (d + n * nb) * Ts, Ts, nb, key, ratios, cfg)
                        for n in range(cfg.acq_frames, 2 * cfg.acq_frames))
        if n_ok < cfg.acq_need:
            continue
        start = t_ref + ph + d * Ts
        def fpow(n):                                             # 4: scan-to-scan power of the n-th frame from the accepted one
            a0, a1 = start + (n * nb + 2) * Ts, start + ((n + 1) * nb - 2) * Ts
            if a1 + 4.5 * Ts > t[-1] or a0 - 4.5 * Ts < t[0]:
                return None                                      # the recording does not hold the whole frame
            w = (t >= a0) & (t < a1)
            return 0.5 * float(np.mean(np.diff(x[w]) ** 2)) / sigma ** 2 - 1.0 if w.sum() > 8 else 0.0
        power, first = [], 0
        while True:                                              # forward
            p = fpow(len(power))
            if p is None or (power and p < 0.25 * np.median(power)):
                break
            power.append(p)
        while len(power) > 1 and power[0] < 0.25 * np.median(power):     # the offset is right but the onset was early (a false
            power.pop(0)                                                 # alarm just before the transmission): no carrier in
            first += 1                                                   # the first 'frame'
        while first == 0 or first < 0:                           # backward: the offset was accepted late (the first frames
            p = fpow(first - 1)                                  # did not pass their CRC in the quick test) - they are frames
            if p is None or not power or p < 0.25 * np.median(power):    # all the same and are decoded
                break
            power.insert(0, p)
            first -= 1
        d += first * nb
        if first < 0:
            lead = t < t_ref + d * Ts - 0.5
        out.update(found=True, sched_start=t_ref + d * Ts, lead=lead if lead.sum() >= 100 else t < t[0] + 0.5, n_frames=len(power), node=j, offset=d,
                   phase=ph, onset_time=float(t[ic]), window_start=t_ref, crc_at_offset=n_ok, offsets_tried=len(offsets),
                   other_offsets_with_a_pass=[int(q) for q, v in passes.items() if v > 0 and q != d])
        return out
    return out


def decode_acquired(t, X, Ts, key, nb, ladder_db, cfg):
    """acquisition + decoding with nothing given about the start -> (acquisition record, per-frame results). Each
    result's frame starts at  r['tau'] + (r['k0'] + r['shift']) * Ts  on the receiver's own clock."""
    acq = acquire(t, X, Ts, key, nb, ladder_db, cfg)
    if not acq["found"] or acq["n_frames"] == 0:
        return acq, []
    frames = [(n * nb, nb, key) for n in range(acq["n_frames"])]
    return acq, decode_recording(t, X, acq["lead"], Ts, frames, ladder_db, acq["sched_start"], cfg)
