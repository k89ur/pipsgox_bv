from __future__ import annotations

from typing import Callable, Optional

import numpy as np
import pandas as pd

import rs_engine
from nse_latest_data import install_nse_latest_close

install_nse_latest_close(rs_engine)
DEFAULT_BATCH_SIZE = rs_engine.DEFAULT_BATCH_SIZE


# ---------------------------------------------------------------------------
# Simple VCP qualification model
# ---------------------------------------------------------------------------
# There is intentionally no swing/contraction, volume, breakout, quality,
# stage, score, pivot, or final-contraction logic in this version.
# 44 SMA position is a real qualification condition.


def _clean(frame: pd.DataFrame) -> pd.DataFrame:
    if frame is None or frame.empty or not {"Open", "Close", "High", "Low", "Volume"}.issubset(frame.columns):
        return pd.DataFrame()
    x = frame[["Open", "Close", "High", "Low", "Volume"]].copy()
    x.index = pd.to_datetime(x.index, errors="coerce")
    if getattr(x.index, "tz", None) is not None:
        x.index = x.index.tz_localize(None)
    x = x[~x.index.isna()].sort_index()
    for c in x.columns:
        x[c] = pd.to_numeric(x[c], errors="coerce")
    x = x.replace([np.inf, -np.inf], np.nan).dropna(subset=["Close", "High", "Low"])
    x = x[x.Close > 0]
    x["Volume"] = x.Volume.fillna(0).clip(lower=0)
    return x


def _trend_values(x: pd.DataFrame):
    close = x.Close
    m50 = close.rolling(50).mean()
    m150 = close.rolling(150).mean()
    m200 = close.rolling(200).mean()
    if len(x) < 220 or any(pd.isna(v) for v in (m50.iloc[-1], m150.iloc[-1], m200.iloc[-1], m50.iloc[-21], m150.iloc[-21], m200.iloc[-21])):
        return None

    current = float(close.iloc[-1])
    recent_closes = close.iloc[-20:]
    recent_mas = pd.DataFrame({
        "Close": recent_closes,
        "50DMA": m50.iloc[-20:],
        "150DMA": m150.iloc[-20:],
        "200DMA": m200.iloc[-20:],
    })
    price_above_all_mas_20d = bool(
        recent_mas.notna().all(axis=1).all()
        and (recent_mas["Close"] > recent_mas[["50DMA", "150DMA", "200DMA"]].max(axis=1)).all()
    )
    vals = {
        "50DMA": float(m50.iloc[-1]),
        "150DMA": float(m150.iloc[-1]),
        "200DMA": float(m200.iloc[-1]),
        "50DMA Rising": bool(m50.iloc[-1] > m50.iloc[-21]),
        "150DMA Rising": bool(m150.iloc[-1] > m150.iloc[-21]),
        "200DMA Rising": bool(m200.iloc[-1] > m200.iloc[-21]),
        "Price Above All MAs 20D": price_above_all_mas_20d,
    }
    vals["Trend OK"] = bool(
        current >= vals["50DMA"]
        and current >= vals["150DMA"]
        and current >= vals["200DMA"]
        and vals["50DMA Rising"]
        and vals["150DMA Rising"]
        and vals["200DMA Rising"]
        and vals["Price Above All MAs 20D"]
    )
    return vals


