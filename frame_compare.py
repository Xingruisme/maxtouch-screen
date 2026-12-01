#!/usr/bin/env python3
"""
Frame layouts compared OFFLINE on the existing recordings (2026-12-01): rate 2/3 against rate 1/2 with the same header,
payload and CRC. Nothing is transmitted, no decoder file is edited, the default frame of the BER tools is unchanged.

   version 2   i2o_r23_c8   header 3|3|4, payload 16, CRC-8, rate 2/3: 34 info -> 52 code bits = 26 4-ASK symbols
   version 3   i2o_r12_c8   the same 34 info bits at rate 1/2:          34 info -> 68 code bits = 34 4-ASK symbols
   reference   i2o_np       the frame the recordings were made with (48 info bits, CRC-16, rate 1/2, 48 symbols)

No recording of version 2 or 3 exists. What this tool does instead - a RE-FRAMING of the recorded symbol streams:
  - A recording is one unbroken stream of 4-ASK symbols (frames back to back). The stream is cut again into frames of
    the layout under test (26 or 34 symbols), with fresh random info bits and that layout's CRC and code.
  - The symbols on air were of course those of the recorded frames, not of the new ones. The difference is taken out
    where the code bits' soft values leave the demodulator: each soft value's sign is flipped where the code bit that
    was sent differs from the code bit the new frame would have sent. This is what a scrambler known to both ends
    does, and for a linear code it is exact: with the recorded layout itself the re-framed results must equal the
    ordinary ones (checked by `table`, first block).
  - Everything before the soft values is the real thing: the scans, the timing, baseline, gain, node choice and the
    symbol probabilities of the decoder, now working on frames of the new length. Everything after is the layout's
    own decoder: Viterbi for that code, that CRC. A frame decoded at a wrong alignment gets soft values that do not
    belong to any frame, as it would on air.
  - The transmitted bits are used for the sign flips (the 'scrambler') and for counting errors. No decision of a
    decoder sees them.
Limits: the levels on air follow the recorded frames' data, not the new frames' (level statistics are those of
random data either way); a stream ends inside a frame of the new length (the last 4 or 10 symbols belong to no
frame: a frame the receiver declares there is listed apart, not counted, and the frozen decoder's level fit, which
runs over the whole recording, still includes them - without them it lands on wrong levels in one recording); 4-ASK on the MSP430 ladder board only; all
recordings are DEVELOPMENT data (decode_trx_adapt2 was developed on them), so this is a comparison, not an evaluation.

Decoders
  frozen       trx-nopre-2 (decode_trx_nopre2.py), start of the transmission given by the tool as in every BER run
  adapt-2      decode_trx_adapt2.py (experimental, not locked), start given
  adapt-2 acq  the same with its own acquisition: onset, symbol phase, frame offset by CRC, frame count - handed the
               scans, the symbol period, the frame length and the ladder, nothing about the start

Counting (as adapt2_eval.py): frames sent = the frames of the new layout that fit the stream. A declared frame is
DETECTED when its start lies within half a symbol of a sent frame's. PER = (undetected + detected with any wrong info
bit or a failing CRC) / sent. Raw BER, BER after FEC and SER over the detected frames only. False CRC accept = a
detected frame whose CRC passes with wrong info bits, or a frame declared where none was sent whose CRC passes.
Goodput = payload bits of the frames delivered right (CRC passes, no wrong bit) / time on air of the whole stream.

   python frame_compare.py run       all decodes (cached in data_maxtouch/frame_compare/runs.json; FC_WORKERS=6)
   python frame_compare.py table     tables -> data_maxtouch/frame_compare/tables.txt
   python frame_compare.py figure    PER and goodput per bit rate -> data_maxtouch/frame_compare/compare.png, and PER, BER
                                     after FEC and raw BER (start given) -> compare_ber_per.png
"""
from __future__ import annotations

