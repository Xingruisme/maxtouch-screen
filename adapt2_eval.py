#!/usr/bin/env python3
"""
Offline development of the experimental decoder trx-adapt-2 (decode_trx_adapt2.py), 2026-12-01.
Nothing is transmitted, no board or tablet is touched, no decoder file is edited (the frozen trx-nopre-2 and the
locked candidate trx-adapt-1 are run as references), nothing is written into a run folder.

   python adapt2_eval.py run        every configuration on every development recording (cached; run again to add)
   python adapt2_eval.py table      the tables: recordings and frame counts, per condition and bit rate, per session,
                                    worst session, one setting at a time, leave-one-session-out, provisional targets
   python adapt2_eval.py synth      known drifts and steps added to direct-contact recordings: tracker error and errors
   python adapt2_eval.py acq        the acquisition stage alone: start found, frames counted, idle stretches

ALL recordings that existed on 2026-12-01 01:00 are DEVELOPMENT data (4-ASK, MSP430 ladder board, frames i2o_np,
frames sent back to back, 25 or 40 per recording):
  through body   B1 chest2finger 30 Nov 21:16-21:19 (20 bit/s)      B2 chest2finger 30 Nov 22:43-22:48
                 B3 chest2finger 1 Dec 00:21-00:27
  direct         D1 direct_msp4_battery 30 Nov 20:36-20:54          D2 direct_ask4_battery_sweep 30 Nov 21:58-22:06
                 D3 drct 30 Nov 22:09-22:23 (95 / 100 bit/s)
  extra          T1 Teensy, through body, 24 Nov (30 / 60 bit/s) - another transmitter; shown, never in a total
EXCLUDED: nothing recorded after 2026-12-01 01:00 is opened, and no folder whose label contains one of EXCLUDED.
The session 'belly2finger' of 1 Dec is incomplete (user, 2026-12-01): excluded from development AND evaluation.

Two ways the experimental decoder is run
  start given      as the frozen decoder and the candidate: it is handed the start of the transmission and the
                   frame schedule (every frame is 'detected' by construction)
  own acquisition  decode_trx_adapt2.decode_acquired: scans, symbol period, frame type / length and ladder only.
                   It finds the onset, the symbol phase, the frame offset (by CRC) and the number of frames itself.

How the figures are counted
  frames sent      what the transmitter sent in the recordings looked at (the denominator of PER and goodput)
  detected         frames the receiver declared whose start lies within half a symbol of a frame that was sent
  detection rate   detected / sent;   frame erasure rate = 1 - detection rate
  PER              (frames not detected + detected frames whose CRC fails or that hold a wrong info bit) / sent
  raw BER, post-FEC BER, SER   over the DETECTED frames only, failed-CRC frames included with the bits they decoded
                   to. Frames that were not detected are NOT counted as bit errors.
  effective BER    printed separately and only when frames were not detected: those frames counted as half wrong
                   (an assumption, not a measurement)
  false frames     frames the receiver declared where none was sent (and how many of them passed the CRC)
  goodput          payload bits of the frames that are entirely correct / air time of all frames sent; a frame
                   carries 20 payload bits in 96 code bits -> at most 20 x bit rate / 96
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
OUT = os.path.join(DATA, "adapt_eval", "adapt2")
CACHE = os.path.join(OUT, "runs.json")
CUTOFF = "20261201_010000"              # nothing recorded after this is opened

SESSIONS = {
    "B1": ("through body", ["stent_trx_chest2finger_ask4_10baud_c[01]_20261130_211*"]),
    "B2": ("through body", ["stent_trx_chest2finger_ask4_*baud_c[01]_20261130_224*"]),
    "B3": ("through body", ["stent_trx_chest2finger_ask4_*baud_c[01]_20261201_002[1-7]*"]),
    "D1": ("direct contact", ["stent_trx_direct_msp4_battery_ask4_*baud_c[01]_20261130_20[35]*"]),
    "D2": ("direct contact", ["stent_trx_direct_ask4_battery_sweep_ask4_*baud_c[01]_*"]),
    "D3": ("direct contact", ["stent_trx_drct_ask4_*baud_c[0-4]_20261130_22*"]),
    "T1": ("through body (Teensy)", ["stent_trx_ankle_sitting_still_i2onp_1mA_ask4_15baud_c[01]_*", "stent_trx_ankle_sitting_still_i2onp_1mA_ask4_30baud_c[01]_*"]),
}
CHOOSE_ON = ("B1", "B2", "B3", "D1", "D2", "D3")
EXCLUDED = ("belly2finger",)            # incomplete session (user, 2026-12-01): never opened, for development or evaluation
REFS = ("frozen (trx-nopre-2)", "candidate (trx-adapt-1, locked)", "adapt-2 (start given)", "adapt-2, own acquisition")
DEF = "adapt-2 (start given)"
CONFIGS = {
    "frozen (trx-nopre-2)": ("frozen", None),
    "candidate (trx-adapt-1, locked)": ("cand", None),
    "adapt-2 (start given)": ("a2", {}),
    "adapt-2, own acquisition": ("a2acq", {}),
    # one factor at a time (start given)
    "no change points": ("a2", dict(steps=False)),
    "baseline: rolling median only": ("a2", dict(kf=False)),
    "baseline: slow filter only": ("a2", dict(switch=0.0)),
    "baseline: fast filter only": ("a2", dict(switch=-1.0)),
    "no uncertainty in the probabilities": ("a2", dict(unc=False)),
    "node: 1 candidate": ("a2", dict(n_cand=1)),
    "scan times: raw, guard 1 ms": ("a2", dict(guard_ms=1.0)),
    "own acquisition, guard 1 ms": ("a2acq", dict(guard_ms=1.0)),
    "scan times: regular grid, guard 1 ms (earlier default)": ("a2", dict(retime=True, guard_ms=1.0)),
}


def recordings(sess):
    out = []
    for pat in SESSIONS[sess][1]:
        for d in sorted(glob.glob(os.path.join(DATA, pat))):
            if d[-15:] > CUTOFF or any(x in os.path.basename(d) for x in EXCLUDED):
                continue
            try:
                m = json.load(open(os.path.join(d, "meta.json")))
            except (OSError, ValueError):
                continue
            if (m.get("recorded_s") or 0) >= m["plan"].get("total_s", 1e9) + 5 and m.get("start_from", "correlation") == "correlation":
                out.append(d)
    return out


def a2_tag():
    """identifies the experimental decoder's CODE (comments and docstrings do not count)"""
    import ast
    import hashlib
    tree = ast.parse(open(os.path.join(HERE, "decode_trx_adapt2.py")).read())
    for node in ast.walk(tree):
        body = getattr(node, "body", None)
        if isinstance(body, list) and body and isinstance(body[0], ast.Expr) and isinstance(getattr(body[0], "value", None), ast.Constant) \
                and isinstance(body[0].value.value, str):
            body.pop(0)
    return hashlib.sha256(ast.dump(tree).encode()).hexdigest()[:8]


