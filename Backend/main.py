from fastapi import FastAPI, UploadFile, File
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
import sqlite3
import os
import hashlib
import pandas as pd
import requests as req
from google import genai
from google.genai import types
from deep_translator import GoogleTranslator
from gtts import gTTS
import base64
import io

# ─── Gemini API Setup ─────────────────────────────────────────────────────────
# Get FREE API key from: https://aistudio.google.com/app/apikey
# Paste your key below
GEMINI_API_KEY = "AIzaSyA1A77j-qPvE4ZbQxMRCQJKrlHAEyeupZk"
gemini_client = genai.Client(api_key=GEMINI_API_KEY)

app = FastAPI(title="AI Farming Assistant")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

os.makedirs("../Database", exist_ok=True)
os.makedirs("../audio",    exist_ok=True)

conn   = sqlite3.connect("../Database/users.db", check_same_thread=False)
cursor = conn.cursor()
cursor.execute("""
CREATE TABLE IF NOT EXISTS users(
    username TEXT PRIMARY KEY,
    password TEXT
)
""")
conn.commit()

# ─── Load Dataset ─────────────────────────────────────────────────────────────
try:
    dataset = pd.read_csv("Backend/Datasets/crop_recommendation.csv")
    dataset.columns = [c.lower().strip() for c in dataset.columns]
    print("Dataset loaded. Crops:", dataset["label"].str.lower().unique()[:10].tolist())
except Exception as e:
    print(f"Warning: Dataset not loaded: {e}")
    dataset = None

# ─── Pydantic Models ──────────────────────────────────────────────────────────

class AuthData(BaseModel):
    username: str
    password: str

class CropData(BaseModel):
    crop_name: str

class WeatherData(BaseModel):
    city: str

class ChatData(BaseModel):
    message: str
    history: list = []

class FertilizerData(BaseModel):
    crop_name: str
    soil_type: str = "loamy"
    growth_stage: str = "vegetative"

class IrrigationData(BaseModel):
    crop_name: str
    city: str = ""
    soil_type: str = "loamy"

class MarketPriceData(BaseModel):
    crop_name: str
    state: str
    season: str = "Kharif"

# ─── Helpers ──────────────────────────────────────────────────────────────────

def hash_password(password: str) -> str:
    return hashlib.sha256(password.encode()).hexdigest()


def detect_language_by_script(text: str) -> str:
    """Detect language by Unicode character ranges. No external library needed."""
    telugu    = sum(1 for c in text if "\u0C00" <= c <= "\u0C7F")
    hindi     = sum(1 for c in text if "\u0900" <= c <= "\u097F")
    tamil     = sum(1 for c in text if "\u0B80" <= c <= "\u0BFF")
    kannada   = sum(1 for c in text if "\u0C80" <= c <= "\u0CFF")
    malayalam = sum(1 for c in text if "\u0D00" <= c <= "\u0D7F")
    bengali   = sum(1 for c in text if "\u0980" <= c <= "\u09FF")
    gujarati  = sum(1 for c in text if "\u0A80" <= c <= "\u0AFF")
    punjabi   = sum(1 for c in text if "\u0A00" <= c <= "\u0A7F")
    arabic    = sum(1 for c in text if "\u0600" <= c <= "\u06FF")
    chinese   = sum(1 for c in text if "\u4E00" <= c <= "\u9FFF")

    scores = {
        "te": telugu,  "hi": hindi,  "ta": tamil,    "kn": kannada,
        "ml": malayalam, "bn": bengali, "gu": gujarati,
        "pa": punjabi,   "ar": arabic,  "zh-CN": chinese,
    }
    best = max(scores, key=scores.get)
    if scores[best] > 0:
        return best

    t = text.lower()
    if any(w in t for w in ["kya","hai","mera","kaise","batao","nahi","haan","ke liye","mujhe"]):
        return "hi"
    if any(w in t for w in ["em","cheppandi","ela","meeru","nenu","undi","ante","cheyali","kavali"]):
        return "te"
    if any(w in t for w in ["enna","epdi","sollu","vanakkam","nandri","aam","illai","romba"]):
        return "ta"
    if any(w in t for w in ["enu","heli","namaskara","ella","beku","illa","heige"]):
        return "kn"
    return "en"


