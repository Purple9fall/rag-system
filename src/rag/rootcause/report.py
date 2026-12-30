"""Xuất kết quả phân tích nguyên nhân gốc ra CSV, Markdown và biểu đồ."""
from pathlib import Path

from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure

from .analysis import RootCauseResult


def to_markdown(result: RootCauseResult, top: int = 10) -> str:
    lines = [
        "# Phân tích nguyên nhân gốc",
        "",
        f"- Số wafer: {result.n_samples} (lỗi: {result.n_defect})",
        f"- AUC kiểm tra chéo: {result.auc:.2f} (0.5 là đoán ngẫu nhiên)",
        "",
        "| Hạng | Đặc trưng | SHAP TB | Permutation | Tương quan | q-value | Chiều ảnh hưởng | Bằng chứng |",
        "|---:|---|---:|---:|---|---:|---|---|",
    ]
    for rank, row in enumerate(result.ranking.head(top).itertuples(), 1):
        name = str(row.feature).replace("|", "/")
        direction = row.direction.replace("|", "/")
        lines.append(
            f"| {rank} | {name} | {row.mean_abs_shap:.3f} | {row.permutation_importance:.3f} "
            f"| {row.association:+.2f} ({row.association_type}) | {row.q_value:.2g} "
            f"| {direction} | {row.evidence} |")
    lines += ["", "## Lưu ý", *[f"- {w}" for w in result.warnings]]
    return "\n".join(lines)


def save_report(result: RootCauseResult, folder: str | Path, top: int = 10) -> Path:
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    result.ranking.to_csv(folder / "ranking.csv", index=False, encoding="utf-8-sig")
    (folder / "report.md").write_text(to_markdown(result, top), encoding="utf-8")

    shown = result.ranking.head(top).iloc[::-1]
    figure = Figure(figsize=(8, 0.45 * len(shown) + 1.5))
    FigureCanvasAgg(figure)
    axes = figure.subplots()
    axes.barh([str(f) for f in shown["feature"]], shown["mean_abs_shap"])
    axes.set_xlabel("mean |SHAP| (xác suất lỗi)")
    axes.set_title(f"Feature ranking (CV AUC = {result.auc:.2f})")
    figure.tight_layout()
    figure.savefig(folder / "ranking.png", dpi=150)
    return folder