def ckey(rec, name):
    return f"{rec}|{name}" + (f"|{a2_tag()}" if CONFIGS[name][0].startswith("a2") else "")


KEYS = ("frames", "detected", "declared", "unmatched", "unmatched_crc", "per", "crc", "false", "pre", "code", "info_err", "info", "sym_err", "sym")


def score_acquired(L, res):
    """frames the receiver declared itself against the frames that were sent. A declared frame is DETECTED when its
    start (on the receiver's clock) lies within half a symbol of the start of a sent frame; bits, code bits and
    symbols are counted over the detected frames only; a sent frame nobody declared is a packet error, not bit errors."""
    tau, eps = L["timing"]                              # the truth (known sequence): for counting only
    Ts = L["Ts"]
    true_start = np.array([tau + k0 * Ts * (1 + eps) for k0, nb, _ in L["frames"]])
    o = dict.fromkeys(KEYS, 0)
    o.update(frames=len(L["frames"]), declared=len(res))
    hit, bad = set(), 0
    for r in res:
        T0 = r["tau"] + (r["k0"] + r["shift"]) * Ts
        i = int(np.argmin(np.abs(true_start - T0)))
        if abs(true_start[i] - T0) > 0.5 * Ts or i in hit:
            o["unmatched"] += 1
            o["unmatched_crc"] += int(r["crc_ok"])
            continue
        hit.add(i)
        k0, nb, _ = L["frames"][i]
        ie = int(np.sum(r["bits"] != L["u"][i]))
        bad += int(not r["crc_ok"] or ie > 0)
        o["crc"] += int(r["crc_ok"])
        o["false"] += int(r["crc_ok"] and ie > 0)
        o["pre"] += int(np.sum(r["code"] != L["code"][i]))
        o["code"] += len(L["code"][i])
        o["info_err"] += ie
        o["info"] += len(L["u"][i])
        o["sym_err"] += int(np.sum(r["sym"] != L["lv"][k0:k0 + nb]))
        o["sym"] += nb
    o["detected"] = len(hit)
    o["per"] = o["frames"] - o["detected"] + bad
    return o


