#!/usr/bin/env python3
"""
maXTouch carrier sweep with the MSP430 BOARD (MspTRX) as the transmitter (2026-11-28).

This is  maxtouch_stent_rx.py probe --tx  - the same recording, the same analysis, the same run folders
(data_maxtouch/stent_probe_<label>_<time>/) - with the MSP430 board behind it instead of the Teensy + AD9833.
Nothing in maxtouch_stent_rx.py / stent_tx.py is edited: this file swaps the transmitter in for one run.

   python msp_maxtouch_probe.py plan [--range 100e3:500e3] [--step 2.5]
   python msp_maxtouch_probe.py run  --label <name> --current-ma 2.5 [--range 100e3:500e3] [--step 2.5]
                                     [--block 0.5] [--reps 2] [--tx-level 1A] [--phantom]        (the user runs it)
   any other option goes on to maxtouch_stent_rx.py (--patch, --y0, --ny, --lead, ...)

What is different from the Teensy sweeps (and written into the run's meta.json under "tx" / "args"):
  - Carriers are 16 MHz / N: the --range is walked in steps of at least --step %, each carrier put on the board's
    grid with its MEASURED clock (the board is asked first), no frequency twice. The list given to the receiver is
    the frequencies really sent. Above ~400 kHz the grid itself is 2.5-3 % wide.
  - Square wave, 3.3 Vpp behind the level resistor (1A 820 Ohm: 2.5 mApp into 500 Ohm, at most 4.0 mApp into a
    short) - not the 1 mA sine of the earlier sweeps. dB of this sweep and of those are not on one footing.
  - Off blocks: the carrier is taken off the pin (MspTRX 'offmode 1'). Without it this board leaves about -36 dB of
    carrier at the electrode in its off blocks, which would cap the on / off ratio the analysis calls SNR.
  - The 3 s start marker of the Teensy schedule (1012.5 Hz) is sent as SILENCE: at 1 kHz this board's current would
    be far above the patient-current limit (0.1 mA), and with --tx the start time is known without it. The schedule
    keeps its timing; the analysis line about the marker reads about 0 dB.
  - --current-ma (the top level's nominal current, 2.5) is checked against IEC 60601-1 (type BF) at every carrier
    for a person-connected run; --phantom = no person connected.
"""
from __future__ import annotations

import argparse
import sys

import numpy as np

import msp_tx as MTX
import stent_tx as STX

LEVEL_R = {"1A": 820.0, "2A": 1400.0, "3A": 2800.0}


def iec_limit_ma(f_hz):
    """IEC 60601-1 patient auxiliary current, type BF, normal condition: 0.1 mA x f / 1 kHz, 0.1 .. 10 mA"""
    return min(10.0, max(0.1, 0.1 * f_hz / 1e3))


