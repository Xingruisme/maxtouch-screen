#!/usr/bin/env python3
"""
Blind level decoder, second version (trx-nopre-2) for trx frames without a preamble on the maXTouch tablet:
OOK / 2-ASK (M = 2) and 4-ASK (M = 4). Written 2026-11-25 after decode_trx_nopre (trx-nopre-1) lost whole recordings.

STATUS: FROZEN 2026-11-29 (FROZEN / FROZEN_AT below) - no further edits; a change is a new file and a new VERSION.
The hash of this file (RULES_SHA) is recorded in nopre2_compare.py (FROZEN_SHA, checked on every comparison) and in
every comparison's summary.json. Rules P1, P3 - P8 are exactly those of the candidate of 2026-11-25 (git 3e27d35);
the one change at the freeze is the second sentence of P2 (frames this decoder cannot map are skipped instead of
refusing the recording), which changes nothing on a recording that has only bpsk-mapped frames.
Why frozen now: on 2026-11-29 trx-nopre-1 lost every OOK frame of the first MSP430 direct-contact session (the
carrier leaks through the open level switch: 'off' = -27 dB of the on level = 40 lead sigma, while N4 holds 'off'
at or below -34 dB) - failure b) below from the other side. Rule P5 takes the off level from the data, so the
candidate needed no change for it.

What was wrong with trx-nopre-1 (decode_trx_nopre.py, unchanged, still the reference):
 a) Levels start from the NOMINAL ladder x the top level and EM is clamped around that start. The real level ratios
    need not be the nominal ones (other load, other coupling), and from a wrong start EM settles on a wrong set
    (simulated 4-ASK: true 478 / 372 / 174, found 431 / 175 / 149 - every frame of the recording lost).
 b) The 'off' level is the nominal -40 dB of the top level. From a top level of 500 noise sigma on, that is above
    the null threshold (5 sigma), so 'off' is treated as a real level and held ABOVE half of it: at 800 sigma the
    off level may not go below 4 sigma, at 20 000 sigma not below 100 - while the true off level is ~1 sigma.
 c) The scan likelihood is |B cos(phase)| plus noise of exactly the lead's sigma, whatever the amplitude. Measured
    (through body, 2026-11-24): scans of a level of 780 sigma stop at 0.92 B and their median is 0.78 B (the model:
    1.0 and 0.71) - a strong carrier fluctuates by far more than one lead sigma. Scans the model calls impossible
    fall to its outlier floor and stop telling the levels apart.
 d) EM itself can run away: with 1-2 scans per symbol it merges two levels (up to the clamp).

Rules (RULES_SHA below):
 P1  feature, symbol timing, scans per symbol: decode_trx_mfsk M1 (feature), M2, M3, called unchanged, exactly as
     trx-nopre-1 (N1). NOTE: the symbol timing still comes from the known schedule (the 'known-timing' convention
     of every PER test here: decode_trx_tablet rule 3); it is the one thing not estimated blind.
 P2  body symbols = every frame's symbols after its sync (all of them without one); only they are used (as N2).
     A frame that is not bpsk-mapped, is paired or is not aligned to the symbol (the differential 'none' /
     'none_full' frames of the stent_trx_ber sessions) is skipped altogether: not decoded, not counted, and its
     symbols are not used for the levels (res["frames_skipped"]). A recording without any other frame is refused.
 P3  per symbol an amplitude estimate r = sqrt(2 (mean a^2 - 1)) (as N3).
 P4  noise model, signal dependent: a scan of level B is a = |B cos(phase) + n|, n ~ N(0, s^2),
         s^2 = 1 + (kappa a)^2      (1 = the background noise, in lead sigmas; kappa a = fluctuation that grows
                                     with the amplitude: gain, contact and carrier fluctuation, model error)
     kappa is ONE number per recording and node, estimated from the body scans themselves (P6).
 P5  levels per RECORDING and node, from the amplitude distribution alone - no nominal ladder:
     start: level m = the (1 - (m + 1/2) / M) quantile of r over the body symbols (the code bits are balanced, so
     each level holds ~1/M of the symbols; the median of |sqrt2 cos(phase)| is 1, so a level's median r is the
     level). Then EM_REC rounds of EM with the P4 likelihood, each level held within +-CLAMP_DB of its start and the
     levels kept in order. The WEAKEST level has no lower bound (it may be 'off' = 0) and, if its start is below
     NULL_B, an upper bound of max(start + CLAMP_DB, NULL_B) - it is never tied to the top level.
     Top level < NULL_B lead sigma = no signal: every frame of that node undecodable.
 P6  kappa: for each kappa of KAPPAS, levels by P5 (3 EM rounds, on at most FIT_SYMBOLS evenly spaced body symbols),
     then the log-likelihood of those symbols under the equal-prior mixture of the M levels; the kappa with the
     highest likelihood is taken and P5 is run in full with it.
 P7  per FRAME: node = the one of the 3 whose body symbols spread most (N5, unchanged); levels and kappa = that
     node's recording values, not re-estimated per frame (as N5: a frame has too few symbols).
 P8  posterior over levels (P4 likelihood) -> state soft values -> LLR -> decode_trx_tablet.decode_frame, as N6.
Nothing above uses the sent bits. They are used only AFTER decoding, to count errors.

Development data (seen while writing these rules, so not evidence):
  the 30 recordings of askber_ankle_sitting_still_i2onp_1mA_20261124_195537 (through body), the simulated panel of
  ask_trx_ber.py synth and nopre2_compare.py's stress simulations.
Seen before the freeze with the rules already fixed (2026-11-29; the rules were not changed for them, but the
decision to freeze was taken knowing these results - so a check, not an independent validation):
  every other complete stent_trx_* recording with a sent sequence up to 2026-11-29, about 400 recordings
  (nopre2_compare.py all -> data_maxtouch/nopre2cmp_all_*). Independent validation = recordings made after the freeze.
Known limits at the freeze (same comparison): with closely spaced levels (2-ASK, 4-ASK) the kappa the likelihood
picks (0.05 - 0.08) costs symbol errors against kappa = 0 (about 1.3x / 2.3x the symbol errors of trx-nopre-1 on the
2026-11-24 through-body recordings, packet errors equal within 1 of 500); kappa sits at the upper end of KAPPAS in
part of the two-tone FSK recordings.
Output: nothing is written into a run folder unless write=True (then result_nopre2.json - a new file; the results
of the other decoders are never touched).
"""
from __future__ import annotations