def run_one(task):
    d, name = task
    import adapt_compare as AC
    import adapt_eval as E
    kind, kw = CONFIGS[name]
    t0 = time.time()
    L = E.load(d)                                       # the truth: for counting only
    extra = {}
    if kind == "frozen":
        o = E.run_one((d, dict(), False))
    else:
        R = AC.receiver_inputs(d)
        if kind == "cand":
            import decode_trx_adapt as A1
            res = A1.decode_recording(R["t"], R["X"], R["lead"], R["Ts"], R["frames"], R["ladder_db"], R["sched_start"], A1.candidate())
            o = E.score(L, res)
        elif kind == "a2":
            import decode_trx_adapt2 as A2
            res = A2.decode_recording(R["t"], R["X"], R["lead"], R["Ts"], R["frames"], R["ladder_db"], R["sched_start"], A2.Config(**kw))
            o = E.score(L, res)
            extra = dict(cuts=sum(len(r["track"]["cuts"]) for r in res))
        else:                                           # own acquisition: handed the scans and the protocol, nothing about the start
            import decode_trx_adapt2 as A2
            key, nb = R["frames"][0][2], R["frames"][0][1]
            acq, res = A2.decode_acquired(R["t"], R["X"], R["Ts"], key, nb, R["ladder_db"], A2.Config(**kw))
            o = score_acquired(L, res)
            extra = dict(acq={k: (float(v) if isinstance(v, (float, np.floating)) else v) for k, v in acq.items() if k != "lead"})
            if acq["found"]:
                extra["acq"]["start_err_sym"] = float((acq["sched_start"] + acq["phase"] - L["timing"][0]) / L["Ts"])
    keep = {k: o.get(k, o["frames"] if k in ("detected", "declared") else 0) for k in KEYS}
    keep.update(bit_rate=L["bit_rate"], seconds=round(time.time() - t0, 1), **extra)
    return os.path.basename(d), name, keep


def run():
    os.makedirs(OUT, exist_ok=True)
    cache = json.load(open(CACHE)) if os.path.exists(CACHE) else {}
    tasks = []
    for s in SESSIONS:
        for d in recordings(s):
            for name in CONFIGS:
                if ckey(os.path.basename(d), name) not in cache:
                    tasks.append((d, name))
    print(f"{len(tasks)} decodes to do ({len(cache)} cached)", flush=True)
    if not tasks:
        return
    try:
        os.nice(15)
    except OSError:
        pass
    workers = int(os.environ.get("ADAPT2_WORKERS", "6"))
    with mp.get_context("fork").Pool(workers) as p:
        for n, (rec, name, keep) in enumerate(p.imap_unordered(run_one, tasks, chunksize=1), 1):
            cache[ckey(rec, name)] = keep
            if n % 40 == 0 or n == len(tasks):
                json.dump(cache, open(CACHE, "w"))
                print(f"  {n}/{len(tasks)}", flush=True)
    json.dump(cache, open(CACHE, "w"))


def pooled(rows):
    o = dict.fromkeys(KEYS, 0)
    for r in rows:
        for k in o:
            o[k] += r.get(k, r["frames"] if k in ("detected", "declared") else 0)
    return o


