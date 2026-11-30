#!/usr/bin/env python3
"""
Touch listener of MspTRX rev 3 ('td') on the PC simulation - no hardware.

   python firmware/MspTRX/sim/test_td.py        (about 1 min; needs g++ and the Teensy recording td_touch2_20261118_171250)

Checked:
  1 the chip's arithmetic: 40 s of a real touch recording (Teensy A0, 1 MS/s), resampled to the chip's sample ticks,
    is fed to the firmware's listener; every block energy and every event it reports must equal msp_touch_rx.py's
    model of the same samples
  2 receive only: while listening, and during stage 1's 'dry 1' + 'cw 1000', the simulated board never starts a
    carrier on the pin and never closes a level switch (event log)
  3 the BER commands are untouched by a running listener: any of them stops it first; a schedule sent afterwards
    runs to its end; 'td on' is refused while a carrier is on
  4 msp_touch_rx.py refuses to send anything that could transmit
  5 stage 1's line estimate on unevenly spaced samples: the same recording sampled like 'cap' does, finger on / off
NOT checked (needs the board): the sample timing (timer tick -> ADC), the cycle budget of the loop ('late' counter),
the ADC's own noise, and whether the drive signal reaches the receive pin at all.
"""
import json
import os
import subprocess
import sys
import tempfile
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
sys.path.insert(0, ROOT)
import msp_touch_rx as M                         # noqa: E402
import msp_tx as MTX                             # noqa: E402

SMCLK = 16033700
REC = os.path.join(ROOT, "data_touchdrive", "td_touch2_20261118_171250", "rx.npy")
fails = []


def check(ok, what):
    print(("  ok   " if ok else "  FAIL ") + what)
    if not ok:
        fails.append(what)


def start_sim(tmp, *extra):
    link, log = os.path.join(tmp, "pty"), os.path.join(tmp, "events.log")
    p = subprocess.Popen([os.path.join(tmp, "sim"), "--link", link, "--log", log, "--smclk", str(SMCLK), *extra],
                         stdout=subprocess.DEVNULL)
    for _ in range(100):
        if os.path.exists(link):
            break
        time.sleep(0.05)
    time.sleep(0.3)
    return p, link, log


def log_lines(log):
    return [ln.split() for ln in open(log).read().splitlines()]


