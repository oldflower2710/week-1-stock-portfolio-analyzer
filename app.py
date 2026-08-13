"""A simple Streamlit stock portfolio analyzer.

Run with: streamlit run app.py
"""

from datetime import date, timedelta

import numpy as np
import pandas as pd
import plotly.express as px
import streamlit as st
import yfinance as yf


REQUIRED_COLUMNS = {"Date", "Ticker", "Type", "Quantity", "Price"}


def money(value: float) -> str:
    """Format a number as US dollars."""
    return f"${value:,.2f}"


def percent(value: float) -> str:
    return f"{value:,.2f}%"


def read_transactions(uploaded_file) -> pd.DataFrame:
    """Read and clean a user-uploaded transaction CSV."""
    data = pd.read_csv(uploaded_file)
    data.columns = data.columns.str.strip()
    missing = REQUIRED_COLUMNS - set(data.columns)
    if missing:
        raise ValueError("Missing required column(s): " + ", ".join(sorted(missing)))

    data = data[["Date", "Ticker", "Type", "Quantity", "Price"]].copy()
    data["Date"] = pd.to_datetime(data["Date"], errors="coerce")
    data["Ticker"] = data["Ticker"].astype(str).str.strip().str.upper()
    data["Type"] = data["Type"].astype(str).str.strip().str.upper()
    data["Quantity"] = pd.to_numeric(data["Quantity"], errors="coerce")
    data["Price"] = pd.to_numeric(data["Price"], errors="coerce")

    invalid = data[
        data["Date"].isna()
        | ~data["Type"].isin(["BUY", "SELL"])
        | (data["Ticker"] == "")
        | data["Quantity"].isna()
        | data["Price"].isna()
        | (data["Quantity"] <= 0)
        | (data["Price"] < 0)
    ]
    if not invalid.empty:
        raise ValueError(
            "Some rows are invalid. Dates must be valid, Type must be BUY or SELL, "
            "and Quantity/Price must be positive numbers."
        )
    return data.sort_values("Date").reset_index(drop=True)


@st.cache_data(ttl=900, show_spinner=False)
def current_prices(tickers: tuple[str, ...]) -> dict[str, float]:
    """Get the latest available closing price for each ticker."""
    prices = {}
    for ticker in tickers:
        try:
            history = yf.Ticker(ticker).history(period="5d", auto_adjust=False)
            if not history.empty:
                prices[ticker] = float(history["Close"].dropna().iloc[-1])
        except Exception:
            # A missing quote should not stop the rest of the portfolio from showing.
            continue
    return prices


def calculate_holdings(transactions: pd.DataFrame) -> pd.DataFrame:
    """Calculate remaining shares and moving-average cost for each ticker."""
    positions: dict[str, dict[str, float]] = {}
    for row in transactions.itertuples(index=False):
        position = positions.setdefault(row.Ticker, {"quantity": 0.0, "cost": 0.0})
        if row.Type == "BUY":
            position["quantity"] += row.Quantity
            position["cost"] += row.Quantity * row.Price
        else:
            if row.Quantity > position["quantity"] + 1e-9:
                raise ValueError(
                    f"{row.Ticker}: this SELL on {row.Date.date()} is for more shares "
                    "than were owned at that time."
                )
            average = position["cost"] / position["quantity"] if position["quantity"] else 0
            position["quantity"] -= row.Quantity
            position["cost"] -= row.Quantity * average

    rows = [
        {"Ticker": ticker, "Quantity Owned": item["quantity"], "Cost Basis": item["cost"]}
        for ticker, item in positions.items()
        if item["quantity"] > 1e-9
    ]
    holdings = pd.DataFrame(rows)
    if holdings.empty:
        return pd.DataFrame(columns=["Ticker", "Quantity Owned", "Average Cost", "Cost Basis"])
    holdings["Average Cost"] = holdings["Cost Basis"] / holdings["Quantity Owned"]
    return holdings[["Ticker", "Quantity Owned", "Average Cost", "Cost Basis"]]