def cells(cache, sess, name, rate=None):
    out = []
    for d in recordings(sess):
        r = cache.get(ckey(os.path.basename(d), name))
        if r and (rate is None or r["bit_rate"] == rate):
            out.append(r)
    return out


def pct(a, b):
    return 100.0 * a / b if b else float("nan")


def fmt(o, rate=None):
    s = (f"PER {o['per']:3d}/{o['frames']:<4d} = {pct(o['per'], o['frames']):5.2f} %  detected {o['detected']:3d}/{o['frames']:<3d}  raw {pct(o['pre'], o['code']):5.2f} %  "
         f"post-FEC {pct(o['info_err'], o['info']):5.2f} %  SER {pct(o['sym_err'], o['sym']):5.2f} %  CRC pass {pct(o['crc'], o['frames']):5.1f} %")
    if rate:
        s += f"  goodput {(o['frames'] - o['per']) * 20 / (o['frames'] * 96 / rate):5.2f} of {20 * rate / 96:5.2f} bit/s"
    if o["detected"] < o["frames"]:
        lost = o["frames"] - o["detected"]
        s += (f"\n{'':40s}effective BER if the {lost} undetected frames are counted as half wrong (assumption): raw "
              f"{pct(o['pre'] + 48 * lost, o['code'] + 96 * lost):.2f} %, post-FEC {pct(o['info_err'] + 24 * lost, o['info'] + 48 * lost):.2f} %")
    return s


COND = (("through body", ("B1", "B2", "B3")), ("direct contact", ("D1", "D2", "D3")), ("through body (Teensy)", ("T1",)))


