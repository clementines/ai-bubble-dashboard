"""Assemble one dashboard snapshot and keep the last good copy on disk."""

from __future__ import annotations

import json
import logging
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

from app.embedding import joint_embedding
from app.market import NEOCLOUD, TREASURY, load_market
from app.metrics import mean_defined, regime_notes
from app.sentiment import load_sentiment

log = logging.getLogger("dashboard.service")

ROOT = Path(__file__).resolve().parents[1]
CACHE_PATH = ROOT / "data" / "last_snapshot.json"
TTL_SECONDS = 15 * 60

_lock = threading.Lock()
_memory = {"at": 0.0, "data": None}


def _mark_smh_excess(tickers: list[dict]) -> None:
    smh = next((row for row in tickers if row.get("symbol") == "SMH"), None)
    smh_20 = None if smh is None else smh.get("return20d")
    for row in tickers:
        if row.get("symbol") == "SMH":
            row["excessReturn20VsSmh"] = 0.0 if smh_20 is not None else None
        elif row.get("return20d") is None or smh_20 is None:
            row["excessReturn20VsSmh"] = None
        else:
            row["excessReturn20VsSmh"] = round(row["return20d"] - smh_20, 4)


def _by_symbol(tickers: list[dict]) -> dict[str, dict]:
    return {row["symbol"]: row for row in tickers}


def _attention_counts(topics: list[dict]) -> dict:
    counts = {}
    for topic in topics:
        counts[topic["id"]] = topic.get("news7d") or 0
    return counts


def _build_regime(tickers: list[dict], topics: list[dict]) -> dict:
    lookup = _by_symbol(tickers)
    qqq = lookup.get("QQQ") or {}
    smh = lookup.get("SMH") or {}
    chips = None
    if smh.get("return20d") is not None and qqq.get("return20d") is not None:
        chips = round(smh["return20d"] - qqq["return20d"], 4)
    iwm = lookup.get("IWM") or {}
    small = None
    if iwm.get("return20d") is not None and smh.get("return20d") is not None:
        small = round(iwm["return20d"] - smh["return20d"], 4)

    neo_rows = [lookup[symbol] for symbol in NEOCLOUD if symbol in lookup]
    avg_return, return_count = mean_defined([row.get("return20d") for row in neo_rows])
    avg_drawdown, drawdown_count = mean_defined([row.get("drawdown63d") for row in neo_rows])
    avg_atr, atr_count = mean_defined([row.get("atrPct") for row in neo_rows])
    neocloud = {
        "members": NEOCLOUD,
        "avgReturn20d": None if avg_return is None else round(avg_return, 4),
        "returnCount": return_count,
        "avgDrawdown63d": None if avg_drawdown is None else round(avg_drawdown, 4),
        "drawdownCount": drawdown_count,
        "avgAtrPct": None if avg_atr is None else round(avg_atr, 4),
        "atrCount": atr_count,
        "excessVsSmh20d": None,
    }
    if neocloud["avgReturn20d"] is not None and smh.get("return20d") is not None:
        neocloud["excessVsSmh20d"] = round(neocloud["avgReturn20d"] - smh["return20d"], 4)

    treasury_rows = [lookup[symbol] for symbol in TREASURY if symbol in lookup]
    treasury_return, treasury_return_count = mean_defined([row.get("return20d") for row in treasury_rows])
    treasury_drawdown, treasury_drawdown_count = mean_defined([row.get("drawdown63d") for row in treasury_rows])
    treasury = {
        "members": TREASURY,
        "avgReturn20d": None if treasury_return is None else round(treasury_return, 4),
        "returnCount": treasury_return_count,
        "avgDrawdown63d": None if treasury_drawdown is None else round(treasury_drawdown, 4),
        "drawdownCount": treasury_drawdown_count,
        "excessVsSmh20d": None,
    }
    if treasury["avgReturn20d"] is not None and smh.get("return20d") is not None:
        treasury["excessVsSmh20d"] = round(treasury["avgReturn20d"] - smh["return20d"], 4)

    option_rows = []
    for row in neo_rows:
        options = row.get("options") or {}
        if options.get("error") and options.get("straddlePct") is None:
            continue
        option_rows.append(options)
    avg_straddle, straddle_count = mean_defined([row.get("straddlePct") for row in option_rows])
    avg_iv, iv_count = mean_defined([row.get("atmIv") for row in option_rows])
    avg_ratio, ratio_count = mean_defined([row.get("ivRv") for row in option_rows])
    premium = {
        "count": straddle_count,
        "ivCount": iv_count,
        "ratioCount": ratio_count,
        "avgStraddlePct": None if avg_straddle is None else round(avg_straddle, 4),
        "avgAtmIv": None if avg_iv is None else round(avg_iv, 4),
        "avgIvRv": None if avg_ratio is None else round(avg_ratio, 4),
    }

    def _related(symbol: str) -> dict | None:
        row = lookup.get(symbol) or {}
        options = row.get("options") or {}
        if row.get("price") is None:
            return None
        return {
            "price": row.get("price"),
            "changePct": row.get("changePct"),
            "return20d": row.get("return20d"),
            "excessReturn20VsQqq": row.get("excessReturn20VsQqq"),
            "excessReturn20VsSmh": None
            if row.get("return20d") is None or smh.get("return20d") is None
            else round(row["return20d"] - smh["return20d"], 4),
            "drawdown63d": row.get("drawdown63d"),
            "distSma50Pct": row.get("distSma50Pct"),
            "atrPct": row.get("atrPct"),
            "straddlePct": options.get("straddlePct"),
            "atmIv": options.get("atmIv"),
            "dte": options.get("dte"),
        }

    tsla = _related("TSLA")
    bhyp = _related("BHYP")
    ncld = _related("NCLD")
    etha = _related("ETHA")
    bsol = _related("BSOL")

    attention = _attention_counts(topics) if topics else None
    notes = regime_notes(
        qqq if qqq.get("price") is not None else None,
        chips,
        neocloud if neocloud["avgReturn20d"] is not None else None,
        premium if premium["avgStraddlePct"] is not None else None,
        attention,
        tsla,
        small,
        treasury if treasury["avgReturn20d"] is not None else None,
        bhyp,
        ncld,
        etha,
        bsol,
    )
    summary = " ".join(note["text"] for note in notes)
    return {
        "qqq": {
            "price": qqq.get("price"),
            "changePct": qqq.get("changePct"),
            "rsi14": qqq.get("rsi14"),
            "distSma50Pct": qqq.get("distSma50Pct"),
            "distSma200Pct": qqq.get("distSma200Pct"),
            "aboveSma50": qqq.get("aboveSma50"),
            "aboveSma200": qqq.get("aboveSma200"),
            "realizedVol20": qqq.get("realizedVol20"),
        },
        "chipsExcess20d": chips,
        "smhChangePct": smh.get("changePct"),
        "iwmExcess20d": small,
        "iwmChangePct": iwm.get("changePct"),
        "neocloud": neocloud,
        "treasury": treasury,
        "premium": premium,
        "tsla": tsla,
        "bhyp": bhyp,
        "ncld": ncld,
        "etha": etha,
        "bsol": bsol,
        "attention": attention,
        "notes": notes,
        "summary": summary,
    }


