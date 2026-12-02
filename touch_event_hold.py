#!/usr/bin/env python3
"""
Touch events under HELD levels: does injecting current change a screen's touch / no-touch reports at all? (2026-11-30)
(the maXTouch EVK, or with --device pad the OnePlus Pad / any Android screen over adb)




python touch_event_hold.py tx --levels 1A,4A        --section 30  --current-ma 2.5 --label direct   # 1 min: injection, then nothing
python touch_event_hold.py record --levels 1A,4A --section 30 --label direct

python touch_event_hold.py run --levels 1A,2A,3A,4A  --section 30  --current-ma 2.5 --label direct   # 2 min: four levels
python touch_event_hold.py run --levels 1A           --section 300 --current-ma 2.5 --label direct   # the two long
python touch_event_hold.py run --levels 4A           --section 300 --current-ma 2.5 --label direct   #   separate ones
python touch_event_hold.py compare 'data_touchevents/hold_direct_*'

# OnePlus Pad (on adb, screen ON and unlocked) instead of the maXTouch: --device pad on every command (carrier 121.5 kHz)
python touch_event_hold.py record --device pad --levels 1A,4A --section 30 --label pad_direct                    # Pad laptop, FIRST
python touch_event_hold.py tx     --device pad --levels 1A,4A --section 30 --current-ma 2.5 --label pad_direct   # board laptop
python touch_event_hold.py run    --device pad --levels 1A,4A --section 30 --current-ma 2.5 --label pad_direct   # or both on one laptop
python touch_event_hold.py compare 'data_touchevents/hold_pad_direct_*'




The plainest test before any pattern or frame: hold the ADG729 on one level for a while, then on another, and record
the maXTouch controller's own touch reports throughout - 1A = the max level (current injected), 4A = the switch on
VREF (nothing injected). The carrier keeps running on P1.3 in every section, only the switch moves, so the sections
differ in the injected current only. One command = one recording; the board switches the levels by itself, and
'compare' cuts the recording into its sections and compares the levels.

The touch reports are the controller's T100 messages, polled over the EVK's USB HID control interface (T44 message
count / T5 message processor, every ~2 ms, read only - touch_drive_rx.T5Reader) and stamped with the laptop's clock.
No adb, no phone. Nothing else may use the EVK while recording (a BER receiver, maxtouch_* tools): they share the
control interface. The controller reports CHANGES: put the finger on AFTER the recording has started (a finger that
was already resting before may go unreported until it moves).

--device pad: the OnePlus Pad (any Android screen) instead of the maXTouch (2026-11-30)
  The touch reports are the kernel's multi-touch events of the Pad's touchscreen ('adb shell getevent -lt': no root,
  no app, nothing on the Pad is changed) - what every Android app gets its touch down / move / up from. Each line is
  stamped with the laptop's clock when it arrives; the event's own time (the Pad's monotonic clock, unrelated to the
  laptop's) is placed on the laptop's clock by the fastest line of the recording (adb delay a few ms), so the
  sections come from the board's switch times exactly as for the maXTouch.
  Carrier default 121.5 kHz (-> 16 MHz / 132 = 121.2 kHz, where the Pad's touched spot answered most in the sweeps of
  2026-11-28; the maXTouch's 159.6 kHz sits in the Pad's dip): give --device pad to 'tx' as well, or --carrier 121500.
  Before a recording: screen ON and unlocked ('record' / 'run' refuse while it is off: the touch controller reports
  nothing then, which would read as "no touch"; the state is read again at the end); an app where a resting finger
  does nothing (e.g. TouchEventLogger's black screen); pen and keyboard cover away. As on the maXTouch, put the
  finger on AFTER the recording has started: the kernel sends changes only, so a finger already resting shows up
  only once something about it changes (it then counts as down from the start, not as a touch start).
  Quantities: as below, with touch major / width major / pressure (what the Pad's driver sends of them) in place of
  area / amplitude, and "other input events" (pen, keys, touchpad - a carrier could also wake the pen sensing) in
  place of the other controller messages. Pad and maXTouch recordings are compared separately.

  ONE LAPTOP (the board and the maXTouch EVK on this laptop), all automatic:
      python touch_event_hold.py run --levels 1A,4A --section 30 --current-ma 2.5 --label direct
            1 min: 30 s injection, then 30 s nothing
      python touch_event_hold.py run --levels 1A,2A,3A,4A --section 30 --current-ma 2.5 --label direct
            2 min: the four amplitudes, 30 s each
      python touch_event_hold.py run --levels 1A --section 300 --current-ma 2.5 --label direct      two long separate
      python touch_event_hold.py run --levels 4A --section 300 --current-ma 2.5 --label direct      recordings
      [--repeat 2]  the whole sequence twice (1A,4A,1A,4A): an effect of the current follows the level, drift does not
      [--dry]       rehearsal: the firmware's dry mode (P1.3 released, every switch open) - nothing is injected
    'run' starts the recording, counts down --delay s (finger on now), runs the levels, switches the carrier off,
    stops the recording 1 s later.

  TWO LAPTOPS (the board on one, the maXTouch EVK on the other): the SAME --levels / --section / --repeat on both
      maXTouch laptop FIRST:  python touch_event_hold.py record --levels 1A,4A --section 30 --label direct
      board laptop:           python touch_event_hold.py tx     --levels 1A,4A --section 30 --current-ma 2.5 --label direct
    'record' runs for the whole sequence + --lead s (default 30 s): start 'tx' within the lead. The board's log
    (data_touchevents/hold_tx_*.json) places the sections in the recording by the laptops' wall clocks (NTP-synced
    machines agree to well under the 1 s guard): copy it into the maXTouch laptop's data_touchevents/ before 'compare'.

  the comparison (any laptop; any number of recordings, globs ok)
      python touch_event_hold.py compare 'data_touchevents/hold_direct_*'          [--block 3] [--guard 1] [--tx LOG]
      python touch_event_hold.py synth                                             made-up recordings, checks this script

Levels: 1A = amp 0 (ladder N1, max), 2A = amp 1, 3A = amp 2, 4A = amp 3 (VREF, the "zero" of every ASK test: about
-36 dB stays at E+ from the switch's off isolation). Time in a recording outside the board's sequence is 'off' (no
carrier at all). --current-ma (the IEC 60601-1 check of the max level) is asked for every run. Keep the finger exactly
the same way throughout - resting on the screen, or held at a fixed height above it - and write it down with --note.

What 'compare' does
  touches      a T100 touch report ID is down while its messages carry DETECT (status bit 7). A recording without a
      single message is a valid result: no touch for the whole window. 'record' refuses to start when the T100 touch
      reports are switched off (RPTEN cleared, e.g. left so by a BER run): that would read as "no touch" falsely.
  sections     from the board's switch times (run: kept in meta.json; tx: the hold_tx log, matched by time); --guard s
      on both sides of every switch are left out (switching transients, clock offsets).
  quantities (10 ms grid)  touching = % of the time a touch is down; 2+ pointers = % with two or more; touch starts
      / lifts = touches going down / up per min; reports = T100 touch messages per s while touching; amplitude, area
      = the T100 auxiliary bytes of the first touch (if TCHAUX has them on); jitter = path length of the first touch
      per s of touching; other msgs = controller messages that are not touch reports (T6 status / calibration, T72
      noise suppression, T100 screen status, ...) per min - the panel can react to a carrier without any touch.
  per level    the quantities in blocks of --block s (default 3 s) inside the sections, all recordings pooled; each
      level against 4A (the "nothing" reference; else the first level): mean, difference, Mann-Whitney p over blocks.
  CAUTION  1A first and 4A second is also "early" against "late": finger creep or the controller's own adaptation look
      the same as an effect. Neighbouring blocks are not independent, so p is optimistic. Before trusting a
      difference, see it follow the level with --repeat 2 or the reverse order (--levels 4A,1A).
  figure   compare.png: the pointers over time for every recording with the sections coloured by level, and the
      block values of every quantity by level.

Output: data_touchevents/hold_<label>_<levels>_<time>/ (messages.csv = host time + raw controller message, meta.json;
            --device pad: pad_getevent.txt = host arrival time + getevent line);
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
import touch_event_ber as TE                    # noqa: E402  (output folder; no hardware there)

LEVELS = {"1A": 0, "2A": 1, "3A": 2, "4A": 3}   # ADG729 input -> MspTRX 'amp' index
ORDER = ("1A", "2A", "3A", "4A", "off")
REFERENCE = "4A"
CARRIER = 159585.0                              # the maXTouch carrier of ask_trx_ber / msp_trx_ber (ask_trx_ber.CARRIER)
CARRIERS = dict(maxtouch=CARRIER,               # default carrier by --device
                pad=121500.0)                   # where the OnePlus Pad's touched spot answers most (sweeps of 2026-11-28)
ADB = "adb"                                     # (synth points this at a stand-in)
PAD_FILE = "pad_getevent.txt"                   # --device pad: '<host arrival time> <getevent -lt line>'
PAD_LINE = re.compile(r"\[\s*(\d+\.\d+)\]\s+(\S+):\s+(\S+)\s+(\S+)\s+(\S+)")   # [time] device: type code value
MT_KEYS = dict(ABS_MT_POSITION_X="x", ABS_MT_POSITION_Y="y", ABS_MT_TOUCH_MAJOR="major", ABS_MT_PRESSURE="pressure",
               ABS_MT_WIDTH_MAJOR="width")
TOUCH_BTNS = ("BTN_TOUCH", "BTN_TOOL_FINGER")   # keys of the touchscreen that go with every touch
DT = 0.01                                       # grid [s]
KEEPALIVE_S = 5.0                               # the firmware drops a cw after 60 s without a byte
POST_S = 1.0                                    # run: recording kept on after the carrier is off
T100 = 100
T100_TCHAUX = 3                                 # T100 config byte: which auxiliary bytes follow x / y in a touch message
AUX_VECT, AUX_AMPL, AUX_AREA = 0x01, 0x02, 0x04  # in this order after byte 6 (as the Linux atmel_mxt_ts driver)
EV_DOWN = (4, 8, 9)                             # T100 event codes DOWN, DOWNSUP, DOWNUP (status low nibble)
OBJ_NAMES = {5: "T5 message processor", 6: "T6 command processor (status / calibration)", 9: "T9 touch", 15: "T15 key array",
             25: "T25 self test", 42: "T42 touch suppression", 46: "T46 CTE", 56: "T56 shieldless", 61: "T61 timer",
             70: "T70 event trigger", 72: "T72 noise suppression", 80: "T80 retransmission", 100: "T100 screen status / reserved",
             108: "T108 noise suppression (self cap)", 109: "T109 self-cap global"}
UPS = ("UP", "POINTER_UP")
DOWNS = ("DOWN", "POINTER_DOWN")
TOUCH_KEYS = ("touching", "downs", "lifts", "multi")
METRICS = (("touching", "touching", "% of time"), ("downs", "touch starts", "per min"), ("lifts", "lifts", "per min"),
           ("multi", "2+ pointers", "% of time"), ("reports", "touch msgs while touching", "per s"),
           ("major", "touch area", "raw units"), ("pressure", "touch amplitude", "raw units"),
           ("jitter", "position jitter", "px per s"), ("other", "other controller msgs", "per min"))
METRICS_PAD = (("touching", "touching", "% of time"), ("downs", "touch starts", "per min"), ("lifts", "lifts", "per min"),
               ("multi", "2+ pointers", "% of time"), ("reports", "touch reports while touching", "per s"),
               ("major", "touch major", "raw units"), ("width", "width major", "raw units"),
               ("pressure", "pressure", "raw units"), ("jitter", "position jitter", "units per s"),
               ("other", "other input events", "per min"))
COLS = dict(maxtouch=(("reports", "msg/s", 6), ("major", "area", 7), ("pressure", "ampl.", 7), ("jitter", "jitter", 7),
                      ("other", "other/min", 9)),
            pad=(("reports", "rep/s", 6), ("major", "major", 7), ("width", "width", 7), ("jitter", "jitter", 7),
                 ("other", "other/min", 9)))
COLORS = {"1A": "#257de0", "4A": "#f47230", "2A": "#00b894", "3A": "#6a4ce2", "off": "#898781"}   # categorical slots 1, 2, 3, 7
INK, INK2, GRID, SURF = "#191919", "#666666", "#e7e7e7", "#ffffff"
SCREEN = dict(maxtouch="maXTouch", pad="Pad")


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


# ================================================================ the maXTouch: the controller's own touch messages
def mxt_check():
    """the EVK is on USB and its T100 touch reports are on; -> chip info + TCHAUX + report-ID map (read only)"""
    try:
        import maxtouch_hid as MH
        import touch_drive_rx as TD
    except ImportError as e:
        raise SystemExit(f"the maXTouch tools do not import here ({e}) - record on the laptop with the EVK")
    if not MH.hid.enumerate(MH.VENDOR_ID, MH.PRODUCT_ID):
        raise SystemExit("no maXTouch EVK on this laptop's USB - with the EVK on another laptop use 'record' there "
                         "and 'tx' here")
    chip = TD.chip_info()
    if chip.get("error"):
        raise SystemExit(f"maXTouch: {chip['error']} (another program using the EVK?)")
    if not chip.get("touch_reports_on"):
        raise SystemExit("the maXTouch's T100 touch reports are OFF (RPTEN cleared - an earlier BER run leaves it so): "
                         "the controller would report no touch at all, which would read as 'no touch'. Unplug and "
                         "replug the EVK (restores its defaults), then start again.")
    m = MH.MaxTouchHid()
    try:
        m.load_info()
        t100 = m.object_address(T100, 0)
        chip["tchaux"] = int(m.read_register(t100 + T100_TCHAUX, 1)[0]) if t100 is not None else 0
        chip["report_types"] = {str(k): int(v) for k, v in m._report_id_to_type.items()}
        chip["id"] = {k: int(v) for k, v in vars(m.id_info).items()}
    finally:
        m.close()
    return chip


class Recorder:
    """the controller's messages for the whole recording (touch_drive_rx.T5Reader: T44 / T5 polled read only, each
    message stamped with the host time of its poll); counts touches as they come; messages.csv at the end"""

    def __init__(self, d, chip):
        import touch_drive_rx as TD
        self.d, self.chip = d, chip
        self.r = TD.T5Reader()
        self.ids = set(self.r.touch_ids)
        self.t_start = time.time()
        self.r.start()
        self.seen, self.active, self.downs, self.lifts = 0, set(), 0, 0
        self.banner = (f"maXTouch: recording the controller's messages (T100 touch report IDs {sorted(self.ids)}, "
                       f"TCHAUX 0x{chip['tchaux']:02x})")

    def poll(self):
        """-> one status line, from the messages read since the last call"""
        msgs = self.r.msgs
        n = len(msgs)
        for _, h in msgs[self.seen:n]:
            b = bytes.fromhex(h)
            if len(b) >= 2 and b[0] in self.ids:
                if b[1] & 0x80 and b[0] not in self.active:
                    self.active.add(b[0])
                    self.downs += 1
                elif not b[1] & 0x80 and b[0] in self.active:
                    self.active.discard(b[0])
                    self.lifts += 1
        self.seen = n
        return (f"touch starts {self.downs:4d}  lifts {self.lifts:4d}  {'TOUCH   ' if self.active else 'no touch'}  msgs {n:6d}"
                + (f"  ** reader stopped: {self.r.err} **" if self.r.err else ""))

    def stop(self):
        self.poll()
        t_end = time.time()
        self.r.stop.set()
        self.r.join(2.0)
        with open(os.path.join(self.d, "messages.csv"), "w") as f:
            f.write("host_t,hex\n")
            for t, h in list(self.r.msgs):
                f.write(f"{t:.6f},{h}\n")
        return dict(device="maxtouch", host_t_start=self.t_start, host_t_end=t_end, seconds_recorded=t_end - self.t_start,
                    touch_starts_live=self.downs, lifts_live=self.lifts, messages=len(self.r.msgs),
                    touch_ids=sorted(int(i) for i in self.ids), chip=self.chip, polling=self.r.poll_stats(),
                    reader_error=self.r.err)


# ================================================================ the OnePlus Pad: the kernel's touch events over adb
def adb(a, *args):
    return subprocess.run([ADB] + (["-s", a.serial] if a.serial else []) + list(args), capture_output=True, text=True,
                          errors="replace", timeout=20)


def pad_devices(text):
    """'getevent -lp' -> [dict(path, name, direct, slot (the current multi-touch slot), axes {code: [min, max]})]"""
    devs, cur = [], None
    for ln in text.splitlines():
        if m := re.match(r"add device \d+: (\S+)", ln):
            cur = dict(path=m[1], name="", direct=False, slot=0, axes={})
            devs.append(cur)
        elif cur is None:
            continue
        elif m := re.match(r'\s+name:\s+"(.*)"', ln):
            cur["name"] = m[1]
        elif "INPUT_PROP_DIRECT" in ln:
            cur["direct"] = True
        elif m := re.search(r"(ABS_\w+)\s*: value (-?\d+), min (-?\d+), max (-?\d+)", ln):
            cur["axes"][m[1]] = [int(m[3]), int(m[4])]
            if m[1] == "ABS_MT_SLOT":
                cur["slot"] = int(m[2])
    return devs


def pad_power(a):
    """-> (wakefulness or None, stay-on or None, screen-off timeout [s] or None), read only (dumpsys power)"""
    try:
        s = adb(a, "shell", "dumpsys", "power").stdout
    except (OSError, subprocess.SubprocessError):
        return None, None, None
    w, st, to = (re.search(p, s) for p in (r"mWakefulness=(\w+)", r"mStayOn=(\w+)", r"mScreenOffTimeoutSetting=(\d+)"))
    return (w[1] if w else None, (st[1] == "true") if st else None, int(to[1]) / 1e3 if to else None)


def pad_check(a, total):
    """the Pad is on adb, its touchscreen is among the input devices adb may read, and its screen is on;
    -> what goes into meta.json (read only: getevent -lp, getprop, dumpsys power)"""
    if not shutil.which(ADB):
        raise SystemExit("adb is not installed on this laptop - with the Pad on another laptop use 'record --device pad' "
                         "there and 'tx --device pad' here")
    r = adb(a, "get-state")
    if r.stdout.strip() != "device":
        raise SystemExit("no Android device on adb (" + (r.stderr.strip() or r.stdout.strip() or "adb get-state")
                         + ") - more than one device: --serial")
    devs = pad_devices(adb(a, "shell", "getevent", "-lp").stdout)
    touch = [x for x in devs if x["direct"] and "ABS_MT_POSITION_X" in x["axes"] and "ABS_MT_TRACKING_ID" in x["axes"]]
    if not touch:
        raise SystemExit("adb shell sees no multi-touch screen among the Pad's input devices (getevent -lp gave: "
                         + (", ".join(x["name"] for x in devs) or "nothing") + ")")
    wake, stay, timeout = pad_power(a)
    if wake is not None and wake != "Awake":
        raise SystemExit(f"the Pad's screen is OFF ({wake}): its touch controller reports nothing then, which would read as "
                         "'no touch'. Switch the screen on and unlock it, then start again.")
    if wake is None:
        print("  ! could not read the Pad's screen state (dumpsys power) - make sure the screen is on and stays on")
    if stay is False and timeout is not None and timeout < total + 5:
        print(f"  ! the Pad's screen switches off after {timeout:g} s without a touch and this recording runs {total:g} s: "
              "a section without a touch may end with the screen off (Developer options > Stay awake, or a longer "
              "screen timeout)")
    return dict(serial=adb(a, "get-serialno").stdout.strip(), model=adb(a, "shell", "getprop", "ro.product.model").stdout.strip(),
                touch=touch, devices={x["path"]: x["name"] for x in devs}, wakefulness_at_start=wake, stay_on=stay,
                screen_off_timeout_s=timeout)


class PadRecorder:
    """'adb shell getevent -lt' for the whole recording (getevent writes unbuffered: every line comes as it happens);
    each line is stamped with the host time of its arrival -> pad_getevent.txt; counts touches as they come"""

    def __init__(self, d, a, info):
        self.a, self.info = a, info
        self.touch = {x["path"] for x in info["touch"]}
        self.need = len(info["devices"])
        self.lines = self.reports = self.downs = self.lifts = self.active = 0
        self.off_min, self.err, self.ready = None, None, threading.Event()
        self.f = open(os.path.join(d, PAD_FILE), "w")
        self.p = subprocess.Popen([ADB] + (["-s", a.serial] if a.serial else []) + ["shell", "getevent", "-lt"],
                                  stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                  bufsize=1, errors="replace")
        self.th = threading.Thread(target=self._read, daemon=True)
        self.th.start()
        if not self.ready.wait(10.0):           # getevent lists every input device first, then listens
            self._end()
            raise SystemExit(f"getevent on the Pad did not list its {self.need} input devices within 10 s (adb shell hung?)")
        self.t_start = time.time()
        t = info["touch"][0]
        self.banner = (f"{info.get('model') or 'Pad'}: recording the kernel's touch events of '{t['name']}' ({t['path']}; "
                       f"getevent over adb, no root; screen {info.get('wakefulness_at_start') or 'state unknown'})")

    def _read(self):
        seen = 0
        try:
            for ln in self.p.stdout:
                th = time.time()
                self.f.write(f"{th:.6f} {ln.rstrip()}\n")
                self.lines += 1
                if ln.startswith("add device"):
                    seen += 1
                    if seen >= self.need:
                        self.ready.set()
                    continue
                m = PAD_LINE.match(ln)
                if not m or m[2] not in self.touch:
                    continue
                if m[4] == "ABS_MT_TRACKING_ID":
                    if m[5] == "ffffffff":
                        self.lifts += 1
                        self.active = max(self.active - 1, 0)
                    else:
                        self.downs += 1
                        self.active += 1
                elif m[4] == "ABS_MT_POSITION_X" and not self.active:
                    self.active = 1             # a finger that was down before the recording
                elif m[4] == "SYN_REPORT":
                    self.reports += 1
                    off = th - float(m[1])
                    if self.off_min is None or off < self.off_min:
                        self.off_min = off
        except Exception as e:                  # noqa: BLE001  (kept for meta.json; the recording ends there)
            self.err = str(e)

    def poll(self):
        return (f"touch starts {self.downs:4d}  lifts {self.lifts:4d}  {'TOUCH   ' if self.active else 'no touch'}  "
                f"reports {self.reports:6d}" + ("  ** getevent ended **" if self.p.poll() is not None else ""))

    def _end(self):
        self.p.terminate()
        try:
            self.p.wait(3)
        except subprocess.TimeoutExpired:
            self.p.kill()
        self.th.join(3)                         # reads what adb had already delivered
        self.f.close()

    def stop(self):
        alive, t_end = self.p.poll() is None, time.time()
        self._end()
        wake = pad_power(self.a)[0]
        if not alive:
            print("\n  ! getevent ended before the recording did (cable / adb?): nothing was recorded after that")
        if wake is not None and wake != "Awake":
            print(f"\n  ! the Pad's screen is {wake} now: it went off during the recording - 'no touch' after that is not a result")
        return dict(device="pad", host_t_start=self.t_start, host_t_end=t_end, seconds_recorded=t_end - self.t_start,
                    touch_starts_live=self.downs, lifts_live=self.lifts, lines=self.lines, reports=self.reports,
                    clock_offset_live_s=self.off_min, getevent_alive_at_end=alive, wakefulness_at_end=wake,
                    reader_error=self.err, pad=self.info)


def screen_check(a, total):
    """the screen of --device is there and reports touches; -> what its recorder needs (read only)"""
    return pad_check(a, total) if a.device == "pad" else mxt_check()


def make_recorder(d, a, info):
    return PadRecorder(d, a, info) if a.device == "pad" else Recorder(d, info)


def write_meta(d, a, rec, mode, tx=None):
    meta = dict(kind="hold", mode=mode, label=a.label, levels=list(a.levels), section_s=a.section, repeat=a.repeat,
                carrier_asked_hz=a.carrier, note=a.note, created=datetime.datetime.now().isoformat(timespec="seconds"), **rec)
    if tx:
        meta["tx"] = tx
    json.dump(meta, open(os.path.join(d, "meta.json"), "w"), indent=1)
    return meta


def tx_log(a, info, sched, cw, extra=None):
    return dict(kind="hold_tx", label=a.label, levels=list(a.levels), section_s=a.section, repeat=a.repeat, dry=bool(a.dry),
                screen=a.device, carrier_asked_hz=a.carrier, current_ma=a.current_ma, firmware=info["line"], cw=cw, schedule=sched,
                note=a.note, **(extra or {}))


def run(a):
    """board + screen (maXTouch EVK / Pad) on this laptop: recording first, then the levels, carrier off, recording off"""
    chip = screen_check(a, len(sequence(a)) * a.section + a.delay + POST_S)
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(1))
    dev, info = open_board(a)
    print(f"Transmitter: {info['line']}")
    d = TE.run_dir(f"hold_{a.label}_{tag(a)}")
    sched, cw = [], None
    try:
        r = make_recorder(d, a, chip)
    except BaseException:
        board_off(dev, a.dry)
        raise
    print(r.banner)
    try:
        countdown(a.delay, f"recording; finger on the screen NOW; {sequence(a)[0]} on")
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
    print(f"next:  python touch_event_hold.py compare '{os.path.relpath(d, HERE)}'   (or every hold_{a.label}_* together)")


def tx(a):
    """board only: the levels; the screen laptop's 'record' is already running"""
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(1))
    os.makedirs(TE.OUT, exist_ok=True)
    path = os.path.join(TE.OUT, f"hold_tx_{a.label}_{tag(a)}_{datetime.datetime.now():%Y%m%d_%H%M%S}.json")
    dev, info = open_board(a)
    print(f"Transmitter: {info['line']}\n  ('record' with the same --levels / --section / --repeat must be running on the "
          f"{SCREEN[a.device]} laptop)")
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
    print(f"carrier off.  board log: {os.path.relpath(path, HERE)}  - copy it to the {SCREEN[a.device]} laptop's "
          f"{os.path.relpath(TE.OUT, HERE)}/ for 'compare'")