import json
import multiprocessing as mp
import os
import shutil
import sys
import tempfile
import zlib

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
OUT = os.path.join(HERE, "data_maxtouch", "frame_compare")
CACHE = os.path.join(OUT, "runs.json")
LAYOUTS = (("recorded frame (48 info, CRC-16, rate 1/2)", "i2o_np"),
           ("version 2 (34 info, CRC-8, rate 2/3)", "i2o_r23_c8"),
           ("version 3 (34 info, CRC-8, rate 1/2)", "i2o_r12_c8"))
DECODERS = (("frozen, start given", "frozen"), ("adapt-2, start given", "a2"), ("adapt-2, own acquisition", "a2acq"))
KEYS = ("frames", "detected", "declared", "unmatched", "unmatched_crc", "tail", "per", "crc", "false", "good", "pre", "code",
        "info_err", "info", "sym_err", "sym")
RUN_VERSION = "2"                               # raise when the re-framing or the counting changes (cache key)
CTX = {}                                        # the re-framing of the recording a worker is decoding


def _soft_decode(key, post, M):
    """decode_trx_adapt.soft_decode for the re-framed stream: the frame's first symbol is where the decoder last
    cut symbols (CTX['start']); soft values are re-signed to the layout's code bits, then that layout's code and CRC"""
    import decode_trx_adapt as A1
    s = A1.MF.state_soft(post, M)
    dd = 2 * np.arctanh(np.clip(-s, -1 + 1e-12, 1 - 1e-12))
    p = int(round((CTX["start"] - CTX["tau"]) / (CTX["Ts"] * (1 + CTX["eps"]))))
    idx = 2 * p + np.arange(len(dd))
    ok = (idx >= 0) & (idx < len(CTX["mask"]))
    flip = np.where(ok, CTX["mask"][np.clip(idx, 0, len(CTX["mask"]) - 1)], 0).astype(float)      # float: 1 - 2 * uint8 wraps
    dd = dd * (1 - 2 * flip)
    bits = CTX["fec"].decode(dd)[0]
    return bits, bool(A1.F.crc_ok(bits)[0]), (dd < 0).astype(np.uint8)


def _decode_frame(key, d, u):
    """decode_trx_tablet.decode_frame for the re-framed stream (the frozen decoder hands over the frame's info bits
    for counting; they name the frame)"""
    import decode_trx_adapt as A1
    i = CTX["index"].get(np.asarray(u, np.uint8).tobytes(), -1)
    n = CTX["n_code"]
    if i < 0 or len(d) != n:                                         # the end of the stream (see frozen()): not a frame
        return 0, 0, {key: dict(info_err=0, crc_ok=False)}
    sent = CTX["x"][i * n:(i + 1) * n]                               # what was on air: for the raw (pre-FEC) count
    pre = int(np.sum((d < 0).astype(np.uint8) != sent))
    bits = CTX["fec"].decode(d * (1 - 2 * CTX["mask"][i * n:(i + 1) * n].astype(float)))[0]
    return pre, n, {key: dict(info_err=int(np.sum(bits != u)), crc_ok=bool(A1.F.crc_ok(bits)[0]))}


