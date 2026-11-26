#!/usr/bin/env python3
"""
maXTouch frequency sweep with the Teensy and the tablet on DIFFERENT laptops (no shared ground, no link between them).

The sweep itself is maxtouch_stent_rx.py's probe, unchanged: per carrier `reps` x (block on, block off), the same
schedule, recording folder (data_maxtouch/stent_probe_<label>_<time>/) and analysis as `maxtouch_stent_rx.py probe
--tx`, so body_current_sweeps.py, the paper figures etc. read these folders like any other sweep.

What is new is how the receiver learns when the schedule started. With --tx the same laptop starts the Teensy and
knows the start to ~1 ms. Started by hand on another laptop it is only known to a second or two, and the probe
analysis then can put every carrier one slot off (maxtouch_stent_rx.analyse_probe: the 1 kHz marker is invisible to
the panel). So the transmitter sends a SYNC BURST in front of the schedule: a 31-chip m-sequence, on / off keyed at
159.585 kHz (the BER carrier, which the panel sees), then 2 chips off. The receiver finds it by correlation in the
--start-window seconds after its START TX NOW prompt and from it knows the schedule start to a few ms - meta.json
gets that as t_first, exactly what --tx would have written.
The chip length is half a probe block if the whole schedule still fits the Teensy's 4096 steps, else one block
(0.5 s blocks: 0.25 s chips, burst 8.25 s).

   python split_sweep.py rx --label body_1mA                 maXTouch laptop - start this one first
   python split_sweep.py tx --current-ma 1                   Teensy laptop: press Enter when rx shows START TX NOW
        same --carriers / --block / --reps on both (defaults: log:1e3:500e3:2.5%, 0.5 s, 2 = the sweeps of 11-23/24);
        both print a 'sweep id' that must be the same. tx needs --current-ma (checked at every carrier against the
        IEC 60601-1 limit, as phone_body_sweep.py does) or --phantom when nobody is connected.
   python split_sweep.py plan                                the schedule, its length and the sweep id
   python split_sweep.py reanalyse data_maxtouch/stent_probe_<...>   find the burst again and redo the analysis
   python split_sweep.py synth                               simulated panel: split result against the known start
No burst found (transmitter not started in the window, started before the prompt, or 159.585 kHz does not reach the
panel in this set-up): the recording is saved but NOT analysed - a sweep aligned on a guess would be misleading.
"""
from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import math
import os
import signal
import sys
import tempfile
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import maxtouch_stent_rx as R                   # noqa: E402  (Chip, record, save, analyse_dir, parse_carriers: only called)
import stent_tx as STX                          # noqa: E402
import stent_frames as SF                       # noqa: E402

SYNC_HZ = 159585.0
GAP_CHIPS = 2
LATENCY_S = 0.012                               # panel latency (transmitter step -> scan), as in the --tx runs
MIN_CORR = 0.6


def sync_bits():
    """31-chip m-sequence (x^5 + x^3 + 1, seed all ones): sharp autocorrelation, 16 ones"""
    s, out = [1, 1, 1, 1, 1], []
    for _ in range(31):
        out.append(s[-1])
        s = [s[4] ^ s[2]] + s[:-1]
    return out


SYNC = sync_bits()


def link_of(a):
    return argparse.Namespace(carrier=None, zero_hz=None, bps=10.0, payload=127, prbs=7, wave="square",
                              probe_carriers=R.parse_carriers(a.carriers), probe_block=a.block, probe_reps=a.reps)


