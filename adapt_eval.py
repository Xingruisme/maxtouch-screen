#!/usr/bin/env python3
"""
Development and evaluation of the adaptive decoder trx-adapt-1 (decode_trx_adapt.py) against the frozen trx-nopre-2,
offline, on recordings that exist (2026-11-30). Nothing is transmitted, no board or tablet is touched, no decoder
file is edited, nothing is written into a run folder.

   python adapt_eval.py sanity      the ablation's 'frozen' switch position must give exactly what trx-nopre-2 gives
   python adapt_eval.py dev         settings of each part, on the DEVELOPMENT recordings only
   python adapt_eval.py eval        the ablation on the EVALUATION recordings, with the settings fixed in CHOSEN
   python adapt_eval.py figure      figure of the last 'eval'
   python adapt_eval.py timing      the locked candidate with the start time it is handed moved by -2 .. +2 symbols

Recordings (MSP430 ladder board, both laptops on battery, frames i2o_np; the split is by SESSION)
  development   through body: chest2finger, 21:07-21:50 (OOK, 2-ASK, 4-ASK at 20 / 40 bit/s; only recordings that ran
                to the end and whose start was found). direct: direct_msp4_battery, 20:29-20:54 (OOK, 2-ASK, 4-ASK).
  evaluation    through body: chest2finger, 22:43-22:48, 4-ASK at 30 / 60 / 90 bit/s (50 frames each).
                direct: direct_ask4_battery_sweep, 21:58-22:04, 4-ASK at 30 / 60 / 90 bit/s (50 frames each).
  OUTCOME (2026-11-30): the combination chosen on development (node + gain) did not carry over - through body 27 of
  150 packets wrong against 32 for the frozen decoder - while all three parts together gave 10 of 150 (direct 0 of
  150 against 1). The development set held only 50 through-body 4-ASK frames, nearly error-free, and its verdict on
  baseline tracking came from 2-ASK and OOK. 'All three parts' is therefore a result seen on the evaluation
  recordings, not a choice confirmed by them: it needs a new through-body session before anything is frozen.
  The evaluation recordings were looked at BEFORE this decoder was written (to find why through-body was worse: the
  drifting resting level, the level wander, the node choice). The parts of the decoder follow from that look; their
  settings are chosen on the development recordings only, and 'eval' is run with those settings as they are.

What is scored against the truth, and what the decoder gets
  The decoder gets scans, the frame layout of the schedule, the calibrated ladder and the start of the transmission.
  The truth (info bits, code bits, levels of tx_seq.npz) is read here, after decoding, to count errors and to group
  the symbol amplitudes for the separability figure. Two things here DO use the truth and are labelled so:
    'protocol' timing   symbol timing from the known transmitted sequence (decode_trx_tablet.timing_keyed) - how
                        every BER result of this project is timed, the frozen decoder's included. The row
                        'combined, blind timing' does without it.
    oracle rows         levels taken from the true labels of each frame - an upper bound, never the decoder.

Measures (per condition and bit rate, pooled over the recordings)
  raw BER = wrong code bits before FEC / code bits;  post-FEC BER = wrong info bits / info bits (all frames sent);
  SER = wrong symbols / symbols;  PER = frames with a failed CRC or a wrong info bit / frames;
  CRC pass = frames whose CRC passes / frames (a wrong frame that passes is counted in 'false');
  separability d' of two neighbouring levels = |mean_a - mean_b| / sqrt((var_a + var_b) / 2) of the symbol
  amplitudes (each divided by the top level the decoder used for its frame), grouped by the level that was sent.
"""
from __future__ import annotations

import glob
import json
import multiprocessing as mp
import os
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
DATA = os.path.join(HERE, "data_maxtouch")
OUT = os.path.join(DATA, "adapt_eval")

