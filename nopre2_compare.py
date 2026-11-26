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
Output: data_maxtouch/nopre2cmp_<label>_<time>/ recordings.csv, bitrates.csv, summary.json. Run folders are only
read; the stored results of the other decoders are compared against, never written.
"""
from __future__ import annotations

import argparse
import csv
import datetime
import glob
import json
import os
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


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=("run", "synth"))
    ap.add_argument("runs", nargs="*", help="run: run folders (globs ok)")
    ap.add_argument("--label", default="cmp")
    ap.add_argument("--out")
    a = ap.parse_args()
    if a.cmd == "synth":
        synth(a); return
    dirs = sorted({d for p in a.runs for d in glob.glob(p) if os.path.exists(os.path.join(d, "tx_seq.npz"))})
    if not dirs:
        raise SystemExit("no run folders found")
    compare(dirs, a.out or os.path.join(HERE, "data_maxtouch", f"nopre2cmp_{a.label}_{datetime.datetime.now():%Y%m%d_%H%M%S}"),
            a.label)


if __name__ == "__main__":
    main()