def record(a):
    """screen only (maXTouch EVK / Pad): start FIRST; runs for the whole sequence + --lead"""
    total = len(sequence(a)) * a.section + a.lead
    chip = screen_check(a, total)
    d = TE.run_dir(f"hold_{a.label}_{tag(a)}")
    try:
        r = make_recorder(d, a, chip)
    except BaseException:
        if not [f for f in os.listdir(d) if os.path.getsize(os.path.join(d, f))]:
            shutil.rmtree(d)                    # no screen after all: no empty recording folder left
        raise
    print(r.banner)
    print(f"recording {total:g} s ({' '.join(sequence(a))}, {a.section:g} s each, + {a.lead:g} s lead). Finger on the "
          f"screen NOW (after this line), then START on the board laptop (within {a.lead:g} s):\n"
          f"      python touch_event_hold.py tx --levels {','.join(a.levels)} --section {a.section:g}"
          + (f" --repeat {a.repeat}" if a.repeat > 1 else "")
          + (f" --carrier {a.carrier:g}" if a.carrier != CARRIER else "") + f" --current-ma <mA> --label {a.label}")
    try:
        while (e := time.time() - r.t_start) < total:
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
def read_messages(d):
    rows = []
    with open(os.path.join(d, "messages.csv")) as f:
        for ln in f:
            if ln.startswith("host_t") or not ln.strip():
                continue
            t, h = ln.strip().split(",")
            rows.append((float(t), h))
    return rows


