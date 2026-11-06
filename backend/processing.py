"""
=============================================================================
processing.py - WiFi CSI Platform | Phase 2 & 3
=============================================================================
PURPOSE:
    Implements signal processing algorithms on the CSI amplitude data.
    Now upgraded with Hampel filters (outlier removal) and Machine Learning
    inference (Random Forest) for activity recognition.
=============================================================================
"""

import math
import logging
import os
from collections import deque

# We try to import the new data science libraries
try:
    import numpy as np
    from scipy.signal import medfilt
    from scipy.stats import skew, kurtosis
    import joblib
    ML_AVAILABLE = True
except ImportError:
    ML_AVAILABLE = False
    logging.warning("Machine Learning libraries (numpy, scipy, joblib) not found.")
    logging.warning("Run: pip install -r requirements.txt")

logger = logging.getLogger(__name__)

PRESENCE_THRESHOLD = 100.0


def hampel_filter(data, window_size=5):
    """
    Removes outliers (spikes) using a Median Filter approximation of Hampel.
    This is critical for removing AGC/MCS noise from commercial routers.
    """
    if not ML_AVAILABLE or len(data) < window_size:
        return list(data)  # fallback to raw data if libraries missing or data too small
    
    # medfilt applies a median filter, which effectively removes sudden spikes
    filtered_data = medfilt(data, kernel_size=window_size)
    return filtered_data.tolist()


def moving_average(data, window_size=5):
    if not data:
        return []
    smoothed = []
    half = window_size // 2
    for i in range(len(data)):
        start = max(0, i - half)
        end = min(len(data), i + half + 1)
        window = data[start:end]
        avg = sum(window) / len(window)
        smoothed.append(avg)
    return smoothed


def normalize(data):
    if not data:
        return []
    min_val = min(data)
    max_val = max(data)
    rang = max_val - min_val
    if rang == 0:
        return [0.5] * len(data)
    return [(x - min_val) / rang for x in data]


def compute_variance(data):
    n = len(data)
    if n < 2:
        return 0.0
    mean = sum(data) / n
    return sum((x - mean) ** 2 for x in data) / n


def compute_statistics(data):
    if not data:
        return {
            'mean': 0.0, 'variance': 0.0, 'std_dev': 0.0,
            'min': 0.0, 'max': 0.0, 'range': 0.0, 'count': 0,
            'skewness': 0.0, 'kurtosis': 0.0
        }

    n = len(data)
    mean = sum(data) / n
    variance = sum((x - mean) ** 2 for x in data) / n
    std_dev = math.sqrt(variance)
    min_val = min(data)
    max_val = max(data)
    
    skew_val = 0.0
    kurt_val = 0.0
    if ML_AVAILABLE and n > 2:
        # Compute advanced features for ML
        skew_val = float(skew(data, bias=False)) if np.std(data) > 0 else 0.0
        kurt_val = float(kurtosis(data, bias=False)) if np.std(data) > 0 else 0.0

    return {
        'mean': round(mean, 4),
        'variance': round(variance, 4),
        'std_dev': round(std_dev, 4),
        'min': round(min_val, 4),
        'max': round(max_val, 4),
        'range': round(max_val - min_val, 4),
        'skewness': round(skew_val, 4),
        'kurtosis': round(kurt_val, 4),
        'count': n
    }


def extract_ml_features(data):
    """
    Extracts exactly the features the Random Forest was trained on.
    Must match train_model.py
    """
    stats = compute_statistics(data)
    # Order must match exactly the columns used in training
    return [[
        stats['mean'],
        stats['variance'],
        stats['min'],
        stats['max'],
        stats['range'],
        stats['skewness'],
        stats['kurtosis']
    ]]


def detect_human_presence(variance, threshold=PRESENCE_THRESHOLD):
    presence = variance > threshold
    label = "Human Detected" if presence else "Empty Room"
    confidence = min(1.0, abs(variance - threshold) / threshold)

    return {
        'presence': presence,
        'label': label,
        'confidence': round(confidence, 4),
        'variance': round(variance, 4),
        'threshold': threshold
    }


class SignalProcessor:
    def __init__(self, window_size=100, smoothing_window=5,
                 threshold=PRESENCE_THRESHOLD):
        self.window_size = window_size
        self.smoothing_window = smoothing_window
        self.threshold = threshold
        self._raw_amplitudes = deque(maxlen=window_size)
        
        # Load ML Model if it exists
        self.model = None
        self.ml_ready = False
        self.model_path = os.path.join(os.path.dirname(__file__), 'csi_model.pkl')
        self.load_model()

    def load_model(self):
        if ML_AVAILABLE and os.path.exists(self.model_path):
            try:
                self.model = joblib.load(self.model_path)
                self.ml_ready = True
                logger.info(f"Successfully loaded ML model from {self.model_path}")
            except Exception as e:
                logger.error(f"Failed to load ML model: {e}")
        else:
            logger.info("No ML model found or missing dependencies. Running in Phase 1 (Threshold) mode.")

    def add(self, mean_amplitude):
        self._raw_amplitudes.append(mean_amplitude)

    def get_results(self):
        raw_list = list(self._raw_amplitudes)
        
        # 1. Hampel Filter (Outlier Removal)
        filtered = hampel_filter(raw_list, window_size=5)
        
        # 2. Moving Average Smoothing
        smoothed = moving_average(filtered, self.smoothing_window)
        normalized = normalize(smoothed)
        stats = compute_statistics(smoothed)
        
        # 3. Detection / Inference
        if self.ml_ready and len(smoothed) >= 10:  # Need minimum data for features
            features = extract_ml_features(smoothed)
            try:
                prediction = self.model.predict(features)[0]
                probabilities = self.model.predict_proba(features)[0]
                confidence = float(max(probabilities))
                
                # We determine 'presence' boolean by checking if it's NOT empty
                is_present = (prediction.lower() != 'empty_room')
                
                presence = {
                    'presence': is_present,
                    'label': prediction.replace('_', ' ').title(),
                    'confidence': round(confidence, 4),
                    'variance': stats['variance'],
                    'threshold': self.threshold,
                    'ml_mode': True
                }
            except Exception as e:
                logger.error(f"Prediction failed: {e}")
                presence = detect_human_presence(stats['variance'], self.threshold)
                presence['ml_mode'] = False
        else:
            # Fallback to Phase 1 variance threshold logic
            presence = detect_human_presence(stats['variance'], self.threshold)
            presence['ml_mode'] = False

        return {
            'raw': raw_list,
            'filtered': filtered,
            'smoothed': smoothed,
            'normalized': normalized,
            'stats': stats,
            'presence': presence
        }

    def set_threshold(self, new_threshold):
        self.threshold = new_threshold
        logger.info(f"Threshold updated to: {new_threshold}")

    def reset(self):
        self._raw_amplitudes.clear()

if __name__ == '__main__':
    logging.basicConfig(level=logging.INFO)
    print("Testing processing pipeline...")
    proc = SignalProcessor()
    for i in range(20):
        proc.add(45.0 + (i % 3))
    res = proc.get_results()
    print("Stats:", res['stats'])
    print("Presence:", res['presence'])
