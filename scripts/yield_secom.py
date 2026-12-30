#!/usr/bin/env python
"""Dự đoán pass/fail và yield trên UCI SECOM.

python scripts/yield_secom.py --csv <đường dẫn>/uci-secom.csv
python scripts/yield_secom.py --data <đường dẫn>/secom.data --labels <đường dẫn>/secom_labels.data
"""
import argparse
import json
from pathlib import Path

from rag.yieldpred.secom import load_secom, load_secom_csv, to_markdown, train_and_evaluate


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--csv", help="Bản gộp một file (uci-secom.csv)")
    parser.add_argument("--data", help="secom.data (bản UCI, đi cùng --labels)")
    parser.add_argument("--labels", help="secom_labels.data")
    parser.add_argument("--features", type=int, default=40, help="Số đặc trưng được chọn")
    parser.add_argument("--alarm-rate", type=float, default=0.2,
                        help="Tỉ lệ mẫu chấp nhận kiểm tra lại (0-1)")
    parser.add_argument("--output", default="outputs/yield_secom")
    args = parser.parse_args()
    if bool(args.csv) == bool(args.data or args.labels) or bool(args.data) != bool(args.labels):
        parser.error("Dùng --csv, hoặc dùng cả --data và --labels")

    try:
        X, y, time = load_secom_csv(args.csv) if args.csv else load_secom(args.data, args.labels)
        result = train_and_evaluate(X, y, time, k=args.features, alarm_rate=args.alarm_rate)
    except (ValueError, FileNotFoundError) as exc:
        parser.error(str(exc))

    folder = Path(args.output)
    folder.mkdir(parents=True, exist_ok=True)
    report = to_markdown(result)
    (folder / "report.md").write_text(report, encoding="utf-8")
    (folder / "metrics.json").write_text(json.dumps(result.metrics, indent=2), encoding="utf-8")
    result.weekly.to_csv(folder / "weekly_yield.csv", index=False)
    result.predictions.to_csv(folder / "predictions.csv", index=False)
    result.features.to_csv(folder / "selected_features.csv", index=False)
    # Bảng cho scripts/rootcause.py: chỉ gồm các cột đã chọn từ tập học.
    table = X[list(result.features.feature)].assign(fail=y, week=time.dt.to_period("W").astype(str))
    table.to_csv(folder / "rootcause_input.csv", index=False)
    print(report)
    print(f"\nĐã lưu: {folder}")


if __name__ == "__main__":
    main()