GTTS_LANG_MAP = {
    "te":"te","hi":"hi","ta":"ta","kn":"kn","ml":"ml",
    "bn":"bn","gu":"gu","pa":"pa","ar":"ar","zh-CN":"zh-CN",
    "en":"en","fr":"fr","de":"de","es":"es",
}

TRANSLATOR_LANG_MAP = {
    "te":"telugu","hi":"hindi","ta":"tamil","kn":"kannada",
    "ml":"malayalam","bn":"bengali","gu":"gujarati","pa":"punjabi",
    "ar":"arabic","zh-CN":"chinese (simplified)",
    "en":"english","fr":"french","de":"german","es":"spanish",
}


def voice_reply_base64(text: str, user_input: str) -> tuple:
    """Translate reply to user's language and return base64 audio."""
    lang_code = detect_language_by_script(user_input)
    try:
        if lang_code == "en":
            translated = text
        else:
            target = TRANSLATOR_LANG_MAP.get(lang_code, "english")
            translated = GoogleTranslator(source="english", target=target).translate(text)
    except Exception:
        translated = text
        lang_code  = "en"

    try:
        tts = gTTS(translated, lang=GTTS_LANG_MAP.get(lang_code, "en"))
        buf = io.BytesIO()
        tts.write_to_fp(buf)
        buf.seek(0)
        audio_b64 = base64.b64encode(buf.read()).decode("utf-8")
    except Exception:
        try:
            tts = gTTS(text, lang="en")
            buf = io.BytesIO()
            tts.write_to_fp(buf)
            buf.seek(0)
            audio_b64 = base64.b64encode(buf.read()).decode("utf-8")
            translated = text
        except Exception:
            audio_b64 = ""
    return translated, audio_b64


# ─── Static Data ──────────────────────────────────────────────────────────────

FERTILIZER_DB = {
    "rice":      {"N":120,"P":60, "K":60, "note":"Apply N in 3 splits: basal, tillering, panicle initiation."},
    "wheat":     {"N":120,"P":60, "K":40, "note":"Apply P & K as basal dose before sowing."},
    "maize":     {"N":150,"P":75, "K":50, "note":"Top-dress with urea at knee-high stage."},
    "cotton":    {"N":100,"P":50, "K":50, "note":"Apply boron for boll development."},
    "sugarcane": {"N":250,"P":100,"K":100,"note":"Apply in ratoons; reduce N if rainy."},
    "potato":    {"N":180,"P":80, "K":150,"note":"High K demand; apply in 2 splits."},
    "tomato":    {"N":120,"P":80, "K":80, "note":"Foliar spray of calcium to prevent blossom end rot."},
    "onion":     {"N":100,"P":50, "K":50, "note":"Avoid excess N near harvest to improve shelf life."},
    "soybean":   {"N":30, "P":60, "K":40, "note":"Low N since legume fixes nitrogen; inoculate seeds."},
    "groundnut": {"N":25, "P":50, "K":75, "note":"Apply gypsum at pegging stage for calcium."},
    "banana":    {"N":200,"P":60, "K":300,"note":"K critical for bunch weight; split into monthly doses."},
    "mango":     {"N":100,"P":50, "K":100,"note":"Apply pre-flowering; avoid N during flowering."},
    "default":   {"N":80, "P":40, "K":40, "note":"General recommendation; verify with soil test."},
}

