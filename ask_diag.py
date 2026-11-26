#!/usr/bin/env python3
"""
Why did an ASK recording decode badly - level estimation, baseline drift or synchronisation? (2026-11-25)

Works on existing run folders only (capture.npz, meta.json, tx_seq.npz); nothing is recorded, no run folder is written
to, and the decoders (decode_trx_nopre 'blind', decode_trx_mfsk, decode_trx_tablet) are only called, never changed.
Every variant below is decoded from the same raw recording with the same symbol timing and the same node rule as the
blind decoder (N1, N5), so the only thing that differs is what is named:

  blind (original)       decode_trx_nopre as it is: levels per recording, nominal ladder x top quantile + clamped EM
  simple threshold       no likelihood: per-symbol amplitude r (N3) against thresholds midway between the
                         'quantile levels' below, hard decisions into the trx decoder
  blind + frame EM       blind, levels re-estimated on every frame (4 EM rounds, the decoder's em_frame option)
  quantile levels        levels per recording read off the amplitude distribution itself: level m = the
                         (1 - (m + 1/2) / M) quantile of the per-symbol amplitude (each level holds ~1/M of the
                         symbols; the median of |sqrt2 cos phi| is 1, so a level's median amplitude is the level).
                         No nominal ladder, no EM.
  free levels            quantile levels, then EM held within +-3 dB of them (EM on its own can run away: with
                         1-2 scans per symbol it merges the levels, with 4 levels it can settle on a wrong pair)
  free + window          free levels re-estimated over a sliding window of 5 frames (follows slow level drift)
  tracked baseline       blind, but the scan feature a = |x - b| / sigma uses a running-median baseline b(t) (2 s)
                         instead of decode_v4.absdev's (quiet samples near the lead level)
  tracked + free         both
  oracle (recording)     levels computed from the symbols that were sent, per recording - what a perfect level
                         estimate could reach (NOT a receiver: it knows the data)
  oracle (frame)         the same per frame - a perfect level tracker

Per recording it also reports what each suspect would show:
  levels     blind's levels against the oracle's, the per-symbol amplitude distribution of each sent level
  drift      each level's amplitude frame by frame, and the baseline (running median of the raw node) over time
  sync       timing r / delay / clock offset of the whole recording, and each frame's own best start offset
  clipping   the largest raw excursions (a panel that saturates compresses the top levels)

   python ask_diag.py data_maxtouch/stent_trx_direct_ask_ask*  [--label direct] [--out DIR] [--no-figures]
Output: data_maxtouch/askdiag_<label>_<time>/ - results.csv (recording x variant: SER, BER before FEC, BER after FEC,
PER), summary.csv (scheme x bit rate x variant), diag.csv (per recording), one figure per recording and levels_<scheme>.png.
"""
from __future__ import annotations

import argparse
import csv
import datetime
import glob
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import decode_trx_nopre as NP                   # noqa: E402  (only called)
import i2o_frame as I2O                         # noqa: E402

I2O.register()
MF, T = NP.MF, NP.T
R = T.R
VARIANTS = ("blind (original)", "simple threshold", "blind + frame EM", "quantile levels", "free levels", "free + window",
            "tracked baseline", "tracked + free", "oracle (recording)", "oracle (frame)")
LEVEL_COLORS = ("#2a78d6", "#eb6834", "#1baf7a", "#eda100")      # level 0 (strongest) .. 3, fixed order
INK, INK2, RULE = "#0b0b0b", "#52514e", "#d9d8d2"
WINDOW = 2                                       # free + window: frames each side
TRACK_S = 2.0                                    # tracked baseline: running-median window [s]


