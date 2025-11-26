# app.py
import streamlit as st
import yfinance as yf
import pandas as pd
import plotly.graph_objects as go
import time
from difflib import get_close_matches
from datetime import datetime, timedelta

# -------------------------
# Local asset paths (from your uploaded files)
# -------------------------
LOGO_PATH = "/mnt/data/bc8505d7-3863-4c25-bf09-3f81651680b9.png"
TICKER_BG = "/mnt/data/41362c65-5326-44f7-9796-6bda587d872d.png"

# -------------------------
# Small universe and mappings (so users can pick by name)
# You can expand this list or load from a CSV
# -------------------------
UNIVERSE = {
    "Apple": "AAPL",
    "Microsoft": "MSFT",
    "Tesla": "TSLA",
    "Amazon": "AMZN",
    "NVIDIA": "NVDA",
    "Meta": "META",
    "Alphabet": "GOOGL",
    "Intel": "INTC",
    "Netflix": "NFLX",
    "AMD": "AMD"
}

# reverse map for quick name lookup by ticker
TICKER_TO_NAME = {v: k for k, v in UNIVERSE.items()}

# -------------------------
# Helpers
# -------------------------
def human_pct(x):
    return f"{x*100:+.2f}%"

def fetch_price_data(ticker, period="6mo", interval="1d"):
    """Fetch OHLCV from yfinance"""
    try:
        t = yf.Ticker(ticker)
        df = t.history(period=period, interval=interval)
        if df is None or df.empty:
            return None
        df = df.reset_index()
        df.rename(columns={"Date":"date","Open":"open","High":"high","Low":"low","Close":"close","Volume":"volume"}, inplace=True)
        return df[["date","open","high","low","close","volume"]]
    except Exception as e:
        st.error(f"Data fetch error for {ticker}: {e}")
        return None

def simple_forecast_probability(df):
    """
    Small rule-based forecast 'probability' based on moving averages:
    - If short MA > long MA -> higher probability of up
    - Returns pct (0.0..1.0)
    """
    if df is None or len(df) < 30:
        return 0.5
    df = df.copy().set_index("date")
    close = df["close"]
    short = close.rolling(5).mean().iloc[-1]
    long = close.rolling(20).mean().iloc[-1]
    vol = close.pct_change().rolling(20).std().iloc[-1]
    base = 0.5
    if pd.isna(short) or pd.isna(long):
        return 0.5
    diff = (short - long) / (long + 1e-9)
    # map diff to probability in [0.35, 0.95]
    prob = 0.5 + diff*2.5
    prob = max(0.05, min(prob, 0.95))
    # penalize by volatility
    if not pd.isna(vol):
        prob = prob * max(0.6, 1.0 - vol*2)
    return float(prob)

def company_summary(df):
    if df is None or df.empty:
        return "No data available."
    returns = df["close"].pct_change().dropna()
    mean = returns.mean()
    vol = returns.std()
    last_close = df["close"].iloc[-1]
    change_1d = (df["close"].iloc[-1] - df["close"].iloc[-2]) / (df["close"].iloc[-2] + 1e-12) if len(df) >= 2 else 0.0
    risk = "Low"
    if vol > 0.03:
        risk = "High"
    elif vol > 0.015:
        risk = "Medium"
    summary = (
        f"Last close: {last_close:.2f}\n\n"
        f"1-day change: {human_pct(change_1d)}\n"
        f"Avg daily return: {human_pct(mean)}\n"
        f"Volatility (std of daily returns): {vol:.4f} → {risk} risk\n"
    )
    return summary

def get_company_info(ticker):
    try:
        t = yf.Ticker(ticker)
        info = t.info
        # pick some fields safely
        name = info.get("longName") or info.get("shortName") or TICKER_TO_NAME.get(ticker, ticker)
        marketCap = info.get("marketCap")
        sector = info.get("sector")
        summary = info.get("longBusinessSummary", "No description available.")
        return {"name": name, "marketCap": marketCap, "sector": sector, "summary": summary}
    except Exception:
        return {"name": TICKER_TO_NAME.get(ticker,ticker), "marketCap": None, "sector": None, "summary": "No description (yfinance failed)."}

# -------------------------
# UI: Page layout
# -------------------------
st.set_page_config(page_title="SimpleStock", layout="wide", initial_sidebar_state="expanded")
# top bar with logo (local asset)
cols = st.columns([1,8,1])
with cols[0]:
    try:
        st.image(LOGO_PATH, width=80)
    except Exception:
        st.title("")
