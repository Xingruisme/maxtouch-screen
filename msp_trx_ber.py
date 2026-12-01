#!/usr/bin/env python3
"""
OOK / 2-ASK / 4-ASK / FSK BER and PER from the MSP430 BOARD to the maXTouch tablet (2026-11-27).
Board: "ASK Transceiver Wiring", MSP-EXP430FR5994 with firmware/MspTRX, carrier = timer pin P1.3, Teensy 4.0 with
firmware/TeensyRelay as the serial relay. HARDWARE BASELINE SINCE 2026-11-30 = rev. VOLTAGE LADDER (msp_tx.HW_REV
"ladder-20261130"): P1.3 -> Ra 1 k -> 3 x 330 Ohm -> VREF, ladder top -> ADG729 1A, second node -> 56 Ohm -> 2A, third
node -> 220 Ohm -> 3A, VREF -> 4A, DA -> 10 uF -> E+. The switch bytes and their order are those of the circuit
before (0x01 max, 0x02 mid, 0x04 min, 0x08 zero, 0x00 = every switch open = receive), so the firmware is unchanged.

THE SAME FRAMES AND THE SAME TEST AS BEFORE: this is ask_trx_ber.py (and through it stent_trx_ber.py) with another
transmitter behind it. Frames (--send; DEFAULT SINCE 2026-12-01 i2o_r12_c8 = header 3 | 3 | 4, payload 16, CRC-8,
rate-1/2 K=4 code: 34 info bits -> 68 code bits = 34 four-level symbols, no preamble; i2o_np = the default before,
the i2o frame without preamble: 48 info bits, CRC-16, 96 symbols - every recording made with it is analysed as
before; i2o_np8 = the short layout of 2026-12-01, header 3 | 3 | 4, payload 20, CRC-8: 38 info bits, 76
symbols, no preamble; i2o_r23_p4c4 / i2o_r23_c8 = the rate-2/3 layouts of 2026-12-01, payload 16: preamble 4 + CRC-4,
50 symbols / CRC-8 without preamble, 52 symbols; i2o_r12_c8_il = i2o_r12_c8 with BIT INTERLEAVING (fixed random
permutation of the 68 code bits, the same info bits for the same seed; compare an i2o_r12_c8_il session with an
i2o_r12_c8 one); i2o = i2o_np with its 32-symbol sync; cc4 = the 256-symbol i2i frame), frame order and info bits
(trx_psk_link_v2.build_seq, --seed), chunks, schedule words, recording (stent_trx_ber.one_run), run folders, decoders
(frozen, unchanged) and the PER / BER tables are those of ask_trx_ber.py; nothing in the older tools is edited.
DECODERS (--decoder, 4-ASK frames without preamble): 'frozen' = trx-nopre-2 only, the reference, with the start of
the transmission found by the tool from the known sequence; 'adapt2' = decode_trx_adapt2 (experimental, NOT locked)
with its own acquisition - onset, symbol phase, frame offset by CRC, frame count, nothing about the start given
(adapt2_ber.py); 'both' (default) = the frozen rows as always plus the adapt-2 rows and a synchronisation block that
lists sync failures (frames not found) apart from demodulation errors (frames found but wrong).
Frames without preamble (the default) are decoded by the frozen blind decoder trx-nopre-2
(decode_trx_nopre2.py, since 2026-11-29; ask_trx_ber.py checks its hash and writes decoder + hash into the run's
meta.json, result_nopre2.json and the session summary). --baseline-nopre1 adds the earlier blind decoder
(trx-nopre-1) as extra rows: on this board it loses every OOK frame, because 'off' (switch on VREF, carrier still
running) leaves about -27 dB of the on level on the panel and trx-nopre-1 expects 'off' near -40 dB.

  OOK    state 1 = MAX (1A), state 0 = OFF (4A: switch on VREF, no carrier at E+)
  2-ASK  state 1 = MAX, state 0 = level index --ask2-index (default 2 = MIN, 3A)
  4-ASK  2 states per symbol: MAX | MID | MIN | OFF, Gray-mapped (1,1) (1,0) (0,0) (0,1)
  FSK    state 1 = --carrier, state 0 = --fsk-zero, both at MAX (the same switch byte 0x01: the same amplitude at E+)
OOK / 2-ASK / FSK baud = bit rate, 4-ASK baud = bit rate / 2.
DEFAULTS SINCE 2026-11-30 (evening): 4-ASK only, at 30 / 60 / 90 bit/s = 15 / 30 / 45 symbols/s
(--schemes ask4 --bitrates 30,60,90; 120 bit/s was in the default for a few hours and lost 7 of 50 packets). Before that the default was all four schemes at 20-60 bit/s; every scheme
is still available with --schemes, and recordings of any scheme are analysed as before.

What is different on this board
  - Carrier = 16 MHz / N. --carrier 159585 (the frequency of every earlier test) becomes the nearest N: 160.0 kHz
    with a perfect clock (N = 100); --fsk-zero 168000 becomes 168.4 kHz (N = 95). The board measures its clock
    and the run's meta.json holds the frequency really sent (plan: carrier_hz, carrier_n, smclk_hz).
  - Levels (ladder): each level is a voltage set ahead of the switch - design, open circuit: 1.64 / 1.09 / 0.55 Vpp
    = 0 / -3.5 / -9.5 dB, each behind about 0.5 kOhm, so the RATIOS do not depend on the load. The design values are
    only used by plan / synth / tx. A recording session (run / rx) with 2-ASK or 4-ASK needs the levels MEASURED on
    this circuit: 'levels' measures the four switch bytes at the receive pin (A12 = E+) with the electrodes where
    they will be in the run and writes asklevels_<label>_<time>.json with hardware_rev, the measured counts / dB /
    Vpp, the condition and a levels id. A levels file without this hardware_rev (the series-resistor circuit of
    2026-11-28 and before, or the Teensy ladder) is refused - also when given with --levels.
    Decoding uses measured levels only: the frozen blind decoder (trx-nopre-2) reads every level, 'off' included,
    from each recording's own amplitudes; the levels file gives the number of levels and the template the frame
    start is found with (plan: ladder_db).
  - Current model (ladder): source = the open-circuit level behind 0.5 kOhm; the most the max level can drive is its
    short-circuit current, 3.3 mApp (2.2 / 1.1 mApp for mid / min). 'levels' reports that bound and - only if the
    measured level sits clearly below the open-circuit value - a load estimate. These are circuit-model figures, not
    measurements of current, and NOT evidence of electrical safety for a person: this circuit is for the bench (agar).
  - Receive state: every tool start sends 'idle open' and checks it; after each 'off' the board must report switch
    byte 0x00 (all four switches open) and the carrier timer stopped (P1.3 released) - a ** line says so if not.
  - FSK on the panel is two LEVELS: the panel answers the two tones differently (2026-11 sweeps: 168 kHz is
    7-20 dB below 159.6 kHz). Frames with a sync (i2o, cc4) go to the frozen tablet decoder, which takes its
    threshold from the sync. Frames without (i2o_np) go to the blind level decoder with two levels, state 1 =
    the stronger one; trx-nopre-2 reads both levels off the recording, --fsk-db only shapes the template the frame
    start is found with (and is the baseline decoder's starting value, +-6 dB). If the panel answers --fsk-zero
    more strongly than --carrier, swap the two frequencies.

   python msp_trx_ber.py levels --condition agar [--scope-vpp 1.8,1.2,0.64,0]
                                                          the 4 switch levels at A12, same set-up as the run; prints
                                                          the line that carries the file to the other laptop
   python msp_trx_ber.py import-levels <text>             (maXTouch laptop) store that levels file here
   python msp_trx_ber.py send   [--schemes ook,ask2,ask4,fsk] [--bitrates 40] [--bits 512]
                                                          transmit only (PRBS9, the firmware's own commands)
   python msp_trx_ber.py plan   [--bitrates 30,60,90] [--rounds 50] [--schemes ask4]
   python msp_trx_ber.py run    --label agar_msp --condition agar                   (one laptop; the user runs it)
   python msp_trx_ber.py rx / tx  ...                     the two-laptop set-up of ask_trx_ber.py, same rules;
                                                          both screens must show the same plan id (and levels id)
   python msp_trx_ber.py analyse data_maxtouch/stent_trx_<label>_*  [--baseline-nopre1]
   python msp_trx_ber.py synth                            simulated panel (no hardware)
--current-ma: optional. For the record only: the tool writes the circuit's short-circuit bound (3.3 mApp at MAX) and,
if given, the declared value next to it; neither is a safety statement.
Output: run folders data_maxtouch/stent_trx_<label>_{ook,ask2,ask4,fsk}_<baud>baud_c<k>_<time>/ (meta.json: plan with
hardware_rev and the levels calibration), session summary data_maxtouch/askber_<label>_<time>/ - as ask_trx_ber.py,
plus per scheme and bit rate: raw BER (before FEC), BER after FEC, symbol error rate, frame reception rate, CRC pass
rate and effective payload throughput (summary.csv / summary.json / metrics.html; definitions in the printed table).
"""
from __future__ import annotations

