import os
import time
import warnings

import numpy as np
import pandas as pd

from sklearn.ensemble import RandomForestClassifier
from sklearn.impute import SimpleImputer
from sklearn.metrics import (
    accuracy_score, balanced_accuracy_score, classification_report,
    cohen_kappa_score, confusion_matrix, f1_score, log_loss,
    matthews_corrcoef, precision_recall_fscore_support,
    precision_score, recall_score,
)
from sklearn.model_selection import RandomizedSearchCV, StratifiedKFold, train_test_split
from sklearn.pipeline import Pipeline

warnings.filterwarnings("ignore", message=".*sklearn.utils.parallel.delayed.*")
os.environ.setdefault("PYTHONWARNINGS", "ignore::UserWarning")

from common import RAW, SEED, now_utc_iso, save_artifact, save_report, sha256_file

FEATURES = ["N", "P", "K", "temperature", "humidity", "ph", "rainfall"]
VERSION = "crop-v1"
TARGET = "label"
TEST_SIZE = 0.20
CV_FOLDS = 5
TOP_K = 3


def inspect_dataset(df):
    """Print common Pandas EDA checks before cleaning or model training."""
    print("\n" + "=" * 75)
    print("EXPLORATORY DATA ANALYSIS (EDA) - RAW DATASET")
    print("=" * 75)
    print("\n First five rows - df.head()")
    print(df.head())
    print("\n Last five rows - df.tail()")
    print(df.tail())
    print("\n Five random rows - df.sample(5)")
    print(df.sample(min(5, len(df)), random_state=SEED))
    print("\n Shape (rows, columns) - df.shape")
    print(df.shape)
    print("\n Column names - df.columns")
    print(df.columns.tolist())
    print("\n Data types - df.dtypes")
    print(df.dtypes)
    print("\n DataFrame information - df.info()")
    df.info()
    print("\n Non-null counts - df.count()")
    print(df.count())
    print("\n Unique-value counts - df.nunique()")
    print(df.nunique())
    print("\n Numerical statistics - df.describe()")
    print(df.describe(include="all").transpose())
    print("\n  Missing values per column - df.isnull().sum()")
    print(df.isnull().sum())
    print("Total missing values:", int(df.isnull().sum().sum()))
    print("\n  Duplicate row count - df.duplicated().sum()")
    print(int(df.duplicated().sum()))
    if TARGET in df.columns:
        print("\n  Crop-label distribution - value_counts()")
        print(df[TARGET].value_counts(dropna=False))
        print("Unique crop labels:", int(df[TARGET].nunique(dropna=True)))
    print("\n  Numeric correlation matrix - df.corr(numeric_only=True)")
    print(df.corr(numeric_only=True))
    print("=" * 75)


