#!/usr/bin/env python3
"""
The blind decoders side by side on exactly the same recordings (2026-11-25):

  frozen    decode_trx_nopre (trx-nopre-1), as it is
  new       decode_trx_nopre2 (trx-nopre-2): signal-dependent noise, levels from the data, off level free
  k-means   the simple reference: 1-D k-means (M clusters, started at the quantile levels) on the per-symbol
            amplitude r, each symbol to its nearest centre, hard decisions into the trx decoder. No likelihood.

All three use the same symbol timing and the same node per frame (decode_trx_nopre N1 / N5), so only the level
estimate and the decision rule differ. Per recording and per bit rate: SER (symbol error rate), raw BER (code bits
before FEC), post-FEC BER (info bits), PER (packets with any info bit wrong).

   python nopre2_compare.py run data_maxtouch/stent_trx_<label>_*  [--label NAME] [--out DIR]
   python nopre2_compare.py synth [--out DIR]     stress simulations: strong signal, amplitude fluctuation, level
                                                  ratios away from the nominal ladder - what trx-nopre-1 cannot do
   python nopre2_compare.py all [RUNS ...] [--label all] [--jobs 18]
        (2026-11-29, at the freeze of trx-nopre-2) EVERY recording with a sent sequence - default
        data_maxtouch/stent_trx_* - OOK, 2-ASK, 4-ASK, two-tone FSK, 4-FSK, whatever the frame type:
          old          trx-nopre-1's rules (decode_trx_nopre N3 - N6, its own functions called)
          N4 fix only  trx-nopre-1 with ONE change to N4: the weakest level starts at the data's own bottom quantile
                       (the (1 / 2M) quantile of r) and may go down to 0 and up to max(2 x start, 5 sigma) - it is no
                       longer tied to the nominal ladder. Everything else (nominal ladder for the other levels, the
                       noise model) as trx-nopre-1. A reference, not a decoder file.
          new          decode_trx_nopre2.decode_run (trx-nopre-2, frozen), called as it is
          k-means      as above
        Frames that are not bpsk-mapped (the differential 'none' / 'none_full' frames of the stent_trx_ber sessions)
        are skipped by every decoder alike (trx-nopre-2 rule P2; trx-nopre-1 refuses such a recording, so its rules
        are applied here to the same frames). Left out and listed in excluded.csv: recordings without a frame start
        and recordings that ended before the planned stream did (stopped by hand).
        Output: recordings.csv (recording x decoder), schemes.csv (scheme x set-up x decoder), bitrates.csv,
        strength.csv (scheme x top-level range x decoder: weak to strong signals), excluded.csv, summary.json, table.txt.
Output: data_maxtouch/nopre2cmp_<label>_<time>/ recordings.csv, bitrates.csv, summary.json. Run folders are only
read; the stored results of the other decoders are compared against, never written.

FROZEN_SHA below = the hash of decode_trx_nopre2.py at its freeze; every command refuses to run if the file differs.
"""
from __future__ import annotations

import os
os.environ.setdefault("OMP_NUM_THREADS", "1")              # 'all' runs one process per core
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
import argparse
import collections
import csv
import datetime
import glob
import json
import sys
import tempfile
import types

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import ask_diag as AD                           # noqa: E402  (prepare + the frozen decoder on prepared data)
import decode_trx_nopre2 as N2                  # noqa: E402

NP1, MF, T = AD.NP, AD.MF, AD.T
DECODERS = ("frozen", "new", "k-means")
FROZEN_SHA = "baeac5b50c53"                     # decode_trx_nopre2.py, trx-nopre-2 as frozen on 2026-11-29
OLD_SHA = "a0827fd5c9c0"                        # decode_trx_nopre.py, trx-nopre-1 (frozen 2026-11-24)
if N2.RULES_SHA != FROZEN_SHA or not N2.FROZEN:
    raise SystemExit(f"decode_trx_nopre2.py is not the frozen file (hash {N2.RULES_SHA}, frozen {FROZEN_SHA})")
if NP1.RULES_SHA != OLD_SHA:
    raise SystemExit(f"decode_trx_nopre.py is not the frozen file (hash {NP1.RULES_SHA}, frozen {OLD_SHA})")


