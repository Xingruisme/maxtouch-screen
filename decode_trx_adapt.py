#!/usr/bin/env python3
"""
trx-adapt-1: adaptive level decoder for frames without preamble when the body - touchscreen coupling moves
(through-body 4-ASK; 2-ASK / OOK work the same way). CANDIDATE, NOT FROZEN (2026-11-30). A separate decoder:
decode_trx_nopre2.py (trx-nopre-2, frozen) and every other decoder file are only imported, never edited, and the
BER tools keep using the frozen decoder.

Why (direct_msp4 / chest2finger, 2026-11-30): through the body the finger that receives the signal also sits on the
nodes that carry it. Its own touch reading drifts by hundreds of counts during a recording, the received level
wanders by +-1.5 dB from frame to frame, and the finger shifts between nodes. trx-nopre-2 takes the resting level
of a node once, before the transmission, uses one set of levels for the whole recording, and picks the node of a
frame by how much its readings spread - which a drifting node does most.

What this decoder does differently - each part can be switched on by itself (Config), for the ablation:
  A1 baseline   the resting level of a node follows time. Estimated from the signed readings: a carrier read at a
                random phase is symmetric about the resting level, so a local centre of the readings is the
                baseline, whatever the transmit levels. Three estimators: 'frame' (mean of the frame's readings),
                'rollmed' (rolling median) and 'robust' (rolling 20 % trimmed mean), the last two over `win` seconds.
                The unit of the readings is the panel's own noise (the 10 quietest nodes before the transmission),
                not the node's own spread before the transmission (which a moving finger inflates).
  A2 gain       the four levels of a frame are gain x the CALIBRATED ladder (plan['ladder_db'], measured at the
                electrode): one number per frame, found by maximum likelihood on the frame's scans with the frozen
                scan model (N2.mixture_loglik), then smoothed over the frames so far (`alpha`). The relative
                spacing of the levels is never refitted.
  A3 node       node quality = fast power / (noise + slow excess). Fast power = half the mean squared difference of
                successive readings: a carrier at a random phase is white from scan to scan, a drifting resting
                level is not, so drift does not count as signal. Slow excess = the power about the baseline in use
                that the fast power does not explain. 'fixed' (best node of the first frame, kept), 'smooth'
                (quality averaged over the frames so far, switch only for > 1 dB) or 'fusion' (the nodes within
                `fuse_db` of the best, combined with weights from the first principal component of the successive
                differences - all nodes see the same carrier phase in one scan).
  A4 timing     'protocol': symbol timing handed in by the caller (the BER tools find it from the known schedule -
                the same for every decoder, as for trx-nopre-2). 'blind': the symbol phase is found from the scans
                (the grouping into symbols that makes the symbols differ most), accumulated over the frames so
                far; a +-1 symbol ambiguity is settled by the CRC.

What it may use and what not
  given     the scans (t, X), the stretch before the transmission, the symbol period, the frame layout and frame
            type of the schedule, the calibrated ladder, and the time the transmission starts (to within a symbol).
  never     the transmitted info bits, code bits or levels - this module never opens tx_seq 'u' / 'phase'; the
            evaluation script scores its output against them afterwards.
  causal    a frame is decoded from scans up to the end of that frame (and everything before it). Nothing after
            the frame's last scan is used: no whole-recording levels, no whole-recording node ranking.
            (Config(levels='rec') / node='spread' reproduce trx-nopre-2's whole-recording steps for the ablation
            and are not causal - as trx-nopre-2 is not.)

decode_recording(t, X, lead, Ts, frames, ladder_db, sched_start, cfg, timing=None) -> list of per-frame dicts

THE LOCKED CANDIDATE (2026-12-01): Config(**CANDIDATE) = baseline 'rollmed' over 2 s, levels 'adapt' (alpha 1 = each
frame's own gain, kappa 0.12), node 'fixed', timing 'blind'. What it uses, exactly:
  before the transmission  the scans the receiver recorded before it prompted for the transmission (`lead`): the
                           panel's own noise (10 quietest nodes) and each node's level (only as the fallback
                           baseline of a window with fewer than 8 scans).
  per frame                the scans from 2 s before the frame's nominal start to 2.5 symbol periods after its
                           nominal end - NOT only to the end: the symbol phase and a +-1 symbol slip are still open
                           when the frame is cut out, so the window is that much wider (37 ms at 45 symbols/s,
                           167 ms at 15 symbols/s). Nothing later is read: a frame can be decoded 2.5 symbol periods
                           after it ends. Within that window: the rolling-median baseline of the ten strongest
                           nodes, the node quality (first frame only: the node is then kept), the symbol phase,
                           the frame's gain, the soft decisions, FEC and CRC.
  from frames before       the node chosen in the first frame; the symbol-phase evidence (summed with weight 0.8
                           per frame); the symbol slip that last gave a passing CRC. No levels, no gain (alpha 1).
  given, not measured      the symbol period; the frame layout and frame type of the schedule; the calibrated ladder
                           (plan['ladder_db']); `sched_start`, the time of the first symbol to within about a
                           symbol period (the phase within a symbol is found from the scans, a slip of one symbol
                           either way by the CRC). In the recordings so far `sched_start` is meta['t_first'], which
                           the two-laptop recording tool finds by correlating the recording with the transmitted
                           sequence - so the START TIME is the one input that is not receiver-side in these tests;
                           a real link would take it from its trigger or from the carrier's onset.
  assumed                  the transmitter's symbol clock and the receiver's clock agree well enough that the
                           symbol phase moves slowly against a frame (no clock-offset term: eps = 0); the levels of
                           a frame are used about equally (start value of the gain search only); the ladder has an
                           OFF level (rolling median otherwise works on a distribution with no centre).
  never                    the transmitted info bits, code bits or levels; trx-nopre-2's whole-recording node list
                           or its feature (frozen_top / frozen_feature are None for the candidate).
"""
from __future__ import annotations