def build(a):
    """-> (segments [(hz, us)] = sync burst + probe schedule, plan)"""
    car = R.parse_carriers(a.carriers)
    psegs, pplan = STX.probe_segments(car, a.block, a.reps)
    b = int(round(a.block * 1e6))
    m = int(round(SF.MARKER_S * 1e6))
    chip = None
    for c in ([b // 2] if b % 2 == 0 else []) + [b]:
        step = math.gcd(math.gcd(c, b), m)
        if (sum(us for _, us in psegs) + (len(SYNC) + GAP_CHIPS) * c) // step <= STX.MAXW:
            chip = c
            break
    if chip is None:
        raise SystemExit(f"the schedule ({len(car)} carriers) does not fit the Teensy's {STX.MAXW} steps even with "
                         "one-block sync chips - use fewer carriers or fewer --reps")
    ssegs = [(a.sync_hz if bit else 0.0, chip) for bit in SYNC] + [(0.0, GAP_CHIPS * chip)]
    segs = ssegs + list(psegs)
    sched = STX.to_schedule(segs)
    h = hashlib.sha256()
    for st, reps, words in sched:
        h.update(np.asarray([st, reps] + list(words), np.uint64).tobytes())
    plan = dict(carriers=len(car), f_lo=car[0], f_hi=car[-1], block_s=a.block, reps=a.reps, chip_s=chip / 1e6,
                sync_s=(len(SYNC) + GAP_CHIPS) * chip / 1e6, probe_s=pplan["total_s"], sync_hz=a.sync_hz,
                total_s=sum(us for _, us in segs) / 1e6, steps=len(sched[0][2]), sweep_id=h.hexdigest()[:8])
    return segs, plan


def show(plan):
    print(f"sweep: {plan['carriers']} carriers {plan['f_lo'] / 1e3:g}-{plan['f_hi'] / 1e3:g} kHz, {plan['reps']} x "
          f"({plan['block_s']:g} s on, {plan['block_s']:g} s off) each = {plan['probe_s']:.0f} s; sync burst "
          f"{plan['sync_s']:.2f} s ({len(SYNC)} chips of {plan['chip_s']:g} s at {plan['sync_hz'] / 1e3:g} kHz) in front; "
          f"{plan['total_s'] / 60:.1f} min, {plan['steps']} Teensy steps")
    print(f"sweep id {plan['sweep_id']}  (must be the same on the tx and the rx laptop)")


# ================================================================ tx
def tx(a):
    segs, plan = build(a)
    show(plan)
    freqs = [f for f in R.parse_carriers(a.carriers)] + [a.sync_hz]
    if a.phantom:
        print("--phantom: nobody connected, no current check")
    else:
        if a.current_ma is None:
            raise SystemExit("--current-ma is required for a person-connected sweep (IEC 60601-1 check at every "
                             "carrier); --phantom if nobody is connected")
        sys.path.append(os.path.join(HERE, "..", "screen-bloodflow-core-main"))
        import phone_body_sweep as PS           # the existing IEC 60601-1 check
        PS.check_current(freqs, a.current_ma)
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(1))
    dev, info = STX.open_configured(a)
    print(f"Transmitter: {info['line']}")
    log = dict(info=info["line"], plan=plan, args={k: v for k, v in vars(a).items() if k != "what"})
    path = os.path.join(R.DATADIR, f"sweeptx_{a.label}_{datetime.datetime.now():%Y%m%d_%H%M%S}.json")
    try:
        got = dev.upload(segs)
        input(f"uploaded {got}.\nPress Enter when the maXTouch laptop shows >>> START TX NOW <<< "
              f"(not before: its calibration and lead need the transmitter off) ")
        t_first, r = dev.go()
        print(f"  {r}\n  sending: sync burst, then the sweep - {plan['total_s'] / 60:.1f} min, Ctrl+C stops it", flush=True)
        ok = dev.wait_done(STX.GO_DELAY_MS / 1e3 + plan["total_s"] + 5)
        st = dev.status()
        print(f"  sent: state {st.get('state')}, steps {st.get('events')}" + ("" if ok else "  ** did not finish **"))
        log.update(t_first_local=t_first, status=st)
        json.dump(log, open(path, "w"), indent=1)
        print(f"log: {os.path.relpath(path, HERE)}")
    except KeyboardInterrupt:
        print("stopped (Ctrl+C)")
    finally:
        dev.close()


# ================================================================ rx
def find_sync(t, X, t_prompt, chip_s, window_s):
    """-> (received start of the burst [host time], correlation). Feature and symbol values as the trx decoders'
    known-timing search (decode_trx_tablet.front / sym_values / corr_states, called unchanged), 2 ms steps."""
    import decode_trx_tablet as D
    _, y, _ = D.front(dict(t_prompt=t_prompt, modulation="fsk"), t, X)
    tmpl = np.array(SYNC + [0] * GAP_CHIPS, float)
    n = len(tmpl)
    sel = (t >= t_prompt - 0.5) & (t <= t_prompt + window_s + n * chip_s + 0.5)
    ts, ys = t[sel], y[sel]
    best = (-np.inf, t_prompt)
    for d in np.arange(0.0, window_s, 0.002):
        c = D.corr_states(D.sym_values(ts, ys, t_prompt + d, chip_s, 0.0, n), tmpl)
        if c > best[0]:
            best = (c, t_prompt + d)
    return best[1], best[0]


def lead_carrier(t, X, t_prompt, names):
    """a keyed carrier already there before the prompt -> sentence (transmitter started too early), else None"""
    L = X[t < t_prompt].astype(float)
    if len(L) < 20:
        return None
    d = np.diff(L, axis=0).std(axis=0) / np.sqrt(2)
    j, med = int(np.argmax(d)), float(np.median(d))
    if d[j] < 100 or d[j] < 20 * max(med, 1e-9):
        return None
    return (f"a carrier was already on BEFORE the prompt (node {names[j]}: {d[j]:.0f} counts rms in the lead, median "
            f"node {med:.0f}): the transmitter was started too early")


def locate(t, X, meta, min_corr):
    """find the burst, set meta t_first / sync -> True if found"""
    a = argparse.Namespace(**meta["args"])
    plan = meta["sweep"]
    tau, c = find_sync(t, X, meta["t_prompt"], plan["chip_s"], a.start_window)
    meta["sync"] = dict(hz=plan["sync_hz"], chip_s=plan["chip_s"], corr=float(c),
                        burst_after_prompt_s=float(tau - meta["t_prompt"]), min_corr=min_corr)
    if c < min_corr:
        meta["t_first"] = None
        return False
    meta["t_first"] = float(tau - LATENCY_S + plan["sync_s"])       # = the schedule's first step, as --tx reports it
    return True


def finish(d, t, X, meta, min_corr):
    ok = locate(t, X, meta, min_corr)
    R.save(d, t, X, meta)
    s = meta["sync"]
    if not ok:
        print(f"\n** no sync burst found (best correlation {s['corr']:.2f}, needs {min_corr:g}) - recording saved in "
              f"{os.path.relpath(d, HERE)}, NOT analysed.")
        early = lead_carrier(t, X, meta["t_prompt"], R.node_names(meta))
        print("   " + (early + ". Press Enter on the tx laptop only after START TX NOW." if early else
                       f"Was the transmitter started within {meta['args']['start_window']:g} s of the prompt, with the "
                       f"same sweep id? Does {s['hz'] / 1e3:g} kHz reach the panel in this set-up?") + " **")
        return None
    print(f"\nsync burst found {s['burst_after_prompt_s']:.2f} s after the prompt (correlation {s['corr']:.2f}); "
          f"sweep schedule starts {meta['t_first'] - meta['t_prompt']:.2f} s after the prompt")
    return R.analyse_dir(d)


def rx(a):
    _, plan = build(a)
    show(plan)
    seconds = a.start_window + plan["total_s"] + 2.0
    print(f"recording {a.lead + seconds:.0f} s in all ({(a.lead + seconds) / 60:.1f} min). On the Teensy laptop: "
          f"python split_sweep.py tx ... with the same --carriers / --block / --reps, Enter there within "
          f"{a.start_window:g} s of START TX NOW below.")
    input("transmitter OFF, finger / stent in place - press Enter to calibrate and record ")
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(1))
    chip = None
    try:
        chip = R.Chip(a)
        changed = chip.setup()
        print(f"Chip set up: original CTRL bytes {changed} (restored at the end), calibrated with TX off")
        t, X, t_prompt, _, errors = R.record(chip, a, seconds)
    finally:
        if chip:
            chip.restore()
    if len(t) < 50 or t_prompt is None:
        print("too few samples recorded"); return
    stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    d = os.path.join(R.DATADIR, f"stent_probe_{a.label + '_' if a.label else ''}{stamp}")
    meta = dict(mode="probe", args=vars(a), y0=chip.y0, ny=chip.ny, patch=chip.patch, t_prompt=t_prompt, t_first=None,
                tx=None, tx_frames=0, hid_errors=errors, chip_ctrl_orig=changed, plan=SF.probe_plan(link_of(a))[1],
                tx_command=f"split_sweep.py tx --carriers {a.carriers} --block {a.block:g} --reps {a.reps}",
                recorded_s=float(t[-1] - t[0]), samples=int(len(t)), split_tx=True, sweep=plan)
    finish(d, t, X, meta, a.min_corr)


