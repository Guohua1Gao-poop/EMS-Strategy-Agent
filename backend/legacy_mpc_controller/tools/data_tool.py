"""Utilities for reading source Excel files and exporting normalized JSON."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, Iterable, Optional

import pandas as pd


DEFAULT_OUTPUT_PATH = Path("data/processed/input.json")


def _pick_column(df: pd.DataFrame, candidates: Iterable[str], field_name: str) -> str:
    """Return the first matching column name from a candidate list."""

    normalized = {str(column).strip().lower(): str(column) for column in df.columns}
    for candidate in candidates:
        key = candidate.strip().lower()
        if key in normalized:
            return normalized[key]
    raise ValueError(f"{field_name} column not found. Available columns: {list(df.columns)}")


def _resample_power_series(
    df: pd.DataFrame,
    time_col: str,
    value_col: str,
    freq: str,
    method: str = "interpolate",
) -> pd.DataFrame:
    """Resample irregular power data to a uniform interval."""

    data = df[[time_col, value_col]].copy()
    data[time_col] = pd.to_datetime(data[time_col], errors="coerce")
    data[value_col] = pd.to_numeric(data[value_col], errors="coerce")
    data = data.dropna(subset=[time_col]).sort_values(time_col)
    data = data.drop_duplicates(subset=[time_col], keep="last")
    data = data.set_index(time_col)

    out = data.resample(freq).mean()
    if method == "interpolate":
        out[value_col] = out[value_col].interpolate(method="time").ffill().bfill()
    elif method == "ffill":
        out[value_col] = out[value_col].ffill().bfill()
    else:
        raise ValueError(f"Unsupported resample method: {method}")

    return out.reset_index()


def read_price_excel(price_path: str | Path, interval_seconds: int = 30) -> pd.DataFrame:
    """Read and upsample price data to a unified time interval."""

    freq = f"{interval_seconds}s"
    price_df = pd.read_excel(price_path, sheet_name=0)
    col_date = _pick_column(price_df, ["date", "日期"], "price date")
    col_time = _pick_column(price_df, ["time", "时间"], "price time")
    col_buy = _pick_column(
        price_df,
        ["buy_price", "purchase_price", "buy"],
        "buy price",
    )
    col_sell = _pick_column(
        price_df,
        ["sell_price", "sale_price", "sell"],
        "sell price",
    )

    date_str = pd.to_datetime(price_df[col_date], errors="coerce").dt.strftime("%Y-%m-%d")
    time_str = price_df[col_time].astype(str).str.strip()
    timestamp = pd.to_datetime(date_str + " " + time_str, errors="coerce")
    fallback_timestamp = pd.to_datetime(price_df[col_date], errors="coerce")

    price_df = price_df.copy()
    price_df["timestamp"] = timestamp.fillna(fallback_timestamp)
    price_df["price_buy"] = pd.to_numeric(price_df[col_buy], errors="coerce")
    price_df["price_sell"] = pd.to_numeric(price_df[col_sell], errors="coerce")

    return (
        price_df[["timestamp", "price_buy", "price_sell"]]
        .dropna(subset=["timestamp"])
        .sort_values("timestamp")
        .drop_duplicates(subset=["timestamp"], keep="last")
        .set_index("timestamp")
        .resample(freq)
        .ffill()
        .bfill()
        .reset_index()
    )


def read_pv_excel(
    pv_path: str | Path,
    interval_seconds: int = 30,
    scale: Optional[float] = None,
) -> pd.DataFrame:
    """Read PV data and normalize the power unit to kW."""

    raw = pd.read_excel(pv_path, sheet_name=0)
    time_col = _pick_column(raw, ["time", "timestamp", "时间"], "pv time")
    power_col = _pick_column(
        raw,
        ["PV_Pw", "pv_pw", "pv_p", "pv", "pv_kw", "光伏功率"],
        "pv power",
    )

    pv_df = _resample_power_series(
        raw,
        time_col=time_col,
        value_col=power_col,
        freq=f"{interval_seconds}s",
        method="interpolate",
    ).rename(columns={time_col: "timestamp", power_col: "pv_kw"})

    if scale is None:
        scale = 0.001 if pv_df["pv_kw"].quantile(0.99) > 1000 else 1.0
    pv_df["pv_kw"] = pv_df["pv_kw"] * float(scale)
    return pv_df


def read_load_excel(
    load_path: str | Path,
    interval_seconds: int = 30,
    scale: Optional[float] = None,
) -> pd.DataFrame:
    """Read load data and normalize the power unit to kW."""

    raw = pd.read_excel(load_path, sheet_name=0)
    time_col = _pick_column(raw, ["时间", "time", "timestamp"], "load time")
    power_col = _pick_column(
        raw,
        ["load", "load_pw", "load_p", "load_kw", "负荷", "负载", "负载功率"],
        "load power",
    )

    load_df = _resample_power_series(
        raw,
        time_col=time_col,
        value_col=power_col,
        freq=f"{interval_seconds}s",
        method="interpolate",
    ).rename(columns={time_col: "timestamp", power_col: "load_kw"})

    if scale is None:
        scale = 0.001 if load_df["load_kw"].quantile(0.99) > 1000 else 1.0
    load_df["load_kw"] = load_df["load_kw"] * float(scale)
    return load_df


def build_input_dataframe(
    pv_path: str | Path,
    load_path: str | Path,
    price_path: str | Path,
    interval_seconds: int = 30,
    pv_scale: Optional[float] = None,
    load_scale: Optional[float] = None,
) -> pd.DataFrame:
    """Build a normalized input dataframe from the three Excel sources."""

    price_df = read_price_excel(price_path=price_path, interval_seconds=interval_seconds)
    pv_df = read_pv_excel(pv_path=pv_path, interval_seconds=interval_seconds, scale=pv_scale)
    load_df = read_load_excel(
        load_path=load_path,
        interval_seconds=interval_seconds,
        scale=load_scale,
    )

    start = max(
        price_df["timestamp"].min(),
        pv_df["timestamp"].min(),
        load_df["timestamp"].min(),
    )
    end = min(
        price_df["timestamp"].max(),
        pv_df["timestamp"].max(),
        load_df["timestamp"].max(),
    )
    if pd.isna(start) or pd.isna(end) or start >= end:
        raise ValueError("No overlapping time range among price, pv, and load files.")

    base_index = pd.DataFrame(
        {"timestamp": pd.date_range(start=start, end=end, freq=f"{interval_seconds}s")}
    )
    merged = (
        base_index.merge(price_df, on="timestamp", how="left")
        .merge(pv_df, on="timestamp", how="left")
        .merge(load_df, on="timestamp", how="left")
        .sort_values("timestamp")
        .reset_index(drop=True)
    )

    merged["price_buy"] = merged["price_buy"].ffill().bfill()
    merged["price_sell"] = merged["price_sell"].ffill().bfill()
    merged["pv_kw"] = merged["pv_kw"].interpolate(method="linear").ffill().bfill()
    merged["load_kw"] = merged["load_kw"].interpolate(method="linear").ffill().bfill()

    merged = merged.dropna(subset=["timestamp", "price_buy", "price_sell", "pv_kw", "load_kw"])
    return merged


def dataframe_to_payload(df: pd.DataFrame) -> Dict[str, Any]:
    """Convert a normalized dataframe into the repository JSON payload format."""

    records = []
    for row in df.itertuples(index=False):
        records.append(
            {
                "time": pd.Timestamp(row.timestamp).isoformat(),
                "price_buy": float(row.price_buy),
                "price_sell": float(row.price_sell),
                "pv_kw": float(row.pv_kw),
                "load_kw": float(row.load_kw),
            }
        )
    return {"records": records}


def export_input_json(
    pv_path: str | Path,
    load_path: str | Path,
    price_path: str | Path,
    output_path: str | Path = DEFAULT_OUTPUT_PATH,
    interval_seconds: int = 30,
    pv_scale: Optional[float] = None,
    load_scale: Optional[float] = None,
) -> Path:
    """Read source Excel files and export normalized input JSON."""

    df = build_input_dataframe(
        pv_path=pv_path,
        load_path=load_path,
        price_path=price_path,
        interval_seconds=interval_seconds,
        pv_scale=pv_scale,
        load_scale=load_scale,
    )
    payload = dataframe_to_payload(df)

    output = Path(output_path)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return output


__all__ = [
    "DEFAULT_OUTPUT_PATH",
    "build_input_dataframe",
    "dataframe_to_payload",
    "export_input_json",
    "read_load_excel",
    "read_price_excel",
    "read_pv_excel",
]
