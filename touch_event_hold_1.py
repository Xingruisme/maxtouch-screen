#!/usr/bin/env python3
"""
Touch events under HELD levels: does injecting current change a touchscreen's touch / no-touch reports at all? (2026-11-30)




python touch_event_hold_1.py tx --levels 1A,4A        --section 30  --current-ma 2.5 --label direct   # 1 min: injection, then nothing
python touch_event_hold_1.py record --levels 1A,4A --section 30 --label direct

python touch_event_hold_1.py run --levels 1A,2A,3A,4A  --section 30  --current-ma 2.5 --label direct   # 2 min: four levels
python touch_event_hold_1.py run --levels 1A           --section 300 --current-ma 2.5 --label direct   # the two long
python touch_event_hold_1.py run --levels 4A           --section 300 --current-ma 2.5 --label direct   #   separate ones
python touch_event_hold_1.py compare 'data_touchevents/hold_direct_*'





The plainest test before any pattern or frame: hold the ADG729 on one level for a while, then on another, and record
the screen's ordinary touch reports throughout - 1A = the max level (current injected), 4A = the switch on VREF
(nothing injected). The carrier keeps running on P1.3 in every section, only the switch moves, so the sections differ
in the injected current only. One command = one recording; the board switches the levels by itself, and 'compare'
cuts the recording into its sections and compares the levels.

The screen (--device):
  maxtouch (default)  the maXTouch EVK on USB - NOT adb. Its T100 touch messages are read over the HID control
      interface (T44 message count, T5 messages), the path of touch_drive_rx.T5Reader; every message is stamped with
      the host clock when the poll that found it started (2 ms poll), so no phone clock is needed. Touching = the
      T100 DETECT bit of the touch report IDs (the screen-status ID is skipped). The chip's T100 TCHAUX sent no aux
      bytes on 2026-11-18, so for the recording it is set to AMPL + AREA + PEAK (amplitude, area, peak delta) and
      put back at the end - the same temporary change maxtouch_hid.py --mode peaks / maxtouch_map.py make; nothing
      else on the chip is written. --no-aux: strictly read-only (touch state and position only). Aux byte order
      assumed VECT, AMPL, AREA, PEAK (mXT protocol / Linux atmel_mxt_ts). Close maxtouch_map.py and every other tool
      reading the EVK first: two readers split the message queue between them. Carrier default 159585 Hz (-> 160.0
      kHz, the msp_trx_ber / ask_trx_ber default for the tablet).
  phone   an Android phone over adb (getevent -lt, root-free), carrier default 121500 Hz (the OnePlus Pad's best).

  ONE LAPTOP (the board and the screen here), all automatic:
      python touch_event_hold_1.py run --levels 1A,4A --section 30 --current-ma 2.5 --label direct
            1 min: 30 s injection, then 30 s nothing
      python touch_event_hold_1.py run --levels 1A,2A,3A,4A --section 30 --current-ma 2.5 --label direct
            2 min: the four amplitudes, 30 s each
      python touch_event_hold_1.py run --levels 1A --section 300 --current-ma 2.5 --label direct      two long separate
      python touch_event_hold_1.py run --levels 4A --section 300 --current-ma 2.5 --label direct      recordings
      [--repeat 2]  the whole sequence twice (1A,4A,1A,4A): an effect of the current follows the level, drift does not
      [--dry]       rehearsal: the firmware's dry mode (P1.3 released, every switch open) - nothing is injected
    'run' starts the recording, counts down --delay s, runs the levels, switches the carrier off, stops the
    recording 1 s later.

  TWO LAPTOPS (the board on one, the screen on the other): the SAME --levels / --section / --repeat / --carrier
      screen laptop FIRST: python touch_event_hold_1.py record --levels 1A,4A --section 30 --label direct
      board laptop:        python touch_event_hold_1.py tx     --levels 1A,4A --section 30 --current-ma 2.5 --label direct
    'record' runs for the whole sequence + --lead s (default 30 s): start 'tx' within the lead. The board's log
    (data_touchevents/hold_tx_*.json) places the sections in the recording by the laptops' wall clocks (NTP-synced
    machines agree to well under the 1 s guard): copy it into the screen laptop's data_touchevents/ before 'compare'.

  the comparison (any laptop; any number of recordings, globs ok)
      python touch_event_hold_1.py compare 'data_touchevents/hold_direct_*'          [--block 3] [--guard 1] [--tx LOG]
      python touch_event_hold_1.py synth                                             made-up recordings, checks this script

Levels: 1A = amp 0 (ladder N1, max), 2A = amp 1, 3A = amp 2, 4A = amp 3 (VREF, the "zero" of every ASK test: about
-36 dB stays at E+ from the switch's off isolation). Time in a recording outside the board's sequence is 'off' (no
carrier at all). --current-ma (the IEC 60601-1 check of the max level) is asked for every run. Keep the finger exactly
the same way throughout - resting on the screen, or held at a fixed height above it - and write it down with --note.

What 'compare' does
  the window   maxtouch: the messages carry host time, the window starts at the first poll. phone: getevent prints
      nothing while nothing touches, so each recording starts with the phone's clocks (monotonic from
      /proc/timer_list, boot time, wall time); the one that brackets the events places them in the recording window.
      A recording without a single event is a valid result: no touch for the whole window.
  sections     from the board's switch times (run: kept in meta.json; tx: the hold_tx log, matched by time); --guard s
      on both sides of every switch are left out (switching transients, clock offsets).
  quantities (10 ms grid)  touching = % of the time a pointer is down; 2+ pointers = % with two or more; touch starts
      / lifts = pointers going down / up per min; reports = touch reports (maxtouch: T100 messages) per s while
      touching; major / pressure / size = mean of the first pointer (maxtouch: area / amplitude / peak delta; phone:
      touch major / pressure / -); jitter = path length of the first pointer per s of touching.
  per level    the quantities in blocks of --block s (default 3 s) inside the sections, all recordings pooled; each
      level against 4A (the "nothing" reference; else the first level): mean, difference, Mann-Whitney p over blocks.
  CAUTION  1A first and 4A second is also "early" against "late": finger creep or the phone's own adaptation look
      the same as an effect. Neighbouring blocks are not independent, so p is optimistic. Before trusting a
      difference, see it follow the level with --repeat 2 or the reverse order (--levels 4A,1A).
  figure   compare.png: the pointers over time for every recording with the sections coloured by level, and the
      block values of every quantity by level.

Output: data_touchevents/hold_<label>_<levels>_<time>/ (t5.txt = '<host time> <T5 message hex>' per line, or
            getevent.txt; meta.json);
        data_touchevents/hold_tx_<label>_<levels>_<time>.json (board log, tx only);
        data_touchevents/hold_compare_<time>/ (compare.png, compare_result.json).
"""
from __future__ import annotations

import argparse
import datetime
import glob
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
import types

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import touch_event_ber as TE                    # noqa: E402  (getevent reader, output folder; no hardware there)

LEVELS = {"1A": 0, "2A": 1, "3A": 2, "4A": 3}   # ADG729 input -> MspTRX 'amp' index
ORDER = ("1A", "2A", "3A", "4A", "off")
REFERENCE = "4A"
CARRIER = dict(maxtouch=159585.0,               # msp_trx_ber / ask_trx_ber default for the tablet (-> 160.0 kHz)
               phone=121500.0)                  # as touch_event_probe.py (where the OnePlus Pad answers most)
T100_TCHAUX = 0x03                              # offset of TCHAUX in T100 (as maxtouch_hid)
AUX_BITS = 0x02 | 0x04 | 0x10                   # AMPL | AREA | PEAK
POLL_S = 0.002                                  # maxtouch: sleep between empty T44 polls (as T5Reader)
DT = 0.01                                       # grid [s]
KEEPALIVE_S = 5.0                               # the firmware drops a cw after 60 s without a byte
POST_S = 1.0                                    # run: recording kept on after the carrier is off
ANCHOR_CMD = ("grep -m1 'now at' /proc/timer_list 2>/dev/null; echo uptime $(cat /proc/uptime); "
              "echo realtime $(date +%s.%N); exec getevent -lt")
CLOCKS = ("monotonic", "boottime", "realtime")  # tried in this order
UPS = ("UP", "POINTER_UP")
DOWNS = ("DOWN", "POINTER_DOWN")
TOUCH_KEYS = ("touching", "downs", "lifts", "multi")
METRICS = (("touching", "touching", "% of time"), ("downs", "touch starts", "per min"), ("lifts", "lifts", "per min"),
           ("multi", "2+ pointers", "% of time"), ("reports", "reports while touching", "per s"),
           ("major", "touch major", "raw units"), ("pressure", "pressure", "raw units"), ("size", "size", "raw units"),
           ("jitter", "position jitter", "px per s"))
