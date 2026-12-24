"""Daily prices and listed option chains from Yahoo Finance."""

from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime

import pandas as pd
import yfinance as yf

from app.metrics import (
    average_true_range,
    beta_to,
    choose_expiry,
    distance_pct,
    drawdown_from_high,
    premium_tag,
    realized_vol,
    sma_last,
    summarize_chain,
    trailing_return,
    wilder_rsi,
)

log = logging.getLogger("dashboard.market")

UNIVERSE = [
    {"symbol": "QQQ", "name": "Invesco QQQ", "role": "Nasdaq-100", "group": "benchmark"},
    {"symbol": "SMH", "name": "VanEck Semiconductor", "role": "Chips", "group": "benchmark"},
    {"symbol": "IWM", "name": "iShares Russell 2000", "role": "Small caps", "group": "benchmark"},
    {"symbol": "CRWV", "name": "CoreWeave", "role": "AI cloud", "group": "neocloud"},
    {"symbol": "NBIS", "name": "Nebius", "role": "AI cloud", "group": "neocloud"},
    {"symbol": "IREN", "name": "IREN", "role": "AI cloud and power", "group": "neocloud"},
    {"symbol": "WYFI", "name": "WhiteFiber", "role": "GPU cloud", "group": "neocloud"},
    {"symbol": "NCLD", "name": "Roundhill Neocloud", "role": "Neocloud ETF", "group": "related"},
    {"symbol": "MSTR", "name": "Strategy", "role": "Bitcoin treasury", "group": "treasury"},
    {"symbol": "BMNR", "name": "BitMine", "role": "Ether treasury", "group": "treasury"},
    {"symbol": "BTBT", "name": "Bit Digital", "role": "Ether treasury", "group": "treasury"},
    {"symbol": "FWDI", "name": "Forward Industries", "role": "Solana treasury", "group": "treasury"},
    {"symbol": "ETHA", "name": "iShares Ethereum", "role": "Ether ETF", "group": "related"},
    {"symbol": "BSOL", "name": "Bitwise Solana", "role": "Solana ETF", "group": "related"},
    {"symbol": "BHYP", "name": "Bitwise Hyperliquid", "role": "Hyperliquid ETF", "group": "related"},
    {"symbol": "TSLA", "name": "Tesla", "role": "Autos and autonomy", "group": "related"},
]
NEOCLOUD = ["CRWV", "NBIS", "IREN", "WYFI"]
TREASURY = ["MSTR", "BMNR", "BTBT", "FWDI"]
HISTORY_BARS = 180


def _empty_ticker(meta: dict, error: str) -> dict:
    return {
        "symbol": meta["symbol"],
        "name": meta["name"],
        "role": meta["role"],
        "group": meta["group"],
        "error": error,
        "price": None,
        "changePct": None,
        "open": None,
        "high": None,
        "low": None,
        "volume": None,
        "avgVolume20": None,
        "volumeRatio": None,
        "rsi14": None,
        "atr": None,
        "atrPct": None,
        "sma50": None,
        "sma200": None,
        "distSma50Pct": None,
        "distSma200Pct": None,
        "aboveSma50": None,
        "aboveSma200": None,
        "return20d": None,
        "return60d": None,
        "excessReturn20VsQqq": None,
        "drawdown63d": None,
        "drawdownSessions": None,
        "realizedVol20": None,
        "beta60": None,
        "betaSessions": None,
        "history": [],
        "options": None,
    }


def _round(value, digits: int = 4):
    if value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if pd.isna(number):
        return None
    return round(number, digits)


def slice_symbol(frame: pd.DataFrame | None, symbol: str) -> pd.DataFrame | None:
    if frame is None or frame.empty:
        return None
    columns = frame.columns
    table = None
    if isinstance(columns, pd.MultiIndex):
        for level in range(columns.nlevels):
            if symbol in columns.get_level_values(level):
                table = frame.xs(symbol, axis=1, level=level)
                break
        if table is None:
            return None
    else:
        table = frame
    table = table.copy()
    table.columns = [str(column).strip().title() for column in table.columns]
    if "Close" not in table.columns:
        return None
    table = table.dropna(subset=["Close"])
    if table.empty:
        return None
    table = table[~table.index.duplicated(keep="last")].sort_index()
    return table