import argparse
import base64
import datetime
import glob
import hashlib
import json
import os
import re
import sys
import tempfile
import time
import types
import zlib

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import ask_trx_ber as A                         # noqa: E402  (the test itself; patched below in this process only)
import msp_tx as MTX                            # noqa: E402

B, MF, NP, I2O, T, R, TV2 = A.B, A.MF, A.NP, A.I2O, A.T, A.R, A.TV2
FW_TAG = "msp1"
FSK_ZERO = 168000.0
FSK_DB = -12.0
HW_REV = MTX.HW_REV                             # "ladder-20261130": the circuit a levels file must be measured on
SRC = MTX.ladder_source()                       # design: [(open-circuit Vpp, output impedance Ohm)] for max / mid / min
DESIGN_DB = [float(round(20 * np.log10(v / SRC[0][0]), 1)) for v, _ in SRC]      # [0.0, -3.5, -9.5], load-independent
I_SHORT = [1e3 * v / z for v, z in SRC]         # the most each level can drive [mApp]: 3.30 / 2.20 / 1.10
LEVEL_NAME = ("MAX 1A ladder top", "MID 2A 56 Ohm", "MIN 3A 220 Ohm", "OFF 4A VREF")
BENCH = ("bench use only (agar): the current figures are circuit-model bounds / estimates, not measurements, and are "
         "not evidence of electrical safety for a person")
SESSION = {}                                    # hardware revision + levels calibration of this session -> every run's
                                                # plan (meta.json) and the session summary
LAST = {}                                       # summary rows of the last analysis (metrics.html)
MODS = ("ook", "ask2", "ask4", "fsk")
FSK_TABLET = "FSK (two tones), frozen tablet decoder"
FSK_BLIND = "FSK (two tones), blind level decoder M=2"         # trx-nopre-1: baseline rows (--baseline-nopre1)
FSK_BLIND2 = "FSK, nopre-2 blind decoder"                       # trx-nopre-2 (frozen): the results
BOARD = dict(smclk=float(MTX.SMCLK_NOM), measured=False)       # the clock of the board that is connected (tx side)


# ================================================================ schedule: the old builders, this board's frequencies
def schedule(mod, rate, phase, a):
    if mod == "fsk":
        sched, plan = A._SCHEDULE("fsk", rate, phase, a)        # stent_trx_ber: state 1 -> carrier, state 0 -> fsk_zero
        plan.update(bits_per_symbol=1, bit_rate=plan["baud"], n_states=len(phase), ladder_db=[0.0, float(a.fsk_db)])
    else:
        sched, plan = A.schedule_ask(mod, rate, phase, a)
    n1, f1 = MTX.carrier(a.carrier, BOARD["smclk"])
    plan.update(board="msp430fr5994", firmware=FW_TAG, smclk_hz=BOARD["smclk"], smclk_measured=BOARD["measured"],
                carrier_asked_hz=a.carrier, carrier_n=n1, carrier_hz=f1, hardware_rev=HW_REV, hardware=MTX.HW_NOTE,
                levels=SESSION.get("levels"), current=SESSION.get("current"), use=BENCH)
    if mod == "fsk":
        n0, f0 = MTX.carrier(a.fsk_zero, BOARD["smclk"])
        plan.update(zero_asked_hz=a.fsk_zero, zero_n=n0, zero_hz=f0)
    return sched, plan


def ber_args(a):
    return types.SimpleNamespace(**dict(vars(a), mods=",".join(a.schemes), rates=a.bitrates))


def need_current(a):
    """the current of the max level, for the record. Ladder circuit: what the board can drive at most is the max
    level's short-circuit current (design 3.30 mApp); --current-ma, if given, is kept next to it as 'declared'.
    The existing frequency-limit check runs on the larger of the two - it can only refuse, it proves nothing."""
    declared = a.current_ma
    a.current_ma = float(round(max(I_SHORT[0], declared or 0.0), 2))
    SESSION["current"] = dict(bound_short_circuit_mapp=[float(round(i, 2)) for i in I_SHORT], declared_ma=declared,
                              model="open-circuit level / output impedance of the ladder, ideal 3.3 Vpp at P1.3",
                              note=BENCH)
    print(f"current, for the record: at most {I_SHORT[0]:.2f} mApp at MAX into a short circuit (ladder model"
          + (f"; declared --current-ma {declared:g}" if declared is not None else "") + f") - {BENCH}")
    import iec_current as PS                    # the check of phone_body_sweep.py, kept in this repository
    PS.check_current([a.carrier] + ([a.fsk_zero] if "fsk" in a.schemes else []), a.current_ma)


