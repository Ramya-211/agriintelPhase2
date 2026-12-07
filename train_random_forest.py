import pandas as pd
import numpy as np
import time
from sklearn.compose import ColumnTransformer
from sklearn.preprocessing import OneHotEncoder
from sklearn.ensemble import RandomForestRegressor
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from sklearn.pipeline import Pipeline
df = pd.read_csv(r"data\raw\crop_yield_dataset.csv")
df = df.sort_values(["Region", "Crop", "Year"]).reset_index(drop=True)
train = df[df["Year"].between(1966, 2007)].copy()
valid = df[df["Year"].between(2008, 2012)].copy()
numeric_features = [
    "Year", "Temperature", "Rainfall", "Humidity", "pH",
    "Nitrogen", "Phosphorus", "Potassium"
]
categorical_features = ["Crop", "Soil Type"]
def evaluate(name, model, X, y):
    pred_log = model.predict(X)
    predictions = np.maximum(0, np.expm1(pred_log))
    mae = mean_absolute_error(y, predictions)
    mse = mean_squared_error(y, predictions)
    rmse = np.sqrt(mse)
    r2 = r2_score(y, predictions)
    print(f"\n{name}")
    print(f"Rows: {len(y):,}")
    print(f"MAE:  {mae:.4f}")
    print(f"MSE:  {mse:.4f}")
    print(f"RMSE: {rmse:.4f}")
    print(f"R2:   {r2:.4f}")
    return predictions
results = {}
for include_region in [True, False]:
    print("\n" + "=" * 55)
    print("RANDOM FOREST | Region included:", include_region)
    print("=" * 55)
    cats = categorical_features.copy()
    if include_region:
        cats.append("Region")
    features = numeric_features + cats
    preprocessor = ColumnTransformer([
        ("numeric", "passthrough", numeric_features),
        ("categorical", OneHotEncoder(handle_unknown="ignore"), cats)
    ])
    model = Pipeline([
        ("preprocessor", preprocessor),
        ("regressor", RandomForestRegressor(
            n_estimators=120,
            max_depth=24,
            min_samples_leaf=2,
            max_features=0.8,
            random_state=42,
            n_jobs=-1
        ))
    ])
    start = time.time()
    model.fit(
        train[features],
        np.log1p(train["Yield"])
    )
    elapsed = time.time() - start
    print(f"Training time: {elapsed:.1f} seconds")
    predictions = evaluate(
        "FULL VALIDATION",
        model,
        valid[features],
        valid["Yield"]
    )
    results["with_region" if include_region else "without_region"] = {
        "model": model,
        "predictions": predictions,
        "features": features
    }
print("\n--- FAIR COMPARISON ON PREVIOUS-YEAR COVERAGE ---")
previous = df[["Region", "Crop", "Year", "Yield"]].copy()
previous["Year"] += 1
previous = previous.rename(columns={"Yield": "PreviousYearYield"})
comparison = valid[["Region", "Crop", "Year", "Yield"]].copy()
comparison["_row_id"] = np.arange(len(comparison))
comparison = comparison.merge(
    previous,
    on=["Region", "Crop", "Year"],
    how="left",
    validate="one_to_one"
)
common_ids = comparison.dropna(subset=["PreviousYearYield"])["_row_id"].to_numpy()
common_actual = valid.iloc[common_ids]["Yield"]
for name, result in results.items():
    pred = result["predictions"][common_ids]
    print(f"\n{name}")
    print("Rows:", len(common_ids))
    print("MAE:", round(mean_absolute_error(common_actual, pred), 4))
    print("RMSE:", round(np.sqrt(mean_squared_error(common_actual, pred)), 4))
    print("R2:", round(r2_score(common_actual, pred), 4))
print("\nRandom Forest experiments completed.")
