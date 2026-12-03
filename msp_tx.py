#!/usr/bin/env python3
"""
Host driver for the MSP430 transmitter board of "ASK Transceiver Wiring" (rev. MSP430 + Teensy serial relay,
2026-11-26): MSP-EXP430FR5994 running firmware/MspTRX/MspTRX.ino, reached through the Teensy 4.0 relay
(firmware/TeensyRelay) or through the LaunchPad's own USB serial port. 2026-11-27.

   python msp_tx.py id                      is MspTRX there? (first line of its '?' help) + the relay, if any
   python msp_tx.py clk                     the board's clock, measured against its crystal, and the carrier grid
   python msp_tx.py grid 159585             the carriers this board can make near a frequency
   python msp_tx.py tone 160000 [--level 0] continuous carrier until Ctrl+C (level index 0-3 = max / mid / min / zero)
   python msp_tx.py selftest [160000]       A12 (the receive pin, = E+ through 100 nF) with the carrier off / on / off
   python msp_tx.py off
   python msp_tx.py status
   options: --port <serial port>  (default: the Teensy relay, else the LaunchPad's "Application UART")

MspTRX speaks the schedule protocol of TeensyTRX ask2, so MspTX is stent_tx.StentTX with another way to find the
port, another banner, and the two things this board does differently:
  - the carrier is 16 MHz / N. A requested frequency becomes the nearest N; the 16 MHz is an RC clock that the
    firmware measures against the 32.768 kHz crystal, so clock() / carrier() give the frequency really sent.
  - there is no A0 stream. cap() returns samples of the receive pin together with the carrier phase each was taken
    at (equivalent-time sampling); carrier_fit() turns them into the carrier's amplitude.
Schedule words stay the AD9833-style words of stent_tx.fword (f x 2^28 / 25 MHz): the firmware converts them. So
every schedule builder of stent_trx_ber / ask_trx_ber works unchanged.
"""
from __future__ import annotations

import argparse
import re
import signal
import sys
import time

import numpy as np

import stent_tx as STX

fword, MCLK, MAXW, MAXSEG, GO_DELAY_MS = STX.fword, STX.MCLK, STX.MAXW, STX.MAXSEG, STX.GO_DELAY_MS
StentTX = STX.StentTX                           # (modules that only look the name up)
TEENSY_VID = 0x16C0                             # the relay
TI_VIDS = (0x2047, 0x0451)                      # LaunchPad eZ-FET
BAUD = 115200
SMCLK_NOM = 16_000_000
N_MIN, N_MAX = 8, 16383                         # MspTRX.ino
V_DRIVE = 3.3                                   # P1.3 square wave [Vpp]
# Transmit network since 2026-11-30 ("ASK Transceiver Wiring", rev. voltage ladder): P1.3 -> Ra -> N1 -> 330 -> N2 ->
# 330 -> N3 -> 330 -> VREF; 1A = N1, 2A = N2 through 56 Ohm, 3A = N3 through 220 Ohm, 4A = VREF. The level is a
# VOLTAGE set ahead of the switch, so it exists with nothing connected. (Until 2026-11-28 the levels were three series
# resistors 820 / 1.4 k / 2.8 k, which only differ into a low-impedance load; levels files of that circuit carry no
# hardware_rev and are not accepted any more.)
HW_REV = "ladder-20261130"
HW_NOTE = ("MSP-EXP430FR5994 + ADG729, voltage ladder ahead of the switch: P1.3 -> Ra 1 k -> 3 x 330 Ohm -> VREF, "
           "56 Ohm in 2A, 220 Ohm in 3A, DA -> 10 uF -> E+ (wiring page rev. voltage ladder, 2026-11-30)")
R_A = 1000.0
R_LADDER = (330.0, 330.0, 330.0)                # N1 -> N2 -> N3 -> VREF [Ohm]
R_EQ = (0.0, 56.0, 220.0)                       # in the 1A / 2A / 3A lines: the same output impedance at every level
BANNER = r"^MspTRX"


def n_of_hz(hz, smclk=SMCLK_NOM):
    """carrier period [clock ticks] the firmware picks for a frequency - its own integer formula (n_of_word)"""
    f = fword(hz)
    if not f:
        return 0
    den = f * 25_000_000
    n = ((int(round(smclk)) << 28) + (den >> 1)) // den
    return int(n) if N_MIN <= n <= N_MAX else 0


def carrier(hz, smclk=SMCLK_NOM):
    """-> (N, frequency really sent [Hz]) for a requested frequency; (0, 0.0) = out of range"""
    n = n_of_hz(hz, smclk)
    return (n, smclk / n) if n else (0, 0.0)


