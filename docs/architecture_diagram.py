"""Fog Mode architecture diagram (editable source).
Run:  python architecture_diagram.py   -> architecture.png (hi-res) and architecture.svg
Needs: matplotlib
"""
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, Circle

W, H = 19.0, 10.4
fig, ax = plt.subplots(figsize=(W, H))
ax.set_xlim(0, W); ax.set_ylim(0, H); ax.axis("off")

ORANGE, ORANGE_E = "#FFE3C2", "#E07B00"
BLUE, BLUE_E = "#D6E6FA", "#2A6ACB"
PURPLE, PURPLE_E = "#E6DCF7", "#7040C0"
PINK, PINK_E = "#FAD9E6", "#C0306A"
GREEN, GREEN_E = "#DDF2DD", "#2E8B3E"
GREY, GREY_E = "#EEEEEE", "#666666"
INK = "#444444"

def box(cx, cy, w, h, text, fc, ec, fs=12):
    ax.add_patch(FancyBboxPatch((cx-w/2, cy-h/2), w, h,
                 boxstyle="round,pad=0.02,rounding_size=0.15", fc=fc, ec=ec, lw=2, zorder=3))
    lines = text.split("\n"); L = len(lines)
    ty = cy + (L-1)*0.15
    ax.text(cx, ty, lines[0], ha="center", va="center", fontsize=fs,
            fontweight="bold", color="#1a1a1a", zorder=4)
    if L > 1:
        ax.text(cx, ty-0.22, "\n".join(lines[1:]), ha="center", va="top",
                fontsize=fs-2.5, color="#333333", linespacing=1.35, zorder=4)

def arrow(p1, p2, color=INK, ls="-", lw=2.0, z=2):
    ax.annotate("", xy=p2, xytext=p1, zorder=z,
                arrowprops=dict(arrowstyle="-|>", lw=lw, color=color, ls=ls,
                                shrinkA=0, shrinkB=0, mutation_scale=16))

def elbow(start, lane, ty, end_x, color=INK, lw=2.0):
    """start -> horizontal to lane -> vertical to ty -> horizontal arrow to end_x"""
    sx, sy = start
    ax.plot([sx, lane, lane], [sy, sy, ty], color=color, lw=lw, zorder=2,
            solid_joinstyle="miter", solid_capstyle="butt")
    arrow((lane, ty), (end_x, ty), color=color, lw=lw)

def text(x, y, s, ha="left", va="bottom", fs=9.5, color=INK, style="italic", **kw):
    ax.text(x, y, s, ha=ha, va=va, fontsize=fs, color=color, style=style, zorder=6,
            bbox=dict(fc="white", ec="none", pad=1.0, alpha=0.9), **kw)

def rlabel(p1, p2, s_, t=0.5, off=0.1, fs=9.5):
    import math
    x = p1[0] + (p2[0]-p1[0])*t; y = p1[1] + (p2[1]-p1[1])*t
    ang = math.degrees(math.atan2(p2[1]-p1[1], p2[0]-p1[0]))
    nx, ny = -math.sin(math.radians(ang)), math.cos(math.radians(ang))
    ax.text(x+nx*off, y+ny*off, s_, rotation=ang, rotation_mode="anchor", ha="center",
            va="bottom", fontsize=fs, color=INK, style="italic", zorder=6,
            bbox=dict(fc="white", ec="none", pad=1.0, alpha=0.9))

def num(x, y, n):
    ax.add_patch(Circle((x, y), 0.18, fc="#222222", ec="white", lw=1.5, zorder=8))
    ax.text(x, y-0.01, str(n), ha="center", va="center", color="white",
            fontsize=10.5, fontweight="bold", zorder=9)

# ---------- title ----------
ax.text(W/2, 10.0, "Fog Mode: Architecture", ha="center", fontsize=25, fontweight="bold")
ax.text(W/2, 9.62, "Tiered missed-connection alerts on AWS (train data is simulated)",
        ha="center", fontsize=13, color="#555555")

# ---------- AWS Cloud boundary ----------
ax.add_patch(FancyBboxPatch((3.2, 1.6), 15.5, 7.7,
             boxstyle="round,pad=0.02,rounding_size=0.25", fc="#FCFCFC", ec="#232F3E",
             lw=2.4, ls=(0, (6, 3)), zorder=0))
ax.text(3.45, 9.05, "AWS Cloud  |  region ap-south-1", ha="left", va="center",
        fontsize=12.5, fontweight="bold", color="#232F3E")

# ---------- DynamoDB group ----------
GL, GW = 14.2, 4.25
ax.add_patch(FancyBboxPatch((GL, 2.85), GW, 5.95,
             boxstyle="round,pad=0.02,rounding_size=0.2", fc="#F3F8FE", ec=BLUE_E, lw=2, zorder=1))
ax.text(GL+GW/2, 8.5, "Amazon DynamoDB", ha="center", fontsize=13.5, fontweight="bold", color=BLUE_E)
TX, TW = GL+GW/2, 3.5; TL = TX - TW/2
T = {"alerts": 7.9, "trips": 6.4, "observations": 4.9, "timetable": 3.4}
desc = {"alerts": "alert history", "trips": "alert state, last risk",
        "observations": "delay reports (7-day TTL)", "timetable": "next services"}
