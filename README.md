# Stock Portfolio Analyzer

A beginner-friendly Streamlit app that reads a stock-transaction CSV and shows your current holdings and performance.

## 1. What you need

Install Python 3.10 or newer from [python.org](https://www.python.org/downloads/) if it is not already installed.

## 2. Set up the project

Open a terminal in this folder and run these two commands:

```bash
python3 -m pip install -r requirements.txt
streamlit run app.py
```

The second command starts the app and normally opens it in your web browser. Leave that terminal window open while you use the app. To stop it, press `Control + C` in the terminal.

## 3. Prepare a CSV file

Your file must use these exact column names:

```csv
Date,Ticker,Type,Quantity,Price
2024-01-12,AAPL,BUY,20,185.00
2024-11-15,AAPL,SELL,5,225.00
```

- **Date**: when the transaction happened, for example `2024-01-12`.
- **Ticker**: the stock symbol, such as `AAPL`.
- **Type**: exactly `BUY` or `SELL`.
- **Quantity**: number of shares.
- **Price**: price per share for that transaction.

The app uses Yahoo Finance through `yfinance` for recent and historical market prices. Those prices need an internet connection and may occasionally be unavailable for a ticker.

## How calculations work

- The app uses a **moving average cost**: each purchase updates the average cost; each sale removes shares at that average cost.
- **Total money invested** means the sum of every BUY transaction.
- **Total return** is current value plus sale proceeds, minus the money invested.
- **XIRR** estimates the yearly return while considering the exact dates of purchases, sales, and today’s current value.