IRRIGATION_DB = {
    "rice":      {"method":"Flood / AWD",      "interval_days":3,  "water_mm":150,"tip":"Alternate wetting & drying saves 30% water."},
    "wheat":     {"method":"Furrow / Sprinkler","interval_days":10, "water_mm":60, "tip":"Critical stages: CRI, tillering, grain fill."},
    "maize":     {"method":"Furrow / Drip",     "interval_days":7,  "water_mm":50, "tip":"Avoid waterlogging; drought-sensitive at tasseling."},
    "cotton":    {"method":"Furrow / Drip",     "interval_days":10, "water_mm":60, "tip":"Reduce irrigation at boll maturity."},
    "sugarcane": {"method":"Furrow / Drip",     "interval_days":7,  "water_mm":100,"tip":"Drip saves 40% water vs. flood irrigation."},
    "potato":    {"method":"Sprinkler / Drip",  "interval_days":5,  "water_mm":40, "tip":"Keep soil moist but not waterlogged."},
    "tomato":    {"method":"Drip",              "interval_days":2,  "water_mm":30, "tip":"Drip at base; avoid wetting foliage."},
    "onion":     {"method":"Sprinkler / Drip",  "interval_days":5,  "water_mm":35, "tip":"Stop irrigation 2 weeks before harvest."},
    "soybean":   {"method":"Sprinkler",         "interval_days":7,  "water_mm":40, "tip":"Critical at flowering and pod fill stages."},
    "groundnut": {"method":"Furrow / Sprinkler","interval_days":8,  "water_mm":35, "tip":"Light irrigation at pegging; avoid at harvest."},
    "banana":    {"method":"Drip",              "interval_days":2,  "water_mm":60, "tip":"High water demand; mulch to retain moisture."},
    "mango":     {"method":"Basin / Drip",      "interval_days":14, "water_mm":50, "tip":"Withhold water before flowering to induce blooming."},
    "default":   {"method":"Sprinkler",         "interval_days":7,  "water_mm":40, "tip":"Irrigate based on soil moisture; avoid water stress."},
}

