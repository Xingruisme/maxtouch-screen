#!/usr/bin/env python3
"""
OOK / 2-ASK / 4-ASK / FSK BER and PER from the MSP430 BOARD to the maXTouch tablet (2026-11-27).
Board: "ASK Transceiver Wiring", rev. MSP430 + Teensy serial relay (2026-11-26) - MSP-EXP430FR5994 with
firmware/MspTRX, carrier = timer pin P1.3, levels = ADG729 with R1 820 Ohm / R2 1.4 k / R3 2.8 k / VREF, Teensy 4.0 with
firmware/TeensyRelay as the serial relay.

THE SAME FRAMES AND THE SAME TEST AS BEFORE: this is ask_trx_ber.py (and through it stent_trx_ber.py) with another
transmitter behind it. Frames (--send, default i2o_np = the i2o frame without preamble: 48 info bits, rate-1/2 K=4
code, 96 symbols; i2o = with its 32-symbol sync; cc4 = the 256-symbol i2i frame), frame order and info bits
(trx_psk_link_v2.build_seq, --seed), chunks, schedule words, recording (stent_trx_ber.one_run), run folders, decoders
(frozen, unchanged) and the PER / BER tables are those of ask_trx_ber.py; nothing in the older tools is edited.
Frames without preamble (i2o_np, the default) are decoded by the frozen blind decoder trx-nopre-2
(decode_trx_nopre2.py, since 2026-11-29; ask_trx_ber.py checks its hash and writes decoder + hash into the run's
meta.json, result_nopre2.json and the session summary). --baseline-nopre1 adds the earlier blind decoder
(trx-nopre-1) as extra rows: on this board it loses every OOK frame, because 'off' (switch on VREF, carrier still
running) leaves about -27 dB of the on level on the panel and trx-nopre-1 expects 'off' near -40 dB.

  OOK    state 1 = max level, state 0 = no carrier at E+ (switch on VREF)
  2-ASK  state 1 = max level, state 0 = level index --ask2-index (default 2 = min, R3)
  4-ASK  2 states per symbol: max | mid | min | zero, Gray-mapped (1,1) (1,0) (0,0) (0,1)
  FSK    state 1 = --carrier, state 0 = --fsk-zero, both at the max level (new here; stent_trx_ber's FSK schedule)
OOK / 2-ASK / FSK baud = bit rate, 4-ASK baud = bit rate / 2.

What is different on this board
  - Carrier = 16 MHz / N. --carrier 159585 (the frequency of every earlier test) becomes the nearest N: 160.0 kHz
    with a perfect clock (N = 100); --fsk-zero 168000 becomes 168.4 kHz (N = 95). The board measures its clock
    and the run's meta.json holds the frequency really sent (plan: carrier_hz, carrier_n, smclk_hz).
  - Levels: three series resistors, not a ladder, so the ratios depend on the electrode impedance Ze
    (500 Ohm: 0 / -3.2 / -8.0 dB; 2 kOhm: 0 / -1.6 / -4.6 dB; open circuit: all three the same). 'levels' measures
    them at the receive pin (A12 = E+) with the electrodes where they will be in the run, and estimates Ze and the
    current of each level (wiring-page formulas). Levels files of the Teensy ladder are not accepted here.
  - FSK on the panel is two LEVELS: the panel answers the two tones differently (2026-11 sweeps: 168 kHz is
    7-20 dB below 159.6 kHz). Frames with a sync (i2o, cc4) go to the frozen tablet decoder, which takes its
    threshold from the sync. Frames without (i2o_np) go to the blind level decoder with two levels, state 1 =
    the stronger one; trx-nopre-2 reads both levels off the recording, --fsk-db only shapes the template the frame
    start is found with (and is the baseline decoder's starting value, +-6 dB). If the panel answers --fsk-zero
    more strongly than --carrier, swap the two frequencies.

   python msp_trx_ber.py levels --current-ma 2.5          the 4 switch levels at A12, same set-up as the run
   python msp_trx_ber.py send   --current-ma 2.5 [--schemes ook,ask2,ask4,fsk] [--bitrates 40] [--bits 512]
                                                          transmit only (PRBS9, the firmware's own commands)
   python msp_trx_ber.py plan   [--bitrates 20,30,40,50,60] [--rounds 50] [--schemes ook,ask2,ask4,fsk]
   python msp_trx_ber.py run    --label body_msp --condition through_body --current-ma 2.5     (the user runs it)
   python msp_trx_ber.py rx / tx  ...                     the two-laptop set-up of ask_trx_ber.py, same rules
   python msp_trx_ber.py analyse data_maxtouch/stent_trx_<label>_*  [--baseline-nopre1]
   python msp_trx_ber.py synth                            simulated panel (no hardware)
--current-ma: the current of the max level, for the record and the IEC 60601-1 check (design: 2.5 mApp into 500 Ohm;
'levels' prints the estimate for the real electrodes).
Output: run folders data_maxtouch/stent_trx_<label>_{ook,ask2,ask4,fsk}_<baud>baud_c<k>_<time>/, session summary
data_maxtouch/askber_<label>_<time>/ - as ask_trx_ber.py.
"""
from __future__ import annotations

