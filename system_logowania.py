import face_recognition
import cv2
import numpy as np
import os

# --- KONFIGURACJA ---
# Folder, w którym trzymasz zdjęcia (może być "zdjecia_osob" lub "faces" - upewnij się, że nazwa jest zgodna)
DOMYSLNA_SCIEZKA_ZDJEC = "zdjecia_osob" 
TOLERANCJA = 0.5  # Niższa wartość (0.5) = trudniej oszukać, wyższa (0.6) = łatwiej rozpoznaje

def wczytaj_baze_twarzy(sciezka):
    """
    Wczytuje zdjęcia z folderu, naprawia ich format (dla dlib) i tworzy kodowania.
    Zwraca dwie listy: kodowania (encodings) i nazwy (names).
    """
    znane_kodowania = []
    znane_nazwy = []

    print(f"--- [System] Wczytywanie bazy twarzy z folderu '{sciezka}' ---")

    if not os.path.exists(sciezka):
        print(f"BŁĄD: Nie znaleziono folderu '{sciezka}'. Utwórz go i wrzuć zdjęcia.")
        return [], []

    files = os.listdir(sciezka)
    
    for file in files:
        # Obsługujemy różne formaty grafik
        if file.lower().endswith(('.jpg', '.jpeg', '.png', '.bmp', '.webp')):
            sciezka_pliku = os.path.join(sciezka, file)
            
            try:
                # 1. Wczytaj przez OpenCV (jest bardziej odporny na błędy formatów plików)
                img_cv = cv2.imread(sciezka_pliku)

                if img_cv is None:
                    print(f"BŁĄD: Plik {file} jest pusty lub uszkodzony.")
                    continue

                # 2. Konwersja BGR -> RGB (OpenCV używa BGR, face_recognition RGB)
                img_rgb = cv2.cvtColor(img_cv, cv2.COLOR_BGR2RGB)

                # --- FIX: Wymuszenie formatu dla biblioteki dlib ---
                # Upewniamy się, że dane to 8-bitowe liczby całkowite
                img_rgb = img_rgb.astype('uint8')
                # Upewniamy się, że dane są ciągłe w pamięci RAM
                img_rgb = np.ascontiguousarray(img_rgb)
                # ---------------------------------------------------

                # 3. Szukamy twarzy na zdjęciu wzorcowym
                kodowania = face_recognition.face_encodings(img_rgb)
                
                if len(kodowania) > 0:
                    # Zakładamy, że plik nazywa się np. "admin.jpg", więc nazwa to "admin"
                    znane_kodowania.append(kodowania[0])
                    nazwa = os.path.splitext(file)[0]
                    znane_nazwy.append(nazwa)
                    print(f"Załadowano: {nazwa}")
                else:
                    print(f"OSTRZEŻENIE: Nie wykryto twarzy w pliku {file}")
            
            except Exception as e:
                print(f"KRYTYCZNY BŁĄD przy pliku {file}: {e}")

    print(f"--- [System] Zakończono. Załadowano {len(znane_nazwy)} osób. ---\n")
    return znane_kodowania, znane_nazwy

def zidentyfikuj_osobe(obraz_cv2, znane_kodowania, znane_nazwy):
    """
    Funkcja używana przez Flask (app.py).
    Przyjmuje obraz z kamery (format OpenCV), porównuje z bazą i zwraca imię lub None.
    """
    try:
        if not znane_kodowania:
            return None

        # 1. Konwersja na RGB (bo Flask/JS przesyła obraz, który OpenCV zdekodował)
        # Jeśli obraz przychodzi z cv2.imdecode, jest w BGR.
        img_rgb = cv2.cvtColor(obraz_cv2, cv2.COLOR_BGR2RGB)
        
        # 2. Szukamy twarzy na nadesłanym zdjęciu
        face_locations = face_recognition.face_locations(img_rgb)
        face_encodings = face_recognition.face_encodings(img_rgb, face_locations)

        if not face_encodings:
            return None  # Nie znaleziono żadnej twarzy

        # 3. Sprawdzamy pierwszą znalezioną twarz (zakładamy, że loguje się jedna osoba)
        nieznane_kodowanie = face_encodings[0]
        
        # 4. Porównanie z całą bazą
        matches = face_recognition.compare_faces(znane_kodowania, nieznane_kodowanie, tolerance=TOLERANCJA)
        
        if True in matches:
            first_match_index = matches.index(True)
            return znane_nazwy[first_match_index] # Zwraca np. "admin"
        
        return None # Twarz wykryta, ale nie pasuje do nikogo z bazy

    except Exception as e:
        print(f"Błąd w identyfikacji: {e}")
        return None

def uruchom_kamere_testowa(znane_kodowania, znane_nazwy):
    """
    Tryb testowy - uruchamia okienko na komputerze (nie przez przeglądarkę).
    """
    video_capture = cv2.VideoCapture(0)

    if not video_capture.isOpened():
        print("Nie można otworzyć kamery.")
        return

    print("Naciśnij 'q', aby wyjść.")

    while True:
        ret, frame = video_capture.read()
        if not ret:
            break

        # Skalowanie dla wydajności (opcjonalne)
        small_frame = cv2.resize(frame, (0, 0), fx=0.25, fy=0.25)
        rgb_small_frame = cv2.cvtColor(small_frame, cv2.COLOR_BGR2RGB)

        face_locations = face_recognition.face_locations(rgb_small_frame)
        face_encodings = face_recognition.face_encodings(rgb_small_frame, face_locations)

        face_names = []
        for face_encoding in face_encodings:
            matches = face_recognition.compare_faces(znane_kodowania, face_encoding, tolerance=TOLERANCJA)
            name = "Nieznany"
            
            face_distances = face_recognition.face_distance(znane_kodowania, face_encoding)
            if len(face_distances) > 0:
                best_match_index = np.argmin(face_distances)
                if matches[best_match_index]:
                    name = znane_nazwy[best_match_index]

            face_names.append(name)

        # Rysowanie ramek
        for (top, right, bottom, left), name in zip(face_locations, face_names):
            top *= 4
            right *= 4
            bottom *= 4
            left *= 4

            kolor = (0, 255, 0) if name != "Nieznany" else (0, 0, 255)
            cv2.rectangle(frame, (left, top), (right, bottom), kolor, 2)
            cv2.rectangle(frame, (left, bottom - 35), (right, bottom), kolor, cv2.FILLED)
            cv2.putText(frame, name, (left + 6, bottom - 6), cv2.FONT_HERSHEY_DUPLEX, 1.0, (255, 255, 255), 1)

        cv2.imshow('TEST SYSTEMU', frame)

        if cv2.waitKey(1) & 0xFF == ord('q'):
            break

    video_capture.release()
    cv2.destroyAllWindows()

# --- Główny blok uruchamiania (tylko gdy odpalasz ten plik ręcznie) ---
if __name__ == "__main__":
    # 1. Wczytaj dane
    encodings, names = wczytaj_baze_twarzy(DOMYSLNA_SCIEZKA_ZDJEC)
    
    # 2. Jeśli są dane, uruchom test kamery
    if encodings:
        uruchom_kamere_testowa(encodings, names)
    else:
        print("Brak danych lub folderu.")