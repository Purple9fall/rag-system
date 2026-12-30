"""Dữ liệu GIẢ LẬP để thử luồng phân tích. Không phải số liệu nhà máy."""
import numpy as np
import pandas as pd


def synthetic_process_data(n: int = 400, seed: int = 0) -> pd.DataFrame:
    """Lỗi được cài sẵn: tăng khi nhiệt độ ăn mòn cao hoặc wafer chạy trên máy 'ETCH-B'."""
    rng = np.random.default_rng(seed)
    temperature = rng.normal(65, 4, n)
    tool = rng.choice(["ETCH-A", "ETCH-B", "ETCH-C"], n)
    logit = -1.5 + 0.5 * (temperature - 65) + 2.0 * (tool == "ETCH-B")
    return pd.DataFrame({
        "lot_id": [f"LOT{i // 20:02d}" for i in range(n)],
        "etch_temperature_c": temperature.round(2),
        "etch_tool": tool,
        "chamber_pressure_mtorr": rng.normal(20, 2, n).round(2),
        "gas_flow_sccm": rng.normal(100, 5, n).round(2),
        "queue_time_h": rng.exponential(3, n).round(2),
        "defect": (rng.random(n) < 1 / (1 + np.exp(-logit))).astype(int),
    })