def reframe(d, key):
    """the recording's stream cut into frames of layout `key` -> the truth of the re-framed stream (CTX)"""
    import adapt_eval as E
    import decode_trx_nopre2 as N2
    I2O, TV2 = N2.I2O, N2.TV2
    I2O.select([I2O.KEY_NP])
    L = E.load(d)
    sq = np.load(os.path.join(d, "tx_seq.npz"))
    x = np.unpackbits(sq["phase"])[:int(sq["n_phase"])].astype(np.uint8)       # states on air = code bits of the recorded frames
    assert [k0 for k0, _, _ in L["frames"]] == [i * L["frames"][0][1] for i in range(len(L["frames"]))], "frames are not back to back"
    I2O.select([key])
    fec = TV2.make_fec(key)
    n_code, n_info = I2O.n_code(key), I2O.n_info(key)
    nf = len(x) // n_code
    rng = np.random.default_rng([zlib.crc32(os.path.basename(d).encode()), zlib.crc32(key.encode())])
    u = I2O.crc_pair(key)[0](rng.integers(0, 2, (nf, n_info - I2O.crc_len(key))).astype(np.uint8))
    code = fec.encode(u)
    mask = (x[:nf * n_code] ^ code.reshape(-1)).astype(np.uint8)
    tau, eps = L["timing"]
    CTX.clear()
    CTX.update(key=key, fec=fec, n_code=n_code, nb=n_code // 2, nf=nf, u=u, code=code, x=x, mask=mask, tau=tau, eps=eps, Ts=L["Ts"],
               lv=L["lv"], n_sym=len(x) // 2, index={u[i].tobytes(): i for i in range(nf)}, start=tau,
               payload=dict(I2O.fields(key))["payload"], L=L)
    assert len(CTX["index"]) == nf, "two frames with the same info bits"
    return CTX


def score(res):
    """declared frames against the frames of the re-framed stream"""
    C = CTX
    Ts, nb = C["Ts"], C["nb"]
    true_start = C["tau"] + np.arange(C["nf"]) * nb * Ts * (1 + C["eps"])
    tail = C["tau"] + C["nf"] * nb * Ts * (1 + C["eps"])                # from here on the stream holds no whole frame
    o = dict.fromkeys(KEYS, 0)
    o.update(frames=C["nf"], declared=len(res))
    hit, bad = set(), 0
    for r in res:
        T0 = r["tau"] + (r["k0"] + r["shift"]) * Ts
        i = int(np.argmin(np.abs(true_start - T0)))
        if abs(true_start[i] - T0) > 0.5 * Ts or i in hit:
            if T0 > tail - 0.5 * Ts:
                o["tail"] += 1                                          # the end of the stream, cut by this tool
            else:
                o["unmatched"] += 1
                o["unmatched_crc"] += int(r["crc_ok"])
            continue
        hit.add(i)
        ie = int(np.sum(r["bits"] != C["u"][i]))
        bad += int(not r["crc_ok"] or ie > 0)
        o["crc"] += int(r["crc_ok"])
        o["false"] += int(r["crc_ok"] and ie > 0)
        o["good"] += int(r["crc_ok"] and ie == 0)
        o["pre"] += int(np.sum(r["code"] != C["code"][i]))
        o["code"] += C["n_code"]
        o["info_err"] += ie
        o["info"] += C["u"].shape[1]
        o["sym_err"] += int(np.sum(r["sym"] != C["lv"][i * nb:(i + 1) * nb]))
        o["sym"] += nb
    o["detected"] = len(hit)
    o["per"] = o["frames"] - o["detected"] + bad
    return o