def t100_events(rows, touch_ids, tchaux):
    """controller messages -> (the event table of touch_event_ber: one row per touch message, DOWN / POINTER_DOWN /
    MOVE / UP / POINTER_UP with npointers as there - or None without any touch message; [(host t, report ID)] of
    every other message). A touch report ID is down while its messages carry DETECT (status bit 7); one whose first
    message is not a DOWN event was already down when the recording started (-> MOVE, not a touch start)."""
    ids, active, seen, out, other = set(touch_ids), set(), set(), [], []
    aux, k = {}, 6
    for bit, name in ((AUX_VECT, "orientation"), (AUX_AMPL, "pressure"), (AUX_AREA, "major")):
        if tchaux & bit:
            aux[name], k = k, k + 1
    last_t, j = None, 0
    for t, h in rows:
        b = bytes.fromhex(h)
        j = j + 1 if t == last_t else 0
        last_t = t
        te = t + 1e-6 * j                       # the messages of one poll share its time: keep their order
        if not b:
            continue
        if b[0] not in ids:
            other.append((te, b[0]))
            continue
        if len(b) < 6:
            continue
        r, det, evt = b[0], bool(b[1] & 0x80), b[1] & 0x0F
        if det:
            if r not in active:
                active.add(r)
                n = len(active)
                act = ("DOWN" if n == 1 else "POINTER_DOWN") if (evt in EV_DOWN or r in seen) else "MOVE"
            else:
                n, act = len(active), "MOVE"
        elif r in active:
            n = len(active)
            active.discard(r)
            act = "UP" if n == 1 else "POINTER_UP"
        else:
            continue
        seen.add(r)
        v = {nm: float(b[i]) if i < len(b) else np.nan for nm, i in aux.items()}
        out.append((te, act, n, r, float(b[2] | b[3] << 8), float(b[4] | b[5] << 8),
                    v.get("pressure", np.nan), v.get("major", np.nan), v.get("orientation", np.nan)))
    if not out:
        return None, other
    a = np.array(out, dtype=object)
    nan = np.full(len(a), np.nan)
    ev = dict(t=a[:, 0].astype(float), action=a[:, 1].astype(str), action_id=a[:, 3].astype(int), npointers=a[:, 2].astype(int),
              id=a[:, 3].astype(int), x=a[:, 4].astype(float), y=a[:, 5].astype(float), pressure=a[:, 6].astype(float),
              major=a[:, 7].astype(float), orientation=a[:, 8].astype(float), size=nan, minor=nan, tool_major=nan,
              tool_minor=nan, tool=nan)
    return ev, other