NAMES = dict(maxtouch=dict(reports=("T100 messages while touching", "per s"), major=("area (T100 AREA)", "nodes"),
                           pressure=("amplitude (T100 AMPL)", "raw units"), size=("peak delta (T100 PEAK)", "raw units"),
                           jitter=("position jitter", "T100 units per s")),
             phone=dict(),
             mixed=dict(major=("touch major / area", "raw units"), pressure=("pressure / amplitude", "raw units"),
                        size=("size / peak delta", "raw units"), jitter=("position jitter", "per s")))
COLORS = {"1A": "#257de0", "4A": "#f47230", "2A": "#00b894", "3A": "#6a4ce2", "off": "#898781"}   # categorical slots 1, 2, 3, 7
INK, INK2, GRID, SURF = "#191919", "#666666", "#e7e7e7", "#ffffff"


def lv_key(s):
    return ORDER.index(s) if s in ORDER else 99


def sequence(a):
    return list(a.levels) * a.repeat


def tag(a):
    return "-".join(a.levels) + (f"x{a.repeat}" if a.repeat > 1 else "")


# ================================================================ the board: run the levels
def open_board(a):
    import msp_trx_ber as M                     # the BER tool's own current check and board check
    ns = types.SimpleNamespace(carrier=a.carrier, schemes=["ook"], mods="ook", fsk_zero=M.FSK_ZERO, current_ma=a.current_ma,
                               port=a.port, wave="square", ask2_index=2, ladder_db=None)
    M.need_current(ns)
    if not M.MTX.n_of_hz(a.carrier):
        raise SystemExit("carrier outside what the board can make (16 MHz / N)")
    dev, info = M.open_board(ns)
    if a.dry:
        s = dev.ask("dry 1", r"^# dry", timeout=1.0)
        if not s.strip().endswith("1"):
            board_off(dev, False)
            raise SystemExit(f"the board did not take dry mode: {s}")
        print("DRY RUN: the firmware's dry mode - P1.3 released, every switch open, nothing is injected")
    return dev, info


def switch_to(dev, lv, a, first):
    """-> (host time of the switch, the firmware's line). First level: 'amp' then 'cw' (the carrier comes on at that
    level); later ones: 'amp' alone - the firmware moves the switch of the running cw."""
    k = LEVELS[lv]
    t0 = time.time()
    if first:
        dev.level(k)
        line = dev.tone(int(round(a.carrier)))
        m = re.search(r"level=(\d+)", line)
    else:
        line = dev.level(k)
        m = re.search(r"# amp (\d+)", line)
    t1 = time.time()
    if not m or int(m[1]) != k:
        raise RuntimeError(f"the board did not take level {lv} (amp {k}): {line}")
    return 0.5 * (t0 + t1), line


def run_sequence(dev, a, sched, show):
    """the levels of the sequence, --section s each, timed from the first switch; sched collects
    [level, host t start, host t end] as it goes (kept if interrupted). -> the cw line"""
    seq, cw, last_ka = sequence(a), None, time.time()
    t_seq = None
    for i, lv in enumerate(seq):
        t, line = switch_to(dev, lv, a, first=(i == 0))
        if i == 0:
            cw, t_seq = line, t
        else:
            sched[-1][2] = t
        sched.append([lv, t, None])
        end = t_seq + (i + 1) * a.section
        while time.time() < end:
            if time.time() - last_ka >= KEEPALIVE_S:
                dev.send("ka")
                last_ka = time.time()
            show(i, lv, time.time() - t_seq)
            time.sleep(min(0.1, max(end - time.time(), 0.0)))
    dev.off()
    sched[-1][2] = time.time()
    return cw


def board_off(dev, dry):
    try:
        if dry:
            dev.ask("dry 0", r"^# dry", timeout=1.0)
        dev.level(0)                            # the firmware keeps the cw level: back to max for the next tool
    finally:
        dev.close()                             # 'off', then the port


def countdown(sec, what):
    end = time.time() + sec
    while (left := end - time.time()) > 0:
        print(f"\r  {what} in {left:4.1f} s - finger in place now, keep it exactly so  ", end="", flush=True)
        time.sleep(min(0.1, left))
    print("\r" + " " * 78 + "\r", end="", flush=True)


def seq_line(a, i, lv, e):
    total = len(sequence(a)) * a.section
    return f"section {i + 1}/{len(sequence(a))}  {lv:2s}  {e:6.1f} / {total:g} s"


# ================================================================ the maXTouch EVK: T100 messages over USB HID
def aux_pos(tchaux):
    """byte index (in a T5 message, report ID = byte 0) of each T100 aux field enabled in TCHAUX. Order VECT, AMPL,
    AREA, [HW], PEAK; with HW (bit 3) or AREAHW (bit 5) on, PEAK's place is not known here and it is left out"""
    pos, i = {}, 6
    if tchaux & 0x01:
        i += 1
    if tchaux & 0x02:
        pos["ampl"], i = i, i + 1
    if tchaux & 0x04:
        pos["area"], i = i, i + 1
    if tchaux & 0x10 and not tchaux & 0x28:
        pos["peak"] = i
    return pos


class MaxTouchRecorder:
    """T100 touch messages of the maXTouch EVK, USB HID control interface: T44 (message count) polled, T5 read for
    each message (touch_drive_rx.T5Reader's path). Each message -> '<host time> <hex>' in t5.txt, the host time of the
    START of the poll that found it. Counts touches as they come (DETECT edges of the touch report IDs)."""

    def __init__(self, a, d):
        import maxtouch_hid as MH
        self.path = os.path.join(d, "t5.txt")
        try:
            self.m = MH.MaxTouchHid()
        except Exception as e:
            raise SystemExit(f"maXTouch EVK not found on USB ({e}). Is it plugged in, and is no other tool reading it "
                             "(maxtouch_map.py, maxtouch_hid.py, touch_detector.py)?")
        self.tchaux_before = self.tchaux = None
        try:
            self.m.load_info()
            self.t44, self.t5 = self.m.object_address(44, 0), self.m.object_address(5, 0)
            self.t5n, self.t100 = self.m.object_size(5, 0), self.m.object_address(100, 0)
            if None in (self.t44, self.t5, self.t5n, self.t100):
                raise SystemExit("maXTouch: T44 / T5 / T100 not in the object table")
            ids = sorted(r for r, ty in self.m._report_id_to_type.items() if ty == 100)
            self.touch_ids = ids[2:]                    # T100's first two IDs: screen status, reserved
            self.ctrl = self.m.read_register(self.t100, 1)[0]
            if not self.ctrl & 0x02:
                print(f"  ! T100 CTRL = 0x{self.ctrl:02x}: RPTEN is off - the chip sends no touch messages at all")
            self.tchaux_before = self.tchaux = self.m.read_register(self.t100 + T100_TCHAUX, 1)[0]
            if a.aux and (self.tchaux & AUX_BITS) != AUX_BITS:
                self.m.write_register(self.t100 + T100_TCHAUX, bytes([self.tchaux | AUX_BITS]))
                self.tchaux = self.m.read_register(self.t100 + T100_TCHAUX, 1)[0]
            while self.m.read_register(self.t44, 1)[0]:  # old messages: not this recording's
                self.m.read_register(self.t5, self.t5n)
        except BaseException:
            self._restore()
            self.m.close()
            raise
        idf = self.m.id_info
        self.chip = dict(family=idf.family, variant=idf.variant, version=idf.version, build=idf.build,
                         matrix=[idf.matrix_x, idf.matrix_y], t100_ctrl=self.ctrl, touch_report_ids=self.touch_ids,
                         tchaux_before=self.tchaux_before, tchaux_used=self.tchaux, aux_positions=aux_pos(self.tchaux))
        aux = ", ".join(aux_pos(self.tchaux)) or "none"
        print(f"maXTouch: family 0x{idf.family:02x} variant 0x{idf.variant:02x}, touch report IDs "
              f"{self.touch_ids[0]}-{self.touch_ids[-1]}, aux bytes: {aux}"
              + (f" (TCHAUX 0x{self.tchaux_before:02x} -> 0x{self.tchaux:02x} for this recording)"
                 if self.tchaux != self.tchaux_before else ""))
        self.f = open(self.path, "w")
        self.t_start, self.t_first_line, self.err, self.polls = time.time(), None, None, 0
        self.downs = self.lifts = 0
        self.active = {}
        self.halt, self.done = threading.Event(), None
        self.th = threading.Thread(target=self._loop, daemon=True)
        self.th.start()

    def _loop(self):
        try:
            while not self.halt.is_set():
                tp = time.time()
                n = self.m.read_register(self.t44, 1)[0]
                if self.t_first_line is None:
                    self.t_first_line = tp
                self.polls += 1
                for _ in range(min(n, 32)):
                    msg = self.m.read_register(self.t5, self.t5n)
                    if msg and msg[0] not in (0x00, 0xFF):
                        self.f.write(f"{tp:.6f} {msg.hex()}\n")
                        self._count(msg)
                if not n:
                    time.sleep(POLL_S)
        except Exception as e:
            self.err = str(e)

    def _count(self, b):
        if b[0] not in self.touch_ids or len(b) < 2:
            return
        det, was = bool(b[1] & 0x80), self.active.get(b[0], False)
        if det and not was:
            self.downs += 1
        elif was and not det:
            self.lifts += 1
        elif not det and b[1] & 0x0F == 9:      # DOWNUP: on and off within one scan
            self.downs += 1
            self.lifts += 1
        self.active[b[0]] = det

    def wait_first_line(self, timeout=5.0):
        end = time.time() + timeout
        while self.t_first_line is None and self.err is None and time.time() < end:
            time.sleep(0.005)
        if self.t_first_line is None:
            why = self.err or "no answer"
            self.stop()
            raise SystemExit(f"maXTouch: the first T44 poll failed ({why})")

    def poll(self):
        s = f"touch starts {self.downs:4d}  lifts {self.lifts:4d}"
        return s + (f"  ** maXTouch read failed: {self.err} **" if self.err else "")

    def _restore(self):
        """TCHAUX back to what it was; -> True / False / None (nothing to restore)"""
        if self.tchaux is None or self.tchaux == self.tchaux_before:
            return None
        try:
            self.m.write_register(self.t100 + T100_TCHAUX, bytes([self.tchaux_before]))
            ok = self.m.read_register(self.t100 + T100_TCHAUX, 1)[0] == self.tchaux_before
        except Exception:
            ok = False
        if not ok:
            print(f"  ! could not put T100 TCHAUX back to 0x{self.tchaux_before:02x} (is 0x{self.tchaux:02x}): unplug "
                  "and replug the EVK (the change is not saved on the chip, a reset undoes it)")
        else:
            self.tchaux = self.tchaux_before
        return ok

    def stop(self):
        if self.done is not None:
            return self.done
        self.halt.set()
        self.th.join(3)
        t_end = time.time()
        self.f.close()
        restored = self._restore()
        try:
            self.m.close()
        except Exception:
            pass
        t0 = self.t_first_line or self.t_start
        self.done = dict(device="maxtouch", host_t_start=self.t_start, host_t_first_line=self.t_first_line,
                         host_t_end=t_end, seconds_recorded=t_end - t0, touch_starts_live=self.downs,
                         lifts_live=self.lifts, maxtouch=dict(self.chip, tchaux_restored=restored, polls=self.polls,
                                                              reader_error=self.err))
        if self.err:
            print(f"\n  ! the maXTouch reader stopped early: {self.err} - the recording ends there")
        return self.done


