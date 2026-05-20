import os
import cv2
import json
import time
import threading
from flask import Flask, render_template, Response, stream_with_context, request
from ultralytics import YOLO

app = Flask(__name__)

# --- Model Setup ---
MODEL_PATH = "yolo26.pt"

# If yolo26.pt is not found, we create a placeholder by downloading yolov8n.pt and renaming it to let the app start
# In a real scenario, the user will replace this with their actual custom yolo26.pt file.
if not os.path.exists(MODEL_PATH):
    print(f"[INFO] {MODEL_PATH} not found. Downloading fallback YOLOv8n to act as yolo26.pt...")
    fallback_model = YOLO("yolov8n.pt")  # this downloads yolov8n.pt internally
    if os.path.exists("yolov8n.pt"):
        import shutil
        shutil.move("yolov8n.pt", MODEL_PATH)
        print(f"[INFO] Created fallback {MODEL_PATH}")

print(f"[INFO] Loading model {MODEL_PATH}...")
model = YOLO(MODEL_PATH)

# Discover class indices from the model's metadata
# We will look for: car, motorcycle, truck, bus, and importantly "ambulance" and "auto"
# If using standard COCO, "ambulance" and "auto" don't exist, but this handles custom models dynamically.
classes = model.names
target_class_ids = []
ambulance_id = -1

for cid, cname in classes.items():
    name = cname.lower()
    # Handle weird class names by checking if the word is *inside* the string
    # Add 'resize' since the custom dataset has broken class names starting with '- resize'
    if any(veh in name for veh in ["car", "motorcycle", "bike", "truck", "bus", "ambulance", "auto", "resize"]):
        target_class_ids.append(cid)
    if "ambulance" in name:
        ambulance_id = cid

# If ambulance is not in the custom model classes, we fallback to a heuristic (like assuming truck=7 might be it for testing)
# But we'll trust the user provided a model that has 'ambulance'.

# --- Global State ---
NUM_LANES = 4
cap_lock = threading.Lock()

# Traffic data stores the count of vehicles per lane and the current light status (True=Green, False=Red)
traffic_data = {
    "lanes": [
        {"id": 1, "count": 0, "green": False, "has_ambulance": False},
        {"id": 2, "count": 0, "green": False, "has_ambulance": False},
        {"id": 3, "count": 0, "green": False, "has_ambulance": False},
        {"id": 4, "count": 0, "green": False, "has_ambulance": False},
    ],
    "normal_cycle_active": 0, # Track which lane has green in normal cycle
    "fps": 0,
    "pixels_per_sec": 0
}

# FPS Tracking
frame_count = 0
start_time = time.time()

# --- Video Capture ---
# Use 'video.mp4' if available, otherwise fallback to webcam 0
VIDEO_SOURCE = "video.mp4" if os.path.exists("video.mp4") else 0
cap = cv2.VideoCapture(VIDEO_SOURCE)