def read_pad(d):
    rows = []
    with open(os.path.join(d, PAD_FILE), errors="replace") as f:
        for ln in f:
            h, _, rest = ln.partition(" ")
            try:
                rows.append((float(h), rest.rstrip("\n")))
            except ValueError:
                continue
    return rows


def pad_events(rows, touch, names):
    """getevent lines [(host arrival time, line)] of a recording (multi-touch protocol B) -> (the event table of
    t100_events - one row per touched slot per SYN_REPORT, in HOST time - or None without any touch report;
    [(host t, what)] of every other input event; dict about the clock).
    Clock: the events carry the Pad's monotonic time; host time = that + the smallest (arrival - event time) of the
    recording, i.e. the fastest line sets the offset (it is late by adb's shortest delay, a few ms).
    A slot that sends values without a tracking ID first was down before the recording started: MOVE rows from its
    first report (down from the start, no touch start). touch: [dict(path, slot = current slot at the start)]."""
    P = [(h, float(m[1]), m[2], m[3], m[4], m[5]) for h, m in ((h, PAD_LINE.match(ln)) for h, ln in rows) if m]
    if not P:
        return None, [], dict(offset_s=None, lines=0)
    lat = np.array([h - td for h, td, *_ in P])
    off = float(lat.min())
    lat = (lat - off) * 1e3
    clock = dict(offset_s=off, lines=len(P), latency_ms_median=float(np.median(lat)), latency_ms_p99=float(np.percentile(lat, 99)),
                 latency_ms_max=float(lat.max()))
    st = {x["path"]: dict(slot=int(x.get("slot", 0)), slots={}) for x in touch}
    out, other, gone, npid = [], [], [], 0

    def new(fresh):
        nonlocal npid
        npid += 1
        return dict(id=npid, fresh=fresh, x=np.nan, y=np.nan, major=np.nan, pressure=np.nan, width=np.nan)

    def row(t, act, n, p):
        out.append((t, act, n, p["id"], p["x"], p["y"], p["pressure"], p["major"], p["width"]))
    for _, td, dev, typ, code, val in P:
        t, s = td + off, st.get(dev)
        if s is None:                           # pen, keys, touchpad, ...
            if typ != "EV_SYN":
                other.append((t, names.get(dev) or dev))
            continue
        slots = s["slots"]
        if typ == "EV_ABS":
            try:
                v = int(val, 16)
            except ValueError:                  # a labelled value (tool type)
                continue
            if code == "ABS_MT_SLOT":
                s["slot"] = v
            elif code == "ABS_MT_TRACKING_ID":
                if s["slot"] in slots:          # lifted (or a new ID with no lift in between: the old touch ended)
                    gone.append(slots.pop(s["slot"]))
                if v != 0xFFFFFFFF:
                    slots[s["slot"]] = new(True)
            elif code in MT_KEYS:
                if s["slot"] not in slots:
                    slots[s["slot"]] = new(False)
                slots[s["slot"]][MT_KEYS[code]] = float(v)
        elif typ == "EV_KEY":
            if code not in TOUCH_BTNS:
                other.append((t, f"{names.get(dev) or dev} {code}"))
        elif typ == "EV_SYN" and code == "SYN_REPORT":
            n = sum(len(q["slots"]) for q in st.values())
            for p in gone:
                row(t, "UP" if n == 0 else "POINTER_UP", n + 1, p)
            for p in slots.values():
                row(t, ("DOWN" if n == 1 else "POINTER_DOWN") if p["fresh"] else "MOVE", n, p)
                p["fresh"] = False
            gone = []
    if not out:
        return None, other, clock
    a = np.array(out, dtype=object)
    ev = dict(t=a[:, 0].astype(float), action=a[:, 1].astype(str), action_id=a[:, 3].astype(int), npointers=a[:, 2].astype(int),
              id=a[:, 3].astype(int), x=a[:, 4].astype(float), y=a[:, 5].astype(float), pressure=a[:, 6].astype(float),
              major=a[:, 7].astype(float), width=a[:, 8].astype(float))
    return ev, other, clock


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
    """-> dict(name, meta, ev or None, other, w0 (host time of the window start), n (grid length), sections, warn)"""
    meta = json.load(open(os.path.join(d, "meta.json")))
    chip, device = meta.get("chip") or {}, meta.get("device", "maxtouch")
    h0, dur = float(meta["host_t_start"]), float(meta["seconds_recorded"])
    if device == "pad":
        pad = meta.get("pad") or {}
        ev, other, clock = pad_events(read_pad(d), pad.get("touch") or [], pad.get("devices") or {})
    else:
        ev, other = t100_events(read_messages(d), meta.get("touch_ids") or [], int(chip.get("tchaux") or 0))
        clock = None
    rec = dict(name=os.path.basename(d), dir=d, meta=meta, ev=ev, other=other, w0=h0, n=int(dur / DT), warn=[],
               device=device, clock=clock, types={int(k): v for k, v in (chip.get("report_types") or {}).items()})
    if device == "pad":
        if not (meta.get("pad") or {}).get("touch"):
            rec["warn"].append("no touchscreen input device in meta.json: no event can count as a touch")
        if meta.get("getevent_alive_at_end") is False:
            rec["warn"].append("getevent had ended before the recording did: nothing after its last line")
        if meta.get("wakefulness_at_end") not in (None, "Awake"):
            rec["warn"].append(f"the Pad's screen was {meta['wakefulness_at_end']} at the end: it went off during the "
                               "recording, 'no touch' after that is not a result")
        if clock.get("latency_ms_median", 0) > 200:
            rec["warn"].append(f"adb delivered the events late (median {clock['latency_ms_median']:.0f} ms after the fastest "
                               "line): the sections rest on that fastest line")
    elif not meta.get("touch_ids"):
        rec["warn"].append("no T100 touch report IDs in meta.json: no message can count as a touch")
    if meta.get("reader_error"):
        rec["warn"].append(f"the message reader stopped during the recording ({meta['reader_error']}): nothing after that")
    pol = meta.get("polling") or {}
    if pol.get("gap_ms_max", 0) > 200:
        rec["warn"].append(f"polling gaps up to {pol['gap_ms_max']:.0f} ms (p99 {pol.get('gap_ms_p99', 0):.0f} ms)")
    # sections in window seconds; everything outside the board's schedule is 'off'
    lg, src = find_tx(meta, txlogs)
    T = rec["n"] * DT
    secs = []
    if lg:
        if lg.get("dry"):
            rec["warn"].append("DRY RUN on the board: nothing was injected in any section")
        rec["carrier_hz"] = lg.get("carrier_asked_hz")
        if device == "pad" and rec["carrier_hz"] and abs(rec["carrier_hz"] - CARRIER) < 1e3:
            rec["warn"].append(f"the board sent {rec['carrier_hz'] / 1e3:.1f} kHz, the maXTouch carrier ('tx' without --device "
                               f"pad?): the Pad answers most near {CARRIERS['pad'] / 1e3:g} kHz and dips at ~160 kHz")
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
    """-> dict of per-10-ms arrays: pointers (held), downs, lifts, reports (counts), major / pressure (sum, count),
    jitter (summed path of the first pointer), other (controller messages that are not touch reports)"""
    n, ev = rec["n"], rec["ev"]
    z = lambda: np.zeros(n)                     # noqa: E731
    g = dict(pointers=z(), downs=z(), lifts=z(), reports=z(), major_s=z(), major_c=z(), pressure_s=z(), pressure_c=z(),
             width_s=z(), width_c=z(), jitter=z(), other=z())
    if rec.get("other"):
        ko = np.floor((np.array([t for t, _ in rec["other"]]) - rec["w0"]) / DT).astype(int)
        g["other"] = np.bincount(ko[(ko >= 0) & (ko < n)], minlength=n).astype(float)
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
    f0 = t == t[0]                                             # state before the first report in the window
    before = after[f0][-1] - np.isin(act[f0], DOWNS).sum() + np.isin(act[f0], UPS).sum()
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
    for key in ("major", "pressure", "width"):
        if key not in ev:
            continue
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
                major=mean("major"), pressure=mean("pressure"), width=mean("width"),
                jitter=float(g["jitter"][sl].sum()) / t_touch if t_touch else np.nan,
                other=60 * float(g["other"][sl].sum()) / secs)