import os
import sys
from dataclasses import dataclass

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import decode_trx_nopre2 as N2          # noqa: E402  frozen: scan model, soft states, FEC + CRC (imported only)

MF, T, TV2, NP1 = N2.MF, N2.T, N2.TV2, N2.NP1
F = T.F
VERSION = "trx-adapt-1"
FROZEN = False                          # not the decoder of any reported result yet
LOCKED = True                           # 2026-12-01: locked as THE CANDIDATE before any further evaluation - this file is
LOCKED_AT = "2026-12-01"                # not edited again; a change is a new version (trx-adapt-2) in a new file.
# The candidate: all three parts and blind timing, with the settings of the evaluation of 2026-11-30
# (adapt_eval.py; row 'combined: all three, blind timing'). adapt_candidate_lock.json holds this configuration, the
# hash of this file and its commit; adapt_compare.py refuses to run if this file differs from that hash.
CANDIDATE = dict(baseline="rollmed", win=2.0, levels="adapt", alpha=1.0, kappa=0.12, node="fixed", timing="blind")
GUARD_MS = MF.GUARD_MS                  # as trx-nopre-2: scans within 2 ms of a symbol edge are left out
QUIET_N = 10
G_STEP_DB, G_SPAN_DB = 0.25, 4.0


@dataclass
class Config:
    baseline: str = "lead"              # lead (trx-nopre-2) | mode | frame | rollmed | robust | l1line   (rollmed_nc: diagnostic, not causal)
    win: float = 1.0                    # s, rollmed / robust
    gate: float = 0.0                   # > 0: follow the baseline of a node only in frames where its slow excess (about
                                        # the level before the transmission) is more than gate x its fast power -
                                        # a node that rests keeps the exact level from before the transmission
    hyst: float = 1.0                   # dB, node='smooth': how much better another node must be to switch
    levels: str = "rec"                 # rec (trx-nopre-2: free levels, whole recording) | adapt (gain x calibrated ladder)
    alpha: float = 1.0                  # adapt: weight of the present frame in the gain (1 = this frame alone)
    kappa: float = 0.12                 # adapt: amplitude-noise parameter of the frozen scan model
    node: str = "spread"                # spread (trx-nopre-2) | fixed | smooth | fusion
    fuse_db: float = 6.0
    fuse_max: int = 4
    timing: str = "protocol"            # protocol | blind

    def name(self):
        return f"baseline={self.baseline}" + (f"({self.win:g}s)" if self.baseline not in ("lead", "frame") else "") + \
               f" levels={self.levels}" + (f"(a={self.alpha:g},k={self.kappa:g})" if self.levels == "adapt" else "") + \
               f" node={self.node} timing={self.timing}"


