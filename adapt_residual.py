#!/usr/bin/env python3
"""
Residual error analysis of the locked candidate trx-adapt-1 on the recordings of the first evaluation
(through body 22:43-22:48, direct 21:58-22:04, 2026-11-30). EXPLORATORY: offline, on recordings that were already
used; nothing here is an independently validated result. No decoder file is edited (decode_trx_adapt.py is the
locked file, decode_trx_nopre2.py the frozen one); nothing is transmitted; nothing is written into a run folder.

   python adapt_residual.py            compute -> data_maxtouch/adapt_eval/residual/report.json
   python adapt_residual.py report     the printed analysis
   python adapt_residual.py figure     residual.png

What is computed
  the candidate, frame by frame   its node, timing, gain, decisions - and a re-decode from those same choices that
                                  must reproduce its decisions (check printed)
  ORACLE variants (they use the true labels or the known sequence - upper bounds, never decoders)
     baseline   the resting level from the readings of the symbols that were truly sent at OFF (interpolated)
     gain       the true levels of the frame (from its labelled symbols); also 'true gain x calibrated ladder'
                and 'true levels within +-12 symbols' (gain moving inside a frame)
     node       per frame, the node with the fewest symbol errors among the six strongest
     timing     symbol timing from the known transmitted sequence (decode_trx_tablet.timing_keyed)
     all        baseline + node + timing + true levels together
  FEC          the decoder's soft input against hard decisions, the calibration of its bit reliabilities, and
               exploratory variants (reliability clipped / scaled; CRC-aided re-decoding)
  exploratory  the candidate's own code with another setting (shorter baseline window; node 'smooth')
"""
from __future__ import annotations

import glob
import itertools
import json
import multiprocessing as mp
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
OUT = os.path.join(HERE, "data_maxtouch", "adapt_eval", "residual")
NM = ("MAX", "MID", "MIN", "OFF")


def runs(seq):
    """lengths of the runs of True"""
    out, n = [], 0
    for v in seq:
        if v:
            n += 1
        elif n:
            out.append(n)
            n = 0
    if n:
        out.append(n)
    return out