def mwu(x, y):
    x, y = np.asarray(x, float), np.asarray(y, float)
    x, y = x[np.isfinite(x)], y[np.isfinite(y)]
    if len(x) < 2 or len(y) < 2:
        return np.nan
    if np.ptp(np.r_[x, y]) == 0:
        return 1.0
    from scipy.stats import mannwhitneyu
    return float(mannwhitneyu(x, y, alternative="two-sided").pvalue)


def fmt(v):
    if not np.isfinite(v):
        return "-"
    av = abs(v)
    return f"{v:.0f}" if av >= 1000 else f"{v:.1f}" if av >= 10 else f"{v:.2f}"


def analyse(recs, block, guard):
    """-> result dict; also prints the report"""
    L, G = int(round(block / DT)), int(round(guard / DT))
    rows = []
    device = recs[0].get("device", "maxtouch")
    mets, cols = (METRICS_PAD, COLS["pad"]) if device == "pad" else (METRICS, COLS["maxtouch"])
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
          + " ".join(f"{h:>{wd}s}" for _, h, wd in cols))
    for r in recs:
        for q in (q for q in rows if q["recording"] == r["name"]):
            w = q["whole"]
            span = f"{q['start_s']:5.1f}-{q['end_s']:5.1f}"
            if w is None:
                print(f"  {r['name'][-40:]:40s} {q['section']:2d} {q['level']:5s} {span:>11s}   (too short after the guards)")
                continue
            print(f"  {r['name'][-40:]:40s} {q['section']:2d} {q['level']:5s} {span:>11s} {w['touching']:8.1f}% {q['touch_starts']:7d} "
                  f"{q['lifts']:6d} {w['multi']:6.1f}% " + " ".join(f"{fmt(w[k]):>{wd}s}" for k, _, wd in cols))
        cnt = {}
        for _, rid in r["other"]:
            ty = rid if device == "pad" else r["types"].get(rid)        # Pad: the input device's name
            cnt[ty] = cnt.get(ty, 0) + 1
        r["other_by_object"] = {(ty if device == "pad" else OBJ_NAMES.get(ty, f"T{ty}" if ty is not None else "unknown report ID")): c
                                for ty, c in sorted(cnt.items(), key=lambda kv: -kv[1])}
        info = [f"sections from: {r['tx_source'] or '-'}",
                ("other input events: " if device == "pad" else "other controller messages: ")
                + (", ".join(f"{k} x{c}" for k, c in r["other_by_object"].items()) or "none")]
        if device == "pad":
            ck, pad = r["clock"], r["meta"].get("pad") or {}
            info.insert(0, f"{pad.get('model') or 'Pad'}, carrier asked {(r.get('carrier_hz') or 0) / 1e3:.1f} kHz" if r.get("carrier_hz")
                        else f"{pad.get('model') or 'Pad'}")
            info.insert(2, f"Pad clock placed by the fastest of {ck['lines']} lines (median {ck['latency_ms_median']:.0f} ms, "
                           f"p99 {ck['latency_ms_p99']:.0f} ms behind it)" if ck.get("lines") else "no event at all (no clock needed)")
        if r["meta"].get("note"):
            info.append("note: " + r["meta"]["note"])
        print("    " + "; ".join(info))
        for wmsg in r["warn"]:
            print(f"    ! {wmsg}")

    res = dict(block_s=block, guard_s=guard, device=device, sections=rows, comparisons={},
               recordings=[dict(name=r["name"], tx_source=r["tx_source"], warn=r["warn"], note=r["meta"].get("note"),
                                seconds=r["n"] * DT, other_by_object=r["other_by_object"], carrier_hz=r.get("carrier_hz"),
                                clock=r.get("clock")) for r in recs])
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
    nr, ncol = len(recs), 5
    mets = METRICS_PAD if recs[0].get("device") == "pad" else METRICS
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
    what = "OnePlus Pad touch events (adb getevent)" if recs[0].get("device") == "pad" else "Touch reports"
    fig.suptitle(f"{what} with the level held (shading = section level). Below: one dot = one {block:g} s block, bar = mean",
                 fontsize=9.5, color=INK, x=0.06, ha="left", y=1 - 0.2 / H, va="top")
    fig.savefig(path, dpi=140, facecolor=SURF)
    plt.close(fig)


def compare(a):
    dirs = sorted({d for p in a.what for d in glob.glob(p) if os.path.isdir(d) and os.path.exists(os.path.join(d, "meta.json"))
                   and any(os.path.exists(os.path.join(d, f)) for f in ("messages.csv", PAD_FILE))})
    if not dirs:
        raise SystemExit("no hold recording among these (give data_touchevents/hold_<label>_* - quote the pattern)")
    txlogs = sorted(set(glob.glob(os.path.join(TE.OUT, "hold_tx_*.json"))
                        + [p for g in (a.tx or []) for p in glob.glob(g)]
                        + [p for d in dirs for p in glob.glob(os.path.join(os.path.dirname(d), "hold_tx_*.json"))]
                        + [p for d in dirs for p in glob.glob(os.path.join(d, "hold_tx_*.json"))]))     # copied into the recording folder
    recs = [load_recording(d, txlogs) for d in dirs]
    if len({r["device"] for r in recs}) > 1:
        raise SystemExit("recordings of different screens among these - compare each screen by itself:\n"
                         + "\n".join(f"  {SCREEN.get(r['device'], r['device']):9s} {r['name']}" for r in recs))
    res = analyse(recs, a.block, a.guard)
    out = a.out or os.path.join(TE.OUT, f"hold_compare_{datetime.datetime.now():%Y%m%d_%H%M%S}")
    os.makedirs(out, exist_ok=True)
    res["folders"] = [os.path.relpath(d, HERE) for d in dirs]
    json.dump(res, open(os.path.join(out, "compare_result.json"), "w"), indent=1, default=float)
    figure(os.path.join(out, "compare.png"), recs, a.block)
    print(f"\nsaved {os.path.relpath(out, HERE)}/ (compare.png, compare_result.json)")
    return res


# ================================================================ synth: made-up recordings (no hardware)
SYN_IDS = list(range(20, 30))                   # made-up T100 touch report IDs (T100 screen status / reserved = 18, 19)
SYN_TYPES = {6: 6, 18: 100, 19: 100, 33: 72} | {i: 100 for i in SYN_IDS}
SYN_TCHAUX = AUX_AMPL | AUX_AREA


def synth_messages(rng, h0, seconds, effect_at, rate=100.0, rest=True):
    """made-up controller messages [(host t, hex)]: a finger put down 0.3 s in (rest=True) and resting, T100 touch
    messages at `rate` (x, y, amplitude, area), a T6 status now and then. effect_at(s) True = the made-up carrier
    effect s seconds into the recording: the touch drops ~40 times a minute for 0.2-1 s, the area grows 10 % and
    T72 (noise suppression) reports about once a second"""
    out = []

    def msg(t, *b):
        out.append((round(t, 6), bytes(b).hex()))
    t, down, up_until, first = h0 + 0.3, False, 0.0, True
    while t < h0 + seconds - 0.2:
        eff = effect_at(t - h0)
        if rng.random() < 0.05 / rate:
            msg(t, 6, 0x00)
        if eff and rng.random() < 1.0 / rate:
            msg(t, 33, 0x01, rng.integers(0, 255))
        if rest:
            gone = t < up_until or (eff and rng.random() < 40 / 60 / rate)
            if gone and t >= up_until:
                up_until = t + rng.uniform(0.2, 1.0)
            x, y = int(500 + rng.normal(0, 1.0)), int(900 + rng.normal(0, 1.0))
            amp, area = int(60 + rng.normal(0, 3)), int(round(40 * (1.1 if eff else 1.0) + rng.normal(0, 2)))
            if gone and down:
                msg(t, SYN_IDS[0], 0x05, x & 255, x >> 8, y & 255, y >> 8, amp, area)
                down = False
            elif not gone:
                st = 0x80 | (0x04 if not down else 0x01)
                msg(t, SYN_IDS[0], st, x & 255, x >> 8, y & 255, y >> 8, amp, area)
                down = True
        t += 1 / rate
    if down:
        msg(t, SYN_IDS[0], 0x05, 0xF4, 0x01, 0x84, 0x03, 60, 40)
    return out


