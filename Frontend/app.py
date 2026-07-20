import streamlit as st
import requests
import speech_recognition as sr
import base64
import io

# ─── Page Config ──────────────────────────────────────────────────────────────

st.set_page_config(
    page_title="🌾 AI Farming Assistant",
    page_icon="🌾",
    layout="wide",
    initial_sidebar_state="expanded"
)

API = "http://127.0.0.1:8000"

# ─── Custom CSS ───────────────────────────────────────────────────────────────

st.markdown("""
<style>
    .main-header {
        background: linear-gradient(135deg, #1a5c0f 0%, #2d8a1f 50%, #4caf50 100%);
        padding: 22px;
        border-radius: 14px;
        text-align: center;
        color: white;
        margin-bottom: 20px;
    }
    .card {
        background: #f8fff8;
        border: 1px solid #c8e6c9;
        border-radius: 10px;
        padding: 16px;
        margin: 8px 0;
    }
    .weather-card {
        background: linear-gradient(135deg, #e3f2fd, #bbdefb);
        border-radius: 12px;
        padding: 20px;
        margin: 10px 0;
    }
    .price-card {
        background: linear-gradient(135deg, #fff8e1, #ffecb3);
        border-radius: 12px;
        padding: 20px;
        margin: 10px 0;
        border-left: 5px solid #f9a825;
    }
    .stButton > button {
        background-color: #2d8a1f;
        color: white;
        border-radius: 8px;
        border: none;
        font-weight: 600;
    }
    .stButton > button:hover { background-color: #1a5c0f; }
</style>
""", unsafe_allow_html=True)

# ─── Session State ────────────────────────────────────────────────────────────

if "logged_in"    not in st.session_state: st.session_state.logged_in    = False
if "username"     not in st.session_state: st.session_state.username     = ""
if "chat_history" not in st.session_state: st.session_state.chat_history = []

# ─── Helpers ──────────────────────────────────────────────────────────────────

def api_post(endpoint: str, data=None, files=None):
    try:
        if files:
            r = requests.post(f"{API}/{endpoint}", files=files, timeout=30)
        else:
            r = requests.post(f"{API}/{endpoint}", json=data, timeout=30)
        return r.json()
    except requests.exceptions.ConnectionError:
        return {"error": "Cannot connect to backend. Make sure main.py is running on port 8000."}
    except Exception as e:
        return {"error": f"Request failed: {str(e)}"}


def play_audio_b64(b64_str: str):
    if not b64_str:
        return
    try:
        st.audio(base64.b64decode(b64_str), format="audio/mp3")
    except Exception:
        st.warning("Audio playback unavailable.")


def show_weather_card(w: dict):
    if "error" in w:
        st.error(w["error"])
        return
    st.markdown(f"""
    <div class='weather-card'>
        <h3>🌍 {w.get('city','Unknown')}</h3>
        <p>🌡️ <b>Temperature:</b> {w.get('temperature','--')}°C &nbsp;|&nbsp;
           💧 <b>Humidity:</b> {w.get('humidity','--')}% &nbsp;|&nbsp;
           🌬️ <b>Wind:</b> {w.get('wind_speed','--')} km/h</p>
        <p>🌤️ <b>Condition:</b> {w.get('condition','--')} &nbsp;|&nbsp;
           🌧️ <b>Precipitation:</b> {w.get('precipitation',0)} mm</p>
    </div>""", unsafe_allow_html=True)

    if w.get("farming_advice"):
        st.subheader("🚜 Farming Advice")
        for tip in w["farming_advice"]:
            st.info(tip)

    max_t  = w.get("forecast_max",  [])
    min_t  = w.get("forecast_min",  [])
    rain_f = w.get("forecast_rain", [])
    if max_t:
        st.subheader("📅 3-Day Forecast")
        cols = st.columns(3)
        for i, col in enumerate(cols):
            if i < len(max_t):
                col.metric(
                    ["Today","Tomorrow","Day 3"][i],
                    f"{max_t[i]}°C / {min_t[i] if i < len(min_t) else '--'}°C",
                    f"🌧️ {rain_f[i] if i < len(rain_f) else 0} mm"
                )

# ─── Header ───────────────────────────────────────────────────────────────────