def open_board(a):
    tx, info = MTX.open_configured(a)
    bad = None
    if FW_TAG not in info["line"]:
        bad = f"the board answers {info['line'][:40]!r}, not MspTRX {FW_TAG}: flash firmware/MspTRX/MspTRX.ino"
    elif "NOT ANSWERING" in info["line"]:
        bad = ("the ADG729 level switch does not answer on I2C (SDA P7.0 / SCL P7.1, VIN 3.3 V, GND): with every "
               "switch open nothing would be sent. Check the wiring, then  python msp_tx.py id")
    elif not info["clock"]["crystal"]:
        bad = "the board reports no 32.768 kHz crystal: it has no symbol clock and refuses to send"
    if bad:
        tx.off(); tx.close()
        raise SystemExit(bad)
    try:                                        # receive state = every switch open, carrier off: make it the idle
        idle = tx.ask("idle open", r"^# idle", timeout=1.5)         # state of this session ('idle load' would leave
    except TimeoutError:                                            # 1A closed and P1.3 low on the ladder)
        idle = ""
    if "open (0x00)" not in idle:
        tx.off(); tx.close()
        raise SystemExit(f"the board did not confirm 'idle open' ({idle!r}): receive mode needs switch byte 0x00")
    watch_off(tx)
    ck = info["clock"]
    BOARD.update(smclk=ck["smclk_hz"], measured=ck["measured"])
    n, f = MTX.carrier(a.carrier, BOARD["smclk"])
    line = (f"board clock {ck['smclk_hz']:.0f} Hz ({'measured' if ck['measured'] else 'NOT measured - nominal'}): "
            f"carrier {a.carrier:g} Hz -> 16 MHz / {n} = {f:.1f} Hz")
    if "fsk" in getattr(a, "schemes", ()) or "fsk" in getattr(a, "mods", ""):
        n0, f0 = MTX.carrier(a.fsk_zero, BOARD["smclk"])
        if n0 == n:
            tx.off(); tx.close()
            raise SystemExit(f"--carrier {a.carrier:g} and --fsk-zero {a.fsk_zero:g} give the same timer period "
                             f"({n}) on this board: the tones must be at least one step (about 1.6 kHz) apart")
        line += f", FSK state 0 {a.fsk_zero:g} Hz -> / {n0} = {f0:.1f} Hz"
    print(line)
    return tx, info


def watch_off(tx):
    """after every 'off' of this session: the board must report switch byte 0x00 and no carrier period (timer
    stopped, P1.3 released) - the receive state. Says so loudly if not; never raises (it also runs while cleaning up)."""
    plain = tx.off

    def off():
        r = plain()
        try:
            st = tx.status()
            if st.get("dry") == "1":            # rehearsal: P1.3 never driven, every level byte replaced by 0x00
                return r
            bad = [f"{k}={st[k]}" for k, want in (("adg", "0x00"), ("n", "0")) if k in st and st[k] != want]
            if bad:
                print(f"  ** after 'off' the board reports {', '.join(bad)} - NOT the receive state (wanted adg=0x00 = "
                      "all switches open, n=0 = carrier stopped) **")
        except Exception:
            pass
        return r
    tx.off = off


# ---- decode: FSK added to ask_trx_ber's table (the frozen decoders are only called)
_DECODE = A.decode


def decode(d):
    meta = json.load(open(os.path.join(d, "meta.json")))
    if meta["modulation"] != "fsk":
        return _DECODE(d)
    sq = np.load(os.path.join(d, "tx_seq.npz"))
    keys = [str(k) for k in sq["keys"]]
    if A.IGNORE_SYNC or any(T.frame_layout(k)[0] == 0 for k in keys):
        return _DECODE(d)                       # no preamble: ask_trx_ber's blind branch (BLIND / AS_RULES below)
    out = [(FSK_TABLET, A.decode_as(d, "fsk", "tablet"))]
    br = float(round(meta["plan"].get("bit_rate") or 1e6 / meta["plan"]["sym_us"]))
    return meta, br, out, [keys[e] for e in sq["enc"]]


_ANALYSE = A.analyse


def analyse(dirs, out, extra=None, title=None):
    hw = dict(hardware_rev=HW_REV, hardware=MTX.HW_NOTE, use=BENCH, **SESSION) if SESSION.get("levels") else {}
    LAST.clear()
    _ANALYSE(dirs, out, dict(extra or {}, tool="msp_trx_ber.py", board="msp430fr5994 + MspTRX " + FW_TAG, **hw),
             title or f"OOK / 2-ASK / 4-ASK / FSK, MSP430 board -> maXTouch tablet - {os.path.basename(out)}")
    if LAST.get("summ"):
        metrics_html(LAST["summ"], os.path.join(out, "metrics.html"))
        print("      + metrics.html (the second table); summary.csv / summary.json hold the same figures per row")
    hint_fsk(dirs)


# ---- the six figures of the evaluation, per scheme and bit rate (added to ask_trx_ber's summary rows)
def payload_bits(key):
    """payload bits of one frame: i2o / i2o_np 20 (of 48 info bits: header 12 + payload 20 + CRC 16); the 256-symbol
    i2i frame cc4 60 (of 96); any other frame: its info bits without the CRC-16"""
    return dict(I2O.fields(key))["payload"] if key in I2O.KEYS else 60 if key == "cc4" else TV2.N_INFO - 16


_SUMMARISE, _REPORT = A.summarise, A.report


def summarise(rows, runs, sent):
    out = _SUMMARISE(rows, runs, sent)
    for s in out:
        n, good = s["packets_sent"], s["packets_sent"] - s["packet_errors"]
        air = TV2.air_len(s["frame"]) / s["bit_rate"]               # seconds one frame is on air (every scheme sends
        pay = payload_bits(s["frame"])                              # bit_rate states per second)
        s.update(raw_ber=s["pre_fec_ber"], frames_received=s["packets_decoded"],
                 frame_reception_rate=s["packets_decoded"] / n, crc_pass_rate=s["crc_pass"] / n,
                 frames_correct=good, frame_success_rate=good / n, payload_bits_per_frame=pay,
                 payload_bps_max=pay / air, effective_payload_bps=good * pay / (n * air))
    LAST["summ"] = out
    return out


