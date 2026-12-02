#!/usr/bin/env python3
"""
Paper figures: the 4-ASK link (frame i2o_r12_c8, rate-1/2 code + CRC-8) against bit rate for the sitting-still body
sites of 2026-12-01 (ankle, chest, belly to the finger; 3 sessions per site, 50 frames per session and bit rate).
THREE separate single-column figures at print size, in the look of the other paper figures (paper_style.py; one line
per site as in fig_tablet_locations_trx):
  fig_sites_4ask_ber   bit error rate (after the error correction: info-bit errors / info bits)
  fig_sites_4ask_per   packet error rate (frames with a failing CRC or a wrong bit / frames)
  fig_sites_4ask_snr   residual SNR - the SNR of the BER-vs-SNR figure (site_summary_fig.py, --snr-file)
Point: BER and PER = errors / total pooled over the site's sessions, SNR = median session. Error bar = lowest to
highest session (as in the other paper figures), down to the axis where a session had no error. The BER and PER
axes are linear in percent with a fixed round top several times the data (BER 0-5 %, PER 0-20 %; --ymax-ber,
--ymax-per), so that a low rate looks low and the sites can still be told apart. --scale log: log axes (BER 1e-4 ..
1e-1, PER 1e-3 .. 1; a point without any error is a hollow marker on the bottom line). --style bars: grouped bars
with the sessions as dots.
Offline, transmits nothing. Sessions whose recordings do not hold the transmission are left out (site_summary_fig),
and so are the sessions in EXCLUDE (taken out by the user; --keep-excluded draws them).

Decoder: adapt-2 (decode_trx_adapt2, EXPERIMENTAL, not locked).
  --sync given (default)  the receiver is told when the transmission was scheduled to start (as the frozen decoder
                          is); symbol timing, levels, baseline and node are its own. All frames sent are decoded, so
                          PER = demodulation errors only. Decoded here once per recording and kept in
                          <out>/adapt2_start_given.csv.
  --sync own              adapt-2's own acquisition, as the BER tool reports it (summary.json): a frame it does not
                          find is a packet error and adds no bit to the BER.
  --decoder frozen        the frozen decoder trx-nopre-2 (start given), from summary.json.
The agar phantom (agar_30cm_electrode_noil, 3 sessions of the same day) is the fourth line (user, 2026-12-01);
--no-agar leaves it out.

   python paper_fig_sites_4ask.py [--sync given|own] [--decoder adapt2|frozen] [--no-agar] [--style lines|bars]

Output: data_maxtouch/paper_fig_sites_4ask/ (fig_sites_4ask_{ber,per,snr}.{pdf,png,svg}: single figures, narrow
(2.35 x 1.8 in, fonts 12 / 10.5 pt, key in two rows across the top; --width, --height, --font-scale); fig_sites_4ask_row.*: the three in one row
(a PER, b BER, c SNR, 7.15 in wide, one key above); fig_sites_4ask.csv)
   \\includegraphics[width=\\columnwidth]{fig_sites_4ask_ber.pdf}   (3.5 in wide, fonts 7-8 pt at 100 %)
"""
from __future__ import annotations

import argparse
import csv
import os
import sys
import warnings

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

import paper_style as PS
import site_summary_fig as SS

D = SS.DATA
# names, colours, markers and order of the set-ups as in the frequency-summary figure (paper_fig_freq_summary2.py:
# "Within agar", "Chest", "Belly", "Ankle"; user, 2026-12-02)
AGAR = ("Within agar", "askber_agar_30cm_electrode_noil_2026*", "#222222", "D")
SITES = [("Chest", "askber_chest_sittingstill_noil_2026*", "#009E73", "s"),
         ("Belly", "askber_belly2finger_sittingstill_v3_2026*", "#D55E00", "^"),
         ("Ankle", "askber_ankle_sittingstill_noil_2026*", "#6a4fb5", "o")]
