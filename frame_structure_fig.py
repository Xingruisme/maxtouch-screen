"""Frame-structure figure for the current frame (i2o_np), in the style of the paper's Figure 8. Field sizes are read
from i2o_frame.FIELDS, so the figure cannot drift from the code."""
import os
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import i2o_frame as I

F = dict(I.FIELDS)
hdr = [("Src", F["src"]), ("Type", F["type"]), ("Frame no.", F["frame_no"])]
n_hdr = sum(n for _, n in hdr)
top = [("Header", n_hdr), ("Payload", F["payload"]), ("CRC", F["crc"])]
assert n_hdr + F["payload"] + F["crc"] == I.N_INFO == 48 and I.N_CODED == 96

fig, ax = plt.subplots(figsize=(8.6, 4.3), dpi=200)
ax.set_xlim(-0.6, 48.6)
ax.set_ylim(-0.2, 10.4)
ax.axis("off")
kw = dict(ha="center", va="center", fontsize=15, fontweight="bold", family="DejaVu Sans")
lw = 2.0


def box(x, y, w, h, text):
    ax.add_patch(plt.Rectangle((x, y), w, h, fill=False, lw=lw, ec="k"))
    ax.text(x + w / 2, y + h / 2, text, **kw)


# top row: the whole frame, width in info bits
y1, h1 = 5.6, 2.0
x = 0.0
edges = {}
for name, n in top:
    box(x, y1, n, h1, f"{name}\n({n} bits)")
    edges[name] = (x, x + n)
    x += n

# brace over the coded part (= the whole frame)
yb = y1 + h1 + 0.35
ax.plot([0, 0.6, 23.4, 24, 24.6, 47.4, 48], [yb, yb + 0.45, yb + 0.45, yb + 0.9, yb + 0.45, yb + 0.45, yb], color="k", lw=lw,
        solid_joinstyle="round")
ax.text(24, yb + 1.45, f"Rate-1/2 coded: {I.N_INFO} info bits → {I.N_CODED} code bits", **kw)

# bottom row: the header's fields
y0, h0 = 1.6, 2.0
x0, w0 = 6.0, 36.0
x = x0
for name, n in hdr:
    w = w0 * n / n_hdr
    box(x, y0, w, h0, f"{name}\n({n} bits)")
    x += w
a, b = edges["Header"]
for xa, xb in ((a, x0), (b, x0 + w0)):
    ax.plot([xa, xb], [y1, y0 + h0], color="k", lw=1.6, ls=(0, (3, 2)))

ax.text(24, 0.45, "No preamble, no sync word.  On air: 96 symbols (OOK, FSK, 2-ASK) or 48 symbols (4-ASK).",
        ha="center", va="center", fontsize=11.5, family="DejaVu Sans")

fig.subplots_adjust(0.01, 0.01, 0.99, 0.99)
out = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "data_maxtouch", "frame_structure_i2o_np.png")
fig.savefig(out, facecolor="w")
print(out)
