import cv2
import mediapipe as mp
import math
import os
import csv
from datetime import datetime
import numpy as np

os.environ['GLOG_minloglevel'] = '2'

CM_PER_PIXEL_RATIO = 0.5325 
ANATOMICAL_CORRECTION_FACTOR = 1.38
NUM_SAMPLES_FOR_AVERAGE = 100
STABILITY_THRESHOLD_PIXELS = 1.5 
FRAMES_TO_BE_STABLE = 70
COMPANY_WATERMARK = "DoraFit" 

mp_pose = mp.solutions.pose
mp_drawing = mp.solutions.drawing_utils
pose = mp_pose.Pose(min_detection_confidence=0.6, min_tracking_confidence=0.6)
cap = cv2.VideoCapture(1)

if not cap.isOpened():
    print("Error: Could not open camera.")
    exit()

current_person_name = None
is_measuring = False
measurements_list = []
final_results = {}
stable_frames_counter = 0
previous_hip_pos = None

def save_to_csv(data_dict):
    csv_file = 'measurements.csv'
    field_names = ["Timestamp", "Name", "Height_cm", "ShoulderWidth_cm", "HipWidth_cm", "Wingspan_cm"]
    file_exists = os.path.isfile(csv_file)
    
    with open(csv_file, mode='a', newline='', encoding='utf-8') as f:
        writer = csv.DictWriter(f, fieldnames=field_names)
        if not file_exists:
            writer.writeheader() 
        writer.writerow(data_dict)
    print(f"Data for {data_dict['Name']} saved to {csv_file}")