def ladder_source(v_drive=V_DRIVE):
    """design values of the three non-zero levels (index 0 = max): [(open-circuit level [Vpp], output impedance [Ohm])]
    = the divider's Thevenin source seen from DA. 3.3 Vpp: 1.642 / 1.094 / 0.547 Vpp behind 498 / 497 / 495 Ohm."""
    tot = R_A + sum(R_LADDER)
    out = []
    for k in range(3):
        dn = sum(R_LADDER[k:])                  # from this node down to VREF
        out.append((v_drive * dn / tot, dn * (tot - dn) / tot + R_EQ[k]))
    return out


def candidates():
    from serial.tools import list_ports
    relay, lp = [], []
    for p in list_ports.comports():
        if p.vid == TEENSY_VID:
            relay.append(p.device)
        elif p.vid in TI_VIDS and "application" in f"{p.description} {p.interface}".lower():
            lp.append(p.device)
    return relay + lp


class MspTX(STX.StentTX):
    def __init__(self, port=None, timeout=1.0):
        import serial
        ports = [port] if port else candidates()
        if not ports:
            raise RuntimeError("no serial port for the MSP430 board: neither a Teensy (the relay) nor the LaunchPad's "
                               "'Application UART' is on USB (or give --port)")
        self.timeout = timeout
        self.smclk, self.clk_measured, self.line = float(SMCLK_NOM), False, None
        why = []
        for p in ports:
            try:                                # exclusive, as StentTX: never talk into a running session's port
                self.dev = serial.Serial(p, BAUD, timeout=0.05, write_timeout=2.0, exclusive=True)
            except serial.SerialException as e:
                if "lock" in str(e).lower():
                    why.append(f"{p}: in use by another program (a running session?)")
                    continue
                raise
            self.port = p
            try:
                time.sleep(0.05)
                self.dev.reset_input_buffer()
                self.line = self.ask("?", BANNER, timeout=1.5)
                time.sleep(0.25)
                self.dev.reset_input_buffer()   # rest of the help text
                return
            except TimeoutError:
                relay = self.relay()
                why.append(f"{p}: no MspTRX answer" + (f" (the relay answers: {relay} - check the two serial wires, "
                                                       "GND and the LaunchPad's power)" if relay else ""))
                self.dev.close()
        raise SystemExit("MspTRX not found:\n  " + "\n  ".join(why) + "\n(an old TeensyTRX firmware on the Teensy "
                         "does not relay: flash firmware/TeensyRelay)")

    def relay(self):
        """the Teensy relay's own answer, None if this port is not a relay"""
        try:
            return self.ask("~id", r"^# relay", timeout=0.5)
        except TimeoutError:
            return None

    def info(self):
        s = self.ask("?", BANNER)
        time.sleep(0.25)
        self.dev.reset_input_buffer()
        self.line = s
        return {"line": s}

    def configure(self, wave=None):
        if wave and wave != "square":
            raise SystemExit("this board's carrier is the timer's square wave - no --wave sine")
        info = self.info()
        info["clock"] = self.clock()
        try:                                    # every tool starts from the default: 'off' steps = switch on VREF only
            info["offmode"] = self.offmode(0)
        except Exception:                       # firmware from before 2026-11-28 evening: no such command
            info["offmode"] = None
        try:                                    # and from the 50 % square wave (rev 4 'duty'; older firmware: always 50 %)
            info["duty"] = self.duty(0)
        except Exception:
            info["duty"] = None
        return info

    def offmode(self, on):
        """1 = a schedule's 'off' (word 0) steps also take the carrier off the pin - a true off, for sweeps;
        0 = default (OOK / ASK frames: only the switch goes to VREF, about -36 dB stays at E+). -> the mode set"""
        s = self.ask(f"offmode {int(bool(on))}", r"^# offmode", timeout=1.0)
        got = int(s.split()[-1])
        if got != int(bool(on)):
            raise RuntimeError(f"MspTRX did not take offmode {int(bool(on))}: {s}")
        return got

    def duty(self, ticks):
        """rev 4: high time of the carrier [SMCLK ticks], 0 = 50 %. -> dict(t, n, high) as the board reports it"""
        s = self.ask(f"duty {int(ticks)}", r"^# duty", timeout=1.0)
        if "refused" in s or "t=" not in s:
            raise RuntimeError(f"MspTRX did not take duty {int(ticks)}: {s}")
        d = {k: int(v) for k, v in re.findall(r"(\w+)=(\d+)", s)}
        if d["t"] != int(ticks):
            raise RuntimeError(f"MspTRX did not take duty {int(ticks)}: {s}")
        return d

    def gate(self, off):
        """rev 4, during cw: 1 = carrier off the pin (timer runs on), 0 = back"""
        s = self.ask(f"gate {int(bool(off))}", r"^# gate", timeout=1.0)
        if s.split()[-1] != str(int(bool(off))):
            raise RuntimeError(f"MspTRX did not take gate {int(bool(off))}: {s}")

    def clock(self):
        """the RC clock against the crystal (the firmware measures it again unless something is being sent)"""
        s = self.ask("clk", r"^# clk smclk=", timeout=3.0)
        d = {k: int(v) for k, v in re.findall(r"(\w+)=(\d+)", s)}
        self.smclk, self.clk_measured = float(d["smclk"]), bool(d.get("measured")) and bool(d.get("crystal"))
        return dict(smclk_hz=self.smclk, measured=self.clk_measured, crystal=bool(d.get("crystal")), line=s)

    def carrier(self, hz):
        return carrier(hz, self.smclk)

    def upload_schedule(self, sched):
        got = super().upload_schedule(sched)
        if got.get("bad"):                      # the firmware would refuse sgo; say why here
            raise RuntimeError("the board cannot run this schedule: " +
                               ("a frequency is outside 16 MHz / N (about 1 kHz .. 2 MHz)" if got["bad"] & 1 else
                                "too many different words for its memory (16 with up to 4096 steps, 128 with up to 2048)"))
        return got

    def a0(self, *_, **__):
        raise RuntimeError("the MSP430 board has no A0 stream - use cap() / carrier_fit()")

    def level(self, k):
        return self.ask(f"amp {int(k)}", r"^# amp")

    def cap(self, n=512):
        """-> (phase [ticks], sample [12-bit counts], N = carrier period in ticks or 0 with the carrier off)"""
        self.dev.reset_input_buffer()
        self.send(f"cap {int(n)}")
        end, buf, head, rows, done = time.time() + 5.0, b"", None, [], False
        while time.time() < end and not done:
            buf += self.dev.read(4096)
            while b"\n" in buf:
                ln, buf = buf.split(b"\n", 1)
                s = ln.decode(errors="replace").strip()
                if s.startswith("# busy"):
                    raise RuntimeError(f"MspTRX: {s}")
                if s.startswith("# cap n="):
                    head = dict(re.findall(r"(\w+)=(\w+)", s))
                elif s.startswith("c "):
                    rows.append(s[2:])
                elif s.startswith("# cap done"):
                    done = True
        if not done or head is None:
            raise TimeoutError("no complete answer to cap - not MspTRX, or the link dropped bytes")
        hexs = "".join(rows)
        if len(hexs) != 7 * int(head["n"]):
            raise RuntimeError(f"cap: {len(hexs) // 7} of {head['n']} samples arrived (bytes lost on the serial link)")
        ph = np.array([int(hexs[i:i + 4], 16) for i in range(0, len(hexs), 7)], float)
        v = np.array([int(hexs[i + 4:i + 7], 16) for i in range(0, len(hexs), 7)], float)
        ok = ph < 0xFFFF
        return ph[ok], v[ok], int(head["period"])


