# Debt Bubble Tape

A local desk for watching the AI-infrastructure complex: how loud the skeptics are, how the prices are behaving, and what the listed options are charging.

It tracks QQQ, SMH, IWM, CRWV, NBIS, IREN, WYFI, NCLD, MSTR, BMNR, BTBT, FWDI, ETHA, BSOL, BHYP, and TSLA. The equal-weight neocloud figure is CRWV, NBIS, IREN, and WYFI. The equal-weight treasury figure is MSTR, BMNR, BTBT, and FWDI. IWM is the small-cap benchmark. NCLD is the Roundhill Neocloud ETF. ETHA is the iShares Ether ETF, BSOL is the Bitwise Solana ETF, and BHYP is the Bitwise Hyperliquid ETF. NCLD, ETHA, BSOL, BHYP, and TSLA stay on the tape and out of both averages. A PCA biplot and a t-SNE map show how those names moved together on the sessions they all traded. It does not connect to a broker and it does not place orders. Figures describe the tape. They are not a recommendation to buy, sell, or hold.

## Run

From the repo folder, double-click `start.bat`, or run:

```powershell
.\start.bat
```

The script uses the local `.venv`, creates it and installs `requirements.txt` if that environment is missing, and serves the desk at http://127.0.0.1:8765. If the server is already up, it says so and leaves it running.

The same server can be started by hand:

```powershell
py -3.12 -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python -m uvicorn app.main:app --host 127.0.0.1 --port 8765
```

Open http://127.0.0.1:8765. The first pull downloads daily history and one option chain per name, so give it up to a minute. Refresh pulls again. A successful pull is reused for 15 minutes, and the last good snapshot is kept in `data/` if a later pull fails.

Share counts and average cost stay in this browser (`localStorage` only). Use a negative share count for a short.

## What it shows

- **Attention.** Google News headlines, English Wikipedia pageviews, and Hacker News stories for Ed Zitron, Michael Burry, and the phrase “AI bubble,” and the same three measures for James Chanos, Peter Schiff, and crypto-treasury headlines.
- **Price action.** Day, 20-session, and 60-session returns, strength versus QQQ, drawdown from the recent high, RSI(14), distance from the 50- and 200-session averages, ATR, realized vol, and beta to QQQ. IWM, the neocloud basket, the crypto-treasury basket, NCLD, ETHA, BSOL, BHYP, and TSLA are also compared with SMH over 20 sessions.
- **Options premium.** The expiry nearest 30 days: at-the-money implied vol, IV versus realized vol, straddle price as a percent of spot, put/call open interest and volume, and 5% skew.
- **Position notepad.** Turns ATR and the straddle into dollars for a share count you type in.

Definitions for each figure are in the “How the figures are calculated” section of the page.

## Data limits

Prices and option chains come from Yahoo Finance through `yfinance`. They can be delayed, and a newer listing may have a short history or a thin chain. News counts come from a single Google News RSS page. A missing series stays blank.