METRIC_NOTE = ("raw BER = code-bit errors before FEC, over the frames received; BER after FEC = info-bit errors of the "
               "frames received; SER = symbol errors (4-ASK: 2 states per symbol); frames received = frames the decoder "
               "returned / frames sent; CRC pass = frames with a correct CRC / frames sent; payload throughput = "
               "payload bits of the frames received without any bit error / time on air of all frames sent "
               "(max = every frame correct). A frame not received counts as an error in PER, not in the two BERs.")


def _metric_cells(s):
    r = lambda e, n: "-" if not n else f"{e}/{n} = {100 * e / n:.3g} %"
    return [s["scheme"], f"{s['bit_rate']:g}", s["frame"], r(s["pre_fec_errors"], s["pre_fec_bits"]),
            r(s["post_fec_errors"], s["post_fec_bits"]), r(s["symbol_errors"] or 0, s["symbols"]),
            r(s["frames_received"], s["packets_sent"]), r(s["crc_pass"], s["packets_sent"]),
            f"{s['effective_payload_bps']:.2f} of {s['payload_bps_max']:.2f} bit/s"]


METRIC_HEAD = ["scheme", "bit/s", "frame", "raw BER", "BER after FEC", "SER", "frames received", "CRC pass",
               "payload throughput"]


def report(summ):
    _REPORT(summ)
    rows = [METRIC_HEAD] + [_metric_cells(s) for s in summ]
    w = [max(len(r[i]) for r in rows) for i in range(len(METRIC_HEAD))]
    print()
    for r in rows:
        print("  ".join(c.ljust(w[i]) if i in (0, 2) else c.rjust(w[i]) for i, c in enumerate(r)))
    print(METRIC_NOTE)


def metrics_html(summ, path):
    h = ["<table border=1 cellspacing=0 cellpadding=4 style='border-collapse:collapse;font-family:sans-serif;font-size:12px'>",
         "<tr>" + "".join(f"<th>{c}</th>" for c in METRIC_HEAD) + "</tr>"]
    h += ["<tr>" + "".join(f"<td>{c}</td>" for c in _metric_cells(s)) + "</tr>" for s in summ]
    open(path, "w").write("\n".join(h + ["</table>", f"<p style='font-family:sans-serif;font-size:12px'>{METRIC_NOTE}</p>"]))


def hint_fsk(dirs):
    """an FSK recording decoded upside down (more than half the states wrong) = the panel answers the state-0 tone
    more strongly than the state-1 tone"""
    for d in dirs:
        f = os.path.join(d, "result_nopre2.json")
        if not os.path.exists(f):
            f = os.path.join(d, "result_nopre.json")
        if not os.path.exists(f):
            continue
        r = json.load(open(f))
        if json.load(open(os.path.join(d, "meta.json")))["modulation"] == "fsk" and r.get("state_symbols") and \
                r["state_errors"] > 0.6 * r["state_symbols"]:
            print(f"  ** {os.path.basename(d)}: {r['state_errors']}/{r['state_symbols']} states wrong - the panel "
                  "answers --fsk-zero more strongly than --carrier here: swap the two frequencies **")


def patch():
    """ask_trx_ber / stent_trx_ber look these names up in their own modules; set for this process only"""
    A.STX = B.STX = MTX
    A.FW_TAG, A.DESIGN_DB, A.MODS = FW_TAG, DESIGN_DB, MODS
    A.MOD_NAME["fsk"] = "FSK"
    A.SCHEMES = tuple(A.SCHEMES) + (("fsk", FSK_TABLET), ("fsk", FSK_BLIND), ("fsk", FSK_BLIND2))
    A.BLIND["fsk"] = FSK_BLIND
    A.BLIND2["fsk"] = FSK_BLIND2
    A.AS_RULES["fsk"] = "fsk"
    A.COLORS[FSK_TABLET] = A.COLORS[FSK_BLIND] = A.COLORS[FSK_BLIND2] = "#eda100"   # fixed per on-air scheme
    A.schedule = B.schedule = schedule
    A.ber_args, A.need_current, A.open_ask, A.decode, A.analyse = ber_args, need_current, open_board, decode, analyse
    A.summarise, A.report, A.show_plan = summarise, report, show_plan


# ================================================================ levels (the four switch bytes at A12 = E+)
LEVEL_KEYS = ("kind", "hardware_rev", "created", "condition", "carrier_hz", "counts", "db", "swing_vpp", "ladder4_db",
              "scope_vpp", "warnings")


def levels_id(L):
    """fingerprint of what was measured: the same on both laptops = the same calibration"""
    return hashlib.sha256(json.dumps([L.get(k) for k in LEVEL_KEYS], sort_keys=True).encode()).hexdigest()[:8]


TOKEN_KEYS = LEVEL_KEYS + ("file", "firmware", "carrier_n", "off_counts", "off_mean", "design_db", "scope_db", "notes",
                           "levels_id")


def levels_token(L):
    """the levels file as one line of text (what was measured; the model figures stay in the original file)"""
    short = dict({k: L.get(k) for k in TOKEN_KEYS}, imported_from_text=True)
    return base64.urlsafe_b64encode(zlib.compress(json.dumps(short, separators=(",", ":")).encode(), 9)).decode()


def judge(db, fits_ok=True, railed=False):
    """-> (warnings = not usable, notes). The windows are what the level decoders need (unchanged since the first
    ASK tests); the notes compare with the ladder's design."""
    warn, note = [], []
    if railed:
        warn.append("the receive pin swings rail to rail at MAX: the ladder's max level is about 1.64 Vpp - is Ra "
                    "(1 kOhm, P1.3 to the ladder top) fitted?")
    if not fits_ok:
        warn.append("the samples cover too little of the carrier period - run 'levels' again")
    if db[1] > -1.0 and db[2] > -2.0:
        warn.append("MAX, MID and MIN are nearly equal: that is the earlier series-resistor circuit into a "
                    "high-impedance load - is the ladder (3 x 330 Ohm to VREF) fitted and are 1A / 2A / 3A on its nodes?")
    if not db[0] >= max(db[1:]) + 1:
        warn.append("index 0 (1A) is not the strongest - check the ADG729 1A-4A order (1A = ladder top, next to Ra)")
    if not -7 <= db[1] <= -1.5:
        warn.append(f"index 1 (2A, MID) at {db[1]:+.1f} dB, wanted -1.5..-7 dB (design {DESIGN_DB[1]:+.1f})")
    if not (db[2] <= db[1] - 2.5 and db[2] >= -20):
        warn.append(f"index 2 (3A, MIN) at {db[2]:+.1f} dB, wanted >= 2.5 dB below index 1 and above -20 dB "
                    f"(design {DESIGN_DB[2]:+.1f})")
    if not db[3] <= -25:
        warn.append(f"index 3 (4A, VREF = OFF) at {db[3]:+.1f} dB, wanted below -25 dB (4A must sit on the VREF node)")
    for k in (1, 2):
        if abs(db[k] - DESIGN_DB[k]) > 1.0:
            note.append(f"{LEVEL_NAME[k].split()[0]} is {db[k] - DESIGN_DB[k]:+.1f} dB from the ladder's design "
                        f"({DESIGN_DB[k]:+.1f} dB) - the measured value is the one that is used")
    return warn, note


