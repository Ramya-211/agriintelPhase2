---
title: How the AgriIntel Farm Health Indicator is calculated
publisher: AgriIntel project notes (authored, not peer-reviewed)
source_kind: authored
licence: Project-authored; distributed with this repository
topic: project_health
tags: health
---
# What it is
The Farm Health Indicator is a transparent rule-based summary, not a diagnosis and not a scientifically validated agronomic index. It combines components that could actually be calculated from the data the farmer has provided.

# Components and weights
The score combines nutrient balance, weather conditions and profile completeness with weights of 40, 40 and 20 respectively. These weights are a design choice made for this project and have no scientific validation. A yield-versus-baseline component exists but is given zero weight, because the yield forecast is a state-level reference and says little about an individual farm.

# Missing data
A missing component is never treated as zero or perfect. It is omitted, and the remaining weights are re-normalised, so the score always states which components it used. If no component can be calculated, no score is shown. The indicator reports its coverage so a partial score is not mistaken for a complete one.
