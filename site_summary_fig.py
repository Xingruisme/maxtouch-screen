#!/usr/bin/env python3
"""
Summary figure over measurement sites (agar, ankle, chest, belly, ...): one line per site against bit rate,
  (a) BER   - before FEC (code-bit errors / code bits of the frames received); --ber fec = after FEC (info bits)
  (b) PER   - frames lost or wrong / frames sent
  (c) SNR   - residual SNR, the SNR of the BER-vs-SNR figure (median session; bar = lowest to highest session)
Offline: BER and PER are read from the sessions' summary.json (nothing re-decoded) and pooled over a site's sessions
(errors summed / bits summed); the SNR is read from the BER-vs-SNR figure's table. Transmits nothing.

   python site_summary_fig.py "agar=data_maxtouch/askber_agar_30cm_electrode_noil_2026*" \
                              "ankle=data_maxtouch/askber_ankle_sittingstill_noil_2026*" ... (1-4 sites, globs ok)
                              [--decoder adapt2|frozen] [--ber raw|fec] [--snr residual|esn0] [--out folder] [--title ...] [--keep-all]

SNR (default, --snr residual) - the SAME numbers as the final BER-vs-SNR figure
(data_maxtouch/ber_vs_snr_20261201/heldout/ber_vs_snr_final.csv, --snr-file): the channel-estimated, held-out residual
SNR. Per block of 5 frames: per-symbol reading y = RMS over the symbol's scans of (x - baseline) on the recording's
node, baseline by the decoder's label-free tracker; channel gain H = least-squares fit of the nominal level ladder on
the NEIGHBOURING blocks; SNR = 10 log10 sum (H x)^2 / sum (y - H x)^2. A session's value at a bit rate = the median
of its test blocks (one point of that figure); here: median over the site's sessions, bar = lowest to highest session.
A session x bit rate without a point in that figure (no frame decoded in its test blocks) has no SNR here either.

--snr esn0 - the paper's OOK / FSK symbol SNR (stent_modcomp.es_n0_db) carried over to the 4-level frames, measured
on the recordings (median recording, bar = lowest to highest):
   Es/N0 = k * P / (2 sigma^2)
   k      panel scans per symbol (symbol period / median scan interval)
   sigma  noise of the node in the lead before the transmission (stent_modcomp.offbase: 1.4826 * MAD, at least 1)
   P      carrier power at the FULL level: mean (x - baseline)^2 over the scans of the full-level symbols minus the
          same over the OFF symbols (clear of the symbol edges by 2 ms)
   node   the best of the nodes the decoders choose from (energy rank)
It compares the carrier with the noise BEFORE the transmission (38-54 dB here) and does not see what limits the
decoding during it; the residual SNR does.

Sessions left out (printed, listed in sites_<decoder>.csv; --keep-all keeps them): a session with a recording in which the
transmitted sequence is not there at all (frozen row's timing correlation < 0.3: receiver and transmitter out of step,
the recording does not hold the transmission) - a failed run, not a link result.

Output: <out>/sites_<decoder>.png + .pdf, sites_<decoder>.csv (the plotted rows); with --snr esn0 the files end in
_esn0 and snr_recordings.csv holds the SNR per recording.
Axes linear, percent axes 0-100 %, the plotted numbers above the points (as frame_ab_compare.py).
"""
from __future__ import annotations

import argparse
import csv
import glob
import json
import os
import sys
import warnings

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data_maxtouch")
COLORS = ("#2a78d6", "#eb6834", "#1baf7a", "#eda100")       # categorical slots 1-4, fixed order
MARKS = ("o", "s", "^", "D")
INK, MUTED, GRID = "#222222", "#6b6b6b", "#e4e4e4"
GUARD_MS = 2.0
SNR_FILE = os.path.join(DATA, "ber_vs_snr_20261201", "heldout", "ber_vs_snr_final.csv")
R_MIN = 0.3
DEC = dict(adapt2=("adapt-2", "adapt-2 decoder, own synchronisation (experimental)"),
           frozen=("nopre-2", "frozen decoder trx-nopre-2, start given"))


