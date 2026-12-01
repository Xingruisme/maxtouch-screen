#!/usr/bin/env python3
"""
Acquisition without a given start time - FIRST MEASUREMENTS on existing recordings (EXPERIMENTAL, 2026-12-01).
Offline; nothing is transmitted; no decoder file is edited. The known schedule is used ONLY to score what the
receiver-side steps found.

SUPERSEDED for the preamble-free frame: the acquisition now lives in decode_trx_adapt2.acquire (onset, symbol phase,
frame offset by CRC, frame count) and is measured with `python adapt2_eval.py acq` and the 'own acquisition' rows of
`python adapt2_eval.py table`. `onset` below is the first version of its step 1 (it was still handed the idle
stretch for the noise estimate); `sync` concerns the sync-word frame, which is not being introduced at this stage
(user, 2026-12-01: no sync word, no change of the frame structure). Kept for the record of those first numbers.

   python adapt2_acq.py onset      onset of the transmission from the scans alone, on every development recording
   python adapt2_acq.py sync       frame start from the protocol's sync word, on the recordings that carry it
                                   (Teensy, through body, 24 Nov, frames 'i2o'; no MSP430-board recording has it yet)

onset   scan-to-scan power of a node over 16 scans (0.13 s), in units of the panel's own noise: a carrier read at a
        random phase is white from scan to scan, a resting or slowly moving finger is not. Onset = first window in
        which the strongest node exceeds THRESH; idle = everything the receiver recorded before the transmission.
        Reported: recordings in which the onset is found, how late (a 4-ASK frame may begin with OFF symbols, which
        carry nothing), and how often the idle stretch alone crosses the threshold (false alarms).
sync    after the onset, the symbol phase is found blind (as the candidate does) and the amplitude of the symbols is
        correlated with the level pattern of the sync word (16 four-level symbols, 4 of each level) over symbol
        offsets around the onset; the frame start is the best match. Reported: frames whose start is found exactly,
        and the margin between the best and the second-best offset.
"""
from __future__ import annotations

import glob
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
DATA = os.path.join(HERE, "data_maxtouch")
CUTOFF = "20261201_010000"
WIN, THRESH = 16, 25.0


def fast_power(X, sigma, w=WIN):
    """per scan and node: half the mean squared scan-to-scan difference over the last w scans, in sigma^2, minus 1"""
    d2 = np.diff(X, axis=0) ** 2
    c = np.cumsum(np.vstack([np.zeros((1, X.shape[1])), d2]), axis=0)
    out = np.zeros_like(X)
    out[w:] = 0.5 * (c[w:] - c[:-w]) / w / sigma ** 2 - 1.0
    return out


def onset():
    import decode_trx_adapt as A1
    import adapt_eval as E
    rows = []
    groups = [("through body, MSP430", "stent_trx_chest2finger_ask4_*"), ("direct, MSP430 (battery)", "stent_trx_direct_ask4_battery_sweep_ask4_*"),
              ("direct, MSP430 (battery)", "stent_trx_direct_msp4_battery_ask4_*"), ("direct, MSP430 (battery)", "stent_trx_drct_ask4_*"),
              ("direct, MSP430, charger background", "stent_trx_direct_msp4_ask4_*"), ("through body, Teensy", "stent_trx_ankle_sitting_still_i2onp_1mA_ask4_*")]
    for cond, pat in groups:
        for d in sorted(glob.glob(os.path.join(DATA, pat))):
            if d[-15:] > CUTOFF:
                continue
            try:
                L = E.load(d)
            except Exception:                           # noqa: BLE001
                continue
            if (L["meta"].get("recorded_s") or 0) < L["meta"]["plan"].get("total_s", 1e9) + 5:
                continue
            t, X = L["t"], L["X"]
            sigma = A1.own_noise(X, L["lead"])
            F = fast_power(X, sigma).max(axis=1)
            tau = L["timing"][0]                         # true time of the first symbol (scoring only)
            first_on = tau + next((i for i, v in enumerate(L["lv"]) if v != L["M"] - 1), 0) * L["Ts"]    # first symbol that is not OFF
            idle = t < tau - 0.3
            fa = int(np.sum((F[idle][1:] > THRESH) & (F[idle][:-1] <= THRESH)))
            hit = np.where((t >= tau - 0.3) & (F > THRESH))[0]
            t_on = t[hit[0]] if len(hit) else None
            rows.append(dict(cond=cond, rec=os.path.basename(d)[10:-16], idle_s=float(t[idle][-1] - t[0]) if idle.any() else 0.0, false_alarms=fa,
                             idle_max=float(F[idle].max()) if idle.any() else 0.0, found=t_on is not None,
                             late_ms=None if t_on is None else float((t_on - first_on) * 1e3), late_sym=None if t_on is None else float((t_on - tau) / L["Ts"]),
                             off_first=float((first_on - tau) / L["Ts"])))
    print(f"onset from scan-to-scan power (window {WIN} scans, threshold {THRESH:g} x own noise power)")
    for cond in dict.fromkeys(r["cond"] for r in rows):
        rs = [r for r in rows if r["cond"] == cond]
        late = np.array([r["late_ms"] for r in rs if r["found"]])
        sym = np.array([r["late_sym"] for r in rs if r["found"]])
        idle = sum(r["idle_s"] for r in rs)
        print(f"  {cond:36s} {len(rs):2d} recordings: onset found in {sum(r['found'] for r in rs)}; after the first carrier symbol by median {np.median(late):.0f} ms "
              f"(range {late.min():.0f} .. {late.max():.0f}); after the true frame start by {sym.min():.1f} .. {sym.max():.1f} symbols; "
              f"idle {idle:.0f} s: {sum(r['false_alarms'] for r in rs)} false alarms, largest idle value {max(r['idle_max'] for r in rs):.1f}")
    os.makedirs(os.path.join(DATA, "adapt_eval", "adapt2"), exist_ok=True)
    json.dump(rows, open(os.path.join(DATA, "adapt_eval", "adapt2", "onset.json"), "w"), indent=1)


