#!/usr/bin/env python3
"""
End-to-end test of MspTRX.ino's logic on the PC simulation (msptrx_sim.cpp): the host tools talk to the simulated
board over a pseudo-terminal exactly as to the real serial port, and the simulation's event log (every change of the
carrier period and of the ADG729 byte, with its crystal-tick time) is compared with what the uploaded schedule says.

   python firmware/MspTRX/sim/test_sim.py            (about 2 min, real time; needs g++; touches no hardware)

Checked: banner / clock / carrier choice; OOK, 2-ASK, 4-ASK, FSK schedules of msp_trx_ber (the real i2o_np frames)
step by step - period, switch byte and tick of every step, start and end sequence; a 4096-step upload; a sweep
with 100 different frequencies (the 8-bit step store); far-apart steps and a long start delay (the 1 s hops); the
firmware's own ook / ask2 / ask4 / fsk PRBS commands; cap + the 'levels' measurement; refusals (frequency out of
range, no ADG729); the cw hold.
NOT checked here (needs the real board): every register write, the pin functions, the clock measurement, I2C /
UART / ADC, interrupt timing, the watchdog.
"""
import os
import re
import subprocess
import sys
import tempfile
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
sys.path.insert(0, ROOT)
import msp_trx_ber as M                          # noqa: E402
A, B, MTX = M.A, M.B, M.MTX
SMCLK = 16043210                                 # the simulated RC clock: +0.27 %
BYTE = {0: 0x01, 1: 0x02, 2: 0x04, 3: 0x08}
fails = []


def tx_state(link):
    tx = MTX.MspTX(link)
    try:
        return tx.status()
    finally:
        tx.dev.close()


def check(ok, what):
    print(("  ok   " if ok else "  FAIL ") + what)
    if not ok:
        fails.append(what)


class Sim:
    def __init__(self, tmp, *extra):
        self.link, self.log = os.path.join(tmp, "pty"), os.path.join(tmp, "events.log")
        self.p = subprocess.Popen([os.path.join(tmp, "sim"), "--link", self.link, "--log", self.log, "--smclk", str(SMCLK),
                                   *extra], stdout=subprocess.PIPE, text=True)
        self.p.stdout.readline()
        self.pos = 0

    def events(self):
        """new log lines since the last call -> [(tick, what, value)]"""
        with open(self.log) as f:
            f.seek(self.pos)
            txt = f.read()
            self.pos = f.tell()
        return [(int(a), b, int(c, 0)) for a, b, c in (ln.split() for ln in txt.splitlines())]

    def stop(self):
        self.p.kill()


def expected_steps(sched):
    """[(step_us, reps, words)] -> per step (N or None = unchanged, byte), and its time [us] from the first step"""
    out, t = [], 0
    for step_us, reps, words in sched:
        for _ in range(reps):
            for w in words:
                f = w & 0x0FFFFFFF
                n = MTX.n_of_hz(f * MTX.MCLK / 268435456.0, SMCLK) if f else None
                out.append((t, n, 0x08 if not f else BYTE[(w >> 28) & 3]))
                t += step_us
    return out, t


