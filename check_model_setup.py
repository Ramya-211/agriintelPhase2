import importlib.util
import pandas as pd
print("--- MODEL LIBRARY AVAILABILITY ---")
for package in ["xgboost", "torch", "tensorflow", "shap", "lime", "matplotlib", "seaborn"]:
    print(f"{package}: {'Available' if importlib.util.find_spec(package) else 'Not installed'}")
df = pd.read_csv(r"data\raw\crop_yield_dataset.csv")
print("\n--- CHRONOLOGICAL SPLIT ---")
splits = {
    "Train (1966–2007)": (1966, 2007),
    "Validation (2008–2012)": (2008, 2012),
    "Test (2013–2017)": (2013, 2017),
}
for name, (start, end) in splits.items():
    part = df[df["Year"].between(start, end)]
    print(f"{name}: {len(part):,} rows | "
          f"{part['Year'].min()}–{part['Year'].max()} | "
          f"{part['Region'].nunique()} districts")
print("\n--- DISTRICTS NOT SEEN IN TRAIN ---")
train_regions = set(df.loc[df["Year"].between(1966, 2007), "Region"])
test_regions = set(df.loc[df["Year"].between(2013, 2017), "Region"])
print("Unseen test districts:", len(test_regions - train_regions))
print("\n--- DISTRICT-CROP PAIRS NOT SEEN IN TRAIN ---")
train_pairs = set(zip(
    df.loc[df["Year"].between(1966, 2007), "Region"],
    df.loc[df["Year"].between(1966, 2007), "Crop"]
))
test_pairs = set(zip(
    df.loc[df["Year"].between(2013, 2017), "Region"],
    df.loc[df["Year"].between(2013, 2017), "Crop"]
))
print("Unseen test district-crop pairs:", len(test_pairs - train_pairs))