def parse_t5(text, chip):
    """t5.txt -> the event table of touch_event_ber.parse_getevent (one row per T100 message; DOWN / POINTER_DOWN /
    UP / POINTER_UP on DETECT edges, MOVE otherwise); pressure = AMPL, major = AREA, size = PEAK (NaN when not sent).
    None if no touch message. The messages of one poll share its time: they get 1 us steps, in order."""
    ids, pos = set(chip["touch_report_ids"]), chip.get("aux_positions") or {}
    rows, active, tid, last, seq = [], {}, 0, None, 0
    for ln in text.splitlines():
        p = ln.split()
        if len(p) != 2:
            continue
        try:
            tp, b = float(p[0]), bytes.fromhex(p[1])
        except ValueError:
            continue
        if len(b) < 6 or b[0] not in ids:
            continue
        seq = seq + 1 if tp == last else 0
        last = tp
        t = tp + seq * 1e-6
        det, evt = bool(b[1] & 0x80), b[1] & 0x0F
        x, y = float(b[2] | b[3] << 8), float(b[4] | b[5] << 8)
        ampl, area, peak = (float(b[pos[k]]) if k in pos and pos[k] < len(b) else np.nan for k in ("ampl", "area", "peak"))

        def row(act, n, i):
            rows.append((t, act, i if act != "MOVE" else -1, n, i, x, y, ampl, peak, area))
        if det and b[0] not in active:
            tid += 1
            active[b[0]] = tid
            row("DOWN" if len(active) == 1 else "POINTER_DOWN", len(active), tid)
        elif det:
            row("MOVE", len(active), active[b[0]])
        elif b[0] in active:
            i = active.pop(b[0])
            row("UP" if not active else "POINTER_UP", len(active) + 1, i)
        elif evt == 9:                              # DOWNUP: on and off within one scan
            tid += 1
            n = len(active) + 1
            row("DOWN" if n == 1 else "POINTER_DOWN", n, tid)
            row("UP" if n == 1 else "POINTER_UP", n, tid)
    if not rows:
        return None
    a = np.array(rows, dtype=object)
    nan = np.full(len(a), np.nan)
    return dict(t=a[:, 0].astype(float), action=a[:, 1].astype(str), action_id=a[:, 2].astype(int),
                npointers=a[:, 3].astype(int), id=a[:, 4].astype(int), x=a[:, 5].astype(float), y=a[:, 6].astype(float),
                pressure=a[:, 7].astype(float), size=a[:, 8].astype(float), major=a[:, 9].astype(float), minor=nan,
                orientation=nan, tool_major=nan, tool_minor=nan, tool=nan)


def make_recorder(a, d):
    return MaxTouchRecorder(a, d) if a.device == "maxtouch" else Recorder(a, d)


# ================================================================ the phone: getevent with clock anchors
def need_adb(a):
    if not shutil.which("adb"):
        raise SystemExit("adb is not installed on this laptop - with the phone on another laptop use 'record' there "
                         "and 'tx' here")
    r = TE.adb(a, "get-state", capture_output=True, text=True)
    if r.stdout.strip() != "device":
        raise SystemExit("no phone on adb (" + (r.stderr.strip() or r.stdout.strip() or "adb get-state") + ")")


class Recorder:
    """'adb shell getevent -lt' into <dir>/getevent.txt, preceded by the phone's clocks; counts touches as they come"""

    def __init__(self, a, d):
        self.path = os.path.join(d, "getevent.txt")
        self.f = open(self.path, "w")
        self.t_start, self.t_first_line, self.pos = time.time(), None, 0
        self.p = subprocess.Popen(["adb"] + (["-s", a.serial] if a.serial else []) + ["shell", ANCHOR_CMD],
                                  stdout=self.f, stderr=subprocess.STDOUT)
        self.downs = self.lifts = 0
        self.buf = ""

    def wait_first_line(self, timeout=10.0):
        """the phone's clock line marks the start of the window on the host clock: wait for it closely"""
        end = time.time() + timeout
        while self.t_first_line is None and time.time() < end:
            if os.path.getsize(self.path) > 0:
                self.t_first_line = time.time()
            else:
                time.sleep(0.005)
        if self.t_first_line is None:
            self.stop()
            raise SystemExit("getevent printed nothing in 10 s (adb shell hung?)")

    def poll(self):
        """-> one status line; reads what getevent wrote since the last call"""
        with open(self.path, errors="replace") as f:
            f.seek(self.pos)
            chunk = f.read()
            self.pos = f.tell()
        if chunk and self.t_first_line is None:
            self.t_first_line = time.time()
        self.buf += chunk
        lines = self.buf.split("\n")
        self.buf = lines.pop()
        for ln in lines:
            if "ABS_MT_TRACKING_ID" in ln:
                if ln.rstrip().endswith("ffffffff"):
                    self.lifts += 1
                else:
                    self.downs += 1
        alive = self.p.poll() is None
        return f"touch starts {self.downs:4d}  lifts {self.lifts:4d}" + ("" if alive else "  ** getevent ended **")

    def stop(self):
        self.poll()
        t_end = time.time()
        self.p.terminate()
        try:
            self.p.wait(3)
        except subprocess.TimeoutExpired:
            self.p.kill()
        self.f.close()
        t0 = self.t_first_line or self.t_start
        return dict(device="phone", host_t_start=self.t_start, host_t_first_line=self.t_first_line, host_t_end=t_end,
                    seconds_recorded=t_end - t0, touch_starts_live=self.downs, lifts_live=self.lifts)


