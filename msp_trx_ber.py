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
LEVEL RESPONSE (2026-12-03; the MSP counterpart of wavegen_response.py): the board plays a staircase - carrier off the
pin (offmode 1), MAX, off, MID, off, MIN, off, 4A, off, then the same in reverse - and the maXTouch laptop measures the
panel's rms at each level (as wavegen_response.py: std of the delta over the middle of the step, top nodes), the floor
in the gaps, and the panel's ladder in dB re MAX next to the E+ ladder of the newest levels file:
   python msp_trx_ber.py resp-rx --label agar --condition agar      maXTouch laptop: Enter, then START TX NOW
   python msp_trx_ber.py resp-tx --label agar --condition agar      MSP laptop: Enter after START TX NOW
   python msp_trx_ber.py resp-run --label agar --condition agar     board and maXTouch on one laptop
   python msp_trx_ber.py resp-plan | resp-synth | resp-analyse data_maxtouch/mspresp_<label>_<time>
   [--resp-hold 4] [--resp-gap 2] [--resp-reps 2] [--resp-trim 0.5] [--top 4] [--carrier 159585]
   both laptops must show the same response id; output data_maxtouch/mspresp_<label>_<time>/ (result.png, levels.csv)
AMPLITUDE SWEEP (2026-12-03, NEEDS FIRMWARE REV 4 'duty' / 'gate'; the MSP counterpart of wavegen_response.py with many
amplitudes): the carrier's duty cycle at MAX / MID / MIN steps the 160 kHz component through --dsweep-db (default 0 to
-40 dB in 2.5 dB), the carrier off the pin between the amplitudes; the transmitter measures each amplitude at A12:
   python msp_trx_ber.py dsweep-rx --label agar --condition agar    maXTouch laptop: Enter, then START TX NOW
   python msp_trx_ber.py dsweep-tx --label agar --condition agar    MSP laptop: Enter after START TX NOW; at the end
                                                                    it prints a 'dsweep-import' line for the other laptop
   python msp_trx_ber.py dsweep-import <text>; dsweep-analyse data_maxtouch/mspdsweep_<label>_<time>   (x axis in Vpp)
   python msp_trx_ber.py dsweep-run | dsweep-plan | dsweep-synth    one laptop / the plan / simulated panel
   [--dsweep-db 0:-40:2.5] [--dsweep-hold 3] [--dsweep-gap 1.5] [--dsweep-reps 2]; both laptops show the same sweep id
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
import csv
import datetime
import glob
import hashlib
import json
import os
import re
import signal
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
                if a.cmd in ("run", "rx", "tx", "resp-tx", "resp-rx", "resp-run", "dsweep-tx", "dsweep-rx", "dsweep-run"):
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


# ================================================================ resp-*: the panel's response to each switch level
# (2026-12-03) The MSP430 counterpart of wavegen_response.py: instead of a wave generator set by hand, the board plays
# a staircase of its four switch levels with the carrier off the pin in between, and the maXTouch laptop measures the
# panel's rms at each level. Answers: does the panel follow the E+ ladder (screen dB re MAX against E+ dB re MAX)?
RESP_STEP_US = 250_000                          # schedule cell [us]; --resp-hold / --resp-gap are multiples of it
RESP_NAME = ("MAX", "MID", "MIN", "4A")         # 4A = the 4-ASK 'OFF' symbol: switch on VREF, carrier still running
RESP_TOOL = "msp-resp-1"


def resp_layout(a):
    """-> (cells, segs): the level of every RESP_STEP_US cell (None = carrier off the pin) and the segments
    [dict(level, rep, t0, t1)] in seconds from the first step. A gap first, then per repetition the four levels,
    each followed by a gap; odd repetitions in reverse order (MAX first / 4A first), so drift shows as a rep difference."""
    Ts = RESP_STEP_US / 1e6
    hold, gap = a.resp_hold / Ts, a.resp_gap / Ts
    if abs(hold - round(hold)) > 1e-6 or abs(gap - round(gap)) > 1e-6 or round(hold) < 4 or round(gap) < 4:
        raise SystemExit(f"--resp-hold / --resp-gap: multiples of {Ts:g} s, at least 1 s")
    if a.resp_trim < 0 or 2 * a.resp_trim + 0.5 > min(a.resp_hold, a.resp_gap):
        raise SystemExit(f"--resp-trim {a.resp_trim:g}: at least 0.5 s of every level and gap must remain after "
                         "trimming both ends")
    if a.resp_reps < 1:
        raise SystemExit("--resp-reps: at least 1")
    cells, segs = [], []

    def add(k, n, rep):
        segs.append(dict(level=k, rep=rep, t0=len(cells) * Ts, t1=(len(cells) + n) * Ts))
        cells.extend([k] * n)
    add(None, int(round(gap)), 0)
    for r in range(a.resp_reps):
        for k in ((0, 1, 2, 3) if r % 2 == 0 else (3, 2, 1, 0)):
            add(k, int(round(hold)), r)
            add(None, int(round(gap)), r)
    if len(cells) > MTX.MAXW:
        raise SystemExit(f"the staircase has {len(cells)} cells, the board holds {MTX.MAXW}: fewer --resp-reps")
    return cells, segs


def resp_schedule(a):
    cells, segs = resp_layout(a)
    words = [A.word(k, a.carrier) for k in cells]               # None -> no carrier (offmode 1: off the pin too)
    rid = hashlib.sha256(json.dumps([RESP_TOOL, RESP_STEP_US, words]).encode()).hexdigest()[:8]
    return [(RESP_STEP_US, 1, words)], cells, segs, rid


def resp_show(a, cells, segs, rid):
    n, f = MTX.carrier(a.carrier, BOARD["smclk"])
    tot = len(cells) * RESP_STEP_US / 1e6
    print(f"level response: carrier {a.carrier:g} Hz -> 16 MHz / {n} = {f:.1f} Hz"
          + ("" if BOARD["measured"] else " (nominal clock)") + f"; {a.resp_reps} x (MAX, MID, MIN, 4A), "
          f"{a.resp_hold:g} s each, {a.resp_gap:g} s carrier off the pin before and after each; measured over the middle "
          f"(trim {a.resp_trim:g} s at both ends); {tot:.0f} s on air")
    print(f"response id {rid}  (resp-tx and resp-rx must show the same id)")
    return tot


def resp_open(a):
    """the board, with 'offmode 1': the gaps take the carrier off the pin (the true carrier-off floor)"""
    need_current(a)
    tx, info = open_board(a)
    try:
        tx.offmode(1)
    except Exception as e:                      # noqa: BLE001
        tx.off(); tx.close()
        raise SystemExit(f"this MspTRX firmware has no 'offmode' ({e}): flash the current firmware/MspTRX") from None
    return tx, info


def resp_close(tx):
    try:
        tx.off()
        try:
            tx.offmode(0)                       # back to the default every other tool expects
        except Exception as e:                  # noqa: BLE001
            print(f"  ! could not set offmode 0 ({e}) - the next tool sets it anyway")
    finally:
        tx.close()


def resp_tx(a):
    """transmitter laptop: upload the staircase, start it on Enter after the maXTouch laptop's START TX NOW"""
    sched, cells, segs, rid = resp_schedule(a)
    tx, info = resp_open(a)
    tot = resp_show(a, cells, segs, rid)
    log = dict(tool=RESP_TOOL, response_id=rid, info=info["line"], clock=info["clock"],
               args={k: v for k, v in vars(a).items() if k != "what"})
    path = os.path.join(B.DATADIR, f"msprespx_{a.label}_{datetime.datetime.now():%Y%m%d_%H%M%S}.json")
    try:
        got = tx.upload_schedule(sched)
        input(f"uploaded {got}.\nPress Enter when the maXTouch laptop shows >>> START TX NOW <<< ")
        t_first, _ = tx.go()
        print(f"sending ({tot:.0f} s) ...", flush=True)
        ok = tx.wait_done(MTX.GO_DELAY_MS / 1e3 + tot + 5)
        st = tx.status()
        log.update(t_first_local=t_first, status=st, finished=ok)
        print(f"sent: state {st.get('state')}, steps {st.get('events')}, failed switch writes {st.get('adg_err')}"
              + ("" if ok else "  ** did not finish **"))
    except KeyboardInterrupt:
        print("stopped (Ctrl+C)")
        log["stopped"] = True
    finally:
        resp_close(tx)
        json.dump(log, open(path, "w"), indent=1)
    print(f"log: {os.path.relpath(path, HERE)}")


