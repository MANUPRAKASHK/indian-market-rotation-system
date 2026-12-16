"""All-NSE scanner: relative strength vs Nifty 500, with acceleration.

Install:  pip install pandas numpy yfinance requests
Run:      python rs_scanner.py              (today's scan)
          python rs_scanner.py --backtest   (how past signals performed)
If the NSE download is blocked, save EQUITY_L.csv next to this file.
"""
import io
import os
import sys
import time

import numpy as np
import pandas as pd

LIST_URL = "https://nsearchives.nseindia.com/content/equities/EQUITY_L.csv"
LIST_FILE = "EQUITY_L.csv"
BENCH = "^CRSLDX"          # Nifty 500 on Yahoo Finance

RS_LEN = 200               # zero line: 200-day average of stock/index
FRESH = 15                 # a cross this many days old still counts as new
NEAR = -0.03               # "about to cross" if within 3% below the line
MIN_TURNOVER = 1e7         # Rs 1 crore daily, so mid and micro caps qualify
MIN_PRICE = 20             # skip penny stocks
COST = 0.007               # assumed round-trip cost incl. slippage
SECTOR_URL = "https://nsearchives.nseindia.com/content/indices/ind_niftytotalmarket_list.csv"
MAX_EXTENDED = 0.15        # skip if more than 15% above the 50-day average
BASE_RANGE = 0.25          # tight base: 3-month high-low range within 25%
TOP_N = 15                 # longest list to show
BHAV_URL = "https://nsearchives.nseindia.com/products/content/sec_bhavdata_full_{:%d%m%Y}.csv"


def nse_csv(url):
    import requests
    r = requests.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=30)
    r.raise_for_status()
    df = pd.read_csv(io.StringIO(r.text), skipinitialspace=True)
    df.columns = df.columns.str.strip()
    return df


def symbols():
    if os.path.exists(LIST_FILE):
        df = pd.read_csv(LIST_FILE)
    else:
        df = nse_csv(LIST_URL)
    df.columns = df.columns.str.strip()
    df = df[df["SERIES"].str.strip().isin(["EQ", "BE"])]
    return [s + ".NS" for s in df["SYMBOL"]]


def download(tickers, period):
    import yfinance as yf
    everything = [BENCH] + tickers
    parts = []
    for i in range(0, len(everything), 200):   # batches avoid rate limits
        parts.append(yf.download(everything[i:i + 200], period=period,
                                 auto_adjust=True, progress=False))
        time.sleep(2)
    d = pd.concat(parts, axis=1)
    close = d["Close"].dropna(subset=[BENCH])
    volume = d["Volume"].reindex(close.index)
    bench = close.pop(BENCH)
    return close, volume[close.columns], bench


def features(close, volume, bench):
    """All inputs are daily; each output is a date x stock table."""
    close = close.ffill(limit=3)
    rs = close.div(bench, axis=0)
    mrs = rs / rs.rolling(RS_LEN).mean() - 1

    above = (mrs > 0).astype(int)
    # consecutive days above the zero line
    total = above.cumsum()
    days = total - total.where(above == 0).ffill().fillna(0)
    # share of the 60 days before the cross spent above (low = a real turnaround)
    prior = above.rolling(60).mean()
    start = (days == 1)
    base = prior.shift(1).where(start).ffill()

    ex = lambda n: close.pct_change(n, fill_method=None).sub(bench.pct_change(n), axis=0)
    ex21, ex63 = ex(21), ex(63)
    accel = ex21 - (ex63 - ex21) / 2      # last month vs avg of prior two

    ma50 = close.rolling(50).mean()
    ma200 = close.rolling(200).mean()
    turnover = (close * volume).rolling(20).mean()

    f = {
        "close": close, "mrs": mrs, "days": days, "base": base,
        "ex21": ex21, "ex63": ex63, "accel": accel,
        "vol_surge": volume.rolling(10).mean() / volume.rolling(50).mean(),
        "from_high": close / close.rolling(250, min_periods=200).max() - 1,
        "turnover": turnover,
    }
    f["ok"] = (close > ma50) & (close > ma200) & (turnover > MIN_TURNOVER) & (close > MIN_PRICE)
    f["exit"] = rs < rs.rolling(50).mean()
    f["new"] = f["ok"] & (days >= 1) & (days <= FRESH) & (base < 0.3) & (accel > 0) & mrs.shift(60).notna()
    f["near"] = f["ok"] & (mrs >= NEAR) & (mrs <= 0) & (accel > 0)
    # RS line at a 6-month high while price is still below its own
    f["rs_lead"] = (rs >= rs.rolling(126).max()) & (close < close.rolling(126).max())
    # sideways for 3 months, with daily swings shrinking
    swing = close.pct_change(fill_method=None)
    width = close.rolling(63).max() / close.rolling(63).min() - 1
    quiet = swing.rolling(10).std() < swing.rolling(63).std()
    # look back a few days so the breakout itself does not cancel the base
    f["tight"] = ((width < BASE_RANGE) & quiet).astype(float).rolling(10).max() == 1
    early = (close / ma50 - 1 <= MAX_EXTENDED) & (f["rs_lead"] | f["tight"])
    f["new_all"] = f["new"]                    # before the early-stage filters
    f["new"] = f["new"] & early
    f["near"] = f["near"] & early
    return f