st.markdown("""
<div class='main-header'>
    <h1>🌾 AI Farming Assistant</h1>
    <p>Smart agriculture guidance for better crop yields</p>
</div>""", unsafe_allow_html=True)

# ─── Sidebar ──────────────────────────────────────────────────────────────────

with st.sidebar:
    st.image("https://cdn-icons-png.flaticon.com/512/2909/2909769.png", width=80)
    st.title("Navigation")

    if st.session_state.logged_in:
        st.success(f"👨‍🌾 Welcome, {st.session_state.username}!")
        if st.button("🚪 Logout", use_container_width=True):
            st.session_state.logged_in    = False
            st.session_state.username     = ""
            st.session_state.chat_history = []
            st.rerun()

        menu = st.radio("Go to:", [
            "🏠 Dashboard",
            "🌱 Crop Recommendation",
            "🌿 Fertilizer Advice",
            "💧 Irrigation Advice",
            "🌤️ Weather",
            "💰 Market Price",
            "🤖 AI Chatbot (Gemini)",
            
        ])
    else:
        menu = st.radio("Go to:", ["🔑 Login", "📝 Signup"])

    st.markdown("---")
    st.caption("v3.0 | AI Farming Assistant")

# ─── Pages ────────────────────────────────────────────────────────────────────

# ── Signup ────────────────────────────────────────────────────────────────────
if menu == "📝 Signup":
    st.subheader("📝 Create Account")
    col1, _ = st.columns([1, 1])
    with col1:
        with st.form("signup_form"):
            uname     = st.text_input("👤 Username")
            pwd       = st.text_input("🔒 Password",         type="password")
            pwd2      = st.text_input("🔒 Confirm Password", type="password")
            submitted = st.form_submit_button("Create Account", use_container_width=True)
        if submitted:
            if not uname or not pwd:
                st.error("Please fill all fields.")
            elif pwd != pwd2:
                st.error("Passwords do not match.")
            else:
                res = api_post("signup", {"username": uname, "password": pwd})
                if "error" in res: st.error(res["error"])
                else: st.success(res["message"] + " — Please login.")

# ── Login ─────────────────────────────────────────────────────────────────────
elif menu == "🔑 Login":
    st.subheader("🔑 Login to Your Account")
    col1, _ = st.columns([1, 1])
    with col1:
        with st.form("login_form"):
            uname     = st.text_input("👤 Username")
            pwd       = st.text_input("🔒 Password", type="password")
            submitted = st.form_submit_button("Login", use_container_width=True)
        if submitted:
            if not uname or not pwd:
                st.error("Please fill all fields.")
            else:
                res = api_post("login", {"username": uname, "password": pwd})
                if "error" in res:
                    st.error(res["error"])
                else:
                    st.session_state.logged_in = True
                    st.session_state.username  = uname
                    st.success(f"Welcome, {uname}!")
                    st.rerun()

# ── Dashboard ─────────────────────────────────────────────────────────────────
elif menu == "🏠 Dashboard" and st.session_state.logged_in:
    st.subheader(f"👨‍🌾 Welcome back, {st.session_state.username}!")
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("🌱 Crops Supported", "22+")
    c2.metric("🌿 Fertilizer DB",   "12 Crops")
    c3.metric("💰 Market Price DB", "16 Crops")
    c4.metric("🌍 Weather",         "Live Data")
    st.markdown("---")
    st.markdown("### 🚀 Features")
    cols = st.columns(3)
    features = [
        ("🌱 Crop Recommendation", "Get NPK values, optimal conditions and irrigation advice."),
        ("🌿 Fertilizer Advice",   "Dose recommendations adjusted for soil type and growth stage."),
        ("💧 Irrigation Advice",   "Irrigation method and schedule with live weather adjustment."),
        ("🌤️ Weather",             "Live 3-day forecast with crop-specific farming tips."),
        ("💰 Market Price",        "Current mandi prices, trends and revenue estimates."),
        ("🤖 AI Chatbot",          "Ask anything in any language — Gemini replies in the same language."),
    ]
    for i, (title, desc) in enumerate(features):
        cols[i % 3].markdown(f"""
        <div class='card'><h4>{title}</h4><p>{desc}</p></div>
        """, unsafe_allow_html=True)