def grid(f0, f1, step_pct, smclk):
    """-> [(N, Hz)] from f0 up to f1: neighbours at least step_pct apart, every one on 16 MHz / N"""
    out, f = [], float(f0)
    while f <= f1 * 1.0005:
        n, fa = MTX.carrier(f, smclk)
        if n and (not out or n < out[-1][0]):
            out.append((n, fa))
        f *= 1 + step_pct / 100
        if out and n:                           # never slower than the grid: the next request is above this carrier
            f = max(f, out[-1][1] * (1 + step_pct / 100) if step_pct > 0 else f)
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("mode", choices=("plan", "run"))
    ap.add_argument("--range", default="100e3:500e3", help="first:last carrier [Hz] (default 100e3:500e3)")
    ap.add_argument("--step", type=float, default=2.5, help="smallest step between carriers [%%] (default 2.5)")
    ap.add_argument("--block", type=float, default=0.5, help="on / off block [s] (default 0.5, as the earlier sweeps)")
    ap.add_argument("--reps", type=int, default=2, help="on / off pairs per carrier (default 2)")
    ap.add_argument("--tx-level", default="1A", choices=tuple(LEVEL_R))
    ap.add_argument("--label", default="msp")
    ap.add_argument("--current-ma", type=float, help="nominal current of the top level [mA] (2.5 = into 500 Ohm); "
                                                     "required for a person-connected run")
    ap.add_argument("--phantom", action="store_true", help="no person connected (agar): no current check")
    ap.add_argument("--port", help="serial port of the board (default: the Teensy relay)")
    a, rest = ap.parse_known_args()
    f0, f1 = (float(x) for x in a.range.split(":"))
    smclk, src = float(MTX.SMCLK_NOM), "nominal 16 MHz - the run uses the board's measured clock"
    if a.mode == "run":
        tx = MTX.MspTX(a.port)                  # exclusive open: refuses while another session holds the port
        try:
            ck = tx.clock()
            smclk, src = ck["smclk_hz"], f"measured {ck['smclk_hz']:.0f} Hz" if ck["measured"] else "NOT measured"
        finally:
            tx.dev.close()
    car = grid(f0, f1, a.step, smclk)
    if not car:
        raise SystemExit("no carrier of 16 MHz / N in this range")
    if len(car) > 127:
        raise SystemExit(f"{len(car)} carriers: the board holds 127 per schedule - larger --step or a smaller --range")
    hz = [f for _, f in car]
    gaps = 100 * (np.array(hz[1:]) / np.array(hz[:-1]) - 1) if len(hz) > 1 else np.array([0.0])
    total = 6.0 + len(hz) * 2 * a.reps * a.block
    r = LEVEL_R[a.tx_level]
    print(f"{len(hz)} carriers {hz[0] / 1e3:.2f}-{hz[-1] / 1e3:.2f} kHz (16 MHz / {car[0][0]}..{car[-1][0]}, clock {src}), "
          f"steps {gaps.min():.1f}-{gaps.max():.1f} %; {a.reps} x ({a.block:g} s on, {a.block:g} s off) each: "
          f"schedule {total:.0f} s")
    print(f"  square wave, level {a.tx_level}: 3.3 Vpp / ({r:g} Ohm + load) = {1e3 * 3.3 / (r + 500):.2f} mApp into 500 Ohm, "
          f"at most {1e3 * 3.3 / r:.2f} mApp into a short; off blocks with the carrier off the pin; no 1 kHz marker")
    lim = min(iec_limit_ma(f) for f in hz)
    print(f"  IEC 60601-1 (type BF) patient-current limit over this range: >= {lim:.2g} mA")
    if a.current_ma is not None:
        bad = [f for f in hz if a.current_ma > iec_limit_ma(f)]
        if bad:
            raise SystemExit(f"{a.current_ma:g} mA is above the limit at {len(bad)} carrier(s) from {min(bad):.0f} Hz "
                             f"(limit {iec_limit_ma(min(bad)):.3g} mA there). Nothing was transmitted.")
        print(f"  {a.current_ma:g} mA is within the limit at every carrier")
    if a.mode == "plan":
        return 0
    if a.current_ma is None and not a.phantom:
        raise SystemExit("person-connected run: give --current-ma (2.5 = the top level into 500 Ohm) so it can be "
                         "checked against the limit at every carrier; --phantom if no person is connected")

    # ---- the transmitter behind maxtouch_stent_rx.py --tx for this run
    def open_board(args):
        tx, info = MTX.open_configured(args)
        if not info["line"].startswith("MspTRX"):
            tx.close()
            raise SystemExit("the board on this port is not MspTRX. Nothing was transmitted.")
        if "NOT ANSWERING" in info["line"]:
            tx.close()
            raise SystemExit("the ADG729 level switch does not answer. Nothing was transmitted.")
        try:
            tx.offmode(1)
        except Exception as e:
            tx.close()
            raise SystemExit(f"this MspTRX firmware has no 'offmode' ({e}): flash the current firmware/MspTRX. "
                             "Nothing was transmitted.")
        info["off_blocks"] = "carrier off the pin (offmode 1)"
        info["marker"] = "silence (no 1012.5 Hz marker on this board)"
        info["carrier_n"] = [n for n, _ in car]
        info["wave"] = f"square, 3.3 Vpp behind {r:g} Ohm ({a.tx_level})"
        info["current_ma_nominal"] = a.current_ma
        return tx, info

    def probe_segments(carriers, block_s, reps, marker_hz=None, marker_s=STX.SF.MARKER_S):
        b, m = int(round(block_s * 1e6)), int(round(marker_s * 1e6))
        segs = [(0.0, m), (0.0, m)]             # the marker slot, silent
        for f in carriers:
            segs += [(float(f), b), (0.0, b)] * reps
        return segs, dict(total_s=sum(s[1] for s in segs) / 1e6)

    STX.open_configured = open_board
    STX.probe_segments = probe_segments
    import maxtouch_stent_rx as R
    sys.argv = ([sys.argv[0], "probe", "--tx", "--carriers", ",".join(f"{f:.2f}" for f in hz), "--block", f"{a.block:g}",
                 "--reps", str(a.reps), "--tx-level", a.tx_level, "--label", a.label]
                + (["--port", a.port] if a.port else []) + rest)
    return R.main()


if __name__ == "__main__":
    sys.exit(main())