def verify(ev, sched, name):
    """the on-air state after every step, the step ticks, and the start / end sequence"""
    exp, total_us = expected_steps(sched)
    first_n = next((n for _, n, _ in exp if n), None)
    i0 = max(i for i, e in enumerate(ev) if e[1] == "carrier_start")
    head, body = ev[:i0 + 1], ev[i0 + 1:]
    check(head[-2][1:] == ("adg", 0x08) and head[-1][2] == first_n, f"{name}: start = switch on VREF, then carrier on at N = {first_n}")
    marks = [e for e in body if e[1] == "step"]
    end = [e for e in body if e[1] == "end"]
    t0 = marks[0][0] if marks else 0
    want = [t0 + (t_us * 32768) // 1000000 for t_us, _, _ in exp]
    check([m[0] for m in marks] == want and [m[2] for m in marks] == list(range(len(exp))),
          f"{name}: {len(marks)} of {len(exp)} steps, each on its tick = floor(k x step_us x 32768 / 1e6)")
    check(len(end) == 1 and end[0][0] == t0 + (total_us * 32768) // 1000000 and end[0][2] == len(exp),
          f"{name}: ends {total_us / 1e6:.3f} s after the first step, to the tick")
    state, bad, k = {"n": first_n, "b": 0x08}, 0, 0
    for (t_us, n, b), m in zip(exp, marks):         # the state when step k has been applied
        while body[k] is not m:
            if body[k][1] == "adg":
                state["b"] = body[k][2]
            elif body[k][1] == "carrier_period":
                state["n"] = body[k][2]
            k += 1
        if (n is not None and state["n"] != n) or state["b"] != b:
            bad += 1
    check(bad == 0, f"{name}: carrier period and switch byte after every step as scheduled ({bad} wrong)")
    tail = [e[1:] for e in body[body.index(end[0]) + 1:]] if end else []
    check(tail in ([("adg", 0x08), ("carrier_stop", 0), ("adg", 0x00)], [("carrier_stop", 0), ("adg", 0x00)]) and
          (len(tail) == 3 or exp[-1][2] == 0x08),
          f"{name}: end = switch on VREF, carrier off, all switches open")


def run_sched(tx, sim, sched, name, total_s, delay_ms=500):
    sim.events()
    got = tx.upload_schedule(sched)
    tx.ask(f"sgo {delay_ms}", r"^# sweep armed in")
    ok = tx.wait_done(delay_ms / 1e3 + total_s + 5)
    st = tx.status()
    n = sum(len(w) * r for _, r, w in sched)
    check(ok and st["state"] == "done" and st["events"] == f"{n}/{n}" and st["adg_err"] == "0",
          f"{name}: uploaded {got['words']} words, state {st['state']}, events {st['events']}, adg_err {st['adg_err']}")
    verify(sim.events(), sched, name)


def main():
    tmp = tempfile.mkdtemp(prefix="msptrx_sim_")
    subprocess.check_call(["g++", "-O1", "-o", os.path.join(tmp, "sim"), os.path.join(HERE, "msptrx_sim.cpp")])
    sim = Sim(tmp)
    a = None
    try:
        tx = MTX.MspTX(sim.link)
        print(tx.line)
        ck = tx.clock()
        check(tx.line.startswith("MspTRX msp1") and ck["smclk_hz"] == SMCLK and ck["measured"], f"banner and clock ({ck['smclk_hz']:.0f} Hz)")
        check(tx.carrier(159585)[0] == 101 and tx.carrier(168000)[0] == 95,
              f"carrier choice with this clock: 159585 -> N {tx.carrier(159585)[0]} ({tx.carrier(159585)[1]:.1f} Hz), "
              f"168000 -> N {tx.carrier(168000)[0]} ({tx.carrier(168000)[1]:.1f} Hz)")
        # ---- the BER tool's own schedules: i2o_np frames, 2 rounds, 20 and 60 bit/s
        import argparse
        a = argparse.Namespace(send="i2o_np", rounds=2, seed=1027, bitrates="20,60", schemes=list(M.MODS), ask2_index=2,
                               carrier=A.CARRIER, fsk_zero=M.FSK_ZERO, fsk_db=M.FSK_DB, ladder_db=M.DESIGN_DB + [A.OFF_DB],
                               levels_file=None, lead=4.0)
        A.frame_mode(B.send_list(a))
        M.BOARD.update(smclk=float(SMCLK), measured=True)
        for r in A.plan_all(a):
            sched, plan = M.schedule(r["mod"], r["rate"], r["seq"]["phase"], M.ber_args(a))
            run_sched(tx, sim, sched, f"{r['mod']} {r['bit_rate']:g} bit/s", plan["total_s"])
        # ---- capacity: 4096 steps (2 ms each), 4 different words
        rng = np.random.default_rng(1)
        w = [A.word(k, A.CARRIER) for k in (0, 1, 2, None)]
        run_sched(tx, sim, [(2000, 1, [w[i] for i in rng.integers(0, 4, 4096)])], "4096 steps, 4-ASK words", 8.2)
        # ---- a sweep: 100 different carriers, on / off 20 ms each (more than 16 words -> one byte per step)
        car = np.geomspace(50e3, 500e3, 100)
        run_sched(tx, sim, MTX.STX.to_schedule([s for f in car for s in ((float(f), 20000), (0.0, 20000))]), "sweep, 100 carriers", 4.0)
        # ---- two segments, a repeated one, steps 2.5 s apart (1 s hops), start delay 3 s
        run_sched(tx, sim, [(2500000, 1, [w[0], w[3], w[2]]), (50000, 3, [w[0], w[1]])], "far steps + repeats, sgo 3000", 7.8, delay_ms=3000)
        # ---- refusals
        try:
            tx.upload_schedule([(20000, 1, [MTX.fword(500.0), 0])])
            check(False, "500 Hz refused")
        except RuntimeError as e:
            check("outside 16 MHz / N" in str(e), "a 500 Hz step is refused at upload")
        try:
            tx.upload_schedule([(100, 1, [w[0]])])
            check(False, "100 us step refused")
        except RuntimeError as e:
            check("sseg: refused" in str(e), "a 100 us step is refused (sseg)")
        # ---- the firmware's own PRBS commands
        def prbs(n):
            l, out = 0x1FF, []
            for _ in range(n):
                x = ((l >> 8) ^ (l >> 4)) & 1
                l = ((l << 1) | x) & 0x1FF
                out.append(x)
            return out
        c, z = A.CARRIER, M.FSK_ZERO
        f1, f0 = MTX.fword(c), MTX.fword(z)
        bits = prbs(64)
        pairs = {(1, 1): 0, (1, 0): 1, (0, 0): 2, (0, 1): 3}
        cases = {"ook": (f"ook {c:.3f} 100 prbs 64", [f1 if b else 0x30000000 for b in bits]),
                 "ask2": (f"ask2 {c:.3f} 100 prbs 64", [f1 if b else (2 << 28) | f1 for b in bits]),
                 "ask4": (f"ask4 {c:.3f} 100 prbs 64", [0x30000000 if pairs[p] == 3 else (pairs[p] << 28) | f1
                                                        for p in zip(bits[0::2], bits[1::2])]),
                 "fsk": (f"fsk {c:.3f} {z:.3f} 100 prbs 64", [f1 if b else f0 for b in bits]),
                 "ask2 hex": (f"ask2 {c:.3f} 100 a5c3 16", [f1 if b == "1" else (2 << 28) | f1 for b in f"{0xa5c3:016b}"])}
        for name, (line, words) in cases.items():
            sim.events()
            r = tx.ask(line, r"^# (ook|ask\d|fsk)")
            ok = "armed" in r and tx.wait_done(1.0 + len(words) / 100 + 4)
            check(ok, f"command '{line[:34]}...': {r[:60]}")
            verify(sim.events(), [(10000, 1, words)], f"command {name}")
        # ---- cap + levels
        ph, v, N = tx.cap(256)
        check(N == 0 and len(v) == 256 and abs(v.mean() - 2048) < 5, f"cap with the carrier off: {len(v)} samples, mean {v.mean():.0f}")
        keep, B.DATADIR = B.DATADIR, tmp
        try:
            tx.dev.close()
            M.levels(argparse.Namespace(port=sim.link, wave="square", carrier=A.CARRIER, fsk_zero=M.FSK_ZERO, schemes=list(M.MODS),
                                        current_ma=None, label="simtest", condition="simulation", scope_vpp="1.8,1.2,0.64,0"))
        finally:
            B.DATADIR = keep
        import glob
        import json
        L = json.load(open(glob.glob(os.path.join(tmp, "asklevels_simtest_*.json"))[0]))
        e = L["estimate"]
        check(abs(L["ladder4_db"][1] + 3.5) < 0.3 and abs(L["ladder4_db"][2] + 9.5) < 0.3 and not L["warnings"]
              and M.FW_TAG in L["firmware"] and L["hardware_rev"] == M.HW_REV and L["levels_id"] == M.levels_id(L)
              and M.check_levels(L) is None and e["load"] is None and abs(e["short_circuit_mapp"][0] - 3.3) < 0.01,
              f"levels: ladder {L['ladder4_db']} (simulated ladder, open circuit: 0 / -3.5 / -9.5 dB), {L['hardware_rev']}, "
              f"levels id {L['levels_id']}, bound {e['short_circuit_mapp']} mApp, no load estimate (high-impedance load)")
        L0 = dict(L, hardware_rev=None)
        check("another circuit" in (M.check_levels(L0) or "") and "changed" in (M.check_levels(dict(L, db=[0, -1, -2, -40])) or ""),
              "a levels file without the ladder's hardware_rev, or edited after the measurement, is refused")
        st = tx_state(sim.link)
        check(st["adg"] == "0x00" and st["n"] == "0", f"after 'levels': receive state (adg={st['adg']}, n={st['n']})")
        # ---- cw hold: carrier off by itself when the host is silent
        tx = MTX.MspTX(sim.link)
        tx.ask("fs hold 2", r"^# fs ")
        sim.events()
        tx.tone(A.CARRIER)
        time.sleep(7.0)
        tx.dev.reset_input_buffer()
        st, fs = tx.status(), tx.fs()
        ev = sim.events()
        check(st["n"] == "0" and fs["trips"] == "1" and any(e[1] == "carrier_stop" for e in ev),
              f"cw hold 2 s: carrier switched off without a command (n={st['n']}, trips={fs['trips']})")
        tx.ask("fs hold 60", r"^# fs ")
        st = tx.status()
        check(st["rx_lost"] == "0", f"serial bytes lost by the board in the whole test: {st['rx_lost']}")
        tx.close()
    finally:
        sim.stop()
    # ---- a board without the level switch
    sim = Sim(tmp, "--no-adg")
    try:
        try:
            M.open_board(argparse.Namespace(port=sim.link, wave="square", carrier=A.CARRIER, fsk_zero=M.FSK_ZERO, schemes=["ook"]))
            check(False, "no ADG729 refused")
        except SystemExit as e:
            check("ADG729" in str(e), "a board whose ADG729 does not answer is refused before anything is sent")
    finally:
        sim.stop()
    print(f"\n{'ALL PASSED' if not fails else str(len(fails)) + ' FAILED: ' + '; '.join(fails)}")
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