def recording_snr(d):
    """symbol SNR of one recording (see the module text) -> dict"""
    sys.path.insert(0, HERE)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        import adapt_eval as E
        import decode_trx_nopre2 as N2
        import stent_modcomp as SM
        L = E.load(d)
    t, X, lead, Ts, lv, lad = L["t"], L["X"], L["lead"], L["Ts"], L["lv"], L["lad"]
    tau, eps = L["timing"]
    k, pos = N2.T.sym_index(t, tau, Ts, eps)
    g = GUARD_MS / 1e3 / Ts
    ok = (k >= 0) & (k < len(lv)) & (pos > g) & (pos < 1 - g)
    sent = lv[np.clip(k, 0, len(lv) - 1)]
    full, off = ok & (sent == int(np.argmax(lad))), ok & (sent == int(np.argmin(lad)))
    n_scan = Ts / float(np.median(np.diff(t)))
    rows = []
    for j in L["top"]:
        x = X[:, j].astype(float)
        b, sig = SM.offbase(x, lead)
        p = (x - b) ** 2
        P = float(p[full].mean() - p[off].mean())
        rows.append(dict(node=int(j), sigma=float(sig), amp=float(np.sqrt(max(P, 0.0))), es_n0_db=SM.es_n0_db(n_scan, P, sig)))
    best = max(rows, key=lambda r: r["es_n0_db"])
    return dict(run=os.path.basename(os.path.normpath(d)), bit_rate=L["bit_rate"], scans_per_symbol=n_scan, node=best["node"],
                full_level_counts=best["amp"], noise_sigma=best["sigma"], es_n0_db=best["es_n0_db"],
                es_n0_db_first_ranked=rows[0]["es_n0_db"])