def kmeans_levels(scans, M, iters=30):
    r, has = NP1.sym_amp(scans)
    if has.sum() < 4 * M:
        return np.full(M, np.nan), False
    c = np.quantile(r[has], [1.0 - (m + 0.5) / M for m in range(M)])
    if c[0] < NP1.NULL_B:
        return np.full(M, np.nan), False
    x = r[has]
    for _ in range(iters):
        lab = np.argmin(np.abs(x[:, None] - c[None, :]), axis=1)
        new = np.array([x[lab == m].mean() if np.any(lab == m) else c[m] for m in range(M)])
        if np.allclose(new, c):
            break
        c = new
    return np.sort(c)[::-1], True


def decode_kmeans(P):
    S, M, per = P["scans"]["frozen"], P["M"], P["per"]
    ib = P["idx_body"]
    rec = {j: kmeans_levels([S[j][k] for k in ib], M) for j in P["top"]}
    tot = dict(sym_err=0, sym=0, pre=0, code=0, info=0, bits=0, pkt_err=0, pkt=0)
    for i, b0, nb in P["body"]:
        key = P["keys"][P["enc"][i]]
        node = max(P["top"], key=lambda j: NP1.spread_db(S[j][b0:b0 + nb]))
        scans = S[node][b0:b0 + nb]
        C, ok = rec[node]
        post = np.full((nb, M), 1.0 / M)
        if ok:
            r, has = NP1.sym_amp(scans)
            hard = np.argmin(np.abs(r[:, None] - C[None, :]), axis=1)
            post = np.full((nb, M), 0.002 / max(M - 1, 1))
            post[np.arange(nb), hard] = 0.998
            post[~has] = 1.0 / M
        s = MF.state_soft(post, M)
        dd = 2 * np.arctanh(np.clip(-s, -1 + 1e-12, 1 - 1e-12))
        pre, n_code, out = T.decode_frame(key, dd, P["u"][i])
        tot["sym_err"] += int(np.sum(post.argmax(1) != P["lv"][b0:b0 + nb])); tot["sym"] += nb
        tot["pre"] += int(pre); tot["code"] += int(n_code)
        tot["info"] += int(out[key]["info_err"]); tot["bits"] += len(P["u"][i])
        tot["pkt"] += 1; tot["pkt_err"] += int(out[key]["info_err"] > 0)
    return tot


def new_totals(r):
    fr = r["frames"]
    return dict(sym_err=r["symbol_errors"], sym=r["symbols_decoded"], pre=sum(f["pre_err"] for f in fr),
                code=sum(f["code_bits"] for f in fr), info=sum(f["decoders"][f["frame"]]["info_err"] for f in fr),
                bits=sum(AD.NP.TV2.N_INFO for _ in fr), pkt=len(fr),
                pkt_err=sum(f["decoders"][f["frame"]]["info_err"] > 0 for f in fr))


