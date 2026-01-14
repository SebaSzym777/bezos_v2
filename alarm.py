import os
import requests
import sqlite3
import cv2
import numpy as np
import face_recognition
import base64
from flask import Flask, render_template, request, jsonify, url_for, session, redirect

# --- Konfiguracja ---
app = Flask(__name__)

# Sekret do sesji
app.secret_key = os.getenv("FLASK_SECRET_KEY", "admin123")
passphrase = os.getenv("ALARM_PASSPHRASE", "admin123")
ip_alarm = os.getenv("IP_ALARM", "http://10.35.130.120:5000")

# --- BAZA DANYCH ---
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_DIR = os.path.join(BASE_DIR, "db")
os.makedirs(DB_DIR, exist_ok=True)
DB_PATH = os.path.join(DB_DIR, "alarm_users.db")

# --- [NOWE] KONFIGURACJA ROZPOZNAWANIA TWARZY ---
FACES_DIR = os.path.join(BASE_DIR, "faces")
KNOWN_ENCODINGS = []
KNOWN_NAMES = []

def load_known_faces():
    """Wczytuje zdjêcia z folderu 'faces' do pamiêci RAM przy starcie aplikacji."""
    if not os.path.exists(FACES_DIR):
        os.makedirs(FACES_DIR)
        print(f"Utworzono folder {FACES_DIR}. Wrzuæ tam zdjêcia osób uprawnionych.")
        return

    print("--- £adowanie bazy twarzy... ---")
    for filename in os.listdir(FACES_DIR):
        if filename.lower().endswith(('.jpg', '.jpeg', '.png', '.webp')):
            path = os.path.join(FACES_DIR, filename)
            try:
                # U¿ywamy metody z OpenCV dla pewnoœci (omija problem formatów plików)
                img = cv2.imread(path)
                if img is None: continue
                
                rgb_img = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
                encodings = face_recognition.face_encodings(rgb_img)
                
                if encodings:
                    KNOWN_ENCODINGS.append(encodings[0])
                    # Nazwa pliku (bez rozszerzenia) to login u¿ytkownika
                    name = os.path.splitext(filename)[0]
                    KNOWN_NAMES.append(name)
                    print(f"Za³adowano twarz dla: {name}")
            except Exception as e:
                print(f"B³¹d przy pliku {filename}: {e}")
    print(f"--- Za³adowano {len(KNOWN_ENCODINGS)} twarzy. ---")

# Uruchamiamy ³adowanie twarzy
load_known_faces()

# --- BAZA DANYCH (bez zmian) ---

def get_db_conn():
    return sqlite3.connect(DB_PATH)