def reanalyse(a):
    for d in a.what:
        meta = json.load(open(os.path.join(d, "meta.json")))
        if not meta.get("split_tx"):
            raise SystemExit(f"{d} is not a split sweep (use maxtouch_stent_rx.py reanalyse)")
        z = np.load(os.path.join(d, "capture.npz"))
        finish(d, z["t"], z["X"], meta, a.min_corr)


# ================================================================ synth
def synth(a):
    """simulated panel (64 nodes at ~63 samples/s like the real sweeps, random carrier phase per scan, response
    peaks at 53 / 160 kHz): the split analysis (burst found) against the same recording analysed with the true
    start, as --tx would have known it"""
    segs, plan = build(a)
    show(plan)
    rng = np.random.default_rng(20261125)
    resp = lambda f: (np.exp(-0.5 * (np.log(f / 159.6e3) / 0.10) ** 2) + 0.35 * np.exp(-0.5 * (np.log(f / 53.5e3) / 0.08) ** 2)
                      if f > 0 else 0.0)
    edges = np.concatenate([[0.0], np.cumsum([us for _, us in segs]) / 1e6])
    amp_seg = np.array([1500.0 * resp(hz) for hz, _ in segs])
    root = tempfile.mkdtemp(prefix="split_sweep_synth_")
    R.DATADIR = root
    worst = 0.0
    for case, delay in enumerate((2.3, 17.9)):
        t_prompt = 2_000_000.0 + case
        t_tx = t_prompt + delay
        dur = a.lead + a.start_window + plan["total_s"] + 2.0
        t = t_prompt - a.lead + np.cumsum(rng.normal(0.016, 0.0006, int(dur / 0.016)))
        k = np.searchsorted(edges, (t - t_tx - LATENCY_S) * (1 + 40e-6), side="right") - 1
        on = (k >= 0) & (k < len(segs))
        amp = np.zeros(len(t)); amp[on] = amp_seg[k[on]]
        X = rng.normal(0, 4.0, (len(t), 64))
        X[:, 2:5] += (amp * np.sqrt(2) * np.cos(rng.uniform(0, 2 * np.pi, len(t))))[:, None] * np.array([0.5, 1.0, 0.8])
        X = np.round(X).astype(np.int16)
        args = dict(vars(a), label=f"synth{case}")
        base = dict(mode="probe", args=args, y0=0, ny=64, patch=None, t_prompt=t_prompt, tx=None, tx_frames=0,
                    hid_errors=0, chip_ctrl_orig={}, plan=SF.probe_plan(link_of(a))[1], tx_command="synth",
                    recorded_s=float(t[-1] - t[0]), samples=int(len(t)), split_tx=True, sweep=plan)
        print(f"\n=== transmitter started {delay:g} s after the prompt")
        d = os.path.join(root, f"stent_probe_split{case}")
        res = finish(d, t, X, dict(base, t_first=None), a.min_corr)
        meta = json.load(open(os.path.join(d, "meta.json")))
        truth = t_tx + plan["sync_s"]
        d2 = os.path.join(root, f"stent_probe_known{case}")
        R.save(d2, t, X, dict(base, t_first=truth))
        print("\n--- same recording, schedule start known (as --tx)")
        ref = R.analyse_dir(d2)
        if res is None or res.get("error") or ref.get("error"):
            raise SystemExit("synth FAILED: no result")
        err = (meta["t_first"] - truth) * 1e3
        E1 = {r["carrier_hz"]: r["energy_db"] for r in res["top"]}
        E2 = {r["carrier_hz"]: r["energy_db"] for r in ref["top"]}
        diff = max(abs(E1.get(f, -99) - v) for f, v in E2.items())
        worst = max(worst, diff)
        print(f"\nschedule start: {err:+.1f} ms from the truth; best carrier split {res['best']['carrier_hz'] / 1e3:g} kHz / "
              f"known {ref['best']['carrier_hz'] / 1e3:g} kHz; largest difference over the 8 strongest carriers {diff:.2f} dB")
    print(f"\nsynth {'OK' if worst < 1.0 else 'FAILED'} (largest difference {worst:.2f} dB)   [{root}]")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=("rx", "tx", "plan", "reanalyse", "synth"))
    ap.add_argument("what", nargs="*", help="reanalyse: run folders")
    ap.add_argument("--label", default="split")
    ap.add_argument("--carriers", default="log:1e3:500e3:2.5%", help="'a,b,c', 'log:f0:f1:step%%' or 'lin:f0:f1:step'")
    ap.add_argument("--block", type=float, default=0.5, help="on / off block [s]")
    ap.add_argument("--reps", type=int, default=2, help="on / off repeats per carrier")
    ap.add_argument("--sync-hz", type=float, default=SYNC_HZ, help="carrier of the sync burst (one the panel sees)")
    ap.add_argument("--start-window", type=float, default=20.0,
                    help="rx: seconds after START TX NOW in which the tx laptop must be started")
    ap.add_argument("--min-corr", type=float, default=MIN_CORR, help="rx: sync burst accepted from this correlation")
    ap.add_argument("--current-ma", type=float, help="tx: nominal current [mA], checked at every carrier (IEC 60601-1)")
    ap.add_argument("--phantom", action="store_true", help="tx: nobody connected - no current check")
    ap.add_argument("--lead", type=float, default=4.0, help="rx: noise recording before START TX [s]")
    ap.add_argument("--y0", type=int, default=0)
    ap.add_argument("--ny", type=int, default=64, help="rx: nodes of X line 0 (64 = all, as the earlier sweeps)")
    ap.add_argument("--patch", type=R.parse_patch)
    ap.add_argument("--keep-noise-suppression", action="store_true")
    ap.add_argument("--keep-touch", action="store_true")
    STX.add_hw_args(ap)
    a = ap.parse_args()
    # fields maxtouch_stent_rx.analyse_probe reads from meta.json's args (the start is known, so these only fill in)
    a.carrier, a.bps, a.payload, a.prbs, a.start_delay, a.start_tol = None, 10.0, 127, 7, 1.5, 2.0
    if a.cmd == "plan":
        show(build(a)[1])
    elif a.cmd == "tx":
        tx(a)
    elif a.cmd == "rx":
        rx(a)
    elif a.cmd == "reanalyse":
        reanalyse(a)
    else:
        synth(a)


if __name__ == "__main__":
    main()
