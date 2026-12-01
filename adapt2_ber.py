#!/usr/bin/env python3
"""
adapt-2 as a selectable decoder of the BER tools (2026-12-01): decode_trx_adapt2 with its OWN ACQUISITION on a run
folder, returned in the shape ask_trx_ber.py's tables expect, plus a synchronisation record per recording.
Offline: reads a recording, transmits nothing. EXPERIMENTAL - decode_trx_adapt2 is not locked; the frozen decoder
(trx-nopre-2) stays the reference of the tools and its rows are unchanged.

   msp_trx_ber.py ... --decoder frozen | adapt2 | both          (4-ASK frames without preamble; default there: both)

What the receiver is handed: the scans, the symbol period, the frame type and length, the calibrated ladder. Not: the
start of the transmission, the transmitted sequence, the number of frames (decode_trx_adapt2.decode_acquired).

Counting - synchronisation failures apart from demodulation errors
  frames sent        the schedule of the recording (truth; with the transmitted bits used for counting only)
  detected           a frame the receiver declared whose start lies within half a symbol of a sent frame's start
  sync failure       a sent frame the receiver did not declare (not found, or found at another place). It is a packet
                     error; it adds NO bit to the BERs ('frames received' in the tool's tables = detected frames)
  demodulation error a detected frame with a failing CRC or any wrong info bit
  false frame        a frame declared where none was sent; 'accepted' if its CRC passes (a wrong frame delivered)
In the tool's tables the adapt-2 row therefore reads: PER = (sync failures + demodulation errors) / sent, raw BER /
BER after FEC / SER over the detected frames, frames received = detected / sent.
"""
from __future__ import annotations

import hashlib
import os

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
LABEL = dict(ask4="4-ASK, adapt-2 own sync (experimental)")
COLOR = "#2a78d6"


def stamp():
    import decode_trx_adapt2 as A2
    sha = hashlib.sha256(open(os.path.join(HERE, "decode_trx_adapt2.py"), "rb").read()).hexdigest()[:12]
    return dict(adapt2_decoder=A2.VERSION, adapt2_sha=sha, adapt2_locked=bool(getattr(A2, "LOCKED", False)))


def decode_run(d):
    """run folder -> result in the frozen blind decoder's shape (frames = the DETECTED frames) + res['sync']"""
    import adapt_compare as AC
    import adapt_eval as E
    import decode_trx_adapt2 as A2
    L = E.load(d)                                       # the truth: for counting only (also names the frame type's CRC)
    R = AC.receiver_inputs(d)                           # scans, symbol period, frame type / length, ladder
    keys = {k for _, _, k in R["frames"]}
    if len(keys) != 1 or len({nb for _, nb, _ in R["frames"]}) != 1:
        raise ValueError("one frame type and length per recording")
    key, nb = R["frames"][0][2], R["frames"][0][1]
    import decode_trx_nopre2 as N2
    names = N2.R.node_names(L["meta"])
    acq, res = A2.decode_acquired(R["t"], R["X"], R["Ts"], key, nb, R["ladder_db"], A2.Config())
    tau, eps = L["timing"]
    Ts = L["Ts"]
    true_start = np.array([tau + k0 * Ts * (1 + eps) for k0, _, _ in L["frames"]])
    hit, frames = {}, []
    false_n = false_crc = 0
    sym_err = sym_n = 0
    for r in res:
        T0 = r["tau"] + (r["k0"] + r["shift"]) * Ts
        i = int(np.argmin(np.abs(true_start - T0)))
        if abs(true_start[i] - T0) > 0.5 * Ts or i in hit:
            false_n += 1
            false_crc += int(r["crc_ok"])
            continue
        hit[i] = r
        k0 = L["frames"][i][0]
        ie = int(np.sum(r["bits"] != L["u"][i]))
        se = int(np.sum(r["sym"] != L["lv"][k0:k0 + nb]))
        sym_err += se
        sym_n += nb
        node = int(r["nodes"][0])
        frames.append(dict(i=int(L["meta"].get("frame_index0", 0) + i), frame=key, t0=float(T0),
                           erasures=int(sum(len(x) == 0 for x in r["scans"])), node=names[node],
                           pre_err=int(np.sum(r["code"] != L["code"][i])), code_bits=int(len(L["code"][i])), symbol_err=se,
                           symbols=int(nb), start_error_symbols=float((T0 - true_start[i]) / Ts),
                           decoders={key: dict(info_err=ie, crc_ok=bool(r["crc_ok"]), frame_err=ie > 0,
                                               crc_missed=bool(r["crc_ok"]) and ie > 0)}))
    frames.sort(key=lambda f: f["i"])
    n = len(L["frames"])
    demod = sum(int(f["decoders"][key]["info_err"] > 0 or not f["decoders"][key]["crc_ok"]) for f in frames)
    sync = dict(found=bool(acq["found"]), frames_sent=n, frames_declared=len(res), frames_detected=len(hit),
                sync_failures=n - len(hit), demodulation_errors=demod, false_frames=false_n, false_frames_accepted=false_crc,
                wrong_frames_accepted=sum(int(f["decoders"][key]["crc_missed"]) for f in frames),
                onsets_tried=int(acq.get("onsets_tried", 0)), crc_passes_at_lock=acq.get("crc_at_offset"),
                first_frame_error_symbols=float((acq["sched_start"] + acq["phase"] - tau) / Ts) if acq["found"] else None,
                onset_after_true_start_s=float(acq["onset_time"] - tau) if acq["found"] else None)
    return dict(decoder=A2.VERSION, frozen=False, rules_sha=stamp()["adapt2_sha"], run=os.path.basename(os.path.normpath(d)),
                modulation=L["meta"]["modulation"], M=int(L["M"]), baud=1 / Ts, bit_rate=L["bit_rate"], symbols=int(len(L["lv"])),
                timing_r=None, symbol_errors=sym_err, symbols_decoded=sym_n, state_errors=None, state_symbols=None,
                frames=frames, sync=sync)