def analyze_vcp(
    symbol,
    frame,
    trend_filter=True,
    use_52w_high=True,
    near_high_pct=5.0,
    use_52w_low=False,
    prior_low_pct=70.0,
    dma_position_filter=True,
    dma_position_pct=15.0,
    sma44_position_filter=True,
    sma44_position_pct=30.0,
    low_44sma_filter=True,
    low_44sma_min_pct=-0.2,
    low_44sma_max_pct=0.2,
    bullish_candle_filter=True,
    close_above_44_50_sma_filter=True,
):
    x = _clean(frame)
    if len(x) < 253:
        return {}

    close = float(x.Close.iloc[-1])

    range52 = x.iloc[-253:-1]
    high52 = float(range52.High.max())
    low52 = float(range52.Low.min())
    tv = _trend_values(x)
    if tv is None:
        return {}

    from_high = (close / high52 - 1.0) * 100 if high52 > 0 else np.nan
    from_low = (close / low52 - 1.0) * 100 if low52 > 0 else np.nan
    dma_distance = (close / tv["50DMA"] - 1.0) * 100 if tv["50DMA"] > 0 else np.nan
    sma44 = float(x.Close.rolling(44).mean().iloc[-1])
    sma44_distance = (close / sma44 - 1.0) * 100 if sma44 > 0 else np.nan
    today_low = float(x.Low.iloc[-1])
    today_open = float(x.Open.iloc[-1])
    today_low_vs_44sma = (today_low / sma44 - 1.0) * 100 if sma44 > 0 else np.nan
    bullish_candle_ok = close > today_open
    close_above_44_50_sma_ok = close > sma44 and close > tv["50DMA"]

    high_ok = (not use_52w_high) or (np.isfinite(from_high) and from_high >= -float(near_high_pct))
    low_ok = (not use_52w_low) or (np.isfinite(from_low) and from_low >= float(prior_low_pct))
    trend_ok = tv["Trend OK"]
    dma_ok = (not dma_position_filter) or (
        np.isfinite(dma_distance) and abs(dma_distance) <= float(dma_position_pct)
    )
    sma44_ok = (not sma44_position_filter) or (
        np.isfinite(sma44_distance)
        and sma44_distance >= 0.0
        and sma44_distance <= float(sma44_position_pct)
    )
    low_44sma_ok = (not low_44sma_filter) or (
        np.isfinite(today_low_vs_44sma)
        and today_low_vs_44sma >= float(low_44sma_min_pct)
        and today_low_vs_44sma <= float(low_44sma_max_pct)
    )
    bullish_candle_pass = (not bullish_candle_filter) or bullish_candle_ok
    close_above_44_50_sma_pass = (not close_above_44_50_sma_filter) or close_above_44_50_sma_ok
    qualified = bool(
        high_ok
        and low_ok
        and dma_ok
        and sma44_ok
        and low_44sma_ok
        and bullish_candle_pass
        and close_above_44_50_sma_pass
        and (trend_ok or not trend_filter)
    )

    return {
        "Symbol": symbol,
        "LTP": close,
        "VCP": qualified,
        "52W High": high52,
        "From 52W High %": from_high,
        "52W Low": low52,
        "From 52W Low %": from_low,
        "50DMA": tv["50DMA"],
        "Price vs 50DMA %": dma_distance,
        "44SMA": sma44,
        "Price vs 44SMA %": sma44_distance,
        "Today Low": today_low,
        "Today Low vs 44SMA %": today_low_vs_44sma,
        "Today Open": today_open,
        "Bullish Candle OK": bullish_candle_ok,
        "Close Above 44&50 SMA OK": close_above_44_50_sma_ok,
        "150DMA": tv["150DMA"],
        "200DMA": tv["200DMA"],
        "50DMA Rising": tv["50DMA Rising"],
        "150DMA Rising": tv["150DMA Rising"],
        "200DMA Rising": tv["200DMA Rising"],
        "Price Above All MAs 20D": tv["Price Above All MAs 20D"],
        "Trend OK": trend_ok,
        "52W High OK": high_ok,
        "52W Low OK": low_ok,
        "50DMA Position OK": dma_ok,
        "44SMA Position OK": sma44_ok,
        "Today Low vs 44SMA OK": low_44sma_ok,
        "Bullish Candle Filter OK": bullish_candle_pass,
        "Close Above 44&50 SMA Filter OK": close_above_44_50_sma_pass,
        "History Days": len(x),
    }


