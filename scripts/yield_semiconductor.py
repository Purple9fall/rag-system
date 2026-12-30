#!/usr/bin/env python
"""Dự đoán yield trên bộ Semiconductor Yield Forecasting.

python scripts/yield_semiconductor.py --csv <đường dẫn>/semiconductor_yield_forecasting_data.csv
"""
import argparse
import json
from pathlib import Path

from rag.yieldpred.semiconductor import load_semiconductor, to_markdown, train_and_evaluate


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--csv", required=True)
    parser.add_argument("--output", default="outputs/yield_semiconductor")
    args = parser.parse_args()

    try:
        result = train_and_evaluate(load_semiconductor(args.csv))
    except (ValueError, FileNotFoundError) as exc:
        parser.error(str(exc))

    folder = Path(args.output)
    folder.mkdir(parents=True, exist_ok=True)
    report = to_markdown(result)
    (folder / "report.md").write_text(report, encoding="utf-8")
    (folder / "metrics.json").write_text(json.dumps(result.metrics, indent=2), encoding="utf-8")
    result.predictions.to_csv(folder / "predictions.csv", index=False)
    result.importance.to_csv(folder / "importance.csv", index=False)
    result.low_yield_table.to_csv(folder / "rootcause_input.csv", index=False)
    print(report)
    print(f"\nĐã lưu: {folder}")


if __name__ == "__main__":
    main()