def candidate():
    """the locked candidate configuration (every other field at its default, none of them used by it)"""
    return Config(**CANDIDATE)


# ---------------------------------------------------------------- A1 baseline
def own_noise(X, lead):
    """the panel's own noise [counts]: median spread of the quietest nodes before the transmission"""
    return float(np.median(np.sort(X[lead].std(0))[:QUIET_N]))


def _rolling(x, w, how):
    w = max(3, int(w) | 1)
    xp = np.pad(x, w // 2, mode="reflect") if len(x) > w // 2 else np.pad(x, w // 2, mode="edge")
    V = np.lib.stride_tricks.sliding_window_view(xp, w)
    if how == "rollmed":
        return np.median(V, axis=1)
    S = np.sort(V, axis=1)
    cut = int(0.2 * w)
    return S[:, cut:w - cut].mean(axis=1)


def baseline_frame(t, x, t0, t1, mode, win, lead_level, band=20.0):
    """resting level of one node for the scans of a frame [t0, t1): only scans before t1 are looked at"""
    sel = (t >= t0) & (t < t1)
    if mode == "lead":
        return np.full(int(sel.sum()), lead_level)
    if mode == "frame":
        return np.full(int(sel.sum()), float(np.mean(x[sel])) if sel.any() else lead_level)
    if mode == "mode":                                  # where the readings pile up most narrowly = the symbols sent at OFF
        seg = (t >= t0 - win) & (t < t1)
        ts, xx = t[seg], x[seg]
        if len(xx) < 8:
            return np.full(int(sel.sum()), lead_level)
        step = win / 4.0
        cs = np.arange(t0, t1 + step, step)
        est = []
        for c in cs:                                    # window [c - win/2, c + win/2), cut at the end of the frame
            v = np.sort(xx[(ts >= c - win / 2) & (ts < min(c + win / 2, t1))])
            if len(v) < 6:
                est.append(np.nan)
                continue
            n_in = np.searchsorted(v, v + band, side="right") - np.searchsorted(v, v - band, side="left")
            k = int(np.argmax(n_in))
            est.append(float(np.median(v[(v >= v[k] - band) & (v <= v[k] + band)])))
        est = np.array(est)
        ok = np.isfinite(est)
        if not ok.any():
            return np.full(int(sel.sum()), lead_level)
        return np.interp(t[sel], cs[ok], est[ok])
    if mode == "rollmed_nc":                            # DIAGNOSTIC ONLY (not causal): centred window, looks past the frame
        seg = (t >= t0 - win) & (t < t1 + win)
        fs = 1.0 / np.median(np.diff(t[seg])) if seg.sum() > 3 else 100.0
        return _rolling(x[seg], win * fs, "rollmed")[sel[seg]]
    seg = (t >= t0 - win) & (t < t1)                    # the window may reach back, never forward past the frame
    if mode == "l1line":                                # one straight line through [t0 - win, t1): least absolute deviations
        tt, xx = t[seg] - t0, x[seg]
        if len(xx) < 8:
            return np.full(int(sel.sum()), lead_level)
        Am = np.vstack([np.ones_like(tt), tt]).T
        coef = np.array([np.median(xx), 0.0])
        for _ in range(12):
            r = xx - Am @ coef
            w = 1.0 / np.maximum(np.abs(r), 1.0)
            coef = np.linalg.lstsq(Am * w[:, None] ** 0.5, xx * w ** 0.5, rcond=None)[0]
        return coef[0] + coef[1] * (t[sel] - t0)
    fs = 1.0 / np.median(np.diff(t[seg])) if seg.sum() > 3 else 100.0
    b = _rolling(x[seg], win * fs, mode)
    return b[sel[seg]]


# ---------------------------------------------------------------- A3 node quality
def node_quality(xs, bs, sigma):
    """xs [scan, node] signed readings of a frame, bs their baseline -> (fast power, quality), in units of sigma^2.
    fast = carrier power seen in the scan-to-scan differences; quality = fast / (1 + slow excess)"""
    if len(xs) < 4:
        z = np.zeros(xs.shape[1])
        return z, z
    fast = np.maximum(0.5 * np.mean(np.diff(xs, axis=0) ** 2, axis=0) / sigma ** 2 - 1.0, 0.0)
    total = np.mean((xs - bs) ** 2, axis=0) / sigma ** 2
    slow = np.maximum(total - 1.0 - fast, 0.0)
    return fast, fast / (1.0 + slow)


def fusion_weights(xs, nodes):
    """common waveform of the successive differences of the chosen nodes -> unit weights (sign fixed by the
    strongest node): every node reads the same carrier phase in one scan"""
    d = np.diff(xs[:, nodes], axis=0)
    if len(d) < 4 or len(nodes) == 1:
        return np.ones(len(nodes)) / np.sqrt(len(nodes))
    _, _, vt = np.linalg.svd(d - d.mean(0), full_matrices=False)
    w = vt[0]
    return w * np.sign(w[np.argmax(np.abs(w))])


# ---------------------------------------------------------------- A2 gain
def ladder_ratios(ladder_db):
    return 10 ** (np.asarray(ladder_db, float) / 20.0)


def frame_gain(scans, ratios, kappa, g_prev=None):
    """maximum-likelihood gain of one frame with the level ratios held at the calibrated ladder"""
    a = np.concatenate([s for s in scans if len(s)]) if any(len(s) for s in scans) else np.zeros(0)
    if len(a) < 8:
        return g_prev
    g0 = np.sqrt(max(2.0 * (np.mean(a ** 2) - 1.0), 1e-6) / np.mean(ratios ** 2))      # equal use of the levels
    grid = g0 * 10 ** (np.arange(-G_SPAN_DB, G_SPAN_DB + 1e-9, G_STEP_DB) / 20.0)
    ll = [N2.mixture_loglik(scans, g * ratios, kappa) for g in grid]
    return float(grid[int(np.argmax(ll))])


# ---------------------------------------------------------------- symbols, soft decode
def symbol_scans(tt, a, tau, Ts, eps, k0, nb):
    """the scans of symbols k0 .. k0 + nb - 1 (rule M3 of the frozen level decoder: guard at both edges)"""
    k, pos = T.sym_index(tt, tau, Ts, eps)
    g = GUARD_MS / 1e3 / (Ts * (1 + eps))
    out = []
    for j in range(k0, k0 + nb):
        idx = np.where(k == j)[0]
        gi = idx[(pos[idx] > g) & (pos[idx] < 1 - g)]
        out.append(a[gi] if len(gi) else a[idx])
    return out


def soft_decode(key, post, M):
    """posteriors of the symbols -> (info bits, CRC ok, hard code bits)"""
    _, (k2, q, _) = next((nm, v) for nm, v in TV2.DECODERS.items() if v[0] == key)
    f = TV2.make_fec(key, q)
    s = MF.state_soft(post, M)
    dd = 2 * np.arctanh(np.clip(-s, -1 + 1e-12, 1 - 1e-12))
    bits = f.decode(dd)[0]
    return bits, bool(F.crc_ok(bits)[0]), (dd < 0).astype(np.uint8)


def blind_contrast(tt, a, t0, Ts, n_sym, step=0.25e-3):
    """how much the symbols differ from each other for every symbol phase in [0, Ts) (no labels)"""
    ph = np.arange(0.0, Ts, step)
    out = np.zeros(len(ph))
    sel = (tt >= t0) & (tt < t0 + (n_sym + 1) * Ts)
    x, p = tt[sel] - t0, a[sel] ** 2
    if len(x) < 8:
        return ph, out
    for i, f in enumerate(ph):
        k = np.floor((x - f) / Ts).astype(int)
        ok = (k >= 0) & (k < n_sym)
        if ok.sum() < 8:
            continue
        cnt = np.bincount(k[ok], minlength=n_sym)
        sm = np.bincount(k[ok], p[ok], minlength=n_sym)
        g = cnt > 0
        out[i] = np.sum(sm[g] ** 2 / cnt[g]) - p[ok].sum() ** 2 / ok.sum()
    return ph, out


# ---------------------------------------------------------------- the decoder
def decode_recording(t, X, lead, Ts, frames, ladder_db, sched_start, cfg, timing=None, frozen_top=None, frozen_feature=None):
    """t [s], X [scan, node] counts, lead = scans before the transmission, frames = [(first symbol, symbols, frame key)]
    from the schedule, ladder_db = calibrated levels strongest first, sched_start = time of symbol 0 as the schedule
    gives it (to within a symbol).  timing = (tau, eps) for cfg.timing == 'protocol'.
    frozen_top / frozen_feature: trx-nopre-2's whole-recording node list and its per-node feature, only for the
    ablation switches node='spread' / baseline='lead'.
    -> per frame: bits, crc_ok, code (hard code bits), sym (level decisions), amp (per-symbol amplitude / top level),
       gain, node(s), tau"""
    X = np.asarray(X, float)
    ratios = ladder_ratios(ladder_db)
    M = len(ratios)
    sigma = own_noise(X, lead)
    lead_level = np.median(X[lead], axis=0)
    tau_p, eps = timing if timing is not None else (sched_start, 0.0)
    Tse = Ts * (1 + eps)
    # per frame: baseline-removed readings of every node, feature in noise units
    has_off = ratios[-1] < 10 ** (-30 / 20.0)                        # 'mode' needs symbols sent at OFF (OOK, 4-ASK);
    per = []                                                         # a ladder without one (2-ASK) -> rolling median, 2 s
    slack = (2.5 if cfg.timing == "blind" else 0.5) * Ts             # blind: the symbol phase and +-1 symbol are still open
    for (k0, nb, key) in frames:
        t0, t1 = tau_p + k0 * Tse - slack, tau_p + (k0 + nb) * Tse + slack
        sel = (t >= t0) & (t < t1)
        xs = X[sel]
        B = np.tile(lead_level, (int(sel.sum()), 1))
        if cfg.node == "spread":
            cand = list(frozen_top)
        else:                                                        # nodes worth a baseline: fast power within 20 dB of the best
            f0 = np.maximum(0.5 * np.mean(np.diff(xs, axis=0) ** 2, axis=0) / sigma ** 2 - 1.0, 0.0) if len(xs) > 3 else np.zeros(X.shape[1])
            cand = [int(j) for j in np.argsort(-f0)[:10] if f0[j] >= 0.01 * f0.max() and f0[j] > 0]
        fast, qual = node_quality(xs, B, sigma)                       # quality about the level before the transmission:
        tracked = []                                                 # a node that drifts stays marked down, tracked or not
        if cfg.baseline != "lead":
            total = np.mean((xs - B) ** 2, axis=0) / sigma ** 2 if len(xs) else np.zeros(X.shape[1])
            slow = np.maximum(total - 1.0 - fast, 0.0)
            for j in cand:
                if cfg.gate <= 0 or slow[j] > cfg.gate * max(fast[j], 1e-9):
                    how, win = (cfg.baseline, cfg.win) if (cfg.baseline != "mode" or has_off) else ("rollmed", 2.0)
                    B[:, j] = baseline_frame(t, X[:, j], t0, t1, how, win, lead_level[j], band=6.0 * sigma)
                    tracked.append(j)
        keep = np.zeros(X.shape[1], bool)
        keep[cand] = True
        per.append(dict(sel=sel, tt=t[sel], xs=xs, B=B, fast=fast, qual=np.where(keep, qual, 0.0), tracked=tracked))

    def feature(fr, j):
        if cfg.baseline == "lead" and frozen_feature is not None:
            return frozen_feature[j][fr["sel"]]                      # trx-nopre-2's own feature (its noise unit)
        return np.abs(fr["xs"][:, j] - fr["B"][:, j]) / sigma

    # A3: the node (or fused nodes) of every frame, from the frames so far
    choice = []
    qbar, cur = None, None
    for i, fr in enumerate(per):
        if cfg.node == "spread":
            choice.append(("spread", None))
            continue
        lq = 10 * np.log10(np.maximum(fr["qual"], 1e-6))
        qbar = lq if qbar is None else 0.5 * qbar + 0.5 * lq
        best = int(np.argmax(qbar))
        if cfg.node == "fixed":
            cur = best if cur is None else cur
            choice.append(("one", cur))
        elif cfg.node == "smooth":
            if cur is None or qbar[best] > qbar[cur] + cfg.hyst:
                cur = best
            choice.append(("one", cur))
        else:
            order = np.argsort(-qbar)
            nodes = [int(j) for j in order[:cfg.fuse_max] if qbar[j] >= qbar[best] - cfg.fuse_db]
            choice.append(("fuse", nodes))

    def series(i, fr):
        """feature series of frame i (tt, a) and a label of the node(s) used"""
        kind, what = choice[i]
        if kind == "one":
            return feature(fr, what), [what]
        if kind == "fuse":
            w = fusion_weights(fr["xs"] - fr["B"], what)
            z = ((fr["xs"][:, what] - fr["B"][:, what]) @ w) / sigma
            return np.abs(z), what
        return None, None

    # symbol timing
    tau = tau_p
    acc = None
    out = []
    g_hist = {}
    rec_fit = {}
    shift_last = 0
    for i, ((k0, nb, key), fr) in enumerate(zip(frames, per)):
        a, nodes = series(i, fr)
        if a is None:                                                # trx-nopre-2's rule: of its 3 nodes, the widest spread
            cand = {j: symbol_scans(fr["tt"], feature(fr, j), tau_p, Ts, eps, k0, nb) for j in frozen_top}
            j = max(frozen_top, key=lambda q: NP1.spread_db(cand[q]))
            a, nodes = feature(fr, j), [j]
        if cfg.timing == "blind":
            ph, c = blind_contrast(fr["tt"], a, sched_start + k0 * Ts, Ts, nb)
            acc = c if acc is None else 0.8 * acc + c
            tau = sched_start + float(ph[int(np.argmax(acc))])
        shifts = [shift_last] + [s for s in (0, -1, 1) if s != shift_last] if cfg.timing == "blind" else [0]
        res = None
        for s in shifts:
            scans = symbol_scans(fr["tt"], a, tau, Ts, eps, k0 + s, nb)
            if cfg.levels == "adapt":
                tag = tuple(nodes)
                g_ml = frame_gain(scans, ratios, cfg.kappa, g_hist.get(tag))
                if g_ml is None:
                    g_ml = 1.0
                g = g_ml if tag not in g_hist or s != shift_last else float(np.exp((1 - cfg.alpha) * np.log(g_hist[tag]) + cfg.alpha * np.log(g_ml)))
                levels, kappa = g * ratios, cfg.kappa
            else:
                levels, kappa, g = None, None, None                   # filled by the caller-supplied whole-recording fit
            res_s = dict(scans=scans, levels=levels, kappa=kappa, gain=g, shift=s)
            if cfg.levels == "adapt":
                post = N2.posteriors(scans, levels, kappa)
                bits, ok, code = soft_decode(key, post, M)
                res_s.update(post=post, bits=bits, crc_ok=ok, code=code)
                if ok or res is None:
                    res = res_s
                if ok:
                    break
            else:
                res = res_s
                break
        if cfg.levels == "adapt":
            g_hist[tuple(nodes)] = res["gain"]
            if res["crc_ok"]:
                shift_last = res["shift"]
        res.update(nodes=nodes, tau=tau, key=key, k0=k0, nb=nb, tracked=bool(set(nodes) & set(fr["tracked"])))
        out.append(res)
    if cfg.levels == "rec":                                          # trx-nopre-2's levels: one blind fit per node
        groups = {}                                                  # over the WHOLE recording (not causal)
        for r in out:
            groups.setdefault(tuple(r["nodes"]), []).append(r)
        for tag, rs in groups.items():
            if len(tag) == 1 and cfg.node == "spread":               # as trx-nopre-2: the node's scans of every frame
                j = tag[0]
                allsc = []
                for (k0, nb, key), fr in zip(frames, per):
                    allsc += symbol_scans(fr["tt"], feature(fr, j), tau_p, Ts, eps, k0, nb)
                fit = N2.fit_recording(allsc, M)
            else:
                fit = N2.fit_recording([s for r in rs for s in r["scans"]], M)
            for r in rs:
                r["levels"], r["kappa"], r["gain"] = fit["B"], fit["kappa"], float(fit["B"][0])
                r["post"] = N2.posteriors(r["scans"], fit["B"], fit["kappa"]) if fit["ok"] else np.full((r["nb"], M), 1.0 / M)
                r["bits"], r["crc_ok"], r["code"] = soft_decode(r["key"], r["post"], M)
    for r in out:
        r["sym"] = r["post"].argmax(1)
        r["amp"] = np.array([np.sqrt(max(2.0 * (np.mean(s ** 2) - 1.0), 0.0)) if len(s) else np.nan for s in r["scans"]]) / max(r["gain"], 1e-9)
    return out
