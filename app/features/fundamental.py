"""Fundamental feature computation.

Computes fundamental financial ratios and growth metrics from earnings
reports and financial metrics data.
"""

import logging
from typing import Dict, List, Optional

import numpy as np
from sqlalchemy import select, and_

from app.database import get_standalone_session
from app.models.earnings import EarningsReport
from app.models.stock import Company, Stock
from app.models.market_data import HistoricalPrice

logger = logging.getLogger(__name__)


async def compute_fundamental_features(
    ticker: str,
) -> Dict[str, Optional[float]]:
    """Compute fundamental financial features for a company.

    Features:
        - Valuation: P/E, Forward P/E, P/B, P/S, EV/EBITDA proxy
        - Profitability: Gross margin, Operating margin, Net margin
        - Leverage: Debt-to-equity, Current ratio (if data available)
        - Growth: Revenue QoQ/YoY, EPS QoQ/YoY
        - Efficiency: Asset turnover, ROE, ROA

    Args:
        ticker: Stock ticker symbol.

    Returns:
        Dict mapping feature names to values.
    """
    features: Dict[str, Optional[float]] = {}

    async with get_standalone_session() as session:
        # Get company
        result = await session.execute(
            select(Company).where(Company.ticker == ticker)
        )
        company = result.scalar_one_or_none()
        if not company:
            logger.warning(f"[{ticker}] Company not found for fundamental features")
            return features

        # Get latest stock price
        result = await session.execute(
            select(Stock).where(Stock.company_id == company.id).limit(1)
        )
        stock = result.scalar_one_or_none()

        latest_price = None
        if stock:
            result = await session.execute(
                select(HistoricalPrice.close)
                .where(HistoricalPrice.stock_id == stock.id)
                .order_by(HistoricalPrice.date.desc())
                .limit(1)
            )
            latest_price = result.scalar_one_or_none()

        # Get earnings reports ordered by date
        result = await session.execute(
            select(EarningsReport)
            .where(EarningsReport.company_id == company.id)
            .order_by(
                EarningsReport.fiscal_year.desc(),
                EarningsReport.fiscal_quarter.desc(),
            )
            .limit(12)  # Up to 3 years of quarterly data
        )
        reports = result.scalars().all()

        if not reports:
            logger.warning(f"[{ticker}] No earnings reports for fundamental features")
            return features

        latest = reports[0]
        market_cap = company.market_cap

        # ---- Valuation Ratios ----
        # P/E Ratio
        if latest.eps and latest.eps != 0 and latest_price:
            # Trailing P/E using TTM EPS
            ttm_eps = _compute_ttm(reports, "eps")
            if ttm_eps and ttm_eps != 0:
                features["pe_ratio_ttm"] = _safe_round(latest_price / ttm_eps)
            features["pe_ratio"] = _safe_round(latest_price / latest.eps)

        # Forward P/E
        if latest.eps_estimated and latest.eps_estimated != 0 and latest_price:
            features["forward_pe"] = _safe_round(latest_price / latest.eps_estimated)

        # P/S Ratio
        if latest.revenue and latest.revenue > 0 and market_cap:
            ttm_revenue = _compute_ttm(reports, "revenue")
            if ttm_revenue and ttm_revenue > 0:
                features["ps_ratio_ttm"] = _safe_round(market_cap / ttm_revenue)

        # P/B Ratio
        if latest.total_equity and latest.total_equity > 0 and market_cap:
            features["pb_ratio"] = _safe_round(market_cap / latest.total_equity)

        # EV/EBITDA proxy
        if latest.ebitda and latest.ebitda > 0 and market_cap:
            debt = latest.total_debt or 0
            cash = latest.cash_and_equivalents or 0
            ev = market_cap + debt - cash
            ttm_ebitda = _compute_ttm(reports, "ebitda")
            if ttm_ebitda and ttm_ebitda > 0:
                features["ev_ebitda_ttm"] = _safe_round(ev / ttm_ebitda)

        # ---- Profitability Margins ----
        if latest.revenue and latest.revenue > 0:
            if latest.gross_profit is not None:
                features["gross_margin"] = _safe_round(latest.gross_profit / latest.revenue * 100)
            if latest.operating_income is not None:
                features["operating_margin"] = _safe_round(
                    latest.operating_income / latest.revenue * 100
                )
            if latest.net_income is not None:
                features["net_margin"] = _safe_round(latest.net_income / latest.revenue * 100)
            if latest.ebitda is not None:
                features["ebitda_margin"] = _safe_round(latest.ebitda / latest.revenue * 100)

        # ---- Leverage Ratios ----
        if latest.total_equity and latest.total_equity > 0:
            if latest.total_debt is not None:
                features["debt_to_equity"] = _safe_round(latest.total_debt / latest.total_equity)
            if latest.total_liabilities is not None:
                features["liabilities_to_equity"] = _safe_round(
                    latest.total_liabilities / latest.total_equity
                )

        # ---- Return Metrics ----
        if latest.net_income is not None:
            if latest.total_equity and latest.total_equity > 0:
                ttm_ni = _compute_ttm(reports, "net_income")
                if ttm_ni is not None:
                    features["roe_ttm"] = _safe_round(ttm_ni / latest.total_equity * 100)
            if latest.total_assets and latest.total_assets > 0:
                ttm_ni = _compute_ttm(reports, "net_income")
                if ttm_ni is not None:
                    features["roa_ttm"] = _safe_round(ttm_ni / latest.total_assets * 100)

        # ---- Growth Metrics ----
        features.update(_compute_growth_metrics(reports))

        # ---- Earnings Quality ----
        if latest.eps and latest.eps_estimated:
            features["earnings_surprise"] = _safe_round(
                (latest.eps - latest.eps_estimated) / abs(latest.eps_estimated) * 100
                if latest.eps_estimated != 0
                else 0
            )

    return features


