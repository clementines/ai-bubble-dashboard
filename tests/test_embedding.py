"""Joint-return PCA and t-SNE. No network."""

from __future__ import annotations

import unittest
from datetime import date, timedelta

import numpy as np

from app.embedding import joint_embedding


def _ticker(symbol: str, closes: np.ndarray, start: date = date(2026, 6, 1)) -> dict:
    history = []
    day = start
    for close in closes:
        history.append({"date": day.isoformat(), "close": float(close)})
        day += timedelta(days=1)
    return {"symbol": symbol, "history": history}


def _prices(returns: np.ndarray) -> np.ndarray:
    return 100 * np.exp(np.cumsum(returns))


class EmbeddingTests(unittest.TestCase):
    def test_names_that_share_a_factor_point_the_same_way(self):
        rng = np.random.default_rng(1)
        sessions = 80
        market = rng.normal(size=sessions)
        other = rng.normal(size=sessions)
        noise = 0.05
        tickers = [
            _ticker("QQQ", _prices(market + noise * rng.normal(size=sessions))),
            _ticker("SMH", _prices(market + noise * rng.normal(size=sessions))),
            _ticker("IREN", _prices(other + noise * rng.normal(size=sessions))),
            _ticker("WYFI", _prices(other + noise * rng.normal(size=sessions))),
        ]
        result = joint_embedding(tickers)
        self.assertIsNone(result["error"])
        self.assertEqual(result["sessions"], sessions - 1)
        arrows = {row["symbol"]: np.array([row["pc1"], row["pc2"]]) for row in result["arrows"]}

        def cosine(a, b):
            return float(np.dot(a, b) / (np.linalg.norm(a) * np.linalg.norm(b)))

        self.assertGreater(cosine(arrows["QQQ"], arrows["SMH"]), 0.9)
        self.assertGreater(cosine(arrows["IREN"], arrows["WYFI"]), 0.9)
        self.assertLess(abs(cosine(arrows["QQQ"], arrows["IREN"])), 0.5)
        self.assertEqual(len(result["pca"]), sessions - 1)
        self.assertEqual(len(result["tsne"]), sessions - 1)
        self.assertGreater(result["explained"][0] + result["explained"][1], 70)
        self.assertIn("PC1", result["reading"])

    def test_short_history_is_reported_instead_of_invented(self):
        rng = np.random.default_rng(2)
        long = _prices(rng.normal(size=40))
        result = joint_embedding(
            [
                _ticker("QQQ", long),
                _ticker("SMH", long * 1.01),
                _ticker("TSLA", long * 0.98),
                _ticker("NCLD", _prices(rng.normal(size=5))),
            ]
        )
        self.assertIsNone(result["error"])
        self.assertEqual(result["skipped"], ["NCLD"])
        self.assertNotIn("NCLD", result["symbols"])

    def test_too_little_overlap_returns_an_error(self):
        rng = np.random.default_rng(3)
        early = _ticker("QQQ", _prices(rng.normal(size=30)), start=date(2026, 1, 1))
        middle = _ticker("SMH", _prices(rng.normal(size=30)), start=date(2026, 3, 1))
        late = _ticker("IREN", _prices(rng.normal(size=30)), start=date(2026, 5, 1))
        result = joint_embedding([early, middle, late])
        self.assertIsNotNone(result["error"])


if __name__ == "__main__":
    unittest.main()
