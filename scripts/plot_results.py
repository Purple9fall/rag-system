#!/usr/bin/env python
"""Vẽ biểu đồ từ kết quả đã lưu (AWFD, SECOM, semiconductor yield, root-cause).

python scripts/plot_results.py                     # mọi thư mục kết quả trong outputs/
python scripts/plot_results.py outputs/awfd/D2     # một thư mục

Ảnh PNG được lưu vào thư mục con plots/ của từng kết quả.
"""
import argparse
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

BLUE, ORANGE = "#2a78d6", "#eb6834"
INK, MUTED, GRID = "#0b0b0b", "#52514e", "#e4e3df"
TOP = 12

plt.rcParams.update({
    "figure.facecolor": "#fcfcfb", "axes.facecolor": "#fcfcfb", "savefig.facecolor": "#fcfcfb",
    "axes.edgecolor": GRID, "axes.labelcolor": MUTED, "xtick.color": MUTED, "ytick.color": MUTED,
    "text.color": INK, "axes.grid": True, "grid.color": GRID, "axes.axisbelow": True,
    "axes.spines.top": False, "axes.spines.right": False, "axes.titlelocation": "left",
    "legend.frameon": False, "lines.linewidth": 2, "font.size": 10,
})


def save(figure, folder: Path, name: str):
    target = folder / "plots"
    target.mkdir(exist_ok=True)
    figure.savefig(target / f"{name}.png", dpi=150, bbox_inches="tight")
    plt.close(figure)
    print(f"  {target / f'{name}.png'}")


def bars(axis, labels, values, color, title):
    """Thanh ngang, giá trị lớn nhất nằm trên cùng."""
    position = np.arange(len(labels))
    axis.barh(position, values, height=0.65, color=color)
    axis.set_yticks(position, labels)
    axis.invert_yaxis()
    axis.set_title(title)
    axis.grid(axis="y", visible=False)


def two_classes(axis, x, y, positive, names):
    """Lớp thiểu số/đáng chú ý khác cả màu lẫn hình, và vẽ sau cùng để không bị che."""
    axis.scatter(x[~positive], y[~positive], s=18, color=BLUE, alpha=0.6, linewidths=0, label=names[0])
    axis.scatter(x[positive], y[positive], s=36, color=ORANGE, marker="D",
                 edgecolors="#fcfcfb", linewidths=0.6, label=names[1])


def plot_awfd(folder: Path):
    data = pd.read_csv(folder / "predictions.csv")
    figure, axis = plt.subplots(figsize=(9, 4.5))
    two_classes(axis, data["rank"].to_numpy(), data.score.to_numpy(), (data.abnormal == 1).to_numpy(),
                ["Bình thường", "Bất thường"])
    if data.alarm.any():
        threshold = data.loc[data.alarm == 1, "score"].min()
        axis.axhline(threshold, color=MUTED, linewidth=1, linestyle="--")
        axis.annotate("ngưỡng báo động", (data["rank"].max(), threshold), ha="right", va="bottom", color=MUTED)
    axis.set_yscale("log")
    axis.set(title="Điểm bất thường của từng lô kiểm tra", xlabel="Thứ hạng (1 = lệch nhất)",
             ylabel="Khoảng cách kNN (thang log)")
    axis.legend()
    save(figure, folder, "scores")

    features = pd.read_csv(folder / "feature_deviation.csv").head(TOP)
    figure, axis = plt.subplots(figsize=(9, 6))
    position = np.arange(len(features))
    for offset, column, color, label in [(-0.2, "normal_deviation", BLUE, "Lô bình thường"),
                                         (0.2, "abnormal_deviation", ORANGE, "Lô bất thường")]:
        axis.barh(position + offset, features[column], height=0.36, color=color, label=label)
    axis.set_yticks(position, features.feature)
    axis.invert_yaxis()
    axis.grid(axis="y", visible=False)
    axis.set(title="Đặc trưng lệch nhiều hơn ở lô bất thường", xlabel="Độ lệch trung bình so với lô bình thường")
    axis.legend()
    save(figure, folder, "features")


