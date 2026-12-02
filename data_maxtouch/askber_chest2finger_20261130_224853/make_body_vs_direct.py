#!/usr/bin/env python3
"""
body_vs_direct.png / .pdf: 4-ASK through the body (chest2finger, 2026-11-30 22:43-22:48) against direct contact
(direct_ask4_battery_sweep, 21:58-22:04), same board, same levels, both laptops on battery.

   python make_body_vs_direct.py

Read only (the frozen decoder's front part is called through ../askber_direct_msp4_20261130_192936/make_overlap.py).
  a, b   every reading of one of the three nodes the decoder works with - the one whose resting level moves most -
         30 bit/s recording 2, minus its level before the transmission; black steps = the mean reading of each frame (3.2 s) = where the node rests (a carrier read
         at a random phase averages to zero)
  c, d   amplitude of every symbol by the level that was sent (as in ask4_overlap.png), node the decoder ranks first
  e      full level of each frame against the recording's median (30 bit/s, both recordings, 50 frames)
  f      packets wrong of 50 per bit rate, from the two session summaries
"""
from __future__ import annotations

import glob
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "askber_direct_msp4_20261130_192936"))
sys.argv = sys.argv[:1]
import make_overlap as MO               # noqa: E402

N2, PS, plt = MO.N2, MO.PS, MO.plt
MF, T, R, I2O = N2.MF, N2.T, N2.R, N2.I2O
DATA = MO.DATA
RUN = {"direct contact": "stent_trx_direct_ask4_battery_sweep_ask4_{b}baud_c{c}_2*",
       "through body (chest to finger)": "stent_trx_chest2finger_ask4_{b}baud_c{c}_20261130_224*"}
SUMMARY = {"direct contact": "askber_direct_ask4_battery_sweep_20261130_220626",
           "through body (chest to finger)": "askber_chest2finger_20261130_224853"}
COND_COL = {"direct contact": "#8a8a86", "through body (chest to finger)": "#6250d6"}     # grey = the reference
S = 1.3


def run(cond, baud, c):
    return sorted(glob.glob(os.path.join(DATA, RUN[cond].format(b=baud, c=c))))[-1]