def frozen(d):
    """trx-nopre-2 on a view of the run folder whose schedule is the re-framed one"""
    import decode_trx_nopre2 as N2
    C = CTX
    v = tempfile.mkdtemp(prefix="frame_compare_")
    try:
        for f in os.listdir(d):
            if f != "tx_seq.npz" and not f.startswith("result_"):
                os.symlink(os.path.abspath(os.path.join(d, f)), os.path.join(v, f))
        sq = dict(np.load(os.path.join(d, "tx_seq.npz")))
        n = C["n_code"]
        # The frozen decoder fits the recording's levels over the symbols that lie in frames. The symbols left over at
        # the end of the stream are therefore listed as one more (short) entry, so that the fit sees the same
        # symbols as with the recorded layout; that entry is not a frame and is not counted.
        rest = len(C["x"]) - C["nf"] * n
        rest -= rest % 2
        more = 1 if rest > 0 else 0
        sq.update(keys=np.array([C["key"]]), enc=np.zeros(C["nf"] + more, int), start=np.arange(C["nf"] + more) * n,
                  length=np.array([n] * C["nf"] + [rest] * more),
                  u=np.packbits(np.vstack([C["u"]] + [1 - C["u"][:1]] * more), 1))
        np.savez(os.path.join(v, "tx_seq.npz"), **sq)
        res = N2.decode_run(v, write=False)
    finally:
        shutil.rmtree(v, ignore_errors=True)
    o = dict.fromkeys(KEYS, 0)
    fr = res["frames"][:C["nf"]]
    assert len(res["frames"]) == C["nf"] + more
    dd = [f["decoders"][C["key"]] for f in fr]
    o.update(frames=C["nf"], detected=C["nf"], declared=C["nf"],
             per=sum(int(x["info_err"] > 0 or not x["crc_ok"]) for x in dd), crc=sum(int(x["crc_ok"]) for x in dd),
             false=sum(int(x["crc_ok"] and x["info_err"] > 0) for x in dd), good=sum(int(x["crc_ok"] and x["info_err"] == 0) for x in dd),
             pre=sum(f["pre_err"] for f in fr), code=sum(f["code_bits"] for f in fr), info_err=sum(x["info_err"] for x in dd),
             info=C["nf"] * C["u"].shape[1], sym_err=sum(f["symbol_err"] for f in fr), sym=sum(f["symbols"] for f in fr))
    return o, {}


def run_one(task):
    d, key, dec = task
    import adapt_compare as AC
    import decode_trx_adapt as A1
    import decode_trx_adapt2 as A2
    import decode_trx_nopre2 as N2
    I2O, T = N2.I2O, N2.T
    if not CTX.get("patched"):
        T.decode_frame = _decode_frame                                  # this process only decodes re-framed streams
        A1.soft_decode = _soft_decode
        sym_of = A2.sym_of

        def sym_of_noting(tt, tau, Ts, k0, nb, guard_ms):
            CTX["start"] = tau + k0 * Ts                                # where the frame being decoded begins
            return sym_of(tt, tau, Ts, k0, nb, guard_ms)
        A2.sym_of = sym_of_noting
    I2O.select([I2O.KEY_NP])
    R = AC.receiver_inputs(d)
    C = reframe(d, key)
    C["patched"] = True
    extra = {}
    if dec == "frozen":
        o, extra = frozen(d)
    elif dec == "a2":
        res = A2.decode_recording(R["t"], R["X"], R["lead"], R["Ts"], [(i * C["nb"], C["nb"], key) for i in range(C["nf"])],
                                  R["ladder_db"], R["sched_start"], A2.Config())
        o = score(res)
    else:
        acq, res = A2.decode_acquired(R["t"], R["X"], R["Ts"], key, C["nb"], R["ladder_db"], A2.Config())
        o = score(res)
        extra = dict(acq={k: (float(v) if isinstance(v, (float, np.floating)) else v) for k, v in acq.items() if k != "lead"})
        if acq["found"]:
            extra["acq"]["start_err_sym"] = float((acq["sched_start"] + acq["phase"] - C["tau"]) / C["Ts"])
    o.update(bit_rate=C["L"]["bit_rate"], air_s=C["n_sym"] * C["Ts"], payload=C["payload"], nb=C["nb"], **extra)
    return os.path.basename(d), key, dec, o


def tag():
    import adapt2_eval as AE
    return AE.a2_tag() + "|" + RUN_VERSION


def ckey(rec, key, dec, tg):
    return f"{rec}|{key}|{dec}|{tg}"


def sessions():
    import adapt2_eval as AE
    return [(s, d) for s in AE.SESSIONS if s != "T1" for d in AE.recordings(s)]