import hashlib
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import decode_trx_nopre as NP1                  # noqa: E402  (frozen reference; sym_amp and spread_db are called)
import i2o_frame as I2O                         # noqa: E402

I2O.register()
MF, T = NP1.MF, NP1.T
R, TV2 = T.R, T.TV2
VERSION = "trx-nopre-2"
FROZEN = True                                   # frozen: never edit this file again
FROZEN_AT = "2026-11-29"                        # before any validation recording
RULES_SHA = hashlib.sha256(open(os.path.abspath(__file__), "rb").read()).hexdigest()[:12]
KAPPAS = (0.0, 0.01, 0.02, 0.03, 0.05, 0.08, 0.12, 0.18, 0.25)
CLAMP_DB = 3.0
EM_REC = 8
FIT_SYMBOLS = 800
NULL_B = MF.NULL_B
OUTLIER = MF.OUTLIER
_E = np.linspace(-5.0, 5.0, 65)                 # noise kernel window +-5 s, 0.16 s bins
_K = np.exp(-0.5 * (0.5 * (_E[:-1] + _E[1:])) ** 2) / np.sqrt(2 * np.pi) * (_E[1] - _E[0])
_K = _K / _K.sum()


def _acdf(u, B):
    """CDF of B cos(theta), theta uniform; B ~ 0 = point mass at 0"""
    return np.where(B > 1e-6, 0.5 + np.arcsin(np.clip(u / np.maximum(B, 1e-6), -1, 1)) / np.pi, (u >= 0).astype(float))


def scan_loglik(a, B, kappa):
    """P4: log p(a | B) for scans a (n,) and levels B (M,) -> (n, M); density of |B cos(theta) + n| at a with
    n ~ N(0, s^2), s^2 = 1 + (kappa a)^2, the arcsine law integrated exactly over the kernel's bins"""
    a = np.asarray(a, float)
    s = np.sqrt(1.0 + (kappa * a) ** 2)[:, None, None]
    aa = a[:, None, None]
    Bm = np.asarray(B, float)[None, :, None]
    g = lambda x: (np.diff(_acdf(x + s * _E[None, None, :], Bm), axis=2) * _K).sum(2)
    f = (g(aa) + g(-aa)) / (s[:, :, 0] * (_E[1] - _E[0]))
    amax = max(float(a.max()) if a.size else 1.0, float(np.max(B)) + 6.0, 10.0)
    return np.log((1 - OUTLIER) * f + OUTLIER / amax + 1e-300)


