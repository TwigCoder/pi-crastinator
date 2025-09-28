# CODE RUN ON RASPBERRY PI 5
import cv2
import numpy as np
import requests
import json
import time
import threading
from datetime import datetime
import os
from picamera2 import Picamera2
import subprocess
import sys
import requests
from dotenv import load_dotenv

load_dotenv()

SERVER_URL = "http://172.20.10.2:5000"
CAMERA_WIDTH = 640
CAMERA_HEIGHT = 480
DETECTION_CONFIDENCE = 0.25
API_UPDATE_INTERVAL = 2
DISPLAY_FPS = 15


class PhoneDetector:
    def __init__(self):
        self.phone_detected = False
        self.monitoring_enabled = True
        self.last_detection_time = None
        self.detection_count = 0
        self.last_api_update = 0
        self.show_viewer = False

        self.use_yolov8 = True
        self.use_specialized_models = True
        self.use_enhanced_detection = True

        self.detection_history = []
        self.history_size = 3

        self.install_requirements()
        self.load_models()
        self.init_camera()
        self.running = True
        self.start_threads()

    def install_requirements(self):
        try:
            subprocess.check_call(
                [
                    sys.executable,
                    "-m",
                    "pip",
                    "install",
                    "ultralytics",
                    "roboflow",
                    "--quiet",
                ]
            )
        except Exception as e:
            print(f"Failed to install requirements: {e}")

    def load_models(self):
        try:
            from ultralytics import YOLO

            self.yolov8_nano = YOLO("yolov8n.pt")
            self.yolov8_small = YOLO("yolov8s.pt")

            try:
                from roboflow import Roboflow

                rf = Roboflow(api_key=os.getenv("ROBOFLOWKEY"))
                project = rf.workspace("hope-qiflt").project(
                    "cellphone-yolov8-training"
                )
                self.specialized_model = project.version(2).model
            except Exception as e:
                print(f"Model loading error: {e}")
                self.specialized_model = None

        except Exception as e:
            print(f"YOLOv8 installation failed: {e}")
            self.load_yolo_fallback()

    def load_yolo_fallback(self):
        try:
            model_files = {
                "weights": "yolov4-tiny.weights",
                "config": "yolov4-tiny.cfg",
                "names": "coco.names",
            }

            for filename in model_files.values():
                if not os.path.exists(filename):
                    if filename == "yolov4-tiny.weights":
                        os.system(
                            "wget https://github.com/AlexeyAB/darknet/releases/download/darknet_yolo_v4_pre/yolov4-tiny.weights"
                        )
                    elif filename == "yolov4-tiny.cfg":
                        os.system(
                            "wget https://raw.githubusercontent.com/AlexeyAB/darknet/master/cfg/yolov4-tiny.cfg"
                        )
                    elif filename == "coco.names":
                        os.system(
                            "wget https://raw.githubusercontent.com/AlexeyAB/darknet/master/data/coco.names"
                        )

            self.net = cv2.dnn.readNet("yolov4-tiny.weights", "yolov4-tiny.cfg")
            with open("coco.names", "r") as f:
                self.classes = [line.strip() for line in f.readlines()]
            layer_names = self.net.getLayerNames()
            self.output_layers = [
                layer_names[i - 1] for i in self.net.getUnconnectedOutLayers()
            ]
            self.use_yolov8 = False

        except Exception as e:
            print(f"Model loading failure: {e}")
            self.net = None
            self.use_yolov8 = False

    def init_camera(self):
        try:
            self.camera = Picamera2()
            config = self.camera.create_preview_configuration(
                main={"format": "BGR888", "size": (CAMERA_WIDTH, CAMERA_HEIGHT)}
            )
            self.camera.configure(config)
            self.camera.start()
            time.sleep(2)

            if self.show_viewer:
                cv2.namedWindow("Detection View", cv2.WINDOW_NORMAL)
                cv2.resizeWindow("Detection View", 800, 600)

        except Exception as e:
            print(f"Camera initialization failed: {e}")
            exit(1)

    def detect_with_yolov8(self, frame):
        if not self.use_yolov8 or not hasattr(self, "yolov8_nano"):
            return False, []

        try:
            detections = []

            results_nano = self.yolov8_nano(
                frame, conf=DETECTION_CONFIDENCE, verbose=False
            )
            for result in results_nano:
                for box in result.boxes:
                    if box.cls == 67:
                        x1, y1, x2, y2 = box.xyxy[0].cpu().numpy()
                        conf = box.conf[0].cpu().numpy()
                        detections.append(
                            ([int(x1), int(y1), int(x2 - x1), int(y2 - y1)], conf)
                        )

            results_small = self.yolov8_small(
                frame, conf=DETECTION_CONFIDENCE - 0.1, verbose=False
            )
            for result in results_small:
                for box in result.boxes:
                    if box.cls == 67:
                        x1, y1, x2, y2 = box.xyxy[0].cpu().numpy()
                        conf = box.conf[0].cpu().numpy()
                        detections.append(
                            ([int(x1), int(y1), int(x2 - x1), int(y2 - y1)], conf)
                        )

            if self.specialized_model:
                try:
                    specialized_results = self.specialized_model.predict(
                        frame, confidence=20
                    ).json()
                    for pred in specialized_results["predictions"]:
                        x, y, w, h = pred["x"], pred["y"], pred["width"], pred["height"]
                        conf = pred["confidence"]
                        detections.append(
                            ([int(x - w / 2), int(y - h / 2), int(w), int(h)], conf)
                        )
                except:
                    pass

            return len(detections) > 0, detections

        except Exception as e:
            print(f"YOLOv8 detection error: {e}")
            return False, []

    def detect_with_yolov4(self, frame):
        if not hasattr(self, "net") or self.net is None:
            return False, []

        try:
            height, width = frame.shape[:2]
            blob = cv2.dnn.blobFromImage(
                frame, 0.00392, (416, 416), (0, 0, 0), True, crop=False
            )
            self.net.setInput(blob)
            outputs = self.net.forward(self.output_layers)

            boxes, confidences, class_ids = [], [], []
            phone_classes = [67]

            for output in outputs:
                for detection in output:
                    scores = detection[5:]
                    class_id = np.argmax(scores)
                    confidence = scores[class_id]

                    if confidence > DETECTION_CONFIDENCE and class_id in phone_classes:
                        center_x = int(detection[0] * width)
                        center_y = int(detection[1] * height)
                        w = int(detection[2] * width)
                        h = int(detection[3] * height)
                        x = int(center_x - w / 2)
                        y = int(center_y - h / 2)

                        boxes.append([x, y, w, h])
                        confidences.append(float(confidence))
                        class_ids.append(class_id)

            detections = []
            if len(boxes) > 0:
                indexes = cv2.dnn.NMSBoxes(
                    boxes, confidences, DETECTION_CONFIDENCE, 0.4
                )
                if indexes is not None and len(indexes) > 0:
                    if isinstance(indexes, np.ndarray) and indexes.ndim == 2:
                        indexes = indexes.flatten()
                    detections = [(boxes[i], confidences[i]) for i in indexes]

            return len(detections) > 0, detections

        except Exception as e:
            print(f"YOLOv4 detection error: {e}")
            return False, []

    def detect_enhanced_patterns(self, frame):
        if not self.use_enhanced_detection:
            return False, []

        try:
            detections = []

            hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)

            phone_color_ranges = [
                ([0, 0, 0], [180, 255, 45]),
                ([0, 0, 190], [180, 25, 255]),
                ([95, 60, 60], [125, 255, 255]),
                ([10, 100, 100], [25, 255, 255]),
                ([120, 60, 60], [150, 255, 255]),
                ([0, 100, 100], [10, 255, 255]),
            ]

            combined_mask = np.zeros(hsv.shape[:2], dtype=np.uint8)
            for lower, upper in phone_color_ranges:
                lower = np.array(lower, dtype=np.uint8)
                upper = np.array(upper, dtype=np.uint8)
                mask = cv2.inRange(hsv, lower, upper)
                combined_mask = cv2.bitwise_or(combined_mask, mask)

            kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (7, 7))
            combined_mask = cv2.morphologyEx(combined_mask, cv2.MORPH_CLOSE, kernel)
            combined_mask = cv2.morphologyEx(combined_mask, cv2.MORPH_OPEN, kernel)

            contours, _ = cv2.findContours(
                combined_mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE
            )

            for contour in contours:
                area = cv2.contourArea(contour)
                if area > 1500:
                    x, y, w, h = cv2.boundingRect(contour)
                    aspect_ratio = h / w if w > 0 else 0

                    if 1.3 < aspect_ratio < 2.8 and w > 40 and h > 80:
                        rect_area = w * h
                        fill_ratio = area / rect_area if rect_area > 0 else 0

                        if fill_ratio > 0.4:
                            confidence = min(0.8, fill_ratio * aspect_ratio * 0.3)
                            detections.append(([x, y, w, h], confidence))

            circles = cv2.HoughCircles(
                gray,
                cv2.HOUGH_GRADIENT,
                1,
                30,
                param1=50,
                param2=25,
                minRadius=6,
                maxRadius=20,
            )

            if circles is not None:
                circles = np.round(circles[0, :]).astype("int")
                for x, y, r in circles:
                    if 6 <= r <= 20:
                        roi_size = r * 8
                        roi_x1 = max(0, x - roi_size)
                        roi_y1 = max(0, y - roi_size)
                        roi_x2 = min(frame.shape[1], x + roi_size)
                        roi_y2 = min(frame.shape[0], y + roi_size)

                        roi_w = roi_x2 - roi_x1
                        roi_h = roi_y2 - roi_y1

                        if roi_w > 60 and roi_h > 120:
                            aspect_ratio = roi_h / roi_w if roi_w > 0 else 0
                            if 1.5 < aspect_ratio < 2.5:
                                confidence = 0.6
                                detections.append(
                                    ([roi_x1, roi_y1, roi_w, roi_h], confidence)
                                )

            return len(detections) > 0, detections

        except Exception as e:
            print(f"Detection error: {e}")
            return False, []

    def draw_detections(self, frame, detections, label="Phone", color=(0, 255, 0)):
        for detection in detections:
            box, conf = detection
            x, y, w, h = box
            cv2.rectangle(frame, (x, y), (x + w, y + h), color, 2)
            cv2.putText(
                frame,
                f"{label} {conf:.2f}",
                (x, y - 10),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.6,
                color,
                2,
            )
        return frame

    def combined_detection(self, frame):
        all_detections = []
        detection_methods = []

        if self.use_yolov8:
            yolov8_detected, yolov8_detections = self.detect_with_yolov8(frame)
            if yolov8_detected:
                all_detections.extend(yolov8_detections)
                detection_methods.append("YOLOv8")
        else:
            yolov4_detected, yolov4_detections = self.detect_with_yolov4(frame)
            if yolov4_detected:
                all_detections.extend(yolov4_detections)
                detection_methods.append("YOLOv4")

        enhanced_detected, enhanced_detections = self.detect_enhanced_patterns(frame)
        if enhanced_detected:
            all_detections.extend(enhanced_detections)
            detection_methods.append("Enhanced")

        total_detections = len(all_detections)
        confidence_scores = [det[1] for det in all_detections]
        avg_confidence = (
            sum(confidence_scores) / len(confidence_scores) if confidence_scores else 0
        )

        detection_confidence = min(1.0, avg_confidence * (1 + total_detections * 0.1))

        self.detection_history.append(detection_confidence > 0.3)
        if len(self.detection_history) > self.history_size:
            self.detection_history.pop(0)

        stable_detection = sum(self.detection_history) >= 2

        if stable_detection:
            self.send_alert(True)
        else:
            self.send_alert(False)

        return stable_detection, {
            "confidence": detection_confidence,
            "methods": detection_methods,
            "detections": all_detections,
            "count": total_detections,
        }

    def start_threads(self):
        self.camera_thread = threading.Thread(target=self.camera_loop, daemon=True)
        self.api_thread = threading.Thread(target=self.api_loop, daemon=True)
        if self.show_viewer:
            self.viewer_thread = threading.Thread(target=self.viewer_loop, daemon=True)
            self.viewer_thread.start()
        self.camera_thread.start()
        self.api_thread.start()
        print("Detection system started!")

    def camera_loop(self):
        self.current_frame = None
        self.current_detections = []

        while self.running:
            try:
                frame = self.camera.capture_array()
                if frame is not None:
                    detected, detection_info = self.combined_detection(frame)

                    self.current_frame = frame.copy()
                    self.current_detections = detection_info.get("detections", [])

                    if self.monitoring_enabled:
                        prev_state = self.phone_detected
                        self.phone_detected = detected

                        if self.phone_detected and not prev_state:
                            confidence = detection_info["confidence"]
                            print(f"PHONE DETECTED! Confidence: {confidence:.2f}")
                            self.last_detection_time = datetime.now()
                        elif not self.phone_detected and prev_state:
                            print("Phone no longer detected")

            except Exception as e:
                print(f"Error in camera loop: {e}")
            time.sleep(1 / DISPLAY_FPS)

    def viewer_loop(self):
        while self.running:
            try:
                if hasattr(self, "current_frame") and self.current_frame is not None:
                    display_frame = self.current_frame.copy()

                    if hasattr(self, "current_detections"):
                        display_frame = self.draw_detections(
                            display_frame, self.current_detections
                        )

                    status_text = f"Status: {'MONITORING' if self.monitoring_enabled else 'PAUSED'}"
                    phone_text = f"Phone: {'DETECTED' if self.phone_detected else 'NOT DETECTED'}"
                    count_text = f"Alerts: {self.detection_count}"

                    cv2.putText(
                        display_frame,
                        status_text,
                        (10, 30),
                        cv2.FONT_HERSHEY_SIMPLEX,
                        0.7,
                        (0, 255, 0),
                        2,
                    )
                    cv2.putText(
                        display_frame,
                        phone_text,
                        (10, 60),
                        cv2.FONT_HERSHEY_SIMPLEX,
                        0.7,
                        (0, 0, 255) if self.phone_detected else (0, 255, 0),
                        2,
                    )
                    cv2.putText(
                        display_frame,
                        count_text,
                        (10, 90),
                        cv2.FONT_HERSHEY_SIMPLEX,
                        0.7,
                        (255, 0, 0),
                        2,
                    )

                    cv2.imshow("Phone Detection View", display_frame)

                    key = cv2.waitKey(1) & 0xFF
                    if key == ord("q"):
                        self.quit_app()
                    elif key == ord(" "):
                        self.monitoring_enabled = not self.monitoring_enabled

            except Exception as e:
                print(f"Viewer error: {e}")
            time.sleep(1 / DISPLAY_FPS)

    def api_loop(self):
        import requests
        import time

        while True:
            try:
                response = requests.get(
                    "http://172.20.10.2:5000/api/phone-status", timeout=5
                )
                if response.status_code == 200:
                    data = response.json()
                    phone_detected = data.get("detected", False)
                    monitoring_enabled = data.get("enabled", True)

                    if phone_detected and monitoring_enabled:
                        self.buzzer.on()
                    else:
                        self.buzzer.off()
            except requests.exceptions.RequestException as e:
                print(f"Error in API loop: {e}")

            time.sleep(1)
            time.sleep(1)

    def send_alert(self, detected):
        url = "http://172.20.10.2:5000/api/phone-status"
        data = {"detected": detected}

        try:
            response = requests.post(url, json=data, timeout=5)
            if response.status_code == 200:
                print(f"Alert sent successfully: {data}")
            else:
                print(f"Failed to send alert: {response.status_code}")
        except requests.exceptions.RequestException as e:
            print(f"Error sending alert: {e}")
            print(f"API request failed: {e}")

    def quit_app(self):
        self.running = False
        if self.show_viewer:
            cv2.destroyAllWindows()
        if hasattr(self, "camera"):
            self.camera.stop()
        exit(0)


if __name__ == "__main__":
    try:
        detector = PhoneDetector()

        while detector.running:
            time.sleep(1)

    except KeyboardInterrupt:
        if "detector" in locals():
            detector.quit_app()
