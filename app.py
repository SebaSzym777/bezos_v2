import os
import requests
import sqlite3
import base64
import cv2
import numpy as np
from flask import Flask, render_template, request, jsonify, url_for, session, redirect

# --- IMPORT TWOJEGO MODUŁU ---
import system_logowania  # To Twój plik system_logowania.py

# --- Konfiguracja ---
app = Flask(__name__)

# Sekret do sesji
app.secret_key = os.getenv("FLASK_SECRET_KEY", "admin123")

# Hasło do komunikacji z backendem
passphrase = os.getenv("ALARM_PASSPHRASE", "admin123")

# Adres backendu alarmu
ip_alarm = os.getenv("IP_ALARM", "http://10.35.130.120:5000")

# --- KONFIGURACJA TWARZY (Integracja z system_logowania.py) ---
FOLDER_ZDJEC = "zdjecia_osob"  # Upewnij się, że taki folder istnieje!

print(f"--- START SERWERA: Ładowanie bazy twarzy z '{FOLDER_ZDJEC}' ---")
# Wywołujemy funkcję z Twojego pliku, aby wczytać dane raz przy starcie
GLOBALNE_KODOWANIA, GLOBALNE_NAZWY = system_logowania.wczytaj_baze_twarzy(FOLDER_ZDJEC)

# --- KONFIGURACJA BAZY UŻYTKOWNIKÓW ---
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_DIR = os.path.join(BASE_DIR, "db")
os.makedirs(DB_DIR, exist_ok=True)
DB_PATH = os.path.join(DB_DIR, "alarm_users.db")


def get_db_conn():
    return sqlite3.connect(DB_PATH)


