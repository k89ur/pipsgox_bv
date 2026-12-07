from __future__ import annotations

import threading
import uuid
import math
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime

import numpy as np
import pandas as pd
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

app = FastAPI(title="PipsGoX Market Scanners")
_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="scanner")
_jobs: dict[str, dict] = {}
_jobs_lock = threading.Lock()


def _json_value(value):
    if isinstance(value, pd.DataFrame):
        clean = value.astype(object).where(pd.notna(value), None)
        return clean.to_dict(orient="records")
    if isinstance(value, pd.Series):
        clean = value.astype(object).where(pd.notna(value), None)
        return clean.to_dict()
    if isinstance(value, dict):
        return {str(key): _json_value(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_value(item) for item in value]
    if isinstance(value, (np.integer,)):
        return int(value)
    if isinstance(value, (np.floating,)):
        return None if np.isnan(value) else float(value)
    if isinstance(value, float) and math.isnan(value):
        return None
    if isinstance(value, (np.bool_,)):
        return bool(value)
    if value is pd.NaT or value is pd.NA:
        return None
    if isinstance(value, (datetime, date, pd.Timestamp)):
        return value.isoformat()
    return value


def _scan(payload):
    scanner = str(payload.get("scanner", "index")).lower()
    mode = str(payload.get("mode", "eod")).lower()
    if mode not in {"eod", "intraday"}:
        raise ValueError("Mode must be eod or intraday.")

    if scanner in {"stock", "vcp"} and mode == "eod":
        from nse_latest_data import eod_scan_market_open
        if eod_scan_market_open():
            raise ValueError("After Market Scan is unavailable while the NSE Capital Market session is running.")

    settings = payload.get("settings") or {}
    if scanner == "index":
        from index_rs_engine import run_index_scan
        frame, stats = run_index_scan()
        frame["TradingView"] = frame["INDEX"].map(lambda symbol: f"https://www.tradingview.com/chart/?symbol=NSE%3A{symbol}")
        frame["GoCharting"] = frame["INDEX"].map(lambda symbol: f"https://gocharting.com/terminal?ticker=NSE%3A{symbol}")
    elif scanner == "stock":
        import rs_engine
        from fno_stocks import filter_fno_results
        from nse_latest_data import install_nse_latest_close
        from snapshot_cache import install as install_snapshot_cache

        install_snapshot_cache(rs_engine)
        install_nse_latest_close(rs_engine)
        allowed = {
            "min_rs", "max_rs", "near_high_pct", "min_price", "rising_days",
            "use_min_rs", "use_near_high", "use_min_price", "use_ma_rising", "use_minervini",
        }
        frame, stats = rs_engine.run_scan(
            batch_size=rs_engine.DEFAULT_BATCH_SIZE,
            snapshot_mode="intraday" if mode == "intraday" else "eod",
            **{key: value for key, value in settings.items() if key in allowed},
        )
        fno = filter_fno_results(frame)
        fno_symbols = set(fno["Symbol"].astype(str).str.strip().str.upper()) if not fno.empty else set()
        all_results = frame
        frame = all_results.loc[~all_results["Symbol"].astype(str).str.strip().str.upper().isin(fno_symbols)].copy()
        stats["total_matches"] = len(all_results)
        stats["fno_matches"] = len(fno)
        stats["fno_results"] = fno
    elif scanner == "vcp":
        import vcp_engine
        from nse_latest_data import install_nse_latest_close
        from snapshot_cache import install as install_snapshot_cache

        install_snapshot_cache(vcp_engine.rs_engine)
        install_nse_latest_close(vcp_engine.rs_engine)
        allowed = {
            "trend_filter", "use_52w_high", "near_high_pct", "use_52w_low", "prior_low_pct",
            "dma_position_filter", "dma_position_pct", "sma44_position_filter", "sma44_position_pct",
            "low_44sma_filter", "low_44sma_min_pct", "low_44sma_max_pct", "bullish_candle_filter",
            "close_above_44_50_sma_filter", "use_min_rs", "min_rs", "max_rs",
        }
        frame, stats = vcp_engine.run_scan(
            batch_size=vcp_engine.DEFAULT_BATCH_SIZE,
            snapshot_mode="intraday" if mode == "intraday" else "eod",
            **{key: value for key, value in settings.items() if key in allowed},
        )
    else:
        raise ValueError("Unknown scanner. Choose index, stock, or vcp.")

    return {"rows": _json_value(frame), "stats": _json_value(stats)}


def _insights(payload):
    from io import StringIO
    from urllib.parse import quote

    import cloudscraper
    import insights_data
    import insights_deals

    action = str(payload.get("action", "company")).lower()
    if action == "search":
        query = str(payload.get("query", "")).strip()
        if len(query) < 2:
            return {"results": []}
        return {"results": _json_value(insights_data.search_screener(query))}

    symbol = str(payload.get("symbol", "")).strip().upper()
    if not symbol or len(symbol) > 20 or not symbol.replace("&", "").replace("-", "").isalnum():
        raise ValueError("Enter a valid stock symbol.")
    company = insights_data.fetch_screener(symbol)
    company["nse"] = insights_data.fetch_nse(symbol)
    company["deals"] = _json_value(insights_deals.fetch_nse_historical_deals(symbol, days=365))
    try:
        import pandas as pd
        url = f"https://www.nseindia.com/companies-listing/corporate-filings-actions?symbol={quote(symbol)}&tabIndex=equity"
        session = cloudscraper.create_scraper(browser="chrome")
        response = session.get(url, headers={"User-Agent": insights_data.HEADERS["User-Agent"], "Referer": "https://www.nseindia.com/"}, timeout=20)
        response.raise_for_status()
        tables = pd.read_html(StringIO(response.text))
        company["corporate_actions"] = next(
            (table for table in tables if {"PURPOSE", "EX-DATE"}.issubset({str(col).strip().upper() for col in table.columns})),
            pd.DataFrame(),
        )
    except Exception:
        company["corporate_actions"] = pd.DataFrame()
    return _json_value(company)


def _execute(job_id, task, payload):
    with _jobs_lock:
        _jobs[job_id]["status"] = "running"
        _jobs[job_id]["started_at"] = datetime.now().astimezone().isoformat()
    try:
        result = _scan(payload) if task == "scan" else _insights(payload)
        with _jobs_lock:
            _jobs[job_id].update(status="complete", result=result)
    except Exception as exc:
        with _jobs_lock:
            _jobs[job_id].update(status="failed", error=str(exc) or exc.__class__.__name__)
    finally:
        with _jobs_lock:
            _jobs[job_id]["finished_at"] = datetime.now().astimezone().isoformat()


def _submit(task, payload):
    job_id = uuid.uuid4().hex
    with _jobs_lock:
        terminal = [key for key, item in _jobs.items() if item["status"] in {"complete", "failed"}]
        for key in terminal[:-30]:
            _jobs.pop(key, None)
        _jobs[job_id] = {"id": job_id, "task": task, "status": "queued", "created_at": datetime.now().astimezone().isoformat()}
    _executor.submit(_execute, job_id, task, payload)
    return {"id": job_id, "status": "queued"}


@app.get("/")
def home():
    return FileResponse("public/index.html")


@app.get("/api/health")
def health():
    return {"ok": True, "service": "PipsGoX market scanners"}


@app.post("/api/scan")
def start_scan(payload: dict):
    if payload.get("scanner") not in {"index", "stock", "vcp"}:
        raise HTTPException(status_code=400, detail="Choose the Index RS, Stock RS, or VCP scanner.")
    return _submit("scan", payload)


@app.post("/api/insights")
def start_insights(payload: dict):
    return _submit("insights", payload)


@app.post("/api/insights/search")
def search_insights(payload: dict):
    try:
        return _json_value(_insights({**payload, "action": "search"}))
    except Exception as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@app.post("/api/reset")
def reset_cache(payload: dict):
    import rs_engine
    from nse_latest_data import _fetch_latest_nse_close_cached, _fetch_latest_nse_ohlc_cached

    rs_engine.clear_stock_data_cache()
    _fetch_latest_nse_close_cached.cache_clear()
    _fetch_latest_nse_ohlc_cached.cache_clear()
    try:
        from snapshot_cache import clear
        clear()
    except ImportError:
        pass
    return {"message": "In-memory market-data cache cleared."}


@app.get("/api/jobs/{job_id}")
def job_status(job_id: str):
    with _jobs_lock:
        job = _jobs.get(job_id)
        if job is None:
            raise HTTPException(status_code=404, detail="Job not found. The service may have restarted.")
        return dict(job)


app.mount("/", StaticFiles(directory="public", html=True), name="public")