def run_scan(
    trend_filter=True,
    use_52w_high=True,
    near_high_pct=5.0,
    use_52w_low=False,
    prior_low_pct=70.0,
    dma_position_filter=True,
    dma_position_pct=15.0,
    sma44_position_filter=True,
    sma44_position_pct=30.0,
    low_44sma_filter=True,
    low_44sma_min_pct=-0.2,
    low_44sma_max_pct=0.2,
    bullish_candle_filter=True,
    close_above_44_50_sma_filter=True,
    use_min_rs=False,
    min_rs=80,
    max_rs=100,
    batch_size=DEFAULT_BATCH_SIZE,
    snapshot_mode="eod",
    force_refresh=False,
    progress_callback: Optional[Callable] = None,
):
    symbols = rs_engine.get_nse_symbols()
    snap = rs_engine._download_universe(
        symbols,
        batch_size=batch_size,
        snapshot_mode=snapshot_mode,
        force_refresh=force_refresh,
        progress_callback=progress_callback,
    )
    rs_rows = []
    stale_symbols = set(snap.get("stale_data_symbols", []))
    for symbol, frame in snap["data"].items():
        if symbol in stale_symbols:
            continue
        try:
            metrics = rs_engine._metrics(symbol, frame, rising_days=20, snapshot_mode=snapshot_mode)
            if metrics:
                rs_rows.append(metrics)
        except Exception:
            continue
    rs_by_symbol = {}
    if rs_rows:
        rs_df = pd.DataFrame(rs_rows)
        return_columns = ["3M %", "6M %", "9M %", "12M %"]
        rs_df = rs_df.dropna(subset=return_columns).copy()
        if not rs_df.empty:
            rs_df["Raw RS Score"] = (
                rs_df["3M %"] * 0.40
                + rs_df["6M %"] * 0.20
                + rs_df["9M %"] * 0.20
                + rs_df["12M %"] * 0.20
            )
            rs_df["RS Rating"] = rs_engine._percentile_rating(rs_df["Raw RS Score"])
            rs_by_symbol = rs_df.set_index("Symbol")["RS Rating"].to_dict()
    rows = []
    total = len(snap["data"])
    for done, (symbol, frame) in enumerate(snap["data"].items(), 1):
        try:
            r = analyze_vcp(
                symbol,
                frame,
                trend_filter=trend_filter,
                use_52w_high=use_52w_high,
                near_high_pct=near_high_pct,
                use_52w_low=use_52w_low,
                prior_low_pct=prior_low_pct,
                dma_position_filter=dma_position_filter,
                dma_position_pct=dma_position_pct,
                sma44_position_filter=sma44_position_filter,
                sma44_position_pct=sma44_position_pct,
                low_44sma_filter=low_44sma_filter,
                low_44sma_min_pct=low_44sma_min_pct,
                low_44sma_max_pct=low_44sma_max_pct,
                bullish_candle_filter=bullish_candle_filter,
                close_above_44_50_sma_filter=close_above_44_50_sma_filter,
            )
            if r:
                rows.append(r)
        except Exception:
            pass
        if progress_callback and (done == 1 or done % 100 == 0 or done == total):
            progress_callback(done, max(total, 1), f"Analysing VCP · {done:,}/{total:,}")

    if not rows:
        raise RuntimeError("No usable stock data was returned for VCP analysis.")

    df = pd.DataFrame(rows)
    df["RS Rating"] = df["Symbol"].map(rs_by_symbol)
    df = df[df.VCP].copy().reset_index(drop=True)
    if use_min_rs:
        df = df[df["RS Rating"].between(int(min_rs), int(max_rs), inclusive="both")].copy().reset_index(drop=True)
    if not df.empty:
        meta = rs_engine._sector_industry_results(df.Symbol.astype(str).tolist())
        inds = rs_engine._stock_index_results(df.Symbol.astype(str).tolist())
        df["Industry"] = [meta.get(s, ("Not Available", "Not Available"))[1] for s in df.Symbol.astype(str)]
        df["Index"] = [
            " • ".join(v for v in inds.get(s, ("Not Available",) * 5) if v != "Not Available") or "Not Available"
            for s in df.Symbol.astype(str)
        ]

    df["TradingView"] = "https://www.tradingview.com/chart/?symbol=NSE%3A" + df.Symbol.astype(str)
    df["GoCharting"] = "https://gocharting.com/terminal?ticker=NSE%3A" + df.Symbol.astype(str)
    cols = [
        "Symbol", "Index", "Industry", "LTP", "RS Rating",
        "52W High", "From 52W High %", "52W Low", "From 52W Low %",
        "50DMA", "Price vs 50DMA %", "44SMA", "Price vs 44SMA %", "Today Open", "Today Low", "Today Low vs 44SMA %", "150DMA", "200DMA",
        "50DMA Rising", "150DMA Rising", "200DMA Rising", "Price Above All MAs 20D", "Trend OK",
        "52W High OK", "52W Low OK", "50DMA Position OK", "44SMA Position OK", "Today Low vs 44SMA OK",
        "Bullish Candle OK", "Close Above 44&50 SMA OK", "Bullish Candle Filter OK", "Close Above 44&50 SMA Filter OK",
        "History Days", "TradingView", "GoCharting",
    ]
    df = df[[c for c in cols if c in df.columns]]

    stats = {
        "universe": len(symbols),
        "downloaded": snap["downloaded"],
        "coverage": snap["usable_coverage"],
        "usable": snap["usable"],
        "missing_count": snap["missing_count"],
        "short_history_count": snap["short_history_count"],
        "stale_data_count": snap["stale_data_count"],
        "data_date": snap["data_date"],
        "snapshot_mode": snap["mode"],
        "snapshot_day": snap["snapshot_day"],
        "downloaded_at": snap["downloaded_at"],
        "total_candidates": len(rows),
        "matches": len(df),
    }
    return df, stats

# Deployment sync marker: keep UI and engine signatures aligned for the simplified VCP scanner.