# sessions taken out of the figures by the user (the recordings stay on disk); --keep-excluded draws them again
EXCLUDE = {"askber_ankle_sittingstill_noil_20261201_200741":
           "user 2026-12-01: ankle session with the very high PER (15/50 at 90 bit/s), to be recorded again"}
GIVEN_COLS = ["run", "bit_rate", "packets_sent", "packet_errors", "pre_fec_errors", "pre_fec_bits", "post_fec_errors",
              "post_fec_bits", "adapt2_sha"]


def decode_given(run):
    """adapt-2 on one recording with the scheduled start given -> counts"""
    sys.path.insert(0, SS.HERE)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        import adapt2_ber as A2B
        import adapt_compare as AC
        import adapt_eval as E
        import decode_trx_adapt2 as A2
        d = os.path.join(D, run)
        L, R = E.load(d), AC.receiver_inputs(d)
        res = A2.decode_recording(R["t"], R["X"], R["lead"], R["Ts"], R["frames"], R["ladder_db"], R["sched_start"], A2.Config())
        o = E.score(L, res)
    return dict(run=run, bit_rate=L["bit_rate"], packets_sent=o["frames"], packet_errors=o["per"], pre_fec_errors=o["pre"],
                pre_fec_bits=o["code"], post_fec_errors=o["info_err"], post_fec_bits=o["info"], adapt2_sha=A2B.stamp()["adapt2_sha"])


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--decoder", default="adapt2", choices=("adapt2", "frozen"))
    ap.add_argument("--sync", default="given", choices=("given", "own"), help="adapt-2: start given (default) or its own acquisition")
    ap.add_argument("--no-agar", action="store_true", help="leave out the agar phantom (30 cm, electrodes), the fourth line")
    ap.add_argument("--keep-excluded", action="store_true", help="also draw the sessions listed in EXCLUDE")
    ap.add_argument("--scale", default="linear", choices=("linear", "log"), help="BER and PER axes: linear percent (default) or log")
    ap.add_argument("--err", default="range", choices=("range", "ci95"),
                    help="BER / PER bars: lowest to highest session (default) or 95 %% Clopper-Pearson interval of the pooled "
                         "counts (treats frames / bits as independent: the BER interval is optimistic, errors cluster in frames)")
    ap.add_argument("--style", default="lines", choices=("lines", "bars"), help="BER and PER: lines with range bars (default) or grouped bars")
    ap.add_argument("--ymax-ber", type=float, default=5.0, help="top of the linear BER axis in percent (default 5)")
    ap.add_argument("--ymax-per", type=float, default=20.0, help="top of the linear PER axis in percent (default 20)")
    ap.add_argument("--width", type=float, default=2.35, help="width of one figure / panel in inches (default 2.35)")
    ap.add_argument("--height", type=float, default=1.8, help="height of one figure in inches (default 1.8)")
    ap.add_argument("--font-scale", type=float, default=1.5, help="fonts relative to the paper look's 8 / 7 pt (default 1.5 = 12 / 10.5 pt)")
    ap.add_argument("--preview", action="store_true", help="also save preview_styles.png: lines against bars on one sheet")
    ap.add_argument("--snr-file", default=SS.SNR_FILE)
    ap.add_argument("--out", default=os.path.join(D, "paper_fig_sites_4ask"))
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    given = a.decoder == "adapt2" and a.sync == "given"
    tag = "adapt-2" if a.decoder == "adapt2" else "nopre-2"
    sfx = ("" if given else "_ownsync" if a.decoder == "adapt2" else "_frozen") + ("_noagar" if a.no_agar else "")
    resid = {(r["session"], float(r["bit_rate"])): float(r["median_residual_snr_db"]) for r in csv.DictReader(open(a.snr_file))}
    cache_f = os.path.join(a.out, "adapt2_start_given.csv")
    cache = {r["run"]: r for r in csv.DictReader(open(cache_f))} if os.path.exists(cache_f) else {}

    data, rows_out = {}, []                      # (site, rate) -> per-session lists
    sites = ([] if a.no_agar else [AGAR]) + SITES
    for site, pat, _, _ in sites:
        kept, dropped = SS.load_site(os.path.join(D, pat), tag, False)
        for sname, why in dropped:
            print(f"LEFT OUT  {site}: {sname} - {why}")
        for sname, rows, runs in kept:
            import json
            if sname in EXCLUDE and not a.keep_excluded:
                print(f"EXCLUDED  {site}: {sname} - {EXCLUDE[sname]}")
                continue
            run_of = {r["bit_rate"]: r["run"] for r in json.load(open(os.path.join(D, sname, "summary.json")))["runs"]}
            for r in rows:
                br = r["bit_rate"]
                if given:
                    run = run_of[br]
                    if run not in cache:
                        print(f"  adapt-2, start given: {run} ...", flush=True)
                        cache[run] = {k: str(v) for k, v in decode_given(run).items()}
                        with open(cache_f, "w", newline="") as f:
                            w = csv.DictWriter(f, GIVEN_COLS)
                            w.writeheader()
                            w.writerows(cache[k] for k in sorted(cache))
                    c = {k: int(cache[run][k]) for k in GIVEN_COLS[2:8]}
                else:
                    c = {k: int(r[k]) for k in GIVEN_COLS[2:8]}
                e = data.setdefault((site, br), dict(sessions=[], pe=[], ps=[], be=[], bb=[], snr=[]))
                e["sessions"].append(sname)
                e["pe"].append(c["packet_errors"]); e["ps"].append(c["packets_sent"])
                e["be"].append(c["post_fec_errors"]); e["bb"].append(c["post_fec_bits"])
                if (sname, br) in resid:
                    e["snr"].append(resid[sname, br])
                else:
                    print(f"NO SNR    {site}: {sname} at {br:g} bit/s has no point in the BER-vs-SNR figure")
    rates = sorted({br for _, br in data})

    def spread(num, den):
        if a.err == "ci95":                                # Clopper-Pearson 95 % on the pooled counts (a bar also at 0)
            from scipy.stats import beta
            k, n = sum(num), sum(den)
            lo = beta.ppf(0.025, k, n - k + 1) if k > 0 else 0.0
            hi = beta.ppf(0.975, k + 1, n - k) if k < n else 1.0
            return (100.0 * lo, 100.0 * hi)
        v = [100.0 * n / d for n, d in zip(num, den) if d]
        return (min(v), max(v)) if len(v) > 1 else None

    with open(os.path.join(a.out, f"fig_sites_4ask{sfx}.csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["site", "bit_rate_bps", "sessions", "decoder", "sync", "packet_errors", "packets", "per", "per_per_session",
                    "bit_errors_after_fec", "bits", "ber_after_fec", "ber_per_session", "snr_sessions",
                    "residual_snr_db_median", "residual_snr_db_per_session", "session_names"])
        for site, _, _, _ in sites:
            for br in rates:
                e = data[site, br]
                w.writerow([site, f"{br:g}", len(e["sessions"]), a.decoder, a.sync if a.decoder == "adapt2" else "given",
                            sum(e["pe"]), sum(e["ps"]), f"{sum(e['pe']) / sum(e['ps']):.4f}",
                            " ".join(f"{n}/{d}" for n, d in zip(e["pe"], e["ps"])),
                            sum(e["be"]), sum(e["bb"]), f"{sum(e['be']) / max(sum(e['bb']), 1):.3e}",
                            " ".join(f"{n}/{d}" for n, d in zip(e["be"], e["bb"])), len(e["snr"]),
                            f"{np.median(e['snr']):.2f}" if e["snr"] else "", " ".join(f"{x:.2f}" for x in e["snr"]),
                            " ".join(e["sessions"])])

    step = 2.4                                             # bps between the sites' markers at one bit rate
    figs = (("ber", "Bit error rate (%)", lambda e: 100.0 * sum(e["be"]) / max(sum(e["bb"]), 1), lambda e: spread(e["be"], e["bb"])),
            ("per", "Packet error rate (%)", lambda e: 100.0 * sum(e["pe"]) / sum(e["ps"]), lambda e: spread(e["pe"], e["ps"])),
            ("snr", "Residual SNR (dB)", lambda e: float(np.median(e["snr"])) if e["snr"] else np.nan,
             lambda e: (min(e["snr"]), max(e["snr"])) if len(e["snr"]) > 1 else None))
    FLOOR = dict(ber=1e-4, per=1e-3)                       # bottom of the log axes
    TOP = dict(ber=a.ymax_ber, per=a.ymax_per)             # top of the linear percent axes

    def draw(ax, name, ylab, val, spr, scale, style, legend=True):
        log = scale == "log" and name != "snr"
        bars = style == "bars" and name != "snr"
        for j, (site, _, col, mk) in enumerate(sites):
            y = np.array([val(data[site, br]) for br in rates], float)
            sp = [spr(data[site, br]) for br in rates]
            if bars:                                       # grouped bars: pooled value, the sessions as dots, their range
                wd = 0.8 / len(sites)
                x = np.arange(len(rates)) + (j - (len(sites) - 1) / 2) * wd
                e = [data[site, br] for br in rates]
                runs = [[100.0 * n / d for n, d in zip(q["be" if name == "ber" else "pe"], q["bb" if name == "ber" else "ps"])] for q in e]
                PS.bars(ax, x, y, runs, col, wd * 0.9, label=site)
                continue
            x = np.array(rates, float) + (j - (len(sites) - 1) / 2) * step
            if log:                                        # as fractions; a point with no error cannot sit on a log axis:
                y, sp = y / 100.0, [None if q is None else (q[0] / 100.0, q[1] / 100.0) for q in sp]
                zero = y == 0                              # it is a hollow marker on the bottom line, not joined to the line
                PS.series(ax, x, np.where(zero, np.nan, y), [None if z else q for z, q in zip(zero, sp)],
                          **PS.marks(col, mk, label=site))
                if zero.any():
                    ax.plot(x[zero], np.full(zero.sum(), FLOOR[name]), zorder=4, clip_on=False,
                            **PS.marks(col, mk, hollow=True, ls="none"))
            elif name == "snr":                            # the sessions agree within about 1 dB: the range bars are drawn
                PS.series(ax, x, y, None, **PS.marks(col, mk, label=site))    # OVER the markers with wider caps, or the
                ok = [i for i, q in enumerate(sp) if q is not None and np.isfinite(y[i])]   # markers would hide them
                if ok:
                    ax.errorbar(x[ok], y[ok], yerr=[[y[i] - sp[i][0] for i in ok], [sp[i][1] - y[i] for i in ok]], fmt="none",
                                ecolor=col, elinewidth=0.9, capsize=2.8, capthick=0.9, zorder=6)
            else:
                PS.series(ax, x, y, sp, **PS.marks(col, mk, label=site, clip_on=False))
        if bars:
            ax.set_xticks(range(len(rates)))
            ax.set_xticklabels([f"{r:g}" for r in rates])
            ax.set_xlim(-0.6, len(rates) - 0.4)
        else:
            ax.set_xticks(rates)
            ax.set_xlim(rates[0] - 8, rates[-1] + 8)
        ax.set_xlabel("Bit rate (bps)")
        lab = ylab if not log else ylab.replace(" (%)", "")
        if 0.62 * PS.FS * a.font_scale * len(lab) > 72 * (a.height - 0.75):     # longer than the axis is high: two lines
            w = lab.split(" ")
            lab = " ".join(w[:len(w) // 2]) + "\n" + " ".join(w[len(w) // 2:])
        ax.set_ylabel(lab)
        key = dict(loc="upper right", ncol=2, handlelength=1.1, columnspacing=0.6, handletextpad=0.35, borderaxespad=0.0,
                   prop={"size": 0.88 * PS.FS_TICK * a.font_scale})        # two rows across the top
        if name == "snr":
            ax.set_ylim(10, 25 if legend else 20)          # a 10 dB window, so that the 1 dB range bars can be seen; with
            ax.set_yticks(range(10, 26 if legend else 21, 5))   # the key inside: room for it above the 30 bit/s points
        elif log:
            ax.set_yscale("log")
            ax.set_ylim(FLOOR[name], 1e-1 if name == "ber" else 1.0)
        else:                                              # linear percent axis with a fixed round top several times the
            ax.set_ylim(0, TOP[name])                      # data: a low rate looks low and the sites can still be told apart
            ax.set_yticks(np.linspace(0, TOP[name], 5 if TOP[name] % 4 == 0 else 6))
        if legend:
            ax.legend(**key)
        PS.finish(ax, categorical=bars)

    with plt.rc_context(PS.rc(a.font_scale)):
        for name, ylab, val, spr in figs:                  # the three single figures, narrow: three fit across a page
            fig, ax = PS.figure(a.width, a.height)
            draw(ax, name, ylab, val, spr, a.scale, a.style)
            PS.save(fig, os.path.join(a.out, f"fig_sites_4ask_{name}{sfx}"))
        # the three as one row (a PER, b BER, c SNR) at page width, one key above the panels
        fig, axs = PS.figure(3 * a.width + 0.1, a.height + 0.3, 1, 3, wspace=0.04)
        for ax, letter, k in zip(axs, "abc", (1, 0, 2)):
            draw(ax, *figs[k], a.scale, a.style, legend=False)
            PS.panel(ax, letter, dx=-24, dy=2, scale=a.font_scale)
        h, l = axs[0].get_legend_handles_labels()
        PS.top_legend(fig, h, l, ncol=len(h), prop={"size": PS.FS_TICK * a.font_scale})
        PS.save(fig, os.path.join(a.out, f"fig_sites_4ask_row{sfx}"))
        if a.preview:                                      # one sheet: lines against bars, to choose from
            fig, axs = PS.figure(7.16, 4.7, 2, 2, wspace=0.08, hspace=0.1)
            for r, style in enumerate(("lines", "bars")):
                for c, (name, ylab, val, spr) in enumerate(figs[:2]):
                    draw(axs[r][c], name, ylab, val, spr, "linear", style)
                    PS.note(axs[r][c], "AB"[r] + ("  lines" if r == 0 else "  bars"), x=0.5, y=0.98, ha="center")
            fig.savefig(os.path.join(a.out, f"preview_styles{sfx}.png"), dpi=300)
            plt.close(fig)

    how = "start given" if given or a.decoder == "frozen" else "own synchronisation"
    print(f"decoder {a.decoder} ({how})")
    print(f"{'site':11s} {'bps':>4}  {'PER pooled (per session)':38s}  {'BER after FEC pooled (per session)':52s}  residual SNR")
    for site, _, _, _ in sites:
        for br in rates:
            e = data[site, br]
            print(f"{site:11s} {br:4g}  {sum(e['pe']):>3}/{sum(e['ps']):<3} {100 * sum(e['pe']) / sum(e['ps']):5.2f}%  "
                  f"({' '.join(f'{n}/{d}' for n, d in zip(e['pe'], e['ps'])):22s})  "
                  f"{sum(e['be']):>4}/{sum(e['bb']):<5} {100 * sum(e['be']) / max(sum(e['bb']), 1):6.3f}%  "
                  f"({' '.join(f'{n}/{d}' for n, d in zip(e['be'], e['bb'])):30s})  "
                  + (f"{np.median(e['snr']):.1f} dB ({' '.join(f'{x:.1f}' for x in e['snr'])})" if e["snr"] else "-"))
    print("->", a.out)


if __name__ == "__main__":
    main()