def load_site(pattern, tag, keep_all):
    """-> sessions kept [(name, summary rows of the decoder, runs)], sessions left out [(name, why)]"""
    kept, out = [], []
    for d in sorted({p for part in pattern.split("+") for p in glob.glob(part)}):
        f = os.path.join(d, "summary.json")
        if not os.path.exists(f):
            continue
        J = json.load(open(f))
        name = os.path.basename(os.path.normpath(d))
        bad = [r for r in J["runs"] if "nopre-2" in r["scheme"] and r.get("timing_r") is not None and r["timing_r"] < R_MIN]
        if bad and not keep_all:
            out.append((name, "transmission not in the recording at " + ", ".join(f"{r['bit_rate']:g} bit/s" for r in bad)))
            continue
        rows = [r for r in J["summary"] if tag in r["scheme"] and r["scheme"].startswith("4-ASK")]
        if rows:
            kept.append((name, rows, sorted({r["run"] for r in J["runs"]})))
    return kept, out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("sites", nargs="+", help="NAME=askber session folders (glob; several joined by '+'), 1-4 sites")
    ap.add_argument("--decoder", default="adapt2", choices=tuple(DEC))
    ap.add_argument("--ber", default="raw", choices=("raw", "fec"), help="panel a: BER before FEC (default) or after FEC")
    ap.add_argument("--snr", default="residual", choices=("residual", "esn0"),
                    help="panel c: residual SNR of the BER-vs-SNR figure (default) or the lead-noise Es/N0")
    ap.add_argument("--snr-file", default=SNR_FILE, help="the BER-vs-SNR figure's table (session, bit rate, residual SNR)")
    ap.add_argument("--keep-all", action="store_true", help="keep sessions whose recordings do not hold the transmission")
    ap.add_argument("--out", default=None)
    ap.add_argument("--title", default=None)
    a = ap.parse_args()
    if not 1 <= len(a.sites) <= 4:
        raise SystemExit("give 1-4 sites")
    tag, dec_label = DEC[a.decoder]
    out = a.out or os.path.join(DATA, "sites_summary")
    os.makedirs(out, exist_ok=True)

    cache_f = os.path.join(out, "snr_recordings.csv")
    cache = {r["run"]: r for r in csv.DictReader(open(cache_f))} if os.path.exists(cache_f) else {}
    resid = {}
    if a.snr == "residual":
        if not os.path.exists(a.snr_file):
            raise SystemExit(f"{a.snr_file}: the BER-vs-SNR figure's table is not there (--snr-file, or --snr esn0)")
        resid = {(r["session"], float(r["bit_rate"])): float(r["median_residual_snr_db"]) for r in csv.DictReader(open(a.snr_file))}
    sites, left = [], []
    for i, sp in enumerate(a.sites):
        if "=" not in sp:
            raise SystemExit(f"{sp!r}: expected NAME=folders")
        name, pattern = sp.split("=", 1)
        kept, dropped = load_site(pattern, tag, a.keep_all)
        if not kept:
            raise SystemExit(f"{name}: no session with {tag} rows in {pattern}")
        left += [(name, s, why) for s, why in dropped]
        frames = sorted({r["frame"] for _, rows, _ in kept for r in rows})
        if len(frames) > 1:
            raise SystemExit(f"{name}: more than one frame type {frames}")
        for sname, _, runs in kept:
            if a.snr == "residual":
                if not any(k[0] == sname for k in resid):
                    raise SystemExit(f"{sname}: not in {a.snr_file}")
                continue
            for run in runs:
                if run not in cache:
                    print(f"  SNR of {run} ...", flush=True)
                    cache[run] = {k: (f"{v:.4f}" if isinstance(v, float) else v)
                                  for k, v in recording_snr(os.path.join(DATA, run)).items()}
        sites.append(dict(name=name, color=COLORS[i], mark=MARKS[i], sessions=kept, frame=frames[0]))
    if a.snr == "esn0":
        cols = ["run", "bit_rate", "scans_per_symbol", "node", "full_level_counts", "noise_sigma", "es_n0_db", "es_n0_db_first_ranked"]
        with open(cache_f, "w", newline="") as f:
            w = csv.DictWriter(f, cols)
            w.writeheader()
            for run in sorted(cache):
                w.writerow({c: cache[run][c] for c in cols})

    ber = ("pre_fec_errors", "pre_fec_bits") if a.ber == "raw" else ("post_fec_errors", "post_fec_bits")
    rates = sorted({r["bit_rate"] for s in sites for _, rows, _ in s["sessions"] for r in rows})
    table, no_snr = [], []
    for s in sites:
        for br in rates:
            rr = [r for _, rows, _ in s["sessions"] for r in rows if r["bit_rate"] == br]
            if not rr:
                continue
            if a.snr == "residual":
                snr = sorted(resid[n_, br] for n_, rows, _ in s["sessions"] if (n_, br) in resid)
                no_snr += [(s["name"], n_, br) for n_, rows, _ in s["sessions"]
                           if (n_, br) not in resid and any(r["bit_rate"] == br for r in rows)]
            else:
                snr = sorted(float(cache[run]["es_n0_db"]) for _, _, runs in s["sessions"] for run in runs
                             if float(cache[run]["bit_rate"]) == br)
            tot = lambda k: sum(r[k] for r in rr)
            table.append(dict(site=s["name"], frame=s["frame"], decoder=a.decoder, bit_rate=br, sessions=len(rr),
                              packets_sent=tot("packets_sent"), packet_errors=tot("packet_errors"),
                              per=tot("packet_errors") / tot("packets_sent"),
                              pre_fec_errors=tot("pre_fec_errors"), pre_fec_bits=tot("pre_fec_bits"),
                              pre_fec_ber=tot("pre_fec_errors") / max(tot("pre_fec_bits"), 1),
                              post_fec_errors=tot("post_fec_errors"), post_fec_bits=tot("post_fec_bits"),
                              post_fec_ber=tot("post_fec_errors") / max(tot("post_fec_bits"), 1),
                              ber_plotted=tot(ber[0]) / tot(ber[1]) if tot(ber[1]) else float("nan"),
                              snr_kind=a.snr, snr_values=len(snr), snr_db_median=float(np.median(snr)) if snr else float("nan"),
                              snr_db_min=snr[0] if snr else float("nan"), snr_db_max=snr[-1] if snr else float("nan")))
    with open(os.path.join(out, f"sites_{a.decoder}" + ("" if a.snr == "residual" else "_esn0") + ".csv"), "w", newline="") as f:
        w = csv.DictWriter(f, [c for c in table[0] if c != "ber_plotted"] + ["sessions_used", "sessions_left_out"])
        w.writeheader()
        for r in table:
            s = next(s for s in sites if s["name"] == r["site"])
            w.writerow(dict({k: v for k, v in r.items() if k != "ber_plotted"},
                            sessions_used=" ".join(n for n, _, _ in s["sessions"]),
                            sessions_left_out=" ".join(n for site, n, _ in left if site == r["site"])))

    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.patheffects as pe
    import matplotlib.pyplot as plt
    plt.rcParams.update({"font.size": 10, "axes.edgecolor": MUTED, "axes.labelcolor": INK, "xtick.color": MUTED,
                         "ytick.color": MUTED, "axes.spines.top": False, "axes.spines.right": False})
    fig, axs = plt.subplots(1, 3, figsize=(13.5, 4.5), constrained_layout=True)
    panels = (("(a)  BER " + ("before FEC" if a.ber == "raw" else "after FEC"), "ber_plotted", "%"),
              ("(b)  Packet error rate", "per", "%"), ("(c)  Residual SNR" if a.snr == "residual" else "(c)  Symbol SNR (lead noise)", "snr_db_median", "dB"))
    n = len(sites)
    labels = []                                            # (axis, x, y, text, colour) - placed after the layout is known
    for ax, (title, key, unit) in zip(axs, panels):
        for j, s in enumerate(sites):
            rr = [r for r in table if r["site"] == s["name"]]
            x = np.array([rates.index(r["bit_rate"]) for r in rr], float) + (j - (n - 1) / 2) * 0.05
            y = np.array([r[key] * (100 if unit == "%" else 1) for r in rr])
            kw = dict(color=s["color"], lw=2, marker=s["mark"], ms=7, mec="white", mew=1.4, label=s["name"], zorder=3)
            if unit == "dB":
                ax.errorbar(x, y, yerr=[y - [r["snr_db_min"] for r in rr], [r["snr_db_max"] for r in rr] - y], capsize=3,
                            elinewidth=1.2, **kw)
            else:
                ax.plot(x, y, **kw)
            for r, xi, yi in zip(rr, x, y):
                if unit == "dB":
                    txt = f"{yi:.1f}" if a.snr == "residual" else f"{yi:.0f}"
                else:
                    txt = "0 %" if yi == 0 else f"{yi:.2f} %" if yi < 1 else f"{yi:.1f} %" if yi < 10 else f"{yi:.0f} %"
                labels.append((ax, rates.index(r["bit_rate"]), xi, yi, txt, s["color"], unit))
        ax.set_title(title, color=INK, fontsize=11, loc="left")
        ax.set_xlabel("bit rate (bps)")
        ax.set_ylabel(unit)
        ax.set_xticks(range(len(rates)))
        ax.set_xlim(-0.5, len(rates) - 0.5)
        ax.set_xticklabels([f"{r:g}" for r in rates])
        if unit == "%":
            ax.set_ylim(0, 100)                             # percent axis: always the full 0-100 %
        else:
            hi = np.nanmax([r["snr_db_max"] for r in table])
            ax.set_ylim(0 if a.snr == "residual" else 10 * np.floor(np.nanmin([r["snr_db_min"] for r in table]) / 10),
                        5 * np.ceil(hi / 5) + 5 if a.snr == "residual" else 10 * np.ceil(hi / 10) + 10)
        ax.grid(axis="y", color=GRID, lw=0.8)
        ax.set_axisbelow(True)
    fig.canvas.draw()                                      # the numbers: in the line's colour, stacked by value so that
    for ax in axs:                                         # equal or close values do not land on each other
        pt = 72.0 / fig.dpi
        for xi0 in range(len(rates)):
            grp = sorted([l for l in labels if l[0] is ax and l[1] == xi0], key=lambda l: l[3])
            last = -1e9
            for _, _, xi, yi, txt, col, unit in grp:
                y_pt = ax.transData.transform((xi, yi))[1] * pt
                at = max(y_pt + 8, last + 12.5)
                last = at
                side = dict(xytext=(0, at - y_pt), ha="center") if unit == "%" else dict(xytext=(18, at - y_pt - 12), ha="left")
                ax.annotate(txt, (xi0, yi), textcoords="offset points", va="bottom", fontsize=8.5, color=col, fontweight="bold",
                            annotation_clip=False, zorder=5, path_effects=[pe.withStroke(linewidth=2.6, foreground="white")], **side)
    axs[0].legend(frameon=False, loc="upper left", fontsize=9.5, ncol=2)
    nses = sorted({len(s["sessions"]) for s in sites})
    npk = sorted({r["packets_sent"] for r in table})
    fig.suptitle(a.title or f"4-ASK, frame {', '.join(sorted({s['frame'] for s in sites}))}: {', '.join(s['name'] for s in sites)}  "
                 f"({'/'.join(map(str, nses))} sessions per site, {'/'.join(map(str, npk))} frames per point; {dec_label})",
                 color=INK, fontsize=11.5, x=0.01, ha="left")
    note = ("SNR = residual SNR of the BER-vs-SNR figure (level model with the channel gain fitted on neighbouring blocks / "
            "what it leaves, per block of 5 frames): point = median session, bar = lowest to highest session."
            if a.snr == "residual" else
            "SNR = k P / (2 sigma^2): k scans per symbol, P carrier power at the full level, sigma the node's noise before "
            "the transmission; point = median recording, bar = lowest to highest recording.")
    fig.text(0.01, -0.035, "BER over the frames received; PER counts frames not found as errors. " + note, fontsize=8,
             color=MUTED, ha="left", va="top")
    stem = os.path.join(out, f"sites_{a.decoder}" + ("" if a.ber == "raw" else "_fec") + ("" if a.snr == "residual" else "_esn0"))
    fig.savefig(stem + ".png", dpi=160, bbox_inches="tight", facecolor="white")
    fig.savefig(stem + ".pdf", bbox_inches="tight")

    for site, sname, why in left:
        print(f"LEFT OUT  {site}: {sname} - {why}")
    for site, sname, br in no_snr:
        print(f"NO SNR    {site}: {sname} at {br:g} bit/s has no point in the BER-vs-SNR figure")
    print(f"{'site':8s} {'bit/s':>5} {'sessions':>8}  {'PER':>14}  {'BER before FEC':>21}  {'BER after FEC':>21}  SNR median (min .. max), n")
    for r in table:
        print(f"{r['site'][:8]:8s} {r['bit_rate']:5g} {r['sessions']:8d}  {r['packet_errors']:>4}/{r['packets_sent']:<4} {100 * r['per']:4.1f}%  "
              f"{r['pre_fec_errors']:>6}/{r['pre_fec_bits']:<6} {100 * r['pre_fec_ber']:5.2f}%  "
              f"{r['post_fec_errors']:>6}/{r['post_fec_bits']:<6} {100 * r['post_fec_ber']:5.2f}%  "
              f"{r['snr_db_median']:5.1f} dB ({r['snr_db_min']:.1f} .. {r['snr_db_max']:.1f}), {r['snr_values']}")
    print(f"saved {os.path.relpath(stem + '.png', os.getcwd())} (.pdf, .csv)")


if __name__ == "__main__":
    sys.exit(main())