def load_estimate(vpp):
    """ladder model: level k = open-circuit SRC[k][0] behind SRC[k][1]. The bound (short circuit) always holds for
    an ideal 3.3 Vpp carrier; a load estimate only if the measured level is clearly below the open-circuit value
    (the receive pin's Vpp reading and the real carrier swing are each good to about 10 %)."""
    ratio = [v / SRC[k][0] for k, v in enumerate(vpp[:3])]
    est = dict(model="ladder: open-circuit level behind its output impedance (msp_tx.ladder_source, ideal 3.3 Vpp at P1.3)",
               open_circuit_vpp=[float(round(v, 3)) for v, _ in SRC], z_out_ohm=[float(round(z, 1)) for _, z in SRC],
               short_circuit_mapp=[float(round(i, 2)) for i in I_SHORT], measured_over_open_circuit=[float(x) for x in ratio],
               load=None, note=BENCH)
    r = float(np.mean(ratio))
    print("  ladder model: open circuit " + " / ".join(f"{v:.2f}" for v, _ in SRC) + " Vpp behind "
          + " / ".join(f"{z:.0f}" for _, z in SRC) + " Ohm; the most each level can drive (short circuit): "
          + " / ".join(f"{i:.2f}" for i in I_SHORT) + " mApp")
    if 0.05 < r < 0.85:
        zl = float(np.mean([z for _, z in SRC]) * r / (1 - r))
        ima = [1e3 * (SRC[k][0] - vpp[k]) / SRC[k][1] for k in range(3)]
        est["load"] = dict(resistive_equivalent_ohm=zl, current_mapp=[float(i) for i in ima])
        print(f"  measured levels are {100 * r:.0f} % of the open-circuit values: load about {zl:.0f} Ohm if resistive, "
              "current MAX / MID / MIN about " + " / ".join(f"{i:.2f}" for i in ima) + " mApp (estimate)")
    else:
        print(f"  measured levels are {100 * r:.0f} % of the open-circuit values: " +
              ("a high-impedance load - the current is far below the short-circuit bound and cannot be read off the "
               "level drop" if r >= 0.85 else "almost no level at E+ - check DA -> 10 uF -> E+"))
    print("  (" + BENCH + ")")
    return est


def levels(a):
    need_current(a)
    scope = None
    if a.scope_vpp:
        scope = [float(x) for x in a.scope_vpp.split(",")]
        if len(scope) != 4 or scope[0] <= 0 or min(scope) < 0:
            raise SystemExit("--scope-vpp: four oscilloscope readings [Vpp], MAX,MID,MIN,OFF, e.g. 1.8,1.2,0.64,0")
    if not a.condition:
        raise SystemExit("--condition is required for 'levels' (where the electrodes are, e.g. agar): it goes into "
                         "the levels file and is compared with the run's --condition")
    tx, info = open_board(a)
    n, f = MTX.carrier(a.carrier, BOARD["smclk"])
    fits = []
    try:
        print(tx.off())
        off = MTX.carrier_fit(*tx.cap(512))
        for k in range(4):
            print(" ", tx.level(k), "|", tx.tone(a.carrier).strip())
            time.sleep(0.05)
            fits.append(MTX.carrier_fit(*tx.cap(512)))
            tx.off()
    finally:
        try:
            tx.level(0)
        finally:
            tx.off()
            tx.close()
    amp = [max(x["amp"], 1e-9) for x in fits]
    db = [20 * np.log10(x / amp[0]) for x in amp]
    vpp = [x["swing"] * MTX.V_DRIVE / 4095 for x in fits]
    print(f"\ncarrier 16 MHz / {n} = {f:.1f} Hz at A12 (E+ through 100 nF); carrier off: swing {off['swing']:.0f} counts, "
          f"mean {off['mean']:.0f} (mid-scale 2048)")
    for k in range(4):
        print(f"  index {k} (byte 0x{1 << k:02x}, {LEVEL_NAME[k]:17s}): fundamental {fits[k]['amp']:7.1f} counts "
              f"{db[k]:+6.1f} dB (design {'  off' if k == 3 else f'{DESIGN_DB[k]:+5.1f}'})   swing {vpp[k]:5.3f} Vpp")
    warn, note = judge(db, min(x["coverage"] for x in fits[:3]) >= 0.75, max(x["swing"] for x in fits) > 3900)
    if not 1200 < off["mean"] < 2900:
        note.append(f"with the carrier off the receive pin rests at {off['mean']:.0f} of 4095 counts, not near "
                    "mid-scale: check the two 1 MOhm of the receive bias")
    scope_db = None
    if scope:
        scope_db = [float(20 * np.log10(max(x, 1e-6) / scope[0])) for x in scope]
        print("  oscilloscope (--scope-vpp): " + " / ".join(f"{x:g}" for x in scope) + " Vpp = "
              + " / ".join(f"{x:+.1f}" for x in scope_db[:3]) + " dB; receive pin: "
              + " / ".join(f"{x:+.1f}" for x in db[:3]) + " dB")
        for k in (1, 2):
            if abs(scope_db[k] - db[k]) > 1.0:
                note.append(f"{LEVEL_NAME[k].split()[0]}: the oscilloscope reading ({scope_db[k]:+.1f} dB) and the receive "
                            f"pin ({db[k]:+.1f} dB) differ by more than 1 dB (a scope reads peak to peak, overshoot "
                            "included; the receive pin's value is the 160 kHz component and is the one that is used)")
    for w in warn:
        print("  ** " + w)
    for w in note:
        print("  note: " + w)
    est = load_estimate(vpp)
    lad = [0.0, float(round(db[1], 1)), float(round(db[2], 1)), A.OFF_DB]
    stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    name = f"asklevels_{a.label}_{stamp}.json"
    L = dict(kind="ask_levels", hardware_rev=HW_REV, hardware=MTX.HW_NOTE, created=stamp, file=name,
             carrier_hz=f, carrier_asked_hz=a.carrier, carrier_n=n, condition=a.condition, firmware=info["line"],
             point="A12 = E+ through 100 nF (MspTRX cap: fundamental of the equivalent-time record)",
             counts=[float(x) for x in amp], off_counts=float(off["swing"]), off_mean=float(off["mean"]),
             db=[float(x) for x in db], swing_vpp=[float(x) for x in vpp], design_db=DESIGN_DB,
             scope_vpp=scope, scope_db=scope_db, estimate=est, current=SESSION.get("current"), clock=info["clock"],
             ladder4_db=lad, amp_index4=[(-1 if k is None else k) for k in A.AMP4], warnings=warn, notes=note)
    L["levels_id"] = levels_id(L)
    path = os.path.join(B.DATADIR, name)
    json.dump(L, open(path, "w"), indent=1)
    print(f"\n4-ASK ladder (measured) {lad}  saved {os.path.relpath(path, HERE)}  levels id {L['levels_id']}"
          + ("  (NOT usable - see **)" if warn else ""))
    if not warn:
        print("two-laptop set-up: the maXTouch laptop needs this file. Copy it into its data_maxtouch/ folder, or "
              "paste this ONE line there:\n\npython msp_trx_ber.py import-levels " + levels_token(L) + "\n")