SETS = {
    "dev body": ["stent_trx_chest2finger_ook_20baud_c*_20261130_21*", "stent_trx_chest2finger_ask2_20baud_c*_20261130_21*",
                 "stent_trx_chest2finger_ask4_10baud_c*_20261130_21*", "stent_trx_chest2finger_ook_40baud_c*_20261130_21*",
                 "stent_trx_chest2finger_ask2_40baud_c*_20261130_21*", "stent_trx_chest2finger_ask4_20baud_c*_20261130_21*"],
    "dev direct": ["stent_trx_direct_msp4_battery_ask4_15baud_c*_20261130_20[2-5]*", "stent_trx_direct_msp4_battery_ask4_30baud_c*_20261130_20[2-5]*",
                   "stent_trx_direct_msp4_battery_ask2_30baud_c*_20261130_20[2-5]*", "stent_trx_direct_msp4_battery_ook_30baud_c*_20261130_20[2-5]*"],
    "eval body": ["stent_trx_chest2finger_ask4_15baud_c[01]_20261130_224*", "stent_trx_chest2finger_ask4_30baud_c[01]_20261130_224*",
                  "stent_trx_chest2finger_ask4_45baud_c[01]_20261130_224*"],
    "eval direct": ["stent_trx_direct_ask4_battery_sweep_ask4_15baud_c[01]_*", "stent_trx_direct_ask4_battery_sweep_ask4_30baud_c[01]_*",
                    "stent_trx_direct_ask4_battery_sweep_ask4_45baud_c[01]_*"],
}
# settings fixed after 'dev' (development recordings only); 'eval' uses exactly these
CHOSEN = dict(baseline="rollmed", win=2.0, alpha=1.0, kappa=0.12, node="fixed")
CHOSEN_WHY = ("development recordings, packets wrong through body / direct (frozen 40/250, 0/200): "
              "node: fixed 9, 0 | smooth 28, 0 | fusion 11, 2 -> fixed.  "
              "gain: kappa 0.12, this frame alone 24, 0 (0.08: 25, 0.18: 25, smoothed over frames: 25-27) -> kappa 0.12, alpha 1.  "
              "baseline: per-frame mean 27, 12 | rolling median 0.5 / 1 / 2 / 3 / 4 s: 12, 18 / 13, 11 / 17, 3 / 22, 1 / 23, 1 | "
              "trimmed mean 0.5 / 1 / 2 s: 28, 42 / 32, 32 / 28, 18 | line fit 18-24, 0-4 | 'mode' 0.3 / 0.5 / 1 s: 28, 64 / 30, 41 / 29, 16 "
              "-> rolling median 2 s as the best of the three asked for; every one costs packets on direct contact.  "
              "combined: node + gain 4, 0; adding any baseline tracker made it worse (16-35, 0-41), so the decoder chosen on "
              "development is node + gain with the frozen decoder's own baseline; 'all three parts' is reported next to it.  "
              "blind timing on node + gain: 5, 0.")
SETS.update({
    "extra direct": ["stent_trx_direct_ask4_battery_sweep_ask4_60baud_c[01]_*", "stent_trx_drct_ask4_47baud_c[01]_*",
                     "stent_trx_drct_ask4_50baud_c[0-4]_20261130_22[12]*"],
    "extra body (Teensy, 24 Nov)": ["stent_trx_ankle_sitting_still_i2onp_1mA_ask4_15baud_c[01]_*", "stent_trx_ankle_sitting_still_i2onp_1mA_ask4_30baud_c[01]_*"],
})


def recordings(name):
    out = []
    for pat in SETS[name]:
        for d in sorted(glob.glob(os.path.join(DATA, pat))):
            try:
                m = json.load(open(os.path.join(d, "meta.json")))
            except (OSError, ValueError):
                continue
            ran = (m.get("recorded_s") or 0) >= m["plan"].get("total_s", 1e9) + 5
            found = m.get("start_from", "correlation") == "correlation"
            if ran and found:
                out.append(d)
    return out


_CACHE = {}