def sym_loglik(scans, B, kappa):
    """sum of the scans' log-likelihoods per symbol -> (n_sym, M); a symbol without scans = zeros"""
    ns = np.array([len(x) for x in scans])
    out = np.zeros((len(scans), len(B)))
    if ns.sum() == 0:
        return out
    ll = scan_loglik(np.concatenate([x for x in scans if len(x)]), B, kappa)
    idx = np.repeat(np.arange(len(scans)), ns)
    np.add.at(out, idx, ll)
    return out


def posteriors(scans, B, kappa):
    ll = sym_loglik(scans, B, kappa)
    post = np.exp(ll - ll.max(1, keepdims=True))
    post /= post.sum(1, keepdims=True)
    post[np.array([len(x) == 0 for x in scans])] = 1.0 / len(B)
    return post


def mixture_loglik(scans, B, kappa):
    ll = sym_loglik(scans, B, kappa)
    m = ll.max(1, keepdims=True)
    return float(np.sum(m[:, 0] + np.log(np.exp(ll - m).mean(1))))


def quantile_levels(scans, M):
    """P5 start -> (levels strongest first, ok)"""
    r, has = NP1.sym_amp(scans)
    if has.sum() < 4 * M:
        return np.full(M, np.nan), False
    q = np.quantile(r[has], [1.0 - (m + 0.5) / M for m in range(M)])
    if q[0] < NULL_B:
        return np.full(M, np.nan), False
    return q, True


def em(scans, B0, kappa, iters):
    """P5: EM held within +-CLAMP_DB of the start; the weakest level free downwards"""
    if not iters or not len(scans):
        return B0.copy()
    c = 10 ** (CLAMP_DB / 20)
    ns = np.array([len(x) for x in scans], float)
    a2 = np.array([float(np.sum(x ** 2)) for x in scans])
    lo, hi = B0 / c, B0 * c
    lo[-1] = 0.0
    if B0[-1] < NULL_B:
        hi[-1] = max(B0[-1] * c, NULL_B)
    B = B0.copy()
    for _ in range(iters):
        w = posteriors(scans, B, kappa) * (ns > 0)[:, None]
        num, den = (w * a2[:, None]).sum(0), (w * ns[:, None]).sum(0)
        Bn = np.sqrt(np.maximum(2.0 * (num / np.maximum(den, 1e-9) - 1.0), 0.0))
        B = np.sort(np.where(den > 1, np.clip(Bn, lo, hi), B))[::-1]
    return B