# ── Crop Recommendation ───────────────────────────────────────────────────────
elif menu == "🌱 Crop Recommendation" and st.session_state.logged_in:
    st.subheader("🌱 Crop Recommendation & Analysis")

    try:
        crops_res      = requests.get(f"{API}/available_crops", timeout=5).json()
        available_crops = crops_res.get("crops", [])
    except Exception:
        available_crops = []

    col1, _ = st.columns([1, 1])
    with col1:
        if available_crops:
            crop_input = st.selectbox("🌾 Select Crop", ["Type your own..."] + available_crops)
            if crop_input == "Type your own...":
                crop_input = st.text_input("Enter crop name")
        else:
            crop_input = st.text_input("🌾 Enter crop name", placeholder="e.g. rice, wheat, maize")
        get_btn = st.button("🔍 Get Recommendation", use_container_width=True)

    if get_btn:
        if not crop_input or crop_input.strip() == "" or crop_input == "Type your own...":
            st.warning("Please enter a crop name.")
        else:
            with st.spinner("Fetching recommendation..."):
                res = api_post("crop_recommend", {"crop_name": crop_input})
            if "error" in res:
                st.error(res["error"])
                if "available_crops" in res:
                    st.info("Available: " + ", ".join(res["available_crops"][:20]))
            else:
                st.success(f"✅ Recommendation for **{res['crop']}**")
                c1, c2, c3 = st.columns(3)
                c1.metric("🧪 Nitrogen (N)",   f"{res['nitrogen_kg_ha']} kg/ha")
                c2.metric("🧪 Phosphorus (P)", f"{res['phosphorus_kg_ha']} kg/ha")
                c3.metric("🧪 Potassium (K)",  f"{res['potassium_kg_ha']} kg/ha")
                if res.get("optimal_temp_c"):
                    c4, c5, c6 = st.columns(3)
                    c4.metric("🌡️ Optimal Temp", f"{res['optimal_temp_c']}°C")
                    if res.get("optimal_humidity_pct"):
                        c5.metric("💧 Humidity",  f"{res['optimal_humidity_pct']}%")
                    if res.get("optimal_ph"):
                        c6.metric("🧪 Soil pH",   res['optimal_ph'])
                st.info(f"💧 **Irrigation:** {res['irrigation_advice']}")

# ── Fertilizer Advice ─────────────────────────────────────────────────────────
elif menu == "🌿 Fertilizer Advice" and st.session_state.logged_in:
    st.subheader("🌿 Fertilizer Recommendation")
    st.caption("Precise NPK doses based on crop, soil type and growth stage.")

    with st.form("fertilizer_form"):
        col1, col2, col3 = st.columns(3)
        with col1: crop  = st.text_input("🌾 Crop Name", placeholder="e.g. rice, wheat, tomato")
        with col2: soil  = st.selectbox("🪨 Soil Type",    ["loamy","sandy","sandy loam","clay","heavy clay","silt"])
        with col3: stage = st.selectbox("🌱 Growth Stage", ["seedling","vegetative","flowering","fruiting","maturity"])
        submitted = st.form_submit_button("🔍 Get Fertilizer Advice", use_container_width=True)

    if submitted:
        if not crop.strip():
            st.warning("Please enter a crop name.")
        else:
            with st.spinner("Calculating doses..."):
                res = api_post("fertilizer_advice", {"crop_name":crop,"soil_type":soil,"growth_stage":stage})
            if "error" in res:
                st.error(res["error"])
            else:
                st.success(f"✅ Fertilizer advice for **{res['crop']}** — {stage} stage on {soil} soil")
                c1, c2, c3 = st.columns(3)
                c1.metric("🧪 Nitrogen (N)",   f"{res['nitrogen_kg_ha']} kg/ha",   help="Urea or ammonium nitrate")
                c2.metric("🧪 Phosphorus (P)", f"{res['phosphorus_kg_ha']} kg/ha", help="DAP or SSP")
                c3.metric("🧪 Potassium (K)",  f"{res['potassium_kg_ha']} kg/ha",  help="MOP or SOP")
                st.info(f"📋 **Application Note:** {res['application_note']}")
                if res.get("soil_note"): st.warning(f"🪨 **Soil Note:** {res['soil_note']}")
                st.success(f"💡 **Tip:** {res['tip']}")