for k, y in T.items():
    box(TX, y, TW, 0.85, f"{k}\n{desc[k]}", BLUE, BLUE_E, fs=12)

# ---------- user path ----------
box(1.7, 8.0, 2.4, 1.2, "Browser\nstatic web app", GREY, GREY_E)
ax.text(1.7, 7.15, "Shows the risk gauge,\nalert history and\nnext-service suggestion",
        ha="center", va="top", fontsize=10, color=INK, linespacing=1.4)
ax.text(1.7, 6.1, "Times are stored as\nUTC epoch seconds", ha="center", va="top",
        fontsize=10, color=INK, style="italic", linespacing=1.4)
box(4.9, 8.0, 2.4, 1.2, "API Gateway\nHTTP API", PURPLE, PURPLE_E)
box(8.2, 8.0, 2.6, 1.2, "Lambda: api\n/health, /trips, /sim", ORANGE, ORANGE_E)
arrow((2.9, 8.0), (3.7, 8.0))
arrow((6.1, 8.0), (6.9, 8.0))

# static hosting: Amplify serves the web app to the browser
box(1.7, 9.45, 2.4, 0.8, "AWS Amplify\nstatic hosting", PURPLE, PURPLE_E)
arrow((1.7, 9.05), (1.7, 8.65))

# api -> tables (short diagonals)
arrow((9.5, 8.25), (TL, 8.05))
text(11.2, 8.2, "reads alerts")
arrow((9.5, 7.6), (TL, 6.8))
rlabel((9.5, 7.6), (TL, 6.8), "reads / writes trips", t=0.74, off=0.08)

# ---------- scheduled path ----------
box(4.9, 5.2, 2.4, 1.2, "EventBridge\nScheduler\nevery 1 minute", PURPLE, PURPLE_E)
box(8.2, 6.1, 2.6, 1.2, "Lambda: ingest\nFeedAdapter\n(simulated delays)", ORANGE, ORANGE_E)
box(8.2, 4.1, 2.6, 1.5, "Lambda: evaluator\nrisk engine: P(miss)\n+ alert policy", ORANGE, ORANGE_E)
arrow((6.1, 5.5), (6.9, 6.25), color=PURPLE_E)
arrow((6.1, 4.9), (6.9, 4.3), color=PURPLE_E)

# ingest -> tables (lanes left of evaluator lanes)
elbow((9.5, 6.35), 9.85, 6.0, TL)          # reads trips via status-index
text(11.3, 6.05, "reads active trips (status-index)")
elbow((9.5, 5.85), 10.15, 5.15, TL)         # writes observations
text(11.3, 5.2, "writes delay reports")
num(TL-0.35, 5.15, 1)

# evaluator -> tables (lane order: higher start = more left lane)
elbow((9.5, 4.65), 10.5, 7.6, TL)           # writes alerts
text(11.3, 7.65, "writes alert history")
elbow((9.5, 4.4), 10.8, 6.5, TL)           # conditional update on trips
text(11.25, 6.55, "conditional update on alert_state", fs=9.2)
num(TL-0.35, 6.5, 3)
elbow((9.5, 4.15), 11.1, 4.65, TL)          # reads observations
text(11.4, 4.7, "reads latest report")
num(TL-0.35, 4.65, 2)
arrow((9.5, 3.7), (TL, 3.4))                # reads timetable
text(11.4, 3.68, "reads next services")

# ---------- CloudWatch (logs) ----------
box(4.9, 2.4, 2.4, 0.95, "CloudWatch Logs\nLambda logs", GREEN, GREEN_E)
LANE = 6.5
for y0 in (7.55, 5.7, 3.6):
    ax.plot([6.9, LANE], [y0, y0], color=GREEN_E, lw=1.6, ls=(0, (4, 3)), zorder=2)
ax.plot([LANE, LANE], [7.55, 2.4], color=GREEN_E, lw=1.6, ls=(0, (4, 3)), zorder=2)
arrow((LANE, 2.4), (6.1, 2.4), color=GREEN_E, ls=(0, (4, 3)), lw=1.6)
ax.text(LANE+0.08, 2.65, "logs", fontsize=10, color=GREEN_E, style="italic", rotation=90,
        va="bottom", ha="left")

# ---------- alerts out ----------
box(8.2, 2.35, 2.6, 0.9, "Amazon SNS\ntopic", PINK, PINK_E)
arrow((8.2, 3.35), (8.2, 2.8))
num(8.6, 3.07, 4)
box(12.4, 0.7, 3.4, 0.95, "email subscribers\n(SNS topic)", GREY, GREY_E)
ax.plot([9.5, 12.4], [2.35, 2.35], color=INK, lw=2.0, zorder=2)
arrow((12.4, 2.35), (12.4, 1.18))
text(9.7, 2.45, "WATCH / WARNING / ACT emails")
num(12.4, 1.9, 5)

ax.text(4.2, 0.75, "Simulated train data.\nNo live railway feed is used.", ha="center",
        fontsize=11.5, color="#B00020", fontweight="bold", linespacing=1.4)

plt.savefig("architecture.png", dpi=170, bbox_inches="tight", facecolor="white")
plt.savefig("architecture.svg", bbox_inches="tight", facecolor="white")
print("saved")