def sync():
    import decode_trx_adapt as A1
    N2 = A1.N2
    MF, T, I2O = N2.MF, N2.T, N2.I2O
    I2O.use(True)
    pattern = MF.levels_of_states(np.asarray(I2O.SYNC, np.uint8), 4)                 # the sync word as 16 four-level symbols
    rows = []
    for d in sorted(glob.glob(os.path.join(DATA, "stent_trx_ankle_sitting_still_i2o_1mA_ask4_*"))):
        meta = json.load(open(os.path.join(d, "meta.json")))
        z = np.load(os.path.join(d, "capture.npz"))
        t, X = z["t"].astype(float), z["X"].astype(float)
        sq = np.load(os.path.join(d, "tx_seq.npz"))
        keys = [str(k) for k in sq["keys"]]
        if set(keys) != {"i2o"}:
            continue
        lad = np.asarray(MF.ladder(meta), float)
        ratios = 10 ** (lad / 20)
        Ts = meta["plan"]["sym_us"] / 1e6
        lead = t < meta["t_prompt"]
        sigma = A1.own_noise(X, lead)
        lead_level = np.median(X[lead], axis=0)
        # truth, for scoring only: where each frame starts
        states = np.unpackbits(sq["phase"])[:int(sq["n_phase"])].astype(np.uint8)
        lv = MF.levels_of_states(states, 4)
        top, y, _ = T.front(dict(meta, modulation="fsk"), t, X)
        tau, eps, _ = T.timing_keyed(t, y, meta["t_first"], Ts, 10 ** (lad[lv] / 20))
        starts = [int(s) // 2 for s in sq["start"]]
        # receiver side: onset, strongest node, blind symbol phase, amplitude of every symbol after the onset
        F = fast_power(X, sigma)
        hit = np.where(F.max(axis=1) > THRESH)[0]
        if not len(hit):
            continue
        t_on = t[hit[0]] - WIN * np.median(np.diff(t))                               # start of the window that crossed
        j = int(np.argmax(F[hit[0]:hit[0] + 200].mean(axis=0)))
        n_sym = int((t[-1] - t_on) / Ts) - 2
        b = A1.baseline_frame(t, X[:, j], t_on - 1.0, t[-1] + 1.0, "rollmed", 2.0, lead_level[j])
        sel = (t >= t_on - 1.0) & (t < t[-1] + 1.0)
        a = np.abs(X[sel, j] - b) / sigma
        ph, c = A1.blind_contrast(t[sel], a, t_on, Ts, min(n_sym, 400))
        tau_b = t_on + float(ph[int(np.argmax(c))])
        sc = A1.symbol_scans(t[sel], a, tau_b, Ts, 0.0, 0, n_sym)
        amp = np.array([np.sqrt(max(2.0 * (np.mean(s ** 2) - 1.0), 0.0)) if len(s) else 0.0 for s in sc])
        want = ratios[pattern]
        want = (want - want.mean()) / want.std()
        def score(k0):
            v = amp[k0:k0 + 16]
            if len(v) < 16 or v.std() == 0:
                return -1.0
            return float(np.mean((v - v.mean()) / v.std() * want))
        frame_len = 64                                                               # 16 sync + 48 data symbols
        ok = n = 0
        margins, offs = [], []
        for s0 in starts:
            true_k = int(round((tau + s0 * Ts * (1 + eps) - tau_b) / Ts))            # the frame's first symbol on the receiver's own symbol grid
            if true_k < 8 or true_k + 24 > n_sym:
                continue
            sco = {k: score(k) for k in range(true_k - 8, true_k + 9)}
            best = max(sco, key=sco.get)
            second = max(v for k, v in sco.items() if k != best)
            n += 1
            ok += int(best == true_k)
            margins.append(sco[best] - second)
            offs.append(best - true_k)
        rows.append(dict(rec=os.path.basename(d)[10:-16], baud=round(1 / Ts), frames=n, exact=ok, margin=float(np.median(margins)) if margins else None,
                         worst_margin=float(np.min(margins)) if margins else None, offsets=sorted(set(offs)), onset_ms=float((t_on - tau) * 1e3)))
    print("frame start from the sync word (search +-8 symbols around the true start, on the receiver's own symbol grid)")
    for r in rows:
        print(f"  {r['rec']:44s} {r['baud']:2d} symbols/s: start found exactly in {r['exact']}/{r['frames']} frames; match margin median {r['margin']:.2f}, "
              f"smallest {r['worst_margin']:.2f}; offsets found {r['offsets']}; onset {r['onset_ms']:+.0f} ms from the true start")
    json.dump(rows, open(os.path.join(DATA, "adapt_eval", "adapt2", "sync.json"), "w"), indent=1)


if __name__ == "__main__":
    {"onset": onset, "sync": sync}.get(sys.argv[1] if len(sys.argv) > 1 else "", lambda: print(__doc__))()