def resp_ladder(info):
    """-> (E+ Vpp per level or None, E+ dB re MAX per level or None, source). Measured: the MAX swing of 'levels' and
    the other levels scaled by their measured carrier amplitude; design: the ladder's open-circuit values, no 4A."""
    if info.get("db") and info.get("swing_vpp"):
        return ([info["swing_vpp"][0] * 10 ** (x / 20) for x in info["db"]], list(info["db"]),
                f"measured at A12 (levels id {info.get('id')})")
    return [v for v, _ in SRC] + [None], DESIGN_DB + [None], "ladder design (no levels file measured on this circuit)"


def resp_find_start(t, X, t_prompt, cells, ladder, window, d0=0.0):
    """start of the staircase from the recording: the carrier's phase is new at every scan, so it shows as scan-to-
    scan scatter; its power on the 4 most active nodes, averaged per cell, is correlated with the staircase's level
    template over [t_prompt + d0, t_prompt + window] in 5 ms steps. -> (start, correlation, nodes)"""
    return find_start_tmpl(t, X, t_prompt, [0.0 if k is None else 10 ** (ladder[k] / 20) for k in cells], window, d0)


def find_start_tmpl(t, X, t_prompt, amps, window, d0=0.0):
    """resp_find_start with the expected amplitude of every RESP_STEP_US cell given (0 = carrier off)"""
    tm = 0.5 * (t[1:] + t[:-1])
    P = np.diff(X.astype(float), axis=0) ** 2 / 2
    nodes = np.argsort(-P[tm > t_prompt].mean(axis=0))[:4]
    cs = np.concatenate([[0.0], np.cumsum(P[:, nodes].mean(axis=1))])
    tmpl = np.array(amps, float)
    tmpl = tmpl - tmpl.mean()
    edges = np.arange(len(tmpl) + 1) * RESP_STEP_US / 1e6
    best = (-np.inf, t_prompt)
    for d in np.arange(d0, window, 0.005):
        idx = np.searchsorted(tm, t_prompt + d + edges)
        n = np.diff(idx)
        if (n == 0).any():
            continue
        m = np.sqrt((cs[idx[1:]] - cs[idx[:-1]]) / n)
        m -= m.mean()
        c = float(m @ tmpl / (np.linalg.norm(m) * np.linalg.norm(tmpl) + 1e-12))
        if c > best[0]:
            best = (c, t_prompt + d)
    return best[1], best[0], [int(j) for j in nodes]


def resp_record_meta(a, cells, segs, rid, chip, changed, errors, t, extra):
    xv, edb, src = resp_ladder(SESSION.get("levels") or {})
    return dict(mode="msp_level_response", tool=RESP_TOOL, response_id=rid, created=datetime.datetime.now()
                .strftime("%Y%m%d_%H%M%S"), label=a.label, condition=a.condition, carrier_asked_hz=a.carrier,
                carrier_hz=MTX.carrier(a.carrier, BOARD["smclk"])[1], step_us=RESP_STEP_US,
                cells=[-1 if k is None else k for k in cells], segs=segs, hold_s=a.resp_hold, gap_s=a.resp_gap,
                reps=a.resp_reps, trim_s=a.resp_trim, top=a.top, levels=SESSION.get("levels"),
                ep_vpp=xv, ep_db=edb, ep_source=src, template_db=list(a.ladder_db), hardware_rev=HW_REV,
                hardware=MTX.HW_NOTE, gaps="carrier off the pin (offmode 1)", names=chip.names, y0=chip.y0,
                ny=chip.ny, patch=chip.patch, chip_ctrl_orig={k: int(v) for k, v in (changed or {}).items()},
                hid_errors=errors, samples=int(len(t)), recorded_s=float(t[-1] - t[0]) if len(t) else 0.0,
                tool_sha=hashlib.sha256(open(__file__, "rb").read()).hexdigest()[:12], args={k: v for k, v in
                vars(a).items() if k != "what"}, **extra)


def resp_save(a, t, X, meta):
    d = os.path.join(a.out or B.DATADIR, f"mspresp_{a.label}_{meta['created']}")
    R.save(d, t, X, meta)
    print(f"saved {os.path.relpath(d, HERE)}")
    resp_analyse(d)


def resp_rx(a):
    """maXTouch laptop: calibrate, record, find the staircase, measure, figure (no board on this laptop)"""
    sched, cells, segs, rid = resp_schedule(a)
    tot = resp_show(a, cells, segs, rid)
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(1))
    ba = ber_args(a)
    seconds = a.start_window + tot + B.TAIL_S
    input(f"TX laptop at 'resp-tx' with response id {rid}, transmitter OFF; finger on the panel, electrode on; keep "
          f"still (~{seconds + a.lead + 2:.0f} s) - press Enter to calibrate and record ")
    chip = R.Chip(ba)
    try:
        changed = chip.setup()
        t, X, t_prompt, _, errors = R.record(chip, ba, seconds)
    finally:
        chip.restore()
    if len(t) < 50 or t_prompt is None:
        raise SystemExit("too few samples recorded - nothing saved")
    tau, c, _ = resp_find_start(t, X, t_prompt, cells, a.ladder_db, a.start_window)
    print(f"staircase start found {tau - t_prompt:.3f} s after the prompt (correlation {c:.2f})"
          + ("   ** weak - was the TX started? **" if c < 0.5 else ""))
    early = A.lead_carrier(t, X, t_prompt, chip.names) if c < 0.5 else None
    if early:
        print(f"  ** {early} **")
    resp_save(a, t, X, resp_record_meta(a, cells, segs, rid, chip, changed, errors, t, dict(
        split_tx=True, t_prompt=t_prompt, tau=tau, start_corr=c, start_from="correlation",
        start_window_s=a.start_window)))


def resp_run(a):
    """one laptop: board and maXTouch on the same computer; the start is known from the board"""
    sched, cells, segs, rid = resp_schedule(a)
    tx, info = resp_open(a)
    tot = resp_show(a, cells, segs, rid)
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(1))
    ba = ber_args(a)
    seconds = MTX.GO_DELAY_MS / 1e3 + tot + B.TAIL_S
    chip = status = None
    try:
        got = tx.upload_schedule(sched)
        input(f"uploaded {got}. Finger on the panel, electrode on; keep still (~{seconds + a.lead + 2:.0f} s) - "
              "press Enter to calibrate and record ")
        chip = R.Chip(ba)
        changed = chip.setup()
        t, X, t_prompt, t_first, errors = R.record(chip, ba, seconds, lambda: tx.go()[0])
        status = tx.status()
    finally:
        if chip:
            chip.restore()
        resp_close(tx)
    if len(t) < 50 or t_first is None:
        raise SystemExit("too few samples recorded - nothing saved")
    _, c, _ = resp_find_start(t, X, t_prompt, cells, a.ladder_db, t_first - t_prompt + 0.1, t_first - t_prompt - 0.1)
    print(f"transmitter: state {status.get('state')}, steps {status.get('events')}; correlation at its start {c:.2f}"
          + ("   ** weak **" if c < 0.5 else ""))
    resp_save(a, t, X, resp_record_meta(a, cells, segs, rid, chip, changed, errors, t, dict(
        split_tx=False, t_prompt=t_prompt, tau=t_first, start_corr=c, start_from="board", tx=info["line"],
        tx_status=status)))


