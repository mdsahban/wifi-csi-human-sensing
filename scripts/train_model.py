import os
import glob
import logging
import pandas as pd
import numpy as np
import joblib
from scipy.signal import medfilt
from scipy.stats import skew, kurtosis
from sklearn.ensemble import RandomForestClassifier
from sklearn.model_selection import train_test_split
from sklearn.metrics import accuracy_score, classification_report

logging.basicConfig(level=logging.INFO, format='%(asctime)s [%(levelname)s] %(message)s')

# --- CONFIGURATION ---
DATASETS_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'datasets')
MODEL_OUT_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'backend', 'csi_model.pkl')
WINDOW_SIZE = 100
SMOOTHING_WINDOW = 5


def hampel_filter(data, window_size=5):
    if len(data) < window_size:
        return data
    return medfilt(data, kernel_size=window_size)

def moving_average(data, window_size=5):
    smoothed = []
    half = window_size // 2
    for i in range(len(data)):
        start = max(0, i - half)
        end = min(len(data), i + half + 1)
        window = data[start:end]
        avg = sum(window) / len(window)
        smoothed.append(avg)
    return smoothed

def extract_features(window_data):
    """
    Extract statistical features from a window of mean_amplitude values.
    Must exactly match backend/processing.py extract_ml_features()
    """
    if len(window_data) < 2:
        return None
        
    mean = np.mean(window_data)
    variance = np.var(window_data, ddof=0)
    min_val = np.min(window_data)
    max_val = np.max(window_data)
    range_val = max_val - min_val
    skew_val = float(skew(window_data, bias=False)) if np.std(window_data) > 0 else 0.0
    kurt_val = float(kurtosis(window_data, bias=False)) if np.std(window_data) > 0 else 0.0
    
    return [
        round(mean, 4),
        round(variance, 4),
        round(min_val, 4),
        round(max_val, 4),
        round(range_val, 4),
        round(skew_val, 4),
        round(kurt_val, 4)
    ]

def load_and_preprocess_data():
    X = []
    y = []
    
    if not os.path.exists(DATASETS_DIR):
        logging.error(f"Datasets directory not found: {DATASETS_DIR}")
        return X, y
        
    # Find all CSV files in subdirectories
    csv_files = glob.glob(os.path.join(DATASETS_DIR, '**', '*.csv'), recursive=True)
    
    if not csv_files:
        logging.error(f"No CSV files found in {DATASETS_DIR}")
        return X, y
        
    logging.info(f"Found {len(csv_files)} CSV files. Processing...")
    
    for file in csv_files:
        try:
            df = pd.read_csv(file)
            if 'mean_amplitude' not in df.columns or 'scenario' not in df.columns:
                logging.warning(f"Skipping {file} (missing columns)")
                continue
                
            scenario = df['scenario'].iloc[0]
            amplitudes = df['mean_amplitude'].values
            
            # Apply same filtering as processing.py
            filtered = hampel_filter(amplitudes, window_size=SMOOTHING_WINDOW)
            smoothed = moving_average(filtered, window_size=SMOOTHING_WINDOW)
            
            # Extract features over sliding windows
            # Step size = WINDOW_SIZE // 2 (50% overlap)
            step_size = max(1, WINDOW_SIZE // 2)
            
            for start_idx in range(0, len(smoothed) - WINDOW_SIZE + 1, step_size):
                window = smoothed[start_idx : start_idx + WINDOW_SIZE]
                features = extract_features(window)
                if features is not None:
                    X.append(features)
                    y.append(scenario)
                    
        except Exception as e:
            logging.error(f"Error processing {file}: {e}")
            
    return np.array(X), np.array(y)

def train_model():
    logging.info("Starting ML Training Pipeline...")
    X, y = load_and_preprocess_data()
    
    if len(X) == 0:
        logging.error("No data available to train the model. Please record data first using the dashboard.")
        return
        
    logging.info(f"Dataset loaded. Total samples: {len(X)}")
    
    # Split dataset
    X_train, X_test, y_train, y_test = train_test_split(X, y, test_size=0.2, random_state=42, stratify=y)
    
    # Train Random Forest
    logging.info("Training Random Forest Classifier...")
    clf = RandomForestClassifier(n_estimators=100, max_depth=10, random_state=42)
    clf.fit(X_train, y_train)
    
    # Evaluate
    y_pred = clf.predict(X_test)
    acc = accuracy_score(y_test, y_pred)
    logging.info(f"Model Accuracy on Test Set: {acc * 100:.2f}%")
    logging.info("\nClassification Report:\n" + classification_report(y_test, y_pred, zero_division=0))
    
    # Save Model
    joblib.dump(clf, MODEL_OUT_PATH)
    logging.info(f"Model saved successfully to {MODEL_OUT_PATH}")

if __name__ == '__main__':
    train_model()