def write_meta(d, a, rec, mode, tx=None):
    meta = dict(kind="hold", mode=mode, label=a.label, levels=list(a.levels), section_s=a.section, repeat=a.repeat,
                carrier_asked_hz=a.carrier, note=a.note, created=datetime.datetime.now().isoformat(timespec="seconds"), **rec)
    if tx:
        meta["tx"] = tx
    json.dump(meta, open(os.path.join(d, "meta.json"), "w"), indent=1)
    return meta


def tx_log(a, info, sched, cw, extra=None):
    return dict(kind="hold_tx", label=a.label, levels=list(a.levels), section_s=a.section, repeat=a.repeat, dry=bool(a.dry),
                carrier_asked_hz=a.carrier, current_ma=a.current_ma, firmware=info["line"], cw=cw, schedule=sched,
                note=a.note, **(extra or {}))


def run(a):
    """board + screen on this laptop: recording first, then the levels, carrier off, recording off"""
    if a.device == "phone":
        need_adb(a)
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(1))
    dev, info = open_board(a)
    print(f"Transmitter: {info['line']}")
    d = TE.run_dir(f"hold_{a.label}_{tag(a)}")
    try:
        r = make_recorder(a, d)
    except BaseException:                       # no screen: board back to idle, no empty folder left
        board_off(dev, a.dry)
        if not os.listdir(d):
            os.rmdir(d)
        raise
    sched, cw = [], None
    try:
        r.wait_first_line()
        countdown(a.delay, f"recording; {sequence(a)[0]} on")
        cw = run_sequence(dev, a, sched, lambda i, lv, e: print(f"\r  {seq_line(a, i, lv, e)}   {r.poll()}  ", end="", flush=True))
        print(f"\n  carrier off, recording {POST_S:g} s more")
        time.sleep(POST_S)
    except KeyboardInterrupt:
        print("\n  stopped (Ctrl+C) - the recording so far is kept")
        if sched and sched[-1][2] is None:
            sched[-1][2] = time.time()
    finally:
        try:
            board_off(dev, a.dry)
        finally:
            rec = r.stop()
    meta = write_meta(d, a, rec, "run", tx_log(a, info, sched, cw))
    print(f"{meta['seconds_recorded']:.1f} s recorded: {rec['touch_starts_live']} touch starts, {rec['lifts_live']} lifts.  "
          f"saved {os.path.relpath(d, HERE)}")
    print(f"next:  python touch_event_hold_1.py compare '{os.path.relpath(d, HERE)}'   (or every hold_{a.label}_* together)")


def tx(a):
    """board only: the levels; the phone laptop's 'record' is already running"""
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(1))
    os.makedirs(TE.OUT, exist_ok=True)
    path = os.path.join(TE.OUT, f"hold_tx_{a.label}_{tag(a)}_{datetime.datetime.now():%Y%m%d_%H%M%S}.json")
    dev, info = open_board(a)
    print(f"Transmitter: {info['line']}\n  ('record' with the same --levels / --section / --repeat must be running on the phone laptop)")
    sched, cw, stopped = [], None, False
    try:
        countdown(a.delay, f"{sequence(a)[0]} on")
        cw = run_sequence(dev, a, sched, lambda i, lv, e: print(f"\r  {seq_line(a, i, lv, e)}  ", end="", flush=True))
        print()
    except KeyboardInterrupt:
        print("\n  stopped (Ctrl+C)")
        stopped = True
        if sched and sched[-1][2] is None:
            sched[-1][2] = time.time()
    finally:
        board_off(dev, a.dry)
        json.dump(tx_log(a, info, sched, cw, dict(stopped_early=stopped)), open(path, "w"), indent=1)
    print(f"carrier off.  board log: {os.path.relpath(path, HERE)}  - copy it to the phone laptop's "
          f"{os.path.relpath(TE.OUT, HERE)}/ for 'compare'")


def record(a):
    """screen only: start FIRST; runs for the whole sequence + --lead"""
    if a.device == "phone":
        need_adb(a)
    total = len(sequence(a)) * a.section + a.lead
    d = TE.run_dir(f"hold_{a.label}_{tag(a)}")
    try:
        r = make_recorder(a, d)
    except BaseException:
        if not os.listdir(d):
            os.rmdir(d)
        raise
    r.wait_first_line()
    print(f"recording {total:g} s ({' '.join(sequence(a))}, {a.section:g} s each, + {a.lead:g} s lead). "
          f"START NOW on the board laptop (within {a.lead:g} s):\n"
          f"      python touch_event_hold_1.py tx --levels {','.join(a.levels)} --section {a.section:g}"
          + (f" --repeat {a.repeat}" if a.repeat > 1 else "")
          + f" --carrier {a.carrier:g} --current-ma <mA> --label {a.label}")
    try:
        while (e := time.time() - r.t_first_line) < total:
            print(f"\r  recording {e:6.1f} / {total:g} s   {r.poll()}  ", end="", flush=True)
            time.sleep(0.2)
    except KeyboardInterrupt:
        print("\n  stopped (Ctrl+C) - the recording so far is kept")
    finally:
        rec = r.stop()
        print()
    meta = write_meta(d, a, rec, "record")
    print(f"{meta['seconds_recorded']:.1f} s recorded: {rec['touch_starts_live']} touch starts, {rec['lifts_live']} lifts.  "
          f"saved {os.path.relpath(d, HERE)}\nbring the board's hold_tx_*.json into {os.path.relpath(TE.OUT, HERE)}/, then compare")


# ================================================================ analysis
def anchors(text):
    out = {}
    for ln in text.splitlines()[:20]:
        if m := re.search(r"now at (\d+) nsecs", ln):
            out["monotonic"] = int(m[1]) / 1e9
        elif m := re.match(r"uptime (\d+\.\d+)", ln):
            out["boottime"] = float(m[1])
        elif m := re.match(r"realtime (\d+\.\d+)\s*$", ln):
            out["realtime"] = float(m[1])
    return out


def find_tx(meta, txlogs):
    """the board log of this recording: kept in meta (run), else the hold_tx log overlapping it most in wall time"""
    if meta.get("tx"):
        return meta["tx"], "this run"
    h0 = meta.get("host_t_first_line") or meta.get("host_t_start")
    if h0 is None:
        return None, None
    h1 = h0 + float(meta["seconds_recorded"])
    best, ov_best = None, 0.0
    for p in txlogs:
        try:
            lg = json.load(open(p))
        except (OSError, ValueError):
            continue
        if lg.get("kind") != "hold_tx" or not lg.get("schedule"):
            continue
        s0, s1 = lg["schedule"][0][1], lg["schedule"][-1][2] or lg["schedule"][-1][1]
        ov = min(h1, s1) - max(h0, s0)
        if ov > ov_best:
            best, ov_best = (lg, os.path.basename(p)), ov
    return best if best else (None, None)


def load_recording(d, txlogs):
    """-> dict(name, meta, ev or None, w0 (event-clock start of the window), n (grid length), clock, sections, warn)"""
    meta = json.load(open(os.path.join(d, "meta.json")))
    device = meta.get("device", "phone")
    dur = float(meta["seconds_recorded"])
    if device == "maxtouch":
        ev = parse_t5(open(os.path.join(d, "t5.txt"), errors="replace").read(), meta["maxtouch"])
    else:
        text = open(os.path.join(d, "getevent.txt"), errors="replace").read()
        an = anchors(text)
        try:
            ev, _ = TE.parse_getevent(text)
        except SystemExit:                      # not one touch report: no touch for the whole window
            ev = None
    rec = dict(name=os.path.basename(d), dir=d, meta=meta, ev=ev, warn=[], device=device)
    if device == "maxtouch":                    # host-clock stamps: the window starts at the first poll
        rec.update(w0=meta.get("host_t_first_line") or meta["host_t_start"], n=int(dur / DT), clock="host (USB)")
        if meta["maxtouch"].get("reader_error"):
            rec["warn"].append(f"the maXTouch reader stopped early ({meta['maxtouch']['reader_error']})")
        if ev is not None and np.isnan(ev["pressure"]).all():
            rec["warn"].append("no aux bytes (area / amplitude / peak) in these messages")
    elif ev is None:
        rec.update(w0=0.0, n=int(dur / DT), clock="none needed (no events)")
    else:
        tmin, tmax = float(ev["t"].min()), float(ev["t"].max())
        for c in CLOCKS:
            if c in an and an[c] - 1.0 <= tmin and tmax <= an[c] + dur + 2.0:
                rec.update(w0=an[c], n=int(dur / DT), clock=c)
                break
        else:
            rec.update(w0=tmin, n=int(max(dur, tmax - tmin + DT) / DT), clock="first event")
            rec["warn"].append("no phone clock brackets the events: the window starts at the first event (no-touch "
                               "time before it is lost, the sections may be shifted)")
    # sections in window seconds; everything outside the board's schedule is 'off'
    lg, src = find_tx(meta, txlogs)
    T = rec["n"] * DT
    secs = []
    if lg:
        h0 = meta.get("host_t_first_line") or meta.get("host_t_start")
        if lg.get("dry"):
            rec["warn"].append("DRY RUN on the board: nothing was injected in any section")
        for lv, s, e in lg["schedule"]:
            secs.append([lv, max(s - h0, 0.0), min((e or s) - h0, T)])
        secs = [x for x in secs if x[2] > x[1]]
        full, cur = [], 0.0
        for x in secs:
            if x[1] > cur:
                full.append(["off", cur, x[1]])
            full.append(x)
            cur = x[2]
        if cur < T:
            full.append(["off", cur, T])
        secs = full
        rec["tx_source"] = src
        if not any(x[0] != "off" for x in secs):
            rec["warn"].append(f"the board log {src} does not overlap this recording")
    else:
        secs = [["?", 0.0, T]]
        rec["warn"].append("no board log for this recording: levels unknown (bring the hold_tx_*.json, or --tx)")
        rec["tx_source"] = None
    rec["sections"] = secs
    return rec


