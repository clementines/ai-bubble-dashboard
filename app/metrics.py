"""Price, volatility, and options math. No network calls."""

from __future__ import annotations

import math
from datetime import date, datetime

import numpy as np
import pandas as pd


def _finite(value) -> float | None:
    if value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if math.isnan(number) or math.isinf(number):
        return None
    return number


def wilder_rsi(closes: pd.Series, period: int = 14) -> float | None:
    """Classic Wilder RSI. Needs `period` price changes before the first reading."""
    delta = closes.diff().dropna()
    if len(delta) < period:
        return None
    gain = delta.clip(lower=0).to_numpy(dtype=float)
    loss = (-delta.clip(upper=0)).to_numpy(dtype=float)
    avg_gain = float(gain[:period].mean())
    avg_loss = float(loss[:period].mean())
    for index in range(period, len(gain)):
        avg_gain = (avg_gain * (period - 1) + gain[index]) / period
        avg_loss = (avg_loss * (period - 1) + loss[index]) / period
    if avg_loss == 0:
        return 100.0
    rs = avg_gain / avg_loss
    return float(100 - (100 / (1 + rs)))


def average_true_range(
    high: pd.Series, low: pd.Series, close: pd.Series, period: int = 14
) -> float | None:
    previous = close.shift(1)
    true_range = pd.concat(
        [high - low, (high - previous).abs(), (low - previous).abs()],
        axis=1,
    ).max(axis=1)
    true_range = true_range.dropna().to_numpy(dtype=float)
    if len(true_range) < period:
        return None
    value = float(true_range[:period].mean())
    for index in range(period, len(true_range)):
        value = (value * (period - 1) + true_range[index]) / period
    return value


def realized_vol(close: pd.Series, window: int = 20) -> float | None:
    """Annualized standard deviation of log returns, in percent."""
    log_returns = np.log(close / close.shift(1)).dropna()
    if len(log_returns) < window:
        return None
    sample = log_returns.iloc[-window:]
    return float(sample.std(ddof=1) * math.sqrt(252) * 100)


def beta_to(
    close: pd.Series, benchmark: pd.Series, window: int = 60, min_points: int = 40
) -> tuple[float | None, int | None]:
    paired = pd.concat(
        [np.log(close / close.shift(1)), np.log(benchmark / benchmark.shift(1))],
        axis=1,
        keys=["asset", "bench"],
    ).dropna()
    if len(paired) > window:
        paired = paired.iloc[-window:]
    sessions = int(len(paired))
    if sessions < min_points:
        return None, None
    variance = float(paired["bench"].var(ddof=1))
    if variance == 0 or math.isnan(variance):
        return None, None
    covariance = float(paired["asset"].cov(paired["bench"]))
    return covariance / variance, sessions


def trailing_return(close: pd.Series, sessions: int) -> float | None:
    if len(close) <= sessions:
        return None
    latest = float(close.iloc[-1])
    base = float(close.iloc[-1 - sessions])
    if base == 0:
        return None
    return (latest / base - 1) * 100


def drawdown_from_high(close: pd.Series, sessions: int) -> float | None:
    window = close.iloc[-sessions:] if len(close) >= 1 else close
    if len(close) < sessions:
        window = close
    if len(window) < 2:
        return None
    high = float(window.max())
    if high == 0:
        return None
    return (float(window.iloc[-1]) / high - 1) * 100


def sma_last(close: pd.Series, window: int) -> float | None:
    if len(close) < window:
        return None
    return float(close.iloc[-window:].mean())


def distance_pct(price: float | None, reference: float | None) -> float | None:
    if price is None or reference is None or reference == 0:
        return None
    return (price / reference - 1) * 100


def mean_defined(values: list[float | None]) -> tuple[float | None, int]:
    usable = [float(value) for value in values if value is not None]
    if not usable:
        return None, 0
    return sum(usable) / len(usable), len(usable)


def choose_expiry(
    expirations: list[str],
    today: date,
    target_dte: int = 30,
    min_dte: int = 7,
) -> tuple[str, int] | None:
    """Pick the listed expiry closest to `target_dte`, ignoring anything under `min_dte`.

    Falls back to the nearest non-negative expiry if nothing clears `min_dte`.
    """

    def ranked(minimum: int) -> list[tuple[int, int, str]]:
        found = []
        for raw in expirations:
            try:
                expiry = datetime.strptime(raw, "%Y-%m-%d").date()
            except ValueError:
                continue
            dte = (expiry - today).days
            if dte >= minimum:
                found.append((abs(dte - target_dte), dte, raw))
        found.sort()
        return found

    choices = ranked(min_dte) or ranked(0)
    if not choices:
        return None
    _, dte, raw = choices[0]
    return raw, dte