with cols[1]:
    st.markdown("<h1 style='margin:0;padding:0'>SimpleStock</h1>", unsafe_allow_html=True)
with cols[2]:
    st.write("")

# Sidebar: company search + quick picks
st.sidebar.header("Pick a company (type name)")
query = st.sidebar.text_input("Type a company name (e.g. Apple)", value="Apple")

# fuzzy match the name to our universe
candidates = list(UNIVERSE.keys())
matches = get_close_matches(query, candidates, n=3, cutoff=0.1)
selected_name = matches[0] if matches else query
if matches:
    ticker = UNIVERSE.get(selected_name, query.upper())
else:
    # fallback: maybe user typed a ticker directly
    ticker = query.strip().upper()

st.sidebar.markdown("**Quick picks**")
for n, t in list(UNIVERSE.items()):
    if st.sidebar.button(n):
        selected_name = n
        ticker = t
        # force-refresh page selection
        st.rerun()

# timeframe selector
period = st.sidebar.selectbox("Time range", options=["5d","1mo","6mo","1y","5y"], index=2)
interval = "1d"
if period == "5d":
    interval = "5m"  # use intraday for today if available

# main layout: chart on left, live board on right
left, right = st.columns([3,1])

# -------------------------
# Right column: Live stock board
# -------------------------
with right:
    st.markdown("### Live stock board")
    # small table using current prices
    rows = []
    for name, tk in UNIVERSE.items():
        try:
            t = yf.Ticker(tk)
            # get live price info quickly (fast)
            price = t.history(period="1d", interval="1m")["Close"].dropna()
            if price.empty:
                latest = None
            else:
                latest = float(price.iloc[-1])
            prev = float(price.iloc[-2]) if len(price) >= 2 else latest
            change_pct = (latest - prev) / (prev + 1e-12) if latest is not None and prev is not None else 0.0
        except Exception:
            latest = None
            change_pct = 0.0
        rows.append({"company": name, "ticker": tk, "price": latest, "change": change_pct})
    board_df = pd.DataFrame(rows)
    # pretty print with colors
    def color_change(val):
        if pd.isna(val):
            return "color: gray"
        return "color: green" if val > 0 else "color: red" if val < 0 else "color: black"
    st.dataframe(board_df.assign(price=board_df["price"].fillna("n/a"), change=board_df["change"].apply(human_pct)), height=420)

