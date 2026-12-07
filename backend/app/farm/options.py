"""Allowed values for profile fields. States, seasons and crops mirror the datasets the models are trained on
(a test keeps them in sync); soil types and irrigation are general agronomy categories."""

STATES = ["Andhra Pradesh", "Arunachal Pradesh", "Assam", "Bihar", "Chhattisgarh", "Delhi", "Goa", "Gujarat", "Haryana",
          "Himachal Pradesh", "Jammu and Kashmir", "Jharkhand", "Karnataka", "Kerala", "Madhya Pradesh", "Maharashtra",
          "Manipur", "Meghalaya", "Mizoram", "Nagaland", "Odisha", "Puducherry", "Punjab", "Sikkim", "Tamil Nadu",
          "Telangana", "Tripura", "Uttar Pradesh", "Uttarakhand", "West Bengal"]
SEASONS = ["Kharif", "Rabi", "Summer", "Autumn", "Winter", "Whole Year"]
CROPS = ["apple", "banana", "blackgram", "chickpea", "coconut", "coffee", "cotton", "grapes", "jute", "kidneybeans", "lentil",
         "maize", "mango", "mothbeans", "mungbean", "muskmelon", "orange", "papaya", "pigeonpeas", "pomegranate", "rice", "watermelon"]
SOIL_TYPES = ["Sandy", "Loamy", "Clay", "Silty", "Black", "Red", "Alluvial", "Laterite"]
IRRIGATION = ["Rainfed", "Canal", "Drip", "Sprinkler", "Tube well / borewell", "Other"]


def all_options() -> dict:
    return {"states": STATES, "seasons": SEASONS, "crops": CROPS, "soil_types": SOIL_TYPES, "irrigation": IRRIGATION}