def import_levels(a):
    """maXTouch laptop: store the levels file that 'levels' printed as one line on the transmitter laptop"""
    if len(a.what) != 1:
        raise SystemExit("import-levels: paste the one line that 'levels' printed (python msp_trx_ber.py import-levels <text>)")
    try:
        L = json.loads(zlib.decompress(base64.urlsafe_b64decode(a.what[0].strip())))
    except Exception:
        raise SystemExit("import-levels: the text is damaged or cut short - copy the whole line again") from None
    why = check_levels(L)
    if why:
        raise SystemExit("import-levels: " + why)
    path = os.path.join(B.DATADIR, os.path.basename(L["file"]))
    if os.path.exists(path):
        same = json.load(open(path)).get("levels_id") == L["levels_id"]
        raise SystemExit(f"{os.path.relpath(path, HERE)} is already here" + ("" if same else " WITH OTHER CONTENT - not overwritten"))
    json.dump(L, open(path, "w"), indent=1)
    print(f"saved {os.path.relpath(path, HERE)}: {describe_levels(L)}")
    if L.get("warnings"):
        print("  ** not usable: " + "; ".join(L["warnings"]))


def check_levels(L):
    """-> why this levels file cannot be used with the present circuit, or None"""
    if L.get("kind") != "ask_levels":
        return "not a levels file"
    if L.get("hardware_rev") != HW_REV:
        return (f"measured on another circuit (hardware_rev {L.get('hardware_rev') or 'not recorded = before the ladder'}, "
                f"firmware {str(L.get('firmware', '?'))[:14]}, {L.get('created', '?')}); the board is now {HW_REV} - "
                "measure again:  python msp_trx_ber.py levels --condition <as the run>")
    if FW_TAG not in L.get("firmware", ""):
        return f"not measured with MspTRX {FW_TAG}"
    if L.get("levels_id") != levels_id(L):
        return "the file was changed after the measurement (levels id does not match its content)"
    return None


def describe_levels(L):
    t = datetime.datetime.strptime(L["created"], "%Y%m%d_%H%M%S")
    age = (datetime.datetime.now() - t).total_seconds() / 3600
    return (f"levels id {L['levels_id']}, measured {t:%Y-%m-%d %H:%M} ({age:.1f} h ago), condition "
            f"{L.get('condition')!r}, {HW_REV}, MAX / MID / MIN / OFF = "
            + " / ".join(f"{x:+.1f}" for x in L["db"]) + " dB")


def latest_levels():
    """newest levels file of the PRESENT circuit (by its own time stamp); older circuits' files never count"""
    out = []
    for f in glob.glob(os.path.join(B.DATADIR, "asklevels_*.json")):
        try:
            L = json.load(open(f))
        except ValueError:
            continue
        if check_levels(L) is None:
            out.append((L["created"], f))
    return max(out)[1] if out else None


def resolve_ladder(a, need):
    """a.ladder_db (4 values, MAX first) + SESSION['levels'] = where they come from. need (a recording session with
    2-ASK / 4-ASK): only levels measured on the present circuit; otherwise the design values serve (plan, tx, synth)."""
    design = lambda why: (DESIGN_DB + [A.OFF_DB], f"design values ({why})")
    info = dict(hardware_rev=HW_REV)
    if a.ladder_db:
        a.ladder_db, a.levels_file = [float(x) for x in a.ladder_db.split(",")], None
        info.update(source="--ladder-db typed on the command line (no levels file: hardware revision and "
                           "condition of the measurement are not on record)", ladder4_db=a.ladder_db)
    else:
        f = a.levels or latest_levels()
        if a.levels:                            # a file given by name is never used if it is from another circuit
            why = check_levels(json.load(open(f)))
            if why:
                raise SystemExit(f"{f}: {why}")
        if not f:
            old = [x for x in glob.glob(os.path.join(B.DATADIR, "asklevels_*.json"))]
            if need:
                raise SystemExit(
                    f"2-ASK / 4-ASK need the levels measured on the present circuit ({HW_REV}), and there is no such "
                    f"file here ({len(old)} levels file(s) of earlier circuits are not used).\n  Transmitter laptop, "
                    "electrodes as in the run:   python msp_trx_ber.py levels --condition "
                    f"{a.condition or '<as the run>'}\n  then on this laptop paste the 'import-levels' line it prints "
                    "(or copy the json into data_maxtouch/).\n  OOK and FSK need no levels: --schemes ook,fsk")
            a.ladder_db, a.levels_file = design("no levels measured on this circuit yet")
            info.update(source=a.levels_file, ladder4_db=a.ladder_db)
        else:
            L = json.load(open(f))
            if L.get("warnings"):
                if need:
                    raise SystemExit(f"{f}: levels not usable ({'; '.join(L['warnings'])}) - fix and rerun 'levels'"
                                     "  (OOK and FSK need no levels: --schemes ook,fsk)")
                a.ladder_db, a.levels_file = design("the newest levels file is not usable")
                info.update(source=a.levels_file, ladder4_db=a.ladder_db)
            else:
                a.ladder_db, a.levels_file = list(L["ladder4_db"]), os.path.relpath(f, HERE)
                info.update(source=f"measured, {a.levels_file}", file=a.levels_file, id=L["levels_id"],
                            created=L["created"], condition=L.get("condition"), counts=L["counts"], db=L["db"],
                            swing_vpp=L["swing_vpp"], scope_vpp=L.get("scope_vpp"), ladder4_db=a.ladder_db,
                            firmware=L.get("firmware"), notes=L.get("notes"))
                print("levels: " + describe_levels(L))
                age = (datetime.datetime.now() - datetime.datetime.strptime(L["created"], "%Y%m%d_%H%M%S")).total_seconds()
                if a.cmd in ("run", "rx", "tx"):
                    if a.condition and L.get("condition") and a.condition != L["condition"]:
                        print(f"  ** the levels were measured in condition {L['condition']!r}, this session is "
                              f"{a.condition!r} - measure them again in this set-up if anything at the electrodes changed **")
                    if age > 24 * 3600:
                        print(f"  ** the levels are {age / 3600:.0f} h old - measure them again if the board or the "
                              "set-up was touched since **")
    if len(a.ladder_db) != 4 or not all(x > y for x, y in zip(a.ladder_db, a.ladder_db[1:])):
        raise SystemExit(f"4-ASK ladder {a.ladder_db} must be 4 decreasing values [dB]")
    SESSION["levels"] = info


