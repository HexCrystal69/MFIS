"""Time Series Forecasting Engine using LSTM.

Implements an LSTM model in PyTorch to forecast future stock prices
(1-day, 7-day, 30-day windows) using historical prices and technical features.
"""

import logging
import math
from typing import Dict, List, Tuple

import numpy as np
import pandas as pd
import torch
import torch.nn as nn
from sklearn.preprocessing import MinMaxScaler
from torch.utils.data import DataLoader, TensorDataset

logger = logging.getLogger(__name__)


class LSTMPredictor(nn.Module):
    """LSTM model for time series forecasting."""

    def __init__(self, input_dim: int, hidden_dim: int, num_layers: int, output_dim: int, dropout: float = 0.2):
        super(LSTMPredictor, self).__init__()
        self.hidden_dim = hidden_dim
        self.num_layers = num_layers
        
        self.lstm = nn.LSTM(
            input_size=input_dim,
            hidden_size=hidden_dim,
            num_layers=num_layers,
            batch_first=True,
            dropout=dropout if num_layers > 1 else 0
        )
        self.fc = nn.Linear(hidden_dim, output_dim)

    def forward(self, x):
        h0 = torch.zeros(self.num_layers, x.size(0), self.hidden_dim).requires_grad_().to(x.device)
        c0 = torch.zeros(self.num_layers, x.size(0), self.hidden_dim).requires_grad_().to(x.device)
        
        out, (hn, cn) = self.lstm(x, (h0.detach(), c0.detach()))
        out = self.fc(out[:, -1, :])
        return out


class ForecastingEngine:
    """Orchestrates data prep, training, and inference for LSTM forecasting."""

    def __init__(self, sequence_length: int = 60, hidden_dim: int = 64, num_layers: int = 2):
        self.sequence_length = sequence_length
        self.hidden_dim = hidden_dim
        self.num_layers = num_layers
        self.device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
        self.logger = logging.getLogger(f"{__name__}.ForecastingEngine")
        self.scalers: Dict[str, MinMaxScaler] = {}
        self.models: Dict[str, LSTMPredictor] = {}

    def prepare_data(self, df: pd.DataFrame, target_col: str = "close") -> Tuple[np.ndarray, np.ndarray, MinMaxScaler]:
        """Scale and sequence time series data."""
        scaler = MinMaxScaler(feature_range=(0, 1))
        
        # Ensure target_col is the first column for easy inverse transform
        features = [target_col] + [
            c for c in df.columns 
            if c != target_col and c != "date" and pd.api.types.is_numeric_dtype(df[c])
        ]
        data = df[features].values
        scaled_data = scaler.fit_transform(data)
        
        x, y = [], []
        for i in range(self.sequence_length, len(scaled_data)):
            x.append(scaled_data[i - self.sequence_length:i])
            # Predict the next value of the target column (index 0)
            y.append(scaled_data[i, 0])
            
        return np.array(x), np.array(y), scaler

    def train_model(self, ticker: str, df: pd.DataFrame, epochs: int = 50, batch_size: int = 32) -> Dict[str, float]:
        """Train an LSTM model for a specific ticker."""
        if len(df) < self.sequence_length + 10:
            self.logger.warning(f"Not enough data to train LSTM for {ticker}")
            return {"error": "Insufficient data"}

        x, y, scaler = self.prepare_data(df)
        self.scalers[ticker] = scaler

        # Split 80/20
        split_idx = int(len(x) * 0.8)
        x_train, x_test = x[:split_idx], x[split_idx:]
        y_train, y_test = y[:split_idx], y[split_idx:]

        # Create DataLoaders
        train_data = TensorDataset(torch.from_numpy(x_train).float(), torch.from_numpy(y_train).float())
        train_loader = DataLoader(train_data, batch_size=batch_size, shuffle=True)

        input_dim = x.shape[2]
        model = LSTMPredictor(input_dim, self.hidden_dim, self.num_layers, output_dim=1).to(self.device)
        
        criterion = nn.MSELoss()
        optimizer = torch.optim.Adam(model.parameters(), lr=0.001)

        model.train()
        for epoch in range(epochs):
            total_loss = 0
            for batch_x, batch_y in train_loader:
                batch_x, batch_y = batch_x.to(self.device), batch_y.to(self.device)
                
                optimizer.zero_grad()
                outputs = model(batch_x)
                loss = criterion(outputs.squeeze(), batch_y)
                loss.backward()
                optimizer.step()
                
                total_loss += loss.item()
                
        self.models[ticker] = model
        
        # Calculate evaluation metrics
        model.eval()
        with torch.no_grad():
            x_test_t = torch.from_numpy(x_test).float().to(self.device)
            y_test_t = torch.from_numpy(y_test).float().to(self.device)
            preds = model(x_test_t).squeeze()
            test_loss = criterion(preds, y_test_t).item()
            
        self.logger.info(f"Trained LSTM for {ticker} | Final Train Loss: {total_loss/len(train_loader):.4f} | Test MSE: {test_loss:.4f}")
        return {"test_mse": test_loss}

    def forecast(self, ticker: str, df: pd.DataFrame, days: List[int] = [1, 7, 30]) -> Dict[str, float]:
        """Forecast future values iteratively."""
        if ticker not in self.models or ticker not in self.scalers:
            self.logger.warning(f"Model for {ticker} not found. Please train first.")
            return {}

        if len(df) < self.sequence_length:
            return {}

        model = self.models[ticker]
        scaler = self.scalers[ticker]
        model.eval()

        # Get latest sequence
        features = ["close"] + [
            c for c in df.columns 
            if c != "close" and c != "date" and pd.api.types.is_numeric_dtype(df[c])
        ]
        recent_data = df[features].tail(self.sequence_length).values
        scaled_recent = scaler.transform(recent_data)
        
        current_seq = torch.from_numpy(scaled_recent).float().unsqueeze(0).to(self.device)
        
        predictions = {}
        max_days = max(days)
        
        with torch.no_grad():
            for i in range(1, max_days + 1):
                pred = model(current_seq)
                
                # Inverse transform to get actual price
                # Create dummy array for inverse transform matching original feature shape
                dummy = np.zeros((1, len(features)))
                dummy[0, 0] = pred.item()
                actual_price = scaler.inverse_transform(dummy)[0, 0]
                
                if i in days:
                    predictions[f"{i}_day"] = float(actual_price)
                
                # Update sequence with prediction (assuming other features stay constant for simplicity)
                new_row = current_seq[0, -1, :].clone()
                new_row[0] = pred.item()
                current_seq = torch.cat((current_seq[:, 1:, :], new_row.unsqueeze(0).unsqueeze(0)), dim=1)

        return predictions


# Singleton instance
forecasting_engine = ForecastingEngine()
