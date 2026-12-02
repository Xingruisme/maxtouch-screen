#!/usr/bin/env python3
"""
ask4_overlap / ask2_overlap / ook_overlap (.png, .pdf): how far the transmit levels overlap at the panel, from the
recordings themselves (direct_msp4, 2026-11-30, MSP430 ladder board, 30 bit/s) next to a recording of the same
scheme, symbol rate and frame type from 2026-11-24 (Teensy, through body, 1 mA).

   python make_overlap.py [ask4 ask2 ook]        (no argument: all three)
   python make_overlap.py --session direct_msp4_battery --out ../askber_direct_msp4_battery_20261130_204156
        a later session: its two recordings under the first recording of direct_msp4 (the one with the background)

Read only: the recordings are loaded with the frozen decoder's own front part (decode_trx_nopre2 / decode_trx_mfsk /
decode_trx_tablet are imported and called, nothing is edited, nothing is written into a run folder).

What is drawn, per recording, on the node the decoder ranks first:
  amplitude of a symbol = sqrt(2 (mean a^2 - 1)), a = the symbol's scans in units of the node's reading with the transmitter off
      (the 4 s before the transmission; the decoder's scan feature) - the carrier amplitude that explains the symbol's mean power; about 7 scans per symbol at 15 symbols/s (4-ASK), 3-4 at
      30 symbols/s (OOK, 2-ASK)
  every value is divided by the MAX level of that recording (the amplitude of all symbols sent at MAX), so 1.0 = MAX
  level that was sent = the amplitude of all symbols sent at that level (known here because the frames are known)
  symbols wrong = the frozen decoder's own count (decode_run, levels read blind), as in the session summary
"""
from __future__ import annotations

import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.normpath(os.path.join(HERE, "..", ".."))
DATA = os.path.join(REPO, "data_maxtouch")
sys.path.insert(0, REPO)
import decode_trx_nopre2 as N2          # noqa: E402
import paper_style as PS                # noqa: E402

import matplotlib                       # noqa: E402
matplotlib.use("Agg")
import matplotlib.pyplot as plt         # noqa: E402
from matplotlib.lines import Line2D     # noqa: E402
from matplotlib.patches import Patch    # noqa: E402

MF, T, R, I2O = N2.MF, N2.T, N2.R, N2.I2O
T24 = "24 Nov, for comparison (Teensy, through body)"
BAUD = {"ask4": "ask4_15baud", "ask2": "ask2_30baud", "ook": "ook_30baud"}
REF24 = {"ask4": "stent_trx_ankle_sitting_still_i2onp_1mA_ask4_15baud_c0_20261124_193648",
         "ask2": "stent_trx_ankle_sitting_still_i2onp_1mA_ask2_30baud_c0_20261124_193351",
         "ook": "stent_trx_ankle_sitting_still_i2onp_1mA_ook_30baud_c0_20261124_193055"}


def run_of(label, scheme, chunk):
    """the run folder of a session label, scheme and chunk (the newest, if a label was used twice)"""
    import glob
    got = sorted(glob.glob(os.path.join(DATA, f"stent_trx_{label}_{BAUD[scheme]}_c{chunk}_2*")))
    if not got:
        raise SystemExit(f"no recording stent_trx_{label}_{BAUD[scheme]}_c{chunk}_* in data_maxtouch")
    return os.path.basename(got[-1])


def hhmm(name):
    return f"{name[-6:-4]}:{name[-4:-2]}"


def rows_of(session, scheme):
    """direct_msp4: its two recordings + 24 Nov.  Any later session: the first recording of direct_msp4 (the
    session with the background), then the two recordings of that session."""
    first = [run_of("direct_msp4", scheme, k) for k in (0, 1)]
    if session == "direct_msp4":
        return [("30 Nov, recording 1", first[0]), ("30 Nov, recording 2", first[1]), (T24, REF24[scheme])]
    new = [run_of(session, scheme, k) for k in (0, 1)]
    return [(f"direct_msp4, {hhmm(first[0])}", first[0])] + [(f"{session}, {hhmm(n)}", n) for n in new]


TITLE = {"ask4": "4-ASK", "ask2": "2-ASK", "ook": "OOK"}
# one colour per LEVEL, the same in every figure (checked: neighbours MAX-MID, MID-MIN, MIN-OFF, and the pairs of the
# two-level schemes MAX-MIN, MAX-OFF, are apart for colour-blind readers; the levels are also labelled in ink)
LEVEL_COL = {"MAX": "#2a78d6", "MID": "#eb6834", "MIN": "#1baf7a", "OFF": "#eda100"}
SCAN = "#a9a9a4"
S = 1.35                                # the paper look, drawn larger for the screen
WINDOW = 60                             # symbols in the time trace