# the OnePlus Pad's own 'getevent -lp' (OPD2203, 2026-11-30), the three devices with touch-like events
SYN_PAD_LP = """add device 1: /dev/input/event6
  name:     "touchpanel_pen"
  events:
    KEY (0001): BTN_DIGI              BTN_TOUCH             BTN_STYLUS            BTN_STYLUS2
    ABS (0003): ABS_X                 : value 0, min 0, max 19999, fuzz 0, flat 0, resolution 0
                ABS_Y                 : value 0, min 0, max 27999, fuzz 0, flat 0, resolution 0
                ABS_PRESSURE          : value 0, min 0, max 4095, fuzz 0, flat 0, resolution 0
  input props:
    INPUT_PROP_DIRECT
add device 2: /dev/input/event4
  name:     "touchpanel"
  events:
    KEY (0001): KEY_F4                BTN_TOOL_FINGER       BTN_TOUCH
    ABS (0003): ABS_PROFILE           : value 410, min 0, max 1000000, fuzz 0, flat 0, resolution 0
                ABS_MT_SLOT           : value 0, min 0, max 9, fuzz 0, flat 0, resolution 0
                ABS_MT_TOUCH_MAJOR    : value 0, min 0, max 255, fuzz 0, flat 0, resolution 0
                ABS_MT_WIDTH_MAJOR    : value 0, min 0, max 0, fuzz 0, flat 0, resolution 0
                ABS_MT_POSITION_X     : value 0, min 0, max 19999, fuzz 0, flat 0, resolution 0
                ABS_MT_POSITION_Y     : value 0, min 0, max 27999, fuzz 0, flat 0, resolution 0
                ABS_MT_TOOL_TYPE      : value 0, min 0, max 0, fuzz 0, flat 0, resolution 0
                ABS_MT_TRACKING_ID    : value 0, min 0, max 65535, fuzz 0, flat 0, resolution 0
                ABS_MT_PRESSURE       : value 0, min 0, max 0, fuzz 0, flat 0, resolution 0
  input props:
    INPUT_PROP_DIRECT
add device 3: /dev/input/event8
  name:     "OPPO Smart Touchpad"
  events:
    KEY (0001): BTN_MOUSE             BTN_TOOL_FINGER       BTN_TOUCH             BTN_TOOL_DOUBLETAP
    ABS (0003): ABS_X                 : value 0, min 0, max 2459, fuzz 0, flat 0, resolution 32
                ABS_MT_SLOT           : value 0, min 0, max 3, fuzz 0, flat 0, resolution 0
                ABS_MT_POSITION_X     : value 0, min 0, max 2459, fuzz 0, flat 0, resolution 32
                ABS_MT_POSITION_Y     : value 0, min 0, max 1253, fuzz 0, flat 0, resolution 31
                ABS_MT_TRACKING_ID    : value 0, min 0, max 65535, fuzz 0, flat 0, resolution 0
  input props:
    INPUT_PROP_POINTER
    INPUT_PROP_BUTTONPAD
"""
SYN_TP, SYN_PEN = "/dev/input/event4", "/dev/input/event6"
SYN_PAD_CLOCK = 3553700.25                      # the made-up Pad's monotonic clock at the recording's start


def ge_line(td, dev, typ, code, val):
    """one line as 'getevent -lt' prints it"""
    return f"[{td:15.6f}] {dev}: {typ:<12s} {code:<20s} {val if isinstance(val, str) else f'{val & 0xffffffff:08x}'}"


def synth_pad_lines(rng, h0, seconds, effect_at, rate=120.0, rest=True):
    """made-up pad_getevent.txt [(host arrival time, getevent line)]: the device list, then a finger put down 0.3 s in
    (rest=True) and resting, a multi-touch report at `rate` (x, y, touch major, width major). The Pad's clock is
    unrelated to the host's; every report arrives 2 ms + a random delay later. effect_at(s) True = the made-up carrier
    effect: the touch drops ~40 times a minute for 0.2-1 s, the touch major grows 10 % and the pen device reports
    about once a second"""
    out = [(h0 - 0.01, ln) for ln in SYN_PAD_LP.splitlines() if ln.startswith("add device") or ln.lstrip().startswith("name:")]
    if not rest:
        return out
    t, tid, down, up_until = 0.3, 100, False, 0.0
    while t < seconds - 0.2:
        td, h = SYN_PAD_CLOCK + t, h0 + t + 0.002 + rng.exponential(0.003)

        def put(typ, code, val, dev=SYN_TP):
            out.append((h, ge_line(td, dev, typ, code, val)))
        eff = effect_at(t)
        if eff and rng.random() < 1.0 / rate:
            put("EV_ABS", "ABS_X", int(rng.integers(0, 19999)), SYN_PEN)
            put("EV_SYN", "SYN_REPORT", 0, SYN_PEN)
        gone = t < up_until or (eff and rng.random() < 40 / 60 / rate)
        if gone and t >= up_until:
            up_until = t + rng.uniform(0.2, 1.0)
        if gone and down:
            put("EV_ABS", "ABS_MT_TRACKING_ID", 0xFFFFFFFF)
            put("EV_KEY", "BTN_TOUCH", "UP")
            put("EV_KEY", "BTN_TOOL_FINGER", "UP")
            put("EV_SYN", "SYN_REPORT", 0)
            down = False
        elif not gone:
            if not down:
                tid += 1
                put("EV_ABS", "ABS_MT_TRACKING_ID", tid)
            put("EV_ABS", "ABS_MT_POSITION_X", int(9000 + rng.normal(0, 8)))
            put("EV_ABS", "ABS_MT_POSITION_Y", int(15000 + rng.normal(0, 8)))
            put("EV_ABS", "ABS_MT_TOUCH_MAJOR", int(round(40 * (1.1 if eff else 1.0) + rng.normal(0, 2))))
            put("EV_ABS", "ABS_MT_WIDTH_MAJOR", int(round(12 + rng.normal(0, 1))))
            if not down:
                put("EV_KEY", "BTN_TOUCH", "DOWN")
                put("EV_KEY", "BTN_TOOL_FINGER", "DOWN")
            put("EV_SYN", "SYN_REPORT", 0)
            down = True
        t += 1 / rate
    return out


STANDIN_ADB = r'''#!/usr/bin/env python3
# stand-in for adb (touch_event_hold.py synth): answers the few calls of --device pad like a Pad with one finger tap
import os, sys, time
here = os.path.dirname(os.path.abspath(__file__))
a = sys.argv[1:]
if a[:1] == ["-s"]:
    a = a[2:]
LP = open(os.path.join(here, "lp.txt")).read()
if a == ["get-state"]:
    print("device")
elif a == ["get-serialno"]:
    print("STANDIN")
elif a == ["shell", "getprop", "ro.product.model"]:
    print("STAND-IN PAD")
elif a == ["shell", "dumpsys", "power"]:
    print("  mWakefulness=" + open(os.path.join(here, "wake.txt")).read().strip() + "\n  mStayOn=true\n  mScreenOffTimeoutSetting=1800000")
elif a == ["shell", "getevent", "-lp"]:
    print(LP, end="")
elif a == ["shell", "getevent", "-lt"]:
    for ln in LP.splitlines():
        if ln.startswith("add device") or ln.lstrip().startswith("name:"):
            print(ln, flush=True)

    def ev(typ, code, val, dev="/dev/input/event4"):
        print(f"[{time.monotonic() + 3141592.0:15.6f}] {dev}: {typ:<12s} {code:<20s} {val}", flush=True)
    time.sleep(0.3)
    ev("EV_ABS", "ABS_MT_TRACKING_ID", "0000002a")
    for i in range(100):                        # 1 s of reports at 100 Hz
        ev("EV_ABS", "ABS_MT_POSITION_X", f"{9000 + i % 7:08x}")
        ev("EV_ABS", "ABS_MT_TOUCH_MAJOR", f"{40 + i % 3:08x}")
        if i == 0:
            ev("EV_KEY", "BTN_TOUCH", "DOWN")
        ev("EV_SYN", "SYN_REPORT", "00000000")
        time.sleep(0.01)
    ev("EV_ABS", "ABS_MT_TRACKING_ID", "ffffffff")
    ev("EV_KEY", "BTN_TOUCH", "UP")
    ev("EV_SYN", "SYN_REPORT", "00000000")
    time.sleep(3600)
else:
    sys.exit("stand-in adb: unexpected call " + " ".join(a))
'''