def table():
    cache = json.load(open(CACHE))
    names = [n for n in CONFIGS if all(ckey(os.path.basename(d), n) in cache for s in SESSIONS for d in recordings(s))]
    missing = [n for n in CONFIGS if n not in names]
    if missing:
        print("not run yet with this decoder file (python adapt2_eval.py run):", ", ".join(missing), "\n")
    refs = [n for n in REFS if n in names]
    print("== 0. the development recordings and their frames (frames sent = the denominator of every PER below)")
    rates = sorted({r["bit_rate"] for s in SESSIONS for r in cells(cache, s, refs[0])})
    print(f"  {'session':28s} recordings  " + " ".join(f"{r:>4d}" for r in rates) + "  bit/s    frames")
    count = {}
    for cond, sess in COND:
        for s in sess:
            rows = cells(cache, s, refs[0])
            per_rate = {r: sum(x["frames"] for x in rows if x["bit_rate"] == r) for r in rates}
            count[s] = sum(per_rate.values())
            print(f"  {s + '  ' + cond:28s} {len(rows):6d}      " + " ".join(f"{per_rate[r] or '':>4}" for r in rates) + f"          {count[s]:5d}")
    body, direct = sum(count[s] for s in ("B1", "B2", "B3")), sum(count[s] for s in ("D1", "D2", "D3"))
    print(f"  through body {body} frames, direct contact {direct} frames, together {body + direct} (the Teensy session, {count['T1']} frames, is in no total)")
    print(f"  excluded: every recording after {CUTOFF} and every label containing {', '.join(EXCLUDED)}")
    for n in names:                                     # every configuration must have seen exactly these frames
        got = {s: pooled(cells(cache, s, n))["frames"] for s in SESSIONS}
        assert got == count, (n, got, count)
    print("\n== A. per condition and bit rate (all development sessions of the condition)")
    for cond, sess in COND:
        for rate in sorted({r["bit_rate"] for s in sess for r in cells(cache, s, refs[0])}):
            print(f"\n  {cond}, {rate} bit/s")
            for n in refs:
                rows = [r for s in sess for r in cells(cache, s, n, rate)]
                print(f"    {n:34s} {fmt(pooled(rows), rate)}")
    print("\n== B. per session (all its bit rates), totals, and the worst session")
    for n in refs:
        line, worst, tot = f"  {n:34s}", (None, -1), {}
        for s in SESSIONS:
            o = pooled(cells(cache, s, n))
            tot[s] = o
            line += f" {s} {o['per']:2d}/{o['frames']:<3d}"
            p = pct(o["per"], o["frames"])
            if s in CHOOSE_ON and p > worst[1]:
                worst = (s, p, pct(o["pre"], o["code"]), pct(o["info_err"], o["info"]))
        b = pooled([tot[s] for s in ("B1", "B2", "B3")])
        dd = pooled([tot[s] for s in ("D1", "D2", "D3")])
        print(line + f"\n{'':36s} through body {b['per']}/{b['frames']}, direct {dd['per']}/{dd['frames']}, together {b['per'] + dd['per']}/{b['frames'] + dd['frames']};"
              f"   worst session {worst[0]}: PER {worst[1]:.1f} %, raw BER {worst[2]:.2f} %, post-FEC {worst[3]:.2f} %")
    if "adapt-2, own acquisition" in names:
        print("\n== B2. own acquisition, per recording")
        rows = [(s, os.path.basename(d), cache[ckey(os.path.basename(d), "adapt-2, own acquisition")]) for s in SESSIONS for d in recordings(s)]
        found = [r for _, _, r in rows if r["acq"]["found"]]
        err = np.array([r["acq"]["start_err_sym"] for r in found])
        print(f"  transmission found and frame offset accepted in {len(found)} of {len(rows)} recordings; start of the first frame off by "
              f"{err.min():+.2f} .. {err.max():+.2f} symbols (median {np.median(err):+.2f}); frames declared {sum(r['declared'] for _, _, r in rows)}, "
              f"sent {sum(r['frames'] for _, _, r in rows)}, detected {sum(r['detected'] for _, _, r in rows)}, declared where none was sent "
              f"{sum(r['unmatched'] for _, _, r in rows)} (of these passing the CRC: {sum(r['unmatched_crc'] for _, _, r in rows)})")
        print(f"  onsets tried before the accepted one (false alarms dropped by the CRC test): {sum(r['acq']['onsets_tried'] - 1 for r in found)};"
              f"  CRC passes at the accepted offset: {sorted(set(r['acq']['crc_at_offset'] for r in found))} of 4;"
              f"  recordings where an offset that is not the same alignment a whole frame away also passed a CRC: "
              f"{sum(any((q - r['acq']['offset']) % 48 for q in r['acq']['other_offsets_with_a_pass']) for r in found)}")
        for s, rec, r in rows:
            if not r["acq"]["found"] or r["detected"] != r["frames"] or r["unmatched"]:
                print(f"    {s} {rec[10:-16]}: found {r['acq']['found']}, declared {r['declared']}, detected {r['detected']}/{r['frames']}, declared where none was sent {r['unmatched']}")
    print("\n== B3. wrong frames that passed the CRC, and abrupt changes declared (all 39 recordings)")
    for n in names:
        rr = [cache[ckey(os.path.basename(d), n)] for s in SESSIONS for d in recordings(s)]
        print(f"  {n:56s} wrong frames with CRC ok {sum(r['false'] for r in rr)}" + (f"   change points declared {sum(r['cuts'] for r in rr)}" if "cuts" in rr[0] else ""))
    print("\n== C. one setting changed at a time, start given (packets wrong / frames per session; symbols wrong over the six sessions)")
    print(f"  {'setting':56s} " + " ".join(f"{s:>8s}" for s in SESSIONS) + "   body  direct  symbols wrong")
    summary = {}
    for n in names:
        tot = {s: pooled(cells(cache, s, n)) for s in SESSIONS}
        summary[n] = tot
        row = f"  {n:56s} " + " ".join(f"{str(tot[s]['per']) + '/' + str(tot[s]['frames']):>8s}" for s in SESSIONS)
        print(row + f"   {sum(tot[s]['per'] for s in ('B1', 'B2', 'B3')):4d}   {sum(tot[s]['per'] for s in ('D1', 'D2', 'D3')):4d}     {sum(tot[s]['sym_err'] for s in CHOOSE_ON):5d}")
    print("\n== D. leave-one-session-out: the adapt-2 setting (start given) with the fewest packet errors on the other sessions, applied to the one left out")
    a2 = [n for n in names if CONFIGS[n][0] == "a2"]
    tot_cv = dict(per=0, frames=0)
    for s in CHOOSE_ON:
        others = [x for x in CHOOSE_ON if x != s]
        best = min(a2, key=lambda n: (sum(summary[n][x]["per"] for x in others), sum(summary[n][x]["sym_err"] for x in others)))
        o = summary[best][s]
        tot_cv["per"] += o["per"]
        tot_cv["frames"] += o["frames"]
        print(f"  {s}: chosen '{best}' -> {o['per']}/{o['frames']}  (frozen {summary[REFS[0]][s]['per']}, candidate {summary[REFS[1]][s]['per']}, adapt-2 as set {summary[DEF][s]['per']})")
    print(f"  all six sessions, each with a setting chosen without it: {tot_cv['per']}/{tot_cv['frames']} packets wrong "
          f"(adapt-2 as set: {sum(summary[DEF][s]['per'] for s in CHOOSE_ON)}/{tot_cv['frames']})")
    tgt = "adapt-2, own acquisition" if "adapt-2, own acquisition" in names else DEF
    print(f"\n== E. against the provisional targets (raw BER < 1 %, post-FEC BER < 0.1 %, PER < 1 %): {tgt}")
    for cond, sess in COND[:2]:
        for rate in sorted({r["bit_rate"] for s in sess for r in cells(cache, s, tgt)}):
            o = pooled([r for s in sess for r in cells(cache, s, tgt, rate)])
            raw, post, per = pct(o["pre"], o["code"]), pct(o["info_err"], o["info"]), pct(o["per"], o["frames"])
            print(f"  {cond:15s} {rate:3d} bit/s ({o['frames']:3d} frames, {o['detected']} detected): raw {raw:5.2f} % {'ok ' if raw < 1 else 'NO '}  "
                  f"post-FEC {post:5.2f} % ({o['info_err']}/{o['info']} bits) {'ok ' if post < 0.1 else 'NO '}  PER {per:5.2f} % ({o['per']}) {'ok' if per < 1 else 'NO'}")