def amp(x):
    return float(np.sqrt(max(2 * (np.mean(np.asarray(x, float) ** 2) - 1), 0.0)))


def load(name):
    """decode_run's front part (timing from the known schedule, scans of every symbol on each top node)"""
    d = os.path.join(DATA, name)
    meta = json.load(open(os.path.join(d, "meta.json")))
    z = np.load(os.path.join(d, "capture.npz"))
    t, X = z["t"].astype(float), z["X"].astype(float)
    sq = np.load(os.path.join(d, "tx_seq.npz"))
    keys = [str(k) for k in sq["keys"]]
    I2O.use(bool(set(keys) & set(I2O.KEYS)))
    states = np.unpackbits(sq["phase"])[:int(sq["n_phase"])].astype(np.uint8)
    lad = np.asarray(MF.ladder(meta), float)
    M = len(lad)
    per = 2 if M == 4 else 1                            # states per symbol
    lv = MF.levels_of_states(states, M)
    if M == 4:
        names = ("MAX", "MID", "MIN", "OFF")
    elif meta["modulation"] == "ook":
        names = ("MAX", "OFF")
    else:                                               # 2-ASK: full level / level index --ask2-index
        names = ("MAX", ("MAX", "MID", "MIN")[int(meta["plan"]["amp_index"][1])])
    Ts = meta["plan"]["sym_us"] / 1e6
    top, y, lead = T.front(dict(meta, modulation="fsk"), t, X)
    tau, eps, _ = T.timing_keyed(t, y, meta["t_first"], Ts, 10 ** (lad[lv] / 20))
    sc = MF.symbol_scans(t, MF.scan_feature(X, top[0], lead), tau, Ts, eps, len(lv))
    body = []
    for i in range(len(sq["enc"])):
        ns = T.frame_layout(keys[sq["enc"][i]])[0]
        body.append(((int(sq["start"][i]) + ns) // per, (int(sq["length"][i]) - ns) // per))
    ib = np.concatenate([np.arange(b0, b0 + nb) for b0, nb in body])
    G = np.array([amp(np.concatenate([sc[k] for k in ib if lv[k] == m and len(sc[k])])) for m in range(M)])
    A = np.array([amp(sc[k]) if len(sc[k]) else np.nan for k in range(len(lv))]) / G[0]
    res = N2.decode_run(d, write=False)                 # the frozen decoder's own error count
    return dict(sc=sc, lv=lv, ib=ib, G=G, A=A, Ts=Ts, k0=body[2][0], M=M, names=names, node=R.node_names(meta)[top[0]],
                err=res["symbol_errors"], n=res["symbols_decoded"], scans=float(np.mean([len(sc[k]) for k in ib])))


def draw(scheme, session="direct_msp4", out=HERE):
    runs = rows_of(session, scheme)
    plt.rcParams.update(PS.rc(S))
    fig = plt.figure(figsize=(11.6, 9.4), layout="constrained")
    fig.get_layout_engine().set(w_pad=0.06, h_pad=0.05, wspace=0.02, hspace=0.06)
    gs = fig.add_gridspec(len(runs), 2, width_ratios=[3.1, 1.0])
    loaded = [(label, load(name)) for label, name in runs]
    # the same amplitude axis in every row: wide enough for 99.5 % of the symbols of the widest recording
    YMAX = float(np.clip(np.ceil(max(np.nanpercentile(D["A"][D["ib"]], 99.5) for _, D in loaded) * 10) / 10 + 0.1, 1.6, 2.6))
    bins = np.arange(0.0, YMAX + 0.04, 0.04)
    rate = 1 / loaded[0][1]["Ts"]
    for row, (label, D) in enumerate(loaded):
        M, NAMES = D["M"], D["names"]
        COL = [LEVEL_COL[n] for n in NAMES]
        G, lv, sc, A, Ts, k0 = D["G"], D["lv"], D["sc"], D["A"], D["Ts"], D["k0"]
        rel = G / G[0]
        ax = fig.add_subplot(gs[row, 0])
        hx = fig.add_subplot(gs[row, 1], sharey=ax)
        for a in (ax, hx):                              # where each level sits: hairlines behind the data
            for m in range(M):
                a.axhline(rel[m], color=PS.RULE, lw=0.6 * S, ls=(0, (1, 2)), zorder=0)
        # ---- 4 s of the recording: every scan, every symbol, and the level that was sent
        for i in range(WINDOW):
            k = k0 + i
            x0, m = i * Ts, int(lv[k])
            n = len(sc[k])
            ax.plot(x0 + (np.arange(n) + 0.5) / max(n, 1) * Ts, np.minimum(sc[k] / G[0], YMAX - 0.02), ".", color=SCAN,
                    ms=2.6 * S, zorder=1)
            ax.plot([x0 + 0.04 * Ts, x0 + 0.96 * Ts], [rel[m], rel[m]], color=COL[m], lw=1.5 * S, alpha=0.55,
                    solid_capstyle="butt", zorder=2)
            ax.plot(x0 + Ts / 2, min(A[k], YMAX - 0.02), "o", color=COL[m], ms=5.2 * S, mec="white", mew=0.9 * S, zorder=3)
        ax.set_xlim(0, WINDOW * Ts)
        ax.set_ylim(-0.06, YMAX)
        ax.set_yticks(np.arange(0, YMAX, 0.5))
        ax.set_ylabel("amplitude / MAX level")
        ax.set_title(f"{label}:  MAX = {G[0]:.0f} x the reading with the transmitter off,  {D['err']} of {D['n']} symbols wrong "
                     f"({100 * D['err'] / D['n']:.1f} %)", loc="left", pad=5 * S)
        if row == len(runs) - 1:
            ax.set_xlabel(f"time (s)  -  {WINDOW} consecutive symbols of the recording")
        else:
            ax.tick_params(labelbottom=False)
        # ---- all 1200 symbols of the recording: where the symbols of each sent level landed
        H = []
        for m in range(M):
            a = A[D["ib"]][lv[D["ib"]] == m]
            H.append(np.histogram(np.clip(a, 0, YMAX - 0.01), bins)[0] / len(a))
        car = [m for m in range(M) if NAMES[m] != "OFF"]
        xm = 1.25 * max(H[m].max() for m in car)        # scale = the carrier levels; OFF piles up in the first
        for m in range(M):                              # bin (a symbol with no power above the noise reads 0)
            h = np.minimum(H[m], xm)
            hx.fill_betweenx(bins, np.r_[h, h[-1]], step="post", color=COL[m], alpha=0.30, lw=0, zorder=2)
            hx.step(np.r_[h, h[-1]], bins, where="pre", color=COL[m], lw=1.3 * S, zorder=3)
        if NAMES[-1] == "OFF" and H[-1][0] > xm:        # the cut bar says what it holds
            hx.text(xm * 1.41, YMAX - 0.03, f"OFF bar at 0 is cut: it holds {100 * H[-1][0]:.0f} %", ha="right", va="top",
                    fontsize=PS.FS_TICK * S * 0.92, color=PS.INK2, zorder=4)
        hx.set_xlim(0, xm * 1.42)
        for m in range(M):                              # direct labels in ink, beside each level's line
            db = "" if m == 0 else f" {20 * np.log10(max(rel[m], 1e-3)):+.1f} dB"
            hx.text(xm * 1.41, rel[m], NAMES[m] + db, ha="right", va="center", fontsize=PS.FS_TICK * S, color=PS.INK,
                    bbox=dict(boxstyle="round,pad=0.12", fc="white", ec="none", alpha=0.85), zorder=4)
        hx.tick_params(labelleft=False, labelbottom=False, bottom=False)
        hx.spines["bottom"].set_visible(False)
        if row == 0:
            hx.set_title(f"all {D['n']} symbols", loc="left", pad=5 * S)
        if row == len(runs) - 1:
            hx.set_xlabel("share of the level's symbols")
    D0 = loaded[0][1]
    hand = [Patch(fc=LEVEL_COL[n], ec="none", label=f"sent at {n}") for n in D0["names"]]
    hand += [Line2D([], [], marker="o", ls="", color=PS.INK2, ms=5.2 * S, mec="white", mew=0.9 * S,
                    label=f"one symbol (its measured amplitude, about {D0['scans']:.1f} scans)"),
             Line2D([], [], color=PS.INK2, lw=1.5 * S, alpha=0.55, label="the level that was sent"),
             Line2D([], [], marker=".", ls="", color=SCAN, ms=2.6 * S * 1.6, label="single scan (carrier caught at a random phase)")]
    fig.legend(handles=hand, loc="outside lower left", ncols=4 if len(hand) > 5 else 5, fontsize=PS.FS_TICK * S)
    fig.suptitle(f"{TITLE[scheme]} at {rate:.0f} symbols/s: what the panel measured for each level that was sent", x=0.012, ha="left",
                 fontsize=PS.FS_PANEL * S * 1.15)
    for ext in ("png", "pdf"):
        out_file = os.path.join(out, f"{scheme}_overlap.{ext}")
        fig.savefig(out_file, dpi=200)
        print("saved", out_file)
    plt.close(fig)


def main():
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("schemes", nargs="*", default=list(BAUD))
    ap.add_argument("--session", default="direct_msp4", help="session label, e.g. direct_msp4_battery")
    ap.add_argument("--out", help="output folder (default: this folder)")
    a = ap.parse_args()
    if a.out:
        os.makedirs(a.out, exist_ok=True)
    for scheme in a.schemes:
        draw(scheme, a.session, a.out or HERE)


if __name__ == "__main__":
    main()