def clean_crop_dataset(df):
    """Conservative cleaning; learned imputation is fitted later on training folds."""
    required = FEATURES + [TARGET]
    missing_columns = sorted(set(required) - set(df.columns))
    if missing_columns:
        raise ValueError(f"Missing dataset columns: {missing_columns}")

    original_rows = len(df)
    work = df[required].copy()
    work[TARGET] = work[TARGET].astype("string").str.strip().replace("", pd.NA)
    missing_target_rows = int(work[TARGET].isna().sum())
    work = work.dropna(subset=[TARGET]).copy()

    invalid_numeric_counts = {}
    infinite_counts = {}
    for feature in FEATURES:
        before_missing = work[feature].isna()
        converted = pd.to_numeric(work[feature], errors="coerce")
        invalid_numeric_counts[feature] = int((converted.isna() & ~before_missing).sum())
        work[feature] = converted

        values = work[feature].to_numpy(dtype=float)
        infinite = np.isinf(values)
        infinite_counts[feature] = int(infinite.sum())
        work.loc[infinite, feature] = np.nan
    missing_feature_counts = {f: int(work[f].isna().sum()) for f in FEATURES}

    duplicate_rows = int(work.duplicated(subset=required).sum())
    work = work.drop_duplicates(subset=required, keep="first").copy()

    # IQR outliers are reported, not automatically deleted.
    numeric = work[FEATURES]
    q1, q3 = numeric.quantile(0.25), numeric.quantile(0.75)
    iqr = q3 - q1
    outliers = ((numeric < q1 - 1.5 * iqr) | (numeric > q3 + 1.5 * iqr)).sum()

    # Clear domain violations only; do not invent pH/temperature cutoffs.
    invalid_domain = (
        (work["N"] < 0) | (work["P"] < 0) | (work["K"] < 0)
        | (work["rainfall"] < 0) | (work["humidity"] < 0)
        | (work["humidity"] > 100)
    )
    invalid_domain_rows = int(invalid_domain.sum())
    work = work.loc[~invalid_domain].copy()

    if work.empty:
        raise ValueError("No usable rows remain after data cleaning.")
    if work[TARGET].nunique() < 2:
        raise ValueError("At least two crop classes are required.")

    summary = {
        "original_rows": int(original_rows),
        "rows_with_missing_target_removed": missing_target_rows,
        "exact_duplicate_rows_removed": duplicate_rows,
        "domain_invalid_rows_removed": invalid_domain_rows,
        "final_rows": int(len(work)),
        "rows_removed_total": int(original_rows - len(work)),
        "missing_feature_values_before_imputation": missing_feature_counts,
        "unparseable_numeric_values_converted_to_missing": invalid_numeric_counts,
        "infinite_values_converted_to_missing": infinite_counts,
        "iqr_outlier_counts_retained_for_investigation": {
            str(k): int(v) for k, v in outliers.items()
        },
        "preprocessing": {
            "numeric_imputation": "median, fitted on training folds only",
            "scaling": "not applied; Random Forest does not require scaling",
            "categorical_feature_encoding": "not required; all input features are numeric",
            "target": "missing target rows removed; target is never imputed",
        },
    }
    return work.reset_index(drop=True), summary


def expected_calibration_error(y_true, probabilities, classes, bins=10):
    """ECE using the confidence of each prediction's top class."""
    probabilities = np.asarray(probabilities)
    y_true = np.asarray(y_true)
    predicted_indices = probabilities.argmax(axis=1)
    confidence = probabilities.max(axis=1)
    predictions = np.asarray(classes)[predicted_indices]
    correct = (predictions == y_true).astype(float)
    edges = np.linspace(0.0, 1.0, bins + 1)
    ece = 0.0
    for i in range(bins):
        lower, upper = edges[i], edges[i + 1]
        if i == bins - 1:
            mask = (confidence >= lower) & (confidence <= upper)
        else:
            mask = (confidence >= lower) & (confidence < upper)
        if mask.any():
            ece += mask.mean() * abs(correct[mask].mean() - confidence[mask].mean())
    return float(ece)