def main():
    tmp = tempfile.mkdtemp(prefix="msptd_test_")
    subprocess.check_call(["g++", "-O1", "-o", os.path.join(tmp, "sim"), os.path.join(HERE, "msptrx_sim.cpp")])
    raw = np.load(REC, mmap_mode="r")
    secs = 40.0
    x, p = M.resample(raw, SMCLK, seconds=secs + 1)
    x = x[:int(secs * SMCLK / p)]
    f = os.path.join(tmp, "samples.bin")
    x.tofile(f)

    print("1 arithmetic and events against the model (40 s of td_touch2)")
    sim, link, log = start_sim(tmp, "--td-samples", f)
    try:
        r = subprocess.run([sys.executable, os.path.join(ROOT, "msp_touch_rx.py"), "listen", "--port", link, "--label", "sim",
                            "--seconds", "12", "--outdir", tmp], capture_output=True, text=True)
        d = sorted(g for g in os.listdir(tmp) if g.startswith("msptd_sim_"))
        check(r.returncode == 0 and len(d) == 1, "listen ran" + ("" if r.returncode == 0 else ": " + r.stdout[-400:] + r.stderr[-400:]))
        res = json.load(open(os.path.join(tmp, d[0], "result.json")))
        E = np.load(os.path.join(tmp, d[0], "blocks.npz"))["e"]
        Em = M.block_energy(x)
        n = len(Em)
        check(res["lost_lines"] == 0 and len(E) >= n, f"no block line lost ({len(E)} blocks received, {n} from the file)")
        check(np.array_equal(E[:n], Em.astype(np.uint64)), f"all {n} block energies equal the model's")
        ev_m = [(k, nme) for k, nme in M.detect(E)[0]]
        ev_c = [(e["block"], e["event"]) for e in res["events"]]
        check(ev_c == ev_m and len(ev_c) > 0, f"the chip's {len(ev_c)} events equal the model's ({[nme for _, nme in ev_c][:8]} ...)")
        check(sum(nme == "hold" for _, nme in ev_c) >= 1, "at least one long press in the 40 s")
        check(res["status"].get("p") == str(p) and res["status"].get("late") == "0", f"sample period {p} ticks as the model's")
        L = log_lines(log)
        check(not any(w[1] == "carrier_start" for w in L), "no carrier on the pin while listening")
        check(all(w[2] in ("0x00", "0x08") for w in L if w[1] == "adg"), "level switch only open (0x00) or on VREF (0x08)")
        check(any(w[1] == "td_start" for w in L) and any(w[1] == "td_stop" for w in L), "listener started and stopped")
    finally:
        sim.kill()

    print("2-4 receive only, BER commands, refusals")
    sim, link, log = start_sim(tmp, "--td-touch", "3:6")
    try:
        r = subprocess.run([sys.executable, os.path.join(ROOT, "msp_touch_rx.py"), "raw", "--port", link, "--label", "simraw",
                            "--seconds", "3", "--outdir", tmp], capture_output=True, text=True)
        check(r.returncode == 0, "stage 1 'raw' ran against the simulation" + ("" if r.returncode == 0 else ": " + r.stderr[-300:]))
        L = log_lines(log)
        check(any(w[1] == "carrier_start_dry" for w in L) and not any(w[1] == "carrier_start" for w in L),
              "'raw': the timer ran in dry mode only, never on the pin")
        check(all(w[2] in ("0x00", "0x08") for w in L if w[1] == "adg"), "'raw': level switch only open or on VREF")
        r = subprocess.run([sys.executable, os.path.join(ROOT, "msp_touch_rx.py"), "bias", "--port", link], capture_output=True, text=True)
        check(r.returncode == 0 and "bias present" in r.stdout, "'bias' reads the receive pin")
        rx = M.RxOnly(link)
        for bad in ("cw 160000", "sgo 100", "ook 160000 40 prbs 64", "amp 0", "adg 01", "idle load", "cw 1000"):
            try:
                rx.send(bad)
                check(False, f"refused {bad!r}")
            except RuntimeError:
                check(True, f"refused {bad!r}")
        rx.dev.close()
        tx = MTX.MspTX(link)
        s = tx.ask("td on", r"^# td")
        check("on=1" in s, "listener on")
        time.sleep(4.5)                                        # the simulated finger: 3-6 s after 'td on'
        tx.dev.reset_input_buffer()
        time.sleep(0.2)
        got = tx.dev.read(4096).decode(errors="replace")
        check(got.count("\ne") >= 5 and all(ln[-1] in "012" for ln in got.split("\n") if ln.startswith("e") and len(ln) == 12),
              "one line per block while listening")
        tx.dev.reset_input_buffer()
        s = tx.ask("sclr", r"^# sched cleared")                # a BER command: the listener stops first
        time.sleep(0.1)
        st = tx.ask("td", r"^# td on=")
        check("on=0" in st, "a BER command (sclr) stopped the listener")
        ev = [w for w in log_lines(log)]
        r1 = tx.ask("ook 160000 200 prbs 64", r"^# ook")       # the firmware's own OOK test: must run as before
        check("armed" in r1, "OOK schedule armed after listening")
        check(tx.wait_done(6.0), "the schedule ran to its end")
        stt = tx.status()
        check(stt["events"] == "64/64" and stt["state"] == "done", f"all 64 steps done ({stt['events']})")
        tx.ask("dry 1", r"^# dry 1")
        tx.ask("cw 1000", r"^# cw")
        s = tx.ask("td on", r"^# td")
        check("refused" in s, "'td on' refused while a carrier timer runs")
        tx.ask("off", r"^# off"); tx.ask("dry 0", r"^# dry 0")
        s = tx.ask("td on", r"^# td")
        tx.send("ka")
        time.sleep(0.3)
        tx.dev.reset_input_buffer()
        s2 = tx.ask("td", r"^# td on=")
        check("on=1" in s2, "'ka' and 'td' leave the listener running")
        tx.ask("off", r"^# off")
        check("on=0" in tx.ask("td", r"^# td on="), "'off' stops the listener")
        tx.dev.close()
    finally:
        sim.kill()

    print("5 stage 1's line estimate on 'cap'-like samples of the recording")
    rng = np.random.default_rng(1)
    fr = np.arange(55e3, 85.01e3, 500.0)

    def cap_like(t0):                                          # 512 samples, 8 us + 0..31 x 0.3125 us apart
        dt = 8e-6 + ((np.arange(512) * 5) & 31) * 0.3125e-6
        t = np.cumsum(dt) - dt[0]
        v = np.interp(t0 + t, np.arange(int(t0 * 1e6), int(t0 * 1e6) + 8000) / 1e6,
                      np.asarray(raw[int(t0 * 1e6):int(t0 * 1e6) + 8000], float))
        ticks = np.round(t * SMCLK)
        return np.mod(ticks, 16034), np.round(v)

    import touch_detector as TD
    from pathlib import Path
    R = TD.replay_run(Path(REC).parent)
    tch = [(e["t"]) for e in R["events"] if e["event"] == "TOUCH"]
    rel = [(e["t"]) for e in R["events"] if e["event"] == "RELEASE"]
    on = [(s, min([r_ for r_ in rel if r_ > s], default=s + 5)) for s in tch]
    amp = {}
    for name, spans in (("finger on", [(s + 0.5, e - 0.5) for s, e in on if e - s > 2]),
                        ("finger off", [(e + 1.0, e + 4.0) for s, e in on][:-1])):
        pk = []
        for s, e in spans:
            for t0 in rng.uniform(s, e, 12):
                ph, v = cap_like(t0)
                A = M.line_amp(M.cap_times(ph, 16034, SMCLK), v, fr)
                pk.append(A.max(0))
        S = np.median(pk, 0)
        k = int(np.argmin(np.abs(fr - 70500)))
        off = ((fr >= 57e3) & (fr <= 65e3)) | ((fr >= 76e3) & (fr <= 84e3))
        amp[name] = (S[k], np.median(S[off]))
        print(f"     {name}: line at 70.5 kHz {S[k]:.1f} counts, neighbouring bands {np.median(S[off]):.1f}")
    check(amp["finger on"][0] > 2 * amp["finger off"][0], "the 70.5 kHz line at least doubles with the finger on")
    check(amp["finger on"][0] > 1.5 * amp["finger on"][1], "with the finger on the line stands out of its neighbours")

    print("\n" + ("ALL PASSED" if not fails else f"{len(fails)} FAILED: " + "; ".join(fails)))
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