def _compute_ttm(
    reports: List[EarningsReport], field: str
) -> Optional[float]:
    """Compute trailing twelve months value for a field.

    Takes the sum of the most recent 4 quarters.

    Args:
        reports: Ordered list of earnings reports (most recent first).
        field: Field name to sum.

    Returns:
        TTM value or None if insufficient data.
    """
    values = []
    for report in reports[:4]:
        val = getattr(report, field, None)
        if val is not None:
            values.append(val)

    if len(values) == 4:
        return sum(values)
    return None


def _compute_growth_metrics(
    reports: List[EarningsReport],
) -> Dict[str, Optional[float]]:
    """Compute QoQ and YoY growth rates for revenue and EPS.

    Args:
        reports: Ordered list of earnings reports (most recent first).

    Returns:
        Dict of growth metric features.
    """
    features: Dict[str, Optional[float]] = {}

    if len(reports) < 2:
        return features

    latest = reports[0]

    # QoQ Growth (vs previous quarter)
    prev_q = reports[1] if len(reports) > 1 else None
    if prev_q:
        if latest.revenue and prev_q.revenue and prev_q.revenue != 0:
            features["revenue_growth_qoq"] = _safe_round(
                (latest.revenue - prev_q.revenue) / abs(prev_q.revenue) * 100
            )
        if latest.eps and prev_q.eps and prev_q.eps != 0:
            features["eps_growth_qoq"] = _safe_round(
                (latest.eps - prev_q.eps) / abs(prev_q.eps) * 100
            )

    # YoY Growth (vs same quarter last year)
    yoy_q = None
    for r in reports[1:]:
        if (
            r.fiscal_year == latest.fiscal_year - 1
            and r.fiscal_quarter == latest.fiscal_quarter
        ):
            yoy_q = r
            break

    if yoy_q:
        if latest.revenue and yoy_q.revenue and yoy_q.revenue != 0:
            features["revenue_growth_yoy"] = _safe_round(
                (latest.revenue - yoy_q.revenue) / abs(yoy_q.revenue) * 100
            )
        if latest.eps and yoy_q.eps and yoy_q.eps != 0:
            features["eps_growth_yoy"] = _safe_round(
                (latest.eps - yoy_q.eps) / abs(yoy_q.eps) * 100
            )
        if latest.net_income and yoy_q.net_income and yoy_q.net_income != 0:
            features["net_income_growth_yoy"] = _safe_round(
                (latest.net_income - yoy_q.net_income) / abs(yoy_q.net_income) * 100
            )

    return features


def _safe_round(value: Optional[float], decimals: int = 4) -> Optional[float]:
    """Round a value safely, returning None for NaN/Inf."""
    if value is None:
        return None
    try:
        f = float(value)
        if np.isnan(f) or np.isinf(f):
            return None
        return round(f, decimals)
    except (ValueError, TypeError):
        return None