def carrier_fit(ph, v, N):
    """amplitude of the carrier's fundamental in a cap() record [counts], least squares over the samples' phases;
    also the swing (5th..95th percentile) and how much of the period the samples cover. Carrier off (N = 0): 0."""
    out = dict(n=len(v), mean=float(np.mean(v)) if len(v) else 0.0, swing=float(np.ptp(np.percentile(v, [5, 95]))) if len(v) else 0.0,
               amp=0.0, coverage=0.0, period=N)
    if N and len(v) >= 16:
        a = 2 * np.pi * ph / N
        A = np.c_[np.cos(a), np.sin(a), np.ones(len(a))]
        c, *_ = np.linalg.lstsq(A, v, rcond=None)
        out["amp"] = float(np.hypot(c[0], c[1]))
        out["coverage"] = float(len(np.unique((ph * 16 // N).astype(int))) / 16)     # sixteenths of the period sampled
        out["resid"] = float(np.std(v - A @ c))
    return out


def add_hw_args(ap):
    ap.add_argument("--port", help="serial port (default: the Teensy relay, else the LaunchPad's Application UART)")
    ap.add_argument("--wave", default="square", choices=("square",), help=argparse.SUPPRESS)


def open_configured(a):
    tx = MspTX(getattr(a, "port", None))
    return tx, tx.configure(getattr(a, "wave", None))


def selftest(tx, hz):
    """A12 with the carrier off, on (max level), off. Ladder circuit: the max level is about 1.64 Vpp behind 0.5 kOhm,
    with or without the electrodes in the medium (inside the pin's 0-3.3 V range)."""
    n, f = tx.carrier(hz)
    if not n:
        raise SystemExit(f"{hz:g} Hz is outside 16 MHz / N")
    rows = []
    for name, on in (("off", False), ("ON", True), ("off again", False)):
        if on:
            tx.level(0)
            print("  " + tx.tone(hz))
        else:
            print("  " + tx.off())
        fit = carrier_fit(*tx.cap(512))
        rows.append(fit)
        vpp = fit["swing"] * 3.3 / 4095
        print(f"  {name:9s} mean {fit['mean']:6.0f}  swing {fit['swing']:6.0f} counts ({vpp:4.2f} Vpp)  "
              f"carrier amplitude {fit['amp']:7.1f} counts" + (f"  (period sampled {100 * fit['coverage']:.0f} %)" if on else ""))
    tx.off()
    on, off = rows[1], max(rows[0]["swing"], rows[2]["swing"])
    if on["amp"] > 20 and on["swing"] > 4 * max(off, 4):
        print(f"carrier present at {f:.1f} Hz (16 MHz / {n})")
    else:
        print(f"no clear carrier at A12 - check P1.3 -> Ra -> ladder top -> ADG729 1A, DA -> 10 uF -> E+, and the 100 nF to P3.0")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=("id", "clk", "grid", "tone", "off", "status", "selftest"))
    ap.add_argument("hz", nargs="?", type=float, help="tone / selftest / grid: frequency [Hz]")
    ap.add_argument("--level", type=int, default=0, choices=(0, 1, 2, 3), help="tone: level index (0 = max)")
    add_hw_args(ap)
    a = ap.parse_args()
    if a.cmd == "grid" and a.port is None and not candidates():      # no board: the nominal 16 MHz
        smclk, src = float(SMCLK_NOM), "nominal 16 MHz (no board connected - the real clock is a few % off)"
    else:
        signal.signal(signal.SIGTERM, lambda *_: sys.exit(1))
        tx = MspTX(a.port)
        smclk = None
    try:
        if a.cmd == "grid":
            if smclk is None:
                ck = tx.clock()
                smclk, src = ck["smclk_hz"], f"measured {ck['smclk_hz']:.0f} Hz" if ck["measured"] else "NOT measured"
                tx.dev.close()
            hz = a.hz or 160000.0
            n0 = n_of_hz(hz, smclk)
            print(f"clock: {src}.  Carriers near {hz:g} Hz:")
            for n in range(n0 + 3, n0 - 4, -1):
                if N_MIN <= n <= N_MAX:
                    print(f"  N = {n:5d}  {smclk / n:11.1f} Hz" + ("   <- chosen for this request" if n == n0 else ""))
            return
        print(tx.line)
        if a.cmd == "id":
            r = tx.relay()
            print(r or "(no relay on this port: the LaunchPad's own serial port, or another adapter)")
            tx.dev.close(); return
        if a.cmd == "status":
            print(tx.status()["line"]); tx.dev.close(); return
        if a.cmd == "clk":
            ck = tx.clock()
            print(ck["line"])
            print(f"clock {ck['smclk_hz']:.0f} Hz = 16 MHz {1e2 * (ck['smclk_hz'] / SMCLK_NOM - 1):+.2f} %"
                  + ("" if ck["measured"] else "   ** NOT measured (no crystal?) - carrier and baud rate are nominal **"))
            for hz in (158400, 160000, 161600, 168400):
                n, f = tx.carrier(hz)
                print(f"  asked {hz:6d} Hz -> N = {n}: {f:9.1f} Hz")
            tx.dev.close(); return
        tx.clock()
        if a.cmd == "tone":
            n, f = tx.carrier(a.hz)
            tx.level(a.level)
            print(tx.tone(a.hz))
            print(f"carrier on, 16 MHz / {n} = {f:.1f} Hz - Ctrl+C turns it off", flush=True)
            while True:
                time.sleep(5.0)
                tx.send("ka")                   # the firmware switches a cw off after 60 s without a byte
        if a.cmd == "off":
            print(tx.off()); return
        if a.cmd == "selftest":
            selftest(tx, a.hz or 160000.0); return
    except KeyboardInterrupt:
        print("stopped (Ctrl+C)")
    finally:
        if a.cmd in ("tone", "off", "selftest"):
            try:
                tx.level(0)                     # the firmware keeps the cw level: back to max for the next tool
            finally:
                tx.close()


if __name__ == "__main__":
    main()