def fit_recording(scans, M):
    """P5 + P6 -> dict(B, kappa, ok, start, loglik per kappa)"""
    q, ok = quantile_levels(scans, M)
    if not ok:
        return dict(B=q, kappa=0.0, ok=False, start=q, loglik={})
    step = max(1, len(scans) // FIT_SYMBOLS)
    sub = scans[::step]
    ll = {}
    for k in KAPPAS:
        ll[k] = mixture_loglik(sub, em(sub, q.copy(), k, 3), k)
    kappa = max(ll, key=ll.get)
    return dict(B=em(scans, q.copy(), kappa, EM_REC), kappa=float(kappa), ok=True, start=q,
                loglik={f"{k:g}": v for k, v in ll.items()})


def decode_run(d, write=False):
    meta = json.load(open(os.path.join(d, "meta.json")))
    z = np.load(os.path.join(d, "capture.npz"))
    t, X = z["t"].astype(float), z["X"].astype(float)
    sq = np.load(os.path.join(d, "tx_seq.npz"))
    keys = [str(k) for k in sq["keys"]]
    I2O.use(bool(set(keys) & set(I2O.KEYS)))
    enc, start, length = sq["enc"], sq["start"], sq["length"]
    u = np.unpackbits(sq["u"], axis=1)[:, :TV2.N_INFO]
    states = np.unpackbits(sq["phase"])[:int(sq["n_phase"])].astype(np.uint8)
    lad = np.asarray(MF.ladder(meta), float)    # used for M and for the known-timing template (P1) only
    M = len(lad)
    per = 2 if M == 4 else 1
    lv_all = MF.levels_of_states(states, M)
    n = len(lv_all)
    Ts = meta["plan"]["sym_us"] / 1e6
    top, y, lead = T.front(dict(meta, modulation="fsk"), t, X)
    tau, eps, r_time = T.timing_keyed(t, y, meta["t_first"], Ts, 10 ** (lad[lv_all] / 20))
    node_scans = {j: MF.symbol_scans(t, MF.scan_feature(X, j, lead), tau, Ts, eps, n) for j in top}
    names = R.node_names(meta)
    body, skipped = [], 0
    for i in range(len(enc)):
        key = keys[enc[i]]
        s0, L = int(start[i]), int(length[i])
        nsync, pair, mapping, _ = T.frame_layout(key)
        if pair or mapping != "bpsk" or s0 % per or L % per or nsync % per:
            skipped += 1                        # P2: not a frame this decoder can map (body state = code bit)
            continue
        if (s0 + L) // per <= n:
            body.append((i, (s0 + nsync) // per, (L - nsync) // per, nsync))
    if not body:
        raise ValueError(f"{d}: no bpsk-mapped, unpaired, aligned frame ({skipped} frames skipped)")
    in_body = np.zeros(n, bool)
    for _, b0, nb, _ in body:
        in_body[b0:b0 + nb] = True
    ib = np.where(in_body)[0]
    fit = {j: fit_recording([node_scans[j][k] for k in ib], M) for j in top}
    sc0 = node_scans[top[0]]
    res = dict(decoder=VERSION, frozen=FROZEN, frozen_at=FROZEN_AT, rules_sha=RULES_SHA, frames_skipped=skipped,
               run=os.path.basename(os.path.normpath(d)),
               modulation=meta["modulation"], M=M, baud=1 / Ts, bits_per_symbol=per, bit_rate=per / Ts,
               nodes=[names[j] for j in top], symbols=n, scans_per_symbol=float(np.mean([len(x) for x in sc0])),
               delay_ms=(tau - meta["t_first"]) * 1e3, clock_ppm=eps * 1e6, timing_r=r_time,
               erasures=int(sum(len(x) == 0 for x in sc0)),
               recording_levels={names[j]: [float(x) for x in fit[j]["B"]] for j in top},
               kappa={names[j]: fit[j]["kappa"] for j in top},
               kappa_loglik={names[j]: fit[j]["loglik"] for j in top})
    frames, sym_err, sym_n, st_err, st_n = [], 0, 0, 0, 0
    for i, b0, nb, nsync in body:
        key = keys[enc[i]]
        node = max(top, key=lambda j: NP1.spread_db(node_scans[j][b0:b0 + nb]))
        scans = node_scans[node][b0:b0 + nb]
        F = fit[node]
        post = posteriors(scans, F["B"], F["kappa"]) if F["ok"] else np.full((nb, M), 1.0 / M)
        s = MF.state_soft(post, M)
        sent_lv = lv_all[b0:b0 + nb]                                  # from here on: counting errors only
        sym_err += int(np.sum(post.argmax(1) != sent_lv)); sym_n += nb
        sent_st = states[b0 * per:(b0 + nb) * per]
        st_err += int(np.sum((s > 0).astype(np.uint8) != sent_st)); st_n += len(sent_st)
        dd = 2 * np.arctanh(np.clip(-s, -1 + 1e-12, 1 - 1e-12))
        pre, n_code, out = T.decode_frame(key, dd, u[i])
        frames.append(dict(i=int(meta.get("frame_index0", 0) + i), frame=key, t0=float(tau + b0 * Ts * (1 + eps)),
                           erasures=int(sum(len(x) == 0 for x in scans)), node=names[node], reference_ok=bool(F["ok"]),
                           levels=[float(b) for b in F["B"]], kappa=F["kappa"], pre_err=pre, code_bits=n_code,
                           symbol_err=int(np.sum(post.argmax(1) != sent_lv)), symbols=int(nb),
                           decoders={k: dict(r, frame_err=r["info_err"] > 0, crc_missed=r["crc_ok"] and r["info_err"] > 0)
                                     for k, r in out.items()}))
    res.update(symbol_errors=sym_err, symbols_decoded=sym_n, state_errors=st_err, state_symbols=st_n, frames=frames)
    if write:
        json.dump(res, open(os.path.join(d, "result_nopre2.json"), "w"), indent=1)
    return res


if __name__ == "__main__":
    for p in sys.argv[1:]:
        r = decode_run(p)
        print(p, f"M={r['M']} r={r['timing_r']:.2f} kappa {r['kappa']} symbol errors {r['symbol_errors']}/{r['symbols_decoded']}",
              sum(f["decoders"][f["frame"]]["info_err"] > 0 for f in r["frames"]), "of", len(r["frames"]), "frames wrong")