while cap.isOpened():
    success, frame = cap.read()
    if not success:
        continue

    frame = cv2.flip(frame, 1)
    frame_height, frame_width, _ = frame.shape
    image_rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
    results = pose.process(image_rgb)

    person_detected = False
    if results.pose_landmarks and current_person_name:
        landmarks = results.pose_landmarks.landmark
        
        all_landmark_keys = [
            mp_pose.PoseLandmark.NOSE, mp_pose.PoseLandmark.LEFT_ANKLE, mp_pose.PoseLandmark.RIGHT_ANKLE,
            mp_pose.PoseLandmark.LEFT_SHOULDER, mp_pose.PoseLandmark.RIGHT_SHOULDER,
            mp_pose.PoseLandmark.LEFT_HIP, mp_pose.PoseLandmark.RIGHT_HIP,
            mp_pose.PoseLandmark.LEFT_WRIST, mp_pose.PoseLandmark.RIGHT_WRIST
        ]
        
        if all(landmarks[key].visibility > 0.7 for key in all_landmark_keys):
            person_detected = True
            
            hips = [landmarks[mp_pose.PoseLandmark.LEFT_HIP], landmarks[mp_pose.PoseLandmark.RIGHT_HIP]]
            current_hip_pos = np.array([(hips[0].x + hips[1].x) / 2 * frame_width, (hips[0].y + hips[1].y) / 2 * frame_height])
            
            if previous_hip_pos is not None:
                movement_delta = np.linalg.norm(current_hip_pos - previous_hip_pos)
                if movement_delta < STABILITY_THRESHOLD_PIXELS:
                    stable_frames_counter += 1
                else:
                    stable_frames_counter = 0
            
            previous_hip_pos = current_hip_pos

            if stable_frames_counter >= FRAMES_TO_BE_STABLE and not is_measuring and not final_results:
                is_measuring = True
                measurements_list = []
            
            if is_measuring:
                nose = landmarks[mp_pose.PoseLandmark.NOSE]
                ankles = [landmarks[mp_pose.PoseLandmark.LEFT_ANKLE], landmarks[mp_pose.PoseLandmark.RIGHT_ANKLE]]
                shoulders = [landmarks[mp_pose.PoseLandmark.LEFT_SHOULDER], landmarks[mp_pose.PoseLandmark.RIGHT_SHOULDER]]
                wrists = [landmarks[mp_pose.PoseLandmark.LEFT_WRIST], landmarks[mp_pose.PoseLandmark.RIGHT_WRIST]]

                head_y = nose.y * frame_height
                ankle_y = ((ankles[0].y + ankles[1].y) / 2) * frame_height
                pixel_height = abs(ankle_y - head_y)
                total_height_cm = (pixel_height * CM_PER_PIXEL_RATIO) * ANATOMICAL_CORRECTION_FACTOR

                shoulder_dist_pixel = math.sqrt(((shoulders[0].x - shoulders[1].x) * frame_width)**2)
                shoulder_width_cm = shoulder_dist_pixel * CM_PER_PIXEL_RATIO
                
                hip_dist_pixel = math.sqrt(((hips[0].x - hips[1].x) * frame_width)**2)
                hip_width_cm = hip_dist_pixel * CM_PER_PIXEL_RATIO
                
                wingspan_dist_pixel = math.sqrt(((wrists[0].x - wrists[1].x) * frame_width)**2)
                wingspan_cm = wingspan_dist_pixel * CM_PER_PIXEL_RATIO

                measurements_list.append({
                    "height": total_height_cm, "shoulder_width": shoulder_width_cm,
                    "hip_width": hip_width_cm, "wingspan": wingspan_cm
                })

                if len(measurements_list) >= NUM_SAMPLES_FOR_AVERAGE:
                    avg_height = np.mean([m['height'] for m in measurements_list])
                    avg_shoulder = np.mean([m['shoulder_width'] for m in measurements_list])
                    avg_hip = np.mean([m['hip_width'] for m in measurements_list])
                    avg_wingspan = np.mean([m['wingspan'] for m in measurements_list])
                    
                    final_results = {
                        "Timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "Name": current_person_name,
                        "Height_cm": f"{avg_height:.2f}", "ShoulderWidth_cm": f"{avg_shoulder:.2f}",
                        "HipWidth_cm": f"{avg_hip:.2f}", "Wingspan_cm": f"{avg_wingspan:.2f}"
                    }
                    save_to_csv(final_results)
                    is_measuring = False
                    stable_frames_counter = 0
        
        mp_drawing.draw_landmarks(frame, results.pose_landmarks, mp_pose.POSE_CONNECTIONS)

    if not person_detected and current_person_name:
        previous_hip_pos = None
        stable_frames_counter = 0

    if final_results:
        cv2.putText(frame, f"Final Height for {final_results['Name']}: {final_results['Height_cm']} cm", (10, 60), cv2.FONT_HERSHEY_SIMPLEX, 1, (0, 255, 0), 2)
        cv2.putText(frame, "Result saved. Press 'r' for new person.", (10, 100), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 0), 2)
    elif is_measuring:
        progress = len(measurements_list) / NUM_SAMPLES_FOR_AVERAGE
        cv2.putText(frame, f"Measuring... {int(progress * 100)}%", (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 165, 255), 2)
    elif current_person_name:
        cv2.putText(frame, f"Waiting for {current_person_name} to be stable...", (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (255, 255, 0), 2)
        cv2.putText(frame, f"Stability: {stable_frames_counter}/{FRAMES_TO_BE_STABLE}", (10, 60), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (200, 200, 200), 2)
    else:
        cv2.putText(frame, "Press 'r' to register a new person", (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 255, 255), 2)

    watermark_text = f"{COMPANY_WATERMARK} {''}" 
    text_size = cv2.getTextSize(watermark_text, cv2.FONT_HERSHEY_SIMPLEX, 0.6, 2)[0]
    text_x = frame_width - text_size[0] - 10
    text_y = frame_height - 10
    cv2.putText(frame, watermark_text, (text_x, text_y), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 2)

    cv2.imshow('Automatic Body Measurements', frame)

    key = cv2.waitKey(5) & 0xFF
    if key == ord('q'):
        break
    if key == ord('r'):
        print("\n--- RESETTING FOR NEW MEASUREMENT ---")
        name = input("Please enter the person's name and press Enter: ")
        if name:
            current_person_name = name
            is_measuring = False
            measurements_list = []
            final_results = {}
            stable_frames_counter = 0
            previous_hip_pos = None
            print(f"System ready for {current_person_name}.")
        else:
            print("No name entered. System not reset.")

cap.release()
cv2.destroyAllWindows()