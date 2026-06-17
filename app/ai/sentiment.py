"""Financial Sentiment Engine using FinBERT.

Evaluates financial texts (news, SEC filings, earnings reports) and
classifies sentiment as Bullish, Bearish, or Neutral with a confidence score.
"""

import logging
from typing import Dict, List, Union

import torch
from transformers import AutoTokenizer, AutoModelForSequenceClassification

from app.config import settings

logger = logging.getLogger(__name__)

class FinancialSentimentEngine:
    """FinBERT-based financial sentiment analysis engine.
    
    Uses ProsusAI/finbert by default, a BERT model fine-tuned on financial text.
    """

    def __init__(self, model_name: str = "ProsusAI/finbert"):
        self.model_name = model_name
        self.device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
        self.logger = logging.getLogger(f"{__name__}.FinancialSentimentEngine")
        
        self.logger.info(f"Loading FinBERT model '{model_name}' on device '{self.device}'...")
        
        try:
            self.tokenizer = AutoTokenizer.from_pretrained(model_name)
            self.model = AutoModelForSequenceClassification.from_pretrained(model_name)
            self.model.to(self.device)
            self.model.eval()
            self.is_ready = True
            self.logger.info("FinBERT model loaded successfully.")
        except Exception as e:
            self.logger.error(f"Failed to load FinBERT model: {e}")
            self.is_ready = False

    def analyze_text(self, text: str) -> Dict[str, Union[str, float]]:
        """Analyze a single piece of text.

        Args:
            text: Financial text to analyze.

        Returns:
            Dict containing 'label' (Bullish, Bearish, Neutral) and 'confidence'.
        """
        if not self.is_ready or not text or not text.strip():
            return {"label": "Neutral", "confidence": 1.0}

        try:
            inputs = self.tokenizer(
                text, 
                return_tensors="pt", 
                truncation=True, 
                max_length=512, 
                padding=True
            ).to(self.device)

            with torch.no_grad():
                outputs = self.model(**inputs)
                
            probs = torch.nn.functional.softmax(outputs.logits, dim=-1)
            confidence, predicted_class_id = torch.max(probs, dim=1)
            
            # ProsusAI/finbert mapping: 0=positive (Bullish), 1=negative (Bearish), 2=neutral (Neutral)
            # Depending on the specific model, the config.id2label might be needed.
            label_id = predicted_class_id.item()
            raw_label = self.model.config.id2label[label_id].lower()
            
            # Standardize label output
            if raw_label in ["positive", "bullish"]:
                final_label = "Bullish"
            elif raw_label in ["negative", "bearish"]:
                final_label = "Bearish"
            else:
                final_label = "Neutral"

            return {
                "label": final_label,
                "confidence": float(confidence.item()),
                "raw_scores": {
                    self.model.config.id2label[i]: float(probs[0][i].item())
                    for i in range(len(probs[0]))
                }
            }
        except Exception as e:
            self.logger.error(f"Error during sentiment analysis: {e}")
            return {"label": "Neutral", "confidence": 0.0, "error": str(e)}

    def analyze_batch(self, texts: List[str]) -> List[Dict[str, Union[str, float]]]:
        """Analyze a batch of texts for efficiency.

        Args:
            texts: List of financial texts.

        Returns:
            List of Dicts containing 'label' and 'confidence'.
        """
        if not self.is_ready or not texts:
            return [{"label": "Neutral", "confidence": 1.0} for _ in texts]

        results = []
        try:
            inputs = self.tokenizer(
                texts, 
                return_tensors="pt", 
                truncation=True, 
                max_length=512, 
                padding=True
            ).to(self.device)

            with torch.no_grad():
                outputs = self.model(**inputs)
                
            probs = torch.nn.functional.softmax(outputs.logits, dim=-1)
            confidences, predicted_class_ids = torch.max(probs, dim=1)
            
            for i, label_id_tensor in enumerate(predicted_class_ids):
                label_id = label_id_tensor.item()
                raw_label = self.model.config.id2label[label_id].lower()
                
                if raw_label in ["positive", "bullish"]:
                    final_label = "Bullish"
                elif raw_label in ["negative", "bearish"]:
                    final_label = "Bearish"
                else:
                    final_label = "Neutral"
                    
                results.append({
                    "label": final_label,
                    "confidence": float(confidences[i].item()),
                    "raw_scores": {
                        self.model.config.id2label[j]: float(probs[i][j].item())
                        for j in range(len(probs[i]))
                    }
                })
            return results
        except Exception as e:
            self.logger.error(f"Error during batch sentiment analysis: {e}")
            return [{"label": "Neutral", "confidence": 0.0, "error": str(e)} for _ in texts]


# Singleton instance
sentiment_engine = FinancialSentimentEngine()
