import cv2
import os

video = "inputs/videos/ymCHX_Dcc-U.mp4"
folder = "work/test_frames"

os.makedirs(folder, exist_ok=True)

cap = cv2.VideoCapture(video)

for t in [198, 208, 218, 228]:
    cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000)
    success, frame = cap.read()

    if success:
        path = os.path.join(folder, f"frame_{t}.jpg")
        saved = cv2.imwrite(path, frame)
        print(t, "read =", success, "write =", saved)
    else:
        print(t, "read failed")

cap.release()

print("Saved files:", os.listdir(folder))