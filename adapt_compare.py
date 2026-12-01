#!/usr/bin/env python3
"""
The frozen decoder (trx-nopre-2) and the LOCKED adaptive candidate (trx-adapt-1, adapt_candidate_lock.json) on the
same recordings - offline. Nothing is transmitted, no board or tablet is touched, no decoder file is edited and
nothing is written into a run folder. (2026-12-01)

   python adapt_compare.py <run folders> [--note "what this session is"]
        e.g.  python adapt_compare.py 'data_maxtouch/stent_trx_<label>_ask4_*'      (quote the pattern)

There is nothing to set: the candidate's configuration is the one in the lock file, and the tool stops if
decode_trx_adapt.py is not byte for byte the locked file, if its CANDIDATE differs from the lock, or if the frozen
decoder's hash is not the one on record. No parameter is tuned and no other configuration is chosen after a new
recording has been looked at; every run is appended to data_maxtouch/adapt_eval/locked_evaluations.jsonl, so the
order of what was run on what stays on record. A recording that was part of the development or of the first
evaluation is marked 'already used': a result on it is not a result on new data.

How each decoder is run
  frozen      decode_trx_nopre2.decode_run, exactly as the BER tools run it: symbol timing from the known transmitted
              sequence, node list and levels from the whole recording.
  candidate   decode_trx_adapt.decode_recording with Config(**CANDIDATE). It is handed: the scans, the stretch the
              receiver recorded before it prompted (t < meta['t_prompt']), the symbol period, the frame layout and
              frame type of the schedule, the calibrated ladder, and meta['t_first'] as the start of the
              transmission (needed to within about a symbol: measured range -1.5 .. +1.0 symbol periods; in the
              two-laptop set-up the recording tool finds that time from the known sequence). It is NOT handed the
              frozen decoder's timing, node list or feature. The function that prepares these inputs does not open
              the transmitted bits or levels; they are read afterwards, to count errors.
              Per frame it reads scans up to 2.5 symbol periods after the frame's nominal end, nothing later.

Reported for both, per bit rate and pooled: raw BER (code bits before FEC), post-FEC BER (info bits, all frames
sent), SER, PER (CRC failed or any info bit wrong), CRC pass rate, wrong frames that passed the CRC, and the
separability d' of neighbouring levels: |mean_a - mean_b| / sqrt((var_a + var_b) / 2) of the symbol amplitudes, each
divided by the top level the decoder used for its frame, grouped by the level that was sent.
Output: data_maxtouch/adapt_eval/locked_<time>/compare.json and one line in locked_evaluations.jsonl.
"""
from __future__ import annotations

import argparse
import datetime
import fnmatch
import glob
import hashlib
import json
import multiprocessing as mp
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
LOCK = os.path.join(HERE, "adapt_candidate_lock.json")
OUT = os.path.join(HERE, "data_maxtouch", "adapt_eval")
LEDGER = os.path.join(OUT, "locked_evaluations.jsonl")


def check_lock():
    import decode_trx_adapt as A
    import decode_trx_nopre2 as N2
    lock = json.load(open(LOCK))
    sha = hashlib.sha256(open(os.path.join(HERE, "decode_trx_adapt.py"), "rb").read()).hexdigest()
    if sha != lock["decoder"]["sha256"]:
        raise SystemExit("decode_trx_adapt.py is not the locked file (its hash differs from adapt_candidate_lock.json).\n"
                         f"  locked {lock['decoder']['sha256'][:16]}..., commit {lock['decoder']['git_commit'][:10]};  here {sha[:16]}...\n"
                         "  Restore it:  git checkout " + lock["decoder"]["git_commit"][:10] + " -- decode_trx_adapt.py")
    if dict(A.CANDIDATE) != lock["config"]:
        raise SystemExit("decode_trx_adapt.CANDIDATE is not the configuration in the lock file - nothing was run")
    if N2.RULES_SHA != lock["frozen_reference"]["rules_sha"]:
        raise SystemExit(f"decode_trx_nopre2.py has hash {N2.RULES_SHA}, the lock was made against {lock['frozen_reference']['rules_sha']}")
    return lock