def process_frame(frame):
    global traffic_data, frame_count, start_time
    
    # Calculate real-time FPS and Pixels Per Second
    height, width, _ = frame.shape
    frame_count += 1
    elapsed = time.time() - start_time
    if elapsed > 1.0:
        fps = frame_count / elapsed
        traffic_data["fps"] = round(fps, 1)
        traffic_data["pixels_per_sec"] = int(fps * width * height)
        frame_count = 0
        start_time = time.time()

    # We will assume vertical lanes: divide image width by NUM_LANES
    height, width, _ = frame.shape
    lane_width = width // NUM_LANES
    
    # Run YOLO26 model
    results = model(frame, verbose=False)
    
    # Reset counts and ambulance status
    for lane in traffic_data["lanes"]:
        lane["count"] = 0
        lane["has_ambulance"] = False
        
    for r in results:
        boxes = r.boxes
        for box in boxes:
            cls_id = int(box.cls[0])
            conf = float(box.conf[0])
            
            # Filter low confidence and non-target classes (unless custom model has specific IDs)
            if conf > 0.4:
                # Find center of bounding box to determine lane
                x1, y1, x2, y2 = map(int, box.xyxy[0])
                center_x = (x1 + x2) // 2
                
                lane_idx = min(center_x // lane_width, NUM_LANES - 1)
                
                # Check if it's an ambulance
                is_ambulance = False
                cname = classes.get(cls_id, "").lower()
                
                if cls_id == ambulance_id or "ambulance" in cname:
                    is_ambulance = True
                    
                # For demo purposes: if standard COCO is used and no 'ambulance' class exists,
                # we can simulate an ambulance if "truck" (id 7) is detected in a specific zone.
                # (Removed hacky simulation to respect custom `yolo26` model)
                
                if cls_id in target_class_ids or len(target_class_ids) == 0:
                    traffic_data["lanes"][lane_idx]["count"] += 1
                    if is_ambulance:
                        traffic_data["lanes"][lane_idx]["has_ambulance"] = True
                        
                    # Draw box
                    color = (0, 0, 255) if is_ambulance else (255, 0, 0)
                    cv2.rectangle(frame, (x1, y1), (x2, y2), color, 2)
                    label = f"{cname} {conf:.2f}"
                    cv2.putText(frame, label, (x1, y1 - 10), cv2.FONT_HERSHEY_SIMPLEX, 0.5, color, 2)

    # --- Green Corridor Logic ---
    # Check if any lane has an ambulance
    ambulance_lane_idx = -1
    for i, lane in enumerate(traffic_data["lanes"]):
        if lane["has_ambulance"]:
            ambulance_lane_idx = i
            break
            
    if ambulance_lane_idx != -1:
        # Green Corridor active: give this lane Green, all others Red
        for i, lane in enumerate(traffic_data["lanes"]):
            lane["green"] = (i == ambulance_lane_idx)
    else:
        # Normal traffic logic: cycle green light every few seconds based on time
        # Or simple proportional logic. Here we just cycle every 5 seconds.
        cycle_idx = int(time.time() / 5) % NUM_LANES
        for i, lane in enumerate(traffic_data["lanes"]):
            lane["green"] = (i == cycle_idx)
            
    # Draw lane dividers and statuses
    for i in range(1, NUM_LANES):
        cv2.line(frame, (i * lane_width, 0), (i * lane_width, height), (255, 255, 255), 2)
        
    for i, lane in enumerate(traffic_data["lanes"]):
        color = (0, 255, 0) if lane["green"] else (0, 0, 255)
        text = "GREEN" if lane["green"] else "RED"
        cv2.putText(frame, f"Lane {i+1}: {text}", (i * lane_width + 10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.7, color, 2)
        cv2.putText(frame, f"Count: {lane['count']}", (i * lane_width + 10, 60), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255,255,255), 2)
        
    return frame

def generate_frames():
    global cap, VIDEO_SOURCE
    while True:
        with cap_lock:
            if cap is None or not cap.isOpened():
                time.sleep(0.1)
                continue
                
            success, frame = cap.read()
            if not success:
                # Loop video if mp4
                if isinstance(VIDEO_SOURCE, str):
                    cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                continue
                
        # Safely decoupled from lock so we don't freeze API route calls during slow inference
        processed_frame = process_frame(frame)
        
        ret, buffer = cv2.imencode('.jpg', processed_frame)
        frame_bytes = buffer.tobytes()
        
        yield (b'--frame\r\n'
               b'Content-Type: image/jpeg\r\n\r\n' + frame_bytes + b'\r\n')

@app.route('/')
def index():
    return render_template('index.html')

@app.route('/upload_video', methods=['POST'])
def upload_video():
    global cap, VIDEO_SOURCE
    if 'video' not in request.files:
        return "No file part", 400
    
    file = request.files['video']
    if file.filename == '':
        return "No selected file", 400
        
    filepath = os.path.join(app.root_path, 'uploaded_video.mp4')
    file.save(filepath)
    
    with cap_lock:
        if cap is not None:
            cap.release()
        VIDEO_SOURCE = filepath
        cap = cv2.VideoCapture(VIDEO_SOURCE)
        
    return "OK", 200

@app.route('/set_webcam', methods=['POST'])
def set_webcam():
    global cap, VIDEO_SOURCE
    with cap_lock:
        if cap is not None:
            cap.release()
        VIDEO_SOURCE = 0
        cap = cv2.VideoCapture(VIDEO_SOURCE)
    return "OK", 200

@app.route('/video_feed')
def video_feed():
    return Response(generate_frames(), mimetype='multipart/x-mixed-replace; boundary=frame')

@app.route('/data')
def data():
    # Helper to stream data to client side via SSE
    def generate_data():
        while True:
            yield f"data: {json.dumps(traffic_data)}\n\n"
            time.sleep(1) # Send update every 1 second
    return Response(stream_with_context(generate_data()), mimetype="text/event-stream")

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=7860, debug=True, threaded=True)
