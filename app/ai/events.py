"""Event Detection Engine using Zero-Shot Classification.

Detects corporate events (Acquisitions, Layoffs, CEO Changes, 
Regulatory Events, Product Launches) from financial news and press releases.
"""

import logging
from typing import Dict, List, Optional

import torch
from transformers import pipeline

logger = logging.getLogger(__name__)

class EventDetector:
    """Zero-shot classification engine for event detection."""

    def __init__(self, model_name: str = "facebook/bart-large-mnli"):
        self.device = 0 if torch.cuda.is_available() else -1
        self.logger = logging.getLogger(f"{__name__}.EventDetector")
        
        self.labels = [
            "Acquisition or Merger",
            "Layoffs or Job Cuts",
            "CEO Change or Executive Shakeup",
            "Regulatory Action or Lawsuit",
            "New Product Launch",
            "Earnings Announcement",
            "None of the above"
        ]
        
        self.logger.info(f"Loading Zero-Shot pipeline ({model_name}) on device {self.device}...")
        try:
            self.classifier = pipeline(
                "zero-shot-classification", 
                model=model_name, 
                device=self.device
            )
            self.is_ready = True
        except Exception as e:
            self.logger.error(f"Failed to load Event Detector model: {e}")
            self.is_ready = False

    def detect_events(self, text: str, threshold: float = 0.6) -> List[Dict[str, float]]:
        """Detect events in a given text.
        
        Args:
            text: News article or press release text.
            threshold: Minimum confidence score to consider an event detected.
            
        Returns:
            List of detected events with confidence scores.
        """
        if not self.is_ready or not text or not text.strip():
            return []

        try:
            result = self.classifier(text, self.labels, multi_label=True)
            
            detected = []
            for label, score in zip(result["labels"], result["scores"]):
                if score >= threshold and label != "None of the above":
                    # Standardize label names
                    if "Acquisition" in label:
                        event_type = "Acquisition"
                    elif "Layoffs" in label:
                        event_type = "Layoffs"
                    elif "CEO" in label:
                        event_type = "CEO Change"
                    elif "Regulatory" in label:
                        event_type = "Regulatory Event"
                    elif "Product" in label:
                        event_type = "Product Launch"
                    else:
                        event_type = label
                        
                    detected.append({
                        "event": event_type,
                        "confidence": float(score)
                    })
                    
            return detected
            
        except Exception as e:
            self.logger.error(f"Error during event detection: {e}")
            return []

# Singleton instance
event_detector = EventDetector()
