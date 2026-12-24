"""Unit tests for indicator and options math. No network."""

from __future__ import annotations

import unittest
from datetime import date

import numpy as np
import pandas as pd

from app.metrics import (
    average_true_range,
    beta_to,
    choose_expiry,
    drawdown_from_high,
    premium_tag,
    regime_summary,
    summarize_chain,
    trailing_return,
    wilder_rsi,
)


class RsiTests(unittest.TestCase):
    def test_hand_computed_short_series(self):
        closes = pd.Series([10, 11, 12, 11, 10], dtype=float)
        # period 3: first three changes +1, +1, -1, then -1.
        # avg gain 4/9, avg loss 5/9, RS 0.8, RSI 44.444...
        self.assertAlmostEqual(wilder_rsi(closes, 3), 44.444444, places=3)

    def test_rising_series_is_high(self):
        closes = pd.Series([float(i) for i in range(1, 40)])
        self.assertGreater(wilder_rsi(closes), 90)


class RangeTests(unittest.TestCase):
    def test_drawdown_from_window_high(self):
        close = pd.Series([10, 12, 11, 9], dtype=float)
        self.assertAlmostEqual(drawdown_from_high(close, 10), -25.0)

    def test_trailing_return(self):
        close = pd.Series([100, 110, 90], dtype=float)
        self.assertAlmostEqual(trailing_return(close, 2), -10.0)

    def test_atr_is_positive(self):
        high = pd.Series([11, 12, 13, 12, 14], dtype=float)
        low = pd.Series([9, 10, 11, 10, 12], dtype=float)
        close = pd.Series([10, 11, 12, 11, 13], dtype=float)
        self.assertGreater(average_true_range(high, low, close, 3), 0)


class BetaTests(unittest.TestCase):
    def test_double_log_moves_are_beta_two(self):
        steps = np.array([1.01, 0.99, 1.02, 0.98, 1.015, 0.995] * 12)
        bench = pd.Series(np.r_[100.0, 100.0 * np.cumprod(steps)])
        stock = pd.Series(np.r_[50.0, 50.0 * np.cumprod(steps**2)])
        beta, sessions = beta_to(stock, bench, window=60)
        self.assertEqual(sessions, 60)
        self.assertAlmostEqual(beta, 2.0, places=2)


class OptionTests(unittest.TestCase):
    def test_choose_expiry_near_thirty_days(self):
        today = date(2026, 11, 24)
        expirations = ["2026-11-27", "2026-12-18", "2027-01-15"]
        expiry, dte = choose_expiry(expirations, today)
        self.assertEqual(expiry, "2026-12-18")
        self.assertEqual(dte, 24)

    def test_chain_summary(self):
        calls = [
            {"strike": 100, "bid": 2.0, "ask": 2.2, "last": 2.1, "iv": 0.20, "volume": 10, "oi": 100},
            {"strike": 105, "bid": 1.0, "ask": 1.2, "last": 1.1, "iv": 0.18, "volume": 5, "oi": 40},
        ]
        puts = [
            {"strike": 100, "bid": 2.0, "ask": 2.4, "last": 2.2, "iv": 0.22, "volume": 20, "oi": 150},
            {"strike": 95, "bid": 1.5, "ask": 1.7, "last": 1.6, "iv": 0.30, "volume": 8, "oi": 60},
        ]
        summary = summarize_chain(calls, puts, spot=100)
        self.assertAlmostEqual(summary["straddleMid"], 4.3, places=4)
        self.assertAlmostEqual(summary["straddlePct"], 4.3, places=4)
        self.assertAlmostEqual(summary["atmIv"], 21.0, places=4)
        self.assertAlmostEqual(summary["putCallVolume"], 28 / 15, places=4)
        self.assertAlmostEqual(summary["putCallOi"], 210 / 140, places=4)
        self.assertAlmostEqual(summary["skewPts"], 12.0, places=4)
        self.assertEqual(premium_tag(1.4), "rich")
        self.assertEqual(premium_tag(0.7), "light")
        self.assertEqual(premium_tag(1.0), "even")

    def test_blank_in_the_money_quote_is_not_the_straddle(self):
        # A zero market and a last print near the stock price should not set the straddle.
        calls = [
            {"strike": 5, "bid": 0, "ask": 0, "last": 6.50, "iv": 0.00001, "volume": 0, "oi": 0},
            {"strike": 7.5, "bid": 0.45, "ask": 0.80, "last": 0.52, "iv": 1.298832, "volume": 5, "oi": 151},
        ]
        puts = [
            {"strike": 6, "bid": 0.35, "ask": 0.70, "last": 0.40, "iv": 1.27, "volume": 1, "oi": 8},
            {"strike": 7.5, "bid": 0.50, "ask": 1.60, "last": 1.34, "iv": 0.796877, "volume": 3, "oi": 107},
        ]
        summary = summarize_chain(calls, puts, spot=6.735)
        self.assertEqual(summary["atmStrike"], 7.5)
        self.assertAlmostEqual(summary["straddlePct"], 1.675 / 6.735 * 100, places=2)
        self.assertGreater(summary["atmIv"], 50)
        self.assertLess(summary["straddlePct"], 40)


