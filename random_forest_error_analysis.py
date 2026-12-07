import pandas as pd
import numpy as np
import time
from sklearn.compose import ColumnTransformer
from sklearn.preprocessing import OneHotEncoder
from sklearn.ensemble import RandomForestRegressor
from sklearn.pipeline import Pipeline
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
print("Loading dataset...")
df = pd.read_csv(r"data\raw\crop_yield_dataset.csv")
df = df.sort_values(
    ["Region", "Crop", "Year"]
).reset_index(drop=True)
train = df[df["Year"].between(1966, 2007)].copy()
valid = df[df["Year"].between(2008, 2012)].copy()
numeric_features = [
    "Year", "Temperature", "Rainfall", "Humidity", "pH",
    "Nitrogen", "Phosphorus", "Potassium"
]
categorical_features = ["Crop", "Soil Type", "Region"]
features = numeric_features + categorical_features
preprocessor = ColumnTransformer([
    ("numeric", "passthrough", numeric_features),
    ("categorical", OneHotEncoder(handle_unknown="ignore"),
     categorical_features)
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
print("\nTraining Region-included Random Forest...")
start = time.time()
model.fit(
    train[features],
    np.log1p(train["Yield"])
)
print(f"Training completed in {time.time() - start:.1f} seconds.")
print("\nGenerating validation predictions...")
pred_log = model.predict(valid[features])
predictions = np.maximum(0, np.expm1(pred_log))
report = valid[
    ["Year", "Region", "Crop", "Yield"]
].copy()
report["Predicted_Yield"] = predictions
report["Error"] = report["Yield"] - report["Predicted_Yield"]
report["Absolute_Error"] = report["Error"].abs()
report["Squared_Error"] = report["Error"] ** 2
print("\n========== OVERALL METRICS ==========")
print("Rows:", len(report))
print("MAE:", round(mean_absolute_error(
    report["Yield"], report["Predicted_Yield"]), 4))
print("MSE:", round(mean_squared_error(
    report["Yield"], report["Predicted_Yield"]), 4))
print("RMSE:", round(np.sqrt(mean_squared_error(
    report["Yield"], report["Predicted_Yield"])), 4))
print("R2:", round(r2_score(
    report["Yield"], report["Predicted_Yield"]), 4))
print("\n========== ERROR DIRECTION ==========")
print("Overpredictions:", int((report["Error"] < 0).sum()))
print("Underpredictions:", int((report["Error"] > 0).sum()))
print("Exact predictions:", int((report["Error"] == 0).sum()))
print("\n========== 20 LARGEST ERRORS ==========")
top_errors = report.nlargest(20, "Absolute_Error")
print(top_errors.to_string(index=False))
print("\n========== CROP-WISE METRICS ==========")
crop_metrics = report.groupby("Crop").apply(
    lambda g: pd.Series({
        "Rows": len(g),
        "MAE": mean_absolute_error(g["Yield"], g["Predicted_Yield"]),
        "RMSE": np.sqrt(mean_squared_error(g["Yield"], g["Predicted_Yield"])),
        "Mean_Actual": g["Yield"].mean(),
        "Mean_Predicted": g["Predicted_Yield"].mean()
    }),
    include_groups=False
).reset_index()
crop_metrics = crop_metrics.sort_values("MAE", ascending=False)
print(crop_metrics.to_string(index=False))
print("\n========== YEAR-WISE METRICS ==========")
year_metrics = report.groupby("Year").apply(
    lambda g: pd.Series({
        "Rows": len(g),
        "MAE": mean_absolute_error(g["Yield"], g["Predicted_Yield"]),
        "RMSE": np.sqrt(mean_squared_error(g["Yield"], g["Predicted_Yield"])),
        "R2": r2_score(g["Yield"], g["Predicted_Yield"])
    }),
    include_groups=False
).reset_index()
print(year_metrics.to_string(index=False))
report.to_csv("random_forest_validation_predictions.csv", index=False)
top_errors.to_csv("random_forest_top_20_errors.csv", index=False)
crop_metrics.to_csv("random_forest_crop_metrics.csv", index=False)
year_metrics.to_csv("random_forest_year_metrics.csv", index=False)
print("\nReports saved successfully:")
print("1. random_forest_validation_predictions.csv")
print("2. random_forest_top_20_errors.csv")
print("3. random_forest_crop_metrics.csv")
print("4. random_forest_year_metrics.csv")