def grid(rec):
    """-> dict of per-10-ms arrays: pointers (held), downs, lifts, reports (counts), major / pressure / size (sum, count),
    jitter (summed path of the first pointer)"""
    n, ev = rec["n"], rec["ev"]
    z = lambda: np.zeros(n)                     # noqa: E731
    g = dict(pointers=z(), downs=z(), lifts=z(), reports=z(), major_s=z(), major_c=z(), pressure_s=z(), pressure_c=z(),
             size_s=z(), size_c=z(), jitter=z())
    if ev is None:
        return g
    k_all = np.floor((ev["t"] - rec["w0"]) / DT).astype(int)
    keep = (k_all >= 0) & (k_all < n)
    o = np.lexsort((ev["id"], ev["t"]))
    o = o[keep[o]]
    if not len(o):
        return g
    t, act, npt, pid, k = ev["t"][o], ev["action"][o], ev["npointers"][o].astype(float), ev["id"][o], k_all[o]
    after = np.where(np.isin(act, UPS), npt - 1, npt)
    before = npt[0] - (1 if act[0] in DOWNS else 0)            # state before the first event in the window
    s = np.full(n, np.nan)
    last = np.r_[np.diff(t) > 0, True]                         # the last row of each report holds the state after it
    s[k[last]] = after[last]
    if np.isnan(s[0]):
        s[0] = before
    idx = np.where(~np.isnan(s), np.arange(n), 0)
    np.maximum.accumulate(idx, out=idx)
    g["pointers"] = s[idx]
    g["downs"] = np.bincount(k[np.isin(act, DOWNS)], minlength=n).astype(float)
    g["lifts"] = np.bincount(k[np.isin(act, UPS)], minlength=n).astype(float)
    first = np.r_[True, np.diff(t) > 0]
    g["reports"] = np.bincount(k[first], minlength=n).astype(float)
    live = ~np.isin(act, UPS)
    prim = np.flatnonzero(live & np.r_[True, (np.diff(t) > 0) | ~live[:-1]])   # first live row of each report
    for key in ("major", "pressure", "size"):
        v = ev[key][o][prim]
        ok = ~np.isnan(v)
        g[key + "_s"] = np.bincount(k[prim][ok], weights=v[ok], minlength=n)
        g[key + "_c"] = np.bincount(k[prim][ok], minlength=n).astype(float)
    x, y = ev["x"][o][prim], ev["y"][o][prim]
    step = np.zeros(len(prim))
    if len(prim) > 1:
        same = (pid[prim][1:] == pid[prim][:-1]) & ~np.isin(act[prim][1:], DOWNS)
        dd = np.hypot(np.diff(x), np.diff(y))
        step[1:] = np.where(same & np.isfinite(dd), dd, 0.0)
    g["jitter"] = np.bincount(k[prim], weights=step, minlength=n)
    return g


def summarize(g, a, b):
    """the quantities of METRICS over grid slice [a, b)"""
    sl = slice(a, b)
    secs = (b - a) * DT
    p = g["pointers"][sl]
    t_touch = float(np.sum(p >= 1)) * DT
    mean = lambda key: float(g[key + "_s"][sl].sum() / g[key + "_c"][sl].sum()) if g[key + "_c"][sl].sum() else np.nan  # noqa: E731
    return dict(touching=100 * float(np.mean(p >= 1)), multi=100 * float(np.mean(p >= 2)),
                downs=60 * float(g["downs"][sl].sum()) / secs, lifts=60 * float(g["lifts"][sl].sum()) / secs,
                reports=float(g["reports"][sl].sum()) / t_touch if t_touch else np.nan,
                major=mean("major"), pressure=mean("pressure"), size=mean("size"),
                jitter=float(g["jitter"][sl].sum()) / t_touch if t_touch else np.nan)


def mwu(x, y):
    x, y = np.asarray(x, float), np.asarray(y, float)
    x, y = x[np.isfinite(x)], y[np.isfinite(y)]
    if len(x) < 2 or len(y) < 2:
        return np.nan
    if np.ptp(np.r_[x, y]) == 0:
        return 1.0
    from scipy.stats import mannwhitneyu
    return float(mannwhitneyu(x, y, alternative="two-sided").pvalue)


def metrics(recs):
    """METRICS with the names of the screen(s) these recordings come from"""
    devs = {r["device"] for r in recs}
    names = NAMES[devs.pop()] if len(devs) == 1 else NAMES["mixed"]
    return tuple((k, *names.get(k, (nm, u))) for k, nm, u in METRICS)


def fmt(v):
    if not np.isfinite(v):
        return "-"
    av = abs(v)
    return f"{v:.0f}" if av >= 1000 else f"{v:.1f}" if av >= 10 else f"{v:.2f}"