def build_snapshot() -> dict:
    market_error = None
    sentiment_error = None
    tickers: list[dict] = []
    topics: list[dict] = []
    try:
        tickers = load_market()
        _mark_smh_excess(tickers)
    except Exception as exc:
        log.exception("Market load failed")
        market_error = str(exc)
    try:
        topics = load_sentiment()
    except Exception as exc:
        log.exception("Attention load failed")
        sentiment_error = str(exc)
    if not tickers and market_error and not topics:
        raise RuntimeError(market_error)
    try:
        structure = joint_embedding(tickers) if tickers else {"error": "No prices to embed."}
    except Exception as exc:
        log.exception("Embedding failed")
        structure = {"error": str(exc)}
    return {
        "generatedAt": datetime.now(timezone.utc).isoformat(),
        "stale": False,
        "marketError": market_error,
        "sentimentError": sentiment_error,
        "sources": {
            "prices": "Yahoo Finance daily bars, split-adjusted, via yfinance. The latest close is the reference price. Quotes can be delayed.",
            "options": "Yahoo Finance option chain nearest 30 days out (at least 7 days when that exists). Mid is the bid-ask average when both are present, otherwise the last trade.",
            "attention": "Google News RSS (one page, about 100 items), English Wikipedia pageviews, and Hacker News stories from the last 30 days.",
            "structure": "PCA biplot and t-SNE of standardized daily log returns on the sessions every included name has in common.",
        },
        "regime": _build_regime(tickers, topics),
        "structure": structure,
        "sentiment": topics,
        "tickers": tickers,
    }


def _read_disk() -> dict | None:
    if not CACHE_PATH.exists():
        return None
    try:
        return json.loads(CACHE_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        log.exception("Could not read the saved snapshot")
        return None


def _write_disk(payload: dict) -> None:
    try:
        CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
        CACHE_PATH.write_text(json.dumps(payload), encoding="utf-8")
    except OSError:
        log.exception("Could not save the snapshot")


def get_snapshot(force: bool = False) -> dict:
    now = time.time()
    with _lock:
        cached = _memory["data"]
        if not force and cached is not None and now - _memory["at"] < TTL_SECONDS:
            return cached
        try:
            payload = build_snapshot()
        except Exception as exc:
            stale = cached or _read_disk()
            if stale:
                stale = dict(stale)
                stale["stale"] = True
                stale["error"] = str(exc)
                return stale
            raise
        _memory["data"] = payload
        _memory["at"] = time.time()
        _write_disk(payload)
        return payload