# Market price database (price in ₹ per quintal)
# Based on approximate MSP and mandi prices across Indian states and seasons
MARKET_PRICE_DB = {
    "rice":      {"Kharif":{"Andhra Pradesh":2183,"Telangana":2183,"Tamil Nadu":2183,"Punjab":2183,"West Bengal":2100,"Karnataka":2100,"Odisha":2100,"default":2183},
                  "Rabi":  {"Andhra Pradesh":2300,"Telangana":2300,"default":2250},
                  "trend": "stable", "unit": "quintal", "demand": "High"},

    "wheat":     {"Rabi":  {"Punjab":2275,"Haryana":2275,"Uttar Pradesh":2275,"Madhya Pradesh":2275,"Rajasthan":2275,"default":2275},
                  "Kharif":{"default":2200},
                  "trend": "rising", "unit": "quintal", "demand": "Very High"},

    "maize":     {"Kharif":{"Andhra Pradesh":2090,"Telangana":2090,"Karnataka":2090,"Bihar":2000,"Uttar Pradesh":2000,"default":2090},
                  "Rabi":  {"default":2100},
                  "trend": "stable", "unit": "quintal", "demand": "High"},

    "cotton":    {"Kharif":{"Gujarat":6620,"Maharashtra":6620,"Telangana":6620,"Andhra Pradesh":6620,"Punjab":6620,"Haryana":6620,"default":6620},
                  "trend": "rising", "unit": "quintal", "demand": "High"},

    "soybean":   {"Kharif":{"Madhya Pradesh":4600,"Maharashtra":4600,"Rajasthan":4600,"default":4600},
                  "trend": "stable", "unit": "quintal", "demand": "High"},

    "groundnut": {"Kharif":{"Gujarat":6377,"Andhra Pradesh":6377,"Tamil Nadu":6377,"Karnataka":6377,"default":6377},
                  "trend": "rising", "unit": "quintal", "demand": "High"},

    "sugarcane": {"Kharif":{"Uttar Pradesh":370,"Maharashtra":370,"Karnataka":370,"Tamil Nadu":370,"default":370},
                  "trend": "stable", "unit": "quintal", "demand": "Very High"},

    "tomato":    {"Kharif":{"Andhra Pradesh":1500,"Karnataka":1800,"Maharashtra":1600,"Tamil Nadu":1400,"default":1500},
                  "Rabi":  {"Andhra Pradesh":2500,"Karnataka":2800,"default":2200},
                  "trend": "volatile", "unit": "quintal", "demand": "Very High"},

    "onion":     {"Kharif":{"Maharashtra":1200,"Karnataka":1100,"Andhra Pradesh":1300,"default":1200},
                  "Rabi":  {"Maharashtra":2000,"Karnataka":1800,"default":1800},
                  "trend": "volatile", "unit": "quintal", "demand": "Very High"},

    "potato":    {"Rabi":  {"Uttar Pradesh":1200,"Punjab":1300,"West Bengal":1100,"default":1200},
                  "Kharif":{"default":1400},
                  "trend": "stable", "unit": "quintal", "demand": "High"},

    "banana":    {"Kharif":{"Andhra Pradesh":2000,"Tamil Nadu":1800,"Karnataka":1900,"Maharashtra":1700,"default":1800},
                  "trend": "stable", "unit": "quintal", "demand": "High"},

    "mango":     {"Kharif":{"Andhra Pradesh":3000,"Telangana":2800,"Tamil Nadu":2500,"Karnataka":2600,"default":2700},
                  "trend": "seasonal", "unit": "quintal", "demand": "High"},

    "turmeric":  {"Rabi":  {"Andhra Pradesh":9000,"Telangana":8500,"Tamil Nadu":8000,"Karnataka":8000,"default":8500},
                  "trend": "rising", "unit": "quintal", "demand": "High"},

    "chilli":    {"Kharif":{"Andhra Pradesh":12000,"Telangana":11000,"Karnataka":10000,"default":11000},
                  "Rabi":  {"default":13000},
                  "trend": "rising", "unit": "quintal", "demand": "Very High"},

    "sorghum":   {"Kharif":{"Karnataka":3180,"Maharashtra":3180,"Telangana":3180,"default":3180},
                  "trend": "stable", "unit": "quintal", "demand": "Moderate"},

    "bajra":     {"Kharif":{"Rajasthan":2500,"Gujarat":2500,"Haryana":2500,"default":2500},
                  "trend": "stable", "unit": "quintal", "demand": "Moderate"},
}

SELLING_TIPS = {
    "volatile": "Price is volatile — consider cold storage and sell in off-season for 30-40% higher returns.",
    "rising":   "Price trend is rising — you can hold stock for a few weeks for better returns.",
    "stable":   "Price is stable — sell after harvest when transport costs are low.",
    "seasonal": "Highly seasonal crop — sell immediately after harvest to avoid spoilage losses.",
}


# ─── Weather Helper ───────────────────────────────────────────────────────────