def _quoted_mid(row: dict) -> float | None:
    """Bid-ask mid when the spread is tight enough to be a price."""
    bid = _finite(row.get("bid"))
    ask = _finite(row.get("ask"))
    if bid is None or ask is None or bid <= 0 or ask < bid:
        return None
    mid = (bid + ask) / 2
    spread = ask - bid
    if spread <= max(0.25, mid * 1.25):
        return mid
    return None


def _premium(row: dict, spot: float | None = None) -> float | None:
    mid = _quoted_mid(row)
    if mid is not None:
        return mid
    last = _finite(row.get("last"))
    bid = _finite(row.get("bid")) or 0.0
    ask = _finite(row.get("ask")) or 0.0
    # A last print with a blank market is how stale in-the-money quotes sneak in.
    if last is None or last <= 0 or (bid == 0 and ask == 0):
        return None
    if spot is not None and last >= spot:
        return None
    if bid > 0 and ask >= bid and bid <= last <= ask:
        return last
    if ask > 0 and last <= ask and (bid == 0 or last >= bid):
        return last
    return None


def _iv_percent(row: dict | None, spot: float | None = None) -> float | None:
    if row is None:
        return None
    if spot is not None and _premium(row, spot) is None:
        return None
    raw = _finite(row.get("iv"))
    # Yahoo's impliedVolatility is an annualized decimal. Values under 2% are blank quotes.
    if raw is None or raw < 0.02:
        return None
    return raw * 100


def _nearest(rows: list[dict], target: float, *, side: str | None = None, spot: float | None = None) -> dict | None:
    pool = rows
    if side == "put" and spot is not None:
        pool = [row for row in rows if row["strike"] <= spot * 0.98]
    elif side == "call" and spot is not None:
        pool = [row for row in rows if row["strike"] >= spot * 1.02]
    if not pool:
        return None
    return min(pool, key=lambda row: (abs(row["strike"] - target), row["strike"]))


def premium_tag(iv_rv: float | None) -> str | None:
    if iv_rv is None:
        return None
    if iv_rv >= 1.25:
        return "rich"
    if iv_rv <= 0.80:
        return "light"
    return "even"


def summarize_chain(calls: list[dict], puts: list[dict], spot: float) -> dict | None:
    """At-the-money premium, skew, and put/call balance for one expiry."""
    if spot is None or spot <= 0 or not calls or not puts:
        return None
    call_rows = [row for row in calls if _finite(row.get("strike")) is not None]
    put_rows = [row for row in puts if _finite(row.get("strike")) is not None]
    for row in call_rows + put_rows:
        row["strike"] = float(row["strike"])
    if not call_rows or not put_rows:
        return None

    call_by = {row["strike"]: row for row in call_rows}
    put_by = {row["strike"]: row for row in put_rows}
    common = sorted(set(call_by) & set(put_by))
    both_sides = [
        strike
        for strike in common
        if _premium(call_by[strike], spot) is not None and _premium(put_by[strike], spot) is not None
    ]
    either_side = [
        strike
        for strike in common
        if _premium(call_by[strike], spot) is not None or _premium(put_by[strike], spot) is not None
    ]
    pool = both_sides or either_side
    if pool:
        strike = min(pool, key=lambda value: (abs(value - spot), value))
        call_atm = call_by[strike]
        put_atm = put_by[strike]
    else:
        call_atm = _nearest(call_rows, spot)
        put_atm = _nearest(put_rows, spot)
        if call_atm is None or put_atm is None:
            return None
        strike = call_atm["strike"]

    call_mid = _premium(call_atm, spot)
    put_mid = _premium(put_atm, spot)
    straddle = None
    straddle_pct = None
    if call_mid is not None and put_mid is not None:
        straddle = call_mid + put_mid
        straddle_pct = straddle / spot * 100
        # A straddle worth most of the stock is a bad print, not a priced move.
        if straddle_pct > 80:
            straddle = None
            straddle_pct = None

    call_iv = _iv_percent(call_atm, spot)
    put_iv = _iv_percent(put_atm, spot)
    ivs = [value for value in (call_iv, put_iv) if value is not None]
    atm_iv = sum(ivs) / len(ivs) if ivs else None

    def total(rows: list[dict], key: str) -> float:
        amount = 0.0
        for row in rows:
            value = _finite(row.get(key))
            if value is not None and value > 0:
                amount += value
        return amount

    call_volume = total(call_rows, "volume")
    put_volume = total(put_rows, "volume")
    call_oi = total(call_rows, "oi")
    put_oi = total(put_rows, "oi")

    def ratio(numerator: float, denominator: float) -> float | None:
        if denominator <= 0:
            return None
        return numerator / denominator

    quoted_puts = [row for row in put_rows if _premium(row, spot) is not None]
    quoted_calls = [row for row in call_rows if _premium(row, spot) is not None]
    otm_put = _nearest(quoted_puts, spot * 0.95, side="put", spot=spot)
    otm_call = _nearest(quoted_calls, spot * 1.05, side="call", spot=spot)
    put_wing = _iv_percent(otm_put, spot) if otm_put else None
    call_wing = _iv_percent(otm_call, spot) if otm_call else None
    skew = None
    if put_wing is not None and call_wing is not None:
        skew = put_wing - call_wing

    return {
        "atmStrike": strike,
        "callMid": call_mid,
        "putMid": put_mid,
        "straddleMid": straddle,
        "straddlePct": straddle_pct,
        "callIv": call_iv,
        "putIv": put_iv,
        "atmIv": atm_iv,
        "putVolume": put_volume,
        "callVolume": call_volume,
        "putOi": put_oi,
        "callOi": call_oi,
        "putCallVolume": ratio(put_volume, call_volume),
        "putCallOi": ratio(put_oi, call_oi),
        "skewPts": skew,
        "skewPutStrike": None if otm_put is None else otm_put["strike"],
        "skewCallStrike": None if otm_call is None else otm_call["strike"],
    }