def resp_analyse(d):
    meta = json.load(open(os.path.join(d, "meta.json")))
    z = np.load(os.path.join(d, "capture.npz"))
    t, X = z["t"], z["X"].astype(float)
    names, tau, trim = meta["names"], meta["tau"], meta["trim_s"]
    rows = []
    for i, s in enumerate(meta["segs"]):
        m = (t >= tau + s["t0"] + trim) & (t < tau + s["t1"] - trim)
        if m.sum() < 10:
            continue
        x = X[m]
        rows.append(dict(i=i, level=s["level"], rep=s["rep"], n=int(m.sum()), rms=x.std(axis=0), mean=x.mean(axis=0)))
    off = [r for r in rows if r["level"] is None]
    on = [r for r in rows if r["level"] is not None]
    if not off or not any(r["level"] == 0 for r in on):
        raise SystemExit(f"{d}: the recording does not cover a MAX step and a gap - was the staircase sent?")
    top = meta.get("top") or 4
    mx = np.mean([r["rms"] for r in on if r["level"] == 0], axis=0)
    nodes = [int(j) for j in np.argsort(-mx)[:top]]
    head = lambda v: float(np.sqrt(np.mean(np.asarray(v)[nodes] ** 2)))
    F = head(np.sqrt(np.mean([r["rms"] ** 2 for r in off], axis=0)))
    for r in rows:
        r["R"] = head(r["rms"])
    xv, edb = meta["ep_vpp"], meta["ep_db"]
    lv = []
    for k in range(4):
        rr = [r["R"] for r in on if r["level"] == k]
        if not rr:
            continue
        Rk = float(np.mean(rr))
        lv.append(dict(level=k, name=RESP_NAME[k], reps=rr, R=Rk, net=float(np.sqrt(max(Rk ** 2 - F ** 2, 0.0))),
                       ep_vpp=xv[k], ep_db=edb[k]))
    n0 = lv[0]["net"]
    for q in lv:
        q["screen_db"] = float(20 * np.log10(q["net"] / n0)) if q["net"] > 0 and n0 > 0 else None
        q["over_off_db"] = float(20 * np.log10(q["R"] / F)) if F > 0 else None
    clear = [q for q in lv if q["ep_vpp"] and q["R"] >= MIN_OVER_OFF * F and q["level"] < 3]
    gain = float(np.exp(np.mean([np.log(q["net"] / q["ep_vpp"]) for q in clear]))) if clear else None
    offs = [head(r["rms"]) for r in off]

    print(f"\n{os.path.basename(d)}: {meta['carrier_hz'] / 1e3:.1f} kHz MSP square wave"
          + (f", {meta['condition']}" if meta.get("condition") else "")
          + ("   ** SIMULATED, not a measurement **" if meta.get("simulated") else ""))
    print(f"start: {meta['start_from']}, correlation {meta['start_corr']:.2f}; nodes reported (strongest at MAX): "
          + ", ".join(names[j] for j in nodes))
    lost = meta["start_from"] == "correlation" and meta["start_corr"] < 0.5
    if lost:
        print(f"  ** STAIRCASE NOT FOUND (correlation {meta['start_corr']:.2f} < 0.5): the windows below are placed at a "
              "guess, so the numbers are NOT the response per level. Look at result.png: no on/off pattern = the panel "
              "did not see the levels (TX not started, or a noise floor above the carrier) **")
    print(f"carrier off the pin (the gaps): {F:.2f} counts rms; first / last gap {offs[0]:.2f} / {offs[-1]:.2f}"
          + ("   ** the floor changed during the run **" if max(offs[0], offs[-1]) > 1.5 * max(min(offs[0], offs[-1]), 0.3)
             else ""))
    print(f"E+ levels: {meta['ep_source']}")
    print(f"\n{'level':6} {'E+':>8} {'E+':>8} {'screen rms per rep':>22} {'rms':>8} {'net':>8} {'screen':>8} "
          f"{'screen-E+':>9} {'over off':>8}")
    print(f"{'':6} {'[Vpp]':>8} {'[dB]':>8} {'[counts]':>22} {'[counts]':>8} {'[counts]':>8} {'[dB]':>8} "
          f"{'[dB]':>9} {'[dB]':>8}")
    f1 = lambda v, w=8, p=1, s="": f"{'-':>{w}}" if v is None else f"{v:{s}{w}.{p}f}"
    for q in lv:
        diff = None if q["screen_db"] is None or q["ep_db"] is None else q["screen_db"] - q["ep_db"]
        print(f"{q['name']:6} {f1(q['ep_vpp'], p=3)} {f1(q['ep_db'], s='+')} {' / '.join(f'{x:.1f}' for x in q['reps']):>22} "
              f"{q['R']:8.1f} {q['net']:8.1f} {f1(q['screen_db'], s='+')} {f1(diff, 9, s='+')} {f1(q['over_off_db'], s='+')}")
    print("screen dB = net (off floor removed in power) re MAX; 'screen-E+' = how far the panel's ladder departs from "
          "the electrode's")
    if gain:
        print(f"linear fit through MAX/MID/MIN: {gain:.0f} counts per Vpp at E+")
    lad = [q["screen_db"] for q in lv]
    print("4-ASK ladder on the screen [dB re MAX]: " + " / ".join("-" if x is None else f"{x:+.1f}" for x in lad))

    with open(os.path.join(d, "response.csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["segment", "rep", "level", "samples", "rms_counts"])
        for r in rows:
            w.writerow([r["i"], r["rep"], "off" if r["level"] is None else RESP_NAME[r["level"]], r["n"], f"{r['R']:.3f}"])
    with open(os.path.join(d, "levels.csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["level", "ep_vpp", "ep_db", "rms_counts", "net_counts", "screen_db_re_max", "over_off_db",
                    "rms_per_rep"])
        for q in lv:
            w.writerow([q["name"], "" if q["ep_vpp"] is None else f"{q['ep_vpp']:.4f}",
                        "" if q["ep_db"] is None else f"{q['ep_db']:.2f}", f"{q['R']:.3f}", f"{q['net']:.3f}",
                        "" if q["screen_db"] is None else f"{q['screen_db']:.2f}",
                        "" if q["over_off_db"] is None else f"{q['over_off_db']:.2f}", " ".join(f"{x:.3f}" for x in q["reps"])])
        w.writerow(["off", "", "", f"{F:.3f}", "", "", "", " ".join(f"{x:.3f}" for x in offs)])
    with open(os.path.join(d, "nodes.csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["segment", "rep", "level", "quantity"] + names)
        for r in rows:
            for qn in ("rms", "mean"):
                w.writerow([r["i"], r["rep"], "off" if r["level"] is None else RESP_NAME[r["level"]], qn]
                           + [f"{v:.3f}" for v in r[qn]])
    json.dump(dict(staircase_found=not lost, start_corr=meta["start_corr"], nodes=[names[j] for j in nodes], off_counts=F, off_per_gap=offs, gain_counts_per_vpp=gain,
                   levels=lv, screen_ladder_db=lad, ep_source=meta["ep_source"]),
              open(os.path.join(d, "result.json"), "w"), indent=1)
    resp_plot(d, meta, t, X, lv, nodes, F, gain)
    print(f"saved {os.path.relpath(d, HERE)}/ (response.csv, levels.csv, nodes.csv, result.json, result.png)")
    if lost:
        print("  ** (the numbers above are not a measurement of the levels - see the line STAIRCASE NOT FOUND) **")


MIN_OVER_OFF = 2.0                              # a level counts for the linear fit from 6 dB over the off floor


def resp_plot(d, meta, t, X, lv, nodes, F, gain):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    blue, ink, ink2, grid, band = "#2a78d6", "#0b0b0b", "#52514e", "#e4e3df", "#f0efec"
    fig = plt.figure(figsize=(11, 8.6))
    gs = fig.add_gridspec(2, 2, height_ratios=[1, 1.25])
    ax_t, ax_r, ax_l = fig.add_subplot(gs[0, :]), fig.add_subplot(gs[1, 0]), fig.add_subplot(gs[1, 1])
    names, tau, trim = meta["names"], meta["tau"], meta["trim_s"]

    # (1) the recording: strongest node, time from the first step; the levels shaded, the measured middle darker
    j = nodes[0]
    ax_t.plot(t - tau, X[:, j], lw=0.6, color=blue)
    for s in meta["segs"]:
        if s["level"] is None:
            continue
        ax_t.axvspan(s["t0"], s["t1"], color=band, zorder=0, lw=0)
        ax_t.text((s["t0"] + s["t1"]) / 2, 1.01, RESP_NAME[s["level"]], transform=ax_t.get_xaxis_transform(),
                  ha="center", va="bottom", fontsize=8, color=ink2)
    ax_t.set_xlim(t[0] - tau, t[-1] - tau)
    ax_t.set_xlabel("time from the first step [s] (unshaded = carrier off the pin)", color=ink2)
    ax_t.set_ylabel("delta [counts]", color=ink2)
    ax_t.set_title(f"Node {names[j]}, every scan", fontsize=10, loc="left", color=ink, pad=14)

    # (2) screen rms against the level at E+
    pts = [q for q in lv if q["ep_vpp"]]
    if pts:
        xs = np.geomspace(min(q["ep_vpp"] for q in pts) / 1.5, max(q["ep_vpp"] for q in pts) * 1.5, 200)
        if gain:
            ax_r.plot(xs, gain * xs, color=ink2, lw=1, label=f"linear, {gain:.0f} counts per Vpp")
            ax_r.plot(xs, np.sqrt((gain * xs) ** 2 + F ** 2), color=ink2, lw=1, ls=":", label="linear on top of the off floor")
        ax_r.axhline(F, color=ink2, lw=1, ls="--", label=f"carrier off the pin, {F:.0f} counts")
        for q in pts:
            ax_r.plot([q["ep_vpp"]] * len(q["reps"]), q["reps"], "o", ms=5, mfc="white", mec=blue, mew=1, zorder=3)
        ax_r.plot([q["ep_vpp"] for q in pts], [q["R"] for q in pts], "o", color=blue, ms=8, mec="white", mew=1,
                  zorder=4, label="measured, mean of the repetitions (open = each)")
        for q in pts:
            ax_r.annotate(f"{q['name']} {q['R']:.0f}", (q["ep_vpp"], q["R"]), xytext=(7, -4), textcoords="offset points",
                          ha="left", va="top", fontsize=8, color=ink)
        ax_r.set_xscale("log"); ax_r.set_yscale("log")
        ax_r.set_xlim(xs[0], xs[-1])
        ax_r.set_xticks([q["ep_vpp"] for q in pts]); ax_r.set_xticks([], minor=True)
        ax_r.set_xticklabels([f"{q['ep_vpp']:.3g}" for q in pts])
        ax_r.yaxis.set_major_formatter(plt.FuncFormatter(lambda v, _: f"{v:g}"))
        ax_r.legend(fontsize=8, frameon=False, loc="upper left")
    ax_r.set_xlabel("level at E+ [Vpp] (" + ("measured" if "measured" in meta["ep_source"] else "design") + ")",
                    color=ink2)
    ax_r.set_ylabel("screen response, rms [counts]", color=ink2)
    ax_r.set_title("Response against the level at E+", fontsize=10, loc="left", color=ink)

    # (3) the ladder: dB re MAX at E+ and on the screen
    k = np.arange(len(lv))
    ep = [q["ep_db"] for q in lv]
    sc = [q["screen_db"] for q in lv]
    if any(v is not None for v in ep):
        kk = [i for i in k if ep[i] is not None]
        ax_l.plot(kk, [ep[i] for i in kk], "s-", color=ink2, lw=1.5, ms=7, mec="white", mew=1,
                  label="E+ (" + ("measured at A12" if "measured" in meta["ep_source"] else "design") + ")")
    kk = [i for i in k if sc[i] is not None]
    ax_l.plot(kk, [sc[i] for i in kk], "o-", color=blue, lw=1.5, ms=8, mec="white", mew=1, label="screen (net of the floor)")
    for i in kk:
        ax_l.annotate(f"{sc[i]:+.1f}", (i, sc[i]), xytext=(8, 0), textcoords="offset points", va="center", fontsize=8,
                      color=ink)
    if F > 0 and lv[0]["net"] > 0:
        fl = 20 * np.log10(F / lv[0]["net"])
        ax_l.axhline(fl, color=ink2, lw=1, ls="--", label=f"carrier off the pin ({fl:+.1f} dB)")
    ax_l.set_xticks(k)
    ax_l.set_xticklabels([q["name"] for q in lv])
    ax_l.set_xlim(-0.4, len(lv) - 0.4)
    ax_l.set_ylabel("level re MAX [dB]", color=ink2)
    ax_l.set_title("4-ASK ladder: electrode and screen", fontsize=10, loc="left", color=ink)
    ax_l.legend(fontsize=8, frameon=False, loc="lower left")

    for ax in (ax_t, ax_r, ax_l):
        ax.grid(color=grid, lw=0.6, which="major"); ax.set_axisbelow(True)
        ax.tick_params(colors=ink2, labelsize=9)
        for sp in ("top", "right"):
            ax.spines[sp].set_visible(False)
    fig.suptitle(f"maXTouch response to the MSP430 switch levels, {meta['carrier_hz'] / 1e3:.1f} kHz square"
                 + (f", {meta['condition']}" if meta.get("condition") else "")
                 + (" - SIMULATED" if meta.get("simulated") else "")
                 + (f" - STAIRCASE NOT FOUND (correlation {meta['start_corr']:.2f}), levels misplaced"
                    if meta["start_from"] == "correlation" and meta["start_corr"] < 0.5 else ""),
                 x=0.01, ha="left", fontsize=12, color="#c0392b" if meta["start_corr"] < 0.5 else ink)
    fig.tight_layout()
    fig.savefig(os.path.join(d, "result.png"), dpi=140)
    plt.close(fig)


def resp_synth(a):
    """no hardware: a synthetic panel (carrier = scatter with a new phase per scan, a screen ladder that compresses a
    little, the 4A leak, noise and drift), started at a random time after the prompt - tests the start search and
    the analysis, not the panel"""
    sched, cells, segs, rid = resp_schedule(a)
    tot = resp_show(a, cells, segs, rid)
    rng = np.random.default_rng(a.seed)
    rate, lead = 130.0, a.lead
    t_prompt = 1.7e9 + lead
    t = 1.7e9 + np.cumsum(rng.uniform(0.8, 1.2, int((lead + a.start_window + tot + B.TAIL_S) * rate)) / rate)
    tau = t_prompt + rng.uniform(1.0, a.start_window - 2.0)
    ny = a.ny
    prof = np.exp(-0.5 * ((np.arange(ny) - 5.0) / 1.3) ** 2)
    screen = [0.0, -4.0, -11.0, -27.0]          # what the synthetic panel does (the E+ ladder is the template's)
    lvl = np.full(len(t), np.nan)
    i = np.floor((t - tau) / (RESP_STEP_US / 1e6)).astype(int)
    ok = (i >= 0) & (i < len(cells))
    lvl[ok] = [-1 if cells[c] is None else cells[c] for c in i[ok]]
    amp = np.where(np.isnan(lvl) | (lvl < 0), 0.0, 1200 * 10 ** (np.take(screen, np.clip(np.nan_to_num(lvl), 0, 3).astype(int)) / 20))
    X = (amp[:, None] * prof[None, :] * np.cos(rng.uniform(0, 2 * np.pi, len(t)))[:, None]
         + rng.normal(0, 6, (len(t), ny)) + np.linspace(0, 8, len(t))[:, None])
    X = np.round(X).astype(np.int16)
    chip = types.SimpleNamespace(names=[f"Y{a.y0 + k}" for k in range(ny)], y0=a.y0, ny=ny, patch=None)
    found, c, _ = resp_find_start(t, X, t_prompt, cells, a.ladder_db, a.start_window)
    print(f"synthetic start {tau - t_prompt:.3f} s after the prompt; found {found - t_prompt:.3f} s "
          f"({1e3 * (found - tau):+.0f} ms), correlation {c:.2f}; synthetic screen ladder {screen} dB")
    a.out = a.out or tempfile.mkdtemp(prefix="msp_resp_synth_")
    resp_save(a, t, X, resp_record_meta(a, cells, segs, rid, chip, {}, 0, t, dict(
        split_tx=True, t_prompt=t_prompt, tau=found, start_corr=c, start_from="correlation", simulated=True,
        true_tau=tau, synthetic_screen_db=screen)))


# ================================================================ dsweep-*: amplitude sweep by the carrier's duty cycle
# (2026-12-03, firmware rev 4) The panel's response against the carrier amplitude at many amplitudes, as in
# wavegen_response.py, with the MSP board: a pulse train high for t of N ticks carries sin(pi t / N) of the 50 %
# square wave's 160 kHz component, so the duty cycle at MAX / MID / MIN covers 0 .. -40 dB in small steps. Host-timed
# (the board's 'cw' + 'duty' + 'gate'), the carrier off the pin between the points; the transmitter measures every
# point's 160 kHz component at A12 while it is on; the maXTouch laptop finds the start as in resp-*.
DS_TOOL = "msp-dsweep-1"
DS_SETTLE = 0.6                                 # s after a point starts before the A12 capture
DS_MIN_TICKS = 5                                # wider pulses preferred: below ~5 ticks (0.3 us) the edges matter
DS_CAPS = 3                                     # 'cap 512' per amplitude, fitted together (~0.35 s each)


def ds_fit(caps):
    """160 kHz component [counts] of A12 from cap records [(phase ticks, sample, N)]: the samples averaged per tick of
    the carrier period, then the first DFT bin of that one period - exact for any pulse shape. (carrier_fit's sine fit
    leaks the pulse train's harmonics when the phases are not evenly covered: +-2 dB at 3 % duty in the simulation;
    this estimate: 0.02 dB.) Ticks never sampled are interpolated; coverage = the fraction sampled."""
    N = caps[0][2]
    if not N:
        return dict(amp=0.0, coverage=0.0, n=int(sum(len(c[1]) for c in caps)), period=0)
    ph = np.concatenate([c[0] for c in caps]).astype(int) % N
    v = np.concatenate([c[1] for c in caps]).astype(float)
    sm, cn = np.bincount(ph, v, N), np.bincount(ph, None, N)
    have = cn > 0
    m = np.full(N, np.nan)
    m[have] = sm[have] / cn[have]
    if not have.all():
        i = np.arange(N)[have]
        m = np.interp(np.arange(N), np.r_[i - N, i, i + N], np.r_[m[have], m[have], m[have]])
    return dict(amp=float(2 * abs(np.fft.fft(m)[1]) / N), coverage=float(have.mean()), n=int(len(v)), period=int(N),
                sine_fit_amp=MTX.carrier_fit(ph, v, N)["amp"])


def ds_points(a):
    """-> [(level, ticks, model dB)], weakest first, for the targets --dsweep-db start:stop:step [dB re MAX at 50 %].
    Model = the ladder's DESIGN dB + 20 log10 sin(pi t / N), N nominal: the same on both laptops whatever their
    levels files and clocks. Per target: the highest level whose pulse is at least DS_MIN_TICKS wide within 0.6 dB,
    else the nearest of all. The real amplitudes are measured at A12 during the sweep."""
    try:
        d0, d1, st = [float(x) for x in a.dsweep_db.split(":")]
        assert st > 0 and d0 >= d1
    except (ValueError, AssertionError):
        raise SystemExit("--dsweep-db start:stop:step [dB re MAX at 50 %], start >= stop, step > 0, e.g. 0:-40:2.5") from None
    n = MTX.n_of_hz(a.carrier)
    cand = [(k, t, float(DESIGN_DB[k] + 20 * np.log10(np.sin(np.pi * t / n)))) for k in range(3)
            for t in range(1, n // 2 + 1)]
    out = []
    for target in d0 - st * np.arange(int(round((d0 - d1) / st)) + 1):
        good = [q for q in cand if abs(q[2] - target) <= 0.6 and q[1] >= DS_MIN_TICKS]
        c = min(good, key=lambda q: (q[0], abs(q[2] - target))) if good else min(cand, key=lambda q: abs(q[2] - target))
        if abs(c[2] - target) <= st / 2 + 0.6 and all(abs(c[2] - q[2]) >= min(1.0, st / 2) for q in out):
            out.append(c)
    if len(out) < 2:
        raise SystemExit("--dsweep-db: fewer than 2 amplitudes")
    return sorted(out, key=lambda q: q[2])


def ds_layout(a):
    """-> (points, segs, cell amplitudes, sweep id). segs: dict(point index or None = gap, rep, t0, t1) [s from the
    start]; a gap first, then every point followed by a gap; odd repetitions strongest first"""
    pts = ds_points(a)
    Ts = RESP_STEP_US / 1e6
    hold, gap = a.dsweep_hold / Ts, a.dsweep_gap / Ts
    if abs(hold - round(hold)) > 1e-6 or abs(gap - round(gap)) > 1e-6 or round(hold) < 6 or round(gap) < 4:
        raise SystemExit(f"--dsweep-hold (>= 1.5 s) / --dsweep-gap (>= 1 s): multiples of {Ts:g} s")
    if a.resp_trim < 0 or 2 * a.resp_trim + 0.5 > min(a.dsweep_hold, a.dsweep_gap):
        raise SystemExit(f"--resp-trim {a.resp_trim:g}: at least 0.5 s of every point and gap must remain")
    if a.dsweep_measure and a.dsweep_hold < DS_SETTLE + 0.5 * DS_CAPS + 0.5:
        raise SystemExit(f"--dsweep-hold: at least {DS_SETTLE + 0.5 * DS_CAPS + 0.5:g} s for the A12 captures "
                         "(or --no-dsweep-measure)")
    hold, gap = int(round(hold)), int(round(gap))
    segs, amps = [], []

    def add(i, n, rep):
        segs.append(dict(point=i, rep=rep, t0=len(amps) * Ts, t1=(len(amps) + n) * Ts))
        amps.extend([0.0 if i is None else float(10 ** (pts[i][2] / 20))] * n)
    add(None, gap, 0)
    for r in range(max(a.dsweep_reps, 1)):
        for i in (range(len(pts)) if r % 2 == 0 else range(len(pts) - 1, -1, -1)):
            add(i, hold, r)
            add(None, gap, r)
    sid = hashlib.sha256(json.dumps([DS_TOOL, RESP_STEP_US, a.carrier, pts, [(s["point"], s["t0"], s["t1"]) for s in segs]],
                                    default=float).encode()).hexdigest()[:8]
    return pts, segs, amps, sid


def ds_show(a, pts, segs, sid):
    n = MTX.n_of_hz(a.carrier)
    tot = segs[-1]["t1"]
    print(f"duty-cycle amplitude sweep: carrier {a.carrier:g} Hz (16 MHz / {n} nominal), {len(pts)} amplitudes x "
          f"{a.dsweep_reps} (odd repetitions strongest first), {a.dsweep_hold:g} s each, {a.dsweep_gap:g} s carrier off "
          f"the pin between; {tot:.0f} s on air")
    print("  amplitudes (model, dB re MAX at 50 %): " + "  ".join(f"{q[2]:+.1f} ({LEVEL_NAME[q[0]].split()[0]} {q[1]}/{n})"
                                                             for q in pts))
    print(f"sweep id {sid}  (dsweep-tx and dsweep-rx must show the same id)")
    return tot


def ds_open(a):
    need_current(a)
    tx, info = open_board(a)
    if info.get("duty") is None:
        tx.off(); tx.close()
        raise SystemExit("this MspTRX firmware has no 'duty' (rev 4): flash firmware/MspTRX/build/MspTRX_rev4.hex first")
    return tx, info


def ds_play(tx, a, pts, segs, t0, log, stop):
    """the sweep on the board, host-timed from t0 (this laptop's clock). Gaps: the carrier off the pin; the next
    point's level and duty are set during the gap, so only 'gate 0' falls on the point's start."""
    n_nom = MTX.n_of_hz(a.carrier)
    tx.level(3)                                 # cw starts on VREF, then off the pin
    tx.duty(0)
    r = tx.tone(a.carrier)
    if not r.startswith("# cw ") or "bad" in r:
        raise RuntimeError(f"cw refused: {r}")
    tx.gate(1)
    log["cw"] = r
    meas, ev = [], []
    try:
        for j, s in enumerate(segs):
            if stop.is_set():
                break
            if s["point"] is None:
                if not A.sleep_until(t0 + s["t0"]) and j:
                    ev.append(dict(seg=j, late_s=time.time() - t0 - s["t0"]))
                if j:
                    tx.gate(1)
                ev.append(dict(seg=j, what="off", t=time.time() - t0))
                nxt = next((q["point"] for q in segs[j + 1:] if q["point"] is not None), None)
                if nxt is not None:
                    k, tk, _ = pts[nxt]
                    tx.level(k)
                    tx.duty(tk)
                if a.dsweep_measure and j == 0:  # the floor at A12 once, carrier off the pin
                    log["floor"] = ds_fit([tx.cap(512)])
                continue
            A.sleep_until(t0 + s["t0"])
            tx.gate(0)
            ev.append(dict(seg=j, what="on", point=s["point"], t=time.time() - t0))
            if a.dsweep_measure:
                A.sleep_until(t0 + s["t0"] + DS_SETTLE)
                f = ds_fit([tx.cap(512) for _ in range(DS_CAPS)])
                k, tk, db = pts[s["point"]]
                meas.append(dict(point=s["point"], rep=s["rep"], level=k, ticks=tk, n_nominal=n_nom, model_db=db,
                                 amp=f["amp"], coverage=f["coverage"], sine_fit_amp=f.get("sine_fit_amp"),
                                 period=f["period"], t_meas_end=time.time() - t0, t_point_end=s["t1"]))
                print(f"  {db:+6.1f} dB model ({LEVEL_NAME[k].split()[0]} {tk}/{f['period']}): A12 {f['amp']:7.1f} counts"
                      + ("" if f["coverage"] >= 0.8 else f"  ** only {100 * f['coverage']:.0f} % of the period sampled **")
                      + ("" if time.time() - t0 < s["t1"] else "  ** the capture ran past the end of the point **"),
                      flush=True)
    finally:
        log.update(events=ev, meas=meas)
        try:
            tx.gate(1)
        except Exception:                       # noqa: BLE001
            pass


def ds_close(tx):
    try:
        tx.off()
    finally:
        try:
            tx.level(0)                         # the firmware keeps the cw level and the duty: back to the defaults
            tx.duty(0)
        except Exception as e:                  # noqa: BLE001
            print(f"  ! could not reset level / duty ({e}) - the next tool resets the duty anyway")
        tx.close()


def ds_meas_summary(log, a, sid):
    """the transmitter's A12 measurements, per point (mean over the repetitions), as stored and as the token carries"""
    ms = log.get("meas") or []
    per = {}
    for m in ms:
        per.setdefault(m["point"], []).append(m["amp"])
    pts = {m["point"]: m for m in ms}
    rows = [dict(point=i, level=pts[i]["level"], ticks=pts[i]["ticks"], model_db=pts[i]["model_db"],
                 amp=float(np.mean(v)), amp_reps=[float(x) for x in v], period=pts[i]["period"],
                 vpp=float(2 * np.mean(v) * MTX.V_DRIVE / 4095)) for i, v in sorted(per.items())]
    return dict(kind="dsweep_meas", tool=DS_TOOL, sweep_id=sid, created=log["created"], carrier_asked_hz=a.carrier,
                clock=log.get("clock"), floor_amp=(log.get("floor") or {}).get("amp"), points=rows,
                note=f"160 kHz component at A12 (E+ through 100 nF): {DS_CAPS} x 'cap 512' while the point was on, averaged "
                     "per carrier tick, first DFT bin (ds_fit); vpp = 2 x amp x 3.3 V / 4095")


def ds_token(M):
    return base64.urlsafe_b64encode(zlib.compress(json.dumps(M, separators=(",", ":")).encode(), 9)).decode()


def ds_tx(a):
    """transmitter laptop: on Enter (after START TX NOW on the maXTouch laptop) the sweep runs, timed by this laptop"""
    import threading
    pts, segs, amps, sid = ds_layout(a)
    tx, info = ds_open(a)
    tot = ds_show(a, pts, segs, sid)
    stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    log = dict(tool=DS_TOOL, sweep_id=sid, created=stamp, info=info["line"], clock=info["clock"], points=pts,
               args={k: v for k, v in vars(a).items() if k != "what"})
    path = os.path.join(B.DATADIR, f"mspdsweepx_{a.label}_{stamp}.json")
    try:
        input("Press Enter when the maXTouch laptop shows >>> START TX NOW <<< ")
        t0 = time.time()
        log["t0_local"] = t0
        print(f"sweeping ({tot:.0f} s) ...", flush=True)
        ds_play(tx, a, pts, segs, t0, log, threading.Event())
        A.sleep_until(t0 + tot)
        print("done")
    except KeyboardInterrupt:
        print("stopped (Ctrl+C)")
        log["stopped"] = True
    finally:
        ds_close(tx)
        json.dump(log, open(path, "w"), indent=1)
    print(f"log: {os.path.relpath(path, HERE)}")
    if log.get("meas"):
        M = ds_meas_summary(log, a, sid)
        mp = os.path.join(B.DATADIR, f"dsweepmeas_{sid}_{stamp}.json")
        json.dump(M, open(mp, "w"), indent=1)
        print("the maXTouch laptop needs these A12 measurements for the x axis in Vpp. Paste this ONE line there "
              "(then  python msp_trx_ber.py dsweep-analyse <its mspdsweep folder>):\n\npython msp_trx_ber.py "
              "dsweep-import " + ds_token(M) + "\n")


def ds_import(a):
    if len(a.what) != 1:
        raise SystemExit("dsweep-import: paste the one line dsweep-tx printed")
    try:
        M = json.loads(zlib.decompress(base64.urlsafe_b64decode(a.what[0].strip())))
        assert M.get("kind") == "dsweep_meas"
    except Exception:
        raise SystemExit("dsweep-import: the text is damaged or cut short - copy the whole line again") from None
    path = os.path.join(B.DATADIR, f"dsweepmeas_{M['sweep_id']}_{M['created']}.json")
    if os.path.exists(path):
        raise SystemExit(f"{os.path.relpath(path, HERE)} is already here")
    json.dump(dict(M, imported_from_text=True), open(path, "w"), indent=1)
    print(f"saved {os.path.relpath(path, HERE)}: sweep id {M['sweep_id']}, {len(M['points'])} amplitudes measured at A12; "
          "dsweep-analyse now uses them for the recordings of that sweep id")


def ds_find_meas(meta):
    """the transmitter's A12 measurements for this recording: in its own meta (one laptop), else the dsweepmeas file
    of the same sweep id whose time stamp (the tx laptop's) is nearest the recording's, within 30 min"""
    if meta.get("meas"):
        return meta["meas"], "measured at A12 during the sweep"
    t_rec = datetime.datetime.strptime(meta["created"], "%Y%m%d_%H%M%S")
    best = None
    for f in glob.glob(os.path.join(B.DATADIR, f"dsweepmeas_{meta['sweep_id']}_*.json")):
        M = json.load(open(f))
        dt = abs((datetime.datetime.strptime(M["created"], "%Y%m%d_%H%M%S") - t_rec).total_seconds())
        if dt < 1800 and (best is None or dt < best[0]):
            best = (dt, M, f)
    if best:
        return best[1], f"measured at A12 during the sweep ({os.path.basename(best[2])})"
    return None, "MODEL (no A12 measurement for this sweep id here: paste the dsweep-import line, then dsweep-analyse)"


def ds_rx(a):
    pts, segs, amps, sid = ds_layout(a)
    tot = ds_show(a, pts, segs, sid)
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(1))
    ba = ber_args(a)
    seconds = a.start_window + tot + B.TAIL_S
    input(f"TX laptop at 'dsweep-tx' with sweep id {sid}; finger on the panel, electrode on; keep still "
          f"(~{seconds + a.lead + 2:.0f} s) - press Enter to calibrate and record ")
    chip = R.Chip(ba)
    try:
        changed = chip.setup()
        t, X, t_prompt, _, errors = R.record(chip, ba, seconds)
    finally:
        chip.restore()
    if len(t) < 50 or t_prompt is None:
        raise SystemExit("too few samples recorded - nothing saved")
    tau, c, _ = find_start_tmpl(t, X, t_prompt, amps, a.start_window)
    print(f"sweep start found {tau - t_prompt:.3f} s after the prompt (correlation {c:.2f})"
          + ("   ** weak - was the TX started? **" if c < 0.5 else ""))
    ds_save(a, t, X, ds_meta(a, pts, segs, sid, chip, changed, errors, t, dict(
        split_tx=True, t_prompt=t_prompt, tau=tau, start_corr=c, start_from="correlation", start_window_s=a.start_window)))


def ds_run(a):
    """one laptop: the sweep runs in a thread from the recording's START TX moment"""
    import threading
    pts, segs, amps, sid = ds_layout(a)
    tx, info = ds_open(a)
    tot = ds_show(a, pts, segs, sid)
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(1))
    ba = ber_args(a)
    stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    log = dict(created=stamp, clock=info["clock"])
    stop, th, err = threading.Event(), [], []

    def go():
        t0 = time.time()

        def play():
            try:
                ds_play(tx, a, pts, segs, t0, log, stop)
            except Exception as e:              # noqa: BLE001
                err.append(e)
        th.append(threading.Thread(target=play, daemon=True))
        th[0].start()
        return t0
    chip = None
    try:
        input(f"Finger on the panel, electrode on; keep still (~{tot + B.TAIL_S + a.lead + 2:.0f} s) - press Enter "
              "to calibrate and record ")
        chip = R.Chip(ba)
        changed = chip.setup()
        t, X, t_prompt, t_first, errors = R.record(chip, ba, tot + B.TAIL_S, go)
    finally:
        stop.set()
        if th:
            th[0].join(timeout=10)
        if chip:
            chip.restore()
        ds_close(tx)
    if err:
        print(f"  ** the sweep stopped with an error: {err[0]} **")
    if len(t) < 50 or t_first is None:
        raise SystemExit("too few samples recorded - nothing saved")
    _, c, _ = find_start_tmpl(t, X, t_prompt, amps, t_first - t_prompt + 0.05, t_first - t_prompt - 0.05)
    M = ds_meas_summary(dict(log, created=stamp), a, sid) if log.get("meas") else None
    ds_save(a, t, X, ds_meta(a, pts, segs, sid, chip, changed, errors, t, dict(
        split_tx=False, t_prompt=t_prompt, tau=t_first, start_corr=c, start_from="this laptop's clock", tx=info["line"],
        meas=M, tx_events=log.get("events"))))


def ds_meta(a, pts, segs, sid, chip, changed, errors, t, extra):
    return dict(mode="msp_duty_sweep", tool=DS_TOOL, sweep_id=sid, created=datetime.datetime.now().strftime("%Y%m%d_%H%M%S"),
                label=a.label, condition=a.condition, carrier_asked_hz=a.carrier, n_nominal=MTX.n_of_hz(a.carrier),
                points=pts, segs=segs, hold_s=a.dsweep_hold, gap_s=a.dsweep_gap, reps=a.dsweep_reps, trim_s=a.resp_trim,
                top=a.top, levels=SESSION.get("levels"), hardware_rev=HW_REV, hardware=MTX.HW_NOTE,
                gaps="carrier off the pin (rev 4 'gate 1')", names=chip.names, y0=chip.y0, ny=chip.ny, patch=chip.patch,
                chip_ctrl_orig={k: int(v) for k, v in (changed or {}).items()}, hid_errors=errors, samples=int(len(t)),
                recorded_s=float(t[-1] - t[0]) if len(t) else 0.0,
                tool_sha=hashlib.sha256(open(__file__, "rb").read()).hexdigest()[:12],
                args={k: v for k, v in vars(a).items() if k != "what"}, **extra)


def ds_save(a, t, X, meta):
    d = os.path.join(a.out or B.DATADIR, f"mspdsweep_{a.label}_{meta['created']}")
    R.save(d, t, X, meta)
    print(f"saved {os.path.relpath(d, HERE)}")
    ds_analyse(d)


def ds_analyse(d):
    meta = json.load(open(os.path.join(d, "meta.json")))
    z = np.load(os.path.join(d, "capture.npz"))
    t, X = z["t"], z["X"].astype(float)
    names, tau, trim, pts = meta["names"], meta["tau"], meta["trim_s"], meta["points"]
    lost = meta["start_from"] == "correlation" and meta["start_corr"] < 0.5
    rows = []
    for i, s in enumerate(meta["segs"]):
        m = (t >= tau + s["t0"] + trim) & (t < tau + s["t1"] - trim)
        if m.sum() >= 10:
            rows.append(dict(i=i, point=s["point"], rep=s["rep"], n=int(m.sum()), rms=X[m].std(axis=0), mean=X[m].mean(axis=0)))
    off = [r for r in rows if r["point"] is None]
    on = [r for r in rows if r["point"] is not None]
    if not off or not on:
        raise SystemExit(f"{d}: the recording covers no point and gap of the sweep")
    top = meta.get("top") or 4
    strongest = max(r["point"] for r in on)
    ref = np.mean([r["rms"] for r in on if r["point"] == strongest], axis=0)
    nodes = [int(j) for j in np.argsort(-ref)[:top]]
    head = lambda v: float(np.sqrt(np.mean(np.asarray(v)[nodes] ** 2)))
    F = head(np.sqrt(np.mean([r["rms"] ** 2 for r in off], axis=0)))
    M, src = ds_find_meas(meta)
    mv = {p["point"]: p for p in (M or {}).get("points", [])}
    lv = []
    for i, (k, tk, db) in enumerate(pts):
        rr = [head(r["rms"]) for r in on if r["point"] == i]
        if not rr:
            continue
        Rv = float(np.mean(rr))
        x = mv[i]["vpp"] if i in mv else None
        lv.append(dict(point=i, level=k, ticks=tk, model_db=db, reps=rr, R=Rv, net=float(np.sqrt(max(Rv ** 2 - F ** 2, 0))),
                       vpp=x, a12_db=None))
    top_q = max(lv, key=lambda q: q["model_db"])
    if all(q["vpp"] for q in lv):
        for q in lv:
            q["a12_db"] = float(20 * np.log10(q["vpp"] / top_q["vpp"]))
        xkey, xlab = "vpp", "160 kHz component at E+ [Vpp], measured at A12"
    else:
        for q in lv:
            q["x"] = float(10 ** (q["model_db"] / 20))
        xkey, xlab = "x", "drive re MAX at 50 % duty (MODEL: ladder design x sin(pi duty))"
    good = [q for q in lv if q["R"] >= MIN_OVER_OFF * F and q["net"] > 0]
    gain = float(np.exp(np.mean([np.log(q["net"] / q[xkey]) for q in good]))) if good else None
    slope = None
    if len({q[xkey] for q in good}) >= 2:
        slope = float(np.polyfit(np.log10([q[xkey] for q in good]), np.log10([q["net"] for q in good]), 1)[0])

    print(f"\n{os.path.basename(d)}: MSP duty-cycle sweep, {meta['carrier_asked_hz'] / 1e3:.1f} kHz asked"
          + (f", {meta['condition']}" if meta.get("condition") else "")
          + ("   ** SIMULATED, not a measurement **" if meta.get("simulated") else ""))
    print(f"start: {meta['start_from']}, correlation {meta['start_corr']:.2f}; nodes (strongest at the largest "
          f"amplitude): {', '.join(names[j] for j in nodes)}; carrier off the pin: {F:.2f} counts rms")
    if lost:
        print(f"  ** SWEEP NOT FOUND (correlation {meta['start_corr']:.2f} < 0.5): the windows are placed at a guess, the "
              "numbers below are NOT the response per amplitude - look at result.png **")
    print(f"x axis: {src}")
    n_nom = meta["n_nominal"]
    print(f"\n{'model':>7} {'level':>5} {'duty':>7} {'A12':>9} {'A12':>7} {'screen rms per rep':>20} {'rms':>8} "
          f"{'net':>8} {'over off':>8}")
    print(f"{'[dB]':>7} {'':>5} {'[ticks]':>7} {'[Vpp]':>9} {'[dB]':>7} {'[counts]':>20} {'[counts]':>8} {'[counts]':>8} {'[dB]':>8}")
    for q in lv:
        print(f"{q['model_db']:+7.1f} {LEVEL_NAME[q['level']].split()[0]:>5} {q['ticks']:>3}/{n_nom:<3} "
              + (f"{q['vpp']:9.4f} {q['a12_db']:+7.1f}" if q["vpp"] else f"{'-':>9} {'-':>7}")
              + f" {' / '.join(f'{x:.1f}' for x in q['reps']):>20} {q['R']:8.1f} {q['net']:8.1f} "
              + (f"{20 * np.log10(q['R'] / F):+8.1f}" if F > 0 else f"{'-':>8}"))
    if gain:
        print(f"\nlinear: {gain:.0f} counts per {'Vpp' if xkey == 'vpp' else 'unit of the model'}, over the {len(good)} "
              f"amplitudes at least 6 dB over the floor" + (f"; slope of log(net) against log(x) {slope:.2f} (1.00 = linear)"
                                                          if slope is not None else ""))
    with open(os.path.join(d, "response.csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["model_db", "level", "ticks", "n_nominal", "a12_vpp", "a12_db", "rms_counts", "net_counts",
                    "db_over_off", "rms_per_rep"])
        for q in lv:
            w.writerow([f"{q['model_db']:.2f}", LEVEL_NAME[q["level"]].split()[0], q["ticks"], n_nom,
                        "" if not q["vpp"] else f"{q['vpp']:.5f}", "" if q["a12_db"] is None else f"{q['a12_db']:.2f}",
                        f"{q['R']:.3f}", f"{q['net']:.3f}", f"{20 * np.log10(q['R'] / F):.2f}" if F > 0 else "",
                        " ".join(f"{x:.3f}" for x in q["reps"])])
        w.writerow(["off", "", "", "", "", "", f"{F:.3f}", "", "", " ".join(f"{head(r['rms']):.3f}" for r in off)])
    json.dump(dict(sweep_found=not lost, start_corr=meta["start_corr"], x_axis=src, nodes=[names[j] for j in nodes],
                   off_counts=F, gain=gain, slope=slope, points=lv), open(os.path.join(d, "result.json"), "w"), indent=1)
    ds_plot(d, meta, t, X, lv, nodes, F, gain, xkey, xlab, lost)
    print(f"saved {os.path.relpath(d, HERE)}/ (response.csv, result.json, result.png)")


def ds_plot(d, meta, t, X, lv, nodes, F, gain, xkey, xlab, lost):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    blue, ink, ink2, grid, band, red = "#2a78d6", "#0b0b0b", "#52514e", "#e4e3df", "#f0efec", "#c0392b"
    fig, (ax_t, ax) = plt.subplots(2, 1, figsize=(10, 9.6), gridspec_kw=dict(height_ratios=[1, 1.9]))
    tau, j = meta["tau"], nodes[0]
    ax_t.plot(t - tau, X[:, j], lw=0.5, color=blue)
    for s in meta["segs"]:
        if s["point"] is not None:
            ax_t.axvspan(s["t0"], s["t1"], color=band, zorder=0, lw=0)
    ax_t.set_xlim(t[0] - tau, t[-1] - tau)
    ax_t.set_xlabel("time from the start of the sweep [s] (shaded = carrier on)", color=ink2)
    ax_t.set_ylabel("delta [counts]", color=ink2)
    ax_t.set_title(f"Node {meta['names'][j]}, every scan", fontsize=10, loc="left", color=ink)

    xs_pts = np.array([q[xkey] for q in lv])
    xs = np.geomspace(xs_pts.min() / 1.3, xs_pts.max() * 1.7, 200)
    unit = "Vpp" if xkey == "vpp" else "unit"
    if gain:
        ax.plot(xs, gain * xs, color=ink2, lw=1, label=f"linear, {gain:.0f} counts per {unit}")
        ax.plot(xs, np.sqrt((gain * xs) ** 2 + F ** 2), color=ink2, lw=1, ls=":", label="linear on top of the off level")
    ax.axhline(F, color=ink2, lw=1, ls="--", label=f"carrier off the pin, {F:.0f} counts")
    for q in lv:
        if len(q["reps"]) > 1:
            ax.plot([q[xkey]] * len(q["reps"]), q["reps"], "o", ms=5, mfc="white", mec=blue, mew=1, zorder=3)
    ax.plot(xs_pts, [q["R"] for q in lv], "o", color=blue, ms=7, mec="white", mew=1, zorder=4,
            label=f"measured, {len(lv)} amplitudes (value = rms counts" + (", open = each repetition)" if
                                                                         meta["reps"] > 1 else ")"))
    for i, q in enumerate(lv):
        up = i + 1 < len(lv) and lv[i + 1][xkey] < 1.3 * q[xkey]
        ax.annotate(f"{q['R']:.0f}", (q[xkey], q["R"]), xytext=(-6, 4) if up else (6, -4), textcoords="offset points",
                    ha="right" if up else "left", va="bottom" if up else "top", fontsize=8, color=ink, zorder=2.5,
                    bbox=dict(boxstyle="square,pad=0.1", fc="white", ec="none"))
    ax.set_xscale("log"); ax.set_yscale("log")
    ax.set_xlim(xs[0], xs[-1])
    ax.xaxis.set_major_formatter(plt.FuncFormatter(lambda v, _: f"{v:g}"))
    ax.yaxis.set_major_formatter(plt.FuncFormatter(lambda v, _: f"{v:g}"))
    ax.set_xlabel(xlab, color=red if xkey != "vpp" else ink2)
    ax.set_ylabel("screen response, rms [counts]", color=ink2)
    ax.legend(fontsize=9, frameon=False, loc="upper left")
    for a_ in (ax_t, ax):
        a_.grid(color=grid, lw=0.6, which="major"); a_.set_axisbelow(True)
        a_.tick_params(colors=ink2, labelsize=9)
        for sp in ("top", "right"):
            a_.spines[sp].set_visible(False)
    ax.set_title(f"maXTouch response to the MSP430 carrier, duty-cycle sweep, {meta['carrier_asked_hz'] / 1e3:.0f} kHz"
                 + (f", {meta['condition']}" if meta.get("condition") else "")
                 + (" - SIMULATED" if meta.get("simulated") else "")
                 + (f"\nSWEEP NOT FOUND (correlation {meta['start_corr']:.2f}): amplitudes misplaced" if lost else ""),
                 fontsize=11, loc="left", color=red if lost else ink)
    fig.tight_layout()
    fig.savefig(os.path.join(d, "result.png"), dpi=140)
    plt.close(fig)


def ds_synth(a):
    """no hardware: a panel that follows the amplitude linearly above a noise floor; the 'A12 measurement' is the
    model with the narrow pulses 10 % low (edges) - tests the start search, the import and the analysis"""
    pts, segs, amps, sid = ds_layout(a)
    tot = ds_show(a, pts, segs, sid)
    rng = np.random.default_rng(a.seed)
    rate = 126.0
    t_prompt = 1.7e9 + a.lead
    t = 1.7e9 + np.cumsum(rng.uniform(0.8, 1.2, int((a.lead + a.start_window + tot + B.TAIL_S) * rate)) / rate)
    tau = t_prompt + rng.uniform(1.0, a.start_window - 2.0)
    true = {i: 10 ** (q[2] / 20) * (0.9 if q[1] < DS_MIN_TICKS else 1.0) for i, q in enumerate(pts)}
    amp = np.zeros(len(t))
    for s in segs:
        if s["point"] is not None:
            amp[(t >= tau + s["t0"]) & (t < tau + s["t1"])] = 2600 * true[s["point"]]
    prof = np.exp(-0.5 * ((np.arange(a.ny) - 3.0) / 1.2) ** 2)
    X = np.round(amp[:, None] * prof[None, :] * np.cos(rng.uniform(0, 2 * np.pi, len(t)))[:, None] * np.sqrt(2)
                 + rng.normal(0, 39, (len(t), a.ny))).astype(np.int16)
    chip = types.SimpleNamespace(names=[f"Y{a.y0 + k}" for k in range(a.ny)], y0=a.y0, ny=a.ny, patch=None)
    found, c, _ = find_start_tmpl(t, X, t_prompt, amps, a.start_window)
    print(f"synthetic start {tau - t_prompt:.3f} s after the prompt; found {found - t_prompt:.3f} s "
          f"({1e3 * (found - tau):+.0f} ms), correlation {c:.2f}")
    a.out = a.out or tempfile.mkdtemp(prefix="msp_dsweep_synth_")
    stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    log = dict(created=stamp, meas=[dict(point=i, rep=0, level=q[0], ticks=q[1], model_db=q[2], amp=1300 * true[i],
                                         period=MTX.n_of_hz(a.carrier)) for i, q in enumerate(pts)])
    M = ds_meas_summary(log, a, sid)
    ds_save(a, t, X, ds_meta(a, pts, segs, sid, chip, {}, 0, t, dict(
        split_tx=True, t_prompt=t_prompt, tau=found, start_corr=c, start_from="correlation", simulated=True,
        true_tau=tau, meas=M if a.dsweep_measure else None)))
    print("(import test line: python msp_trx_ber.py dsweep-import " + ds_token(M)[:40] + "...)")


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
    ap.add_argument("cmd", choices=("levels", "import-levels", "send", "plan", "run", "tx", "rx", "analyse", "synth",
                                    "resp-plan", "resp-tx", "resp-rx", "resp-run", "resp-analyse", "resp-synth",
                                    "dsweep-plan", "dsweep-tx", "dsweep-rx", "dsweep-run", "dsweep-analyse", "dsweep-synth",
                                    "dsweep-import"))
    ap.add_argument("what", nargs="*", help="analyse / resp-analyse: run folders (globs ok); import-levels: the line 'levels' printed")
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
    ap.add_argument("--resp-hold", type=float, default=4.0, help="resp-*: seconds at each level (default 4)")
    ap.add_argument("--resp-gap", type=float, default=2.0,
                    help="resp-*: seconds with the carrier off the pin before / after each level (default 2)")
    ap.add_argument("--resp-reps", type=int, default=2,
                    help="resp-*: repetitions of MAX, MID, MIN, 4A (odd ones in reverse order; default 2)")
    ap.add_argument("--resp-trim", type=float, default=0.5,
                    help="resp-*: seconds left out at both ends of every level and gap (default 0.5)")
    ap.add_argument("--dsweep-db", default="0:-40:2.5",
                    help="dsweep-*: target amplitudes start:stop:step [dB re MAX at 50 %% duty] (default 0:-40:2.5)")
    ap.add_argument("--dsweep-hold", type=float, default=3.0, help="dsweep-*: seconds at each amplitude (default 3)")
    ap.add_argument("--dsweep-gap", type=float, default=1.5,
                    help="dsweep-*: seconds with the carrier off the pin between amplitudes (default 1.5)")
    ap.add_argument("--dsweep-reps", type=int, default=2,
                    help="dsweep-*: passes over the amplitudes, the second strongest first (default 2; 1 halves the time)")
    ap.add_argument("--no-dsweep-measure", dest="dsweep_measure", action="store_false",
                    help="dsweep-tx / run: do not measure each amplitude at A12 (the x axis is then the model)")
    ap.add_argument("--top", type=int, default=4, help="resp-*: nodes in the headline rms (strongest at MAX; default 4)")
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
    if a.cmd == "dsweep-import":
        ds_import(a); return
    if a.cmd == "dsweep-analyse":
        dirs = sorted({d for p in a.what for d in glob.glob(p) if os.path.exists(os.path.join(d, "meta.json"))})
        if not dirs:
            raise SystemExit("dsweep-analyse: give mspdsweep_<label>_<time> folders")
        for d in dirs:
            ds_analyse(d)
        return
    if a.cmd.startswith("dsweep-"):
        resolve_ladder(a, need=False)
        dict(**{"dsweep-plan": lambda: ds_show(a, *[ds_layout(a)[i] for i in (0, 1, 3)]),
                "dsweep-tx": lambda: ds_tx(a), "dsweep-rx": lambda: ds_rx(a), "dsweep-run": lambda: ds_run(a),
                "dsweep-synth": lambda: ds_synth(a)})[a.cmd]()
        return
    if a.cmd.startswith("resp-"):
        if a.cmd == "resp-analyse":
            dirs = sorted({d for p in a.what for d in glob.glob(p) if os.path.exists(os.path.join(d, "meta.json"))})
            if not dirs:
                raise SystemExit("resp-analyse: give mspresp_<label>_<time> folders")
            for d in dirs:
                resp_analyse(d)
            return
        resolve_ladder(a, need=False)           # E+ levels for the record and the figure; the template of the search
        dict(**{"resp-plan": lambda: resp_show(a, *resp_schedule(a)[1:]), "resp-tx": lambda: resp_tx(a),
                "resp-rx": lambda: resp_rx(a), "resp-run": lambda: resp_run(a),
                "resp-synth": lambda: resp_synth(a)})[a.cmd]()
        return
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