def get_weather_data(city: str) -> dict:
    try:
        geo = req.get(
            f"https://geocoding-api.open-meteo.com/v1/search?name={city}&count=1&language=en&format=json",
            timeout=10
        ).json()
        if "results" not in geo or not geo["results"]:
            return {"error": f"City '{city}' not found"}
        r   = geo["results"][0]
        lat, lon  = r["latitude"], r["longitude"]
        city_name = f"{r['name']}, {r.get('country','')}"

        w = req.get(
            f"https://api.open-meteo.com/v1/forecast"
            f"?latitude={lat}&longitude={lon}"
            f"&current=temperature_2m,relative_humidity_2m,precipitation,wind_speed_10m,weather_code"
            f"&daily=temperature_2m_max,temperature_2m_min,precipitation_sum"
            f"&timezone=auto&forecast_days=3",
            timeout=10
        ).json()

        cur   = w.get("current", {})
        daily = w.get("daily",   {})

        wmo = {0:"Clear sky",1:"Mainly clear",2:"Partly cloudy",3:"Overcast",
               45:"Foggy",51:"Light drizzle",61:"Slight rain",63:"Moderate rain",
               65:"Heavy rain",71:"Slight snow",80:"Showers",95:"Thunderstorm"}

        temp     = cur.get("temperature_2m", 0)
        humidity = cur.get("relative_humidity_2m", 0)
        rain     = cur.get("precipitation", 0)
        wind     = cur.get("wind_speed_10m", 0)
        cond     = wmo.get(cur.get("weather_code", 0), "Unknown")

        advice = []
        if temp > 35:   advice.append("Very hot — irrigate early morning or evening.")
        elif temp < 10: advice.append("Cold — protect seedlings from frost.")
        if humidity > 80: advice.append("High humidity — watch for fungal diseases.")
        if rain > 5:    advice.append("Rain expected — delay irrigation today.")
        elif rain == 0: advice.append("No rain — ensure adequate irrigation.")
        if wind > 30:   advice.append("Strong winds — avoid spraying today.")
        if not advice:  advice.append("Good farming conditions today.")

        return {
            "city": city_name, "temperature": temp, "humidity": humidity,
            "precipitation": rain, "wind_speed": wind, "condition": cond,
            "forecast_max":  daily.get("temperature_2m_max", [])[:3],
            "forecast_min":  daily.get("temperature_2m_min", [])[:3],
            "forecast_rain": daily.get("precipitation_sum",  [])[:3],
            "farming_advice": advice,
        }
    except Exception as e:
        return {"error": str(e)}


# ─── Gemini Chatbot ───────────────────────────────────────────────────────────

def ask_gemini(message: str, chat_history: list) -> str:
    if GEMINI_API_KEY == "AIzaSyA1A77j-qPvE4ZbQxMRCQJKrlHAEyeupZk":
        return (
            "Gemini API key not set. "
            "Please get a free key from https://aistudio.google.com/app/apikey "
            "and paste it in backend/main.py."
        )

    lang_code = detect_language_by_script(message)
    lang_names = {
        "te":"Telugu","hi":"Hindi","ta":"Tamil","kn":"Kannada",
        "ml":"Malayalam","bn":"Bengali","gu":"Gujarati","pa":"Punjabi",
        "ar":"Arabic","en":"English","zh-CN":"Chinese",
    }
    reply_lang = lang_names.get(lang_code, "English")

    system_prompt = f"""You are an expert AI Farming Assistant for Indian farmers.
Help farmers with: crop selection, fertilizer (NPK doses), irrigation, pest/disease,
weather decisions, soil health, government schemes (PM-KISAN, PMFBY, KCC),
market prices, and post-harvest storage.

CRITICAL LANGUAGE RULE:
The farmer is writing in {reply_lang}.
You MUST reply ONLY in {reply_lang}.
Do NOT switch to English unless the farmer writes in English.
Mixed language (Hinglish/Tenglish) — reply in the same mix.

RULES:
1. Practical, simple advice farmers can act on immediately.
2. Specific doses, timings, quantities whenever possible.
3. Off-topic questions — politely decline in {reply_lang}.
4. Friendly and warm tone — address farmer respectfully.
5. Keep reply under 150 words.
"""

    try:
        # Build conversation history in new google.genai format
        contents = []

        # Add past turns
        for turn in chat_history[-6:]:
            role = turn.get("role", "user")
            text = turn.get("content", turn.get("text", ""))
            if role not in ("user", "model"):
                role = "user"
            contents.append(
                types.Content(role=role, parts=[types.Part(text=text)])
            )

        # Add current farmer message
        # On first message, prepend system prompt into user message
        if not contents:
            farmer_msg = f"{system_prompt}\n\nFarmer: {message}"
        else:
            farmer_msg = message

        contents.append(
            types.Content(role="user", parts=[types.Part(text=farmer_msg)])
        )

        response = gemini_client.models.generate_content(
            model="gemini-2.0-flash",
            contents=contents,
            config=types.GenerateContentConfig(
                system_instruction=system_prompt,
                max_output_tokens=300,
                temperature=0.7,
            )
        )
        return response.text

    except Exception as e:
        return f"Sorry, could not process your question right now. Error: {str(e)}"