def evaluate_model(model, X_test, y_test):
    probabilities = model.predict_proba(X_test)
    predictions = model.predict(X_test)
    classes = model.classes_

    precision, recall, f1, support = precision_recall_fscore_support(
        y_test, predictions, labels=classes, zero_division=0
    )
    top_k_indices = np.argsort(probabilities, axis=1)[:, -TOP_K:]
    top_k_predictions = classes[top_k_indices]
    top_k_accuracy = np.mean([
        actual in predicted for actual, predicted in zip(y_test, top_k_predictions)
    ])

    per_class = {
        str(c): {
            "precision": round(float(p), 4),
            "recall": round(float(r), 4),
            "f1": round(float(f), 4),
            "support": int(s),
        }
        for c, p, r, f, s in zip(classes, precision, recall, f1, support)
    }

    metrics = {
        "accuracy": float(accuracy_score(y_test, predictions)),
        "balanced_accuracy": float(balanced_accuracy_score(y_test, predictions)),
        "precision_macro": float(precision_score(y_test, predictions, average="macro", zero_division=0)),
        "recall_macro": float(recall_score(y_test, predictions, average="macro", zero_division=0)),
        "f1_macro": float(f1_score(y_test, predictions, average="macro", zero_division=0)),
        "precision_weighted": float(precision_score(y_test, predictions, average="weighted", zero_division=0)),
        "recall_weighted": float(recall_score(y_test, predictions, average="weighted", zero_division=0)),
        "f1_weighted": float(f1_score(y_test, predictions, average="weighted", zero_division=0)),
        "log_loss": float(log_loss(y_test, probabilities, labels=classes)),
        "top3_accuracy": float(top_k_accuracy),
        "matthews_corrcoef": float(matthews_corrcoef(y_test, predictions)),
        "cohen_kappa": float(cohen_kappa_score(y_test, predictions)),
        "ece_top1": expected_calibration_error(y_test, probabilities, classes),
        "mean_top1_probability": float(probabilities.max(axis=1).mean()),
        "per_class": per_class,
        "confusion_matrix": {
            "labels": [str(c) for c in classes],
            "matrix": confusion_matrix(y_test, predictions, labels=classes).tolist(),
        },
        "classification_report": classification_report(
            y_test, predictions, labels=classes, zero_division=0, output_dict=True
        ),
    }
    return metrics, predictions