# ── Irrigation Advice ─────────────────────────────────────────────────────────
elif menu == "💧 Irrigation Advice" and st.session_state.logged_in:
    st.subheader("💧 Irrigation Planning")
    st.caption("Method, schedule and water quantity — adjusted for live weather.")

    with st.form("irrigation_form"):
        col1, col2, col3 = st.columns(3)
        with col1: crop = st.text_input("🌾 Crop Name", placeholder="e.g. rice, wheat, tomato")
        with col2: city = st.text_input("🌍 City (optional)", placeholder="e.g. Hyderabad")
        with col3: soil = st.selectbox("🪨 Soil Type", ["loamy","sandy","clay","silt"])
        submitted = st.form_submit_button("💧 Get Irrigation Advice", use_container_width=True)

    if submitted:
        if not crop.strip():
            st.warning("Please enter a crop name.")
        else:
            with st.spinner("Fetching irrigation advice..."):
                res = api_post("irrigation_advice", {"crop_name":crop,"city":city,"soil_type":soil})
            if "error" in res:
                st.error(res["error"])
            else:
                st.success(f"✅ Irrigation plan for **{res['crop']}**")
                c1, c2, c3 = st.columns(3)
                c1.metric("💦 Method",      res["irrigation_method"])
                c2.metric("📅 Interval",    f"Every {res['irrigation_interval_days']} days")
                c3.metric("💧 Water/Session", f"{res['water_per_irrigation_mm']} mm")
                st.info(f"💡 **Tip:** {res['tip']}")
                if res.get("weather_note"):
                    st.warning(f"🌤️ **Weather Adjustment:** {res['weather_note']}")

# ── Weather ───────────────────────────────────────────────────────────────────
elif menu == "🌤️ Weather" and st.session_state.logged_in:
    st.subheader("🌤️ Weather & Farming Forecast")
    st.caption("Live weather powered by Open-Meteo — free, no API key required.")

    col1, col2 = st.columns([2, 1])
    with col1: city_input = st.text_input("🌍 Enter city name", placeholder="e.g. Hyderabad, Chennai, Delhi")
    with col2:
        st.markdown("<br>", unsafe_allow_html=True)
        fetch_btn = st.button("🔍 Get Weather", use_container_width=True)

    if fetch_btn:
        if not city_input.strip():
            st.warning("Please enter a city name.")
        else:
            with st.spinner(f"Fetching weather for {city_input}..."):
                res = api_post("weather", {"city": city_input})
            show_weather_card(res)