# ─── Auth Endpoints ───────────────────────────────────────────────────────────

@app.post("/signup")
def signup(data: AuthData):
    username = data.username.strip()
    password = hash_password(data.password)
    cursor.execute("SELECT * FROM users WHERE username=?", (username,))
    if cursor.fetchone():
        return {"error": "User already exists"}
    cursor.execute("INSERT INTO users VALUES (?,?)", (username, password))
    conn.commit()
    return {"message": "Account created successfully"}


@app.post("/login")
def login(data: AuthData):
    username = data.username.strip()
    password = hash_password(data.password)
    cursor.execute("SELECT * FROM users WHERE username=?", (username,))
    user = cursor.fetchone()
    if not user:
        return {"error": "User not found"}
    if password != user[1]:
        return {"error": "Incorrect password"}
    return {"message": "Login successful", "username": username}


# ─── Crop Recommendation ──────────────────────────────────────────────────────

@app.post("/crop_recommend")
def crop_recommend(data: CropData):
    crop = data.crop_name.lower().strip()
    if dataset is None:
        return {"error": "Dataset not loaded. Check dataset/crop_recommendation.csv"}

    df = dataset[dataset["label"].str.lower() == crop]
    if df.empty:
        df = dataset[dataset["label"].str.lower().str.contains(crop)]
    if df.empty:
        available = sorted(dataset["label"].str.lower().unique().tolist())
        return {"error": f"Crop '{crop}' not found.", "available_crops": available}

    numeric = df.select_dtypes(include="number").columns.tolist()
    stats   = {col: round(df[col].mean(), 2) for col in numeric}

    n        = stats.get("n",        stats.get("nitrogen",    0))
    p        = stats.get("p",        stats.get("phosphorus",  0))
    k        = stats.get("k",        stats.get("potassium",   0))
    temp     = stats.get("temperature", None)
    humidity = stats.get("humidity",    None)
    ph       = stats.get("ph",          None)
    rainfall = stats.get("rainfall",    None)

    if rainfall and rainfall > 150:
        irrigation = "Heavy rainfall area — minimal irrigation; ensure good drainage."
    elif rainfall and rainfall > 80:
        irrigation = "Moderate rainfall — supplement with furrow or sprinkler during dry spells."
    else:
        irrigation = "Low rainfall — drip irrigation strongly recommended."

    result = {
        "crop": crop.title(),
        "nitrogen_kg_ha":   n,
        "phosphorus_kg_ha": p,
        "potassium_kg_ha":  k,
        "irrigation_advice": irrigation,
    }
    if temp:     result["optimal_temp_c"]      = temp
    if humidity: result["optimal_humidity_pct"] = humidity
    if ph:       result["optimal_ph"]           = ph
    if rainfall: result["avg_rainfall_mm"]      = rainfall
    return result


# ─── Weather ──────────────────────────────────────────────────────────────────

@app.post("/weather")
def weather(data: WeatherData):
    if not data.city.strip():
        return {"error": "Please enter a city name"}
    return get_weather_data(data.city.strip())


# ─── Fertilizer Advice ────────────────────────────────────────────────────────