def _listed(symbols: list[str]) -> str:
    names = [str(symbol) for symbol in symbols if symbol]
    if len(names) <= 1:
        return names[0] if names else ""
    if len(names) == 2:
        return f"{names[0]} and {names[1]}"
    return ", ".join(names[:-1]) + ", and " + names[-1]


_COUNT_WORDS = {
    1: "one",
    2: "two",
    3: "three",
    4: "four",
    5: "five",
    6: "six",
    7: "seven",
    8: "eight",
    9: "nine",
}


def _basket_sentence(basket: dict | None) -> str | None:
    if not basket or basket.get("avgReturn20d") is None:
        return None
    members = basket.get("members") or []
    if not members:
        return None
    sentence = f"Equal-weight, {_listed(members)} are {basket['avgReturn20d']:+.1f}% over 20 sessions"
    excess = basket.get("excessVsSmh20d")
    if excess is not None:
        sentence += f" ({excess:+.1f} percentage points versus SMH)"
    drawdown = basket.get("avgDrawdown63d")
    if drawdown is not None:
        sentence += f" and sit {abs(drawdown):.1f}% below the 63-session high."
    else:
        sentence += "."
    return sentence


def regime_notes(
    qqq: dict | None,
    chips_excess: float | None,
    neocloud: dict | None,
    premium: dict | None,
    attention: dict | None,
    tsla: dict | None = None,
    iwm_excess: float | None = None,
    treasury: dict | None = None,
    bhyp: dict | None = None,
    ncld: dict | None = None,
) -> list[dict]:
    """Labeled facts for the tape. Describes the tape and does not recommend a trade."""
    notes: list[dict] = []

    def add(label: str, text: str) -> None:
        notes.append({"label": label, "text": text})

    sentences: list[str] = []
    if qqq and qqq.get("price") is not None:
        dist = qqq.get("distSma50Pct")
        above_50 = qqq.get("aboveSma50")
        above_200 = qqq.get("aboveSma200")
        dist_text = f" ({dist:+.1f}% versus the 50-day)" if dist is not None else ""
        if above_50 and above_200:
            sentences.append(f"QQQ is above its 50-day and 200-day averages{dist_text}.")
        elif above_50 and above_200 is False:
            sentences.append(f"QQQ is above its 50-day average{dist_text} and below its 200-day.")
        elif above_50 is False and above_200:
            sentences.append(f"QQQ is below its 50-day average{dist_text} and above its 200-day.")
        elif above_50 is False and above_200 is False:
            sentences.append(f"QQQ is below its 50-day and 200-day averages{dist_text}.")
        elif above_50:
            sentences.append(
                f"QQQ is above its 50-day average{dist_text}. There are not enough sessions for a 200-day average."
            )
        elif above_50 is False:
            sentences.append(f"QQQ is below its 50-day average{dist_text}.")
        if sentences:
            add("Nasdaq", " ".join(sentences))
            sentences = []

    if chips_excess is not None:
        add("Chips", f"SMH returned {chips_excess:+.1f} percentage points versus QQQ over 20 sessions.")
    if iwm_excess is not None:
        add("Small caps", f"IWM returned {iwm_excess:+.1f} percentage points versus SMH over 20 sessions.")

    members = (neocloud or {}).get("members") or []
    neo_sentence = _basket_sentence(neocloud)
    if neo_sentence:
        add("Neocloud", neo_sentence)

    if premium and premium.get("avgStraddlePct") is not None:
        count = premium.get("count") or 0
        total = len(members)
        basket = f"those {_COUNT_WORDS.get(total, total)} names" if total else "the neocloud names"
        sentence = (
            f"Listed straddles on {count} of {basket} price an average move of "
            f"{premium['avgStraddlePct']:.1f}% through the chosen expiries."
        )
        if premium.get("avgAtmIv") is not None and premium.get("avgIvRv") is not None:
            sentence += (
                f" Average implied vol is {premium['avgAtmIv']:.0f}% and average IV/RV is {premium['avgIvRv']:.2f}."
            )
        elif premium.get("avgIvRv") is not None:
            sentence += f" Average IV/RV on those names is {premium['avgIvRv']:.2f}."
        add("Premium", sentence)

    treasury_sentence = _basket_sentence(treasury)
    if treasury_sentence:
        add("Treasuries", treasury_sentence)

    if tsla and tsla.get("return20d") is not None:
        sentence = f"TSLA is {tsla['return20d']:+.1f}% over 20 sessions"
        if tsla.get("excessReturn20VsSmh") is not None:
            sentence += f" ({tsla['excessReturn20VsSmh']:+.1f} percentage points versus SMH)"
        drawdown = tsla.get("drawdown63d")
        if drawdown is not None:
            sentence += f" and sits {abs(drawdown):.1f}% below its 63-session high."
        else:
            sentence += "."
        if tsla.get("straddlePct") is not None:
            sentence += f" Its listed straddle prices a {tsla['straddlePct']:.1f}% move."
        add("TSLA", sentence)

    if bhyp and bhyp.get("return20d") is not None:
        sentence = f"BHYP is {bhyp['return20d']:+.1f}% over 20 sessions"
        if bhyp.get("excessReturn20VsSmh") is not None:
            sentence += f" ({bhyp['excessReturn20VsSmh']:+.1f} percentage points versus SMH)"
        drawdown = bhyp.get("drawdown63d")
        if drawdown is not None:
            sentence += f" and sits {abs(drawdown):.1f}% below its 63-session high."
        else:
            sentence += "."
        if bhyp.get("straddlePct") is not None:
            sentence += f" Its listed straddle prices a {bhyp['straddlePct']:.1f}% move."
        add("BHYP", sentence)

    if ncld and ncld.get("return20d") is not None:
        sentence = f"NCLD is {ncld['return20d']:+.1f}% over 20 sessions"
        if ncld.get("excessReturn20VsSmh") is not None:
            sentence += f" ({ncld['excessReturn20VsSmh']:+.1f} percentage points versus SMH)"
        drawdown = ncld.get("drawdown63d")
        if drawdown is not None:
            sentence += f" and sits {abs(drawdown):.1f}% below its 63-session high."
        else:
            sentence += "."
        if ncld.get("straddlePct") is not None:
            sentence += f" Its listed straddle prices a {ncld['straddlePct']:.1f}% move."
        add("NCLD", sentence)

    if attention:
        def named(key: str, label: str) -> str:
            count = attention.get(key, 0) or 0
            noun = "headline" if count == 1 else "headlines"
            return f"{count} {label} {noun}"

        bubble_count = attention.get("bubble", 0) or 0
        bubble_noun = "headline" if bubble_count == 1 else "headlines"
        add(
            "AI bubble",
            f"Last 7 days: {named('zitron', 'Ed Zitron')}, {named('burry', 'Michael Burry')}, "
            f"{bubble_count} “AI bubble” {bubble_noun}.",
        )
        dat_count = attention.get("treasury", 0) or 0
        dat_noun = "headline" if dat_count == 1 else "headlines"
        add(
            "Treasury news",
            f"Last 7 days: {named('chanos', 'James Chanos')}, {named('schiff', 'Peter Schiff')}, "
            f"{dat_count} crypto-treasury {dat_noun}.",
        )
    return notes


def regime_summary(
    qqq: dict | None,
    chips_excess: float | None,
    neocloud: dict | None,
    premium: dict | None,
    attention: dict | None,
    tsla: dict | None = None,
    iwm_excess: float | None = None,
    treasury: dict | None = None,
    bhyp: dict | None = None,
    ncld: dict | None = None,
) -> str:
    """One factual paragraph. Describes the tape and does not recommend a trade."""
    return " ".join(
        note["text"]
        for note in regime_notes(
            qqq,
            chips_excess,
            neocloud,
            premium,
            attention,
            tsla,
            iwm_excess,
            treasury,
            bhyp,
            ncld,
        )
    )