def load(d):
    if d in _CACHE:
        return _CACHE[d]
    import decode_trx_nopre2 as N2
    MF, T, TV2, I2O = N2.MF, N2.T, N2.TV2, N2.I2O
    meta = json.load(open(os.path.join(d, "meta.json")))
    z = np.load(os.path.join(d, "capture.npz"))
    t, X = z["t"].astype(float), z["X"].astype(float)
    sq = np.load(os.path.join(d, "tx_seq.npz"))
    keys = [str(k) for k in sq["keys"]]
    I2O.select(keys)                            # the recording's frame type: info length and CRC (i2o_np8: 38 bits, CRC-8)
    lad = np.asarray(MF.ladder(meta), float)
    M = len(lad)
    per = 2 if M == 4 else 1
    Ts = meta["plan"]["sym_us"] / 1e6
    frames = []
    for i in range(len(sq["enc"])):                    # the schedule: where each frame sits and its type
        key = keys[sq["enc"][i]]
        ns = T.frame_layout(key)[0]
        frames.append(((int(sq["start"][i]) + ns) // per, (int(sq["length"][i]) - ns) // per, key))
    # ---- the truth: used for 'protocol' timing (as every BER result here) and for scoring only
    states = np.unpackbits(sq["phase"])[:int(sq["n_phase"])].astype(np.uint8)
    lv = MF.levels_of_states(states, M)
    u = np.unpackbits(sq["u"], axis=1)[:, :TV2.N_INFO]
    top, y, lead = T.front(dict(meta, modulation="fsk"), t, X)
    tau, eps, r = T.timing_keyed(t, y, meta["t_first"], Ts, 10 ** (lad[lv] / 20))
    feat = {j: MF.scan_feature(X, j, lead) for j in range(X.shape[1])}
    code = [T.code_bits(frames[i][2], u[i])[0] for i in range(len(frames))]
    _CACHE[d] = dict(meta=meta, t=t, X=X, lead=lead, Ts=Ts, frames=frames, lad=lad, M=M, lv=lv, u=u, code=code, top=list(top),
                     timing=(tau, eps), feat=feat, bit_rate=round(per / Ts), mod=meta["modulation"], t_first=meta["t_first"])
    return _CACHE[d]


def score(L, res):
    """per-frame output of the decoder against the truth -> counts and the symbol amplitudes by sent level"""
    o = dict(frames=0, per=0, crc=0, false=0, pre=0, code=0, info_err=0, info=0, sym_err=0, sym=0, amp=[[] for _ in range(L["M"])],
             nodes=[], gain=[])
    for i, r in enumerate(res):
        k0, nb, _ = L["frames"][i]
        sent = L["lv"][k0:k0 + nb]
        ie = int(np.sum(r["bits"] != L["u"][i]))
        o["frames"] += 1
        o["per"] += int(not r["crc_ok"] or ie > 0)
        o["crc"] += int(r["crc_ok"])
        o["false"] += int(r["crc_ok"] and ie > 0)
        o["pre"] += int(np.sum(r["code"] != L["code"][i]))
        o["code"] += len(L["code"][i])
        o["info_err"] += ie
        o["info"] += len(L["u"][i])
        o["sym_err"] += int(np.sum(r["sym"] != sent))
        o["sym"] += nb
        for m in range(L["M"]):
            o["amp"][m] += [float(a) for a in r["amp"][sent == m] if np.isfinite(a)]
        o["nodes"].append(list(map(int, r["nodes"])))
        o["gain"].append(float(r["gain"]))
    return o


def run_one(task):
    d, kw, oracle = task[:3]
    start_off = task[3] if len(task) > 3 else 0.0       # 'timing': the start time handed to the decoder, moved by this many symbols
    import decode_trx_adapt as A
    import decode_trx_nopre2 as N2
    L = load(d)
    cfg = A.Config(**kw)
    res = A.decode_recording(L["t"], L["X"], L["lead"], L["Ts"], L["frames"], L["lad"], L["t_first"] + start_off * L["Ts"], cfg,
                             timing=L["timing"] if cfg.timing == "protocol" else None, frozen_top=L["top"], frozen_feature=L["feat"])
    if oracle:                                          # ORACLE: the levels of each frame from the true labels
        for i, r in enumerate(res):
            k0, nb, key = L["frames"][i]
            sent = L["lv"][k0:k0 + nb]
            B = np.array([np.sqrt(max(2.0 * (np.mean(np.concatenate([s for s, q in zip(r["scans"], sent) if q == m and len(s)] or [np.ones(1)]) ** 2) - 1.0), 0.0))
                          for m in range(L["M"])])
            B = np.sort(B)[::-1]
            r["post"] = N2.posteriors(r["scans"], B, r["kappa"])
            r["bits"], r["crc_ok"], r["code"] = A.soft_decode(key, r["post"], L["M"])
            r["sym"] = r["post"].argmax(1)
            r["gain"] = float(B[0])
            r["amp"] = np.array([np.sqrt(max(2.0 * (np.mean(s ** 2) - 1.0), 0.0)) if len(s) else np.nan for s in r["scans"]]) / max(B[0], 1e-9)
    o = score(L, res)
    o.update(dir=os.path.basename(d), bit_rate=L["bit_rate"], mod=L["mod"])
    return o


def pool(rs):
    o = dict(frames=0, per=0, crc=0, false=0, pre=0, code=0, info_err=0, info=0, sym_err=0, sym=0)
    for r in rs:
        for k in o:
            o[k] += r[k]
    M = len(rs[0]["amp"])
    amp = [np.array([a for r in rs if len(r["amp"]) == M for a in r["amp"][m]]) for m in range(M)]
    o["dprime"] = [float(abs(amp[m].mean() - amp[m + 1].mean()) / np.sqrt((amp[m].var() + amp[m + 1].var()) / 2 + 1e-12))
                   if len(amp[m]) > 5 and len(amp[m + 1]) > 5 else float("nan") for m in range(M - 1)]
    return o


def run_all(tasks, workers=10):
    try:
        os.nice(10)
    except OSError:
        pass
    with mp.get_context("fork").Pool(workers) as p:
        return p.map(run_one, tasks, chunksize=1)


def cell(o):
    return (f"PER {o['per']:3d}/{o['frames']:<3d} SER {100 * o['sym_err'] / max(o['sym'], 1):5.2f}% raw {100 * o['pre'] / max(o['code'], 1):5.2f}% "
            f"post {100 * o['info_err'] / max(o['info'], 1):5.2f}%")


# ================================================================ sanity
def sanity():
    import decode_trx_nopre2 as N2
    bad = 0
    ds = recordings("eval body") + recordings("eval direct") + recordings("dev body")[:4] + recordings("dev direct")[:3]
    mine = run_all([(d, dict(), False) for d in ds])
    for d, m in zip(ds, mine):
        r = N2.decode_run(d, write=False)
        ref = (r["symbol_errors"], sum(f["pre_err"] for f in r["frames"]),
               sum(int(f["decoders"][f["frame"]]["info_err"] > 0 or not f["decoders"][f["frame"]]["crc_ok"]) for f in r["frames"]))
        got = (m["sym_err"], m["pre"], m["per"])
        ok = ref == got
        bad += not ok
        print(f"{'ok ' if ok else '** '} {os.path.basename(d)[10:-16]:44s} trx-nopre-2 (symbol errors, code-bit errors, frames wrong) {ref}  this harness {got}")
    print("\nthe 'frozen' switch position reproduces trx-nopre-2 on every recording" if not bad else f"\n** {bad} recordings differ **")


# ================================================================ dev
GRIDS = {
    "baseline only": [dict(baseline="frame")] + [dict(baseline=b, win=w) for b in ("rollmed", "robust") for w in (0.5, 1.0, 2.0)],
    "gain only": [dict(levels="adapt", kappa=k, alpha=a) for k, a in ((0.08, 1.0), (0.12, 1.0), (0.18, 1.0), (0.12, 0.6), (0.12, 0.3))],
    "node only": [dict(node="fixed"), dict(node="smooth"), dict(node="fusion"), dict(node="fusion", fuse_max=2)],
}


GRIDS2 = {      # second pass (2026-11-30): the three estimators of the first pass all cost packets on direct contact
    "baseline 2": [dict(baseline="rollmed", win=3.0), dict(baseline="rollmed", win=4.0), dict(baseline="l1line", win=0.0),
                   dict(baseline="l1line", win=1.0), dict(baseline="l1line", win=2.0), dict(baseline="rollmed_nc", win=1.0),
                   dict(baseline="rollmed_nc", win=2.0)],
    "pairs": [dict(node="fixed", levels="adapt", kappa=0.12), dict(node="fusion", levels="adapt", kappa=0.12),
              dict(node="fixed", baseline="rollmed", win=2.0), dict(node="fixed", baseline="l1line", win=1.0),
              dict(node="fixed", baseline="l1line", win=1.0, levels="adapt", kappa=0.12),
              dict(node="fixed", baseline="rollmed", win=2.0, levels="adapt", kappa=0.12),
              dict(node="fusion", baseline="l1line", win=1.0, levels="adapt", kappa=0.12)],
}


GRIDS3 = {      # third pass: by modulation, and the combinations that make sense after passes 1 and 2
    "single": [dict(baseline="rollmed", win=2.0), dict(levels="adapt", kappa=0.12), dict(node="fixed"), dict(node="smooth")],
    "combined": [dict(node="fixed", levels="adapt", kappa=0.12), dict(node="smooth", levels="adapt", kappa=0.12),
                 dict(node="smooth", levels="adapt", kappa=0.08),
                 dict(node="fixed", levels="adapt", kappa=0.12, baseline="rollmed", win=2.0),
                 dict(node="smooth", levels="adapt", kappa=0.12, baseline="rollmed", win=2.0),
                 dict(node="smooth", levels="adapt", kappa=0.12, baseline="rollmed", win=1.0),
                 dict(node="smooth", levels="adapt", kappa=0.12, baseline="l1line", win=1.0),
                 dict(node="smooth", levels="adapt", kappa=0.12, baseline="frame")],
}


_G = dict(levels="adapt", kappa=0.12)
GRIDS4 = {      # fourth pass: baseline tracking only where a node has moved (gate), and the switch margin of 'smooth'
    "node+gain": [dict(_G, node="fixed"), dict(_G, node="smooth", hyst=3.0), dict(_G, node="smooth", hyst=6.0)],
    "+gated baseline": [dict(_G, node="fixed", baseline="rollmed", win=2.0, gate=0.03), dict(_G, node="fixed", baseline="rollmed", win=2.0, gate=0.1),
                        dict(_G, node="smooth", hyst=3.0, baseline="rollmed", win=2.0, gate=0.03),
                        dict(_G, node="smooth", hyst=3.0, baseline="rollmed", win=2.0, gate=0.1),
                        dict(_G, node="smooth", hyst=3.0, baseline="rollmed", win=1.0, gate=0.1),
                        dict(_G, node="smooth", hyst=3.0, baseline="rollmed", win=2.0, gate=0.3)],
    "baseline alone, gated": [dict(baseline="rollmed", win=2.0, gate=0.03), dict(baseline="rollmed", win=2.0, gate=0.1)],
}


GRIDS5 = {      # fifth pass: the 'mode' baseline (follows the readings of the OFF symbols), alone and combined
    "baseline: mode": [dict(baseline="mode", win=w) for w in (0.3, 0.5, 1.0)],
    "combined": [dict(_G, node="fixed"), dict(_G, node="fixed", baseline="mode", win=0.5), dict(_G, node="fixed", baseline="mode", win=1.0),
                 dict(_G, node="smooth", hyst=1.0, baseline="mode", win=0.5), dict(_G, node="smooth", hyst=3.0, baseline="mode", win=0.5),
                 dict(_G, node="smooth", hyst=3.0, baseline="mode", win=1.0), dict(_G, baseline="mode", win=0.5),
                 dict(node="fixed", baseline="mode", win=0.5)],
}


GRIDS6 = {"blind timing": [dict(_G, node="fixed"), dict(_G, node="fixed", timing="blind"), dict(_G, node="smooth", timing="blind")]}


def dev():
    global GRIDS
    if len(sys.argv) > 2 and sys.argv[2] == "6":
        GRIDS = GRIDS6
    if len(sys.argv) > 2 and sys.argv[2] == "5":
        GRIDS = GRIDS5
    if len(sys.argv) > 2 and sys.argv[2] == "4":
        GRIDS = GRIDS4
    if len(sys.argv) > 2 and sys.argv[2] == "2":
        GRIDS = GRIDS2
    if len(sys.argv) > 2 and sys.argv[2] == "3":
        GRIDS = GRIDS3
    body, direct = recordings("dev body"), recordings("dev direct")
    print(f"DEVELOPMENT recordings: through body {len(body)}, direct {len(direct)}")
    for d in body + direct:
        print("   ", os.path.basename(d)[10:])
    tasks, index = [], []
    configs = [("frozen", dict())] + [(part, kw) for part, lst in GRIDS.items() for kw in lst]
    for ci, (part, kw) in enumerate(configs):
        for d in body + direct:
            tasks.append((d, kw, False))
            index.append((ci, d in body))
    t0 = time.time()
    res = run_all(tasks)
    print(f"({len(tasks)} decodes, {time.time() - t0:.0f} s)\n")
    print(f"{'part':14s} {'setting':44s} | {'through body (dev)':52s} | direct (dev)")
    rows = []
    for ci, (part, kw) in enumerate(configs):
        b = pool([r for r, (c, isb) in zip(res, index) if c == ci and isb])
        dd = pool([r for r, (c, isb) in zip(res, index) if c == ci and not isb])
        rows.append(dict(part=part, kw=kw, body=b, direct=dd))
        print(f"{part:14s} {json.dumps(kw)[:44]:44s} | {cell(b):52s} | {cell(dd)}")
        if GRIDS in (GRIDS3, GRIDS4, GRIDS5, GRIDS6):
            print(f"   {json.dumps(kw)}")
            for mod in ("ask4", "ask2", "ook"):
                bm = [r for r, (c, isb) in zip(res, index) if c == ci and isb and r["mod"] == mod]
                dm = [r for r, (c, isb) in zip(res, index) if c == ci and not isb and r["mod"] == mod]
                print(f"       {mod:5s}  body {cell(pool(bm)) if bm else '-':52s} | direct {cell(pool(dm)) if dm else '-'}")
    os.makedirs(OUT, exist_ok=True)
    name = "dev2.json" if GRIDS is GRIDS2 else "dev3.json" if GRIDS is GRIDS3 else "dev4.json" if GRIDS is GRIDS4 else "dev5.json" if GRIDS is GRIDS5 else "dev6.json" if GRIDS is GRIDS6 else "dev.json"
    json.dump(rows, open(os.path.join(OUT, name), "w"), indent=1)
    print(f"\nsaved {os.path.relpath(OUT, HERE)}/{name}")


# ================================================================ eval
def eval_configs():
    c = CHOSEN
    base = dict(baseline=c["baseline"], win=c["win"])
    gain = dict(levels="adapt", alpha=c["alpha"], kappa=c["kappa"])
    node = dict(node=c["node"])
    return [  # (name, settings, oracle, block)
        ("frozen (trx-nopre-2)", dict(), False, "ablation"),
        ("baseline tracking only", base, False, "ablation"),
        ("gain adaptation only", gain, False, "ablation"),
        ("robust node selection only", node, False, "ablation"),
        ("combined: node + gain (chosen on dev)", dict(gain, **node), False, "ablation"),
        ("combined: all three parts", dict(base, **gain, **node), False, "ablation"),
        ("combined (chosen), blind timing", dict(gain, **node, timing="blind"), False, "ablation"),
        # added AFTER the first evaluation run (2026-11-30): the first run showed 'all three parts' ahead of the
        # combination chosen on development, so its blind-timing result is needed too. Not a new setting: the same
        # three parts, the same blind timing. Its place in the record is 'post hoc'.
        ("combined: all three, blind timing", dict(base, **gain, **node, timing="blind"), False, "ablation"),
        ("baseline only: per-frame mean", dict(baseline="frame"), False, "variants"),
        ("baseline only: trimmed mean 2 s", dict(baseline="robust", win=2.0), False, "variants"),
        ("baseline only: 'mode' 1 s", dict(baseline="mode", win=1.0), False, "variants"),
        ("node only: smooth", dict(node="smooth"), False, "variants"),
        ("node only: fusion", dict(node="fusion"), False, "variants"),
        ("node smooth + gain", dict(gain, node="smooth"), False, "variants"),
        ("ORACLE combined (chosen) + true levels/frame", dict(gain, **node), True, "oracle"),
        ("ORACLE frozen + true levels/frame", dict(), True, "oracle")]


def evaluate():
    sets = {"through body": recordings("eval body"), "direct contact": recordings("eval direct"),
            "extra direct": recordings("extra direct"), "extra body (Teensy, 24 Nov)": recordings("extra body (Teensy, 24 Nov)")}
    for k, v in sets.items():
        print(f"EVALUATION, {k}: " + ", ".join(os.path.basename(d)[10:-16] for d in v))
    print("settings:", CHOSEN, "\n")
    configs = eval_configs()
    tasks, index = [], []
    for ci, (name, kw, orc, block) in enumerate(configs):
        for cond, ds in sets.items():
            if cond.startswith("extra") and block != "ablation":
                continue
            for d in ds:
                tasks.append((d, kw, orc))
                index.append((ci, cond))
    t0 = time.time()
    res = run_all(tasks)
    print(f"({len(tasks)} decodes, {time.time() - t0:.0f} s)")
    table = []
    for cond in sets:
        rates = sorted({r["bit_rate"] for r, (c, cd) in zip(res, index) if cd == cond})
        for br in rates:
            print(f"\n{cond}, 4-ASK {br} bit/s ({br / 2:g} symbols/s)")
            print(f"  {'configuration':44s} {'PER':>8s} {'CRC pass':>9s} {'raw BER':>8s} {'post-FEC':>9s} {'SER':>7s}   d' MAX-MID  MID-MIN  MIN-OFF  false")
            last = None
            for ci, (name, kw, orc, block) in enumerate(configs):
                rs = [r for r, (c, cd) in zip(res, index) if c == ci and cd == cond and r["bit_rate"] == br]
                if not rs:
                    continue
                if block != last and last is not None:
                    print(f"  -- {block}" + (" (evaluation only, not used for any choice)" if block == "variants" else " (uses the true labels; not a decoder)"))
                last = block
                o = pool(rs)
                table.append(dict(condition=cond, bit_rate=br, config=name, oracle=orc, block=block, settings=kw, **o,
                                  recordings=[r["dir"] for r in rs]))
                print(f"  {name:44s} {o['per']:3d}/{o['frames']:<4d} {100 * o['crc'] / o['frames']:7.0f} % {100 * o['pre'] / o['code']:7.2f}% "
                      f"{100 * o['info_err'] / o['info']:8.2f}% {100 * o['sym_err'] / o['sym']:6.2f}%   "
                      + "  ".join(f"{x:7.2f}" for x in o["dprime"]) + f"  {o['false']:5d}")
    os.makedirs(OUT, exist_ok=True)
    json.dump(dict(chosen=CHOSEN, why=CHOSEN_WHY, table=table), open(os.path.join(OUT, "eval.json"), "w"), indent=1)
    print(f"\nsaved {os.path.relpath(OUT, HERE)}/eval.json")


def timing():
    """how well must the start of the transmission be known? The locked candidate on the evaluation recordings with the
    start time it is handed moved by a number of symbol periods (a property of the candidate, not a setting)."""
    import decode_trx_adapt as A
    sets = {"through body": recordings("eval body"), "direct contact": recordings("eval direct")}
    offs = (-2.0, -1.5, -1.0, -0.5, 0.0, 0.5, 1.0, 1.5, 2.0)
    tasks, index = [], []
    for off in offs:
        for cond, ds in sets.items():
            for d in ds:
                tasks.append((d, dict(A.CANDIDATE), False, off))
                index.append((off, cond))
    res = run_all(tasks)
    print("start time handed to the candidate, moved by [symbol periods] -> packets wrong at 30 / 60 / 90 bit/s (of 50)")
    out = []
    for off in offs:
        row = f"  {off:+5.1f}  "
        for cond in sets:
            v = [pool([r for r, (o, c) in zip(res, index) if o == off and c == cond and r["bit_rate"] == br])["per"] for br in (30, 60, 90)]
            out.append(dict(offset_symbols=off, condition=cond, per=v))
            row += f" {cond}: {v[0]:2d} / {v[1]:2d} / {v[2]:2d}   "
        print(row)
    json.dump(out, open(os.path.join(OUT, "timing_tolerance.json"), "w"), indent=1)
    print(f"saved {os.path.relpath(OUT, HERE)}/timing_tolerance.json")


def figure():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import paper_style as PS
    E = json.load(open(os.path.join(OUT, "eval.json")))
    rows = [r for r in E["table"] if r["block"] == "ablation"]
    names = []
    for r in rows:
        if r["config"] not in names:
            names.append(r["config"])
    col = dict(zip(names, ("#8a8a86", "#2a78d6", "#eb6834", "#1baf7a", "#6250d6", "#eda100", "#e87ba4", "#008300")))
    plt.rcParams.update(PS.rc(1.25))
    fig, axs = plt.subplots(2, 3, figsize=(13.6, 8.6), layout="constrained")
    for ri, cond in enumerate(("through body", "direct contact")):
        for ci, (key, lab, scale) in enumerate((("per", "packets wrong of 50", None), ("sym_err", "symbols wrong (%)", "sym"),
                                                ("dprime", "weakest separation of neighbouring levels (d')", None))):
            ax = axs[ri, ci]
            for ni, nm in enumerate(names):
                v = []
                for br in (30, 60, 90):
                    r = next(x for x in rows if x["condition"] == cond and x["bit_rate"] == br and x["config"] == nm)
                    v.append(min(r["dprime"]) if key == "dprime" else 100 * r[key] / r[scale] if scale else r[key])
                xs = np.arange(3) + (ni - (len(names) - 1) / 2) * 0.105
                ax.bar(xs, v, width=0.09, color=col[nm], label=nm if (ri == 0 and ci == 0) else None)
                if key == "per":
                    for xx, vv in zip(xs, v):
                        ax.text(xx, vv + 0.25, f"{vv:.0f}", ha="center", va="bottom", fontsize=PS.FS_TICK * 1.05, color=PS.INK)
            ax.set_xticks(range(3), ["30", "60", "90"])
            ax.set_xlabel("bit rate (bit/s)")
            ax.set_ylabel(lab)
            ax.set_title(f"{cond}", loc="left")
            if key == "per":
                ax.set_ylim(0, max(16, ax.get_ylim()[1]))
    fig.legend(loc="outside lower center", ncols=3)
    fig.suptitle("4-ASK, evaluation recordings: frozen decoder, each adaptive part alone, and combined", x=0.01, ha="left",
                 fontsize=PS.FS_PANEL * 1.3)
    out = os.path.join(OUT, "ablation.png")
    fig.savefig(out, dpi=170)
    print("saved", os.path.relpath(out, HERE))


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    {"sanity": sanity, "dev": dev, "eval": evaluate, "figure": figure, "timing": timing}.get(cmd, lambda: print(__doc__))()