# ================================================================ send (transmit only, the firmware's own commands)
def send(a):
    need_current(a)
    tx, info = open_board(a)
    print(f"Transmitter: {info['line']}")
    try:
        for br in [float(x) for x in a.bitrates.split(",")]:
            for mod in a.schemes:
                if mod == "ask2":
                    tx.ask(f"asklo {a.ask2_index}", r"^# asklo")
                line = dict(ook=f"ook {a.carrier:.3f} {br:g} prbs {a.bits}",
                            ask2=f"ask2 {a.carrier:.3f} {br:g} prbs {a.bits}",
                            ask4=f"ask4 {a.carrier:.3f} {br / 2:g} prbs {a.bits}",
                            fsk=f"fsk {a.carrier:.3f} {a.fsk_zero:.3f} {br:g} prbs {a.bits}")[mod]
                r = tx.ask(line, r"^# (ook|ask\d|fsk)")
                if "refused" in r:
                    raise SystemExit(f"{line!r}: {r}")
                print(f"\n{br:g} bit/s {A.MOD_NAME[mod]}: {line}\n  {r}", flush=True)
                if not tx.wait_done(1.0 + a.bits / br + 5):
                    raise SystemExit("  the schedule did not finish in time")
                st = tx.status()
                print(f"  state {st['state']}, steps {st['events']}, failed switch writes {st.get('adg_err')}, "
                      f"latest step {st.get('late_max')} ticks (of 30.5 us) late")
                time.sleep(1.0)
    except KeyboardInterrupt:
        print("stopped (Ctrl+C)")
    finally:
        tx.close()


# ================================================================ synth (simulated panel; no hardware)
def synth(a):
    import fsk4_trx_ber as F4
    root = tempfile.mkdtemp(prefix="msp_synth_")
    rng = np.random.default_rng(20261127)
    dirs = []
    for r in A.plan_all(a):
        _, plan = schedule(r["mod"], r["rate"], r["seq"]["phase"], ber_args(a))
        if r["mod"] == "ask4":
            t, X, meta = F4.synth_capture4(plan, r["seq"]["phase"], rng)
        elif r["mod"] in ("ask2", "fsk"):       # two levels on the panel: the low one jittered around its nominal
            low = plan["ladder_db"][1] + rng.uniform(-1.5, 1.5)
            t, X, meta = B.synth_capture("fsk", plan, r["seq"]["phase"], rng, fsk_db=low, gap_p=0.02)
        else:
            t, X, meta = B.synth_capture("ook", plan, r["seq"]["phase"], rng, gap_p=0.02)
        meta.update(modulation=r["mod"], send=r["seq"]["keys"], chunk=r["chunk"], round0=r["rounds"][0],
                    round1=r["rounds"][1], frame_index0=int(r["seq"]["frame_index0"]), args=dict(synthetic=True))
        d = os.path.join(root, f"SIM_{r['mod']}_{r['bit_rate']:g}bps_c{r['chunk']}")
        R.save(d, t, X, meta)
        B.save_seq(d, r["seq"])
        dirs.append(d)
    analyse(dirs, os.path.join(root, "askber_synth"),
            dict(synthetic=True, frame=A.frame_note(B.send_list(a)), ladder_db=a.ladder_db, ask2_index=a.ask2_index,
                 fsk_db=a.fsk_db),
            f"SIMULATED panel scans (not a measurement), 4-ASK ladder {a.ladder_db}, FSK low tone {a.fsk_db:g} dB")


_SHOW_PLAN = A.show_plan


def show_plan(a, runs):
    _SHOW_PLAN(a, runs)
    n, f = MTX.carrier(a.carrier, BOARD["smclk"])
    src = "measured clock" if BOARD["measured"] else "nominal 16 MHz - the board's real clock is a few % off"
    print(f"MSP430 board: carrier {a.carrier:g} Hz -> 16 MHz / {n} = {f:.1f} Hz ({src})"
          + (f"; FSK state 0: {a.fsk_zero:g} Hz -> / {MTX.n_of_hz(a.fsk_zero, BOARD['smclk'])} = "
             f"{MTX.carrier(a.fsk_zero, BOARD['smclk'])[1]:.1f} Hz, expected {a.fsk_db:g} dB on the panel"
             if "fsk" in a.schemes else ""))
    L = SESSION.get("levels") or {}
    print(f"hardware {HW_REV}; levels: {L.get('source', 'not resolved')}"
          + (f"   levels id {L['id']}  (the same id on both laptops = the same calibration)" if L.get("id") else ""))