def receiver_inputs(d):
    """what the candidate is handed. Reads meta.json, the scans, and the SCHEDULE part of tx_seq.npz (where each
    frame sits and its type). Does not open the transmitted bits ('u') or states ('phase')."""
    import decode_trx_nopre2 as N2
    MF, T, I2O = N2.MF, N2.T, N2.I2O
    meta = json.load(open(os.path.join(d, "meta.json")))
    z = np.load(os.path.join(d, "capture.npz"))
    t, X = z["t"].astype(float), z["X"].astype(float)
    sq = np.load(os.path.join(d, "tx_seq.npz"))
    keys = [str(k) for k in sq["keys"]]
    I2O.use(bool(set(keys) & set(I2O.KEYS)))
    lad = np.asarray(MF.ladder(meta), float)
    per = 2 if len(lad) == 4 else 1
    frames = []
    for i in range(len(sq["enc"])):
        key = keys[sq["enc"][i]]
        ns = T.frame_layout(key)[0]
        frames.append(((int(sq["start"][i]) + ns) // per, (int(sq["length"][i]) - ns) // per, key))
    return dict(t=t, X=X, lead=t < meta["t_prompt"], Ts=meta["plan"]["sym_us"] / 1e6, frames=frames, ladder_db=lad,
                sched_start=meta["t_first"])


def one(d):
    import adapt_eval as E
    import decode_trx_adapt as A
    import decode_trx_nopre2 as N2
    out = dict(dir=os.path.basename(os.path.normpath(d)))
    try:
        # ---- candidate: receiver-side inputs only
        R = receiver_inputs(d)
        res = A.decode_recording(R["t"], R["X"], R["lead"], R["Ts"], R["frames"], R["ladder_db"], R["sched_start"], A.candidate(),
                                 timing=None, frozen_top=None, frozen_feature=None)
        # ---- from here on the truth is read, for counting only
        L = E.load(d)
        cand = E.score(L, res)
        # ---- frozen: the decoder itself, and the harness with every part off for the symbol amplitudes
        fr = N2.decode_run(d, write=False)
        ref = dict(sym_err=fr["symbol_errors"], pre=sum(f["pre_err"] for f in fr["frames"]),
                   per=sum(int(f["decoders"][f["frame"]]["info_err"] > 0 or not f["decoders"][f["frame"]]["crc_ok"]) for f in fr["frames"]))
        froz = E.run_one((d, dict(), False))
        out.update(bit_rate=L["bit_rate"], mod=L["mod"], condition=L["meta"]["args"].get("condition"), M=L["M"],
                   candidate=cand, frozen=froz, frozen_matches_decoder=all(froz[k] == ref[k] for k in ref), frozen_decoder_counts=ref)
    except Exception as e:                              # noqa: BLE001
        out["error"] = f"{type(e).__name__}: {e}"
    return out


def already_used(name):
    import adapt_eval as E
    for setname, pats in E.SETS.items():
        if any(fnmatch.fnmatch(name, p) for p in pats):
            return setname
    return None


def line(o):
    return (f"{o['per']:4d}/{o['frames']:<4d} {100 * o['crc'] / o['frames']:6.1f} % {100 * o['pre'] / o['code']:7.2f} % "
            f"{100 * o['info_err'] / o['info']:8.2f} % {100 * o['sym_err'] / o['sym']:6.2f} %   "
            + "  ".join(f"{x:6.2f}" for x in o["dprime"]) + f"   {o['false']:4d}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("runs", nargs="+", help="run folders (globs ok, quote them)")
    ap.add_argument("--note", default="", help="what these recordings are, for the record")
    a = ap.parse_args()
    import adapt_eval as E
    lock = check_lock()
    dirs = sorted({d for p in a.runs for d in glob.glob(p) if os.path.exists(os.path.join(d, "tx_seq.npz"))}, key=lambda x: x[-15:])
    if not dirs:
        raise SystemExit("no run folders with a recording among these")
    lock_id = f"{lock['decoder']['version']} {lock['decoder']['sha256'][:12]} (commit {lock['decoder']['git_commit'][:10]})"
    print(f"candidate: {lock_id}, locked {lock['locked_at']}, configuration {lock['config']}")
    print(f"frozen:    {lock['frozen_reference']['version']} {lock['frozen_reference']['rules_sha']}")
    used = {os.path.basename(os.path.normpath(d)): already_used(os.path.basename(os.path.normpath(d))) for d in dirs}
    n_used = sum(v is not None for v in used.values())
    if n_used:
        print(f"** {n_used} of {len(dirs)} recordings were ALREADY USED (development / first evaluation): a result on them is not a "
              "result on new data **")
    try:
        os.nice(10)
    except OSError:
        pass
    with mp.get_context("fork").Pool(min(8, len(dirs))) as p:
        res = p.map(one, dirs, chunksize=1)
    good = [r for r in res if "error" not in r]
    for r in res:
        if "error" in r:
            print(f"  skipped {r['dir']}: {r['error']}")
    if not good:
        raise SystemExit("nothing decoded")
    head = (f"{'':34s} {'PER':>9s} {'CRC pass':>8s} {'raw BER':>9s} {'post-FEC':>10s} {'SER':>8s}   d' neighbouring levels"
            f"{'':10s} wrong frames passing the CRC")
    print("\nper recording")
    print(head)
    for r in good:
        tag = f"{r['dir'][10:-16][:30]}"
        mark = "  [already used: " + used[r["dir"]] + "]" if used[r["dir"]] else ""
        for name in ("frozen", "candidate"):
            o = E.pool([r[name]])
            print(f"  {tag if name == 'frozen' else '':30s} {name:9s} {line(o)}" + (mark if name == "frozen" else ""))
        if not r["frozen_matches_decoder"]:
            print(f"    ** the harness's frozen counts differ from decode_trx_nopre2.decode_run {r['frozen_decoder_counts']} - "
                  "the frozen row's separability is not the decoder's **")
    table = []
    print("\npooled")
    print(head)
    groups = sorted({(r["mod"], r["bit_rate"]) for r in good})
    for g in groups + ([("all", 0)] if len(groups) > 1 else []):
        rs = [r for r in good if g[0] == "all" or (r["mod"], r["bit_rate"]) == g]
        if g[0] == "all" and len({r["M"] for r in rs}) > 1:
            continue
        label = "all recordings" if g[0] == "all" else f"{g[0]} {g[1]} bit/s ({len(rs)} recordings)"
        for name in ("frozen", "candidate"):
            o = E.pool([r[name] for r in rs])
            table.append(dict(group=label, decoder=name, **o))
            print(f"  {label if name == 'frozen' else '':30s} {name:9s} {line(o)}")
    print("\nfrozen: timing from the known transmitted sequence, levels and nodes from the whole recording (as in every BER result).")
    print("candidate: blind - no transmitted bit or level, per frame only scans up to 2.5 symbol periods after the frame; start of the\n"
          "transmission taken from the session (meta['t_first']).  d' columns: MAX-MID, MID-MIN, MIN-OFF for 4-ASK.")
    stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    out = os.path.join(OUT, f"locked_{stamp}")
    os.makedirs(out, exist_ok=True)
    slim = lambda o: {k: v for k, v in o.items() if k not in ("amp",)}
    record = dict(time=stamp, lock=lock_id, note=a.note, recordings=[dict(dir=r["dir"], already_used=used[r["dir"]], condition=r.get("condition"),
                  bit_rate=r["bit_rate"], mod=r["mod"], frozen=slim(E.pool([r["frozen"]])), candidate=slim(E.pool([r["candidate"]])),
                  frozen_matches_decoder=r["frozen_matches_decoder"]) for r in good], pooled=table,
                  skipped=[r for r in res if "error" in r])
    json.dump(record, open(os.path.join(out, "compare.json"), "w"), indent=1)
    with open(LEDGER, "a") as f:
        f.write(json.dumps(dict(time=stamp, lock=lock_id, note=a.note, recordings=[r["dir"] for r in good],
                                already_used=n_used, pooled=[dict(group=t["group"], decoder=t["decoder"], per=t["per"], frames=t["frames"],
                                                                  sym_err=t["sym_err"], sym=t["sym"]) for t in table])) + "\n")
    print(f"\nsaved {os.path.relpath(out, HERE)}/compare.json; one line added to {os.path.relpath(LEDGER, HERE)}")


if __name__ == "__main__":
    main()