# ================================================================ synthetic drift (ground truth known)
DISTURB = {
    "none": lambda u, rng: 0 * u,
    "slow ramps, 5 %/s (+-20 %)": lambda u, rng: 0.20 * (2 * np.abs(((u / 16.0) % 1.0) - 0.5) * 2 - 1),
    "fast ramps, 20 %/s (+-40 %)": lambda u, rng: 0.40 * (2 * np.abs(((u / 8.0) % 1.0) - 0.5) * 2 - 1),
    "sine, 30 %, period 4 s": lambda u, rng: 0.30 * np.sin(2 * np.pi * u / 4.0),
    "steps of 50 % every 5 s": lambda u, rng: 0.50 * ((np.floor(u / 5.0) % 2) == 1),
    "steps of 150 % every 5 s": lambda u, rng: 1.50 * ((np.floor(u / 5.0) % 2) == 1),
    "random walk, 10 % per sqrt(s)": lambda u, rng: np.concatenate([[0], np.cumsum(rng.normal(0, 0.10, len(u) - 1) * np.sqrt(np.maximum(np.diff(u), 0)))]),
}


def synth_one(task):
    d, dname = task
    import adapt_compare as AC
    import adapt_eval as E
    import decode_trx_adapt as A1
    import decode_trx_adapt2 as A2
    N2 = A1.N2
    MF, T = N2.MF, N2.T
    L = E.load(d)
    R = AC.receiver_inputs(d)
    t, X0 = L["t"], L["X"]
    ll = np.median(X0[L["lead"]], axis=0)
    jmax = int(np.argmax(np.percentile(np.abs(X0 - ll), 99, axis=0)))
    full = float(np.percentile(np.abs(X0[:, jmax] - ll[jmax]), 99))          # full level of the strongest node [counts]
    u = np.maximum(t - (L["t_first"] + 1.0), 0.0)                             # the disturbance starts 1 s into the transmission
    rng = np.random.default_rng(7)
    bs = DISTURB[dname](u, rng) * full
    X = X0 + bs[:, None]                                                     # the same known movement on every node
    out = dict(rec=os.path.basename(d)[10:-16], bit_rate=L["bit_rate"], disturbance=dname, full=full)
    # frozen: its own steps on the disturbed readings (the harness with every part off = trx-nopre-2)
    top, y, lead = T.front(dict(L["meta"], modulation="fsk"), t, X)
    tau, eps, _ = T.timing_keyed(t, y, L["t_first"], L["Ts"], 10 ** (L["lad"][L["lv"]] / 20))
    feat = {j: MF.scan_feature(X, j, lead) for j in top}
    rf = A1.decode_recording(t, X, lead, L["Ts"], L["frames"], L["lad"], L["t_first"], A1.Config(), timing=(tau, eps), frozen_top=list(top), frozen_feature=feat)
    rc = A1.decode_recording(t, X, R["lead"], R["Ts"], R["frames"], R["ladder_db"], R["sched_start"], A1.candidate())
    r2 = A2.decode_recording(t, X, R["lead"], R["Ts"], R["frames"], R["ladder_db"], R["sched_start"], A2.Config())
    r0 = A2.decode_recording(t, X, R["lead"], R["Ts"], R["frames"], R["ladder_db"], R["sched_start"], A2.Config(steps=False))
    for nm, res in (("frozen", rf), ("candidate", rc), ("adapt2", r2), ("adapt2_nosteps", r0)):
        o = E.score(L, res)
        out[nm] = {k: o[k] for k in ("per", "frames", "sym_err", "sym", "pre", "code", "info_err", "info")}
    acq, ra = A2.decode_acquired(t, X, R["Ts"], R["frames"][0][2], R["frames"][0][1], R["ladder_db"], A2.Config())
    out["adapt2_acq"] = {k: v for k, v in score_acquired(L, ra).items() if k in ("per", "frames", "detected", "unmatched", "sym_err", "sym")}
    # tracker error against the truth (level before the transmission + the added movement), on the node each used
    def err(res, which):
        e = []
        for i, r in enumerate(res):
            k0, nb, _ = L["frames"][i]
            j = r["nodes"][0]
            t0, t1 = L["t_first"] + k0 * L["Ts"] - 2.5 * L["Ts"], L["t_first"] + (k0 + nb) * L["Ts"] + 2.5 * L["Ts"]
            sel = (t >= t0) & (t < t1)
            inner = (t[sel] >= L["t_first"] + k0 * L["Ts"]) & (t[sel] < L["t_first"] + (k0 + nb) * L["Ts"])
            b = A1.baseline_frame(t, X[:, j], t0, t1, "rollmed", 2.0, ll[j]) if which == "candidate" else r["track"]["b"]
            e.append((b - (ll[j] + bs[sel]))[inner])
        e = np.concatenate(e)
        return dict(rms=float(100 * np.sqrt(np.mean(e ** 2)) / full), p95=float(100 * np.percentile(np.abs(e), 95) / full))
    out["candidate"]["tracker"] = err(rc, "candidate")
    out["adapt2"]["tracker"] = err(r2, "adapt2")
    return out