def main():
    start_time = time.time()
    csv = RAW / "crop_recommendation.csv"

    print("\n" + "=" * 75)
    print("AGRIINTEL AI - CROP RECOMMENDATION MODEL TRAINING")
    print("Algorithm: Random Forest Classifier ONLY")
    print("=" * 75)

    if not csv.exists():
        raise FileNotFoundError(f"Dataset not found: {csv}")

    raw_df = pd.read_csv(csv)
    print(f"\nRaw dataset: {csv.name}")
    print(f"Raw rows: {len(raw_df)}")

    # 1. Explore the raw data before changing it.
    inspect_dataset(raw_df)

    # 2. Data cleaning and quality assessment.
    print("\n[1/6] DATA CLEANING AND QUALITY ASSESSMENT")
    df, cleaning_summary = clean_crop_dataset(raw_df)
    print(f"Rows after cleaning: {len(df)}")
    print("Missing feature values before imputation:",
          sum(cleaning_summary["missing_feature_values_before_imputation"].values()))
    print("Exact duplicates removed:", cleaning_summary["exact_duplicate_rows_removed"])
    print("Domain-invalid rows removed:", cleaning_summary["domain_invalid_rows_removed"])
    print("IQR outlier counts (retained):",
          cleaning_summary["iqr_outlier_counts_retained_for_investigation"])

    X = df[FEATURES].copy()
    y = df[TARGET].astype(str).copy()
    classes = sorted(y.unique())
    print(f"\nDataset: {csv.name}")
    print(f"Cleaned rows: {len(df)}")
    print(f"Features: {FEATURES}")
    print(f"Number of crop classes: {len(classes)}")
    print(f"Class distribution:\n{y.value_counts().sort_index()}")

    if y.value_counts().min() < CV_FOLDS:
        raise ValueError(
            f"Each crop class needs at least {CV_FOLDS} records for "
            "stratified cross-validation."
        )

    # 2. Hold out test data before fitting any learned preprocessing.
    print("\n[2/6] STRATIFIED TRAIN-TEST SPLIT")
    X_train, X_test, y_train, y_test = train_test_split(
        X, y, test_size=TEST_SIZE, stratify=y, random_state=SEED
    )
    print(f"Training samples: {len(X_train)}")
    print(f"Untouched test samples: {len(X_test)}")

    # 3. Median imputation is fitted inside each training fold.
    print("\n[3/6] PREPROCESSING PIPELINE")
    pipeline = Pipeline([
        ("imputer", SimpleImputer(strategy="median")),
        ("classifier", RandomForestClassifier(
            random_state=SEED, n_jobs=1, bootstrap=True
        )),
    ])

    cv = StratifiedKFold(n_splits=CV_FOLDS, shuffle=True, random_state=SEED)

    # 4. Same Random Forest search space, iteration count and scoring metric.
    print("\n[4/6] RANDOM FOREST HYPERPARAMETER TUNING")
    parameter_space = {
        "classifier__n_estimators": [300, 400, 500, 600, 700],
        "classifier__max_depth": [None, 15, 20, 25, 30],
        "classifier__min_samples_split": [2, 4, 6, 8],
        "classifier__min_samples_leaf": [1, 2, 3],
        "classifier__max_features": ["sqrt", 0.8, 1.0],
        "classifier__class_weight": [None, "balanced"],
        "classifier__criterion": ["gini", "entropy"],
    }

    search = RandomizedSearchCV(
        estimator=pipeline,
        param_distributions=parameter_space,
        n_iter=20,
        scoring="f1_macro",
        cv=cv,
        random_state=SEED,
        n_jobs=2,
        verbose=2,
        refit=True,
        return_train_score=True,
        error_score="raise",
    )

    print("\nStarting Random Forest hyperparameter tuning...")
    search.fit(X_train, y_train)
    best_model = search.best_estimator_
    best_index = search.best_index_
    cv_results = search.cv_results_

    cv_summary = {
        "best_cv_macro_f1": float(search.best_score_),
        "best_cv_macro_f1_std": float(cv_results["std_test_score"][best_index]),
        "best_cv_train_macro_f1": float(cv_results["mean_train_score"][best_index]),
        "best_parameters": {
            key.replace("classifier__", ""): value
            for key, value in search.best_params_.items()
        },
        "cv_folds": CV_FOLDS,
        "search_iterations": 20,
        "scoring": "f1_macro",
    }

    print("\n" + "=" * 75)
    print("BEST RANDOM FOREST CONFIGURATION")
    print("=" * 75)
    print(cv_summary["best_parameters"])
    print(f"CV Macro-F1: {search.best_score_:.5f}")

    print("\nTop hyperparameter configurations:")
    ranking = pd.DataFrame(cv_results).sort_values("rank_test_score").head(5)
    for _, row in ranking.iterrows():
        print(
            f"Rank {int(row['rank_test_score'])}: "
            f"Macro-F1={row['mean_test_score']:.5f} "
            f"+/- {row['std_test_score']:.5f}"
        )

    # 5. Score the untouched test set once.
    print("\n[5/6] FINAL TEST EVALUATION")
    test_metrics, predictions = evaluate_model(best_model, X_test, y_test)

    print("\n" + "=" * 75)
    print("FINAL RANDOM FOREST TEST RESULTS")
    print("=" * 75)
    for metric in [
        "accuracy", "balanced_accuracy", "precision_macro", "recall_macro",
        "f1_macro", "precision_weighted", "recall_weighted", "f1_weighted",
        "log_loss", "top3_accuracy", "matthews_corrcoef", "cohen_kappa",
        "ece_top1", "mean_top1_probability",
    ]:
        print(f"{metric:30s}: {test_metrics[metric]:.5f}")

    print("\nPer-crop classification report:")
    print(classification_report(
        y_test, predictions, labels=best_model.classes_, zero_division=0
    ))

    fitted_forest = best_model.named_steps["classifier"]
    feature_importance = {
        feature: float(importance)
        for feature, importance in sorted(
            zip(FEATURES, fitted_forest.feature_importances_),
            key=lambda item: item[1],
            reverse=True,
        )
    }

    print("\nRandom Forest feature importance:")
    for feature, importance in feature_importance.items():
        print(f"{feature:20s}: {importance:.6f}")

    # Calculate descriptive reference ranges from imputed training data only.
    X_train_imputed = pd.DataFrame(
        best_model.named_steps["imputer"].transform(X_train),
        columns=FEATURES,
        index=X_train.index,
    )
    training_frame = X_train_imputed.copy()
    training_frame[TARGET] = y_train.values

    crop_reference = {
        str(crop): {
            feature: {
                "p10": round(float(group[feature].quantile(0.10)), 2),
                "median": round(float(group[feature].median()), 2),
                "p90": round(float(group[feature].quantile(0.90)), 2),
            }
            for feature in FEATURES
        }
        for crop, group in training_frame.groupby(TARGET)
    }

    ranges = {
        feature: [
            float(X_train_imputed[feature].min()),
            float(X_train_imputed[feature].max()),
        ]
        for feature in FEATURES
    }

    data_hash = sha256_file(csv)

    # Store the whole fitted Pipeline so inference uses the same imputer + forest.
    artifact = {
        "model": best_model,
        "raw_model": best_model,
        "features": FEATURES,
        "classes": list(best_model.classes_),
        "crop_reference": crop_reference,
        "ranges": ranges,
        "preprocessing": {
            "pipeline_steps": ["median_imputer", "random_forest_classifier"],
            "imputer_statistics": {
                feature: float(value)
                for feature, value in zip(
                    FEATURES, best_model.named_steps["imputer"].statistics_
                )
            },
        },
    }

    artifact_path = save_artifact(artifact, f"{VERSION}.joblib")
    elapsed = time.time() - start_time

    report = {
        "task": "crop_recommendation",
        "version": VERSION,
        "algorithm": "RandomForestClassifier",
        "trained_at": now_utc_iso(),
        "dataset": csv.name,
        "dataset_sha256": data_hash,
        "rows": int(len(df)),
        "raw_rows": int(len(raw_df)),
        "features": FEATURES,
        "classes": [str(c) for c in classes],
        "data_cleaning": cleaning_summary,
        "preprocessing": {
            "method": "scikit-learn Pipeline",
            "numeric_imputation": "median",
            "imputer_fitted_with_training_data_only": True,
            "scaling": "not applied; Random Forest does not require scaling",
            "categorical_feature_encoding": "not required for numeric input features",
        },
        "metrics": {
            "cross_validation": cv_summary,
            "test": test_metrics,
            "split": {
                "train": len(X_train),
                "test": len(X_test),
                "method": "stratified 80/20 split",
                "random_state": SEED,
            },
        },
        "feature_importance": feature_importance,
        "training_seconds": round(elapsed, 2),
        "notes": [
            "Only RandomForestClassifier was used.",
            "No DummyClassifier or alternative classifier was trained.",
            "Data cleaning was performed before splitting.",
            "Missing numerical features are imputed using a median imputer fitted only on training folds.",
            "Missing target labels are removed and reported; target labels are never imputed.",
            "Confirmed exact duplicate feature+target rows are removed.",
            "IQR outliers are reported but retained unless independently identified as invalid.",
            "Hyperparameter selection used training data only.",
            "The final test set was not used for model selection.",
            "The saved artifact contains the fitted preprocessing and classifier Pipeline.",
            "Reference ranges were calculated from imputed training data only.",
            "The dataset is idealised; test metrics do not establish field performance.",
            "Predicted probabilities are model confidence, not guaranteed agronomic suitability.",
        ],
    }

    report_path = save_report(report, f"{VERSION}.json")

    print("\n[6/6] SAVING MODEL AND REPORT")
    print("\n" + "=" * 75)
    print("TRAINING COMPLETED")
    print("=" * 75)
    print("Algorithm: Random Forest Classifier")
    print(f"Training time: {elapsed:.2f} seconds")
    print(f"Model artifact: {artifact_path}")
    print(f"Evaluation report: {report_path}")
    print("Preprocessing: median imputation + Random Forest Pipeline")
    print("No other classifier was used.")
    print("=" * 75)


if __name__ == "__main__":
    main()