# ── Market Price Calculator ───────────────────────────────────────────────────
elif menu == "💰 Market Price" and st.session_state.logged_in:
    st.subheader("💰 Crop Market Price Calculator")
    st.caption("Get current mandi prices, price trends and estimated revenue per acre.")

    # Fetch available crops for market price
    try:
        mc_res       = requests.get(f"{API}/market_crops", timeout=5).json()
        market_crops = mc_res.get("crops", [])
    except Exception:
        market_crops = []

    STATES = [
        "Andhra Pradesh","Telangana","Tamil Nadu","Karnataka","Kerala",
        "Maharashtra","Gujarat","Rajasthan","Uttar Pradesh","Punjab",
        "Haryana","Madhya Pradesh","Bihar","West Bengal","Odisha",
        "Assam","Jharkhand","Chhattisgarh","Uttarakhand","Himachal Pradesh",
    ]
    SEASONS = ["Kharif","Rabi","Zaid"]

    with st.form("market_form"):
        col1, col2, col3 = st.columns(3)
        with col1:
            if market_crops:
                crop_sel = st.selectbox("🌾 Select Crop", market_crops)
            else:
                crop_sel = st.text_input("🌾 Crop Name", placeholder="e.g. rice, wheat, tomato")
        with col2:
            state_sel  = st.selectbox("📍 Select State", STATES)
        with col3:
            season_sel = st.selectbox("🗓️ Season", SEASONS)
        submitted = st.form_submit_button("💰 Get Market Price", use_container_width=True)

    if submitted:
        if not crop_sel:
            st.warning("Please select or enter a crop name.")
        else:
            with st.spinner("Fetching market price..."):
                res = api_post("market_price", {
                    "crop_name": crop_sel,
                    "state":     state_sel,
                    "season":    season_sel,
                })
            if "error" in res:
                st.error(res["error"])
                if "available_crops" in res:
                    st.info("Available crops: " + ", ".join(res["available_crops"]))
            else:
                st.success(f"✅ Market price for **{res['crop']}** in {res['state']} — {res['season']} season")

                # Main price metrics
                c1, c2, c3, c4 = st.columns(4)
                c1.metric("💰 Price / Quintal", f"₹ {res['price_per_quintal']:,}")
                c2.metric("📉 Price Range",     f"₹ {res['price_range_low']:,} – ₹ {res['price_range_high']:,}")
                c3.metric("📈 Market Demand",   res["market_demand"])
                c4.metric("📊 Price Trend",     res["price_trend"].title())

                st.markdown("---")

                # Revenue estimate
                c5, c6 = st.columns(2)
                c5.metric(
                    "🌾 Avg Yield / Acre",
                    f"{res['avg_yield_per_acre_quintal']} quintals",
                    help="Average farm yield per acre for this crop"
                )
                c6.metric(
                    "💵 Est. Revenue / Acre",
                    f"₹ {res['estimated_revenue_per_acre_rs']:,}",
                    help="Estimated gross revenue per acre at current price"
                )

                # Price card with tip
                trend_icon = {
                    "rising":"📈","stable":"➡️","volatile":"⚡","seasonal":"🌀"
                }.get(res["price_trend"], "➡️")

                st.markdown(f"""
                <div class='price-card'>
                    <h4>{trend_icon} Selling Advice</h4>
                    <p>{res['selling_tip']}</p>
                    <small>⚠️ {res['note']}</small>
                </div>""", unsafe_allow_html=True)

