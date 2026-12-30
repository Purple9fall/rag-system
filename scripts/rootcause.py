#!/usr/bin/env python
"""Phân tích nguyên nhân gốc từ CSV.

python scripts/rootcause.py --demo
python scripts/rootcause.py --csv process.csv --target defect --group lot_id --ignore wafer_id
python scripts/rootcause.py --csv process.csv --target defect_class --positive 4
"""
import argparse

import pandas as pd

from rag.rootcause.analysis import analyze
from rag.rootcause.demo import synthetic_process_data
from rag.rootcause.report import save_report, to_markdown


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--csv", help="Mỗi dòng một wafer")
    source.add_argument("--demo", action="store_true", help="Dùng dữ liệu giả lập")
    parser.add_argument("--target", default="defect", help="Cột kết quả lỗi")
    parser.add_argument("--positive", help="Giá trị được coi là lỗi, nếu cột target không phải 0/1")
    parser.add_argument("--group", help="Cột lô (lot)")
    parser.add_argument("--ignore", nargs="*", default=[], help="Cột không đưa vào phân tích")
    parser.add_argument("--top", type=int, default=10)
    parser.add_argument("--output", default="outputs/rootcause")
    args = parser.parse_args()

    if args.demo:
        print("DỮ LIỆU GIẢ LẬP: chỉ để thử luồng.\n")
        data, group = synthetic_process_data(), args.group or "lot_id"
    else:
        data, group = pd.read_csv(args.csv, sep=None, engine="python", encoding="utf-8-sig"), args.group
    try:
        result = analyze(data, args.target, args.positive, group, tuple(args.ignore))
    except ValueError as exc:
        parser.error(str(exc))
    print(to_markdown(result, args.top))
    print(f"\nĐã lưu: {save_report(result, args.output, args.top)}")


if __name__ == "__main__":
    main()
