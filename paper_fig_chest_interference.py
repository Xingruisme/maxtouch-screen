"""paper_fig_sites_4ask.py in the same look, with two lines: chest (no interference, 3 sessions) and chest with
interference (2 sessions, 19:29 / 19:36 of 2026-12-01). Run from maxtouch-screen-main; extra args go to the script."""
import os, sys
sys.path.insert(0, os.getcwd())
import paper_fig_sites_4ask as P
P.SITES = [("Chest", "askber_chest_sittingstill_noil_2026*", "#D55E00", "^"),
           ("Chest + interference", "askber_chest_sittingstill_interference_noil_2026*", "#009E73", "o")]
sys.argv = [sys.argv[0], "--no-agar", "--out", os.path.join(P.D, "paper_fig_chest_interference")] + sys.argv[1:]
P.main()
# output names: fig_sites_4ask*_noagar.* -> fig_chest_interference*.*
out = sys.argv[sys.argv.index("--out") + 1]
for f in os.listdir(out):
    if f.startswith("fig_sites_4ask") and "_noagar" in f:
        os.replace(os.path.join(out, f), os.path.join(out, f.replace("fig_sites_4ask", "fig_chest_interference").replace("_noagar", "")))