def synth(a):
    import tempfile
    rng = np.random.default_rng(20261130)
    root = tempfile.mkdtemp(prefix="hold_synth_")
    H0 = 1796000000.0                           # made-up host wall clock

    def make(name, levels, section, effect_lv, lead=0.0, rest=True, txfile=False, wall_skew=0.0, device="maxtouch"):
        """one made-up recording; the board's sequence starts `lead` s into it. effect_lv = the levels with an effect.
        txfile: the board log as a separate hold_tx file (two-laptop mode), its wall clock off by wall_skew s.
        device 'pad': a made-up Pad's getevent lines instead of the maXTouch's messages"""
        d = os.path.join(root, name)
        os.makedirs(d)
        sched = [[lv, H0 + lead + i * section, H0 + lead + (i + 1) * section] for i, lv in enumerate(levels)]
        secs = lead + len(levels) * section + (1.0 if not txfile else 20.0)

        def eff(s):
            j = int((s - lead) // section)
            return s >= lead and j < len(levels) and levels[j] in effect_lv
        lg = dict(kind="hold_tx", levels=levels, section_s=section, repeat=1, dry=False, schedule=sched)
        meta = dict(kind="hold", mode="record" if txfile else "run", levels=levels, section_s=section, label="synth",
                    seconds_recorded=secs, host_t_start=H0, note="MADE-UP")
        if device == "pad":
            with open(os.path.join(d, PAD_FILE), "w") as f:
                for t, ln in synth_pad_lines(rng, H0, secs, eff, rest=rest):
                    f.write(f"{t:.6f} {ln}\n")
            devs = pad_devices(SYN_PAD_LP)
            lg["carrier_asked_hz"] = CARRIERS["pad"]
            meta.update(device="pad", getevent_alive_at_end=True, wakefulness_at_end="Awake",
                        pad=dict(model="MADE-UP PAD", touch=[x for x in devs if x["name"] == "touchpanel"],
                                 devices={x["path"]: x["name"] for x in devs}))
        else:
            with open(os.path.join(d, "messages.csv"), "w") as f:
                f.write("host_t,hex\n")
                for t, h in synth_messages(rng, H0, secs, eff, rest=rest):
                    f.write(f"{t:.6f},{h}\n")
            meta.update(touch_ids=SYN_IDS, polling=dict(gap_ms_max=3.0),
                        chip=dict(tchaux=SYN_TCHAUX, report_types={str(k): v for k, v in SYN_TYPES.items()}))
        if txfile:
            for x in lg["schedule"]:
                x[1] += wall_skew
                x[2] += wall_skew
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
        good = got == want
        print(f"  -> {'as expected' if good else 'NOT AS EXPECTED'} (touch differs: {got}, wanted {want})")
        return good, res

    ok = True
    g, res = check("1 min, 1A then 4A, an effect at 1A", [make("hold_synth_1A-4A_eff", ["1A", "4A"], 30.0, {"1A"})],
                   {"1A_vs_4A": True})
    c = res["comparisons"]["1A_vs_4A"]
    g2 = c["other"]["p"] < 0.01 and c["other"]["diff"] > 0 and c["major"]["diff"] > 0
    print(f"  other controller msgs and area higher at 1A: {'as expected' if g2 else 'NOT AS EXPECTED'}")
    ok &= g and g2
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
    g, res = check("two long separate recordings: finger resting at 1A, no message at all at 4A",
                   [make("hold_synth_1A_rest", ["1A"], 120.0, set()), make("hold_synth_4A_empty", ["4A"], 120.0, set(), rest=False)],
                   {"1A_vs_4A": True})
    w = {q["level"]: q["whole"]["touching"] for q in res["sections"] if q["whole"] and q["level"] != "off"}
    g2 = w.get("4A") == 0.0 and w.get("1A", 0) > 99.0
    print(f"  touching 1A {w.get('1A', float('nan')):.1f} %, 4A {w.get('4A', float('nan')):.1f} % -> {'as expected' if g2 else 'NOT AS EXPECTED'}")
    ok &= g and g2
    # a finger already resting when the recording starts: its first message is a MOVE, not a DOWN
    rows = [(H0 + 0.5, bytes([SYN_IDS[0], 0x81, 1, 0, 1, 0, 60, 40]).hex()), (H0 + 2.0, bytes([SYN_IDS[0], 0x05, 1, 0, 1, 0, 60, 40]).hex())]
    ev, _ = t100_events(rows, SYN_IDS, SYN_TCHAUX)
    gg = grid(dict(ev=ev, other=[], w0=H0, n=300))
    good = bool(gg["pointers"][0] == 1 and gg["pointers"][250] == 0 and gg["downs"].sum() == 0 and gg["lifts"].sum() == 1)
    print(f"\nfinger already down at the start: touching from 0 s, no touch start, one lift -> {'as expected' if good else 'NOT AS EXPECTED'}")
    ok &= good
    # ---- the OnePlus Pad path (--device pad): made-up getevent recordings, the parser, and a stand-in adb
    g, res = check("PAD, 1 min, 1A then 4A, an effect at 1A",
                   [make("hold_synth_pad_1A-4A_eff", ["1A", "4A"], 30.0, {"1A"}, device="pad")], {"1A_vs_4A": True})
    c = res["comparisons"]["1A_vs_4A"]
    ck = res["recordings"][0]["clock"]
    g2 = (c["other"]["p"] < 0.01 and c["other"]["diff"] > 0 and c["major"]["diff"] > 0 and np.isfinite(c["width"]["mean"])
          and abs(ck["offset_s"] - (H0 - SYN_PAD_CLOCK + 0.002)) < 0.002)
    print(f"  pen events and touch major higher at 1A; Pad clock placed within {abs(ck['offset_s'] - (H0 - SYN_PAD_CLOCK + 0.002)) * 1e3:.2f} ms: "
          f"{'as expected' if g2 else 'NOT AS EXPECTED'}")
    ok &= g and g2
    g, _ = check("PAD, 1 min, 1A then 4A, no effect",
                 [make("hold_synth_pad_1A-4A_none", ["1A", "4A"], 30.0, set(), device="pad")], {"1A_vs_4A": False})
    ok &= g
    g, _ = check("PAD, two laptops: recording 20 s before the board, board log separate (wall clocks 0.3 s apart), effect at 1A",
                 [make("hold_synth_pad_split", ["1A", "4A"], 30.0, {"1A"}, lead=20.0, txfile=True, wall_skew=0.3, device="pad")],
                 {"1A_vs_4A": True, "off_vs_4A": False})
    ok &= g
    g, res = check("PAD, two long separate recordings: finger resting at 1A, not one event at 4A",
                   [make("hold_synth_pad_1A_rest", ["1A"], 120.0, set(), device="pad"),
                    make("hold_synth_pad_4A_empty", ["4A"], 120.0, set(), rest=False, device="pad")], {"1A_vs_4A": True})
    w = {q["level"]: q["whole"]["touching"] for q in res["sections"] if q["whole"] and q["level"] != "off"}
    g2 = w.get("4A") == 0.0 and w.get("1A", 0) > 99.0
    print(f"  touching 1A {w.get('1A', float('nan')):.1f} %, 4A {w.get('4A', float('nan')):.1f} % -> {'as expected' if g2 else 'NOT AS EXPECTED'}")
    ok &= g and g2
    try:
        compare(types.SimpleNamespace(what=[os.path.join(root, "hold_synth_pad_1A-4A_eff"), os.path.join(root, "hold_synth_1A-4A_eff")],
                                      block=a.block, guard=a.guard, tx=None, out=os.path.join(root, "cmp_mixed")))
        good = False
    except SystemExit:
        good = True
    print(f"\nPad and maXTouch recordings in one compare: refused -> {'as expected' if good else 'NOT AS EXPECTED'}")
    ok &= good
    # the parser: two fingers in two slots, the pen, a gesture key; the Pad's clock 5000.002 s behind the host's
    TPD = [dict(path=SYN_TP, slot=0)]
    NAMES = {SYN_TP: "touchpanel", SYN_PEN: "touchpanel_pen"}
    L = [(10.0, SYN_TP, "EV_ABS", "ABS_MT_TRACKING_ID", 1), (10.0, SYN_TP, "EV_ABS", "ABS_MT_POSITION_X", 100),
         (10.0, SYN_TP, "EV_ABS", "ABS_MT_TOUCH_MAJOR", 40), (10.0, SYN_TP, "EV_KEY", "BTN_TOUCH", "DOWN"),
         (10.0, SYN_TP, "EV_SYN", "SYN_REPORT", 0),
         (10.1, SYN_TP, "EV_ABS", "ABS_MT_SLOT", 1), (10.1, SYN_TP, "EV_ABS", "ABS_MT_TRACKING_ID", 2),
         (10.1, SYN_TP, "EV_ABS", "ABS_MT_POSITION_X", 900), (10.1, SYN_TP, "EV_SYN", "SYN_REPORT", 0),
         (10.2, SYN_TP, "EV_ABS", "ABS_MT_SLOT", 0), (10.2, SYN_TP, "EV_ABS", "ABS_MT_TRACKING_ID", 0xFFFFFFFF),
         (10.2, SYN_TP, "EV_SYN", "SYN_REPORT", 0),
         (10.3, SYN_TP, "EV_ABS", "ABS_MT_SLOT", 1), (10.3, SYN_TP, "EV_ABS", "ABS_MT_POSITION_X", 905),
         (10.3, SYN_TP, "EV_ABS", "ABS_MT_TOOL_TYPE", "MT_TOOL_FINGER"), (10.3, SYN_TP, "EV_SYN", "SYN_REPORT", 0),
         (10.4, SYN_TP, "EV_ABS", "ABS_MT_TRACKING_ID", 0xFFFFFFFF), (10.4, SYN_TP, "EV_KEY", "BTN_TOUCH", "UP"),
         (10.4, SYN_TP, "EV_SYN", "SYN_REPORT", 0),
         (10.45, SYN_PEN, "EV_KEY", "BTN_TOUCH", "DOWN"), (10.45, SYN_PEN, "EV_ABS", "ABS_X", 5000),
         (10.45, SYN_PEN, "EV_SYN", "SYN_REPORT", 0),
         (10.5, SYN_TP, "EV_KEY", "KEY_F4", "DOWN"), (10.5, SYN_TP, "EV_SYN", "SYN_REPORT", 0)]
    rows = [(td + 5000.002 + (0.0 if i == 3 else 0.004 + 0.001 * (i % 5)), ge_line(td, *x)) for i, (td, *x) in enumerate(L)]
    ev, other, ck = pad_events(rows, TPD, NAMES)
    gg = grid(dict(ev=ev, other=other, w0=5010.0, n=60))
    good = (list(ev["action"]) == ["DOWN", "MOVE", "POINTER_DOWN", "POINTER_UP", "MOVE", "MOVE", "UP"]
            and list(ev["npointers"]) == [1, 2, 2, 2, 1, 1, 1] and abs(ck["offset_s"] - 5000.002) < 1e-6
            and abs(ev["t"][0] - 5010.002) < 1e-6 and ev["major"][0] == 40 and ev["x"][5] == 905
            and [n for _, n in other] == ["touchpanel_pen", "touchpanel_pen", "touchpanel KEY_F4"]
            and [gg["pointers"][i] for i in (2, 15, 25, 35, 45)] == [1, 2, 1, 1, 0] and gg["downs"].sum() == 2 and gg["lifts"].sum() == 2)
    print(f"\nPad parser: {' '.join(ev['action'])}; pointers {' '.join(str(n) for n in ev['npointers'])}; other {[n for _, n in other]} -> "
          f"{'as expected' if good else 'NOT AS EXPECTED'}")
    ok &= good
    # a finger already resting when the recording starts: values without a tracking ID -> down from 0 s, no touch start
    L = [(20.5, SYN_TP, "EV_ABS", "ABS_MT_TOUCH_MAJOR", 41), (20.5, SYN_TP, "EV_SYN", "SYN_REPORT", 0),
         (22.0, SYN_TP, "EV_ABS", "ABS_MT_TRACKING_ID", 0xFFFFFFFF), (22.0, SYN_TP, "EV_SYN", "SYN_REPORT", 0)]
    ev, _, _ = pad_events([(td + 100.0, ge_line(td, *x)) for td, *x in L], TPD, NAMES)
    gg = grid(dict(ev=ev, other=[], w0=120.0, n=300))
    good = bool(gg["pointers"][0] == 1 and gg["pointers"][250] == 0 and gg["downs"].sum() == 0 and gg["lifts"].sum() == 1)
    print(f"Pad, finger already down at the start: touching from 0 s, no touch start, one lift -> {'as expected' if good else 'NOT AS EXPECTED'}")
    ok &= good
    # the recorder against a stand-in adb: device list, screen check, live stamping, then the analysis of what it wrote
    global ADB
    sd = os.path.join(root, "standin")
    os.makedirs(sd)
    open(os.path.join(sd, "adb"), "w").write(STANDIN_ADB)
    os.chmod(os.path.join(sd, "adb"), 0o755)
    open(os.path.join(sd, "lp.txt"), "w").write(SYN_PAD_LP)
    real_adb, ADB = ADB, os.path.join(sd, "adb")
    ns = types.SimpleNamespace(serial=None, device="pad", label="standin", levels=["1A"], section=1.0, repeat=1, carrier=CARRIERS["pad"],
                               note="STAND-IN ADB")
    try:
        open(os.path.join(sd, "wake.txt"), "w").write("Asleep")
        try:
            pad_check(ns, 10.0)
            refused = False
        except SystemExit as e:
            refused = "OFF" in str(e)
        open(os.path.join(sd, "wake.txt"), "w").write("Awake")
        info = pad_check(ns, 10.0)
        d = os.path.join(root, "hold_standin_pad")
        os.makedirs(d)
        r = PadRecorder(d, ns, info)
        time.sleep(1.0)
        live = r.poll()
        time.sleep(0.8)
        rec = r.stop()
    finally:
        ADB = real_adb
    write_meta(d, ns, rec, "run", dict(kind="hold_tx", schedule=[["1A", rec["host_t_start"], rec["host_t_end"]]],
                                       carrier_asked_hz=ns.carrier))
    q = load_recording(d, [])
    gg = grid(q)
    touch_s = float(np.sum(gg["pointers"] >= 1)) * DT
    good = (refused and [x["name"] for x in info["touch"]] == ["touchpanel"] and len(info["devices"]) == 3
            and info["model"] == "STAND-IN PAD" and "TOUCH" in live and rec["touch_starts_live"] == 1 and rec["lifts_live"] == 1
            and rec["getevent_alive_at_end"] and rec["wakefulness_at_end"] == "Awake" and rec["reports"] == 101
            and gg["downs"].sum() == 1 and gg["lifts"].sum() == 1 and 0.9 < touch_s < 1.3
            and q["clock"]["latency_ms_median"] < 50 and not q["warn"])
    print(f"Pad recorder against a stand-in adb: screen off refused {refused}; touchscreen {[x['name'] for x in info['touch']]} of "
          f"{len(info['devices'])} devices; {rec['reports']} reports, {rec['touch_starts_live']} start / {rec['lifts_live']} lift live, "
          f"touching {touch_s:.2f} s, lines median {q['clock']['latency_ms_median']:.1f} ms behind the fastest; warnings {q['warn']} -> "
          f"{'as expected' if good else 'NOT AS EXPECTED'}")
    ok &= good
    # the board side without a board: the schedule and its keep-alives against a stand-in device
    calls = []

    class Fake:
        def level(self, k): calls.append(("amp", k)); return f"# amp {k}"
        def tone(self, hz): calls.append(("cw", hz)); return f"# cw {hz} Hz square n=100 level={calls[-2][1]}"
        def send(self, s): calls.append((s,))
        def off(self): calls.append(("off",)); return "# off"
    ns = types.SimpleNamespace(levels=["1A", "2A", "3A", "4A"], repeat=1, section=0.3, carrier=CARRIER)
    sched = []
    t0 = time.time()
    run_sequence(Fake(), ns, sched, lambda *_: None)
    lens = [e - s for _, s, e in sched]
    good = [c for c in calls if c[0] in ("amp", "cw", "off")] == [("amp", 0), ("cw", int(CARRIER)), ("amp", 1), ("amp", 2), ("amp", 3), ("off",)] \
        and [x[0] for x in sched] == ns.levels and all(abs(x - 0.3) < 0.05 for x in lens) and time.time() - t0 < 1.5
    print(f"board sequence against a stand-in board: {[c for c in calls if c[0] != 'ka']}, sections "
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
    ap.add_argument("--device", choices=("maxtouch", "pad"), default="maxtouch", help="the screen: maxtouch = the EVK on "
                    "USB (default); pad = the OnePlus Pad (any Android screen) over adb getevent, no root. Give it to tx too "
                    "(it sets the carrier)")
    ap.add_argument("--serial", help="--device pad: adb serial, if more than one Android device is connected")
    ap.add_argument("--carrier", type=float, help="run / tx: carrier [Hz], nearest 16 MHz / N (default 159585 = the maXTouch "
                    "carrier of the BER tools; with --device pad 121500)")
    ap.add_argument("--current-ma", type=float, help="run / tx: current of the max level (IEC 60601-1 check), e.g. 2.5")
    ap.add_argument("--dry", action="store_true", help="run / tx: the firmware's dry mode - everything as usual, nothing injected")
    ap.add_argument("--delay", type=float, default=5.0, help="run / tx: countdown before the first level [s]")
    ap.add_argument("--lead", type=float, default=30.0, help="record: extra recording time for starting 'tx' on the board laptop [s]")
    ap.add_argument("--block", type=float, default=3.0, help="compare: block length [s] (default 3)")
    ap.add_argument("--guard", type=float, default=1.0, help="compare: left out on both sides of every switch [s] (default 1)")
    ap.add_argument("--tx", nargs="*", help="compare: board logs (hold_tx_*.json) not in data_touchevents/")
    ap.add_argument("--out", help="compare: output folder (default data_touchevents/hold_compare_<time>)")
    ap.add_argument("--port", help="serial port of the board (default: found by itself)")
    a = ap.parse_args()
    if a.carrier is None:
        a.carrier = CARRIERS[a.device]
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