# -------------------------
# Left column: Candlestick chart + controls
# -------------------------
with left:
    st.markdown(f"## {selected_name}  ({ticker})")
    # fetch data
    df = fetch_price_data(ticker, period=period, interval=interval)
    if df is None or df.empty:
        st.warning("No price data found for this ticker / period.")
    else:
        # plot candlestick
        fig = go.Figure(data=[go.Candlestick(
            x=df["date"],
            open=df["open"],
            high=df["high"],
            low=df["low"],
            close=df["close"],
            increasing_line_color='green', decreasing_line_color='red',
            increasing_fillcolor='green', decreasing_fillcolor='red'
        )])
        fig.update_layout(margin=dict(l=10,r=10,t=30,b=10), height=450, xaxis_rangeslider_visible=False)
        st.plotly_chart(fig, use_container_width=True)

        # Small controls under chart
        col1, col2, col3 = st.columns([1,1,2])
        with col1:
            if st.button("Open Chart in New Tab"):
                # provide a link (opens same app route - placeholder)
                st.write("Use Streamlit share / deploy for deep link.")
        with col2:
            if st.button("Overlay Profit Simulator"):
                # quick example: simulate investing 1000 at start of shown period
                initial = df["close"].iloc[0]
                invested = 1000.0
                df["sim_value"] = invested * (df["close"] / initial)
                sim_fig = go.Figure()
                sim_fig.add_trace(go.Scatter(x=df["date"], y=df["sim_value"], mode="lines", name="Investment value"))
                sim_fig.update_layout(height=300, margin=dict(l=10,r=10,t=10,b=10))
                st.plotly_chart(sim_fig, use_container_width=True)
        with col3:
            st.write("")

        # Ticker: give quick stats
        st.markdown("### Quick stats")
        st.write(company_summary(df))

        # Tabs for About / News / Forecast / Summary
        tabs = st.tabs(["About", "News", "Forecast", "Summary"])
        with tabs[0]:
            info = get_company_info(ticker)
            st.subheader(info.get("name"))
            if info.get("sector"):
                st.write(f"Sector: **{info.get('sector')}**")
            if info.get("marketCap"):
                mc = info.get("marketCap")
                st.write(f"Market cap: **{mc:,}**")
            st.write(info.get("summary")[:500] + ("..." if len(info.get("summary"))>500 else ""))
        with tabs[1]:
            st.subheader("Recent news")
            # yfinance sometimes has .news; fallback to No news
            try:
                t = yf.Ticker(ticker)
                news = t.news if hasattr(t, "news") else []
            except Exception:
                news = []
            if news:
                for n in news[:8]:
                    title = n.get("title") or n.get("title_text") or str(n)
                    link = n.get("link")
                    dt = n.get("providerPublishTime")
                    if dt:
                        dt = datetime.utcfromtimestamp(dt).strftime("%Y-%m-%d %H:%M")
                    st.markdown(f"- [{title}]({link}) — {dt}")
            else:
                st.write("No recent news available (yfinance news not returned).")
                st.info("If you want full news, connect a News API (NewsAPI / Finnhub) and add API key.")

        with tabs[2]:
            st.subheader("Forecast (toy model)")
            prob_up = simple_forecast_probability(df)
            st.metric(label="Chance of UP next day", value=f"{prob_up*100:.1f}%")
            st.caption("This is a simple moving-average-based heuristic (not financial advice).")
            st.progress(int(prob_up*100))
            # simple explanation
            st.write("Reasoning:")
            short_ma = df["close"].rolling(5).mean().iloc[-1]
            long_ma = df["close"].rolling(20).mean().iloc[-1] if len(df) >= 20 else None
            st.write(f"- 5-day MA: {short_ma:.2f}")
            if long_ma is not None:
                st.write(f"- 20-day MA: {long_ma:.2f}")
                if short_ma > long_ma:
                    st.write("- Short MA is above long MA → short-term bullish signal.")
                else:
                    st.write("- Short MA is below long MA → short-term bearish signal.")
        with tabs[3]:
            st.subheader("Plain language summary")
            # Construct a small friendly one-liner
            s = company_summary(df)
            prob_up = simple_forecast_probability(df)
            ptext = "likely to move up tomorrow" if prob_up > 0.55 else "likely to move down or stay flat" if prob_up < 0.45 else "uncertain"
            st.write(f"In short: **{TICKER_TO_NAME.get(ticker, ticker)}** is *{ptext}*.")
            st.write(s)

# -------------------------
# Bottom: Real-time ticker marquee
# -------------------------
# We'll implement the marquee using HTML/CSS animation embedded via st.markdown.
# The strip updates every N seconds (we don't block — we just render the latest values).
def build_marquee_html(rows):
    # rows: list of dicts with company, ticker, price, change
    parts = []
    for r in rows:
        ch = r["change"]
        if ch is None:
            ch_text = ""
            color = "gray"
        else:
            ch_text = human_pct(ch)
            color = "green" if ch > 0 else "red" if ch < 0 else "black"
        parts.append(f"<span style='margin-right:40px; font-weight:600;'>{r['company']} {r['price'] if r['price'] else 'n/a'} <span style='color:{color}'>{ch_text}</span></span>")
    inner = " \u2022 ".join(parts)
    html = f"""
    <div style="overflow:hidden; white-space:nowrap; background-image: url('{TICKER_BG}'); background-size:cover; padding:10px; border-radius:6px;">
    <div style="display:inline-block; padding-left:100%; animation: marquee 60s linear infinite;">
        {inner}
    </div>
    </div>
    <style>
    @keyframes marquee {{
    0% {{ transform: translateX(0%); }}
    100% {{ transform: translateX(-100%); }}
    }}
    </style>
    """
    return html

# make rows for marquee
marquee_rows = []
for name, tk in UNIVERSE.items():
    try:
        t = yf.Ticker(tk)
        price_series = t.history(period="1d", interval="1m")["Close"].dropna()
        latest = float(price_series.iloc[-1]) if not price_series.empty else None
        prev = float(price_series.iloc[-2]) if len(price_series) >= 2 else latest
        change_pct = (latest - prev) / (prev + 1e-12) if latest is not None and prev is not None else 0.0
    except Exception:
        latest = None
        change_pct = 0.0
    marquee_rows.append({"company": name, "price": latest, "change": change_pct})

st.markdown("---")
st.markdown(build_marquee_html(marquee_rows), unsafe_allow_html=True)

# small footer
st.caption("Demo app — predictions are toy heuristics. Not financial advice.")