def analyse(recs, block, guard):
    """-> result dict; also prints the report"""
    L, G = int(round(block / DT)), int(round(guard / DT))
    rows, mets = [], metrics(recs)
    for r in recs:
        r["g"] = grid(r)
        r["blocks"] = []
        for j, (lv, s, e) in enumerate(r["sections"]):
            a0, a1 = int(round(s / DT)), min(int(round(e / DT)), r["n"])
            u0 = a0 + (G if j > 0 else 0)                       # guard after a switch (not at the window's start)
            u1 = a1 - (G if j < len(r["sections"]) - 1 else 0)  # and before the next one
            whole = summarize(r["g"], u0, u1) if u1 - u0 >= L else None
            nb = max(u1 - u0, 0) // L
            bl = [summarize(r["g"], u0 + i * L, u0 + (i + 1) * L) for i in range(nb)]
            r["blocks"] += [(lv, b) for b in bl]
            rows.append(dict(recording=r["name"], section=j + 1, level=lv, start_s=s, end_s=e, used_s=max(u1 - u0, 0) * DT,
                             n_blocks=nb, whole=whole, touch_starts=int(r["g"]["downs"][u0:u1].sum()) if u1 > u0 else 0,
                             lifts=int(r["g"]["lifts"][u0:u1].sum()) if u1 > u0 else 0))

    print(f"\n== sections ({guard:g} s left out on both sides of every switch)")
    print(f"  {'recording':40s} {'#':>2s} {'level':5s} {'s':>11s} {'touching':>9s} {'starts':>7s} {'lifts':>6s} {'2+ ptr':>7s} "
          f"{'rep/s':>6s} {'major':>7s} {'press.':>7s} {'size':>7s} {'jitter':>7s}")
    for r in recs:
        for q in (q for q in rows if q["recording"] == r["name"]):
            w = q["whole"]
            span = f"{q['start_s']:5.1f}-{q['end_s']:5.1f}"
            if w is None:
                print(f"  {r['name'][-40:]:40s} {q['section']:2d} {q['level']:5s} {span:>11s}   (too short after the guards)")
                continue
            print(f"  {r['name'][-40:]:40s} {q['section']:2d} {q['level']:5s} {span:>11s} {w['touching']:8.1f}% {q['touch_starts']:7d} "
                  f"{q['lifts']:6d} {w['multi']:6.1f}% {fmt(w['reports']):>6s} {fmt(w['major']):>7s} {fmt(w['pressure']):>7s} "
                  f"{fmt(w['size']):>7s} {fmt(w['jitter']):>7s}")
        info = [f"clock: {r['clock']}", f"sections from: {r['tx_source'] or '-'}"] + (["note: " + r["meta"]["note"]] if r["meta"].get("note") else [])
        print("    " + "; ".join(info))
        for wmsg in r["warn"]:
            print(f"    ! {wmsg}")

    res = dict(block_s=block, guard_s=guard, sections=rows, comparisons={},
               recordings=[dict(name=r["name"], clock=r["clock"], tx_source=r["tx_source"], warn=r["warn"],
                                note=r["meta"].get("note"), seconds=r["n"] * DT) for r in recs])
    by = {}
    for r in recs:
        for lv, b in r["blocks"]:
            if lv != "?":
                by.setdefault(lv, []).append(b)
    levels = sorted(by, key=lv_key)
    res["levels"] = levels
    if len(levels) < 2:
        print("\n(fewer than two levels with blocks among these recordings: nothing to compare)")
        return res
    ref = REFERENCE if REFERENCE in levels else levels[0]
    res["reference"] = ref
    print(f"\n== each level against {ref}: blocks of {block:g} s, mean over the blocks, Mann-Whitney p over the blocks")
    for lv in levels:
        if lv == ref:
            continue
        print(f"  {lv} ({len(by[lv])} blocks) vs {ref} ({len(by[ref])} blocks)")
        print(f"    {'quantity':24s} {'unit':10s} {lv:>9s} {ref:>9s} {'change':>9s} {'p':>8s}")
        comp = {}
        for key, name, unit in mets:
            xa = np.array([b[key] for b in by[lv]], float)
            xb = np.array([b[key] for b in by[ref]], float)
            ma = float(np.nanmean(xa)) if np.isfinite(xa).any() else np.nan
            mb = float(np.nanmean(xb)) if np.isfinite(xb).any() else np.nan
            p = mwu(xa, xb)
            comp[key] = dict(mean=ma, mean_ref=mb, diff=ma - mb, p=p)
            flag = "  <-" if np.isfinite(p) and p < 0.001 else "  (<)" if np.isfinite(p) and p < 0.01 else ""
            print(f"    {name:24s} {unit:10s} {fmt(ma):>9s} {fmt(mb):>9s} {fmt(ma - mb):>9s} "
                  f"{(f'{p:.2g}' if np.isfinite(p) else '-'):>8s}{flag}")
        res["comparisons"][f"{lv}_vs_{ref}"] = comp
        touch = [nm for k, nm, _ in mets if k in TOUCH_KEYS and np.isfinite(comp[k]["p"]) and comp[k]["p"] < 0.001]
        other = [nm for k, nm, _ in mets if k not in TOUCH_KEYS and np.isfinite(comp[k]["p"]) and comp[k]["p"] < 0.001]
        print("    -> touch / no-touch: " + (f"DIFFERS ({', '.join(touch)})" if touch else "no clear difference")
              + (f"; also differs: {', '.join(other)}" if other else ""))
    print("  (<- p < 0.001, (<) p < 0.01. Early vs late looks the same as an effect: see it follow the level with --repeat 2"
          " or the reverse order before trusting it.)")
    return res