class SummaryTests(unittest.TestCase):
    def test_tsla_sentence_stays_out_of_the_neocloud_count(self):
        text = regime_summary(
            None,
            None,
            {
                "members": ["CRWV", "NBIS", "IREN", "WYFI"],
                "avgReturn20d": -12.0,
                "avgDrawdown63d": -30.0,
            },
            {"avgStraddlePct": 25.0, "count": 4, "avgAtmIv": 110.0, "avgIvRv": 0.7},
            None,
            tsla={
                "return20d": -8.2,
                "excessReturn20VsSmh": 3.4,
                "drawdown63d": -22.0,
                "straddlePct": 12.5,
            },
            iwm_excess=-3.5,
        )
        self.assertIn("Equal-weight, CRWV, NBIS, IREN, and WYFI are -12.0%", text)
        self.assertIn("4 of those four names", text)
        self.assertIn("TSLA is -8.2% over 20 sessions", text)
        self.assertIn("12.5% move", text)
        self.assertIn("IWM returned -3.5 percentage points versus SMH", text)
        self.assertIn("3.4 percentage points versus SMH", text)
        self.assertNotIn("NCLD", text)
        self.assertNotIn("WGMI", text)
        self.assertNotIn("FWDI", text)
        self.assertNotIn("BHYP", text)

    def test_bhyp_sentence_stays_out_of_the_treasury_average(self):
        text = regime_summary(
            None,
            None,
            None,
            None,
            None,
            treasury={
                "members": ["MSTR", "BMNR", "BTBT", "FWDI"],
                "avgReturn20d": -5.5,
                "excessVsSmh20d": -6.1,
            },
            bhyp={
                "return20d": 4.2,
                "excessReturn20VsSmh": 7.1,
                "drawdown63d": -11.0,
                "straddlePct": 18.4,
            },
        )
        self.assertIn("Equal-weight, MSTR, BMNR, BTBT, and FWDI are -5.5%", text)
        self.assertIn("BHYP is +4.2% over 20 sessions", text)
        self.assertIn("7.1 percentage points versus SMH", text)
        self.assertIn("18.4% move", text)
        self.assertNotIn("BHYP", "Equal-weight, MSTR, BMNR, BTBT, and FWDI are -5.5%")

    def test_ncld_sentence_stays_out_of_the_neocloud_average(self):
        text = regime_summary(
            None,
            None,
            {
                "members": ["CRWV", "NBIS", "IREN", "WYFI"],
                "avgReturn20d": -12.0,
                "excessVsSmh20d": -4.0,
            },
            None,
            None,
            ncld={
                "return20d": -6.4,
                "excessReturn20VsSmh": -1.8,
                "drawdown63d": -28.0,
                "straddlePct": 16.2,
            },
        )
        self.assertIn("Equal-weight, CRWV, NBIS, IREN, and WYFI are -12.0%", text)
        self.assertIn("NCLD is -6.4% over 20 sessions", text)
        self.assertIn("-1.8 percentage points versus SMH", text)
        self.assertIn("16.2% move", text)
        self.assertNotIn("NCLD", "Equal-weight, CRWV, NBIS, IREN, and WYFI are -12.0%")

    def test_spot_etfs_stay_out_of_the_treasury_average(self):
        text = regime_summary(
            None,
            None,
            None,
            None,
            None,
            treasury={
                "members": ["MSTR", "BMNR", "BTBT", "FWDI"],
                "avgReturn20d": -5.5,
                "excessVsSmh20d": -6.1,
            },
            etha={
                "return20d": -3.1,
                "excessReturn20VsSmh": -1.2,
                "drawdown63d": -18.0,
                "straddlePct": 11.4,
            },
            bsol={
                "return20d": 2.6,
                "excessReturn20VsSmh": 4.0,
                "drawdown63d": -22.5,
                "straddlePct": 14.8,
            },
        )
        self.assertIn("Equal-weight, MSTR, BMNR, BTBT, and FWDI are -5.5%", text)
        self.assertIn("ETHA is -3.1% over 20 sessions", text)
        self.assertIn("BSOL is +2.6% over 20 sessions", text)
        self.assertIn("4.0 percentage points versus SMH", text)
        self.assertIn("11.4% move", text)
        self.assertIn("14.8% move", text)
        self.assertNotIn("ETHA", "Equal-weight, MSTR, BMNR, BTBT, and FWDI are -5.5%")
        self.assertNotIn("BSOL", "Equal-weight, MSTR, BMNR, BTBT, and FWDI are -5.5%")

    def test_treasury_average_is_separate_from_the_neocloud_names(self):
        text = regime_summary(
            None,
            None,
            {"members": ["CRWV", "NBIS", "IREN", "WYFI"], "avgReturn20d": -1.0, "excessVsSmh20d": -2.4},
            None,
            {
                "zitron": 2,
                "burry": 10,
                "bubble": 8,
                "chanos": 4,
                "schiff": 6,
                "treasury": 3,
            },
            treasury={
                "members": ["MSTR", "BMNR", "BTBT", "FWDI"],
                "avgReturn20d": -5.5,
                "avgDrawdown63d": -22.0,
                "excessVsSmh20d": -6.1,
            },
        )
        self.assertIn("Equal-weight, CRWV, NBIS, IREN, and WYFI are -1.0%", text)
        self.assertIn("-2.4 percentage points versus SMH", text)
        self.assertIn("Equal-weight, MSTR, BMNR, BTBT, and FWDI are -5.5%", text)
        self.assertIn("-6.1 percentage points versus SMH", text)
        self.assertIn("4 James Chanos headlines", text)
        self.assertIn("6 Peter Schiff headlines", text)
        self.assertIn("3 crypto-treasury headlines", text)
        self.assertIn("2 Ed Zitron headlines", text)


if __name__ == "__main__":
    unittest.main()