def _download_batch(symbols: list[str]) -> pd.DataFrame | None:
    try:
        frame = yf.download(
            symbols,
            period="2y",
            interval="1d",
            auto_adjust=True,
            progress=False,
            group_by="ticker",
            threads=False,
        )
    except Exception:
        log.exception("Batch price download failed")
        return None
    if frame is None or frame.empty:
        return None
    return frame


def _download_one(symbol: str) -> pd.DataFrame | None:
    try:
        frame = yf.download(
            symbol,
            period="2y",
            interval="1d",
            auto_adjust=True,
            progress=False,
            threads=False,
        )
    except Exception:
        log.exception("Price download failed for %s", symbol)
        return None
    return slice_symbol(frame, symbol)


def load_frames(symbols: list[str]) -> dict[str, pd.DataFrame | None]:
    batch = _download_batch(symbols)
    # A single-level frame is one symbol. Using it for every name would paint the same prices everywhere.
    if batch is not None and not isinstance(batch.columns, pd.MultiIndex) and len(symbols) > 1:
        batch = None
    frames: dict[str, pd.DataFrame | None] = {}
    for symbol in symbols:
        sliced = slice_symbol(batch, symbol) if batch is not None else None
        if sliced is None or len(sliced) < 5:
            sliced = _download_one(symbol)
        frames[symbol] = sliced
    return frames


def _history(frame: pd.DataFrame) -> list[dict]:
    close = frame["Close"].astype(float)
    sma50 = close.rolling(50).mean()
    window = frame.iloc[-HISTORY_BARS:]
    sma_window = sma50.iloc[-HISTORY_BARS:]
    rows = []
    for stamp, price, average in zip(window.index, window["Close"], sma_window):
        when = stamp.date().isoformat() if hasattr(stamp, "date") else str(stamp)[:10]
        rows.append(
            {
                "date": when,
                "close": _round(price, 4),
                "sma50": _round(average, 4),
            }
        )
    return rows


def _chain_rows(frame: pd.DataFrame) -> list[dict]:
    rows = []
    for record in frame.to_dict(orient="records"):
        rows.append(
            {
                "strike": record.get("strike"),
                "bid": record.get("bid"),
                "ask": record.get("ask"),
                "last": record.get("lastPrice"),
                "iv": record.get("impliedVolatility"),
                "volume": record.get("volume"),
                "oi": record.get("openInterest"),
            }
        )
    return rows


def load_options(symbol: str, spot: float, today: date | None = None) -> dict:
    today = today or datetime.now().date()
    try:
        ticker = yf.Ticker(symbol)
        expirations = list(ticker.options or [])
    except Exception as exc:
        log.warning("Option expiry list failed for %s: %s", symbol, exc)
        return {"error": f"Option chain unavailable: {exc}"}
    if not expirations:
        return {"error": "No listed expiries returned."}
    chosen = choose_expiry(expirations, today)
    if chosen is None:
        return {"error": "No future expiry returned."}
    expiry, dte = chosen
    try:
        chain = ticker.option_chain(expiry)
    except Exception as exc:
        log.warning("Option chain failed for %s %s: %s", symbol, expiry, exc)
        return {"expiry": expiry, "dte": dte, "error": f"Chain download failed: {exc}"}
    summary = summarize_chain(_chain_rows(chain.calls), _chain_rows(chain.puts), spot)
    if summary is None:
        return {"expiry": expiry, "dte": dte, "spot": _round(spot, 4), "error": "Chain had no usable at-the-money quotes."}
    summary["expiry"] = expiry
    summary["dte"] = dte
    summary["spot"] = _round(spot, 4)
    summary["error"] = None
    for key in (
        "callMid",
        "putMid",
        "straddleMid",
        "straddlePct",
        "callIv",
        "putIv",
        "atmIv",
        "putCallVolume",
        "putCallOi",
        "skewPts",
        "putVolume",
        "callVolume",
        "putOi",
        "callOi",
    ):
        digits = 2 if key in {"putVolume", "callVolume", "putOi", "callOi"} else 4
        summary[key] = _round(summary[key], digits)
    return summary