def init_db():
    conn = get_db_conn()
    cur = conn.cursor()
    cur.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            login TEXT UNIQUE NOT NULL,
            password TEXT NOT NULL,
            role TEXT NOT NULL DEFAULT 'user',
            active INTEGER NOT NULL DEFAULT 1
        );
    """)
    cur.execute("""
        INSERT OR IGNORE INTO users (login, password, role, active)
        VALUES ('admin', 'admin123', 'admin', 1);
    """)
    conn.commit()
    conn.close()

def get_all_users():
    conn = get_db_conn()
    cur = conn.cursor()
    cur.execute("SELECT id, login, password, role, active FROM users ORDER BY id")
    rows = cur.fetchall()
    conn.close()
    return [{"id": r[0], "login": r[1], "password": r[2], "role": r[3], "active": bool(r[4])} for r in rows]

def create_user(login, password, role="user", active=True):
    conn = get_db_conn()
    cur = conn.cursor()
    cur.execute("INSERT INTO users (login, password, role, active) VALUES (?, ?, ?, ?)", (login, password, role, 1 if active else 0))
    conn.commit()
    conn.close()

def delete_user(user_id):
    conn = get_db_conn()
    cur = conn.cursor()
    cur.execute("DELETE FROM users WHERE id = ?", (user_id,))
    conn.commit()
    conn.close()

init_db()

# --- ROUTES ---

@app.route("/")
def login():
    if session.get("logged_in"):
        return redirect(url_for("home"))
    return render_template("login.html")

# --- [NOWE] ROUTE LOGOWANIA TWARZ¥ ---
@app.route("/api/face_login", methods=["POST"])
def face_login():
    try:
        data = request.json
        image_data = data.get("image")
        
        if not image_data:
            return jsonify({"success": False, "message": "Brak obrazu"})

        # Dekodowanie obrazu z Base64 (format przesy³any przez JS)
        header, encoded = image_data.split(",", 1)
        binary_data = base64.b64decode(encoded)
        image_np = np.frombuffer(binary_data, dtype=np.uint8)
        img = cv2.imdecode(image_np, cv2.IMREAD_COLOR)

        # Konwersja na RGB
        rgb_img = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)

        # Szukanie twarzy na klatce z kamery
        face_locations = face_recognition.face_locations(rgb_img)
        face_encodings = face_recognition.face_encodings(rgb_img, face_locations)

        if not face_encodings:
            return jsonify({"success": False, "message": "Nie wykryto twarzy"})

        # Sprawdzamy pierwsz¹ wykryt¹ twarz
        # tolerance=0.5 jest bardziej rygorystyczne, 0.6 standardowe
        matches = face_recognition.compare_faces(KNOWN_ENCODINGS, face_encodings[0], tolerance=0.5)
        
        if True in matches:
            first_match_index = matches.index(True)
            matched_name = KNOWN_NAMES[first_match_index]
            
            # ZALOGUJ U¯YTKOWNIKA
            session["logged_in"] = True
            print(f"Zalogowano pomyœlnie: {matched_name}")
            return jsonify({"success": True, "redirect": url_for("home")})
        else:
            return jsonify({"success": False, "message": "Twarz nieznana"})

    except Exception as e:
        print(f"B³¹d face_login: {e}")
        return jsonify({"success": False, "message": str(e)}), 500


@app.route("/home", methods=["GET", "POST"])
def home():
    if request.method == "GET":
        if session.get("logged_in"):
            return render_template("panel.html", ip_alarm=ip_alarm, passphrase=passphrase)
        else:
            return redirect(url_for("login"))

    elif request.method == "POST":
        if request.form.get("password") == passphrase:
            session["logged_in"] = True
            return render_template("panel.html", ip_alarm=ip_alarm, passphrase=passphrase)
        else:
            return render_template("login.html", error="Nieprawid³owe has³o.")

# --- POZOSTA£E ROUTE (bez zmian) ---

@app.route("/devices")
def devices():
    try:
        response = requests.post(f"{ip_alarm}/get_devices_state", json={"passphrase": passphrase})
        data = response.json()
        if data.get("status") == "ok":
            return render_template("devices.html", devices=data.get("devices", {}))
        else:
            return render_template("devices.html", devices={})
    except Exception as e:
        return render_template("devices.html", devices={}, error=str(e))

@app.route("/devices_data")
def devices_data():
    try:
        response = requests.post(f"{ip_alarm}/get_devices_state", json={"passphrase": passphrase})
        data = response.json()
        if data.get("status") == "ok":
            return jsonify(data.get("devices", {}))
        else:
            return jsonify({})
    except Exception as e:
        return jsonify(error=str(e)), 500

@app.route("/get_motion_status", methods=["POST"])
def get_motion_status():
    try:
        response = requests.post(f"{ip_alarm}/get_alarm_status", json={"passphrase": passphrase})
        data = response.json()
        return jsonify(motion_detected=data.get("alarm_status", False))
    except Exception as e:
        return jsonify(motion_detected=False, error=str(e))

@app.route("/start_pairing", methods=["POST"])
def start_pairing():
    try:
        response = requests.post(f"{ip_alarm}/start_pairing", json={"passphrase": passphrase})
        return jsonify(response.json())
    except Exception as e:
        return jsonify(message=f"B³¹d: {e}"), 500

@app.route("/set_device_params", methods=["POST"])
def set_device_params():
    try:
        data = request.json or {}
        data["passphrase"] = passphrase
        response = requests.post(f"{ip_alarm}/set_device_params", json=data)
        return jsonify(response.json())
    except Exception as e:
        return jsonify(message=f"B³¹d: {e}"), 500

def logged_in():
    if not session.get("logged_in"): return False
    return True

@app.route("/users", methods=["GET"])
def users_list():
    if not logged_in(): return redirect(url_for("login"))
    return render_template("users_list.html", users=get_all_users())

@app.route("/users/new", methods=["GET", "POST"])
def users_new():
    if not logged_in(): return redirect(url_for("login"))
    error = None
    if request.method == "POST":
        login_ = request.form.get("login")
        password_ = request.form.get("password")
        role_ = request.form.get("role", "user")
        if not login_ or not password_:
            error = "B³¹d danych."
        else:
            try:
                create_user(login_, password_, role_)
                return redirect(url_for("users_list"))
            except Exception as e:
                print(repr(e))
                error = "B³¹d dodawania."
    return render_template("new_user.html", error=error)

@app.route("/users/delete/<int:user_id>", methods=["POST"])
def users_delete(user_id):
    if not logged_in(): return redirect(url_for("login"))
    delete_user(user_id)
    return redirect(url_for("users_list"))

global_tokens = []
import logging
logging.basicConfig(level=logging.INFO)

@app.route("/api/telegram_subscribe", methods=["GET"])
def telegram_subscribe():
    if not logged_in(): return redirect(url_for("login"))
    from secrets import token_hex
    tok = token_hex(8)
    global_tokens.append(tok)
    return jsonify({"token": tok})

@app.route("/api/telegram_token_valid", methods=["POST"])
def telegram_username_token_valid():
    token = request.json.get("token")
    if token in global_tokens:
        global_tokens.remove(token)
        return jsonify({"is_token_valid": True})
    else:
        return jsonify({"is_token_valid": False})

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000)