def init_db():
    conn = get_db_conn()
    cur = conn.cursor()
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            login TEXT UNIQUE NOT NULL,
            password TEXT NOT NULL,
            role TEXT NOT NULL DEFAULT 'user',
            active INTEGER NOT NULL DEFAULT 1
        );
        """
    )
    cur.execute(
        """
        INSERT OR IGNORE INTO users (login, password, role, active)
        VALUES ('admin', 'admin123', 'admin', 1);
        """
    )
    conn.commit()
    conn.close()


def get_all_users():
    conn = get_db_conn()
    cur = conn.cursor()
    cur.execute("SELECT id, login, password, role, active FROM users ORDER BY id")
    rows = cur.fetchall()
    conn.close()
    return [
        {"id": r[0], "login": r[1], "password": r[2], "role": r[3], "active": bool(r[4])}
        for r in rows
    ]


def create_user(login: str, password: str, role: str = "user", active: bool = True):
    conn = get_db_conn()
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO users (login, password, role, active) VALUES (?, ?, ?, ?)",
        (login, password, role, 1 if active else 0),
    )
    conn.commit()
    conn.close()


def delete_user(user_id: int):
    conn = get_db_conn()
    cur = conn.cursor()
    cur.execute("DELETE FROM users WHERE id = ?", (user_id,))
    conn.commit()
    conn.close()


# Inicjalizacja bazy przy starcie
init_db()


# --- ROUTES ---

@app.route("/")
def login():
    if session.get("logged_in"):
        return redirect(url_for("home"))
    return render_template("login.html")


# --- NOWY ROUTE: Obsługa logowania twarzą ---
@app.route("/api/face_login", methods=["POST"])
def face_login():
    """
    Odbiera zdjęcie z JS, przetwarza je i wysyła do system_logowania.py
    """
    try:
        data = request.json
        image_data = data.get("image")
        
        if not image_data:
            return jsonify({"success": False, "message": "Brak obrazu"})

        # 1. Dekodowanie Base64 (format z przeglądarki) na obraz OpenCV
        header, encoded = image_data.split(",", 1)
        binary_data = base64.b64decode(encoded)
        image_np = np.frombuffer(binary_data, dtype=np.uint8)
        img_cv2 = cv2.imdecode(image_np, cv2.IMREAD_COLOR)

        # 2. Przekazanie do Twojego modułu
        # Używamy zmiennych globalnych wczytanych na starcie aplikacji
        wykryta_osoba = system_logowania.zidentyfikuj_osobe(img_cv2, GLOBALNE_KODOWANIA, GLOBALNE_NAZWY)

        if wykryta_osoba:
            # SUKCES
            session["logged_in"] = True
            print(f"Zalogowano użytkownika twarzą: {wykryta_osoba}")
            return jsonify({"success": True, "redirect": url_for("home")})
        else:
            # PORAŻKA
            return jsonify({"success": False, "message": "Nie rozpoznano twarzy"})

    except Exception as e:
        print(f"Błąd face_login: {e}")
        return jsonify({"success": False, "message": "Błąd serwera"}), 500


@app.route("/devices")
def devices():
    try:
        response = requests.post(
            f"{ip_alarm}/get_devices_state", json={"passphrase": passphrase}
        )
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
        response = requests.post(
            f"{ip_alarm}/get_devices_state", json={"passphrase": passphrase}
        )
        data = response.json()

        if data.get("status") == "ok":
            return jsonify(data.get("devices", {}))
        else:
            return jsonify({})
    except Exception as e:
        return jsonify(error=str(e)), 500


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
            return render_template("login.html", error="Nieprawidłowe hasło.")


@app.route("/get_motion_status", methods=["POST"])
def get_motion_status():
    try:
        response = requests.post(
            f"{ip_alarm}/get_alarm_status", json={"passphrase": passphrase}
        )
        data = response.json()
        motion_detected = data.get("alarm_status", False)
        return jsonify(motion_detected=motion_detected)
    except Exception as e:
        return jsonify(motion_detected=False, error=str(e))


@app.route("/start_pairing", methods=["POST"])
def start_pairing():
    try:
        response = requests.post(
            f"{ip_alarm}/start_pairing", json={"passphrase": passphrase}
        )
        response.raise_for_status()
        return jsonify(response.json())
    except requests.RequestException as e:
        return jsonify(message=f"Błąd sieci: {e}"), 500
    except Exception as e:
        return jsonify(message=f"Inny błąd: {str(e)}"), 500


@app.route("/set_device_params", methods=["POST"])
def set_device_params():
    try:
        data = request.json or {}
        data["passphrase"] = passphrase
        response = requests.post(f"{ip_alarm}/set_device_params", json=data)
        return jsonify(response.json())
    except Exception as e:
        return jsonify(message=f"Błąd: {e}"), 500


# --- ROUTES DO UŻYTKOWNIKÓW ---

def logged_in():
    if not session.get("logged_in"):
        return False
    return True


@app.route("/users", methods=["GET"])
def users_list():
    if not logged_in():
        return redirect(url_for("login"))
    users = get_all_users()
    return render_template("users_list.html", users=users)


@app.route("/users/new", methods=["GET", "POST"])
def users_new():
    if not logged_in():
        return redirect(url_for("login"))

    error = None
    if request.method == "POST":
        login_ = request.form.get("login")
        password_ = request.form.get("password")
        role_ = request.form.get("role", "user")

        if not login_ or not password_:
            error = "Login i hasło są wymagane."
        else:
            try:
                create_user(login_, password_, role_)
                return redirect(url_for("users_list"))
            except Exception as e:
                print("Błąd przy tworzeniu użytkownika:", repr(e))
                error = "Nie udało się dodać użytkownika. Sprawdź, czy login jest unikalny."

    return render_template("new_user.html", error=error)


@app.route("/users/delete/<int:user_id>", methods=["POST"])
def users_delete(user_id):
    if not logged_in():
        return redirect(url_for("login"))
    try:
        delete_user(user_id)
    except Exception as e:
        print("Błąd przy usuwaniu użytkownika:", repr(e))
    return redirect(url_for("users_list"))


global_tokens = []
import logging
logging.basicConfig(level=logging.INFO)

@app.route("/api/telegram_subscribe", methods=["GET"])
def telegram_subscribe():
    if not logged_in():
        return redirect(url_for("login"))
    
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


# --- START APLIKACJI ---
if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000)