def raw(d):
    """signed readings of the decoder node whose resting level moves most, the mean reading of every frame, carrier levels"""
    meta = json.load(open(os.path.join(d, "meta.json")))
    z = np.load(os.path.join(d, "capture.npz"))
    t, X = z["t"].astype(float), z["X"].astype(float)
    sq = np.load(os.path.join(d, "tx_seq.npz"))
    I2O.use(True)
    states = np.unpackbits(sq["phase"])[:int(sq["n_phase"])].astype(np.uint8)
    lad = np.asarray(MF.ladder(meta), float)
    lv = MF.levels_of_states(states, 4)
    n, Ts = len(lv), meta["plan"]["sym_us"] / 1e6
    top, y, lead = T.front(dict(meta, modulation="fsk"), t, X)
    tau, eps, _ = T.timing_keyed(t, y, meta["t_first"], Ts, 10 ** (lad[lv] / 20))
    k, pos = T.sym_index(t, tau, Ts, eps)
    on = (k >= 0) & (k < n)
    b0 = np.median(X[lead], axis=0)
    L, nf = int(sq["length"][0]) // 2, len(sq["enc"])
    frame = np.where(on, np.clip(k, 0, n - 1) // L, -1)
    mx = (lv[np.clip(k, 0, n - 1)] == 0) & on & (pos > 0.15) & (pos < 0.85)
    cand = {}
    for j in top:                               # the three nodes the decoder works with
        x = X[:, j] - b0[j]
        rest = np.array([np.mean(x[frame == i]) for i in range(nf)])
        level = float(np.sqrt(2 * np.mean((x[mx] - rest[frame[mx]]) ** 2)))    # carrier at MAX, about where the node rests
        cand[j] = (rest, level)
    j = max(cand, key=lambda q: np.ptp(cand[q][0]))        # shown: the one whose resting level moves most
    rest, level = cand[j]
    x = X[:, j] - b0[j]
    return dict(t=t - t[0], x=x, rest=[(tau + i * L * Ts - t[0], tau + (i + 1) * L * Ts - t[0], float(rest[i])) for i in range(nf)],
                level=level, node=R.node_names(meta)[j], best=max(v[1] for v in cand.values()),
                best_node=R.node_names(meta)[max(cand, key=lambda q: cand[q][1])])


def frame_levels(D):
    """full level of every frame relative to the recording's median [dB] (decoder's first node)"""
    L = 48
    out = []
    for f in range(len(D["ib"]) // L):
        ks = [q for q in D["ib"][f * L:(f + 1) * L] if D["lv"][q] == 0 and len(D["sc"][q])]
        out.append(MO.amp(np.concatenate([D["sc"][q] for q in ks])))
    out = np.array(out)
    return 20 * np.log10(out / np.median(out))


def main():
    plt.rcParams.update(PS.rc(S))
    fig = plt.figure(figsize=(13.4, 11.2), layout="constrained")
    fig.get_layout_engine().set(w_pad=0.06, h_pad=0.06, wspace=0.03, hspace=0.06)
    gs = fig.add_gridspec(3, 2, width_ratios=[2.5, 1.0], height_ratios=[1.0, 1.0, 0.85])
    conds = list(RUN)
    raws = {c: raw(run(c, 15, 1)) for c in conds}
    lim = 1.12 * max(float(np.percentile(np.abs(r["x"]), 99.9)) for r in raws.values())
    over = {c: MO.load(os.path.basename(run(c, 15, 1))) for c in conds}
    ymax = 1.7
    bins = np.arange(0.0, ymax + 0.04, 0.04)
    for row, c in enumerate(conds):
        r, D = raws[c], over[c]
        ax = fig.add_subplot(gs[row, 0])
        ax.plot(r["t"], r["x"], ".", color=COND_COL[c], ms=1.6 * S, alpha=0.7, rasterized=True)
        for i, (a, b, m) in enumerate(r["rest"]):
            ax.plot([a, b], [m, m], color=PS.INK, lw=1.6 * S, solid_capstyle="butt", label="mean reading of each frame" if i == 0 else None)
        ax.axhline(0, color=PS.RULE, lw=0.7)
        ax.set_ylim(-lim, lim)
        ax.set_xlim(0, r["t"][-1])
        ax.set_ylabel("reading (counts)")
        rest = np.array([m for _, _, m in r["rest"]])
        ax.set_title(f"{'ab'[row]}  {c}, node {r['node']}: carrier {r['level']:.0f} counts, rests between {rest.min():+.0f} and {rest.max():+.0f}",
                     loc="left")
        print(f"{c}: shown node {r['node']} carrier {r['level']:.0f}, rest {rest.min():+.0f}..{rest.max():+.0f}; strongest node {r['best_node']} {r['best']:.0f} counts")
        if row == 0:
            ax.legend(loc="lower right")
            ax.tick_params(labelbottom=False)
        else:
            ax.set_xlabel("time (s)   -   transmitter off before and after")
        hx = fig.add_subplot(gs[row, 1])
        G, lv, A = D["G"], D["lv"], D["A"]
        rel = G / G[0]
        H = [np.histogram(np.clip(A[D["ib"]][lv[D["ib"]] == m], 0, ymax - 0.01), bins)[0] / np.sum(lv[D["ib"]] == m) for m in range(4)]
        xm = 1.25 * max(h.max() for h in H[:3])
        for m, nm in enumerate(D["names"]):
            h = np.minimum(H[m], xm)
            hx.fill_betweenx(bins, np.r_[h, h[-1]], step="post", color=MO.LEVEL_COL[nm], alpha=0.30, lw=0)
            hx.step(np.r_[h, h[-1]], bins, where="pre", color=MO.LEVEL_COL[nm], lw=1.3 * S)
            hx.axhline(rel[m], color=PS.RULE, lw=0.6 * S, ls=(0, (1, 2)), zorder=0)
            hx.text(xm * 1.41, rel[m], nm, ha="right", va="center", fontsize=PS.FS_TICK * S, color=PS.INK,
                    bbox=dict(boxstyle="round,pad=0.12", fc="white", ec="none", alpha=0.85))
        hx.set_xlim(0, xm * 1.42)
        hx.set_ylim(-0.06, ymax)
        hx.set_yticks([0, 0.5, 1.0, 1.5])
        hx.tick_params(labelbottom=False, bottom=False)
        hx.spines["bottom"].set_visible(False)
        hx.set_ylabel("symbol amplitude / MAX level")
        hx.set_title(f"{'cd'[row]}  {D['err']} of {D['n']} symbols wrong", loc="left")
        if row == 1:
            hx.set_xlabel("share of the level's symbols")
    # e. the full level frame by frame
    ax = fig.add_subplot(gs[2, 0])
    for c in conds:
        v = np.concatenate([frame_levels(MO.load(os.path.basename(run(c, 15, k)))) for k in (0, 1)])
        ax.plot(np.arange(1, len(v) + 1), v, color=COND_COL[c], lw=1.5 * S, marker="o", ms=3.4 * S, mec="white", mew=0.6,
                label=f"{c}  (range {v.min():+.1f} .. {v.max():+.1f} dB)")
    ax.axhline(0, color=PS.RULE, lw=0.7)
    ax.axvline(25.5, color=PS.RULE, lw=0.7, ls=(0, (3, 3)))
    ax.set_ylim(-2.2, 2.6)
    ax.set_xlabel("frame (recording 1: 1-25, recording 2: 26-50)")
    ax.set_ylabel("full level of the frame (dB)")
    ax.set_title("e  full level of each frame against the recording's median, 30 bit/s", loc="left")
    ax.legend(loc="upper left", ncols=2)
    # f. packets wrong
    ax = fig.add_subplot(gs[2, 1])
    rates = [30, 60, 90]
    for i, c in enumerate(conds):
        s = {round(r["bit_rate"]): r for r in json.load(open(os.path.join(DATA, SUMMARY[c], "summary.json")))["summary"]}
        v = [s[b]["packet_errors"] for b in rates]
        xs = np.arange(len(rates)) + (i - 0.5) * 0.36
        ax.bar(xs, v, width=0.32, color=COND_COL[c], label=c.split(" (")[0])
        for xx, vv in zip(xs, v):
            ax.text(xx, vv + 0.4, str(vv), ha="center", va="bottom", color=PS.INK, fontsize=PS.FS_TICK * S)
    ax.set_xticks(range(len(rates)), [f"{b}" for b in rates])
    ax.set_ylim(0, 17)
    ax.set_xlabel("bit rate (bit/s)")
    ax.set_ylabel("packets wrong of 50")
    ax.set_title("f  result", loc="left")
    ax.legend(loc="upper left")
    fig.suptitle("4-ASK through the body against direct contact: weaker signal, and the touched node does not rest",
                 x=0.012, ha="left", fontsize=PS.FS_PANEL * S * 1.15)
    for ext in ("png", "pdf"):
        out = os.path.join(HERE, f"body_vs_direct.{ext}")
        fig.savefig(out, dpi=180)
        print("saved", out)


if __name__ == "__main__":
    main()