def market_up(bench):
    """True when the Nifty 500 is above its 200-day average."""
    return bench > bench.rolling(200).mean()


def sector_strength(f):
    """Sector of each stock, and each sector's % of stocks beating the index."""
    try:
        df = nse_csv(SECTOR_URL)
    except Exception as e:
        print("Sector data unavailable:", e)
        return pd.Series(dtype=str), pd.Series(dtype=float)
    sector = df.set_index(df["Symbol"] + ".NS")["Industry"]
    strong = (f["mrs"].iloc[-1].dropna() > 0).groupby(sector).mean() * 100
    return sector, strong


def delivery(tickers, last_day):
    """Average delivery % over the last 20 sessions."""
    frames, day = [], last_day
    for _ in range(40):
        try:
            df = nse_csv(BHAV_URL.format(day))
            df = df[df["SERIES"].isin(["EQ", "BE"])]
            frames.append(pd.to_numeric(df.set_index("SYMBOL")["DELIV_PER"], errors="coerce"))
        except Exception:
            pass                               # holiday or blocked
        if len(frames) == 20:
            break
        day -= pd.Timedelta(days=1)
    if not frames:
        print("Delivery data unavailable")
        return pd.Series(np.nan, index=tickers)
    all_days = pd.concat(frames, axis=1)
    recent, avg = all_days.iloc[:, :5].mean(axis=1), all_days.mean(axis=1)
    out = pd.DataFrame({"deliv": recent, "chg": recent - avg})
    return out.reindex([x[:-3] for x in tickers]).set_axis(tickers)


def growth(ticker):
    """Latest quarter year-on-year sales and profit growth, plus sales speed-up."""
    import yfinance as yf
    out = {"sales_yoy": np.nan, "profit_yoy": np.nan, "sales_accel": np.nan}
    try:
        q = yf.Ticker(ticker).quarterly_income_stmt
        q = q[sorted(q.columns, reverse=True)]

        def yoy(row, i):
            s, then = q.loc[row], q.columns[i] - pd.DateOffset(years=1)
            old = [s[c] for c in q.columns if abs((c - then).days) < 20]
            if old and old[0] > 0:
                return (s.iloc[i] / old[0] - 1) * 100
            return np.nan

        out["sales_yoy"] = yoy("Total Revenue", 0)
        out["profit_yoy"] = yoy("Net Income", 0)
        out["sales_accel"] = out["sales_yoy"] - yoy("Total Revenue", 1)
    except Exception:
        pass                                   # missing data stays blank
    return out


def enrich(t, f):
    """Add sector, delivery and earnings columns, with bonus points."""
    if t.empty:
        return t
    sector, strong = sector_strength(f)
    t["sector"] = sector.reindex(t.index)
    t["sector_str"] = t["sector"].map(strong).round()
    t = t.join(delivery(list(t.index), f["close"].index[-1]))
    g = pd.DataFrame({x: growth(x) for x in t.index}).T
    t = t.join(g.astype(float).round(1))
    t["final"] = (t["score"]
                  + 10 * (t["sector_str"] > 50)
                  + 10 * (t.get("chg", pd.Series(np.nan, t.index)) > 0)
                  + 10 * ((t["sales_yoy"] > 15) & (t["profit_yoy"] > 20))
                  + 5 * (t["sales_accel"] > 0))
    return t.sort_values(["stage", "final"], ascending=[False, False])


def alert(t):
    """Report names not seen in the last run; send to Telegram if configured."""
    old = set()
    if os.path.exists("seen.csv"):
        old = set(pd.read_csv("seen.csv")["key"])
    keys = [f"{s}|{stage}" for s, stage in zip(t.index, t["stage"])]
    fresh = [k for k in keys if k not in old]
    msg = "New today:\n" + "\n".join(k.replace("|", " - ") for k in fresh[:40])
    print(msg if fresh else "No new names since the last run.")
    token, chat = os.getenv("TG_TOKEN"), os.getenv("TG_CHAT")
    if fresh and token and chat:
        import requests
        requests.post(f"https://api.telegram.org/bot{token}/sendMessage",
                      data={"chat_id": chat, "text": msg}, timeout=30).raise_for_status()
    pd.DataFrame({"key": keys}).to_csv("seen.csv", index=False)