def xirr(cashflows: list[tuple[pd.Timestamp, float]]) -> float | None:
    """Annualised return for dated cashflows, solved with a safe bisection search."""
    cashflows = [(pd.Timestamp(day), amount) for day, amount in cashflows if amount != 0]
    if not cashflows or not any(amount < 0 for _, amount in cashflows) or not any(amount > 0 for _, amount in cashflows):
        return None
    start = min(day for day, _ in cashflows)

    def npv(rate: float) -> float:
        return sum(amount / (1 + rate) ** ((day - start).days / 365.0) for day, amount in cashflows)

    low, high = -0.9999, 10.0
    low_value, high_value = npv(low), npv(high)
    for _ in range(12):
        if low_value * high_value <= 0:
            break
        high *= 2
        high_value = npv(high)
    else:
        return None
    for _ in range(100):
        middle = (low + high) / 2
        middle_value = npv(middle)
        if abs(middle_value) < 0.00001:
            return middle
        if low_value * middle_value <= 0:
            high = middle
        else:
            low, low_value = middle, middle_value
    return (low + high) / 2


@st.cache_data(ttl=900, show_spinner=False)
def historical_prices(tickers: tuple[str, ...], start: str, end: str) -> pd.DataFrame:
    """Download daily close prices used by the performance chart."""
    raw = yf.download(list(tickers), start=start, end=end, auto_adjust=True, progress=False)
    if raw.empty:
        return pd.DataFrame()
    closes = raw["Close"] if isinstance(raw.columns, pd.MultiIndex) else raw[["Close"]].rename(columns={"Close": tickers[0]})
    if isinstance(closes, pd.Series):
        closes = closes.to_frame(name=tickers[0])
    return closes.ffill()


def portfolio_history(transactions: pd.DataFrame, tickers: tuple[str, ...]) -> pd.DataFrame:
    """Recreate the value of the shares owned on each market day."""
    prices = historical_prices(tickers, str(transactions["Date"].min().date()), str(date.today() + timedelta(days=1)))
    if prices.empty:
        return pd.DataFrame()
    prices.index = pd.to_datetime(prices.index).tz_localize(None)
    changes = transactions.pivot_table(index="Date", columns="Ticker", values="Quantity", aggfunc="sum", fill_value=0)
    sells = transactions[transactions["Type"] == "SELL"].pivot_table(index="Date", columns="Ticker", values="Quantity", aggfunc="sum", fill_value=0)
    changes = changes.subtract(sells, fill_value=0).reindex(columns=prices.columns, fill_value=0)
    quantities = changes.reindex(prices.index, fill_value=0).cumsum()
    values = (quantities * prices).sum(axis=1)
    return values.rename("Portfolio Value").reset_index().rename(columns={"Date": "Date", "index": "Date"})


st.set_page_config(page_title="Stock Portfolio Analyzer", page_icon="📈", layout="wide")
st.title("📈 Stock Portfolio Analyzer")
st.write("Upload your transaction CSV to see what you own and how your portfolio is doing.")

transactions_tab, holdings_tab, performance_tab = st.tabs(["TRANSACTIONS", "CURRENT HOLDINGS", "PERFORMANCE"])

with transactions_tab:
    st.subheader("1. Upload your transactions")
    uploaded = st.file_uploader("Choose a CSV file", type="csv", help="It needs Date, Ticker, Type, Quantity, and Price columns.")
    st.caption("Example row: `2024-01-12,AAPL,BUY,20,185.00`")

transactions = None
if uploaded is not None:
    try:
        transactions = read_transactions(uploaded)
        with transactions_tab:
            st.success(f"Your file loaded successfully: {len(transactions):,} transactions found.")
            st.subheader("Preview")
            st.dataframe(transactions, use_container_width=True, hide_index=True)
    except (ValueError, pd.errors.ParserError) as error:
        with transactions_tab:
            st.error(f"We could not use this file: {error}")
else:
    with transactions_tab:
        st.info("Upload a CSV above to unlock the other two tabs.")

if transactions is None:
    for tab in (holdings_tab, performance_tab):
        with tab:
            st.info("Start by uploading a valid transaction CSV in the Transactions tab.")
