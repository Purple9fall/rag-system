#!/usr/bin/env python
"""Phát hiện lô bất thường trên ST-AWFD (chạy riêng cho D1 hoặc D2).

python scripts/fault_awfd.py --csv <đường dẫn file CSV đã giải nén>
"""
import argparse
import json
from pathlib import Path

from rag.yieldpred.awfd import MIN_POSITIVES, detect, load_awfd, summarize, to_markdown


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--csv", required=True)
    parser.add_argument("--false-alarm", type=float, default=0.05,
                        help="Tỉ lệ lô bình thường chấp nhận bị báo nhầm (0-1)")
    parser.add_argument("--output", help="Mặc định outputs/awfd/<tên file>")
    args = parser.parse_args()

    try:
        X, y, is_test = summarize(load_awfd(args.csv))
        result = detect(X, y, is_test, false_alarm=args.false_alarm)
    except (ValueError, FileNotFoundError) as exc:
        parser.error(str(exc))

    folder = Path(args.output or f"outputs/awfd/{Path(args.csv).stem}")
    folder.mkdir(parents=True, exist_ok=True)
    report = to_markdown(result)
    (folder / "report.md").write_text(report, encoding="utf-8")
    (folder / "metrics.json").write_text(json.dumps(result.metrics, indent=2), encoding="utf-8")
    result.predictions.to_csv(folder / "predictions.csv", index=False)
    result.features.to_csv(folder / "feature_deviation.csv", index=False)
    print(report)
    # Root-cause cần đủ lô bất thường; lấy tập kiểm tra vì tập học không có.
    if result.metrics["test_abnormal"] >= MIN_POSITIVES:
        result.test_table.to_csv(folder / "rootcause_input.csv", index=False)
    else:
        print(f"\nDưới {MIN_POSITIVES} lô bất thường: không tạo rootcause_input.csv")
    print(f"\nĐã lưu: {folder}")


if __name__ == "__main__":
    main()
