"""Fine-tuning script for FinBERT using Financial PhraseBank.

This script demonstrates how to fine-tune the FinBERT model on the
Financial PhraseBank dataset for sentiment analysis.
"""

import logging
import os
import argparse
from typing import Dict, Any

import numpy as np
import torch
from datasets import load_dataset
from sklearn.metrics import accuracy_score, f1_score
from transformers import (
    AutoModelForSequenceClassification,
    AutoTokenizer,
    Trainer,
    TrainingArguments,
    DataCollatorWithPadding
)

from app.config import settings

logger = logging.getLogger(__name__)

def compute_metrics(eval_pred) -> Dict[str, float]:
    """Compute accuracy and F1 score for evaluation."""
    logits, labels = eval_pred
    predictions = np.argmax(logits, axis=-1)
    
    accuracy = accuracy_score(labels, predictions)
    f1 = f1_score(labels, predictions, average="weighted")
    
    return {
        "accuracy": accuracy,
        "f1": f1
    }

def main(args):
    """Run fine-tuning."""
    logging.basicConfig(level=logging.INFO)
    logger.info("Starting FinBERT fine-tuning...")
    
    output_dir = os.path.join(os.path.dirname(__file__), "models", "finbert-tuned")
    os.makedirs(output_dir, exist_ok=True)
    
    model_name = "ProsusAI/finbert"
    logger.info(f"Loading base model and tokenizer: {model_name}")
    
    tokenizer = AutoTokenizer.from_pretrained(model_name)
    model = AutoModelForSequenceClassification.from_pretrained(
        model_name, 
        num_labels=3, 
        ignore_mismatched_sizes=True
    )
    
    logger.info("Loading Financial PhraseBank dataset...")
    # 'sentences_allagree' only uses instances where all annotators agreed (100% agreement)
    # Alternatively, 'sentences_75agree' or 'sentences_50agree' can be used.
    dataset = load_dataset("financial_phrasebank", "sentences_allagree")
    
    # Split into train and validation
    dataset = dataset["train"].train_test_split(test_size=0.2, seed=42)
    
    def tokenize_function(examples):
        return tokenizer(examples["sentence"], truncation=True, padding="max_length", max_length=128)
        
    logger.info("Tokenizing dataset...")
    tokenized_datasets = dataset.map(tokenize_function, batched=True)
    
    data_collator = DataCollatorWithPadding(tokenizer=tokenizer)
    
    training_args = TrainingArguments(
        output_dir=output_dir,
        evaluation_strategy="epoch",
        save_strategy="epoch",
        learning_rate=args.learning_rate,
        per_device_train_batch_size=args.batch_size,
        per_device_eval_batch_size=args.batch_size,
        num_train_epochs=args.epochs,
        weight_decay=0.01,
        load_best_model_at_end=True,
        metric_for_best_model="f1",
        push_to_hub=False,
        logging_dir=os.path.join(output_dir, "logs"),
        logging_steps=10,
        # Ensure we don't try to use CUDA if only CPU is available and specified
        no_cuda=not torch.cuda.is_available(),
    )
    
    trainer = Trainer(
        model=model,
        args=training_args,
        train_dataset=tokenized_datasets["train"],
        eval_dataset=tokenized_datasets["test"],
        tokenizer=tokenizer,
        data_collator=data_collator,
        compute_metrics=compute_metrics,
    )
    
    logger.info("Starting training loop...")
    trainer.train()
    
    logger.info(f"Training complete. Saving best model to {output_dir}...")
    trainer.save_model(output_dir)
    tokenizer.save_pretrained(output_dir)
    
    logger.info("Model evaluation:")
    eval_results = trainer.evaluate()
    for key, value in eval_results.items():
        logger.info(f"  {key}: {value:.4f}")

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Fine-tune FinBERT")
    parser.add_argument("--epochs", type=int, default=3, help="Number of training epochs")
    parser.add_argument("--batch-size", type=int, default=16, help="Batch size")
    parser.add_argument("--learning-rate", type=float, default=2e-5, help="Learning rate")
    
    args = parser.parse_args()
    main(args)