def synth():
    ds = [sorted(glob.glob(os.path.join(DATA, f"stent_trx_direct_ask4_battery_sweep_ask4_{b}baud_c0_*")))[-1] for b in (15, 30, 45)]
    try:
        os.nice(15)
    except OSError:
        pass
    with mp.get_context("fork").Pool(int(os.environ.get("ADAPT2_WORKERS", "6"))) as p:
        res = p.map(synth_one, [(d, n) for d in ds for n in DISTURB], chunksize=1)
    os.makedirs(OUT, exist_ok=True)
    json.dump(res, open(os.path.join(OUT, "synth.json"), "w"), indent=1)
    print("known movement of the resting level added to direct-contact recordings (same on every node; % = of the full level).")
    print("packets wrong of 25 (symbols wrong %);  tracker error rms / 95th percentile, % of the full level;")
    print("'no cp' = adapt-2 without the change-point step; 'own acq' = adapt-2 finding the start itself (detected frames of 25)\n")
    for dn in DISTURB:
        print(f"  {dn}")
        for r in [x for x in res if x["disturbance"] == dn]:
            f, c, a = r["frozen"], r["candidate"], r["adapt2"]
            ser = lambda o: 100 * o["sym_err"] / o["sym"]
            print(f"     {r['bit_rate']:3d} bit/s:  frozen {f['per']:2d} ({ser(f):5.2f} %)   candidate {c['per']:2d} ({ser(c):5.2f} %) tracker {c['tracker']['rms']:5.2f} / {c['tracker']['p95']:5.2f}"
                  f"   adapt-2 {a['per']:2d} ({ser(a):5.2f} %) tracker {a['tracker']['rms']:5.2f} / {a['tracker']['p95']:5.2f}"
                  f"   no cp {r['adapt2_nosteps']['per']:2d}   own acq {r['adapt2_acq']['per']:2d} (detected {r['adapt2_acq']['detected']})")
    print(f"\nsaved {os.path.relpath(OUT, HERE)}/synth.json")


