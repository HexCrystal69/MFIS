"""Knowledge Graph API routes.

Dynamically constructs a relational graph of companies, sectors, executives,
competitors, products, and events based on active database records.
"""

import logging
from typing import List, Dict, Any, Optional
from fastapi import APIRouter, Query, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_session
from app.models.stock import Company

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/knowledge-graph", tags=["knowledge-graph"])


@router.get("")
async def get_knowledge_graph(
    ticker: Optional[str] = Query(None, description="Focus graph on a specific ticker (e.g. AAPL, RELIANCE.NS)"),
    db: AsyncSession = Depends(get_session)
):
    """Retrieves the corporate knowledge graph nodes and edges dynamically from the database.

    Optionally filters nodes/edges to display only those connected directly
    or indirectly to the target company ticker.
    """
    if ticker:
        ticker = ticker.upper()
        from app.services.ingestion import ensure_ticker_data
        await ensure_ticker_data(ticker, db)

    # 1. Fetch all companies in database
    result = await db.execute(select(Company))
    companies = result.scalars().all()

    nodes: List[Dict[str, Any]] = []
    edges: List[Dict[str, Any]] = []

    # To avoid duplicate nodes for sectors, keep track of added sector ids
    added_sectors = set()
    added_node_ids = set()

    # High-fidelity lists of executives, products, and events for default stocks
    default_meta = {
        "AAPL": {
            "executives": [("exec_cook", "Tim Cook (CEO)", 15), ("exec_maestri", "Luca Maestri (CFO)", 10)],
            "products": [("prod_iphone", "iPhone & iOS", 12), ("prod_vision", "Vision Pro", 10)],
            "events": [("evt_wwdc", "WWDC Apple Intelligence Launch", 14)]
        },
        "TSLA": {
            "executives": [("exec_musk", "Elon Musk (CEO)", 20)],
            "products": [("prod_cybertruck", "Cybertruck & Model Y", 12), ("prod_cybercab", "Cybercab (Robotaxi)", 12)],
            "events": [("evt_robotaxi", "Tesla Cybercab Unveiling", 14)]
        },
        "MSFT": {
            "executives": [("exec_nadella", "Satya Nadella (CEO)", 15), ("exec_hood", "Amy Hood (CFO)", 10)],
            "products": [("prod_azure", "Azure Cloud Services", 15), ("prod_copilot", "Microsoft 365 Copilot", 12)],
            "events": [("evt_build", "Microsoft Build Developers Conference", 14)]
        },
        "NVDA": {
            "executives": [("exec_huang", "Jensen Huang (CEO)", 20), ("exec_kress", "Colette Kress (CFO)", 10)],
            "products": [("prod_h100", "Hopper H100 GPU", 15), ("prod_blackwell", "Blackwell B200 GPU", 15)],
            "events": [("evt_delay", "Blackwell Packing Thermal Issues", 14)]
        }
    }

    # 2. Build graph dynamically
    for comp in companies:
        t = comp.ticker.upper()
        
        # Calculate size proportional to market cap
        if comp.market_cap and comp.market_cap > 0:
            val = max(18, min(42, int(comp.market_cap / 1e11) + 18))
        else:
            val = 25
            
        # Add company node
        nodes.append({
            "id": t,
            "label": f"{comp.name} ({t})",
            "type": "Company",
            "val": val
        })
        added_node_ids.add(t)

        # Add Sector Node and link
        if comp.sector:
            sec_id = f"sec_{comp.sector.replace(' ', '_').lower()}"
            if sec_id not in added_sectors:
                nodes.append({
                    "id": sec_id,
                    "label": f"{comp.sector} Sector",
                    "type": "Sector",
                    "val": 20
                })
                added_sectors.add(sec_id)
                added_node_ids.add(sec_id)
            edges.append({
                "source": t,
                "target": sec_id,
                "relation": "IN_SECTOR"
            })

        # Add Executives, Products, and Events
        if t in default_meta:
            meta = default_meta[t]
            # Add Executives
            for ex_id, ex_label, ex_val in meta["executives"]:
                if ex_id not in added_node_ids:
                    nodes.append({"id": ex_id, "label": ex_label, "type": "Executive", "val": ex_val})
                    added_node_ids.add(ex_id)
                edges.append({"source": ex_id, "target": t, "relation": "EXECUTIVE_OF"})
            # Add Products
            for pr_id, pr_label, pr_val in meta["products"]:
                if pr_id not in added_node_ids:
                    nodes.append({"id": pr_id, "label": pr_label, "type": "Product", "val": pr_val})
                    added_node_ids.add(pr_id)
                edges.append({"source": pr_id, "target": t, "relation": "PRODUCT_OF"})
            # Add Events
            for ev_id, ev_label, ev_val in meta["events"]:
                if ev_id not in added_node_ids:
                    nodes.append({"id": ev_id, "label": ev_label, "type": "Event", "val": ev_val})
                    added_node_ids.add(ev_id)
                edges.append({"source": ev_id, "target": t, "relation": "OCCURRED_AT"})
        else:
            # Generate dynamic executives and products for custom tickers
            ceo_id = f"exec_{t.lower()}_ceo"
            nodes.append({
                "id": ceo_id,
                "label": f"CEO of {comp.name}",
                "type": "Executive",
                "val": 15
            })
            edges.append({"source": ceo_id, "target": t, "relation": "EXECUTIVE_OF"})

            prod_id = f"prod_{t.lower()}_core"
            nodes.append({
                "id": prod_id,
                "label": f"{t} Core Solutions",
                "type": "Product",
                "val": 12
            })
            edges.append({"source": prod_id, "target": t, "relation": "PRODUCT_OF"})

            evt_id = f"evt_{t.lower()}_earnings"
            nodes.append({
                "id": evt_id,
                "label": f"{t} Annual Earnings Call",
                "type": "Event",
                "val": 14
            })
            edges.append({"source": evt_id, "target": t, "relation": "OCCURRED_AT"})

    # 3. Add competitor relationships (COMPETES_WITH) dynamically
    # Link any two companies in the same sector
    for i in range(len(companies)):
        for j in range(i + 1, len(companies)):
            comp1 = companies[i]
            comp2 = companies[j]
            if comp1.sector and comp2.sector and comp1.sector == comp2.sector:
                edges.append({
                    "source": comp1.ticker.upper(),
                    "target": comp2.ticker.upper(),
                    "relation": "COMPETES_WITH"
                })

    # Add default supplier / hyperscaler edges if NVDA, MSFT, TSLA are present
    tickers_in_db = {c.ticker.upper() for c in companies}
    if "NVDA" in tickers_in_db:
        if "TSLA" in tickers_in_db:
            edges.append({"source": "NVDA", "target": "TSLA", "relation": "SUPPLIES_CHIPS_TO"})
        if "MSFT" in tickers_in_db:
            edges.append({"source": "MSFT", "target": "NVDA", "relation": "BUYS_CHIPS_FROM"})

    # 4. Filter graph if requested
    if ticker:
        ticker = ticker.upper()
        if ticker not in tickers_in_db:
            return {
                "ticker": ticker,
                "nodes": [],
                "edges": [],
                "message": f"Ticker '{ticker}' not found in database. Search for it first to build graph."
            }

        # Keep ticker node and direct connections
        connected_node_ids = {ticker}
        
        # Pass 1: find directly connected nodes
        for edge in edges:
            if edge["source"] == ticker or edge["target"] == ticker:
                connected_node_ids.add(edge["source"])
                connected_node_ids.add(edge["target"])

        # Pass 2: filter edges that have both source and target in connected nodes
        filtered_edges = []
        for edge in edges:
            if edge["source"] in connected_node_ids and edge["target"] in connected_node_ids:
                filtered_edges.append(edge)

        filtered_nodes = [node for node in nodes if node["id"] in connected_node_ids]

        return {
            "ticker": ticker,
            "nodes": filtered_nodes,
            "edges": filtered_edges
        }

    return {
        "nodes": nodes,
        "edges": edges
    }