import argparse
import datetime
import glob
import json
import os
import sys
import tempfile
import time
import types

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import ask_trx_ber as A                         # noqa: E402  (the test itself; patched below in this process only)
import msp_tx as MTX                            # noqa: E402

B, MF, NP, I2O, T, R, TV2 = A.B, A.MF, A.NP, A.I2O, A.T, A.R, A.TV2
FW_TAG = "msp1"
FSK_ZERO = 168000.0
FSK_DB = -12.0
DESIGN_DB = [0.0, -3.2, -8.0]                   # 3.3 Vpp through 820 Ohm / 1.4 k / 2.8 k into 500 Ohm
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
                carrier_asked_hz=a.carrier, carrier_n=n1, carrier_hz=f1)
    if mod == "fsk":
        n0, f0 = MTX.carrier(a.fsk_zero, BOARD["smclk"])
        plan.update(zero_asked_hz=a.fsk_zero, zero_n=n0, zero_hz=f0)
    return sched, plan


def ber_args(a):
    return types.SimpleNamespace(**dict(vars(a), mods=",".join(a.schemes), rates=a.bitrates))


def need_current(a):
    if a.current_ma is None:
        raise SystemExit("--current-ma is required (IEC 60601-1 check; the current of the max level, e.g. 2.5 - "
                         "'levels' prints an estimate for the real electrodes)")
    sys.path.append(os.path.join(HERE, "..", "screen-bloodflow-core-main"))
    import phone_body_sweep as PS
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
    _ANALYSE(dirs, out, dict(extra or {}, tool="msp_trx_ber.py", board="msp430fr5994 + MspTRX " + FW_TAG),
             title or f"OOK / 2-ASK / 4-ASK / FSK, MSP430 board -> maXTouch tablet - {os.path.basename(out)}")
    hint_fsk(dirs)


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


patch()


# ================================================================ levels (the four switch bytes at A12 = E+)
def levels(a):
    need_current(a)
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
    print(f"\ncarrier 16 MHz / {n} = {f:.1f} Hz at A12 (E+ through 100 nF); carrier off: swing {off['swing']:.0f} counts")
    for k in range(4):
        print(f"  index {k} (byte 0x{1 << k:02x}, {('R1 820 Ohm', 'R2 1.4 k', 'R3 2.8 k', 'VREF')[k]:10s}): "
              f"fundamental {fits[k]['amp']:7.1f} counts {db[k]:+6.1f} dB   swing {vpp[k]:5.3f} Vpp")
    lad = [0.0, float(round(db[1], 1)), float(round(db[2], 1)), A.OFF_DB]
    warn = []
    if max(x["swing"] for x in fits) > 3900:
        warn.append("the receive pin swings rail to rail: the electrodes are not in the medium (open circuit every "
                    "level is the full 3.3 Vpp) - put them where they will be in the run")
    if min(x["coverage"] for x in fits[:3]) < 0.75:
        warn.append("the samples cover too little of the carrier period - run 'levels' again")
    if not db[0] >= max(db[1:]) + 1:
        warn.append("index 0 is not the strongest - check R1-R3 / the ADG729 1A-4A order (1A = R1 820 Ohm)")
    if not -7 <= db[1] <= -1.5:
        warn.append(f"index 1 (2A, R2) at {db[1]:+.1f} dB, wanted -1.5..-7 dB")
    if not (db[2] <= db[1] - 2.5 and db[2] >= -20):
        warn.append(f"index 2 (3A, R3) at {db[2]:+.1f} dB, wanted >= 2.5 dB below index 1 and above -20 dB")
    if not db[3] <= -25:
        warn.append(f"index 3 (4A, VREF = 'zero') at {db[3]:+.1f} dB, wanted below -25 dB (4A must sit on the VREF node)")
    for w in warn:
        print("  ** " + w)
    est = None
    if 0.02 < vpp[0] < 3.2:                     # wiring page: Ze from the max level, current = (3.3 Vpp - V) / R
        ze = MTX.R_LEVEL[0] * vpp[0] / (MTX.V_DRIVE - vpp[0])
        ima = [1e3 * (MTX.V_DRIVE - v) / r for v, r in zip(vpp, MTX.R_LEVEL)]
        est = dict(ze_ohm=ze, current_mapp=ima)
        print(f"  estimate (resistive load, P1.3 swinging the full 3.3 Vpp, R1-R3 as on the wiring page): "
              f"Ze = {ze:.0f} Ohm, current max / mid / min = " + " / ".join(f"{i:.2f}" for i in ima) + " mApp")
    stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    path = os.path.join(B.DATADIR, f"asklevels_{a.label}_{stamp}.json")
    json.dump(dict(kind="ask_levels", created=stamp, carrier_hz=f, carrier_asked_hz=a.carrier, carrier_n=n,
                   current_ma=a.current_ma, condition=a.condition, firmware=info["line"],
                   point="A12 = E+ through 100 nF (MspTRX cap: fundamental of the equivalent-time record)",
                   counts=[float(x) for x in amp], off_counts=float(off["swing"]), db=[float(x) for x in db],
                   swing_vpp=[float(x) for x in vpp], estimate=est, clock=info["clock"],
                   ladder4_db=lad, amp_index4=[(-1 if k is None else k) for k in A.AMP4], warnings=warn),
              open(path, "w"), indent=1)
    print(f"\n4-ASK ladder {lad}  saved {os.path.relpath(path, HERE)}" + ("  (NOT usable - see **)" if warn else ""))
    if not warn:
        print("two-laptop set-up: on the maXTouch laptop add to the rx command:   --ladder-db "
              + ",".join(f"{x:g}" for x in lad))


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


