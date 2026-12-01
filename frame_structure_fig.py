"""Frame-structure figure of an i2o frame, in the style of the paper's Figure 8. Field sizes, preamble and code bits
are read from i2o_frame.LAYOUTS, so the figure cannot drift from the code.

   python frame_structure_fig.py [frame type] [out.png]
       frame type: i2o_np (default), i2o_np8, i2o_r23_p4c4, i2o_r23_c8"""
import os
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import i2o_frame as I

KEY = sys.argv[1] if len(sys.argv) > 1 else I.KEY_NP
assert KEY in I.KEYS and KEY != I.KEY, KEY
F = dict(I.fields(KEY))
NI, NC, NS = I.n_info(KEY), I.n_code(KEY), len(I.LAYOUTS[KEY]["sync"])
hdr = [("Src", F["src"]), ("Type", F["type"]), ("Frame no.", F["frame_no"])]
n_hdr = sum(n for _, n in hdr)
top = [("Header", n_hdr), ("Payload", F["payload"]), ("CRC", F["crc"])]
assert n_hdr + F["payload"] + F["crc"] == NI
rate = "1/2" if NC == 2 * NI else "2/3" if abs(NI / NC - 2 / 3) < 0.03 else f"{NI}/{NC}"

W = 48.0                                        # drawing width of the coded part
PW = 9.0 if NS else 0.0                         # drawing width of the preamble box
fig, ax = plt.subplots(figsize=(8.6 * (W + PW + 1.2) / 49.2, 4.3), dpi=200)
ax.set_xlim(-PW - 0.6, W + 0.6)
ax.set_ylim(-0.2, 10.4)
ax.axis("off")
kw = dict(ha="center", va="center", fontsize=15, fontweight="bold", family="DejaVu Sans")
lw = 2.0


def box(x, y, w, h, text, **over):
    ax.add_patch(plt.Rectangle((x, y), w, h, fill=False, lw=lw, ec="k"))
    ax.text(x + w / 2, y + h / 2, text, **dict(kw, **over))


def brace(x0, x1, y, text, **over):
    m = (x0 + x1) / 2
    ax.plot([x0, x0 + 0.6, m - 0.6, m, m + 0.6, x1 - 0.6, x1], [y, y + 0.45, y + 0.45, y + 0.9, y + 0.45, y + 0.45, y],
            color="k", lw=lw, solid_joinstyle="round")
    ax.text(m, y + 1.45, text, **dict(kw, **over))


# top row: the whole frame; the coded fields share the width in proportion to their bits (at least 9 units each)
y1, h1 = 5.6, 2.0
if NS:
    box(-PW, y1, PW, h1, f"Preamble\n({NS} bits)", fontsize=13)
    brace(-PW, 0, y1 + h1 + 0.35, "Uncoded", fontsize=13)
wid = [max(n, 9.0) for _, n in top]
wid = [w * W / sum(wid) for w in wid]
x, edges = 0.0, {}
for (name, n), w in zip(top, wid):
    box(x, y1, w, h1, f"{name}\n({n} bits)")
    edges[name] = (x, x + w)
    x += w
brace(0, W, y1 + h1 + 0.35, f"Rate-{rate} coded: {NI} info bits → {NC} code bits")

# bottom row: the header's fields
y0, h0 = 1.6, 2.0
x0, w0 = W / 8, W * 0.75
x = x0
for name, n in hdr:
    w = w0 * n / n_hdr
    box(x, y0, w, h0, f"{name}\n({n} bits)")
    x += w
a, b = edges["Header"]
for xa, xb in ((a, x0), (b, x0 + w0)):
    ax.plot([xa, xb], [y1, y0 + h0], color="k", lw=1.6, ls=(0, (3, 2)))

air = NS + NC
note = (f"Preamble {''.join(map(str, I.LAYOUTS[KEY]['sync']))}." if NS else "No preamble, no sync word.") + \
    f"  CRC-{F['crc']}.  On air: {air} symbols (OOK, FSK, 2-ASK) or {air // 2} symbols (4-ASK)."
ax.text((W - PW) / 2, 0.45, note, ha="center", va="center", fontsize=11.5, family="DejaVu Sans")

fig.subplots_adjust(0.01, 0.01, 0.99, 0.99)
out = sys.argv[2] if len(sys.argv) > 2 else os.path.join(HERE, "data_maxtouch", f"frame_structure_{KEY}.png")
fig.savefig(out, facecolor="w")
print(out)