# ── AI Chatbot (Gemini) ───────────────────────────────────────────────────────
elif menu == "🤖 AI Chatbot (Gemini)" and st.session_state.logged_in:
    st.subheader("🤖 AI Chatbot (Gemini)")
    st.caption("Powered by Google Gemini 1.5 Flash — ask anything in any language.")

    
    st.markdown(
        "💡 Ask in **Telugu, Hindi, Tamil, Kannada, Malayalam, English** "
        "or any language — Gemini replies in the same language automatically."
    )

    # Chat history display
    if st.session_state.chat_history:
        for chat in st.session_state.chat_history:
            if chat["role"] == "user":
                
                st.markdown(
                    f"""<div style='background:#e8f5e9;border-radius:10px;
                    padding:10px 14px;margin:6px 0;border-left:4px solid #4caf50'>
                    👤 <b>You:</b> {chat['text']}</div>""",
                    unsafe_allow_html=True
                )
            else:
                st.markdown(
                    f"""<div style='background:#f3f4f6;border-radius:10px;
                    padding:10px 14px;margin:6px 0;border-left:4px solid #1a73e8'>
                    🤖 <b>Gemini:</b> {chat['text']}</div>""",
                    unsafe_allow_html=True
                )
        # Voice playback for last reply
        last_replies = [c for c in st.session_state.chat_history if c["role"] != "user"]
        if last_replies and last_replies[-1].get("audio"):
            st.markdown("🔊 **Last reply audio:**")
            play_audio_b64(last_replies[-1]["audio"])
    else:
        st.markdown("""
        <div style='text-align:center;padding:30px;color:gray'>
        👋 Hello! Ask me anything about farming.<br><br>
        e.g. "What fertilizer for tomato?"<br>
        or "వరి పంటకు నీళ్ళు ఎప్పుడు పెట్టాలి?"<br>
        or "मेरी मिट्टी का pH 5.5 है, कौन सी फसल उगाऊं?"<br>
        or "நெல் பயிருக்கு எவ்வளவு தண்ணீர் தேவை?"
        </div>""", unsafe_allow_html=True)

    st.markdown("---")

    # Voice input
    col_mic, _ = st.columns([1, 4])
    with col_mic:
        mic_btn = st.button("🎙️ Speak", use_container_width=True)

    if mic_btn:
        recognizer = sr.Recognizer()
        recognizer.energy_threshold    = 300
        recognizer.dynamic_energy_threshold = True
        try:
            with sr.Microphone() as source:
                st.info("🎙️ Listening... speak now")
                recognizer.adjust_for_ambient_noise(source, duration=1)
                audio_data = recognizer.listen(source, timeout=8, phrase_time_limit=10)

            recognized_text = None
            for lang_code in ["te-IN","hi-IN","ta-IN","kn-IN","ml-IN","en-IN"]:
                try:
                    recognized_text = recognizer.recognize_google(audio_data, language=lang_code)
                    st.success(f"✅ Heard: **{recognized_text}**")
                    break
                except sr.UnknownValueError:
                    continue

            if not recognized_text:
                recognized_text = recognizer.recognize_google(audio_data)

            if recognized_text:
                history_payload = [
                    {"role": m["role"], "content": m["text"]}
                    for m in st.session_state.chat_history
                ]
                st.session_state.chat_history.append({"role":"user","text":recognized_text})
                with st.spinner("🤖 Gemini is thinking..."):
                    res = api_post("chat", {"message": recognized_text, "history": history_payload})
                if "error" not in res:
                    st.session_state.chat_history.append({
                        "role":"assistant",
                        "text": res.get("reply",""),
                        "audio": res.get("audio_base64","")
                    })
                st.rerun()

        except sr.WaitTimeoutError: st.warning("No speech detected. Try again.")
        except OSError:             st.error("Microphone not available.")
        except Exception as e:      st.error(f"Error: {e}")

    # Text input
    with st.form("chat_form", clear_on_submit=True):
        col1, col2 = st.columns([5, 1])
        with col1:
            user_input = st.text_input(
                "Your question",
                placeholder="Type in any language... e.g. rice crop ke liye fertilizer batao",
                label_visibility="collapsed"
            )
        with col2:
            send_btn = st.form_submit_button("Send 📤", use_container_width=True)

    if send_btn and user_input.strip():
        history_payload = [
            {"role": m["role"], "content": m["text"]}
            for m in st.session_state.chat_history
        ]
        st.session_state.chat_history.append({"role":"user","text":user_input.strip()})
        with st.spinner("🤖 Gemini is thinking..."):
            res = api_post("chat", {"message": user_input.strip(), "history": history_payload})
        if "error" in res:
            st.error(res["error"])
            st.session_state.chat_history.pop()
        else:
            st.session_state.chat_history.append({
                "role":  "assistant",
                "text":  res.get("reply","Sorry, could not get a response."),
                "audio": res.get("audio_base64","")
            })
        st.rerun()

    # Suggested questions
    st.markdown("#### 💬 Try asking:")
    suggestions = [
        "Best crops for black soil in summer?",
        "వరి పంటకు ఎంత యూరియా వేయాలి?",
        "टमाटर में कीड़े लगने पर क्या करें?",
        "How to reduce water usage in farming?",
        "PM-KISAN scheme eligibility?",
    ]
    cols = st.columns(len(suggestions))
    for i, (col, suggestion) in enumerate(zip(cols, suggestions)):
        if col.button(suggestion, key=f"sug_{i}", use_container_width=True):
            history_payload = [
                {"role": m["role"], "content": m["text"]}
                for m in st.session_state.chat_history
            ]
            st.session_state.chat_history.append({"role":"user","text":suggestion})
            with st.spinner("🤖 Thinking..."):
                res = api_post("chat", {"message": suggestion, "history": history_payload})
            if "error" not in res:
                st.session_state.chat_history.append({
                    "role":"assistant",
                    "text":  res.get("reply",""),
                    "audio": res.get("audio_base64","")
                })
            st.rerun()

    if st.session_state.chat_history:
        st.markdown("---")
        if st.button("🗑️ Clear Chat"):
            st.session_state.chat_history = []
            st.rerun()



# ─── Not Logged In Guard ──────────────────────────────────────────────────────
elif not st.session_state.logged_in and menu not in ["🔑 Login", "📝 Signup"]:
    st.warning("⚠️ Please login first to access this feature.")
    st.info("👈 Use the sidebar to login or create an account.")