# ================================================================ loading (decode_trx_nopre.decode_run's first half)
def running_median(x, w):
    w = max(3, int(w) | 1)
    pad = np.pad(x, w // 2, mode="edge")
    return np.median(np.lib.stride_tricks.sliding_window_view(pad, w), axis=1)


def tracked_feature(x, t, lead):
    """a = |x - b(t)| / sigma, b = running median of the raw node over TRACK_S (the carrier's phase is random on every
    scan, so the carrier term is symmetric about the baseline and does not move the median), sigma from the lead"""
    fps = (len(t) - 1) / max(t[-1] - t[0], 1e-9)
    b = running_median(x, TRACK_S * fps)
    med = float(np.median(x[lead]))
    sig = max(1.4826 * float(np.median(np.abs(x[lead] - med))), 1.0)
    return np.abs(x - b) / sig, b - med, sig


def prepare(d):
    meta = json.load(open(os.path.join(d, "meta.json")))
    z = np.load(os.path.join(d, "capture.npz"))
    t, X = z["t"].astype(float), z["X"].astype(float)
    sq = np.load(os.path.join(d, "tx_seq.npz"))
    keys = [str(k) for k in sq["keys"]]
    I2O.use(bool(set(keys) & set(I2O.KEYS)))
    enc, start, length = sq["enc"], sq["start"], sq["length"]
    u = np.unpackbits(sq["u"], axis=1)[:, :NP.TV2.N_INFO]
    states = np.unpackbits(sq["phase"])[:int(sq["n_phase"])].astype(np.uint8)
    lad = np.asarray(MF.ladder(meta), float)       # the plan's ladder: 2 levels (OOK, 2-ASK) or 4 (4-ASK)
    M = len(lad)
    per = 2 if M == 4 else 1
    lv = MF.levels_of_states(states, M)
    n, Ts = len(lv), meta["plan"]["sym_us"] / 1e6
    top, y, lead = T.front(dict(meta, modulation="fsk"), t, X)
    tau, eps, r_time = T.timing_keyed(t, y, meta["t_first"], Ts, 10 ** (lad[lv] / 20))
    feats = dict(frozen={j: MF.scan_feature(X, j, lead) for j in top}, tracked={}, base={}, sigma={})
    for j in top:
        feats["tracked"][j], feats["base"][j], feats["sigma"][j] = tracked_feature(X[:, j], t, lead)
    scans = {k: {j: MF.symbol_scans(t, feats[k][j], tau, Ts, eps, n) for j in top} for k in ("frozen", "tracked")}
    body = []
    for i in range(len(enc)):
        key = keys[enc[i]]
        s0, L = int(start[i]), int(length[i])
        nsync, pair, mapping, _ = T.frame_layout(key)
        if pair or mapping != "bpsk" or s0 % per or L % per or nsync % per:
            raise ValueError(f"{d}: frame {key} is not a bpsk-mapped, aligned frame")
        if (s0 + L) // per <= n:
            body.append((i, (s0 + nsync) // per, (L - nsync) // per))
    in_body = np.zeros(n, bool)
    for _, b0, nb in body:
        in_body[b0:b0 + nb] = True
    return dict(d=d, name=os.path.basename(os.path.normpath(d)), meta=meta, t=t, X=X, y=y, lead=lead, keys=keys, enc=enc,
                u=u, states=states, M=M, lad=lad, per=per, lv=lv, n=n, Ts=Ts, top=top, names=R.node_names(meta),
                tau=tau, eps=eps, r_time=r_time, feats=feats, scans=scans, body=body, idx_body=np.where(in_body)[0])


# ================================================================ level estimates
def oracle(scans, sent, M, fallback=None):
    """levels from the sent symbols: B_m = sqrt(2 (mean a^2 - 1)) over the scans of the symbols sent at level m"""
    B = np.zeros(M)
    for m in range(M):
        xs = [scans[k] for k in np.where(sent == m)[0] if len(scans[k])]
        B[m] = (np.sqrt(max(2.0 * (float(np.mean(np.concatenate(xs) ** 2)) - 1.0), 0.0)) if xs
                else (fallback[m] if fallback is not None else 0.0))
    return B


CLAMP = 10 ** (3 / 20)                           # free levels: EM stays within +-3 dB of the quantile levels


def em_near(scans, B0, iters=8):
    """EM over the levels with the decoder's scan likelihood, each level held within +-3 dB of its start (a null
    level: below max(start x CLAMP, NULL_B)); levels kept in order"""
    if not len(scans):
        return B0.copy()
    ns = np.array([len(x) for x in scans], float)
    a2 = np.array([float(np.sum(x ** 2)) for x in scans])
    B0 = np.sort(np.asarray(B0, float))[::-1]
    lo = np.where(B0 >= NP.NULL_B, B0 / CLAMP, 0.0)
    hi = np.where(B0 >= NP.NULL_B, B0 * CLAMP, np.maximum(B0 * CLAMP, NP.NULL_B))
    B = B0.copy()
    for _ in range(iters):
        w = MF.posteriors(scans, B) * (ns > 0)[:, None]
        num, den = (w * a2[:, None]).sum(0), (w * ns[:, None]).sum(0)
        Bn = np.sqrt(np.maximum(2.0 * (num / np.maximum(den, 1e-9) - 1.0), 0.0))
        B = np.sort(np.where(den > 1, np.clip(Bn, lo, hi), B))[::-1]
    return B


def free_levels(scans, M, em=True):
    """quantile levels (level m = the (1 - (m + 1/2) / M) quantile of the per-symbol amplitude), then em_near"""
    r, has = NP.sym_amp(scans)
    if has.sum() < 4 * M:
        return np.full(M, np.nan), False
    q = np.quantile(r[has], [1.0 - (m + 0.5) / M for m in range(M)])
    if q[0] < NP.NULL_B:
        return np.full(M, np.nan), False
    return (em_near(scans, q) if em else q), True


# ================================================================ decoding one recording under one variant
def decode(P, variant):
    feat = "tracked" if variant.startswith("tracked") else "frozen"
    S, M, lad, per = P["scans"][feat], P["M"], P["lad"], P["per"]
    top, ib = P["top"], P["idx_body"]
    free = "free" in variant
    rec = {}
    for j in top:
        bs = [S[j][k] for k in ib]
        if variant == "oracle (recording)" or variant == "oracle (frame)":
            rec[j] = (oracle(bs, P["lv"][ib], M), True)
        elif free:
            rec[j] = free_levels(bs, M)
        elif variant in ("simple threshold", "quantile levels"):
            rec[j] = free_levels(bs, M, em=False)
        else:
            rec[j] = NP.recording_levels(bs, lad, NP.EM_REC)
    frames, tot = [], dict(sym_err=0, sym=0, pre=0, code=0, info=0, bits=0, pkt_err=0, pkt=0)
    nodes = [max(top, key=lambda j: NP.spread_db(S[j][b0:b0 + nb])) for _, b0, nb in P["body"]]
    for f, (i, b0, nb) in enumerate(P["body"]):
        key, node = P["keys"][P["enc"][i]], nodes[f]
        scans = S[node][b0:b0 + nb]
        sent = P["lv"][b0:b0 + nb]
        B, ok = rec[node]
        if ok and variant == "blind + frame EM":
            B = NP.em(scans, B, 4)
        elif ok and variant == "oracle (frame)":
            B = oracle(scans, sent, M, fallback=B)
        elif ok and variant == "free + window":
            lo, hi = max(0, f - WINDOW), min(len(P["body"]), f + WINDOW + 1)
            win = [x for g in range(lo, hi) for x in S[node][P["body"][g][1]:P["body"][g][1] + P["body"][g][2]]]
            Bw, okw = free_levels(win, M)
            B = Bw if okw else B
        if not ok:
            post = np.full((nb, M), 1.0 / M)
        elif variant == "simple threshold":
            r, has = NP.sym_amp(scans)
            thr = 0.5 * (B[:-1] + B[1:])
            hard = np.searchsorted(-thr, -r)                        # level index: 0 above the first threshold ...
            post = np.full((nb, M), 0.002 / max(M - 1, 1))
            post[np.arange(nb), hard] = 0.998
            post[~has] = 1.0 / M
        else:
            post = MF.posteriors(scans, B)
        s = MF.state_soft(post, M)
        sent_st = P["states"][b0 * per:(b0 + nb) * per]
        dd = 2 * np.arctanh(np.clip(-s, -1 + 1e-12, 1 - 1e-12))
        pre, n_code, out = T.decode_frame(key, dd, P["u"][i])
        r0 = out[key]
        se = int(np.sum(post.argmax(1) != sent))
        frames.append(dict(f=f, t=float(P["tau"] + b0 * P["Ts"] * (1 + P["eps"])), node=P["names"][node], sym_err=se,
                           pre_err=int(pre), code_bits=int(n_code), info_err=int(r0["info_err"]),
                           crc_ok=bool(r0["crc_ok"]), levels=[float(b) for b in B],
                           state_err=int(np.sum((s > 0).astype(np.uint8) != sent_st))))
        tot["sym_err"] += se; tot["sym"] += nb; tot["pre"] += int(pre); tot["code"] += int(n_code)
        tot["info"] += int(r0["info_err"]); tot["bits"] += len(P["u"][i]); tot["pkt"] += 1
        tot["pkt_err"] += int(r0["info_err"] > 0)
    return dict(frames=frames, rec_levels={P["names"][j]: [float(x) for x in rec[j][0]] for j in top}, **tot)


# ================================================================ diagnostics
def diagnose(P):
    S, M, ib = P["scans"]["frozen"], P["M"], P["idx_body"]
    node = max(P["top"], key=lambda j: NP.spread_db([S[j][k] for k in ib]))
    bs = [S[node][k] for k in ib]
    sent = P["lv"][ib]
    r, has = NP.sym_amp(bs)
    B_or = oracle(bs, sent, M)
    B_bl, ok = NP.recording_levels(bs, P["lad"], NP.EM_REC)
    # separation of adjacent sent levels in the per-symbol amplitude: (difference of medians) / (sum of half-IQRs)
    sep = []
    for m in range(M - 1):
        a, b = r[has & (sent == m)], r[has & (sent == m + 1)]
        if len(a) > 5 and len(b) > 5:
            spread = 0.5 * (np.subtract(*np.percentile(a, [75, 25])) + np.subtract(*np.percentile(b, [75, 25])))
            sep.append(float((np.median(a) - np.median(b)) / max(spread, 1e-9)))
        else:
            sep.append(float("nan"))
    # per frame: each level's amplitude, and the frame's own best start offset
    tmpl_all = 10 ** (P["lad"][P["lv"]] / 20)
    lv_t, off, ft = [], [], []
    for i, b0, nb in P["body"]:
        sc = S[node][b0:b0 + nb]
        lv_t.append(oracle(sc, P["lv"][b0:b0 + nb], M, fallback=np.full(M, np.nan)))
        t0 = P["tau"] + b0 * P["Ts"] * (1 + P["eps"])
        sel = (P["t"] >= t0 - 0.2) & (P["t"] <= t0 + nb * P["Ts"] + 0.2)
        best = (-np.inf, 0.0)
        for o in np.arange(-0.04, 0.0401, 0.002):
            c = T.corr_states(T.sym_values(P["t"][sel], P["y"][sel], t0 + o, P["Ts"], P["eps"], nb), tmpl_all[b0:b0 + nb])
            if c > best[0]:
                best = (c, o)
        off.append(best[1] * 1e3)
        ft.append(t0)
    lv_t, off, ft = np.array(lv_t), np.array(off), np.array(ft)
    x = P["X"][:, node]
    med = float(np.median(x[P["lead"]]))
    base = P["feats"]["base"][node]
    during = (P["t"] >= ft[0]) & (P["t"] <= ft[-1] + P["body"][-1][2] * P["Ts"])
    dev = np.abs(x[during] - med)
    top_val = float(dev.max()) if len(dev) else 0.0
    drift = [float(np.nanmax(lv_t[:, m]) / max(np.nanmin(lv_t[:, m]), 1e-9)) if np.isfinite(lv_t[:, m]).any() else float("nan")
             for m in range(M)]
    return dict(node=P["names"][node], node_j=node, r=r, has=has, sent=sent, B_oracle=B_or, B_blind=B_bl, blind_ok=ok,
                sep=sep, lv_t=lv_t, frame_t=ft, frame_off_ms=off, base=base, base_t=P["t"], sigma=P["feats"]["sigma"][node],
                base_span=float(np.percentile(base[during], 99) - np.percentile(base[during], 1)) if during.any() else 0.0,
                raw_max=top_val, raw_p999=float(np.percentile(dev, 99.9)) if len(dev) else 0.0,
                at_max=int(np.sum(dev >= top_val - 0.5)) if len(dev) else 0, level_drift=drift,
                scans_per_symbol=float(np.mean([len(q) for q in bs])))


def figure(P, D, res, path):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    M = P["M"]
    t0 = D["frame_t"][0]
    fig = plt.figure(figsize=(13, 10))
    gs = fig.add_gridspec(5, 2, width_ratios=(1.15, 1.5), hspace=0.75, wspace=0.2)
    for ax in fig.axes:
        ax.remove()
    plt.rcParams.update({"font.size": 9, "axes.edgecolor": INK2, "axes.labelcolor": INK, "xtick.color": INK2,
                         "ytick.color": INK2, "axes.spines.top": False, "axes.spines.right": False})
    names = [f"level {m} sent" for m in range(M)]
    ax = fig.add_subplot(gs[0:3, 0])
    hi = np.percentile(D["r"][D["has"]], 99.5) * 1.05
    bins = np.linspace(0, hi, 70)
    for m in range(M):
        ax.hist(D["r"][D["has"] & (D["sent"] == m)], bins=bins, histtype="stepfilled", alpha=0.45,
                color=LEVEL_COLORS[m], edgecolor=LEVEL_COLORS[m], linewidth=1.0, label=names[m])
    for m in range(M):
        ax.axvline(D["B_blind"][m], color=INK, lw=1.4, label="blind decoder's level" if m == 0 else None)
        ax.axvline(D["B_oracle"][m], color=INK2, lw=1.2, ls=(0, (4, 2)), label="level from the sent symbols" if m == 0 else None)
    ax.set_xlabel(f"per-symbol amplitude on {D['node']} [noise sigma]"); ax.set_ylabel("symbols")
    ax.set_title("amplitude of each sent level", loc="left", fontsize=10, color=INK)
    ax.legend(frameon=False, fontsize=8)
    ax = fig.add_subplot(gs[3:5, 0])
    ax.axis("off")
    b = res["blind (original)"]
    lines = [f"{P['name']}", f"{P['meta']['modulation']}  {1 / P['Ts']:g} baud  M = {M}  {D['scans_per_symbol']:.1f} scans / symbol",
             f"timing r {P['r_time']:.2f}, delay {(P['tau'] - P['meta']['t_first']) * 1e3:.1f} ms, clock {P['eps'] * 1e6:+.0f} ppm",
             "", "levels [noise sigma], strongest first",
             "  blind:  " + "  ".join(f"{x:.0f}" for x in D["B_blind"]),
             "  sent:   " + "  ".join(f"{x:.0f}" for x in D["B_oracle"]),
             "adjacent-level separation: " + "  ".join(f"{x:.1f}" for x in D["sep"]),
             "level drift, max / min over the frames: " + "  ".join(f"{min(x, 99):.2f}" for x in D["level_drift"][:M - 1 if M == 4 else M]),
             f"baseline span {D['base_span']:.0f} counts ({D['base_span'] / D['sigma']:.0f} sigma)",
             f"largest raw excursion {D['raw_max']:.0f} counts ({D['at_max']} samples; 99.9 %: {D['raw_p999']:.0f})",
             "", "variant: SER / BER before FEC / BER after FEC / PER"]
    for v in VARIANTS:
        q = res[v]
        lines.append(f"  {v:19s} {q['sym_err'] / max(q['sym'], 1):6.1%} {q['pre'] / max(q['code'], 1):6.1%} "
                     f"{q['info'] / max(q['bits'], 1):6.1%}  {q['pkt_err']}/{q['pkt']}")
    ax.text(-0.12, 1, "\n".join(lines), va="top", ha="left", family="monospace", fontsize=7.4, color=INK)
    tt = D["frame_t"] - t0
    ax1 = fig.add_subplot(gs[0, 1])
    sel = (D["base_t"] >= t0 - 3) & (D["base_t"] <= D["frame_t"][-1] + 3)
    ax1.plot(D["base_t"][sel] - t0, D["base"][sel], color=INK2, lw=1.2)
    ax1.axhline(0, color=RULE, lw=0.8, zorder=0)
    ax1.set_ylabel("counts"); ax1.set_title(f"baseline of {D['node']} (2 s running median, lead level = 0)", loc="left", fontsize=10)
    ax2 = fig.add_subplot(gs[1:3, 1], sharex=ax1)
    for m in range(M):
        ax2.plot(tt, D["lv_t"][:, m], color=LEVEL_COLORS[m], lw=1.6, marker="o", ms=3, label=names[m])
        ax2.axhline(D["B_blind"][m], color=INK, lw=0.9, ls=(0, (1, 2)), label="blind decoder's level" if m == 0 else None)
    ax2.set_ylabel("amplitude [noise sigma]"); ax2.set_title("level amplitudes frame by frame (from the sent symbols)", loc="left", fontsize=10)
    ax2.legend(frameon=False, fontsize=7.5, ncol=M + 1, loc="lower left", bbox_to_anchor=(0, -0.2), borderaxespad=0)
    ax2.set_ylim(bottom=0)
    ax3 = fig.add_subplot(gs[3, 1], sharex=ax1)
    fr = b["frames"]
    ber = np.array([f["pre_err"] / max(f["code_bits"], 1) for f in fr]) * 100
    bad = np.array([f["info_err"] > 0 for f in fr])
    w = 0.8 * (np.median(np.diff(tt)) if len(tt) > 1 else 1.0)
    ax3.bar(tt[~bad], ber[~bad], width=w, color="#86b6ef", label="frame decoded")
    ax3.bar(tt[bad], ber[bad], width=w, color="#e34948", label="frame wrong after FEC")
    ax3.set_ylabel("BER before FEC [%]"); ax3.set_title("blind decoder, frame by frame", loc="left", fontsize=10)
    ax3.legend(frameon=False, fontsize=7.5, ncol=2, loc="lower right", bbox_to_anchor=(1, 1.0), borderaxespad=0)
    ax4 = fig.add_subplot(gs[4, 1], sharex=ax1)
    ax4.plot(tt, D["frame_off_ms"], color=INK2, lw=1.2, marker="o", ms=3)
    ax4.axhline(0, color=RULE, lw=0.8, zorder=0)
    ax4.set_ylim(-42, 42); ax4.set_ylabel("ms"); ax4.set_xlabel("time from the first frame [s]")
    ax4.set_title("each frame's own best start, relative to the recording's timing", loc="left", fontsize=10)
    for a_ in (ax1, ax2, ax3):
        plt.setp(a_.get_xticklabels(), visible=False)
    fig.savefig(path, dpi=110, bbox_inches="tight", facecolor="#fcfcfb")
    plt.close(fig)


def levels_overview(items, path, title):
    """one panel per recording of a scheme: the amplitude distribution of each sent level, blind and true levels"""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    items = sorted(items, key=lambda x: (1 / x[0]["Ts"], x[0]["name"]))
    n = len(items)
    cols = 2 if n > 1 else 1
    rows = -(-n // cols)
    fig, axes = plt.subplots(rows, cols, figsize=(5.2 * cols, 2.2 * rows + 0.6), squeeze=False)
    for ax in axes.ravel()[n:]:
        ax.axis("off")
    for k, (P, D, res) in enumerate(items):
        ax = axes.ravel()[k]
        M = P["M"]
        hi = np.percentile(D["r"][D["has"]], 99.5) * 1.05
        bins = np.linspace(0, hi, 60)
        for m in range(M):
            ax.hist(D["r"][D["has"] & (D["sent"] == m)], bins=bins, histtype="stepfilled", alpha=0.45,
                    color=LEVEL_COLORS[m], edgecolor=LEVEL_COLORS[m], lw=0.8, label=f"level {m} sent" if k == 0 else None)
            ax.axvline(D["B_blind"][m], color=INK, lw=1.2, label="blind decoder's level" if (k == 0 and m == 0) else None)
            ax.axvline(D["B_oracle"][m], color=INK2, lw=1.0, ls=(0, (4, 2)),
                       label="level from the sent symbols" if (k == 0 and m == 0) else None)
        b = res["blind (original)"]
        ax.set_title(f"{1 / P['Ts'] * P['per']:g} bit/s  chunk {P['meta'].get('chunk', '?')}   blind: SER "
                     f"{b['sym_err'] / max(b['sym'], 1):.0%}, {b['pkt_err']}/{b['pkt']} packets wrong", loc="left", fontsize=8.5)
        for sp in ("top", "right"):
            ax.spines[sp].set_visible(False)
        ax.tick_params(labelsize=7.5)
    axes.ravel()[0].legend(frameon=False, fontsize=7)
    fig.supxlabel("per-symbol amplitude on the best node [noise sigma]", fontsize=9)
    fig.suptitle(title, fontsize=10, x=0.01, ha="left")
    fig.tight_layout()
    fig.savefig(path, dpi=110, facecolor="#fcfcfb")
    plt.close(fig)


# ================================================================ main
def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("runs", nargs="+", help="run folders (globs ok)")
    ap.add_argument("--label", default="diag")
    ap.add_argument("--out")
    ap.add_argument("--no-figures", action="store_true")
    a = ap.parse_args()
    dirs = sorted({d for p in a.runs for d in glob.glob(p) if os.path.exists(os.path.join(d, "tx_seq.npz"))})
    if not dirs:
        raise SystemExit("no run folders found")
    out = a.out or os.path.join(HERE, "data_maxtouch", f"askdiag_{a.label}_{datetime.datetime.now():%Y%m%d_%H%M%S}")
    os.makedirs(out, exist_ok=True)
    rows, drows, by_scheme = [], [], {}
    for d in dirs:
        P = prepare(d)
        mod, br = P["meta"]["modulation"], P["per"] / P["Ts"]
        res = {v: decode(P, v) for v in VARIANTS}
        D = diagnose(P)
        official = os.path.join(d, "result_nopre.json")
        note = ""
        if os.path.exists(official):
            o = json.load(open(official))
            same = o["symbol_errors"] == res["blind (original)"]["sym_err"]
            note = "" if same else f"  (!! stored result has {o['symbol_errors']} symbol errors)"
        b = res["blind (original)"]
        print(f"{P['name'][-44:]:44s} {mod:5s} {br:4.0f} bit/s  r {P['r_time']:.2f}  blind SER {b['sym_err'] / b['sym']:6.1%} "
              f"PER {b['pkt_err']:2d}/{b['pkt']}  | oracle PER {res['oracle (recording)']['pkt_err']:2d}  quantile "
              f"{res['quantile levels']['pkt_err']:2d}  free {res['free levels']['pkt_err']:2d}  simple "
              f"{res['simple threshold']['pkt_err']:2d}{note}", flush=True)
        for v in VARIANTS:
            q = res[v]
            rows.append(dict(run=P["name"], scheme=mod, bit_rate=br, chunk=P["meta"].get("chunk"), variant=v,
                             symbols=q["sym"], symbol_err=q["sym_err"], ser=q["sym_err"] / max(q["sym"], 1),
                             code_bits=q["code"], pre_err=q["pre"], ber_before_fec=q["pre"] / max(q["code"], 1),
                             info_bits=q["bits"], info_err=q["info"], ber_after_fec=q["info"] / max(q["bits"], 1),
                             packets=q["pkt"], packet_err=q["pkt_err"], per=q["pkt_err"] / max(q["pkt"], 1)))
        drows.append(dict(run=P["name"], scheme=mod, bit_rate=br, chunk=P["meta"].get("chunk"), node=D["node"],
                          timing_r=P["r_time"], delay_ms=(P["tau"] - P["meta"]["t_first"]) * 1e3, clock_ppm=P["eps"] * 1e6,
                          frame_offset_ms_min=float(D["frame_off_ms"].min()), frame_offset_ms_max=float(D["frame_off_ms"].max()),
                          scans_per_symbol=D["scans_per_symbol"], noise_sigma_counts=D["sigma"],
                          levels_blind=" ".join(f"{x:.1f}" for x in D["B_blind"]),
                          levels_sent=" ".join(f"{x:.1f}" for x in D["B_oracle"]),
                          level_ratio_db_sent=" ".join(f"{20 * np.log10(max(x, 1e-9) / max(D['B_oracle'][0], 1e-9)):.1f}" for x in D["B_oracle"]),
                          ladder_db_nominal=" ".join(f"{x:g}" for x in P["lad"]),
                          separation=" ".join(f"{x:.2f}" for x in D["sep"]),
                          level_drift=" ".join(f"{x:.2f}" for x in D["level_drift"]),
                          baseline_span_counts=D["base_span"], raw_max_counts=D["raw_max"], raw_p999_counts=D["raw_p999"],
                          samples_at_max=D["at_max"]))
        by_scheme.setdefault(mod, []).append((P, D, res))
        if not a.no_figures:
            figure(P, D, res, os.path.join(out, f"{P['name']}.png"))
    for mod, items in by_scheme.items():
        if not a.no_figures:
            levels_overview(items, os.path.join(out, f"levels_{mod}.png"),
                            f"{mod}: amplitude of each sent level, per recording ({a.label})")
    for name, rr in (("results.csv", rows), ("diag.csv", drows)):
        with open(os.path.join(out, name), "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(rr[0].keys())); w.writeheader(); w.writerows(rr)
    summ = []
    for mod in dict.fromkeys(r["scheme"] for r in rows):
        for br in sorted({r["bit_rate"] for r in rows if r["scheme"] == mod}):
            for v in VARIANTS:
                s = [r for r in rows if r["scheme"] == mod and r["bit_rate"] == br and r["variant"] == v]
                tot = lambda k: sum(r[k] for r in s)
                summ.append(dict(scheme=mod, bit_rate=br, variant=v, recordings=len(s),
                                 ser=tot("symbol_err") / max(tot("symbols"), 1),
                                 ber_before_fec=tot("pre_err") / max(tot("code_bits"), 1),
                                 ber_after_fec=tot("info_err") / max(tot("info_bits"), 1),
                                 packet_err=tot("packet_err"), packets=tot("packets"),
                                 per=tot("packet_err") / max(tot("packets"), 1)))
    with open(os.path.join(out, "summary.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(summ[0].keys())); w.writeheader(); w.writerows(summ)
    json.dump(dict(runs=[os.path.basename(os.path.normpath(d)) for d in dirs], variants=VARIANTS, summary=summ,
                   blind_rules_sha=NP.RULES_SHA), open(os.path.join(out, "summary.json"), "w"), indent=1)
    print("\npacket errors (of the packets sent), per scheme and bit rate:")
    print(f"{'':16s}" + "".join(f"{v[:16]:>17s}" for v in VARIANTS))
    for mod in dict.fromkeys(r["scheme"] for r in summ):
        for br in sorted({r["bit_rate"] for r in summ if r["scheme"] == mod}):
            cells = [next(r for r in summ if r["scheme"] == mod and r["bit_rate"] == br and r["variant"] == v) for v in VARIANTS]
            print(f"{mod:5s}{br:4.0f} bit/s  " + "".join(f"{c['packet_err']:>10d}/{c['packets']:<6d}" for c in cells))
    print(f"\nSaved {os.path.relpath(out, HERE)}/ (results.csv, summary.csv, diag.csv, figures)")


if __name__ == "__main__":
    main()