def plot_secom(folder: Path):
    data = pd.read_csv(folder / "predictions.csv", parse_dates=["time"])
    figure, axis = plt.subplots(figsize=(10, 4.5))
    two_classes(axis, data.time.to_numpy(), data.fail_probability.to_numpy(), (data.fail == 1).to_numpy(),
                ["Pass", "Fail"])
    axis.set(title="Xác suất fail dự đoán theo thời gian (tập kiểm tra)", ylabel="Xác suất fail")
    axis.legend()
    figure.autofmt_xdate()
    save(figure, folder, "predictions")

    weekly = pd.read_csv(folder / "weekly_yield.csv")
    figure, axis = plt.subplots(figsize=(10, 4.5))
    labels = weekly.week.str.slice(0, 10)
    axis.plot(labels, weekly.actual_yield, color=BLUE, marker="o", label="Thực tế")
    axis.plot(labels, weekly.predicted_yield, color=ORANGE, marker="s", linestyle="--", label="Dự đoán")
    axis.set(title="Yield theo tuần", xlabel="Tuần bắt đầu (số mẫu)", ylabel="Yield")
    axis.set_xticks(range(len(weekly)), [f"{w}\n({n})" for w, n in zip(labels, weekly.samples)])
    axis.legend()
    save(figure, folder, "weekly_yield")

    features = pd.read_csv(folder / "selected_features.csv").head(TOP)
    figure, axis = plt.subplots(figsize=(8, 5))
    bars(axis, features.feature.astype(str), features.importance.abs(), BLUE, "Đặc trưng model dùng nhiều nhất")
    axis.set_xlabel("Độ quan trọng (trị tuyệt đối)")
    save(figure, folder, "features")


def plot_semiconductor(folder: Path):
    data = pd.read_csv(folder / "predictions.csv")
    target = data.columns[3]  # lot_id, wafer_id, technology_node, <yield thật>
    sets = [c for c in data.columns[4:]]
    names = {"node_mean": "Mốc: trung bình theo node", "process": "Chỉ thông số quy trình",
             "with_inspection": "Thêm dữ liệu kiểm tra"}
    figure, axes = plt.subplots(1, len(sets), figsize=(4.2 * len(sets), 4.2), sharex=True, sharey=True,
                                squeeze=False)
    low, high = data[[target, *sets]].min().min(), data[[target, *sets]].max().max()
    for axis, column in zip(axes[0], sets):
        axis.scatter(data[target], data[column], s=14, color=BLUE, alpha=0.5, linewidths=0)
        axis.plot([low, high], [low, high], color=MUTED, linewidth=1, linestyle="--")
        error = (data[column] - data[target]).abs().mean()
        axis.set(title=f"{names.get(column, column)}\nMAE {error:.4f}", xlabel="Yield thực tế")
        axis.set_aspect("equal")
    axes[0][0].set_ylabel("Yield dự đoán")
    save(figure, folder, "actual_vs_predicted")

    importance = pd.read_csv(folder / "importance.csv")
    groups = list(importance.groupby("feature_set", sort=False))
    figure, axes = plt.subplots(1, len(groups), figsize=(6.5 * len(groups), 5), squeeze=False)
    for axis, (name, group) in zip(axes[0], groups):
        group = group.sort_values("mae_increase", ascending=False).head(TOP)
        bars(axis, group.feature, group.mae_increase, BLUE, names.get(name, name))
        axis.set_xlabel("MAE tăng thêm khi xáo cột")
    figure.tight_layout()
    save(figure, folder, "features")


def plot_rootcause(folder: Path):
    ranking = pd.read_csv(folder / "ranking.csv", encoding="utf-8-sig").head(TOP)
    labels = [f"{f}  [{e}]" for f, e in zip(ranking.feature, ranking.evidence)]
    figure, axes = plt.subplots(1, 2, figsize=(12, 5.5), sharey=True)
    bars(axes[0], labels, ranking.mean_abs_shap, BLUE, "SHAP trung bình (trị tuyệt đối)")
    position = np.arange(len(ranking))
    axes[1].barh(position, ranking.permutation_importance, height=0.65, color=BLUE)
    axes[1].set_title("Permutation importance")
    axes[1].grid(axis="y", visible=False)
    figure.suptitle("Xếp hạng nguyên nhân nghi ngờ (không chứng minh quan hệ nhân quả)", x=0.01, ha="left")
    figure.tight_layout()
    save(figure, folder, "ranking")


def plotter_for(folder: Path):
    """Nhận loại kết quả theo tên file."""
    for marker, plotter in [("feature_deviation.csv", plot_awfd), ("weekly_yield.csv", plot_secom),
                            ("importance.csv", plot_semiconductor), ("ranking.csv", plot_rootcause)]:
        if (folder / marker).exists():
            return plotter
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("folders", nargs="*", help="Thư mục kết quả; bỏ trống để quét outputs/")
    args = parser.parse_args()

    folders = [Path(f) for f in args.folders] or sorted({p.parent for p in Path("outputs").rglob("*.csv")})
    done = 0
    for folder in folders:
        plotter = plotter_for(folder)
        if plotter is None:
            if args.folders:
                parser.error(f"{folder}: không thấy file kết quả nào nhận ra được")
            continue
        print(folder)
        try:
            plotter(folder)
            done += 1
        except (OSError, KeyError, ValueError, AttributeError) as exc:
            print(f"  bỏ qua: {type(exc).__name__}: {exc}")
    if not done:
        parser.error("Không vẽ được kết quả nào; hãy chạy các script dự đoán trước")


if __name__ == "__main__":
    main()
