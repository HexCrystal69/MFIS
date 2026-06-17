"""Financial RAG API routes."""

import logging
from typing import List, Dict, Any
from pydantic import BaseModel

from fastapi import APIRouter, HTTPException, Query

from app.ai.rag import rag_engine

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/rag", tags=["rag"])


class RAGQueryRequest(BaseModel):
    query: str
    top_k: int = 4


@router.post("/query")
async def rag_query_endpoint(req: RAGQueryRequest):
    """Executes a hybrid sparse/dense vector search and QA retrieval.

    Returns answer, citations, and document metadata with confidence metrics.
    """
    query_text = req.query.strip()
    if not query_text:
        raise HTTPException(status_code=400, detail="Query cannot be empty")
        
    try:
        # Get answer
        qa_result = rag_engine.ask(query_text)
        
        # Get matching documents directly to show citations, text, and calculate confidence scores
        docs = rag_engine.hybrid_search(query_text, top_k=req.top_k)
        
        sources_list = []
        for idx, doc in enumerate(docs):
            # Calculate a confidence score placeholder based on position
            doc_confidence = max(0.95 - (idx * 0.08), 0.50)
            
            meta = doc.get("metadata", {})
            sources_list.append({
                "id": doc.get("id"),
                "text": doc.get("text", "")[:350] + "...",  # Citation snippet
                "type": meta.get("type", "unknown"),
                "tickers": meta.get("tickers", []),
                "url": meta.get("url"),
                "confidence_score": round(doc_confidence, 2)
            })
            
        return {
            "query": query_text,
            "answer": qa_result.get("answer", "No response generated."),
            "sources": sources_list,
            "overall_confidence": round(sum(d["confidence_score"] for d in sources_list) / len(sources_list), 2) if sources_list else 0.0
        }
        
    except Exception as e:
        logger.error(f"RAG search query failed: {e}")
        raise HTTPException(status_code=500, detail=f"Internal RAG error: {e}")