def compare(dirs, out, label):
    os.makedirs(out, exist_ok=True)
    rows = []
    for d in dirs:
        P = AD.prepare(d)
        mod, br = P["meta"]["modulation"], P["per"] / P["Ts"]
        f1 = AD.decode(P, "blind (original)")
        r2 = N2.decode_run(d)
        res = dict(zip(DECODERS, (f1, new_totals(r2), decode_kmeans(P))))
        stored = os.path.join(d, "result_nopre.json")
        note = ""
        if os.path.exists(stored) and json.load(open(stored))["symbol_errors"] != f1["sym_err"]:
            note = "  (!! differs from the stored frozen result)"
        nd = max(r2["kappa"], key=lambda k: sum(f["node"] == k for f in r2["frames"]))
        print(f"{P['name'][-40:]:40s} {mod:5s}{br:4.0f} bit/s  packets wrong  frozen {f1['pkt_err']:2d}  new "
              f"{res['new']['pkt_err']:2d}  k-means {res['k-means']['pkt_err']:2d}  of {f1['pkt']}   SER {f1['sym_err'] / f1['sym']:6.1%} "
              f"{res['new']['sym_err'] / res['new']['sym']:6.1%} {res['k-means']['sym_err'] / res['k-means']['sym']:6.1%}"
              f"   kappa {r2['kappa'][nd]:g}{note}", flush=True)
        for k in DECODERS:
            q = res[k]
            rows.append(dict(run=P["name"], scheme=mod, bit_rate=round(br, 3), chunk=P["meta"].get("chunk"), decoder=k,
                             symbols=q["sym"], symbol_err=q["sym_err"], ser=q["sym_err"] / max(q["sym"], 1),
                             code_bits=q["code"], raw_bit_err=q["pre"], raw_ber=q["pre"] / max(q["code"], 1),
                             info_bits=q["bits"], info_bit_err=q["info"], post_fec_ber=q["info"] / max(q["bits"], 1),
                             packets=q["pkt"], packet_err=q["pkt_err"], per=q["pkt_err"] / max(q["pkt"], 1),
                             timing_r=P["r_time"], new_kappa=r2["kappa"][nd],
                             new_levels=" ".join(f"{x:.1f}" for x in r2["recording_levels"][nd])))
    summ = []
    for mod in dict.fromkeys(r["scheme"] for r in rows):
        for br in sorted({r["bit_rate"] for r in rows if r["scheme"] == mod}):
            for k in DECODERS:
                s = [r for r in rows if r["scheme"] == mod and r["bit_rate"] == br and r["decoder"] == k]
                tot = lambda key: sum(r[key] for r in s)
                summ.append(dict(scheme=mod, bit_rate=br, decoder=k, recordings=len(s),
                                 ser=tot("symbol_err") / max(tot("symbols"), 1),
                                 raw_ber=tot("raw_bit_err") / max(tot("code_bits"), 1),
                                 post_fec_ber=tot("info_bit_err") / max(tot("info_bits"), 1),
                                 packet_err=tot("packet_err"), packets=tot("packets"),
                                 per=tot("packet_err") / max(tot("packets"), 1)))
    for name, rr in (("recordings.csv", rows), ("bitrates.csv", summ)):
        with open(os.path.join(out, name), "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(rr[0].keys())); w.writeheader(); w.writerows(rr)
    json.dump(dict(label=label, runs=[os.path.basename(os.path.normpath(d)) for d in dirs], frozen_rules_sha=NP1.RULES_SHA,
                   new_version=N2.VERSION, new_frozen=N2.FROZEN, new_rules_sha=N2.RULES_SHA, bitrates=summ),
              open(os.path.join(out, "summary.json"), "w"), indent=1)
    print(f"\n{'':18s}" + "".join(f"{k + ': SER   raw BER  post-FEC BER   PER':>46s}" for k in DECODERS))
    for mod in dict.fromkeys(r["scheme"] for r in summ):
        for br in sorted({r["bit_rate"] for r in summ if r["scheme"] == mod}):
            c = [next(r for r in summ if r["scheme"] == mod and r["bit_rate"] == br and r["decoder"] == k) for k in DECODERS]
            print(f"{mod:5s}{br:4.0f} bit/s   " + "".join(
                f"{q['ser']:13.2%} {q['raw_ber']:9.2%} {q['post_fec_ber']:10.2%} {q['packet_err']:6d}/{q['packets']:<5d}" for q in c))
    tot = {k: (sum(r["packet_err"] for r in summ if r["decoder"] == k), sum(r["packets"] for r in summ if r["decoder"] == k))
           for k in DECODERS}
    print("all recordings:    " + "   ".join(f"{k} {a}/{b} packets wrong" for k, (a, b) in tot.items()))
    print(f"Saved {os.path.relpath(out, HERE)}/ (recordings.csv, bitrates.csv, summary.json)")
    return summ


# ================================================================ stress simulations
def synth_capture(plan, lv, rng, A, sigma, kappa, lad_db, comp, fps=125.0, ny=28, delay=0.012):
    """panel-like scans: random carrier phase per scan, level per symbol from lad_db, per-scan amplitude fluctuation
    kappa (multiplicative), soft compression x -> x / (1 + |x| / comp) of the panel reading (comp = None: linear)"""
    lead, Ts, n = 4.0, plan["sym_us"] / 1e6, len(lv)
    t_prompt = 3_000_000.0
    t_first = t_prompt + 0.5
    t = np.arange(t_prompt - lead, t_first + n * Ts + 2.0, 1 / fps) + rng.normal(0, 0.0008, 1)[0]
    t = t[rng.random(len(t)) >= 0.02]
    k = np.floor((t - t_first - delay) / Ts).astype(int)
    on = (k >= 0) & (k < n)
    amp = np.zeros(len(t))
    amp[on] = A * 10 ** (np.asarray(lad_db)[lv[k[on]]] / 20)
    amp *= 1 + kappa * rng.normal(0, 1, len(t))
    sig = amp * np.sqrt(2) * np.cos(rng.uniform(0, 2 * np.pi, len(t)))
    X = rng.normal(0, sigma, (len(t), ny))
    X[:, 2:5] += sig[:, None] * np.array([0.5, 1.0, 0.8])
    if comp:
        X = X / (1 + np.abs(X) / comp)
    meta = dict(mode="trx_ber", plan=plan, y0=0, ny=ny, patch=None, t_prompt=t_prompt, t_first=t_first)
    return t, np.round(np.clip(X, -32767, 32767)).astype(np.int16), meta


CASES = (("as the earlier simulations", dict(A=1500.0, kappa=0.0, true4=(0, -3.5, -9.5, -200), comp=None)),
         ("strong signal (x8)", dict(A=12000.0, kappa=0.0, true4=(0, -3.5, -9.5, -200), comp=None)),
         ("8 % amplitude fluctuation", dict(A=1500.0, kappa=0.08, true4=(0, -3.5, -9.5, -200), comp=None)),
         ("level ratios 0 / -2 / -6 dB", dict(A=1500.0, kappa=0.05, true4=(0, -2.0, -6.0, -200), comp=None)),
         ("strong, fluctuating, panel compresses", dict(A=12000.0, kappa=0.08, true4=(0, -3.5, -9.5, -200), comp=20000.0)))


def synth(a):
    import ask_trx_ber as ATB
    root = a.out or tempfile.mkdtemp(prefix="nopre2_synth_")
    rng = np.random.default_rng(20261125)
    ns = types.SimpleNamespace(bitrates="20,50", schemes=["ook", "ask2", "ask4"], send=ATB.I2O.KEY_NP, rounds=20, seed=1027,
                               carrier=ATB.CARRIER, ask2_index=2, ladder_db=[0.0, -3.5, -9.5, -40.0], levels_file=None)
    ATB.frame_mode(ATB.B.send_list(ns))
    runs = ATB.plan_all(ns)
    overall = {}
    for ci, (title, c) in enumerate(CASES):
        dirs = []
        for r in runs:
            _, plan = ATB.schedule(r["mod"], r["rate"], r["seq"]["phase"], ATB.ber_args(ns))
            M = 4 if r["mod"] == "ask4" else 2
            lv = MF.levels_of_states(r["seq"]["phase"], M)
            true = c["true4"] if M == 4 else ((c["true4"][0], c["true4"][3]) if r["mod"] == "ook" else (c["true4"][0], c["true4"][2]))
            t, X, meta = synth_capture(plan, lv, rng, c["A"], 4.0, c["kappa"], true, c["comp"])
            meta.update(modulation=r["mod"], send=r["seq"]["keys"], chunk=r["chunk"], frame_index0=int(r["seq"]["frame_index0"]),
                        args=dict(synthetic=True, case=title))
            d = os.path.join(root, f"case{ci}", f"SIM_{r['mod']}_{r['bit_rate']:g}bps_c{r['chunk']}")
            ATB.R.save(d, t, X, meta)
            ATB.B.save_seq(d, r["seq"])
            dirs.append(d)
        print(f"\n===== simulated: {title}")
        summ = compare(dirs, os.path.join(root, f"case{ci}_compare"), title)
        overall[title] = {k: sum(r["packet_err"] for r in summ if r["decoder"] == k) for k in DECODERS}
        overall[title]["packets"] = sum(r["packets"] for r in summ if r["decoder"] == "new")
    print("\npackets wrong per simulated case (frozen / new / k-means, of the packets sent):")
    for title, v in overall.items():
        print(f"  {title:40s} {v['frozen']:4d} {v['new']:4d} {v['k-means']:4d}   of {v['packets']}")
    print(f"[{root}]")


# ================================================================ all recordings, old vs new (2026-11-29)
ALL = ("old", "N4 fix only", "new", "k-means")
SCHEME = dict(ook="OOK", ask2="2-ASK", ask4="4-ASK", fsk="FSK (two tones)", fsk4="4-FSK")
SETUPS = ("direct contact, MSP430 board", "direct contact, Teensy", "agar phantom", "through body",
          "touch-triggered (touch_ber)")
STRENGTH = ((0, 5, "no signal (< 5)"), (5, 50, "5 - 50"), (50, 300, "50 - 300"), (300, 1000, "300 - 1000"),
            (1000, 1e12, "> 1000"))
TOT = ("sym_err", "sym", "pre", "code", "info", "bits", "pkt_err", "pkt")


def setup_of(meta, name):
    a = meta.get("args", {}) or {}
    c = f"{a.get('condition') or ''} {name}"
    if "msp" in str(meta["plan"].get("board", "")):
        return SETUPS[0]
    if (a.get("condition") or "") == "phantom":
        return SETUPS[4]
    if "agar" in c:
        return SETUPS[2]
    return SETUPS[1] if "direct" in c else SETUPS[3]


def prepare_any(d):
    """ask_diag.prepare for any recording: frames the blind decoders cannot map are skipped (trx-nopre-2 P2)"""
    meta = json.load(open(os.path.join(d, "meta.json")))
    if meta.get("t_first") is None:
        return None, "no frame start in the recording"
    z = np.load(os.path.join(d, "capture.npz"))
    t, X = z["t"].astype(float), z["X"].astype(float)
    sq = np.load(os.path.join(d, "tx_seq.npz"))
    keys = [str(k) for k in sq["keys"]]
    AD.I2O.use(bool(set(keys) & set(AD.I2O.KEYS)))
    enc, start, length = sq["enc"], sq["start"], sq["length"]
    u = np.unpackbits(sq["u"], axis=1)[:, :NP1.TV2.N_INFO]
    states = np.unpackbits(sq["phase"])[:int(sq["n_phase"])].astype(np.uint8)
    lad = np.asarray(MF.ladder(meta), float)
    M = len(lad)
    per = 2 if M == 4 else 1
    lv = MF.levels_of_states(states, M)
    n, Ts = len(lv), meta["plan"]["sym_us"] / 1e6
    top, y, lead = T.front(dict(meta, modulation="fsk"), t, X)
    tau, eps, r_time = T.timing_keyed(t, y, meta["t_first"], Ts, 10 ** (lad[lv] / 20))
    if t[-1] < tau + n * Ts * (1 + eps):
        return None, f"recording ended early ({(t[-1] - tau) / (n * Ts):.0%} of the planned stream)"
    scans = {j: MF.symbol_scans(t, MF.scan_feature(X, j, lead), tau, Ts, eps, n) for j in top}
    body, skipped = [], 0
    for i in range(len(enc)):
        s0, L = int(start[i]), int(length[i])
        nsync, pair, mapping, _ = T.frame_layout(keys[enc[i]])
        if pair or mapping != "bpsk" or s0 % per or L % per or nsync % per:
            skipped += 1
            continue
        if (s0 + L) // per <= n:
            body.append((i, (s0 + nsync) // per, (L - nsync) // per))
    if not body:
        return None, "no bpsk-mapped frame"
    in_body = np.zeros(n, bool)
    for _, b0, nb in body:
        in_body[b0:b0 + nb] = True
    return dict(d=d, name=os.path.basename(os.path.normpath(d)), meta=meta, keys=keys, enc=enc, u=u, M=M, lad=lad,
                per=per, lv=lv, Ts=Ts, top=top, r_time=r_time, scans=dict(frozen=scans), body=body,
                idx_body=np.where(in_body)[0], skipped=skipped), None


def levels_n4fix(scans, lad):
    """decode_trx_nopre.recording_levels (N4) with one change: the weakest level from the data, free downwards"""
    M = len(lad)
    r, has = NP1.sym_amp(scans)
    if has.sum() < 4 * M:
        return np.full(M, np.nan), False
    top = float(np.quantile(r[has], 1.0 - 0.5 / M))
    if top < NP1.NULL_B:
        return np.full(M, np.nan), False
    B0 = 10 ** (np.asarray(lad, float) / 20) * top
    B0[-1] = float(np.quantile(r[has], 0.5 / M))
    B0 = np.sort(B0)[::-1]
    ns = np.array([len(x) for x in scans], float)
    a2 = np.array([float(np.sum(x ** 2)) for x in scans])
    lo, hi = B0 / 2, 2 * B0
    lo[-1], hi[-1] = 0.0, max(2 * B0[-1], NP1.NULL_B)
    B = B0.copy()
    for _ in range(NP1.EM_REC):
        w = MF.posteriors(scans, B) * (ns > 0)[:, None]
        num, den = (w * a2[:, None]).sum(0), (w * ns[:, None]).sum(0)
        Bn = np.sqrt(np.maximum(2.0 * (num / np.maximum(den, 1e-9) - 1.0), 0.0))
        B = np.sort(np.where(den > 1, np.clip(Bn, lo, hi), B))[::-1]
    return B, True


def decode_levels(P, level_fn):
    """trx-nopre-1's N5 / N6 with the recording levels of level_fn(body scans, ladder)"""
    S, M = P["scans"]["frozen"], P["M"]
    rec = {j: level_fn([S[j][k] for k in P["idx_body"]], P["lad"]) for j in P["top"]}
    tot = dict.fromkeys(TOT, 0)
    for i, b0, nb in P["body"]:
        key = P["keys"][P["enc"][i]]
        node = max(P["top"], key=lambda j: NP1.spread_db(S[j][b0:b0 + nb]))
        scans = S[node][b0:b0 + nb]
        B, ok = rec[node]
        post = MF.posteriors(scans, B) if ok else np.full((nb, M), 1.0 / M)
        s = MF.state_soft(post, M)
        dd = 2 * np.arctanh(np.clip(-s, -1 + 1e-12, 1 - 1e-12))
        pre, n_code, out = T.decode_frame(key, dd, P["u"][i])
        tot["sym_err"] += int(np.sum(post.argmax(1) != P["lv"][b0:b0 + nb])); tot["sym"] += nb
        tot["pre"] += int(pre); tot["code"] += int(n_code)
        tot["info"] += int(out[key]["info_err"]); tot["bits"] += len(P["u"][i])
        tot["pkt"] += 1; tot["pkt_err"] += int(out[key]["info_err"] > 0)
    return tot


def new_totals_any(r):
    fr = r["frames"]
    return dict(sym_err=r["symbol_errors"], sym=r["symbols_decoded"], pre=sum(f["pre_err"] for f in fr),
                code=sum(f["code_bits"] for f in fr), info=sum(f["decoders"][f["frame"]]["info_err"] for f in fr),
                bits=sum(NP1.TV2.N_INFO for _ in fr), pkt=len(fr),
                pkt_err=sum(f["decoders"][f["frame"]]["info_err"] > 0 for f in fr))


def one_recording(d):
    try:
        P, why = prepare_any(d)
        if P is None:
            return dict(run=os.path.basename(os.path.normpath(d)), excluded=why)
        r2 = N2.decode_run(d)                                           # the frozen decoder, as it is
        res = {"old": decode_levels(P, lambda sc, lad: NP1.recording_levels(sc, lad, NP1.EM_REC)),
               "N4 fix only": decode_levels(P, levels_n4fix), "new": new_totals_any(r2), "k-means": decode_kmeans(P)}
        if len({(q["sym"], q["pkt"]) for q in res.values()}) != 1 or r2["frames_skipped"] != P["skipped"]:
            return dict(run=P["name"], excluded="decoders disagree on the frames (bug)")
        nd = max(r2["kappa"], key=lambda k: sum(f["node"] == k for f in r2["frames"]))
        stored = os.path.join(d, "result_nopre.json")
        a = P["meta"].get("args", {}) or {}
        return dict(run=P["name"], scheme=SCHEME[P["meta"]["modulation"]], setup=setup_of(P["meta"], P["name"]),
                    bit_rate=round(P["per"] / P["Ts"], 1), condition=a.get("condition"), current_ma=a.get("current_ma"),
                    frames=",".join(P["keys"]), frames_skipped=P["skipped"], timing_r=P["r_time"],
                    top_level=float(r2["recording_levels"][nd][0]), new_levels=r2["recording_levels"][nd],
                    new_kappa=r2["kappa"][nd],
                    stored_old=(json.load(open(stored))["symbol_errors"] if os.path.exists(stored) else None), res=res)
    except Exception as e:                                              # noqa: BLE001  (reported, not hidden)
        return dict(run=os.path.basename(os.path.normpath(d)), excluded=f"error: {e!r}")


def _sum(rows, k):
    t = collections.Counter()
    for r in rows:
        for key in TOT:
            t[key] += r["res"][k][key]
    return dict(recordings=len(rows), symbols=t["sym"], symbol_err=t["sym_err"], ser=t["sym_err"] / max(t["sym"], 1),
                code_bits=t["code"], raw_bit_err=t["pre"], raw_ber=t["pre"] / max(t["code"], 1), info_bits=t["bits"],
                info_bit_err=t["info"], post_fec_ber=t["info"] / max(t["bits"], 1), packets=t["pkt"],
                packet_err=t["pkt_err"], per=t["pkt_err"] / max(t["pkt"], 1))


def compare_all(dirs, out, label, jobs):
    from multiprocessing import Pool
    os.makedirs(out, exist_ok=True)
    with Pool(jobs) as pool:
        got = pool.map(one_recording, dirs, chunksize=1)
    rows = [g for g in got if "excluded" not in g]
    excl = [g for g in got if "excluded" in g]
    lines = []
    say = lambda x="": (print(x, flush=True), lines.append(x))
    say(f"old = trx-nopre-1 ({NP1.RULES_SHA})   new = {N2.VERSION} ({N2.RULES_SHA}, frozen {N2.FROZEN_AT})")
    say(f"{len(rows)} recordings compared, {len(excl)} left out (excluded.csv)")
    chk = [r for r in rows if r["stored_old"] is not None]
    bad = [r["run"] for r in chk if r["stored_old"] != r["res"]["old"]["sym_err"]]
    say(f"stored trx-nopre-1 results (result_nopre.json) reproduced by 'old': {len(chk) - len(bad)} of {len(chk)}"
        + (f"   !! differ: {bad}" if bad else ""))
    flat = []
    for r in rows:
        for k in ALL:
            q = _sum([r], k)
            flat.append(dict(run=r["run"], scheme=r["scheme"], setup=r["setup"], bit_rate=r["bit_rate"],
                             condition=r["condition"], current_ma=r["current_ma"], frames=r["frames"],
                             frames_skipped=r["frames_skipped"], timing_r=round(r["timing_r"], 4), decoder=k,
                             **{x: q[x] for x in q if x != "recordings"}, top_level_sigma=round(r["top_level"], 1),
                             new_levels=" ".join(f"{x:.1f}" for x in r["new_levels"]), new_kappa=r["new_kappa"]))
    by_setup, by_rate, by_strength = [], [], []
    hdr = f"{'':46s}{'rec':>4s} " + "".join(f"{k + ':  SER  raw BER  post-FEC   PER':>44s}" for k in ALL)
    fmt = lambda q: f"{q['ser']:9.2%} {q['raw_ber']:8.2%} {q['post_fec_ber']:8.2%} {q['packet_err']:6d}/{q['packets']:<6d}"
    say(); say("by scheme and set-up"); say(hdr)
    for sch in SCHEME.values():
        rs = [r for r in rows if r["scheme"] == sch]
        if not rs:
            continue
        for grp in SETUPS + ("ALL",):
            s = rs if grp == "ALL" else [r for r in rs if r["setup"] == grp]
            if not s:
                continue
            qs = {k: _sum(s, k) for k in ALL}
            by_setup += [dict(scheme=sch, setup=grp, decoder=k, **qs[k]) for k in ALL]
            say(f"{sch:16s}{grp:30s}{len(s):4d} " + "".join(fmt(qs[k]) for k in ALL))
        for br in sorted({r["bit_rate"] for r in rs}):
            s = [r for r in rs if r["bit_rate"] == br]
            by_rate += [dict(scheme=sch, bit_rate=br, decoder=k, **_sum(s, k)) for k in ALL]
        say()
    say("by signal strength (top level of the new decoder, in lead noise sigma) - weak to strong"); say(hdr)
    for sch in SCHEME.values():
        for lo, hi, name in STRENGTH:
            s = [r for r in rows if r["scheme"] == sch and lo <= (r["top_level"] if np.isfinite(r["top_level"]) else 0) < hi]
            if not s:
                continue
            qs = {k: _sum(s, k) for k in ALL}
            by_strength += [dict(scheme=sch, top_level=name, decoder=k, **qs[k]) for k in ALL]
            say(f"{sch:16s}{name:30s}{len(s):4d} " + "".join(fmt(qs[k]) for k in ALL))
    say()
    tot = {k: _sum(rows, k) for k in ALL}
    say("all recordings:   " + "   ".join(f"{k} {tot[k]['packet_err']}/{tot[k]['packets']} packets wrong" for k in ALL))
    worse = sorted(((r["res"]["new"]["pkt_err"] - r["res"]["old"]["pkt_err"], r["run"]) for r in rows), reverse=True)
    say("recordings where new loses more packets than old: " + (", ".join(f"{n} (+{d})" for d, n in worse if d > 0) or "none"))
    say("recordings where new saves packets: " + str(sum(d < 0 for d, _ in worse)) + ", most: "
        + ", ".join(f"{n} ({d})" for d, n in worse[::-1][:5] if d < 0))
    for name, rr in (("recordings.csv", flat), ("schemes.csv", by_setup), ("bitrates.csv", by_rate),
                     ("strength.csv", by_strength), ("excluded.csv", [dict(run=e["run"], reason=e["excluded"]) for e in excl])):
        if rr:
            with open(os.path.join(out, name), "w", newline="") as f:
                w = csv.DictWriter(f, fieldnames=list(rr[0].keys())); w.writeheader(); w.writerows(rr)
    json.dump(dict(label=label, created=datetime.datetime.now().isoformat(timespec="seconds"),
                   old=dict(version=NP1.VERSION, rules_sha=NP1.RULES_SHA),
                   new=dict(version=N2.VERSION, rules_sha=N2.RULES_SHA, frozen=N2.FROZEN, frozen_at=N2.FROZEN_AT),
                   recordings=len(rows), excluded=[dict(run=e["run"], reason=e["excluded"]) for e in excl],
                   stored_old_reproduced=[len(chk) - len(bad), len(chk)], totals=tot, schemes=by_setup,
                   strength=by_strength), open(os.path.join(out, "summary.json"), "w"), indent=1)
    open(os.path.join(out, "table.txt"), "w").write("\n".join(lines) + "\n")
    print(f"Saved {os.path.relpath(out, HERE)}/ (recordings.csv, schemes.csv, bitrates.csv, strength.csv, excluded.csv, "
          "summary.json, table.txt)")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=("run", "synth", "all"))
    ap.add_argument("runs", nargs="*", help="run / all: run folders (globs ok)")
    ap.add_argument("--label", default="cmp")
    ap.add_argument("--out")
    ap.add_argument("--jobs", type=int, default=18, help="all: processes")
    a = ap.parse_args()
    if a.cmd == "synth":
        synth(a); return
    if a.cmd == "all":
        pats = a.runs or [os.path.join(HERE, "data_maxtouch", "stent_trx_*")]
        dirs = sorted({d for p in pats for d in glob.glob(p) if os.path.exists(os.path.join(d, "tx_seq.npz"))})
        if not dirs:
            raise SystemExit("no run folders found")
        label = a.label if a.label != "cmp" else "all"
        compare_all(dirs, a.out or os.path.join(HERE, "data_maxtouch", f"nopre2cmp_{label}_{datetime.datetime.now():%Y%m%d_%H%M%S}"),
                    label, a.jobs)
        return
    dirs = sorted({d for p in a.runs for d in glob.glob(p) if os.path.exists(os.path.join(d, "tx_seq.npz"))})
    if not dirs:
        raise SystemExit("no run folders found")
    compare(dirs, a.out or os.path.join(HERE, "data_maxtouch", f"nopre2cmp_{a.label}_{datetime.datetime.now():%Y%m%d_%H%M%S}"),
            a.label)


if __name__ == "__main__":
    main()
