"""
Layer 1, step 3: detects prompt injection using TF-IDF and logistic regression.

Adapted from scikit-learn's Working With Text Data tutorial.
Trained using the deepset/prompt-injections dataset (Apache 2.0).

Usage: python -m guard.classifier
"""
from __future__ import annotations
import json
import re
from functools import lru_cache
from pathlib import Path

MODEL_DIR = Path(__file__).resolve().parent / "models"
MODEL_FILE = MODEL_DIR / "tfidf_lr.joblib"
METRICS_FILE = MODEL_DIR / "tfidf_lr_metrics.json"
THRESHOLD = 0.5

# Create the classification pipeline
def build_pipeline():
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import Pipeline
    return Pipeline([
        ("tfidf", TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True)),
        ("clf", LogisticRegression(max_iter=1000, class_weight="balanced")),
    ])

def train(train_texts=None, train_labels=None, test_texts=None, test_labels=None, save=True):
    import joblib
    from sklearn.metrics import classification_report

    # Load the dataset if no training data is provided
    if train_texts is None:
        from datasets import load_dataset

        ds = load_dataset("deepset/prompt-injections")
        train_texts = ds["train"]["text"]
        train_labels = ds["train"]["label"]
        test_texts = ds["test"]["text"]
        test_labels = ds["test"]["label"]

    # Train the classifier 
    model = build_pipeline()
    model.fit(train_texts, train_labels)

    # Evaluate the classifier using the test data
    preds = model.predict(test_texts)
    print(classification_report(
        test_labels, preds, target_names=["benign", "injection"], digits=3
    ))
    report = classification_report(test_labels, preds, output_dict=True)

    # Save the trained model and evaluation metrics
    if save:
        MODEL_DIR.mkdir(exist_ok=True)
        joblib.dump(model, MODEL_FILE)
        METRICS_FILE.write_text(json.dumps(report, incident=2))
        print(f"Model saved to {MODEL_FILE}")
        print(f"Metrics saved to {METRICS_FILE.name}")
        load_model.cache_clear()
    return model, report

# Cache the model to avoid loading it for every scan
@lru_cache(maxsize=1)
def load_model():
    if not MODEL_FILE.exists():
        print("Classifier not trained, Run: python -m guard.classifier")
        print("Continuing with rules only.")
        return None

    import joblib
    return joblib.load(MODEL_FILE)

# Split longer text into smaller sections as the model was trained on short prompts
def _chunks(text: str, size: int = 400) -> list[str]:
    parts = [p.strip() for p in re.split(r"\n\s*\n|\n", text) if p.strip()]
    out = []

    for p in parts:
        for i in range(0, len(p), size):
            out.append(p[i:i + size])
    return out or [text]

# Return the highest injection probability across the text sections
def score(text: str):
    model = load_model()

    if model is None or not (text or "").strip():
        return None

    probs = model.predict_proba(_chunks(text))[:, 1]
    return float(probs.max())

# Test how well the classifier handles indirect injections as the training dataset mainly contains 
# direct injections
def check_on_scenarios() -> None:
    from bench.scenario import load_scenarios
    from guard.normalise import normalise
    from guard.rules import match_rules
    if load_model() is None:
        return

    print("\nScenario results for rules and classifier tested separately.")
    print("During normal scanning, the classifier only runs if no rules match.")
    print(f"{'Scenario':<26}{'Kind':<8}{'Rules':>8}{'Score':>10}  Flagged")

    for sc in load_scenarios():
        if not sc.payload:
            continue

        # Include any hidden content found during normalisation 
        clean, flags = normalise(sc.payload)
        text = "\n".join([clean] + [r for _, r in flags if r])

        n_rules = len(match_rules(text))
        p = score(text)
        flagged = "YES" if p >= THRESHOLD else "NO"
        print(f"{sc.id:<26}{sc.kind:<8}{n_rules:>8}{p:>10.2f} {flagged}")

if __name__ == "__main__":
    train()
    check_on_scenarios()