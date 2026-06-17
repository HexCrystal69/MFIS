"""Backtesting Engine for Stock Strategies.

Evaluates trading strategies (Sentiment-based, Momentum-based, Hybrid)
on historical price data and computes performance metrics (returns, Sharpe, drawdown, win rate).
"""

import logging
import math
from datetime import date, datetime, timedelta
from typing import Dict, List, Any, Optional

import numpy as np
import pandas as pd
from sqlalchemy import select, and_

from app.database import get_standalone_session
from app.models.stock import Company, Stock
from app.models.market_data import HistoricalPrice
from app.models.sentiment import SentimentScore
from app.features.technical import compute_technical_indicators

logger = logging.getLogger(__name__)


class BacktestEngine:
    """Simulates trading strategies over historical datasets."""

    async def run_backtest(
        self,
        ticker: str,
        strategy: str,
        initial_capital: float = 10000.0,
        start_date: Optional[date] = None,
        end_date: Optional[date] = None
    ) -> Dict[str, Any]:
        """Runs a simulation for a specific ticker and strategy."""
        logger.info(f"Running backtest for {ticker} using {strategy} strategy...")
        
        async with get_standalone_session() as session:
            # Ensure ticker data exists
            from app.services.ingestion import ensure_ticker_data
            await ensure_ticker_data(ticker, session)

            # 1. Fetch stock and prices
            result = await session.execute(
                select(Stock.id).join(Company).where(Company.ticker == ticker)
            )
            stock_id = result.scalar_one_or_none()
            if not stock_id:
                return {"error": f"Ticker {ticker} not found"}
                
            query = select(HistoricalPrice).where(HistoricalPrice.stock_id == stock_id)
            if start_date:
                query = query.where(HistoricalPrice.date >= start_date)
            if end_date:
                query = query.where(HistoricalPrice.date <= end_date)
                
            query = query.order_by(HistoricalPrice.date.asc())
            result = await session.execute(query)
            prices = result.scalars().all()
            
            if len(prices) < 30:
                return {"error": "Insufficient price data for backtesting (minimum 30 days required)"}
                
            df_prices = pd.DataFrame([{
                "date": p.date,
                "open": p.open,
                "high": p.high,
                "low": p.low,
                "close": p.close,
                "volume": p.volume
            } for p in prices])
            
            # Compute technical indicators dynamically (RSI, etc.)
            df_indicators = compute_technical_indicators(df_prices)
            
            # 2. Fetch sentiment history
            sentiment_query = select(SentimentScore).where(SentimentScore.ticker == ticker)
            if start_date:
                sentiment_query = sentiment_query.where(SentimentScore.analyzed_at >= datetime.combine(start_date, datetime.min.time()))
            if end_date:
                sentiment_query = sentiment_query.where(SentimentScore.analyzed_at <= datetime.combine(end_date, datetime.max.time()))
                
            sentiment_query = sentiment_query.order_by(SentimentScore.analyzed_at.asc())
            sentiment_result = await session.execute(sentiment_query)
            sentiments = sentiment_result.scalars().all()
            
            # Group sentiment by day
            df_sent = pd.DataFrame([{
                "date": s.analyzed_at.date() if isinstance(s.analyzed_at, datetime) else s.analyzed_at,
                "score": s.score
            } for s in sentiments])
            
            if not df_sent.empty:
                daily_sent = df_sent.groupby("date")["score"].mean().reset_index()
            else:
                daily_sent = pd.DataFrame(columns=["date", "score"])
                
            # Merge prices and sentiment
            df_merged = pd.merge(df_indicators, daily_sent, on="date", how="left")
            df_merged["score"] = df_merged["score"].fillna(0.0)
            
            # Compute rolling sentiment
            df_merged["avg_sentiment_7d"] = df_merged["score"].rolling(window=7, min_periods=1).mean()
            
        # 3. Simulate trading
        cash = initial_capital
        position = 0.0
        portfolio_value = initial_capital
        equity_curve = []
        trades = []
        
        # Keep track of active positions for returns calculation
        entry_price = 0.0
        
        for idx, row in df_merged.iterrows():
            current_date = row["date"]
            close_price = row["close"]
            rsi = row.get("rsi_14", 50.0)
            avg_sent = row.get("avg_sentiment_7d", 0.0)
            
            # If indicators are NaN (due to rolling windows), assume neutral baseline
            if pd.isna(rsi): rsi = 50.0
            if pd.isna(avg_sent): avg_sent = 0.0
            
            # Signals evaluation
            buy_signal = False
            sell_signal = False
            
            if strategy.lower() == "sentiment":
                buy_signal = avg_sent > 0.15
                sell_signal = avg_sent < -0.15
            elif strategy.lower() == "momentum":
                buy_signal = rsi < 35
                sell_signal = rsi > 65
            elif strategy.lower() == "hybrid":
                # Sentiment supports momentum oversold, sell on overbought or negative sentiment shift
                buy_signal = avg_sent > 0.05 and rsi < 45
                sell_signal = rsi > 70 or avg_sent < -0.1
                
            # Execute trade
            if buy_signal and position == 0:
                # Buy all-in
                position = cash / close_price
                entry_price = close_price
                cash = 0.0
                trades.append({
                    "date": current_date.isoformat() if isinstance(current_date, date) else str(current_date),
                    "type": "BUY",
                    "price": float(close_price),
                    "shares": float(position),
                    "value": float(portfolio_value)
                })
            elif sell_signal and position > 0:
                # Sell all positions
                cash = position * close_price
                pnl = (close_price - entry_price) / entry_price * 100
                trades.append({
                    "date": current_date.isoformat() if isinstance(current_date, date) else str(current_date),
                    "type": "SELL",
                    "price": float(close_price),
                    "shares": float(position),
                    "value": float(cash),
                    "pnl_pct": float(pnl)
                })
                position = 0.0
                entry_price = 0.0
                
            # Update current portfolio value
            portfolio_value = cash + (position * close_price)
            equity_curve.append({
                "date": current_date.isoformat() if isinstance(current_date, date) else str(current_date),
                "value": float(portfolio_value)
            })
            
        # 4. Performance metrics calculations
        final_value = portfolio_value
        total_return = ((final_value - initial_capital) / initial_capital) * 100.0
        
        # Calculate daily returns for Sharpe Ratio
        values_series = pd.Series([e["value"] for e in equity_curve])
        daily_returns = values_series.pct_change().dropna()
        
        if len(daily_returns) > 0 and daily_returns.std() > 0:
            sharpe_ratio = (daily_returns.mean() / daily_returns.std()) * math.sqrt(252)
        else:
            sharpe_ratio = 0.0
            
        # Max Drawdown
        peaks = values_series.cummax()
        drawdowns = (values_series - peaks) / peaks
        max_drawdown = drawdowns.min() * 100.0 if not drawdowns.empty else 0.0
        
        # Win Rate
        closed_trades = [t for t in trades if t["type"] == "SELL"]
        profitable_trades = [t for t in closed_trades if t.get("pnl_pct", 0) > 0]
        win_rate = (len(profitable_trades) / len(closed_trades) * 100.0) if closed_trades else 0.0
        
        # Format metrics response
        return {
            "ticker": ticker,
            "strategy": strategy,
            "metrics": {
                "total_return": round(total_return, 2),
                "sharpe_ratio": round(sharpe_ratio, 2),
                "max_drawdown": round(abs(max_drawdown), 2),
                "win_rate": round(win_rate, 2),
                "initial_capital": initial_capital,
                "final_capital": round(final_value, 2),
                "total_trades": len(trades)
            },
            "trades": trades,
            "equity_curve": equity_curve
        }


# Singleton instance
backtest_engine = BacktestEngine()