@app.post("/fertilizer_advice")
def fertilizer_advice(data: FertilizerData):
    crop = data.crop_name.lower().strip()
    info = FERTILIZER_DB.get(crop, FERTILIZER_DB["default"])

    stage_mult = {"seedling":0.5,"vegetative":1.0,"flowering":0.8,"fruiting":0.7,"maturity":0.4}
    mult = stage_mult.get(data.growth_stage.lower(), 1.0)

    soil_note = ""
    if data.soil_type.lower() in ["sandy", "sandy loam"]:
        mult *= 1.1
        soil_note = "Sandy soil: apply in smaller, more frequent doses to prevent leaching."
    elif data.soil_type.lower() in ["clay", "heavy clay"]:
        mult *= 0.9
        soil_note = "Clay soil: good nutrient retention; avoid over-application."
    else:
        soil_note = "Loamy soil: ideal conditions; standard doses apply."

    return {
        "crop":              crop.title(),
        "growth_stage":      data.growth_stage,
        "soil_type":         data.soil_type,
        "nitrogen_kg_ha":    round(info["N"] * mult, 1),
        "phosphorus_kg_ha":  round(info["P"] * mult, 1),
        "potassium_kg_ha":   round(info["K"] * mult, 1),
        "application_note":  info["note"],
        "soil_note":         soil_note,
        "tip": "Always conduct a soil test before applying fertilizers for best results.",
    }


# ─── Irrigation Advice ────────────────────────────────────────────────────────

@app.post("/irrigation_advice")
def irrigation_advice(data: IrrigationData):
    crop = data.crop_name.lower().strip()
    info = IRRIGATION_DB.get(crop, IRRIGATION_DB["default"])
    interval_adj = info["interval_days"]
    weather_note = ""

    if data.city:
        w = get_weather_data(data.city)
        if "error" not in w:
            rain = w.get("precipitation", 0)
            temp = w.get("temperature", 25)
            hum  = w.get("humidity", 50)
            if rain > 5:
                weather_note = f"Rain today ({rain}mm) — skip irrigation."
                interval_adj = info["interval_days"] + 2
            elif temp > 35:
                weather_note = f"Hot weather ({temp}°C) — irrigate more frequently."
                interval_adj = max(1, info["interval_days"] - 2)
            elif hum > 80:
                weather_note = f"High humidity ({hum}%) — reduce irrigation slightly."
                interval_adj = info["interval_days"] + 1
            else:
                weather_note = f"Normal conditions ({temp}°C, {hum}% humidity)."

    return {
        "crop":                    crop.title(),
        "irrigation_method":       info["method"],
        "irrigation_interval_days": interval_adj,
        "water_per_irrigation_mm": info["water_mm"],
        "tip":                     info["tip"],
        "weather_note": weather_note or "Enter city for weather-adjusted advice.",
    }


# ─── Crop Market Price Calculator ─────────────────────────────────────────────

@app.post("/market_price")
def market_price(data: MarketPriceData):
    crop   = data.crop_name.lower().strip()
    state  = data.state.strip()
    season = data.season.strip()

    if crop not in MARKET_PRICE_DB:
        available = sorted(MARKET_PRICE_DB.keys())
        return {
            "error": f"Price data not available for '{crop}'.",
            "available_crops": available,
        }

    crop_data = MARKET_PRICE_DB[crop]

    # Get season price table
    season_data = crop_data.get(season, crop_data.get(
        "Kharif", crop_data.get("Rabi", {})))

    # Get state price or default
    price = season_data.get(state, season_data.get("default", 0))

    if not price:
        # Try other season
        for s in ["Kharif", "Rabi", "Zaid"]:
            sd = crop_data.get(s, {})
            price = sd.get(state, sd.get("default", 0))
            if price:
                season = s
                break

    trend   = crop_data.get("trend", "stable")
    demand  = crop_data.get("demand", "Moderate")
    unit    = crop_data.get("unit", "quintal")
    tip     = SELLING_TIPS.get(trend, SELLING_TIPS["stable"])

    # Price range: ±8%
    low  = round(price * 0.92)
    high = round(price * 1.08)

    # Revenue estimate for 1 acre
    avg_yield_per_acre = {
        "rice":8,"wheat":15,"maize":20,"cotton":6,"sugarcane":300,
        "potato":80,"tomato":100,"onion":60,"soybean":8,"groundnut":10,
        "banana":120,"mango":30,"turmeric":25,"chilli":10,
        "sorghum":8,"bajra":6,
    }
    yield_acre = avg_yield_per_acre.get(crop, 10)
    revenue_estimate = round((price / 100) * yield_acre)   # price is per quintal; yield in quintal

    return {
        "crop":              crop.title(),
        "state":             state,
        "season":            season,
        "price_per_quintal": price,
        "price_range_low":   low,
        "price_range_high":  high,
        "price_trend":       trend,
        "market_demand":     demand,
        "selling_tip":       tip,
        "avg_yield_per_acre_quintal": yield_acre,
        "estimated_revenue_per_acre_rs": revenue_estimate,
        "note": "Prices are indicative based on MSP/mandi rates. Actual prices may vary by district and market.",
    }


