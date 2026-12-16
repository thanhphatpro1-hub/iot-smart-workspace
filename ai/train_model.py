"""RandomForestClassifier training, evaluation, and 300 DPI chart export (T09).

Model artifact compatibility with gateway/ai_engine.py:
- Saves a fitted sklearn.ensemble.RandomForestClassifier directly via joblib.dump().
- Trained on pandas.DataFrame with exact locked feature order:
      ["temperature", "humidity", "delta_temp", "delta_hum"]
- Exact locked string classes:
      ("Normal", "Warning", "Anomaly")
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import joblib
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import (
    accuracy_score,
    classification_report,
    confusion_matrix,
    precision_recall_fscore_support,
)
from sklearn.model_selection import train_test_split

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from gateway.ai_engine import FEATURE_COLUMNS, VALID_LABELS

DEFAULT_INPUT_CSV = ROOT_DIR / "ai" / "data" / "dataset_real.csv"
DEFAULT_MODEL_OUT = ROOT_DIR / "ai" / "models" / "anomaly_rf.joblib"
DEFAULT_METRICS_OUT = ROOT_DIR / "ai" / "models" / "metrics_report.json"
DEFAULT_CHARTS_DIR = ROOT_DIR / "docs" / "charts"

CLASS_ORDER = list(VALID_LABELS)  # ["Normal", "Warning", "Anomaly"]
CLASS_COLORS = {
    "Normal": "#15803D",
    "Warning": "#B45309",
    "Anomaly": "#B91C1C",
}


def resolve_repo_path(path_arg: str | Path) -> Path:
    p = Path(path_arg)
    return p if p.is_absolute() else ROOT_DIR / p


def to_repo_relative_str(path: Path) -> str:
    """Format a path relative to repository root (POSIX slashes) to avoid host-specific paths."""
    resolved = path.resolve()
    try:
        return resolved.relative_to(ROOT_DIR).as_posix()
    except ValueError:
        return resolved.name


def configure_plot_style() -> None:
    plt.rcParams.update(
        {
            "figure.facecolor": "#FFFFFF",
            "axes.facecolor": "#FFFFFF",
            "axes.edgecolor": "#D1D5DB",
            "axes.labelcolor": "#1F2937",
            "xtick.color": "#374151",
            "ytick.color": "#374151",
            "text.color": "#1F2937",
            "font.family": "DejaVu Sans",
            "font.size": 10,
            "axes.titlesize": 12,
            "axes.titleweight": "bold",
            "grid.color": "#E5E7EB",
            "grid.linestyle": "--",
            "grid.linewidth": 0.7,
        }
    )


def load_and_validate_dataset(csv_path: Path) -> pd.DataFrame:
    if not csv_path.is_file():
        raise FileNotFoundError(f"Dataset CSV not found: {csv_path}")

    df = pd.read_csv(csv_path)
    required_cols = set(FEATURE_COLUMNS) | {"label"}
    missing = required_cols - set(df.columns)
    if missing:
        raise ValueError(f"Dataset missing required columns: {sorted(missing)}")

    df = df.dropna(subset=list(required_cols)).copy()
    for col in FEATURE_COLUMNS:
        df[col] = df[col].astype(float)
    df["label"] = df["label"].astype(str).str.strip()

    present_labels = set(df["label"].unique())
    missing_labels = set(CLASS_ORDER) - present_labels
    if missing_labels:
        raise ValueError(
            f"Dataset must contain all 3 classes {CLASS_ORDER}; missing: {sorted(missing_labels)}"
        )

    invalid_labels = present_labels - set(CLASS_ORDER)
    if invalid_labels:
        raise ValueError(
            f"Dataset contains unsupported labels {sorted(invalid_labels)}; "
            f"expected only {CLASS_ORDER}"
        )

    min_class_count = int(df["label"].value_counts().min())
    if min_class_count < 5:
        raise ValueError(
            f"Each class requires at least 5 samples for stratified 80/20 split; "
            f"minimum found={min_class_count}"
        )

    return df


def benchmark_inference_latency(
    clf: RandomForestClassifier,
    sample_row: pd.DataFrame,
    trials: int = 1000,
) -> dict[str, float | int]:
    """Measure single-sample predict + predict_proba latency across N trials (ms)."""
    # Warm-up 10 calls to avoid one-time JIT/cache skew
    for _ in range(10):
        clf.predict(sample_row)
        clf.predict_proba(sample_row)

    latencies_ms: list[float] = []
    for _ in range(trials):
        t0 = time.perf_counter()
        _ = clf.predict(sample_row)[0]
        _ = clf.predict_proba(sample_row)[0]
        latencies_ms.append((time.perf_counter() - t0) * 1000.0)

    arr = np.asarray(latencies_ms, dtype=float)
    return {
        "trials": int(trials),
        "mean_ms": round(float(np.mean(arr)), 4),
        "min_ms": round(float(np.min(arr)), 4),
        "max_ms": round(float(np.max(arr)), 4),
        "p95_ms": round(float(np.percentile(arr, 95)), 4),
        "std_ms": round(float(np.std(arr)), 4),
    }


def plot_confusion_matrix(cm: np.ndarray, out_path: Path) -> None:
    configure_plot_style()
    fig, ax = plt.subplots(figsize=(6.2, 5.2), dpi=300)
    im = ax.imshow(cm, interpolation="nearest", cmap="Blues")
    cbar = fig.colorbar(im, ax=ax, fraction=0.046, pad=0.04)
    cbar.set_label("Sample Count", fontsize=9)

    ax.set_xticks(range(len(CLASS_ORDER)))
    ax.set_yticks(range(len(CLASS_ORDER)))
    ax.set_xticklabels(CLASS_ORDER)
    ax.set_yticklabels(CLASS_ORDER)
    ax.set_xlabel("Predicted Label")
    ax.set_ylabel("True Label")
    ax.set_title("Random Forest Confusion Matrix (Test Split)")

    row_sums = cm.sum(axis=1, keepdims=True)
    thresh = cm.max() / 2.0 if cm.size else 0.0
    for i in range(cm.shape[0]):
        for j in range(cm.shape[1]):
            count = int(cm[i, j])
            pct = (count / row_sums[i, 0] * 100.0) if row_sums[i, 0] > 0 else 0.0
            color = "#FFFFFF" if count > thresh else "#111827"
            ax.text(
                j,
                i,
                f"{count}\n({pct:.1f}%)",
                ha="center",
                va="center",
                color=color,
                fontsize=10,
                fontweight="bold",
            )

    fig.tight_layout()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=300, bbox_inches="tight")
    plt.close(fig)


def plot_feature_importance(importances: dict[str, float], out_path: Path) -> None:
    configure_plot_style()
    ordered = sorted(importances.items(), key=lambda kv: kv[1])
    names = [k for k, _ in ordered]
    vals = [v * 100.0 for _, v in ordered]

    fig, ax = plt.subplots(figsize=(6.8, 4.2), dpi=300)
    bars = ax.barh(names, vals, color="#0F4C81", height=0.55, edgecolor="#0B3B64")
    ax.set_xlabel("Relative Importance (%)")
    ax.set_title("Random Forest Feature Importances")
    ax.set_xlim(0, max(vals) * 1.22 if vals and max(vals) > 0 else 100)
    ax.grid(axis="x", alpha=0.8)
    ax.set_axisbelow(True)

    for bar, val in zip(bars, vals):
        ax.text(
            bar.get_width() + 1.2,
            bar.get_y() + bar.get_height() / 2.0,
            f"{val:.1f}%",
            va="center",
            ha="left",
            fontsize=9.5,
            fontweight="bold",
            color="#1F2937",
        )

    fig.tight_layout()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=300, bbox_inches="tight")
    plt.close(fig)


def plot_dataset_distribution(df: pd.DataFrame, out_path: Path) -> None:
    configure_plot_style()
    fig, ax = plt.subplots(figsize=(7.0, 5.0), dpi=300)

    for lbl in CLASS_ORDER:
        sub = df[df["label"] == lbl]
        ax.scatter(
            sub["temperature"],
            sub["humidity"],
            label=f"{lbl} (n={len(sub)})",
            color=CLASS_COLORS[lbl],
            alpha=0.78,
            s=34,
            edgecolors="#FFFFFF",
            linewidths=0.45,
        )

    ax.set_xlabel("Temperature (°C)")
    ax.set_ylabel("Humidity (%)")
    ax.set_title("Microclimate Dataset Distribution (Temperature vs. Humidity)")
    ax.grid(True, alpha=0.8)
    ax.set_axisbelow(True)
    ax.legend(frameon=True, facecolor="#FFFFFF", edgecolor="#D1D5DB")

    fig.tight_layout()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=300, bbox_inches="tight")
    plt.close(fig)


def train_and_evaluate(
    input_csv: Path,
    model_out: Path,
    metrics_out: Path,
    charts_dir: Path,
    latency_trials: int = 1000,
) -> dict[str, Any]:
    df = load_and_validate_dataset(input_csv)

    X = df[FEATURE_COLUMNS]
    y = df["label"]

    X_train, X_test, y_train, y_test = train_test_split(
        X,
        y,
        test_size=0.2,
        stratify=y,
        random_state=42,
    )

    clf = RandomForestClassifier(
        n_estimators=100,
        max_depth=8,
        random_state=42,
    )
    clf.fit(X_train, y_train)

    y_pred = clf.predict(X_test)
    acc = float(accuracy_score(y_test, y_pred))
    prec_m, rec_m, f1_m, _ = precision_recall_fscore_support(
        y_test, y_pred, average="macro", zero_division=0
    )
    prec_w, rec_w, f1_w, _ = precision_recall_fscore_support(
        y_test, y_pred, average="weighted", zero_division=0
    )
    cls_report = classification_report(
        y_test, y_pred, labels=CLASS_ORDER, output_dict=True, zero_division=0
    )
    cm = confusion_matrix(y_test, y_pred, labels=CLASS_ORDER)

    importances = {
        col: round(float(imp), 6)
        for col, imp in zip(FEATURE_COLUMNS, clf.feature_importances_)
    }

    # Save fitted RandomForestClassifier directly for 100% compatibility with gateway/ai_engine.py
    model_out.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(clf, model_out)
    model_size_kb = round(model_out.stat().st_size / 1024.0, 2)

    sample_row = X_test.iloc[[0]].copy()
    latency_stats = benchmark_inference_latency(clf, sample_row, trials=latency_trials)

    # Export 3 clean 300 DPI charts
    charts_dir.mkdir(parents=True, exist_ok=True)
    cm_path = charts_dir / "ai_confusion_matrix.png"
    fi_path = charts_dir / "ai_feature_importance.png"
    dist_path = charts_dir / "ai_dataset_distribution.png"

    plot_confusion_matrix(cm, cm_path)
    plot_feature_importance(importances, fi_path)
    plot_dataset_distribution(df, dist_path)

    class_counts = {lbl: int((df["label"] == lbl).sum()) for lbl in CLASS_ORDER}
    report: dict[str, Any] = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "dataset_path": to_repo_relative_str(input_csv),
        "model_path": to_repo_relative_str(model_out),
        "model_artifact_type": type(clf).__name__,
        "model_size_kb": model_size_kb,
        "hyperparameters": {
            "n_estimators": 100,
            "max_depth": 8,
            "random_state": 42,
            "test_size": 0.2,
            "stratify": True,
        },
        "feature_columns": list(FEATURE_COLUMNS),
        "class_order": CLASS_ORDER,
        "dataset_summary": {
            "total_samples": int(len(df)),
            "train_samples": int(len(X_train)),
            "test_samples": int(len(X_test)),
            "class_counts": class_counts,
        },
        "metrics": {
            "accuracy": round(acc, 6),
            "accuracy_pct": round(acc * 100.0, 2),
            "precision_macro": round(float(prec_m), 6),
            "precision_weighted": round(float(prec_w), 6),
            "recall_macro": round(float(rec_m), 6),
            "recall_weighted": round(float(rec_w), 6),
            "f1_macro": round(float(f1_m), 6),
            "f1_weighted": round(float(f1_w), 6),
            "classification_report": cls_report,
            "confusion_matrix": cm.tolist(),
        },
        "feature_importances": importances,
        "inference_latency": latency_stats,
        "charts": [to_repo_relative_str(cm_path), to_repo_relative_str(fi_path), to_repo_relative_str(dist_path)],
    }

    metrics_out.parent.mkdir(parents=True, exist_ok=True)
    metrics_out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Train RandomForestClassifier (T09), evaluate metrics, and export 300 DPI charts."
    )
    parser.add_argument(
        "--input",
        type=str,
        default=str(DEFAULT_INPUT_CSV),
        help="Input labeled dataset CSV (default: ai/data/dataset_real.csv).",
    )
    parser.add_argument(
        "--model-out",
        type=str,
        default=str(DEFAULT_MODEL_OUT),
        help="Output joblib model path (default: ai/models/anomaly_rf.joblib).",
    )
    parser.add_argument(
        "--metrics-out",
        type=str,
        default=str(DEFAULT_METRICS_OUT),
        help="Output metrics JSON path (default: ai/models/metrics_report.json).",
    )
    parser.add_argument(
        "--charts-dir",
        type=str,
        default=str(DEFAULT_CHARTS_DIR),
        help="Output directory for 300 DPI PNG charts (default: docs/charts).",
    )
    parser.add_argument(
        "--latency-trials",
        type=int,
        default=1000,
        help="Number of single-sample inference timing trials (default: 1000).",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    input_csv = resolve_repo_path(args.input)
    model_out = resolve_repo_path(args.model_out)
    metrics_out = resolve_repo_path(args.metrics_out)
    charts_dir = resolve_repo_path(args.charts_dir)

    report = train_and_evaluate(
        input_csv=input_csv,
        model_out=model_out,
        metrics_out=metrics_out,
        charts_dir=charts_dir,
        latency_trials=args.latency_trials,
    )

    m = report["metrics"]
    lat = report["inference_latency"]
    print("=================================================================")
    print(" RandomForestClassifier Training & Evaluation Summary (T09)      ")
    print("=================================================================")
    print(f"Samples        : {report['dataset_summary']['total_samples']} "
          f"(train={report['dataset_summary']['train_samples']}, "
          f"test={report['dataset_summary']['test_samples']})")
    print(f"Accuracy       : {m['accuracy_pct']:.2f}%")
    print(f"F1 (macro/wgt) : {m['f1_macro']:.4f} / {m['f1_weighted']:.4f}")
    print(f"Inference (ms) : mean={lat['mean_ms']:.4f}, min={lat['min_ms']:.4f}, "
          f"max={lat['max_ms']:.4f}, p95={lat['p95_ms']:.4f} (n={lat['trials']})")
    print(f"Model saved    : {model_out} ({report['model_size_kb']} KB)")
    print(f"Metrics saved  : {metrics_out}")
    print(f"Charts saved   : {', '.join(Path(p).name for p in report['charts'])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