def run():
    os.makedirs(OUT, exist_ok=True)
    cache = json.load(open(CACHE)) if os.path.exists(CACHE) else {}
    tg = tag()
    tasks = [(d, key, dec) for _, d in sessions() for _, key in LAYOUTS for _, dec in DECODERS
             if ckey(os.path.basename(d), key, dec, tg) not in cache]
    print(f"{len(tasks)} decodes to do", flush=True)
    if not tasks:
        return
    try:
        os.nice(15)
    except OSError:
        pass
    with mp.get_context("fork").Pool(int(os.environ.get("FC_WORKERS", "6"))) as p:
        for n, (rec, key, dec, o) in enumerate(p.imap_unordered(run_one, tasks, chunksize=1), 1):
            cache[ckey(rec, key, dec, tg)] = o
            if n % 40 == 0 or n == len(tasks):
                json.dump(cache, open(CACHE, "w"), default=str)
                print(f"  {n}/{len(tasks)}", flush=True)


def pooled(rows):
    o = dict.fromkeys(KEYS + ("air_s",), 0)
    for r in rows:
        for k in o:
            o[k] += r[k]
    o["payload"] = rows[0]["payload"] if rows else 0
    return o


def pct(a, b, nd=2):
    return "-" if not b else f"{100.0 * a / b:.{nd}f} %"


def rows_of(cache, tg, key, dec, sess=None, rate=None):
    import adapt2_eval as AE
    out = []
    for s, d in sessions():
        if sess and s not in sess:
            continue
        r = cache.get(ckey(os.path.basename(d), key, dec, tg))
        if r is None:
            raise SystemExit("run `python frame_compare.py run` first")
        if rate is None or r["bit_rate"] == rate:
            out.append(r)
    return out


