"""Render the current high-level RAG–EDA orchestrator architecture for reports."""

from pathlib import Path

import matplotlib.pyplot as plt
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch


OUT = Path(__file__).resolve().parent
BLUE = "#0B579C"
INK = "#163149"
PALE = "#E5F3FF"
LINE = "#BFD3E1"
MUTED = "#587189"

plt.rcParams.update({"font.family": "DejaVu Sans", "svg.fonttype": "none"})
fig, ax = plt.subplots(figsize=(15, 9), dpi=170)
fig.patch.set_facecolor("white")
ax.set_xlim(0, 15)
ax.set_ylim(0, 9)
ax.axis("off")


def box(x, y, w, h, title, subtitle="", *, fill=PALE, dashed=False, size=14):
    ax.add_patch(FancyBboxPatch(
        (x, y), w, h, boxstyle="round,pad=0.025,rounding_size=0.16",
        linewidth=1.35, edgecolor=LINE, facecolor=fill,
        linestyle="--" if dashed else "-"))
    ax.text(x + w / 2, y + h * (0.61 if subtitle else 0.5), title,
            ha="center", va="center", fontsize=size, fontweight="bold", color=BLUE)
    if subtitle:
        ax.text(x + w / 2, y + h * 0.28, subtitle,
                ha="center", va="center", fontsize=10.5, color=INK)


def arrow(x1, y1, x2, y2, *, dashed=False, color=MUTED):
    ax.add_patch(FancyArrowPatch((x1, y1), (x2, y2),
                 arrowstyle="-|>", mutation_scale=15, linewidth=1.3,
                 linestyle="--" if dashed else "-", color=color))


ax.text(7.5, 8.72, "KIẾN TRÚC ORCHESTRATOR RAG–EDA", ha="center",
        fontsize=22, fontweight="bold", color=INK)
ax.text(7.5, 8.37, "Thiết kế MMI 2×2: từ yêu cầu đến mô phỏng và đánh giá",
        ha="center", fontsize=11.5, color=MUTED)

box(5.15, 7.17, 4.7, 0.8, "NGƯỜI DÙNG", "Yêu cầu thiết kế · nền tảng · chỉ tiêu")
box(4.55, 5.95, 5.9, 0.88, "SUPERVISOR AGENT",
    "Ghi nhận yêu cầu · gọi các bước chuyên trách")
box(4.55, 4.95, 5.9, 0.62, "CONTROLLER", "Kiểm tra · lưu trạng thái · giới hạn job", size=12)
arrow(7.5, 7.15, 7.5, 6.86)
arrow(7.5, 5.92, 7.5, 5.61)

steps = [
    (0.8, "KNOWLEDGE AGENT", "Tìm bằng chứng"),
    (4.37, "DESIGN AGENT", "Đề xuất tham số"),
    (7.94, "SIMULATION TOOL", "Gửi job tới PC"),
    (11.51, "EVALUATION AGENT", "Giải thích kết quả"),
]
for i, (x, title, subtitle) in enumerate(steps, 1):
    box(x, 3.07, 2.7, 1.13, title, subtitle,
        dashed=(i == 3), size=11.5)
    ax.text(x + 0.18, 4.07, str(i), fontsize=11, fontweight="bold", color=BLUE)
    arrow(x + 2.7, 3.64, x + 3.48, 3.64) if i < 4 else None

ax.plot([7.5, 7.5], [4.94, 4.68], color=MUTED, linewidth=1.2)
ax.plot([2.15, 12.86], [4.68, 4.68], color=MUTED, linewidth=1.2)
for x, _, _ in steps:
    arrow(x + 1.35, 4.67, x + 1.35, 4.24)

systems = [
    (0.8, "RAG", "PostgreSQL · Qdrant"),
    (4.37, "VALIDATION", "Kiểm tra tham số"),
    (7.94, "MEEP TRÊN PC", "Mô phỏng 2D"),
    (11.51, "METRICS", "So với yêu cầu"),
]
for x, title, subtitle in systems:
    box(x, 1.61, 2.7, 0.77, title, subtitle,
        fill="#F7FBFF", size=11)
    arrow(x + 1.35, 3.04, x + 1.35, 2.42)

ax.text(7.5, 0.92, "ĐẦU RA: thiết kế · kết quả mô phỏng · báo cáo",
        ha="center", va="center", fontsize=13, fontweight="bold", color=INK,
        bbox={"boxstyle": "round,pad=0.62", "facecolor": PALE, "edgecolor": LINE})
ax.text(7.5, 0.31,
        "Hiện trạng: tối đa 1 job mỗi phiên. Vòng tối ưu nhiều lần là hướng phát triển.",
        ha="center", fontsize=10.5, color=MUTED)

for ext in ("svg", "pdf", "png"):
    fig.savefig(OUT / f"orchestrator-architecture.{ext}",
                bbox_inches="tight", pad_inches=0.16, facecolor="white")
plt.close(fig)