def sync_lines(runs):
    """the synchronisation block printed under the tables; runs = ask_trx_ber.collect()'s run records"""
    rr = [r for r in runs if r.get("sync")]
    if not rr:
        return []
    out = ["", "synchronisation, adapt-2 with its own acquisition (handed the scans, symbol period, frame length and ladder; "
               "nothing about the start)",
           f"  {'bit/s':>5s} {'recordings':>10s} {'frames detected':>16s} {'SYNC FAILURES':>14s} {'DEMOD. ERRORS':>14s} "
           f"{'false frames':>13s} {'accepted wrong':>15s}  first frame at"]
    for br in sorted({r["bit_rate"] for r in rr}) + [None]:
        g = [r["sync"] for r in rr if br is None or r["bit_rate"] == br]
        if br is None and len({r["bit_rate"] for r in rr}) < 2:
            continue
        sent, det = sum(s["frames_sent"] for s in g), sum(s["frames_detected"] for s in g)
        err = [s["first_frame_error_symbols"] for s in g if s["first_frame_error_symbols"] is not None]
        acc = sum(s["false_frames_accepted"] + s["wrong_frames_accepted"] for s in g)
        out.append(f"  {'all' if br is None else f'{br:g}':>5s} {sum(s['found'] for s in g):>6d}/{len(g):<3d} {det:>10d}/{sent:<5d} "
                   f"{sent - det:>8d}/{sent:<5d} {sum(s['demodulation_errors'] for s in g):>8d}/{det:<5d} "
                   f"{sum(s['false_frames'] for s in g):>13d} {acc:>15d}  "
                   + (f"{min(err):+.2f} .. {max(err):+.2f} symbol" if err else "-"))
    out.append("  sync failure = a sent frame the receiver did not find (a packet error, no bits in the BERs); demodulation "
               "error = a found frame with a failing CRC or wrong bits; false frame = declared where none was sent; "
               "accepted wrong = CRC passed on a false frame or on a frame with wrong bits")
    st = stamp()
    out.append(f"  adapt-2: {st['adapt2_decoder']} (EXPERIMENTAL, {'locked' if st['adapt2_locked'] else 'not locked'}, file hash "
               f"{st['adapt2_sha']}); the reference rows are the frozen decoder's")
    return out