def show_plan(a, runs):
    A.show_plan(a, runs)
    n, f = MTX.carrier(a.carrier, BOARD["smclk"])
    src = "measured clock" if BOARD["measured"] else "nominal 16 MHz - the board's real clock is a few % off"
    print(f"MSP430 board: carrier {a.carrier:g} Hz -> 16 MHz / {n} = {f:.1f} Hz ({src})"
          + (f"; FSK state 0: {a.fsk_zero:g} Hz -> / {MTX.n_of_hz(a.fsk_zero, BOARD['smclk'])} = "
             f"{MTX.carrier(a.fsk_zero, BOARD['smclk'])[1]:.1f} Hz, expected {a.fsk_db:g} dB on the panel"
             if "fsk" in a.schemes else ""))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=("levels", "send", "plan", "run", "tx", "rx", "analyse", "synth"))
    ap.add_argument("what", nargs="*", help="analyse: run folders (globs ok)")
    ap.add_argument("--label", default="msp")
    ap.add_argument("--bitrates", default="20,30,40,50,60", help="bit rates [bit/s]; 4-ASK baud = rate / 2")
    ap.add_argument("--schemes", default="ook,ask2,ask4,fsk", help="on-air schemes to send, of " + ",".join(MODS))
    ap.add_argument("--ask2-index", type=int, choices=(1, 2), default=2, help="2-ASK low level: 1 = mid (R2), 2 = min (R3, default)")
    ap.add_argument("--bits", type=int, default=512, help="send: PRBS9 bits per scheme and bit rate")
    ap.add_argument("--carrier", type=float, default=A.CARRIER,
                    help="carrier / FSK state-1 tone [Hz]; the board sends the nearest 16 MHz / N (default 159585 -> 160.0 kHz)")
    ap.add_argument("--fsk-zero", type=float, default=FSK_ZERO, help="FSK state-0 tone [Hz] (default 168000 -> 168.4 kHz)")
    ap.add_argument("--fsk-db", type=float, default=FSK_DB,
                    help="FSK: expected panel level of the state-0 tone against the state-1 tone [dB] (blind decoder start)")
    ap.add_argument("--levels", help="asklevels_*.json from 'levels' (default: the newest one of this board)")
    ap.add_argument("--ladder-db", help="override: 4 levels [dB], max first, e.g. 0,-3.2,-8,-40")
    ap.add_argument("--send", default=I2O.KEY_NP, help="frame type: i2o_np (default, no preamble, 96 symbols), i2o, cc4")
    ap.add_argument("--ignore-sync", action="store_true", help="analyse: decode frames with a sync as if it had not been sent")
    ap.add_argument("--baseline-nopre1", action="store_true",
                    help="run / rx / analyse / synth: also decode with the earlier blind decoder trx-nopre-1 (baseline "
                         "rows; the results come from the frozen trx-nopre-2 either way)")
    ap.add_argument("--rounds", type=int, default=50, help="frames per (scheme, bit rate) (default 50)")
    ap.add_argument("--seed", type=int, default=1027)
    ap.add_argument("--current-ma", type=float, help="current of the max level (required for levels / send / run / tx)")
    ap.add_argument("--condition", help="run condition for the record, e.g. through_body")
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
    A.BASELINE = a.baseline_nopre1
    a.schemes = [m.strip() for m in a.schemes.split(",") if m.strip()]
    if not a.schemes or any(m not in MODS for m in a.schemes):
        raise SystemExit(f"--schemes: choose from {','.join(MODS)}")
    a.schemes = [m for m in MODS if m in a.schemes]
    if not MTX.n_of_hz(a.carrier) or ("fsk" in a.schemes and not MTX.n_of_hz(a.fsk_zero)):
        raise SystemExit("carrier outside what the board can make (16 MHz / N, about 1 kHz .. 2 MHz)")
    if a.cmd == "levels":
        levels(a); return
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
    try:                                        # OOK and FSK need no measured ladder
        A.resolve_ladder(a, need=(a.cmd in ("run", "rx") and bool(set(a.schemes) & {"ask2", "ask4"})))
    except SystemExit as e:
        raise SystemExit(str(e).replace("ask_trx_ber.py", "msp_trx_ber.py").replace("--current-ma 1", "--current-ma 2.5")
                         .replace("the ADG729 circuit", "the MSP430 board").replace("Teensy laptop", "transmitter laptop")
                         .replace("needs the Teensy", "needs the board")) from None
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
