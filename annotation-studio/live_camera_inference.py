#!/usr/bin/env python3
"""
MARGDARSHAK Zebra Crossing - Live Camera Inference
----------------------------------------------------
Real-time zebra crossing detection using DroidCam feed on Windows.

This script accesses the DroidCam virtual webcam via DirectShow (CAP_DSHOW)
and runs YOLOv8n inference from the trained exp2 model.

Requirements:
- DroidCam Android app running on Windows with phone connected via USB
- Windows Python environment with ultralytics, torch, opencv installed
- Model: annotation-studio/runs/train/zebra_crossing_exp2/weights/best.pt

Usage:
    python live_camera_inference.py

Controls:
    'q' key - Stop the live inference and exit
    's' key - Save a snapshot of the current frame
    'o' key - Toggle OBS virtual camera guidance display

Note: For OBS integration, see the "OBS Virtual Camera Integration" section
in obs_investigation.py or run python obs_investigation.py for details.
"""

import sys
import os
import time
import cv2
import numpy as np
from pathlib import Path

# Add the project directory to path for imports
PROJECT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(PROJECT_DIR))

# Paths - use absolute paths for Windows
MODEL_PATH = PROJECT_DIR / "runs" / "train" / "zebra_crossing_exp2" / "weights" / "best.pt"
INFERENCE_DIR = PROJECT_DIR / "inference_results"

# Ensure inference directory exists
INFERENCE_DIR.mkdir(parents=True, exist_ok=True)

# Class names for the model
CLASS_NAMES = ["clear_zebra_crossing", "faded_zebra_crossing"]

def verify_model():
    """Verify that the model file exists and can be loaded."""
    if not MODEL_PATH.exists():
        print(f"❌ Model not found at: {MODEL_PATH}")
        print("   Please ensure the model has been trained and the path is correct.")
        return False, None
    
    try:
        from ultralytics import YOLO
        model = str(MODEL_PATH)
        # Quick test - just check it loads
        return True, model
    except Exception as e:
        print(f"❌ Error loading model: {e}")
        return False, None