def build_ticker(meta: dict, frame: pd.DataFrame | None, qqq: pd.DataFrame | None) -> dict:
    if frame is None or frame.empty:
        return _empty_ticker(meta, "No daily prices returned.")
    close = frame["Close"].astype(float)
    high = frame["High"].astype(float) if "High" in frame.columns else close
    low = frame["Low"].astype(float) if "Low" in frame.columns else close
    volume = frame["Volume"].astype(float) if "Volume" in frame.columns else None
    price = float(close.iloc[-1])
    previous = float(close.iloc[-2]) if len(close) > 1 else None
    change = ((price / previous) - 1) * 100 if previous else None
    sma50 = sma_last(close, 50)
    sma200 = sma_last(close, 200)
    atr = average_true_range(high, low, close, 14)
    atr_pct = (atr / price) * 100 if atr is not None and price else None
    return_20 = trailing_return(close, 20)
    qqq_20 = trailing_return(qqq["Close"].astype(float), 20) if qqq is not None else None
    excess = None if return_20 is None or qqq_20 is None else return_20 - qqq_20
    if meta["symbol"] == "QQQ":
        excess = 0.0
    avg_volume = None
    volume_ratio = None
    last_volume = None
    if volume is not None and volume.notna().any():
        last_volume = float(volume.iloc[-1]) if pd.notna(volume.iloc[-1]) else None
        prior = volume.iloc[-21:-1].dropna() if len(volume) > 21 else volume.iloc[:-1].dropna()
        if len(prior) >= 10 and last_volume is not None:
            avg_volume = float(prior.tail(20).mean())
            if avg_volume:
                volume_ratio = last_volume / avg_volume
    beta = None
    beta_sessions = None
    if meta["symbol"] == "QQQ":
        beta, beta_sessions = 1.0, min(60, max(len(close) - 1, 0))
    elif qqq is not None:
        beta, beta_sessions = beta_to(close, qqq["Close"].astype(float), 60)
    realized = realized_vol(close, 20)
    row = _empty_ticker(meta, None)
    row.update(
        {
            "price": _round(price, 4),
            "changePct": _round(change, 4),
            "open": _round(frame["Open"].iloc[-1] if "Open" in frame.columns else None, 4),
            "high": _round(high.iloc[-1], 4),
            "low": _round(low.iloc[-1], 4),
            "volume": _round(last_volume, 0),
            "avgVolume20": _round(avg_volume, 0),
            "volumeRatio": _round(volume_ratio, 4),
            "rsi14": _round(wilder_rsi(close, 14), 2),
            "atr": _round(atr, 4),
            "atrPct": _round(atr_pct, 4),
            "sma50": _round(sma50, 4),
            "sma200": _round(sma200, 4),
            "distSma50Pct": _round(distance_pct(price, sma50), 4),
            "distSma200Pct": _round(distance_pct(price, sma200), 4),
            "aboveSma50": None if sma50 is None else bool(price > sma50),
            "aboveSma200": None if sma200 is None else bool(price > sma200),
            "return20d": _round(return_20, 4),
            "return60d": _round(trailing_return(close, 60), 4),
            "excessReturn20VsQqq": _round(excess, 4),
            "drawdown63d": _round(drawdown_from_high(close, 63), 4),
            "drawdownSessions": min(63, int(len(close))),
            "realizedVol20": _round(realized, 4),
            "beta60": _round(beta, 4),
            "betaSessions": beta_sessions,
            "history": _history(frame),
        }
    )
    options = load_options(meta["symbol"], price)
    realized_value = row["realizedVol20"]
    atm_iv = options.get("atmIv") if isinstance(options, dict) else None
    if realized_value and atm_iv:
        options["ivRv"] = _round(atm_iv / realized_value, 4)
    elif isinstance(options, dict):
        options["ivRv"] = None
    if isinstance(options, dict):
        options["premiumTag"] = premium_tag(options.get("ivRv"))
    row["options"] = options
    return row


def load_market() -> list[dict]:
    symbols = [item["symbol"] for item in UNIVERSE]
    frames = load_frames(symbols)
    qqq = frames.get("QQQ")

    def _one(meta: dict) -> dict:
        try:
            return build_ticker(meta, frames.get(meta["symbol"]), qqq)
        except Exception as exc:
            log.exception("Failed to build %s", meta["symbol"])
            return _empty_ticker(meta, str(exc))

    with ThreadPoolExecutor(max_workers=len(UNIVERSE)) as pool:
        return list(pool.map(_one, UNIVERSE))