def figure(path, recs, block):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import Patch
    levels = sorted({lv for r in recs for lv, _ in r["blocks"] if lv != "?"}, key=lv_key)
    nr, ncol = len(recs), 4
    mets = metrics(recs)
    nm = int(np.ceil(len(mets) / ncol))
    H = 1.0 * nr + 2.1 * nm + 1.4
    fig = plt.figure(figsize=(12, H), facecolor=SURF)
    gs = fig.add_gridspec(nr + nm, ncol, height_ratios=[1.0] * nr + [2.1] * nm, hspace=0.8, wspace=0.3,
                          left=0.06, right=0.98, top=1 - 0.95 / H, bottom=0.45 / H)

    def style(ax):
        ax.set_facecolor(SURF)
        ax.tick_params(labelsize=7, colors=INK2, length=2.5, width=0.6)
        for sp in ("top", "right"):
            ax.spines[sp].set_visible(False)
        for sp in ("left", "bottom"):
            ax.spines[sp].set_color(GRID)

    ymax = max(2.0, max(float(r["g"]["pointers"].max()) for r in recs))
    tmax = max(r["n"] for r in recs) * DT
    unit, div = ("min", 60.0) if tmax > 180 else ("s", 1.0)
    for i, r in enumerate(recs):
        ax = fig.add_subplot(gs[i, :])
        for lv, s, e in r["sections"]:
            ax.axvspan(s / div, e / div, color=COLORS.get(lv, GRID), alpha=0.18, lw=0, zorder=0)
            ax.text((s + e) / 2 / div, ymax + 0.15, lv, ha="center", va="bottom", fontsize=7, color=INK2)
        tt = np.arange(r["n"]) * DT / div
        ax.step(tt, r["g"]["pointers"], where="post", color=INK, lw=0.9, zorder=2)
        ax.set_ylim(0, ymax + 0.6)
        ax.set_xlim(0, tmax / div)
        ax.set_yticks(range(int(ymax) + 1))
        ax.set_title(f"{r['name']}   {int(r['g']['downs'].sum())} touch starts, {int(r['g']['lifts'].sum())} lifts"
                     + ("   (DRY RUN)" if any("DRY" in w for w in r["warn"]) else ""), loc="left", fontsize=8, color=INK, pad=12)
        ax.set_ylabel("pointers", fontsize=7, color=INK2)
        style(ax)
        if i == nr - 1:
            ax.set_xlabel(f"time into the recording [{unit}]", fontsize=7, color=INK2)
    rng = np.random.default_rng(1)
    for j, (key, name, unit_) in enumerate(mets):
        ax = fig.add_subplot(gs[nr + j // ncol, j % ncol])
        for xi, lv in enumerate(levels):
            v = np.array([b[key] for r in recs for l2, b in r["blocks"] if l2 == lv], float)
            v = v[np.isfinite(v)]
            if not len(v):
                continue
            ax.scatter(xi + rng.uniform(-0.18, 0.18, len(v)), v, s=14, color=COLORS.get(lv, INK2), alpha=0.8,
                       edgecolors=SURF, linewidths=0.6, zorder=3)
            ax.plot([xi - 0.3, xi + 0.3], [v.mean()] * 2, color=INK, lw=1.4, zorder=4)
        ax.set_xticks(range(len(levels)))
        ax.set_xticklabels(levels, fontsize=8, color=INK)
        ax.set_xlim(-0.6, max(len(levels), 1) - 0.4)
        ax.set_title(f"{name} [{unit_}]", fontsize=8, color=INK, loc="left", pad=3)
        ax.grid(axis="y", color=GRID, lw=0.5)
        ax.set_axisbelow(True)
        style(ax)
    shown = sorted({lv for r in recs for lv, _, _ in r["sections"]}, key=lv_key)
    fig.legend(handles=[Patch(color=COLORS.get(lv, GRID), alpha=0.5, label=lv) for lv in shown], loc="upper right",
               ncol=len(shown), fontsize=7.5, frameon=False, bbox_to_anchor=(0.98, 1 - 0.2 / H))
    fig.suptitle(f"Touch reports with the level held (shading = section level). Below: one dot = one {block:g} s block, bar = mean",
                 fontsize=9.5, color=INK, x=0.06, ha="left", y=1 - 0.2 / H, va="top")
    fig.savefig(path, dpi=140, facecolor=SURF)
    plt.close(fig)


def compare(a):
    dirs = sorted({d for p in a.what for d in glob.glob(p) if os.path.isdir(d) and os.path.exists(os.path.join(d, "meta.json"))
                   and any(os.path.exists(os.path.join(d, f)) for f in ("t5.txt", "getevent.txt"))})
    if not dirs:
        raise SystemExit("no hold recording among these (give data_touchevents/hold_<label>_* - quote the pattern)")
    txlogs = sorted(set(glob.glob(os.path.join(TE.OUT, "hold_tx_*.json"))
                        + [p for g in (a.tx or []) for p in glob.glob(g)]
                        + [p for d in dirs for p in glob.glob(os.path.join(os.path.dirname(d), "hold_tx_*.json"))]
                        + [p for d in dirs for p in glob.glob(os.path.join(d, "hold_tx_*.json"))]))     # copied into the recording folder
    recs = [load_recording(d, txlogs) for d in dirs]
    res = analyse(recs, a.block, a.guard)
    out = a.out or os.path.join(TE.OUT, f"hold_compare_{datetime.datetime.now():%Y%m%d_%H%M%S}")
    os.makedirs(out, exist_ok=True)
    res["folders"] = [os.path.relpath(d, HERE) for d in dirs]
    json.dump(res, open(os.path.join(out, "compare_result.json"), "w"), indent=1, default=float)
    figure(os.path.join(out, "compare.png"), recs, a.block)
    print(f"\nsaved {os.path.relpath(out, HERE)}/ (compare.png, compare_result.json)")
    return res


# ================================================================ synth: made-up recordings (no hardware)
def synth_getevent(rng, seconds, effect_at, clock0, rate=120.0, rest=True):
    """getevent -lt text of a finger resting (rest=True) or absent, with the phone's clock lines first.
    effect_at(s) True = the made-up carrier effect at s seconds into the window: the touch drops ~40 times a minute
    for 0.2-1 s and the touch major grows 10 %"""
    out = [f"now at {int(clock0 * 1e9)} nsecs", f"uptime {clock0 + 812.5:.2f} 1234.00", "realtime 1796000000.123456789",
           "add device 1: /dev/input/event3", '  name:     "made-up touchscreen"']
    if not rest:
        return "\n".join(out) + "\n"

    def ln(t, typ, code, val):
        out.append(f"[{t:15.6f}] /dev/input/event3: {typ:<12s} {code:<20s} {val & 0xffffffff:08x}")
    t, tid, down, up_until = clock0 + 0.3, 100, False, 0.0
    while t < clock0 + seconds - 0.2:
        eff = effect_at(t - clock0)
        gone = t < up_until or (eff and rng.random() < 40 / 60 / rate)
        if gone and t >= up_until:
            up_until = t + rng.uniform(0.2, 1.0)
        if gone and down:
            ln(t, "EV_ABS", "ABS_MT_TRACKING_ID", 0xFFFFFFFF); ln(t, "EV_SYN", "SYN_REPORT", 0); down = False
        elif not gone:
            if not down:
                tid += 1
                ln(t, "EV_ABS", "ABS_MT_TRACKING_ID", tid); down = True
            ln(t, "EV_ABS", "ABS_MT_POSITION_X", int(500 + rng.normal(0, 1.0)))
            ln(t, "EV_ABS", "ABS_MT_POSITION_Y", int(900 + rng.normal(0, 1.0)))
            ln(t, "EV_ABS", "ABS_MT_TOUCH_MAJOR", int(round(40 * (1.1 if eff else 1.0) + rng.normal(0, 2))))
            ln(t, "EV_ABS", "ABS_MT_PRESSURE", int(60 + rng.normal(0, 3)))
            ln(t, "EV_SYN", "SYN_REPORT", 0)
        t += 1 / rate
    if down:
        ln(t, "EV_ABS", "ABS_MT_TRACKING_ID", 0xFFFFFFFF); ln(t, "EV_SYN", "SYN_REPORT", 0)
    return "\n".join(out) + "\n"


def synth_t5(rng, seconds, effect_at, h0, rate=100.0, rest=True):
    """t5.txt text of a maXTouch finger resting (rest=True) or absent: report ID 0x38 (the first touch ID), status
    0x94 down / 0x91 move / 0x15 up, aux AMPL AREA PEAK at bytes 6-8; same made-up effect as synth_getevent (drops ~40
    times a minute for 0.2-1 s, area +10 %). Also an unrelated screen-status message (0x36) now and then."""
    out = []
    if not rest:
        return ""
    t, down, up_until = h0 + 0.3, False, 0.0
    while t < h0 + seconds - 0.2:
        eff = effect_at(t - h0)
        gone = t < up_until or (eff and rng.random() < 40 / 60 / rate)
        if gone and t >= up_until:
            up_until = t + rng.uniform(0.2, 1.0)
        x, y = int(500 + rng.normal(0, 1.0)), int(900 + rng.normal(0, 1.0))
        area = int(round(12 * (1.1 if eff else 1.0) + rng.normal(0, 0.6)))
        aux = bytes([int(40 + rng.normal(0, 2)), max(area, 1), int(90 + rng.normal(0, 3)), 0])
        if gone and down:
            st, down = 0x15, False
        elif not gone:
            st, down = (0x91 if down else 0x94), True
        else:
            st = None
        if st is not None:
            msg = bytes([0x38, st]) + x.to_bytes(2, "little") + y.to_bytes(2, "little") + aux + b"\x39"
            out.append(f"{t:.6f} {msg.hex()}")
        if rng.random() < 0.01:
            out.append(f"{t:.6f} 3680000000000000000038")
        t += 1 / rate
    if down:
        out.append(f"{t:.6f} 3815f401840300000000ff")
    return "\n".join(out) + "\n"


def synth(a):
    import tempfile
    rng = np.random.default_rng(20261130)
    root = tempfile.mkdtemp(prefix="hold_synth_")
    H0 = 1796000000.0                           # made-up host wall clock

    def make(name, levels, section, effect_lv, lead=0.0, rest=True, txfile=False, clock0=5000.0, wall_skew=0.0,
             device="phone"):
        """one made-up recording; the board's sequence starts `lead` s into it. effect_lv = the levels with an effect.
        txfile: the board log as a separate hold_tx file (two-laptop mode), its wall clock off by wall_skew s"""
        d = os.path.join(root, name)
        os.makedirs(d)
        sched = [[lv, H0 + lead + i * section, H0 + lead + (i + 1) * section] for i, lv in enumerate(levels)]
        secs = lead + len(levels) * section + (1.0 if not txfile else 20.0)

        def eff(s):
            j = int((s - lead) // section)
            return s >= lead and j < len(levels) and levels[j] in effect_lv
        if device == "maxtouch":
            open(os.path.join(d, "t5.txt"), "w").write(synth_t5(rng, secs, eff, H0, rest=rest))
        else:
            open(os.path.join(d, "getevent.txt"), "w").write(synth_getevent(rng, secs, eff, clock0, rest=rest))
        lg = dict(kind="hold_tx", levels=levels, section_s=section, repeat=1, dry=False, schedule=sched)
        meta = dict(kind="hold", mode="record" if txfile else "run", levels=levels, section_s=section, label="synth",
                    seconds_recorded=secs, host_t_first_line=H0, host_t_start=H0 - 0.3, note="MADE-UP", device=device)
        if device == "maxtouch":
            meta["maxtouch"] = dict(touch_report_ids=list(range(56, 72)), aux_positions=aux_pos(AUX_BITS))
        if txfile:
            for x in lg["schedule"]:
                x[1] += wall_skew; x[2] += wall_skew
            json.dump(lg, open(os.path.join(root, f"hold_tx_{name}.json"), "w"))
        else:
            meta["tx"] = lg
        json.dump(meta, open(os.path.join(d, "meta.json"), "w"))
        return d

    def check(title, dirs, want):
        print(f"\n######## made-up: {title}")
        res = compare(types.SimpleNamespace(what=dirs, block=a.block, guard=a.guard, tx=None,
                                            out=os.path.join(root, "cmp_" + os.path.basename(dirs[0]))))
        got = {k: any(v[q]["p"] < 0.001 for q in ("touching", "downs", "lifts")) for k, v in res["comparisons"].items()}
        clocks = all(r["clock"] in ("monotonic", "none needed (no events)", "host (USB)") for r in res["recordings"])
        good = got == want and clocks
        print(f"  -> {'as expected' if good else 'NOT AS EXPECTED'} (touch differs: {got}, wanted {want}; clocks placed: {clocks})")
        return good, res

    ok = True
    g, _ = check("1 min, 1A then 4A, an effect at 1A", [make("hold_synth_1A-4A_eff", ["1A", "4A"], 30.0, {"1A"})],
                 {"1A_vs_4A": True})
    ok &= g
    g, _ = check("1 min, 1A then 4A, no effect", [make("hold_synth_1A-4A_none", ["1A", "4A"], 30.0, set())],
                 {"1A_vs_4A": False})
    ok &= g
    g, _ = check("2 min, 1A 2A 3A 4A, an effect at 1A and 2A",
                 [make("hold_synth_1A-2A-3A-4A_eff", ["1A", "2A", "3A", "4A"], 30.0, {"1A", "2A"})],
                 {"1A_vs_4A": True, "2A_vs_4A": True, "3A_vs_4A": False})
    ok &= g
    g, _ = check("two laptops: recording 20 s before the board, board log separate (wall clocks 0.3 s apart), effect at 1A",
                 [make("hold_synth_split", ["1A", "4A"], 30.0, {"1A"}, lead=20.0, txfile=True, wall_skew=0.3)],
                 {"1A_vs_4A": True, "off_vs_4A": False})
    ok &= g
    g, res = check("two long separate recordings: finger resting at 1A, no event at all at 4A",
                   [make("hold_synth_1A_rest", ["1A"], 120.0, set()), make("hold_synth_4A_empty", ["4A"], 120.0, set(), rest=False)],
                   {"1A_vs_4A": True})
    w = {q["level"]: q["whole"]["touching"] for q in res["sections"] if q["whole"] and q["level"] != "off"}
    g2 = w.get("4A") == 0.0 and w.get("1A", 0) > 99.0
    print(f"  touching 1A {w.get('1A', float('nan')):.1f} %, 4A {w.get('4A', float('nan')):.1f} % -> {'as expected' if g2 else 'NOT AS EXPECTED'}")
    ok &= g and g2
    g, res = check("maXTouch (t5.txt, host clock): 1A then 4A, 60 s each, an effect at 1A (drops, area +10 %)",
                   [make("hold_synth_mxt_eff", ["1A", "4A"], 60.0, {"1A"}, device="maxtouch")], {"1A_vs_4A": True})
    c = res["comparisons"]["1A_vs_4A"]
    g2 = c["major"]["p"] < 0.001 and c["major"]["diff"] > 0 and c["pressure"]["p"] > 0.001 and np.isfinite(c["size"]["mean"])
    print(f"  area 1A {c['major']['mean']:.2f} vs 4A {c['major']['mean_ref']:.2f} (p {c['major']['p']:.2g}), amplitude p "
          f"{c['pressure']['p']:.2g}, peak {c['size']['mean']:.1f} -> {'as expected' if g2 else 'NOT AS EXPECTED'}")
    ok &= g and g2
    g, _ = check("maXTouch: 1A then 4A, no effect", [make("hold_synth_mxt_none", ["1A", "4A"], 30.0, set(), device="maxtouch")],
                 {"1A_vs_4A": False})
    ok &= g
    g, res = check("maXTouch two laptops: board log separate, wall clocks 0.3 s apart, effect at 1A",
                   [make("hold_synth_mxt_split", ["1A", "4A"], 30.0, {"1A"}, lead=20.0, txfile=True, wall_skew=0.3,
                         device="maxtouch")], {"1A_vs_4A": True, "off_vs_4A": False})
    ok &= g
    # T100 decoding: two fingers, a DOWNUP, aux bytes, messages of one poll in order, the screen-status ID skipped
    txt = "\n".join(["10.000000 3694000000000000000000", "10.000000 3894100020002a0c5a0000",
                     "10.000000 3994300040002b0d5b0000", "10.010000 3815100020002a0c5a0000",
                     "10.010000 3991300040002b0d5b0000", "10.020000 3915300040002b0d5b0000",
                     "10.030000 3a19500060000000000000"])
    ev = parse_t5(txt, dict(touch_report_ids=list(range(56, 72)), aux_positions=aux_pos(AUX_BITS)))
    want = ["DOWN", "POINTER_DOWN", "POINTER_UP", "MOVE", "UP", "DOWN", "UP"]
    good = (list(ev["action"]) == want and list(ev["npointers"]) == [1, 2, 2, 1, 1, 1, 1]
            and np.all(np.diff(ev["t"]) >= 0) and ev["pressure"][0] == 42 and ev["major"][0] == 12 and ev["size"][0] == 90
            and aux_pos(0x00) == {} and aux_pos(0x10) == {"peak": 6} and aux_pos(0x13) == {"ampl": 7, "peak": 8})
    print(f"\nT100 decoding: {list(ev['action'])} pointers {list(ev['npointers'])} -> {'as expected' if good else 'NOT AS EXPECTED'}")
    ok &= good
    # the board side without a board: the schedule and its keep-alives against a stand-in device
    calls = []

    class Fake:
        def level(self, k): calls.append(("amp", k)); return f"# amp {k}"
        def tone(self, hz): calls.append(("cw", hz)); return f"# cw {hz} Hz square n=132 level={calls[-2][1]}"
        def send(self, s): calls.append((s,))
        def off(self): calls.append(("off",)); return "# off"
    ns = types.SimpleNamespace(levels=["1A", "2A", "3A", "4A"], repeat=1, section=0.3, carrier=121500.0)
    sched = []
    t0 = time.time()
    run_sequence(Fake(), ns, sched, lambda *_: None)
    lens = [e - s for _, s, e in sched]
    good = [c for c in calls if c[0] in ("amp", "cw", "off")] == [("amp", 0), ("cw", 121500), ("amp", 1), ("amp", 2), ("amp", 3), ("off",)] \
        and [x[0] for x in sched] == ns.levels and all(abs(x - 0.3) < 0.05 for x in lens) and time.time() - t0 < 1.5
    print(f"\nboard sequence against a stand-in board: {[c for c in calls if c[0] != 'ka']}, sections "
          f"{', '.join(f'{x:.2f}' for x in lens)} s -> {'as expected' if good else 'NOT AS EXPECTED'}")
    ok &= good
    print(f"\nmade-up recordings and figures: {root}")
    print("\n" + ("ALL AS EXPECTED" if ok else "SOMETHING IS OFF - see above"))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=("run", "tx", "record", "compare", "synth"))
    ap.add_argument("what", nargs="*", help="compare: recording folders (globs ok)")
    ap.add_argument("--levels", default="1A,4A", help="run / tx / record: the ADG729 inputs in order, e.g. 1A,4A or "
                    "1A,2A,3A,4A or 1A (1A = max, 4A = VREF, nothing injected). Default 1A,4A")
    ap.add_argument("--section", type=float, default=30.0, help="run / tx / record: seconds per level (default 30)")
    ap.add_argument("--repeat", type=int, default=1, help="run / tx / record: the sequence this many times (default 1)")
    ap.add_argument("--label", default="test")
    ap.add_argument("--note", default="", help="how the finger was (resting / hovering), electrode sites, ... - kept in meta.json")
    ap.add_argument("--device", choices=("maxtouch", "phone"), default="maxtouch",
                    help="run / record: the screen - maxtouch = the EVK on USB HID (default), phone = Android over adb")
    ap.add_argument("--no-aux", dest="aux", action="store_false",
                    help="maxtouch: do not turn on T100 AMPL / AREA / PEAK for the recording (nothing written to the chip)")
    ap.add_argument("--carrier", type=float, help="run / tx / record: carrier [Hz]; nearest 16 MHz / N (default 159585 "
                    "with --device maxtouch, 121500 with --device phone)")
    ap.add_argument("--current-ma", type=float, help="run / tx: current of the max level (IEC 60601-1 check), e.g. 2.5")
    ap.add_argument("--dry", action="store_true", help="run / tx: the firmware's dry mode - everything as usual, nothing injected")
    ap.add_argument("--delay", type=float, default=5.0, help="run / tx: countdown before the first level [s]")
    ap.add_argument("--lead", type=float, default=30.0, help="record: extra recording time for starting 'tx' on the board laptop [s]")
    ap.add_argument("--block", type=float, default=3.0, help="compare: block length [s] (default 3)")
    ap.add_argument("--guard", type=float, default=1.0, help="compare: left out on both sides of every switch [s] (default 1)")
    ap.add_argument("--tx", nargs="*", help="compare: board logs (hold_tx_*.json) not in data_touchevents/")
    ap.add_argument("--out", help="compare: output folder (default data_touchevents/hold_compare_<time>)")
    ap.add_argument("--serial", help="adb serial, if more than one device is connected")
    ap.add_argument("--port", help="serial port of the board (default: found by itself)")
    a = ap.parse_args()
    if a.carrier is None:
        a.carrier = CARRIER[a.device]
    a.levels = [s.strip().upper() for s in a.levels.split(",") if s.strip()]
    bad = [s for s in a.levels if s not in LEVELS]
    if bad or not a.levels:
        raise SystemExit(f"--levels: {', '.join(bad) or 'empty'} - use 1A, 2A, 3A, 4A (comma-separated)")
    if a.repeat < 1:
        raise SystemExit("--repeat: 1 or more")
    if a.cmd in ("run", "tx", "record") and a.section < 2 * a.guard + 2 * a.block:
        raise SystemExit(f"--section {a.section:g}: at least {2 * a.guard + 2 * a.block:g} s (two {a.block:g} s blocks "
                         f"between the {a.guard:g} s guards)")
    dict(run=run, tx=tx, record=record, compare=compare, synth=synth)[a.cmd](a)


if __name__ == "__main__":
    main()
