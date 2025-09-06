import cv2
import os
import mysql.connector
from datetime import datetime
import numpy as np
import torch
from facenet_pytorch import InceptionResnetV1, MTCNN
from PIL import Image

# Photos folder
photos_path = "photos"

# Database config
DB_HOST = 'localhost'
DB_NAME = 'gov'
DB_USER = 'root'
DB_PASSWORD = 'Athsara@123'

# Prevent duplicate marking within short time
attendance_timestamps = {}

# Device config
device = 'cuda' if torch.cuda.is_available() else 'cpu'

# Load PyTorch models
mtcnn = MTCNN(keep_all=True, device=device)
resnet = InceptionResnetV1(pretrained='vggface2').eval().to(device)

# Load known faces (compute embeddings once)
def load_known_faces():
    known_embeddings = {}
    for filename in os.listdir(photos_path):
        if filename.lower().endswith(('.jpg', '.png', '.jpeg')):
            name = os.path.splitext(filename)[0]  # This is the Name, not username/email
            img_path = os.path.join(photos_path, filename)
            img = cv2.imread(img_path)
            img_rgb = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
            img_pil = Image.fromarray(img_rgb)

            faces = mtcnn(img_pil)
            if faces is not None:
                if faces.ndim == 3:  # single face
                    faces = faces.unsqueeze(0)
                emb = resnet(faces.to(device)).detach().cpu().numpy()
                known_embeddings[name] = emb
    return known_embeddings

# Get the username (email) for a given Name from the user table
def get_username_by_name(name):
    try:
        con = mysql.connector.connect(
            host=DB_HOST, database=DB_NAME, user=DB_USER, password=DB_PASSWORD
        )
        cursor = con.cursor()
        cursor.execute("SELECT username FROM user WHERE Name=%s", (name,))
        result = cursor.fetchone()
        cursor.close()
        con.close()
        if result:
            return result[0]  # email/username
        else:
            return None
    except mysql.connector.Error as e:
        print(f"[DB ERROR] {e}")
        return None

# Mark attendance into database
def mark_attendance(name):
    username = get_username_by_name(name)
    if username is None:
        print(f"[WARNING] Name '{name}' not found in user table.")
        return

    now = datetime.now()
    today_str = now.strftime("%Y-%m-%d")
    current_time = now.strftime("%H:%M:%S")

    last_update = attendance_timestamps.get(username)
    if last_update and (now - last_update).total_seconds() < 60:
        return  # Avoid duplicate within 60 seconds

    try:
        con = mysql.connector.connect(
            host=DB_HOST, database=DB_NAME, user=DB_USER, password=DB_PASSWORD
        )
        cursor = con.cursor()
        cursor.execute("SELECT fatime, latime FROM attendance WHERE username=%s AND date=%s",
                       (username, today_str))
        result = cursor.fetchone()

        if result is None:
            cursor.execute(
                "INSERT INTO attendance (username, date, fatime, latime) VALUES (%s, %s, %s, %s)",
                (username, today_str, current_time, current_time)
            )
            print(f"[INSERT] {name} ({username}) at {current_time}")
        else:
            cursor.execute(
                "UPDATE attendance SET latime=%s WHERE username=%s AND date=%s",
                (current_time, username, today_str)
            )
            print(f"[UPDATE] {name} ({username}) at {current_time}")

        con.commit()
        cursor.close()
        con.close()
        attendance_timestamps[username] = now

    except mysql.connector.Error as e:
        print(f"[DB ERROR] {e}")

# Real-time face recognition
def recognize_faces(known_embeddings):
    cap = cv2.VideoCapture(0)
    print("[INFO] Webcam started. Press 'q' to quit.")

    while True:
        ret, frame = cap.read()
        if not ret:
            print("[ERROR] Cannot access webcam.")
            break

        img_rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        img_pil = Image.fromarray(img_rgb)

        faces = mtcnn(img_pil)
        name = "Unknown"

        if faces is not None:
            if faces.ndim == 3:
                faces = faces.unsqueeze(0)
            embeddings = resnet(faces.to(device)).detach().cpu().numpy()

            for emb in embeddings:
                for known_name, known_emb in known_embeddings.items():
                    dist = np.linalg.norm(emb - known_emb)
                    if dist < 0.9:  # threshold, tune if needed
                        name = known_name
                        mark_attendance(name)
                        break

        # Display name on frame
        cv2.putText(frame, name, (30, 50),
                    cv2.FONT_HERSHEY_SIMPLEX, 1.2, (0, 255, 0), 3)

        cv2.imshow("Face Recognition - PyTorch", frame)

        if cv2.waitKey(1) & 0xFF == ord('q'):
            break

    cap.release()
    cv2.destroyAllWindows()

# Main
if __name__ == "__main__":
    known_embeddings = load_known_faces()
    if not known_embeddings:
        print("[FATAL] No known face images found in 'photos' folder.")
        exit()
    recognize_faces(known_embeddings)