# ================================================================ the acquisition stage alone
def acq_one(d):
    import adapt_compare as AC
    import adapt_eval as E
    import decode_trx_adapt2 as A2
    R = AC.receiver_inputs(d)
    key, nb = R["frames"][0][2], R["frames"][0][1]
    cfg = A2.Config()
    a = A2.acquire(R["t"], R["X"], R["Ts"], key, nb, R["ladder_db"], cfg)
    L = E.load(d)                                       # the truth: for scoring only
    tau = L["timing"][0]
    idle = R["t"] < L["t_first"] - 0.5                  # everything recorded up to 0.5 s before the transmission
    i = A2.acquire(R["t"][idle], R["X"][idle], R["Ts"], key, nb, R["ladder_db"], cfg)
    return dict(rec=os.path.basename(d)[10:-16], bit_rate=L["bit_rate"], found=a["found"], frames_sent=len(L["frames"]), frames_counted=a["n_frames"],
                onsets_tried=a["onsets_tried"], start_err_sym=float((a["sched_start"] + a["phase"] - tau) / L["Ts"]) if a["found"] else None,
                onset_late_sym=float((a["onset_time"] - tau) / L["Ts"]) if a["found"] else None, crc=a.get("crc_at_offset"), offset=a.get("offset"),
                idle_s=float(R["t"][idle][-1] - R["t"][0]) if idle.any() else 0.0, idle_onsets=i["onsets_tried"], idle_locked=i["found"])


def acq():
    tasks = [(s, d) for s in SESSIONS for d in recordings(s)]
    with mp.get_context("fork").Pool(int(os.environ.get("ADAPT2_WORKERS", "6"))) as p:
        res = p.map(acq_one, [d for _, d in tasks], chunksize=1)
    os.makedirs(OUT, exist_ok=True)
    json.dump(res, open(os.path.join(OUT, "acquisition.json"), "w"), indent=1)
    print("acquisition alone (decode_trx_adapt2.acquire): scans, symbol period, frame type and ladder given; no start time, no sequence")
    for cond, sess in COND:
        rs = [r for (s, _), r in zip(tasks, res) if s in sess]
        f = [r for r in rs if r["found"]]
        e = np.array([r["start_err_sym"] for r in f])
        print(f"  {cond:22s} {len(rs):2d} recordings: found {len(f)}, frame count right in {sum(r['frames_counted'] == r['frames_sent'] for r in f)}, "
              f"first frame off by {e.min():+.2f} .. {e.max():+.2f} symbols; onsets dropped before the accepted one {sum(r['onsets_tried'] - 1 for r in f)}; "
              f"idle stretches {sum(r['idle_s'] for r in rs):.0f} s: {sum(r['idle_onsets'] for r in rs)} onsets, {sum(r['idle_locked'] for r in rs)} accepted")


if __name__ == "__main__":
    {"run": run, "table": table, "synth": synth, "acq": acq}.get(sys.argv[1] if len(sys.argv) > 1 else "", lambda: print(__doc__))()
