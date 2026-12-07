#!/bin/bash
# Reproduce every model artifact and report from the raw datasets (about 6-8 minutes on 2 CPU cores).
set -euo pipefail
cd "$(dirname "$0")/../ml"
python3 prepare_yield.py                # clean yield data -> data/processed, reports/yield_cleaning.json
python3 build_nutrient_reference.py     # nutrient bands + product composition (rule/data-derived, no model)
python3 fertilizer_ablation.py          # leakage test that rejected the fertilizer model
python3 train_crop.py                   # -> artifacts/crop-v1.joblib, reports/crop-v1.json
python3 train_yield.py                  # -> artifacts/yield-v1.joblib, reports/yield-v1.json
cd ../backend && python3 -m app.ml.registry   # write real metrics into model_metadata