def table():
    import adapt2_eval as AE
    cache, tg = json.load(open(CACHE)), tag()
    lines = []
    P = lines.append
    P("FRAME LAYOUTS COMPARED ON THE EXISTING RECORDINGS BY RE-FRAMING (offline; development data; see frame_compare.py)")
    P("")
    P("0. CHECK: the recorded layout through the re-framing must equal the ordinary decoding (adapt2_eval cache)")
    ac = json.load(open(AE.CACHE))
    names = {"frozen": "frozen (trx-nopre-2)", "a2": "adapt-2 (start given)", "a2acq": "adapt-2, own acquisition"}
    for label, dec in DECODERS:
        a = pooled([dict({k: 0 for k in KEYS + ("air_s",)}, **{k: v for k, v in ac[AE.ckey(os.path.basename(d), names[dec])].items() if k in KEYS},
                         payload=20) for _, d in sessions()])
        b = pooled(rows_of(cache, tg, "i2o_np", dec))
        same = all(a[k] == b[k] for k in ("frames", "per", "crc", "info_err", "pre", "sym_err"))
        P(f"   {label:26s} ordinary: packets wrong {a['per']}/{a['frames']}, info-bit errors {a['info_err']}, code-bit errors {a['pre']}, "
          f"symbol errors {a['sym_err']}   re-framed: {b['per']}/{b['frames']}, {b['info_err']}, {b['pre']}, {b['sym_err']}   "
          f"{'IDENTICAL' if same else 'DIFFERENT'}")
    P("")
    P("1. FRAMES (the same recordings and the same symbols on air for every layout)")
    for label, key in LAYOUTS:
        b = pooled(rows_of(cache, tg, key, "frozen"))
        nb = rows_of(cache, tg, key, "frozen")[0]["nb"]
        P(f"   {label:44s} {nb} symbols per frame, payload {b['payload']} bits: {b['frames']} frames in {len(rows_of(cache, tg, key, 'frozen'))} "
          f"recordings ({b['air_s']:.0f} s on air)")
    for cond, sess in AE.COND[:2]:
        rates = sorted({r["bit_rate"] for r in rows_of(cache, tg, "i2o_np", "frozen", sess)})
        P("")
        P(f"2. {cond.upper()} - per bit rate")
        for label_d, dec in DECODERS:
            P(f"   {label_d}")
            P(f"     {'bit/s':>5s} {'layout':44s} {'PER':>16s} {'raw BER':>9s} {'BER after FEC':>20s} {'SER':>8s} {'false CRC':>9s} "
              f"{'goodput':>20s}")
            for br in rates + [None]:
                for label, key in LAYOUTS:
                    rr = rows_of(cache, tg, key, dec, sess, br)
                    b = pooled(rr)
                    gp = b["payload"] * b["good"] / b["air_s"]
                    mx = b["payload"] * b["frames"] / b["air_s"]
                    fa = b["false"] + b["unmatched_crc"]
                    P(f"     {'all' if br is None else br:>5} {label:44s} {b['per']:4d}/{b['frames']:<4d} {pct(b['per'], b['frames'], 1):>6s} "
                      f"{pct(b['pre'], b['code']):>9s} {b['info_err']:5d}/{b['info']:<6d} {pct(b['info_err'], b['info']):>7s} "
                      f"{pct(b['sym_err'], b['sym']):>8s} {fa:9d} {gp:7.2f} of {mx:5.2f} bit/s")
                P("")
    P("3. INDEPENDENT SYNCHRONISATION (adapt-2 with its own acquisition; nothing about the start is given)")
    for label, key in LAYOUTS:
        rr = rows_of(cache, tg, key, "a2acq")
        b = pooled(rr)
        acq = [r["acq"] for r in rr]
        found = [a for a in acq if a["found"]]
        err = np.array([a["start_err_sym"] for a in found])
        nb = rr[0]["nb"]
        whole = sum(1 for a in found if abs(round(a["start_err_sym"])) >= 1)
        oth = sum(len([q for q in a.get("other_offsets_with_a_pass", []) if (q - a["offset"]) % nb]) for a in found)
        lost = [(r["frames"] - r["detected"], r["unmatched"]) for r in rr if r["frames"] != r["detected"] or r["unmatched"]]
        P(f"   {label}")
        P(f"     transmission found in {len(found)}/{len(rr)} recordings; frames detected {b['detected']}/{b['frames']} "
          f"(erasure rate {pct(b['frames'] - b['detected'], b['frames'])}); declared where none was sent {b['unmatched']} "
          f"(CRC passed on {b['unmatched_crc']}); recordings with a frame lost or misplaced {len(lost)}")
        P(f"     first frame found at {err.min():+.2f} .. {err.max():+.2f} symbol from the true start ({whole} recordings off by a whole symbol or more); "
          f"CRC passes at the accepted offset (of {found[0].get('crc_at_offset') and 4}): "
          f"{dict(zip(*np.unique([a['crc_at_offset'] for a in found], return_counts=True)))}; other offsets with a CRC pass {oth} "
          f"of {sum(a['offsets_tried'] for a in found)} tried; onsets dropped {sum(a['onsets_tried'] - 1 for a in found)}; "
          f"frames declared in the cut-off end of the stream (not counted) {b['tail']}")
    P("")
    P("4. WORST SESSION per layout and decoder (PER)")
    for label_d, dec in DECODERS:
        for label, key in LAYOUTS:
            w = []
            for s in ("B1", "B2", "B3", "D1", "D2", "D3"):
                b = pooled(rows_of(cache, tg, key, dec, (s,)))
                w.append((b["per"] / b["frames"], s, b))
            p, s, b = max(w)
            P(f"   {label_d:26s} {label:44s} {s}: {b['per']}/{b['frames']} = {pct(b['per'], b['frames'], 1)}; all sessions: "
              + "  ".join(f"{s2} {b2['per']}/{b2['frames']}" for _, s2, b2 in w))
    txt = "\n".join(lines)
    open(os.path.join(OUT, "tables.txt"), "w").write(txt + "\n")
    print(txt)


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "run":
        run()
    elif cmd == "table":
        table()
    elif cmd == "figure":
        import frame_compare_fig
        frame_compare_fig.main()
        frame_compare_fig.ber()
    else:
        print(__doc__)