@app.get("/market_crops")
def market_crops():
    return {"crops": sorted(MARKET_PRICE_DB.keys())}


# ─── Voice Chat ───────────────────────────────────────────────────────────────

@app.post("/voice_chat")
def voice_chat(data: ChatData):
    message = data.message.strip()
    msg_lower = message.lower()

    if any(w in msg_lower for w in ["price","market","sell","rate","mandi","cost","rupee","worth"]):
        reply = ("Enter your crop name, state and season to get current market price, "
                 "price range, demand level and estimated revenue per acre.")
    elif any(w in msg_lower for w in ["fertilizer","nutrient","npk","urea","manure","dap"]):
        reply = ("Enter your crop name to get fertilizer advice including nitrogen, "
                 "phosphorus and potassium recommendations for your growth stage and soil type.")
    elif any(w in msg_lower for w in ["crop","grow","plant","seed","sow","cultivat"]):
        reply = ("Enter your crop name to get NPK values, optimal temperature, humidity "
                 "and irrigation advice from our crop recommendation database.")
    elif any(w in msg_lower for w in ["weather","rain","temperature","climate","forecast"]):
        reply = ("Enter your city name to check live weather conditions and get "
                 "farming advice based on temperature, humidity and rainfall.")
    elif any(w in msg_lower for w in ["water","irrigat","drip","sprinkler"]):
        reply = ("Enter your crop name and city for irrigation advice including method, "
                 "schedule and water quantity adjusted for today's weather.")
    elif any(w in msg_lower for w in ["hello","hi","namaste","vanakkam","hai","help"]):
        reply = ("Hello! I am your AI Farming Assistant. I can help you with crop recommendations, "
                 "fertilizer advice, irrigation planning, market prices and weather updates.")
    else:
        reply = ("I am your AI Farming Assistant. Ask me about: "
                 "1) Crop recommendations, "
                 "2) Fertilizer advice, "
                 "3) Irrigation planning, "
                 "4) Market prices, "
                 "5) Weather updates.")

    translated, audio_b64 = voice_reply_base64(reply, message)
    return {"text": translated, "audio_base64": audio_b64, "original_reply": reply}


# ─── AI Chatbot ───────────────────────────────────────────────────────────────

@app.post("/chat")
def chat(data: ChatData):
    if not data.message.strip():
        return {"error": "Please enter a message."}
    user_msg = data.message.strip()
    reply    = ask_gemini(user_msg, data.history)
    _, audio_b64 = voice_reply_base64(reply, user_msg)
    return {"reply": reply, "audio_base64": audio_b64, "user_message": user_msg}


# ─── Misc ─────────────────────────────────────────────────────────────────────

@app.get("/")
def root():
    return {"message": "AI Farming Assistant API is running", "version": "3.0"}

@app.get("/available_crops")
def available_crops():
    if dataset is None:
        return {"crops": list(FERTILIZER_DB.keys())}
    crops = sorted(dataset["label"].str.lower().unique().tolist())
    return {"crops": crops, "total": len(crops)}