def analyse(d):
    import adapt_eval as E
    import adapt_compare as AC
    import decode_trx_adapt as A
    N2 = A.N2
    MF, T, TV2 = N2.MF, N2.T, N2.TV2
    F = T.F
    L = E.load(d)
    R = AC.receiver_inputs(d)
    t, X, lead, Ts, frames, lv = L["t"], L["X"], L["lead"], L["Ts"], L["frames"], L["lv"]
    M = L["M"]
    ratios = A.ladder_ratios(L["lad"])
    sigma = A.own_noise(X, lead)
    lead_level = np.median(X[lead], axis=0)
    tau_p, eps_p = L["timing"]
    start = L["t_first"]
    slack = 2.5 * Ts
    res = A.decode_recording(R["t"], R["X"], R["lead"], R["Ts"], R["frames"], R["ladder_db"], R["sched_start"], A.candidate())
    key = frames[0][2]
    _, (k2, q, _) = next((nm, v) for nm, v in TV2.DECODERS.items() if v[0] == key)
    fec = TV2.make_fec(key, q)

    def win(i):
        k0, nb, _ = frames[i]
        t0, t1 = start + k0 * Ts - slack, start + (k0 + nb) * Ts + slack
        return t0, t1, (t >= t0) & (t < t1)

    # ---- ORACLE baseline per node: where the symbols truly sent at OFF read
    k_p, pos_p = T.sym_index(t, tau_p, Ts, eps_p)
    off_scan = (k_p >= 0) & (k_p < len(lv)) & (pos_p > 0.15) & (pos_p < 0.85)
    off_scan &= lv[np.clip(k_p, 0, len(lv) - 1)] == M - 1
    _ob = {}

    def oracle_base(j):
        if j not in _ob:
            ks = np.unique(k_p[off_scan])
            tc = np.array([np.mean(t[off_scan & (k_p == k)]) for k in ks])
            vc = np.array([np.median(X[off_scan & (k_p == k), j]) for k in ks])
            _ob[j] = (tc, vc)
        return _ob[j]

    def base(i, j, how, w=2.0):
        t0, t1, sel = win(i)
        if how == "oracle":
            tc, vc = oracle_base(j)
            return np.interp(t[sel], tc, vc)
        return A.baseline_frame(t, X[:, j], t0, t1, "rollmed", w, lead_level[j], band=6.0 * sigma)

    def dd_of(post):
        s = MF.state_soft(post, M)
        return 2 * np.arctanh(np.clip(-s, -1 + 1e-12, 1 - 1e-12))

    def fec_dec(dd):
        bits = fec.decode(dd)[0]
        return bits, bool(F.crc_ok(bits)[0])

    def redecode(i, j, b, tau, shift, eps=0.0, levels="ml", kappa=0.12):
        k0, nb, _ = frames[i]
        sent = lv[k0:k0 + nb]
        _, _, sel = win(i)
        a = np.abs(X[sel, j] - b) / sigma
        scans = A.symbol_scans(t[sel], a, tau, Ts, eps, k0 + shift, nb)
        lab = lambda m, idx=None: [s for s, q_ in zip(scans, sent) if q_ == m and len(s)] if idx is None else \
            [scans[n] for n in idx if sent[n] == m and len(scans[n])]
        amp_of = lambda lst: float(np.sqrt(max(2.0 * (np.mean(np.concatenate(lst) ** 2) - 1.0), 0.0))) if lst else 0.0
        if levels == "ml":
            g = A.frame_gain(scans, ratios, kappa)
            B = (g if g else 1.0) * ratios
            post = N2.posteriors(scans, B, kappa)
        elif levels == "true":                               # ORACLE: the frame's own levels from its labels
            B = np.sort([amp_of(lab(m)) for m in range(M)])[::-1]
            post = N2.posteriors(scans, B, kappa)
        elif levels == "true_gain":                          # ORACLE: one true gain, calibrated spacing
            num = sum(float(np.sum(2.0 * (s ** 2 - 1.0))) for s, q_ in zip(scans, sent) if q_ < M - 1)
            den = sum(len(s) * ratios[q_] ** 2 for s, q_ in zip(scans, sent) if q_ < M - 1)
            B = np.sqrt(max(num / max(den, 1e-9), 1e-9)) * ratios
            post = N2.posteriors(scans, B, kappa)
        else:                                                # ORACLE "local": levels from the labels within +-12 symbols
            post = np.zeros((nb, M))
            Bf = np.sort([amp_of(lab(m)) for m in range(M)])[::-1]
            for n in range(nb):
                idx = range(max(0, n - 12), min(nb, n + 13))
                Bl = np.array([amp_of(lab(m, idx)) or Bf[m] for m in range(M)])
                Bl = np.sort(Bl)[::-1]
                post[n] = N2.posteriors([scans[n]], Bl, kappa)[0]
            B = Bf
        dd = dd_of(post)
        bits, ok = fec_dec(dd)
        sym = post.argmax(1)
        return dict(sym=sym, wrong=sym != sent, sym_err=int(np.sum(sym != sent)), code_err=int(np.sum((dd < 0).astype(np.uint8) != L["code"][i])),
                    info_err=int(np.sum(bits != L["u"][i])), crc=ok, gain=float(B[0]), post=post, dd=dd, scans=scans, levels=B)

    def fast_nodes(i, n=6):
        _, _, sel = win(i)
        f0 = 0.5 * np.mean(np.diff(X[sel], axis=0) ** 2, axis=0) / sigma ** 2 - 1.0
        return [int(j) for j in np.argsort(-f0)[:n] if f0[j] > 0]

    names = N2.R.node_names(L["meta"])
    out = dict(dir=os.path.basename(d), bit_rate=L["bit_rate"], cond="through body" if "chest" in d else "direct contact", frames=[],
               M=M, Ts=Ts, sigma=sigma)
    same = 0
    for i, r in enumerate(res):
        k0, nb, _ = frames[i]
        sent = lv[k0:k0 + nb]
        j = r["nodes"][0]
        b_c = base(i, j, "rollmed")
        v = dict(cand=redecode(i, j, b_c, r["tau"], r["shift"]))
        same += int(np.array_equal(v["cand"]["sym"], r["sym"]))
        b_o = base(i, j, "oracle")
        v["o_base"] = redecode(i, j, b_o, r["tau"], r["shift"])
        v["o_gain"] = redecode(i, j, b_c, r["tau"], r["shift"], levels="true")
        v["o_gain_ladder"] = redecode(i, j, b_c, r["tau"], r["shift"], levels="true_gain")
        v["o_gain_local"] = redecode(i, j, b_c, r["tau"], r["shift"], levels="local")
        v["o_time"] = redecode(i, j, b_c, tau_p, 0, eps=eps_p)
        per_node = {jj: redecode(i, jj, base(i, jj, "rollmed"), r["tau"], r["shift"]) for jj in fast_nodes(i)}
        if j not in per_node:
            per_node[j] = v["cand"]
        jb = min(per_node, key=lambda q_: per_node[q_]["sym_err"])
        v["o_node"] = per_node[jb]
        alln = {jj: redecode(i, jj, base(i, jj, "oracle"), tau_p, 0, eps=eps_p, levels="true") for jj in per_node}
        v["o_all"] = alln[min(alln, key=lambda q_: alln[q_]["sym_err"])]
        v["o_all_fixednode"] = redecode(i, j, b_o, tau_p, 0, eps=eps_p, levels="true")
        # ---- diagnostics of this frame
        c = v["cand"]
        _, _, sel = win(i)
        inner = (t[sel] >= start + k0 * Ts) & (t[sel] < start + (k0 + nb) * Ts)
        e_b = (b_c - b_o)[inner]
        gain_counts = c["gain"] * sigma
        ob = b_o[inner]
        dbdt = np.abs(np.diff(ob) / np.maximum(np.diff(t[sel][inner]), 1e-6))
        # true gain in quarters of the frame (labels; oracle baseline; known timing)
        ref = v["o_all_fixednode"]
        qg = []
        for qi in range(4):
            idx = range(qi * nb // 4, (qi + 1) * nb // 4)
            num = sum(float(np.sum(2.0 * (ref["scans"][n] ** 2 - 1.0))) for n in idx if sent[n] < M - 1)
            den = sum(len(ref["scans"][n]) * ratios[sent[n]] ** 2 for n in idx if sent[n] < M - 1)
            qg.append(np.sqrt(max(num / max(den, 1e-9), 1e-9)))
        qg = np.array(qg)
        true_gain = ref["levels"][0]
        t_err = ((r["tau"] + (k0 + r["shift"]) * Ts) - (tau_p + k0 * Ts * (1 + eps_p))) * 1e3
        # FEC variants on the candidate's posteriors
        dd = c["dd"]
        hard = np.sign(dd) * 6.0
        fv = {}
        for nm_, d2 in (("hard", hard), ("clip4", np.clip(dd, -4, 4)), ("clip2", np.clip(dd, -2, 2)), ("half", 0.5 * dd)):
            bits, ok = fec_dec(d2)
            fv[nm_] = dict(crc=ok, info_err=int(np.sum(bits != L["u"][i])))
        chase = dict(crc=c["crc"], info_err=c["info_err"], tries=0)
        if not c["crc"]:                                     # CRC-aided: least certain symbols -> their second choice
            post = c["post"]
            srt = np.sort(post, axis=1)
            margin = np.log(np.maximum(srt[:, -1], 1e-300)) - np.log(np.maximum(srt[:, -2], 1e-300))
            cand_s = np.argsort(margin)[:6]
            second = np.argsort(post, axis=1)[:, -2]
            pats = sorted(((float(sum(margin[n] for n in cb)), cb) for rr in range(1, 7) for cb in itertools.combinations(cand_s, rr)), key=lambda x: x[0])
            for tries, (_, cb) in enumerate(pats, 1):
                P = post.copy()
                for n in cb:
                    P[n] = 1e-9
                    P[n, second[n]] = 1.0
                bits, ok = fec_dec(dd_of(P))
                if ok:
                    chase = dict(crc=True, info_err=int(np.sum(bits != L["u"][i])), tries=tries)
                    break
        conf = np.zeros((M, M), int)
        np.add.at(conf, (sent, c["sym"]), 1)
        fr = dict(i=i, t=float(start + k0 * Ts - t[0]), node=names[j], best_node=names[jb], best_node_err=per_node[jb]["sym_err"],
                  node_errs={names[jj]: per_node[jj]["sym_err"] for jj in per_node},
                  wrong=[bool(x) for x in c["wrong"]], bursts=runs(c["wrong"]), conf=conf.tolist(),
                  base_err_rms=float(np.sqrt(np.mean(e_b ** 2))), base_err_max=float(np.max(np.abs(e_b))), gain_counts=float(gain_counts),
                  base_move=float(np.ptp(ob)), base_rate_max=float(np.percentile(dbdt, 95)) if len(dbdt) else 0.0,
                  gain_err_db=float(20 * np.log10(max(c["gain"], 1e-9) / max(true_gain, 1e-9))),
                  gain_quarters_db=[float(x) for x in 20 * np.log10(np.maximum(qg, 1e-9) / max(np.sqrt(np.mean(qg ** 2)), 1e-9))],
                  t_err_ms=float(t_err), shift=int(r["shift"]), n_scans=float(np.mean([len(s) for s in c["scans"]])),
                  llr=[float(x) for x in dd], code_wrong=[bool(x) for x in ((dd < 0).astype(np.uint8) != L["code"][i])],
                  fec=fv, chase=chase,
                  **{k_: dict(sym_err=v[k_]["sym_err"], code_err=v[k_]["code_err"], info_err=v[k_]["info_err"], crc=v[k_]["crc"]) for k_ in v})
        out["frames"].append(fr)
    out["reproduced"] = f"{same}/{len(res)}"
    # exploratory: the locked code with another setting
    out["explore"] = {}
    for nm_, kw in (("baseline window 1 s", dict(win=1.0)), ("baseline window 0.5 s", dict(win=0.5)), ("node 'smooth' (1 dB)", dict(node="smooth")),
                    ("node 'smooth' (3 dB)", dict(node="smooth", hyst=3.0))):
        cfg = A.Config(**dict(A.CANDIDATE, **kw))
        rs = A.decode_recording(R["t"], R["X"], R["lead"], R["Ts"], R["frames"], R["ladder_db"], R["sched_start"], cfg)
        o = E.score(L, rs)
        out["explore"][nm_] = {k_: o[k_] for k_ in ("per", "frames", "sym_err", "sym", "pre", "code", "info_err", "info")}
    return out


def main():
    import adapt_eval as E
    ds = E.recordings("eval body") + E.recordings("eval direct")
    try:
        os.nice(10)
    except OSError:
        pass
    with mp.get_context("fork").Pool(min(12, len(ds))) as p:
        res = p.map(analyse, ds, chunksize=1)
    os.makedirs(OUT, exist_ok=True)
    json.dump(res, open(os.path.join(OUT, "report.json"), "w"))
    print("re-decode from the candidate's own choices reproduces its symbol decisions: "
          + ", ".join(f"{r['dir'][10:-16]} {r['reproduced']}" for r in res))
    print(f"saved {os.path.relpath(OUT, HERE)}/report.json")


# ================================================================ report
def report():
    R = json.load(open(os.path.join(OUT, "report.json")))
    rates = (30, 60, 90)
    conds = ("through body", "direct contact")
    F = {(c, b): [dict(f, rec=r["dir"][10:-16], Ts=r["Ts"]) for r in R if r["cond"] == c and r["bit_rate"] == b for f in r["frames"]] for c in conds for b in rates}
    variants = [("cand", "candidate (blind, as locked)"), ("o_base", "ORACLE baseline"), ("o_gain", "ORACLE levels of the frame"),
                ("o_gain_ladder", "ORACLE gain x calibrated ladder"), ("o_gain_local", "ORACLE levels within +-12 symbols"),
                ("o_node", "ORACLE node per frame"), ("o_time", "ORACLE timing (known sequence)"),
                ("o_all_fixednode", "ORACLE baseline + timing + levels, same node"), ("o_all", "ORACLE everything (+ best node)")]
    per = lambda fs, k: sum(int(not f[k]["crc"] or f[k]["info_err"] > 0) for f in fs)
    print("\n== 1. raw errors per frame (code bits wrong of 96) and what the FEC does with them: candidate")
    for c in conds:
        for b in rates:
            fs = F[(c, b)]
            e = np.array([f["cand"]["code_err"] for f in fs])
            fail = np.array([not f["cand"]["crc"] or f["cand"]["info_err"] > 0 for f in fs])
            print(f"  {c:14s} {b} bit/s: raw BER {100 * e.sum() / (96 * len(fs)):5.2f} %  frames with 0 / 1-4 / 5-9 / 10-19 / >=20 raw errors: "
                  f"{np.sum(e == 0):2d} / {np.sum((e >= 1) & (e <= 4)):2d} / {np.sum((e >= 5) & (e <= 9)):2d} / {np.sum((e >= 10) & (e <= 19)):2d} / {np.sum(e >= 20):2d}"
                  f" | failed {fail.sum()}: raw errors {sorted(e[fail].tolist())} | most raw errors in a frame that still passed {e[~fail].max()}"
                  f" | median {np.median(e):.0f}, raw errors in the worst 10 % of frames = {100 * np.sort(e)[-max(1, len(e) // 10):].sum() / max(e.sum(), 1):.0f} % of all")
    print("\n== 8. ORACLE diagnostics, through body: packets wrong of 50 (symbols wrong %) at 30 / 60 / 90 bit/s; direct contact packets wrong")
    for k, name in variants:
        row = f"  {name:46s}"
        for b in rates:
            fs = F[("through body", b)]
            row += f"  {per(fs, k):2d} ({100 * sum(f[k]['sym_err'] for f in fs) / (48 * len(fs)):5.2f} %)"
        row += "   total " + str(sum(per(F[("through body", b)], k) for b in rates)) + "/150"
        row += "   | direct " + " / ".join(str(per(F[("direct contact", b)], k)) for b in rates)
        print(row)
    print("\n== 3. the failed packets of the candidate, through body")
    fixes = [("o_base", "baseline"), ("o_gain", "gain"), ("o_node", "node"), ("o_time", "timing")]
    n = 0
    for b in rates:
        for f in F[("through body", b)]:
            if f["cand"]["crc"] and f["cand"]["info_err"] == 0:
                continue
            n += 1
            w = np.array(f["wrong"])
            pos = np.where(w)[0]
            fixed_by = [nm for k, nm in fixes if f[k]["crc"] and f[k]["info_err"] == 0]
            print(f"  #{n} {b} bit/s {f['rec'][-9:]} frame {f['i']:2d} (t {f['t']:5.1f} s): raw {f['cand']['code_err']:2d}/96, symbols wrong {f['cand']['sym_err']:2d}/48 "
                  f"(positions {pos.min()}-{pos.max()}, longest run {max(f['bursts']) if f['bursts'] else 0}) | node {f['node']} (best {f['best_node']}: {f['best_node_err']} wrong) | "
                  f"baseline error rms {f['base_err_rms']:.0f} counts = {100 * f['base_err_rms'] / f['gain_counts']:.0f} % of the full level, max {f['base_err_max']:.0f}; "
                  f"resting level moved {f['base_move']:.0f} counts in the frame | gain {f['gain_err_db']:+.1f} dB off; quarters {' '.join(f'{x:+.1f}' for x in f['gain_quarters_db'])} dB | "
                  f"timing {f['t_err_ms']:+.1f} ms, slip {f['shift']} | symbols wrong with one oracle: baseline {f['o_base']['sym_err']}, gain {f['o_gain']['sym_err']}, "
                  f"node {f['o_node']['sym_err']}, timing {f['o_time']['sym_err']}, all {f['o_all']['sym_err']} | passes with: {', '.join(fixed_by) or 'none of the single oracles'}"
                  f"{'; all oracles' if f['o_all']['crc'] and f['o_all']['info_err'] == 0 else '; NOT even with all oracles'}"
                  f" | FEC: hard {'ok' if f['fec']['hard']['crc'] and f['fec']['hard']['info_err'] == 0 else 'fail'}, CRC-aided {'ok after ' + str(f['chase']['tries']) + ' tries' if f['chase']['crc'] and f['chase']['info_err'] == 0 else 'fail'}")
    print("\n== 4. symbol errors: runs of consecutive wrong symbols within a frame (candidate)")
    for c in conds:
        for b in rates:
            fs = F[(c, b)]
            bursts = [x for f in fs for x in f["bursts"]]
            ser = np.mean([x for f in fs for x in f["wrong"]])
            nerr = sum(bursts)
            exp3 = ser ** 2 * (3 - 2 * ser)                 # share of errors in runs >= 3 if errors were independent (approx.)
            print(f"  {c:14s} {b} bit/s: SER {100 * ser:5.2f} %, {len(bursts)} runs; run length 1 / 2 / 3-5 / >=6: "
                  f"{sum(x == 1 for x in bursts)} / {sum(x == 2 for x in bursts)} / {sum(3 <= x <= 5 for x in bursts)} / {sum(x >= 6 for x in bursts)}; "
                  f"errors in runs >= 3: {100 * sum(x for x in bursts if x >= 3) / max(nerr, 1):.0f} % (independent errors: about {100 * exp3:.1f} %); longest {max(bursts) if bursts else 0}")
    print("\n   4-ASK confusion, through body (rows = sent, columns = decided; % of the row)")
    for b in rates:
        C = sum(np.array(f["conf"]) for f in F[("through body", b)])
        print(f"   {b} bit/s: " + " | ".join(f"{NM[m]}: " + " ".join(f"{100 * C[m, k] / C[m].sum():5.1f}" for k in range(4)) for m in range(4))
              + f"   (wrong by sent level: " + " ".join(f"{NM[m]} {C[m].sum() - C[m, m]}" for m in range(4)) + ")")
    print("\n== 5. gain inside a frame (true gain per quarter of the frame, against the frame's mean) and the gain the candidate found")
    for b in rates:
        row = f"  {b} bit/s:"
        for c in conds:
            fs = F[(c, b)]
            mq = np.array([max(abs(x) for x in f["gain_quarters_db"]) for f in fs])
            ge = np.array([abs(f["gain_err_db"]) for f in fs])
            row += f"  {c}: largest quarter deviation median {np.median(mq):.2f} dB, 90 % of frames below {np.percentile(mq, 90):.2f} dB; gain found off by median {np.median(ge):.2f}, 90 % below {np.percentile(ge, 90):.2f} dB |"
        print(row)
    print("\n   baseline tracker (rolling median 2 s) against the oracle baseline, as % of the full level")
    for b in rates:
        row = f"  {b} bit/s:"
        for c in conds:
            fs = F[(c, b)]
            e = np.array([100 * f["base_err_rms"] / f["gain_counts"] for f in fs])
            mv = np.array([100 * f["base_move"] / f["gain_counts"] for f in fs])
            row += f"  {c}: error rms median {np.median(e):.1f} %, 90 % of frames below {np.percentile(e, 90):.1f} %, worst {e.max():.0f} %; resting level moves within a frame: median {np.median(mv):.0f} %, worst {mv.max():.0f} % |"
        print(row)
    print("\n== 6. node: the fixed node against the best node of each frame (through body)")
    for r in R:
        if r["cond"] != "through body":
            continue
        fs = r["frames"]
        seq = [f["best_node"] for f in fs]
        fixed = fs[0]["node"]
        loss = sum(f["cand"]["sym_err"] - f["best_node_err"] for f in fs)
        print(f"  {r['dir'][10:-16]}: fixed node {fixed}; best node per frame: {' '.join(s[1:] if s != fixed else '.' for s in seq)}  ('.' = the fixed node)  "
              f"symbols wrong fixed {sum(f['cand']['sym_err'] for f in fs)} vs best-per-frame {sum(f['best_node_err'] for f in fs)}")
    print("\n== 2./timing. symbol timing of the candidate against the known-sequence timing")
    for b in rates:
        te = np.array([f["t_err_ms"] for f in F[("through body", b)]])
        sh = [f["shift"] for f in F[("through body", b)]]
        print(f"  through body {b} bit/s: timing difference median {np.median(te):+.2f} ms, range {te.min():+.2f} .. {te.max():+.2f} ms (symbol {1e3 * F[('through body', b)][0]['Ts']:.1f} ms); slips used {sorted(set(sh))}")
    print("\n== 7. FEC input: packets wrong, through body 30 / 60 / 90 (direct)")
    fper = lambda fs, k: sum(int(not f["fec"][k]["crc"] or f["fec"][k]["info_err"] > 0) for f in fs)
    print("  soft decisions, as now (reliability clipped at +-12)   " + " / ".join(str(per(F[("through body", b)], "cand")) for b in rates) + "   (" + " / ".join(str(per(F[("direct contact", b)], "cand")) for b in rates) + ")")
    for k, name in (("hard", "hard decisions"), ("clip4", "soft, reliability clipped at +-4"), ("clip2", "soft, clipped at +-2"), ("half", "soft, reliabilities halved")):
        print(f"  {name:52s} " + " / ".join(str(fper(F[("through body", b)], k)) for b in rates) + "   (" + " / ".join(str(fper(F[("direct contact", b)], k)) for b in rates) + ")")
    ch = lambda fs: sum(int(not f["chase"]["crc"] or f["chase"]["info_err"] > 0) for f in fs)
    false = sum(int(f["chase"]["crc"] and f["chase"]["info_err"] > 0) for c in conds for b in rates for f in F[(c, b)])
    print(f"  {'soft + CRC-aided re-decoding (6 least certain symbols)':52s} " + " / ".join(str(ch(F[("through body", b)])) for b in rates) + "   (" + " / ".join(str(ch(F[("direct contact", b)])) for b in rates) + f")   wrong frames accepted: {false}")
    print("   are the reliabilities honest? code bits by claimed reliability |LLR| (through body, all rates): claimed error rate -> actual")
    llr = np.concatenate([np.abs(f["llr"]) for b in rates for f in F[("through body", b)]])
    wr = np.concatenate([f["code_wrong"] for b in rates for f in F[("through body", b)]])
    for lo, hi in ((0, 1), (1, 2), (2, 4), (4, 8), (8, 11.99), (11.99, 99)):
        s = (llr >= lo) & (llr < hi)
        if s.sum():
            print(f"     |LLR| {lo:5.2f}-{hi:5.2f}: {s.sum():5d} bits, claimed {100 * np.mean(1 / (1 + np.exp(llr[s]))):6.3f} % wrong, actual {100 * wr[s].mean():6.3f} % ({wr[s].sum()} bits)")
    print("\n== exploratory: the locked code with another setting (NOT validated; packets wrong 30 / 60 / 90, through body | direct)")
    for nm_ in R[0]["explore"]:
        row = f"  {nm_:28s}"
        for c in conds:
            row += "  " + " / ".join(str(sum(r["explore"][nm_]["per"] for r in R if r["cond"] == c and r["bit_rate"] == b)) for b in rates) + \
                   "  (SER " + " / ".join(f"{100 * sum(r['explore'][nm_]['sym_err'] for r in R if r['cond'] == c and r['bit_rate'] == b) / sum(r['explore'][nm_]['sym'] for r in R if r['cond'] == c and r['bit_rate'] == b):.2f}" for b in rates) + " %) |"
        print(row)
    return R, F, variants


def figure():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import paper_style as PS
    R = json.load(open(os.path.join(OUT, "report.json")))
    rates = (30, 60, 90)
    body = {b: [f for r in R if r["cond"] == "through body" and r["bit_rate"] == b for f in r["frames"]] for b in rates}
    direct = {b: [f for r in R if r["cond"] == "direct contact" and r["bit_rate"] == b for f in r["frames"]] for b in rates}
    col = {30: "#2a78d6", 60: "#eb6834", 90: "#1baf7a"}
    plt.rcParams.update(PS.rc(1.25))
    fig, axs = plt.subplots(2, 3, figsize=(13.8, 8.8), layout="constrained")
    # a. raw errors per frame
    ax = axs[0, 0]
    rng = np.random.default_rng(0)
    for bi, b in enumerate(rates):
        e = np.array([f["cand"]["code_err"] for f in body[b]])
        ok = np.array([f["cand"]["crc"] and f["cand"]["info_err"] == 0 for f in body[b]])
        x = bi + rng.uniform(-0.28, 0.28, len(e))
        ax.plot(x[ok], e[ok], "o", color=col[b], ms=6, mec="white", mew=0.8, label="frame decoded" if bi == 0 else None)
        ax.plot(x[~ok], e[~ok], "X", color=PS.INK, ms=9, mec="white", mew=0.8, label="frame failed" if bi == 0 else None)
    ax.set_xticks(range(3), [f"{b}" for b in rates])
    ax.set_xlabel("bit rate (bit/s)")
    ax.set_ylabel("code bits wrong before FEC (of 96)")
    ax.set_title("a  raw errors of every frame, through body", loc="left")
    ax.legend(loc="upper right")
    # b. burst lengths
    ax = axs[0, 1]
    edges = [1, 2, 3, 4, 6, 9, 49]
    labs = ["1", "2", "3", "4-5", "6-8", "9+"]
    for bi, b in enumerate(rates):
        bursts = np.array([x for f in body[b] for x in f["bursts"]])
        tot = bursts.sum()
        v = [100 * bursts[(bursts >= lo) & (bursts < hi)].sum() / max(tot, 1) for lo, hi in zip(edges[:-1], edges[1:])]
        ax.bar(np.arange(len(v)) + (bi - 1) * 0.27, v, width=0.25, color=col[b], label=f"{b} bit/s")
    ax.set_xticks(range(len(labs)), labs)
    ax.set_xlabel("length of the run of wrong symbols")
    ax.set_ylabel("share of the wrong symbols (%)")
    ax.set_title("b  how the wrong symbols cluster, through body", loc="left")
    ax.legend(loc="upper right")
    # c. confusion
    ax = axs[0, 2]
    C = sum(np.array(f["conf"]) for b in rates for f in body[b]).astype(float)
    P = 100 * C / C.sum(1, keepdims=True)
    im = ax.imshow(P, cmap="Blues", vmin=0, vmax=100)
    for i in range(4):
        for j in range(4):
            ax.text(j, i, f"{P[i, j]:.1f}", ha="center", va="center", color="white" if P[i, j] > 55 else PS.INK, fontsize=PS.FS * 1.2)
    ax.set_xticks(range(4), NM)
    ax.set_yticks(range(4), NM)
    ax.set_xlabel("decided")
    ax.set_ylabel("sent")
    ax.set_title("c  4-ASK confusion, through body, all rates (% of row)", loc="left")
    # d. oracle ladder
    ax = axs[1, 0]
    order = [("cand", "candidate"), ("o_time", "+ timing"), ("o_node", "+ node"), ("o_gain", "+ levels"), ("o_base", "+ baseline"), ("o_all", "all four")]
    per = lambda fs, k: sum(int(not f[k]["crc"] or f[k]["info_err"] > 0) for f in fs)
    for bi, b in enumerate(rates):
        v = [per(body[b], k) for k, _ in order]
        ax.bar(np.arange(len(order)) + (bi - 1) * 0.27, v, width=0.25, color=col[b], label=f"{b} bit/s")
        for xx, vv in zip(np.arange(len(order)) + (bi - 1) * 0.27, v):
            ax.text(xx, vv + 0.08, str(vv), ha="center", va="bottom", fontsize=PS.FS_TICK * 1.1, color=PS.INK)
    ax.set_xticks(range(len(order)), [n for _, n in order], rotation=20)
    ax.set_ylabel("packets wrong of 50")
    ax.set_title("d  one thing made perfect at a time (oracle, not a decoder)", loc="left")
    # e. gain inside a frame
    ax = axs[1, 1]
    for bi, b in enumerate(rates):
        for ci, (data, c_) in enumerate(((direct[b], "#8a8a86"), (body[b], col[b]))):
            v = np.array([max(abs(x) for x in f["gain_quarters_db"]) for f in data])
            x = bi + (ci - 0.5) * 0.36 + rng.uniform(-0.12, 0.12, len(v))
            ax.plot(x, v, "o", color=c_, ms=4.5, mec="white", mew=0.6, label=("direct contact" if ci == 0 else "through body") if bi == 0 else None)
    ax.set_xticks(range(3), [f"{b}" for b in rates])
    ax.set_xlabel("bit rate (bit/s)")
    ax.set_ylabel("largest quarter-frame gain deviation (dB)")
    ax.set_title("e  gain moving inside a frame (true labels)", loc="left")
    ax.legend(loc="upper left")
    # f. baseline tracker error vs movement
    ax = axs[1, 2]
    for b in rates:
        mv = np.array([100 * f["base_move"] / f["gain_counts"] for f in body[b]])
        e = np.array([100 * f["base_err_rms"] / f["gain_counts"] for f in body[b]])
        ok = np.array([f["cand"]["crc"] and f["cand"]["info_err"] == 0 for f in body[b]])
        ax.plot(mv[ok], e[ok], "o", color=col[b], ms=6, mec="white", mew=0.8, label=f"{b} bit/s")
        ax.plot(mv[~ok], e[~ok], "X", color=PS.INK, ms=9, mec="white", mew=0.8)
    ax.set_xscale("log")
    ax.set_yscale("log")
    ax.set_xlabel("resting level moves within the frame (% of full level)")
    ax.set_ylabel("baseline tracker error, rms (% of full level)")
    ax.set_title("f  2 s rolling median against the true resting level (X = failed)", loc="left")
    ax.legend(loc="upper left")
    fig.suptitle("Residual errors of the locked candidate on the first evaluation recordings (exploratory, recordings already used)",
                 x=0.01, ha="left", fontsize=PS.FS_PANEL * 1.25)
    out = os.path.join(OUT, "residual.png")
    fig.savefig(out, dpi=170)
    print("saved", os.path.relpath(out, HERE))


if __name__ == "__main__":
    {"report": report, "figure": figure}.get(sys.argv[1] if len(sys.argv) > 1 else "", main)()