else:
    try:
        holdings = calculate_holdings(transactions)
    except ValueError as error:
        holdings = pd.DataFrame()
        with holdings_tab:
            st.error(str(error))
        with performance_tab:
            st.error("Performance cannot be calculated until the transaction issue is fixed.")

    if not holdings.empty:
        prices = current_prices(tuple(holdings["Ticker"].sort_values()))
        holdings["Current Price"] = holdings["Ticker"].map(prices)
        holdings["Current Value"] = holdings["Quantity Owned"] * holdings["Current Price"]
        holdings["Profit / Loss"] = holdings["Current Value"] - holdings["Cost Basis"]

        with holdings_tab:
            st.subheader("Stocks you currently own")
            if holdings["Current Price"].isna().any():
                st.warning("A current price was not available for one or more tickers. Those rows are left blank.")
            display = holdings.drop(columns="Cost Basis").copy()
            st.dataframe(
                display.style.format({
                    "Quantity Owned": "{:,.4g}", "Average Cost": money, "Current Price": money,
                    "Current Value": money, "Profit / Loss": money,
                }),
                use_container_width=True,
                hide_index=True,
            )
            chart_data = holdings.dropna(subset=["Current Value"])
            if not chart_data.empty:
                chart = px.pie(chart_data, names="Ticker", values="Current Value", title="Portfolio allocation by current value", hole=0.35)
                st.plotly_chart(chart, use_container_width=True)

        with performance_tab:
            st.subheader("Portfolio performance")
            buys = transactions[transactions["Type"] == "BUY"].copy()
            sells = transactions[transactions["Type"] == "SELL"].copy()
            invested = float((buys["Quantity"] * buys["Price"]).sum())
            sales = float((sells["Quantity"] * sells["Price"]).sum())
            current_value = float(holdings["Current Value"].sum(skipna=True))
            total_return = current_value + sales - invested
            return_percent = (total_return / invested * 100) if invested else 0
            cashflows = [(row.Date, -(row.Quantity * row.Price)) for row in buys.itertuples(index=False)]
            cashflows += [(row.Date, row.Quantity * row.Price) for row in sells.itertuples(index=False)]
            cashflows.append((pd.Timestamp.today().normalize(), current_value))
            annual_return = xirr(cashflows)

            first, second, third, fourth, fifth = st.columns(5)
            first.metric("Total money invested", money(invested), help="All money spent on BUY transactions.")
            second.metric("Total sales", money(sales), help="All money received from SELL transactions.")
            third.metric("Current portfolio value", money(current_value))
            fourth.metric("Total return", money(total_return), percent(return_percent))
            fifth.metric("XIRR (annualized return)", percent(annual_return * 100) if annual_return is not None else "Not available")

            st.subheader("Portfolio value over time")
            st.caption("This estimates the value of the shares you owned at each past market close. It does not include cash left over from sales.")
            with st.spinner("Downloading historical prices for the chart..."):
                history = portfolio_history(transactions, tuple(holdings["Ticker"].sort_values()))
            if history.empty:
                st.warning("Historical prices were unavailable, so the chart could not be created.")
            else:
                line = px.line(history, x="Date", y="Portfolio Value", title="Estimated portfolio value")
                line.update_yaxes(tickprefix="$", separatethousands=True)
                st.plotly_chart(line, use_container_width=True)
    else:
        with holdings_tab:
            st.info("There are no current holdings after processing the BUY and SELL transactions.")
        with performance_tab:
            # Even when everything has been sold, the transaction totals remain useful.
            buys = transactions[transactions["Type"] == "BUY"]
            sells = transactions[transactions["Type"] == "SELL"]
            invested = float((buys["Quantity"] * buys["Price"]).sum())
            sales = float((sells["Quantity"] * sells["Price"]).sum())
            total_return = sales - invested
            return_percent = (total_return / invested * 100) if invested else 0
            cashflows = [(row.Date, -(row.Quantity * row.Price)) for row in buys.itertuples(index=False)]
            cashflows += [(row.Date, row.Quantity * row.Price) for row in sells.itertuples(index=False)]
            annual_return = xirr(cashflows)
            first, second, third, fourth, fifth = st.columns(5)
            first.metric("Total money invested", money(invested))
            second.metric("Total sales", money(sales))
            third.metric("Current portfolio value", money(0))
            fourth.metric("Total return", money(total_return), percent(return_percent))
            fifth.metric("XIRR (annualized return)", percent(annual_return * 100) if annual_return is not None else "Not available")
            st.info("There are no remaining shares, so there is no current portfolio-value chart.")
