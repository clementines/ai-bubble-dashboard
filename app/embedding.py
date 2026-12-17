"""PCA biplot and t-SNE of aligned daily log returns.

Each session is one point in a space with one axis per ticker. The names are the
variables on the biplot. The window is the sessions every included name has in common.
"""

from __future__ import annotations

import math

import numpy as np
from sklearn.manifold import TSNE

MIN_RETURNS = 20


def _round(value: float, digits: int = 4) -> float:
    return round(float(value), digits)


def _history_map(ticker: dict) -> dict[str, float]:
    series = {}
    for row in ticker.get("history") or []:
        close = row.get("close")
        date = row.get("date")
        if date and close is not None and close > 0:
            series[str(date)[:10]] = float(close)
    return series


def aligned_log_returns(tickers: list[dict]) -> tuple[list[str], list[str], np.ndarray, list[str]]:
    """Return symbols, return dates, and a (sessions x names) log-return matrix.

    Names with fewer than `MIN_RETURNS` closes are left out. Dates are the
    intersection of the remaining histories.
    """
    included: list[tuple[str, dict[str, float]]] = []
    skipped: list[str] = []
    for ticker in tickers:
        symbol = ticker.get("symbol")
        if not symbol:
            continue
        series = _history_map(ticker)
        if len(series) < MIN_RETURNS + 1:
            skipped.append(symbol)
            continue
        included.append((symbol, series))
    if len(included) < 3:
        raise ValueError("Not enough names with price history for a joint embedding.")

    common = set(included[0][1])
    for _, series in included[1:]:
        common &= set(series)
    dates = sorted(common)
    if len(dates) < MIN_RETURNS + 1:
        raise ValueError("The names do not share enough sessions for a joint embedding.")

    symbols = [symbol for symbol, _ in included]
    closes = np.array([[series[day] for symbol, series in included] for day in dates], dtype=float)
    returns = np.diff(np.log(closes), axis=0)
    if not np.isfinite(returns).all():
        good = np.isfinite(returns).all(axis=1)
        returns = returns[good]
        ret_dates = [day for day, keep in zip(dates[1:], good) if keep]
    else:
        ret_dates = dates[1:]
    if len(ret_dates) < MIN_RETURNS:
        raise ValueError("Too few complete sessions remained after dropping missing returns.")
    return symbols, ret_dates, returns, skipped


def _standardize(returns: np.ndarray) -> np.ndarray:
    center = returns.mean(axis=0)
    scale = returns.std(axis=0, ddof=1)
    if np.any(scale == 0) or not np.isfinite(scale).all():
        raise ValueError("One of the names has no return variation in this window.")
    return (returns - center) / scale


def _pca(standardized: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Symmetric biplot coordinates plus correlation loadings and variance shares.

    Scores and loadings both use sqrt(singular value), so they share a frame
    before the display scale is applied to the arrows.
    """
    observations, _names = standardized.shape
    u_matrix, singular, vt_matrix = np.linalg.svd(standardized, full_matrices=False)
    explained = (singular**2) / np.sum(singular**2)
    scores = u_matrix[:, :2] * np.sqrt(singular[:2])
    raw_loadings = vt_matrix[:2, :].T * np.sqrt(singular[:2])
    correlations = vt_matrix[:2, :].T * singular[:2] / math.sqrt(observations - 1)
    return scores, raw_loadings, correlations, explained


def _arrow_scale(scores: np.ndarray, loadings: np.ndarray) -> float:
    score_radius = float(np.percentile(np.linalg.norm(scores, axis=1), 90))
    load_radius = float(np.max(np.linalg.norm(loadings, axis=1)))
    if score_radius == 0 or load_radius == 0:
        return 1.0
    return 0.9 * score_radius / load_radius


def _pc1_sentence(symbols: list[str], correlations: np.ndarray) -> str:
    positive = [symbol for symbol, loading in zip(symbols, correlations[:, 0]) if loading >= 0]
    negative = [symbol for symbol, loading in zip(symbols, correlations[:, 0]) if loading < 0]
    if not negative or not positive:
        return "Every name loads on PC1 with the same sign, so the first component is a move these names shared."
    return (
        "PC1 splits the names. "
        f"{', '.join(positive)} load positive and {', '.join(negative)} load negative."
    )


def _tsne(standardized: np.ndarray) -> tuple[np.ndarray, int]:
    observations = standardized.shape[0]
    perplexity = int(min(20, max(5, (observations - 1) // 3)))
    if perplexity >= observations:
        perplexity = max(2, observations // 3)
    embedded = TSNE(
        n_components=2,
        perplexity=perplexity,
        init="pca",
        random_state=0,
        learning_rate="auto",
    ).fit_transform(standardized)
    return embedded, perplexity


def _points(dates: list[str], coords: np.ndarray) -> list[dict]:
    last = max(len(dates) - 1, 1)
    rows = []
    for index, (day, xy) in enumerate(zip(dates, coords)):
        rows.append(
            {
                "date": day,
                "x": _round(xy[0], 4),
                "y": _round(xy[1], 4),
                "t": _round(index / last, 4),
            }
        )
    return rows


def joint_embedding(tickers: list[dict]) -> dict:
    """PCA biplot and t-SNE for the aligned daily log returns."""
    try:
        symbols, dates, returns, skipped = aligned_log_returns(tickers)
        standardized = _standardize(returns)
        scores, loadings, correlations, explained = _pca(standardized)
        scale = _arrow_scale(scores, loadings)
        embedded, perplexity = _tsne(standardized)
    except ValueError as exc:
        return {"error": str(exc)}

    arrows = []
    for index, symbol in enumerate(symbols):
        arrows.append(
            {
                "symbol": symbol,
                "x": _round(loadings[index, 0] * scale, 4),
                "y": _round(loadings[index, 1] * scale, 4),
                "pc1": _round(correlations[index, 0], 4),
                "pc2": _round(correlations[index, 1], 4),
            }
        )
    pc1 = float(explained[0] * 100)
    pc2 = float(explained[1] * 100) if len(explained) > 1 else 0.0
    window = f"{dates[0]} to {dates[-1]}"
    skipped_note = ""
    if skipped:
        skipped_note = f" Left out for lack of history: {', '.join(skipped)}."
    reading = (
        f"Each point is one session from {window} ({len(dates)} sessions), "
        "the dates when every included name has a close. "
        "Returns are log changes, standardized so a more volatile name does not set the scale. "
        f"PC1 explains {pc1:.0f}% of that variation and PC2 explains {pc2:.0f}%. "
        f"Arrows are the names, resized so they share the frame with the daily points. "
        "Names whose arrows point the same way tended to move together in this window. "
        f"{_pc1_sentence(symbols, correlations)}"
        f"{skipped_note}"
    )
    return {
        "error": None,
        "sessions": len(dates),
        "start": dates[0],
        "end": dates[-1],
        "symbols": symbols,
        "skipped": skipped,
        "explained": [_round(pc1, 2), _round(pc2, 2)],
        "arrowScale": _round(scale, 3),
        "perplexity": perplexity,
        "reading": reading,
        "arrows": arrows,
        "pca": _points(dates, scores),
        "tsne": _points(dates, embedded),
    }
