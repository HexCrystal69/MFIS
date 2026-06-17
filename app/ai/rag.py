"""Financial RAG Engine.

Provides Hybrid Search (FAISS Dense + BM25 Sparse) and generation
over SEC filings and Earnings Reports.
"""

import logging
from typing import Dict, List, Optional, Tuple

import faiss
import numpy as np
import torch
from rank_bm25 import BM25Okapi
from sentence_transformers import SentenceTransformer, CrossEncoder
from transformers import AutoModelForCausalLM, AutoTokenizer, pipeline

logger = logging.getLogger(__name__)


class FinancialRAG:
    """Retrieval-Augmented Generation for Financial Documents."""

    def __init__(self):
        self.device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
        self.logger = logging.getLogger(f"{__name__}.FinancialRAG")
        
        self.logger.info("Initializing RAG engine (lazy model loading)...")
        
        # Models will be loaded on-demand to avoid blocking server startup
        self.embedder = None
        self.embedding_dim = None
        self.index = None
        self.cross_encoder = None

        # State variables
        self.documents: List[Dict[str, str]] = []
        self.bm25: Optional[BM25Okapi] = None
        self.is_indexed = False
        
        # Generator (Qwen3 or fallback) - lazy
        self.generator = None
        self._models_loaded = False

    def _ensure_models_loaded(self):
        """Lazy load ML models on first use to avoid blocking server startup."""
        if self._models_loaded:
            return
        
        self.logger.info("Loading RAG models on demand...")
        
        # Dense Embedding Model
        try:
            self.embedder = SentenceTransformer("all-MiniLM-L6-v2", device=str(self.device))
            self.embedding_dim = self.embedder.get_sentence_embedding_dimension()
            import faiss
            self.index = faiss.IndexFlatL2(self.embedding_dim)
        except Exception as e:
            self.logger.error(f"Failed to load embedding model: {e}")
            self.embedder = None
            
        # Cross-Encoder for Reranking
        try:
            self.cross_encoder = CrossEncoder("cross-encoder/ms-marco-MiniLM-L-6-v2", device=str(self.device))
        except Exception as e:
            self.logger.error(f"Failed to load reranker: {e}")
            self.cross_encoder = None
        
        self._models_loaded = True

    def _init_generator(self):
        """Lazy load the LLM generator to save memory."""
        if self.generator is not None:
            return
            
        try:
            # Using a smaller model by default unless Qwen is specifically requested and hardware permits
            # Qwen/Qwen2.5-1.5B is a lightweight alternative that runs well locally
            model_name = "Qwen/Qwen2.5-1.5B-Instruct"
            self.logger.info(f"Loading LLM Generator ({model_name})...")
            
            tokenizer = AutoTokenizer.from_pretrained(model_name, trust_remote_code=True)
            model = AutoModelForCausalLM.from_pretrained(
                model_name, 
                device_map="auto" if torch.cuda.is_available() else None,
                trust_remote_code=True
            )
            
            self.generator = pipeline(
                "text-generation",
                model=model,
                tokenizer=tokenizer,
                max_new_tokens=256,
                temperature=0.3,
                do_sample=True
            )
        except Exception as e:
            self.logger.error(f"Failed to load generator LLM: {e}")

    def add_documents(self, docs: List[Dict[str, str]]):
        """Index documents into FAISS and BM25.
        
        Args:
            docs: List of dicts with 'id', 'text', 'metadata'.
        """
        self._ensure_models_loaded()
        
        if not self.embedder:
            return

        self.logger.info(f"Indexing {len(docs)} documents...")
        self.documents.extend(docs)
        
        texts = [doc["text"] for doc in docs]
        
        # 1. FAISS Indexing (Dense)
        embeddings = self.embedder.encode(texts, show_progress_bar=False, convert_to_numpy=True)
        self.index.add(np.array(embeddings).astype("float32"))
        
        # 2. BM25 Indexing (Sparse)
        tokenized_corpus = [text.lower().split() for text in [d["text"] for d in self.documents]]
        self.bm25 = BM25Okapi(tokenized_corpus)
        
        self.is_indexed = True
        self.logger.info("Indexing complete.")

    def hybrid_search(self, query: str, top_k: int = 5) -> List[Dict]:
        """Perform hybrid search (Dense + Sparse) and rerank.
        
        Args:
            query: Search query.
            top_k: Number of documents to return.
        """
        if not self.is_indexed or len(self.documents) == 0:
            return []

        # 1. Dense Search
        query_emb = self.embedder.encode([query], convert_to_numpy=True).astype("float32")
        dense_distances, dense_indices = self.index.search(query_emb, k=top_k * 2)
        dense_results = [self.documents[idx] for idx in dense_indices[0] if idx < len(self.documents)]
        
        # 2. Sparse Search
        tokenized_query = query.lower().split()
        bm25_scores = self.bm25.get_scores(tokenized_query)
        top_bm25_idx = np.argsort(bm25_scores)[::-1][:top_k * 2]
        sparse_results = [self.documents[idx] for idx in top_bm25_idx]
        
        # 3. Combine Candidates (Deduplicate)
        candidates = {doc["id"]: doc for doc in dense_results + sparse_results}.values()
        candidate_list = list(candidates)
        
        if not self.cross_encoder:
            return candidate_list[:top_k]
            
        # 4. Cross-Encoder Reranking
        pairs = [[query, doc["text"]] for doc in candidate_list]
        rerank_scores = self.cross_encoder.predict(pairs)
        
        # Sort by score
        ranked_indices = np.argsort(rerank_scores)[::-1]
        final_results = [candidate_list[i] for i in ranked_indices[:top_k]]
        
        return final_results

    def ask(self, question: str) -> Dict[str, str]:
        """Answer a question using RAG.
        
        Args:
            question: e.g., "Why did revenue decline?"
            
        Returns:
            Dict with 'answer' and 'sources'.
        """
        if not self.is_indexed:
            return {"answer": "No documents indexed yet.", "sources": []}
            
        self._init_generator()
        
        # Retrieve context
        docs = self.hybrid_search(question, top_k=3)
        context = "\n\n".join([f"Source ({d.get('id', 'unknown')}): {d['text']}" for d in docs])
        
        # Format prompt
        prompt = f"""<|im_start|>system
You are a financial analyst AI. Answer the question based ONLY on the provided context. If you cannot answer based on the context, say "I don't have enough information to answer."
<|im_end|>
<|im_start|>user
Context:
{context}

Question: {question}
<|im_end|>
<|im_start|>assistant
"""
        
        if not self.generator:
            return {
                "answer": "Generator LLM not available. Context retrieved successfully.", 
                "context_used": context,
                "sources": [d.get("id") for d in docs]
            }
            
        try:
            output = self.generator(prompt, return_full_text=False)[0]["generated_text"]
            
            return {
                "answer": output.strip(),
                "sources": [d.get("id") for d in docs]
            }
        except Exception as e:
            self.logger.error(f"Generation error: {e}")
            return {"answer": f"Error generating answer: {e}", "sources": []}

# Singleton instance
rag_engine = FinancialRAG()