patch()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=("levels", "import-levels", "send", "plan", "run", "tx", "rx", "analyse", "synth"))
    ap.add_argument("what", nargs="*", help="analyse: run folders (globs ok); import-levels: the line 'levels' printed")
    ap.add_argument("--label", default="msp")
    ap.add_argument("--bitrates", default="30,60,90",
                    help="bit rates [bit/s] (default 30,60,90); 4-ASK symbol rate = rate / 2 (15 / 30 / 45 symbols/s)")
    ap.add_argument("--schemes", default="ask4",
                    help="on-air schemes to send, of " + ",".join(MODS) + " (default ask4 only, since 2026-11-30; "
                         "the others are still there: --schemes ook,ask2,ask4,fsk)")
    ap.add_argument("--ask2-index", type=int, choices=(1, 2), default=2, help="2-ASK low level: 1 = mid (R2), 2 = min (R3, default)")
    ap.add_argument("--bits", type=int, default=512, help="send: PRBS9 bits per scheme and bit rate")
    ap.add_argument("--carrier", type=float, default=A.CARRIER,
                    help="carrier / FSK state-1 tone [Hz]; the board sends the nearest 16 MHz / N (default 159585 -> 160.0 kHz)")
    ap.add_argument("--fsk-zero", type=float, default=FSK_ZERO, help="FSK state-0 tone [Hz] (default 168000 -> 168.4 kHz)")
    ap.add_argument("--fsk-db", type=float, default=FSK_DB,
                    help="FSK: expected panel level of the state-0 tone against the state-1 tone [dB] (blind decoder start)")
    ap.add_argument("--levels", help="asklevels_*.json from 'levels' (default: the newest one measured on the present "
                                     "circuit; files of earlier circuits are refused)")
    ap.add_argument("--ladder-db", help="override: 4 levels [dB], max first, e.g. 0,-3.5,-9.0,-40 (the record then "
                                        "holds no levels file)")
    ap.add_argument("--scope-vpp", help="levels: oscilloscope readings MAX,MID,MIN,OFF [Vpp] for the record, e.g. "
                                        "1.8,1.2,0.64,0 (compared with the receive pin's values)")
    ap.add_argument("--decoder", choices=("frozen", "adapt2", "both"), default="both",
                    help="4-ASK frames without preamble: frozen = trx-nopre-2 only (the reference; start given by the "
                         "tool); adapt2 = decode_trx_adapt2 with its own acquisition (experimental, not locked); both "
                         "(default) = the frozen rows as always plus the adapt-2 rows and its synchronisation report")
    ap.add_argument("--send", default=I2O.KEY_R12C8, help="frame type: i2o_r12_c8 (DEFAULT since 2026-12-01: header 3|3|4, payload 16, CRC-8, rate 1/2, 68 symbols = 34 in 4-ASK, no preamble), i2o_np (the default before: 48 info bits, CRC-16, 96 symbols), i2o_np8 (short: header 3|3|4, CRC-8, 76 symbols), i2o_r23_p4c4 (rate 2/3, preamble 4, payload 16, CRC-4, 50 symbols), i2o_r23_c8 (rate 2/3, payload 16, CRC-8, 52 symbols), i2o_r12_c8_il (i2o_r12_c8 with its code bits interleaved, same info bits for the same seed: compare with an i2o_r12_c8 session), i2o, cc4")
    ap.add_argument("--ignore-sync", action="store_true", help="analyse: decode frames with a sync as if it had not been sent")
    ap.add_argument("--baseline-nopre1", action="store_true",
                    help="run / rx / analyse / synth: also decode with the earlier blind decoder trx-nopre-1 (baseline "
                         "rows; the results come from the frozen trx-nopre-2 either way)")
    ap.add_argument("--rounds", type=int, default=50, help="frames per (scheme, bit rate) (default 50)")
    ap.add_argument("--seed", type=int, default=1027)
    ap.add_argument("--current-ma", type=float,
                    help="optional: a declared current of the max level, kept in the record next to the circuit's "
                         "short-circuit bound (3.3 mApp); not a safety statement")
    ap.add_argument("--condition", help="condition for the record, e.g. agar (required for levels)")
    ap.add_argument("--calibrate", choices=("finger-on", "finger-off"), default="finger-on")
    ap.add_argument("--pause", action="store_true", help="wait for Enter before each recording")
    ap.add_argument("--lead", type=float, default=4.0)
    ap.add_argument("--y0", type=int, default=0)
    ap.add_argument("--ny", type=int, default=28)
    ap.add_argument("--patch", type=R.parse_patch)
    ap.add_argument("--keep-noise-suppression", action="store_true")
    ap.add_argument("--keep-touch", action="store_true")
    ap.add_argument("--out", help="analyse: output folder")
    ap.add_argument("--start-window", type=float, default=10.0, help="rx: seconds after START TX NOW in which the TX laptop must start")
    ap.add_argument("--auto", action="store_true", help="tx / rx: only the first recording is started by hand")
    ap.add_argument("--gap", type=float, default=30.0, help="--auto: seconds between recordings (both laptops)")
    MTX.add_hw_args(ap)
    a = ap.parse_args()
    if a.label and re.search(r"[^\w.-]", a.label):     # a '/' in the label made the file name a missing folder
        clean = re.sub(r"[^\w.-]+", "_", a.label)
        print(f"--label {a.label!r} -> {clean!r} (only letters, digits, _ . - go into file names)")
        a.label = clean
    A.BASELINE = a.baseline_nopre1
    A.DECODER = a.decoder
    a.schemes = [m.strip() for m in a.schemes.split(",") if m.strip()]
    if not a.schemes or any(m not in MODS for m in a.schemes):
        raise SystemExit(f"--schemes: choose from {','.join(MODS)}")
    a.schemes = [m for m in MODS if m in a.schemes]
    if not MTX.n_of_hz(a.carrier) or ("fsk" in a.schemes and not MTX.n_of_hz(a.fsk_zero)):
        raise SystemExit("carrier outside what the board can make (16 MHz / N, about 1 kHz .. 2 MHz)")
    if a.cmd == "levels":
        levels(a); return
    if a.cmd == "import-levels":
        import_levels(a); return
    if a.cmd == "send":
        send(a); return
    if a.cmd == "analyse":
        A.IGNORE_SYNC = a.ignore_sync
        dirs = sorted({d for p in a.what for d in glob.glob(p) if os.path.exists(os.path.join(d, "meta.json"))})
        if not dirs:
            raise SystemExit("no run folders found")
        keys = sorted({str(k) for d in dirs for k in np.load(os.path.join(d, "tx_seq.npz"))["keys"]})
        A.frame_mode(keys)
        stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        analyse(dirs, a.out or os.path.join(B.DATADIR, f"askber_analysis_{stamp}"), dict(frame=A.frame_note(keys)),
                title=("SYNC IGNORED (decoded as if sent without preamble) - " + ", ".join(keys)) if a.ignore_sync else None)
        return
    A.frame_mode(B.send_list(a))
    resolve_ladder(a, need=(a.cmd in ("run", "rx") and bool(set(a.schemes) & {"ask2", "ask4"})))   # OOK / FSK: no ladder
    if a.cmd == "rx":                           # no board on this laptop: the record still names the circuit's bound
        need_current(a)
    if a.cmd == "plan":
        show_plan(a, A.plan_all(a))
    elif a.cmd == "run":
        A.run(a)
    elif a.cmd == "tx":
        A.tx_only(a)
    elif a.cmd == "rx":
        A.rx_only(a)
    else:
        synth(a)


if __name__ == "__main__":
    main()