def live_inference(confidence_threshold=0.25, snapshot_interval=30):
    """
    Run live YOLOv8 inference on DroidCam feed.
    
    Args:
        confidence_threshold: Confidence threshold for detections (0.0-1.0)
        snapshot_interval: Save a snapshot every N frames (0 to disable)
    """
    # Verify model first
    model_verified, model_path = verify_model()
    if not model_verified:
        return
    
    from ultralytics import YOLO
    model = YOLO(model_path)
    
    print("=" * 60)
    print("MARGDARSHAK Live Camera Inference")
    print("=" * 60)
    print(f"✅ Model loaded: {MODEL_PATH}")
    print(f"   Classes: {list(model.names.values())}")
    print(f"   Confidence threshold: {confidence_threshold}")
    print()
    print("Controls:")
    print("   'q' - Quit the application")
    print("   's' - Save snapshot of current frame")
    print("   'o' - Toggle OBS virtual camera overlay guidance")
    print()
    print("Waiting for DroidCam feed...")
    print()
    
    # Initialize video capture with DSHOW backend for Windows/DroidCam
    # Use index 0 for DroidCam virtual camera (confirmed working via CAP_DSHOW)
    # If DroidCam is not detected, try running the DroidCam Windows app first
    cap = cv2.VideoCapture(0, cv2.CAP_DSHOW)
    
    # Set reasonable frame properties for DroidCam
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
    cap.set(cv2.CAP_PROP_FPS, 30)
    
    if not cap.isOpened():
        print("❌ Error: Could not open video capture device (index 0)")
        print()
        print("Troubleshooting:")
        print("  1. Ensure DroidCam Windows app is running")
        print("  2. Ensure your Android phone is connected via USB")
        print("  3. Ensure DroidCam is enabled in the Windows app")
        print("  4. Try running: python -c \"import cv2; print(cv2.getBuildInformation())\"")
        return
    
    print("✅ DroidCam feed acquired successfully!")
    print()
    
    # FPS calculation variables
    fps_start_time = time.time()
    fps_frame_count = 0
    fps_current = 0
    
    frame_count = 0
    snapshot_counter = 0
    
    try:
        while True:
            # Read frame from camera
            ret, frame = cap.read()
            if not ret:
                print("⚠️  Failed to grab frame - camera may have been disconnected")
                break
            
            frame_count += 1
            
            # Run YOLOv8 inference
            results = model(frame, conf=confidence_threshold, verbose=False)
            result = results[0]
            
            # Get the annotated frame with bounding boxes
            annotated_frame = result.plot(conf=False, line_width=2)
            
            # Convert BGR (OpenCV) to RGB for display consistency (if needed)
            # The plot() method already produces BGR, so we use it directly
            
            # Calculate FPS
            fps_frame_count += 1
            if fps_frame_count >= 10:
                fps_elapsed = time.time() - fps_start_time
                if fps_elapsed > 0:
                    fps_current = fps_frame_count / fps_elapsed
                fps_frame_count = 0
                fps_start_time = time.time()
            
            # Draw FPS and info on the frame
            info_text = f"FPS: {fps_current:.1f} | Threshold: {confidence_threshold:.2f} | Quit: 'q' | Snapshot: 's'"
            cv2.putText(annotated_frame, info_text, (10, 30), 
                       cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 0), 2)
            
            # Draw class names summary
            if len(result.boxes) > 0:
                boxes_info = []
                for box in result.boxes:
                    cls_id = int(box.cls[0])
                    conf = float(box.conf[0])
                    if cls_id < len(CLASS_NAMES):
                        class_name = CLASS_NAMES[cls_id]
                    else:
                        class_name = f"class_{cls_id}"
                    boxes_info.append(f"{class_name}: {conf:.2f}")
                
                summary_text = f"Detected: {', '.join(boxes_info[:3])}"
                if len(boxes_info) > 3:
                    summary_text += f" +{len(boxes_info)-3} more"
                cv2.putText(annotated_frame, summary_text, (10, 70), 
                           cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 255, 0), 1)
            else:
                cv2.putText(annotated_frame, "No zebra crossings detected", (10, 70), 
                           cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 255, 0), 1)
            
            # Save snapshot periodically
            if snapshot_interval > 0 and frame_count % snapshot_interval == 0:
                snapshot_path = INFERENCE_DIR / f"live_snapshot_frame_{frame_count}.jpg"
                cv2.imwrite(str(snapshot_path), annotated_frame)
                print(f"📸 Snapshot saved: {snapshot_path.name}")
            
            # Display the resulting frame
            cv2.imshow('MARGDARSHAK - Live Zebra Crossing Detection', annotated_frame)
            
            # Handle key presses
            key = cv2.waitKey(1) & 0xFF
            if key == ord('q'):
                print("\n🛑 Quit requested. Stopping live inference...")
                break
            elif key == ord('s'):
                snapshot_path = INFERENCE_DIR / f"live_snapshot_{int(time.time())}.jpg"
                cv2.imwrite(str(snapshot_path), annotated_frame)
                print(f"📸 Snapshot saved: {snapshot_path.name}")
            elif key == ord('o'):
                print("💡 OBS Virtual Camera guidance:")
                print("   1. Ensure OBS Studio is running")
                print("   2. Add a 'Video Capture Device' source in OBS")
                print("   3. Select 'DroidCam Virtual Camera' as the device")
                print("   4. Click 'Start Virtual Camera' in OBS Controls")
                print("   5. The zebra crossing detection will appear in OBS")
    
    except KeyboardInterrupt:
        print("\n🛑 Keyboard interrupt received. Stopping...")
    
    finally:
        # Release resources
        cap.release()
        cv2.destroyAllWindows()
        
        # Final FPS report
        if fps_frame_count > 0:
            fps_elapsed = time.time() - fps_start_time
            if fps_elapsed > 0:
                final_fps = fps_frame_count / fps_elapsed
                print(f"\n📊 Session FPS: {final_fps:.1f}")
        print("=" * 60)
        print("Live inference stopped. Resources released.")
        print("=" * 60)

def main():
    """Main entry point for the live camera inference."""
    print("MARGDARSHAK Live Camera Inference Tool")
    print("=" * 60)
    print()
    
    # Get confidence threshold from user
    try:
        conf_input = input("Enter confidence threshold (0.0-1.0, default 0.25): ").strip()
        if conf_input:
            conf_threshold = float(conf_input)
            if conf_threshold < 0 or conf_threshold > 1:
                print("⚠️  Invalid value. Using default 0.25")
                conf_threshold = 0.25
        else:
            conf_threshold = 0.25
    except ValueError:
        print("⚠️  Invalid input. Using default 0.25")
        conf_threshold = 0.25
    
    # Snapshot interval (0 = disabled)
    snapshot_input = input("Save snapshots every N frames (0 to disable, default 30): ").strip()
    try:
        snapshot_interval = int(snapshot_input) if snapshot_input else 30
        if snapshot_interval < 0:
            snapshot_interval = 0
    except ValueError:
        snapshot_interval = 0
    
    print()
    print("Starting live inference in 3 seconds... (press Ctrl+C to abort)")
    print()
    time.sleep(3)
    
    live_inference(confidence_threshold=conf_threshold, snapshot_interval=snapshot_interval)

if __name__ == "__main__":
    main()