def trades(f, bench):
    """Buy the day after a signal, sell the day after RS drops below its 50-day."""
    up = market_up(bench)
    signal = f["new"] & (f["days"] == 1)
    rows = []
    for s in signal.columns:
        px, out = f["close"][s].to_numpy(), f["exit"][s].to_numpy()
        free = 0
        for i in np.flatnonzero(signal[s].to_numpy()):
            if i < free or i + 2 >= len(px):
                continue
            j = i + 1
            while j < len(px) - 2 and not out[j]:
                j += 1
            buy, sell = i + 1, j + 1
            ret = px[sell] / px[buy] - 1 - COST
            rows.append((bool(up.iloc[i]), ret,
                         ret - (bench.iloc[sell] / bench.iloc[buy] - 1), sell - buy))
            free = sell
    r = pd.DataFrame(rows, columns=["up", "ret", "excess", "held"])
    print("\nTrades with exit rule, after costs (open ones closed at last price)")
    for name, x in (("All signals", r), ("Market above 200DMA", r[r["up"] == True]),
                    ("Market below 200DMA", r[r["up"] == False])):
        print(f"  {name:<20} n={len(x):<5} avg {x.ret.mean():+.1%}  vs index "
              f"{x.excess.mean():+.1%}  winners {(x.ret > 0).mean():.0%}  days {x.held.mean():.0f}")


def scan(f):
    cols = ["close", "mrs", "days", "ex21", "ex63", "accel", "vol_surge", "from_high", "rs_lead", "tight"]
    t = pd.DataFrame({c: f[c].iloc[-1] for c in cols})
    # rank across the whole universe, 0-100
    weights = {"accel": 35, "ex63": 20, "vol_surge": 25, "from_high": 20}
    t["score"] = sum(t[c].rank(pct=True) * w for c, w in weights.items())
    t["score"] += 10 * t["rs_lead"].astype(int) + 10 * t["tight"].astype(int)
    t["stage"] = np.select(
        [f["new"].iloc[-1], f["near"].iloc[-1]], ["NEW CROSS", "ABOUT TO CROSS"], "")
    t = t[t["stage"] != ""].sort_values(["stage", "score"], ascending=[False, False])
    t.loc[t["stage"] == "ABOUT TO CROSS", "days"] = 0
    for c in ["mrs", "ex21", "ex63", "accel", "from_high"]:
        t[c] = (t[c] * 100).round(1)
    t["turnover_cr"] = (f["turnover"].iloc[-1] / 1e7).round(1)
    return t.round({"close": 2, "vol_surge": 2, "score": 0})


def backtest(f, bench):
    signal = f["new"] & (f["days"] == 1)
    valid = f["mrs"].notna() & (f["turnover"] > MIN_TURNOVER)
    for n in (21, 63, 126):
        # enter at next day's close, hold n days, measure against the index
        fwd = f["close"].shift(-n - 1) / f["close"].shift(-1) - 1
        fwd = fwd.sub(bench.shift(-n - 1) / bench.shift(-1) - 1, axis=0)
        # "edge" compares with other stocks bought the same day, which
        # strips out lucky or unlucky market timing
        edge = fwd.sub(fwd.where(valid).mean(axis=1), axis=0)
        e = edge.where(signal).stack().dropna()
        print(f"{n:>3}d  Signal edge over same-day peers: {e.mean():+.1%}")
        for name, mask in (("Signal", signal), ("All liquid stocks", valid)):
            x = fwd.where(mask).stack().dropna()
            print(f"{n:>3}d  {name:<18} n={len(x):<7} avg {x.mean():+.1%}  "
                  f"median {x.median():+.1%}  beat index {(x > 0).mean():.0%}")


if __name__ == "__main__":
    test = "--backtest" in sys.argv
    close, volume, bench = download(symbols(), "6y" if test else "2y")
    print(f"Data to {close.index[-1].date()}, "
          f"{close.iloc[-1].notna().sum()}/{close.shape[1]} stocks priced")
    f = features(close, volume, bench)
    if test:
        backtest(f, bench)
        print("\n=== WITH early-stage filters ===")
        trades(f, bench)
        print("\n=== WITHOUT them ===")
        trades({**f, "new": f["new_all"]}, bench)
    else:
        if not market_up(bench).iloc[-1]:
            print("WARNING: Nifty 500 is below its 200-day average. Watch, don't buy.")
        result = enrich(scan(f).sort_values("score", ascending=False).head(TOP_N), f)
        print(result.to_string() if len(result) else "No candidates today.")
        result.to_csv("scan_results.csv", index_label="symbol")
        alert(result)
  
