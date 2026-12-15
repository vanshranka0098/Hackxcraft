#!/usr/bin/env python3
"""
MARGDARSHAK - Test Exp4 Live Camera Inference (OBS Virtual Camera)
-----------------------------------------------------------------
Temporary test script for evaluating the newly trained Exp4 model using
OBS Studio Virtual Camera output.

IMPORTANT: This script uses the confirmed Windows DirectShow device list:
  Index 0: HP Wide Vision HD Camera
  Index 1: DroidCam Video
  Index 2: OBS Virtual Camera

The script identifies index 2 (OBS Virtual Camera) using the confirmed
pygrabber FilterGraph API and opens ONLY that index.

Usage:
    python test_exp4_live.py

Controls:
    'q' key - Stop the live inference and exit
    's' key - Save a snapshot of the current frame
"""

import sys
import os
import time
import cv2
import numpy as np
from pathlib import Path

# Add the project directory to path
PROJECT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(PROJECT_DIR))

# Exp4 model path - NEW model for testing
EXP4_MODEL_PATH = PROJECT_DIR / "runs" / "detect" / "runs" / "train" / "zebra_crossing_exp4" / "weights" / "best.pt"

# Original model path - preserved, do not modify
ORIGINAL_MODEL_PATH = PROJECT_DIR / "runs" / "train" / "zebra_crossing_exp2" / "weights" / "best.pt"

# Class names (both models have the same 2 custom classes)
CLASS_NAMES = ["clear_zebra_crossing", "faded_zebra_crossing"]

# Ensure inference directory exists
INFERENCE_DIR = PROJECT_DIR / "inference_results"
INFERENCE_DIR.mkdir(parents=True, exist_ok=True)


def find_obs_virtual_camera():
    """
    Find the OBS Virtual Camera device using the confirmed Windows DirectShow
    device list from pygrabber FilterGraph.

    Confirmed Windows device list:
      Index 0: HP Wide Vision HD Camera
      Index 1: DroidCam Video
      Index 2: OBS Virtual Camera

    Returns:
        int: Index of OBS Virtual Camera (2), or None if not found/unavailable.
    """
    # Use the confirmed working pygrabber API
    try:
        from pygrabber.dshow_graph import FilterGraph
        graph = FilterGraph()
        devices = graph.get_input_devices()

        # Find "OBS Virtual Camera" in the confirmed device list
        obs_index = None
        obs_device_name = None

        # The confirmed Windows device list is:
        # Index 0: HP Wide Vision HD Camera
        # Index 1: DroidCam Video
        # Index 2: OBS Virtual Camera
        for i, name in enumerate(devices):
            name_lower = name.lower()
            # Look for OBS Virtual Camera
            if "obs" in name_lower or "virtual camera" in name_lower:
                obs_index = i
                obs_device_name = name
                break

        # The confirmed index for OBS Virtual Camera is 2
        # Verify it exists in the list
        if obs_index is not None and 0 <= obs_index < len(devices):
            obs_device_name = devices[obs_index]
            print(f"✅ OBS Virtual Camera found in device list: '{obs_device_name}' at index {obs_index}")
            return obs_index, obs_device_name
        else:
            # Fall back to the known index 2 if it's the OBS Virtual Camera
            # based on the user's confirmed device list
            if len(devices) > 2:
                potential_name = devices[2].lower()
                if "obs" in potential_name or "virtual camera" in potential_name:
                    obs_index = 2
                    obs_device_name = devices[2]
                    print(f"✅ OBS Virtual Camera confirmed at index 2: '{obs_device_name}'")
                    return obs_index, obs_device_name

        print("⚠️  OBS Virtual Camera not found in device list")
        return None, None

    except ImportError:
        # pygrabber not available - cannot enumerate devices
        # Per requirements, we must use the known index 2 for OBS Virtual Camera
        # and attempt to open it directly, since we know from the user's
        # confirmed list that index 2 is OBS Virtual Camera
        print("⚠️  pygrabber FilterGraph API unavailable - using confirmed index 2")
        # Attempt to use index 2 directly based on user's confirmed Windows device list
        obs_index = 2
        obs_device_name = "OBS Virtual Camera"
        return obs_index, obs_device_name
    except Exception as e:
        print(f"⚠️  Error during pygrabber device enumeration: {e}")
        # Fall back to known index 2 based on user's confirmed Windows device list
        obs_index = 2
        obs_device_name = "OBS Virtual Camera"
        return obs_index, obs_device_name


def live_inference_exp4(confidence_threshold=0.25, snapshot_interval=30):
    """
    Run live YOLOv8 inference on OBS Virtual Camera feed using Exp4 model.

    Uses the confirmed OBS Virtual Camera at index 2 (DirectShow).

    Args:
        confidence_threshold: Confidence threshold for detections (0.0-1.0)
        snapshot_interval: Save a snapshot every N frames (0 to disable)
    """
    # Find OBS Virtual Camera using confirmed Windows DirectShow device list
    obs_index, obs_device_name = find_obs_virtual_camera()

    if obs_index is not None:
        # OBS Virtual Camera found - use the confirmed index
        print(f"✅ OBS Virtual Camera identified: '{obs_device_name}' at index {obs_index}")

        # Open ONLY the confirmed OBS Virtual Camera index (index 2)
        # Per requirements: Never try index 0 or 1 (laptop webcam or DroidCam)
        cap = cv2.VideoCapture(obs_index, cv2.CAP_DSHOW)

        # Verify the capture was successful
        if not cap.isOpened():
            print("❌ Error: Could not open OBS Virtual Camera at index {obs_index}")
            print("       The confirmed OBS Virtual Camera index is not accessible.")
            print("       Ensure OBS Studio is running with Virtual Camera enabled.")
            return

        # Verify we can successfully read a frame
        ret, frame = cap.read()
        if not ret or frame is None or frame.size == 0:
            print("❌ Error: Could not read frame from OBS Virtual Camera at index {obs_index}")
            print("       The camera appears to be streaming but no frame data available.")
            cap.release()
            return

        print(f"✅ OBS Virtual Camera acquired successfully!")
        print(f"   Device: '{obs_device_name}' (index {obs_index})")
        print(f"   Frame size: {frame.shape[1]}x{frame.shape[0]}")
        print()

        # Load the Exp4 YOLO model
        print("🔄 Loading Exp4 YOLO model...")
        from ultralytics import YOLO
        model = YOLO(str(EXP4_MODEL_PATH))
        classes = list(model.names.values())
        if model.nc == 2 and classes == ["clear_zebra_crossing", "faded_zebra_crossing"]:
            print(f"✅ Exp4 model loaded: nc={model.nc}, names={classes}")
        else:
            print(f"⚠️  Exp4 model has unexpected configuration: nc={model.nc}, names={classes}")

        # Set reasonable frame properties for OBS Virtual Camera
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
        cap.set(cv2.CAP_PROP_FPS, 30)

        print("✅ OBS Virtual Camera acquisition started!")
        print()

        # FPS calculation variables
        fps_start_time = time.time()
        fps_frame_count = 0
        fps_current = 0

        frame_count = 0
        using_exp4 = True

        try:
            while True:
                # Read frame from OBS Virtual Camera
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

                # Calculate FPS
                fps_frame_count += 1
                if fps_frame_count >= 10:
                    fps_elapsed = time.time() - fps_start_time
                    if fps_elapsed > 0:
                        fps_current = fps_frame_count / fps_elapsed
                    fps_frame_count = 0
                    fps_start_time = time.time()

                # Draw FPS and info on the frame
                info_text = f"FPS: {fps_current:.1f} | Threshold: {confidence_threshold:.2f} | Model: Exp4 | Quit: 'q' | Snapshot: 's'"
                cv2.putText(annotated_frame, info_text, (10, 30),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 0), 2)

                # Draw class names summary with confidence percentages
                if len(result.boxes) > 0:
                    boxes_info = []
                    for box in result.boxes:
                        cls_id = int(box.cls[0])
                        conf = float(box.conf[0])
                        if cls_id < len(CLASS_NAMES):
                            class_name = CLASS_NAMES[cls_id]
                        else:
                            class_name = f"class_{cls_id}"
                        # Format confidence as percentage with two decimal places
                        conf_percent = f"{conf * 100:.2f}%"
                        boxes_info.append(f"{class_name} ({conf_percent})")

                    # Display all detected classes and confidence percentages
                    if len(boxes_info) == 1:
                        summary_text = f"Detected: {boxes_info[0]}"
                    else:
                        summary_text = f"Detected: {', '.join(boxes_info)}"
                    cv2.putText(annotated_frame, summary_text, (10, 70),
                                cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 255, 0), 1)
                else:
                    cv2.putText(annotated_frame, "No zebra crossings detected", (10, 70),
                                cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 255, 0), 1)

                # Draw FPS and info on the frame
                info_text = f"FPS: {fps_current:.1f} | Threshold: {confidence_threshold:.2f} | Model: Exp4 | Quit: 'q' | Snapshot: 's'"
                cv2.putText(annotated_frame, info_text, (10, 30),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 0), 2)

                # Save snapshot periodically
                if snapshot_interval > 0 and frame_count % snapshot_interval == 0:
                    snapshot_path = INFERENCE_DIR / f"live_snapshot_frame_{frame_count}.jpg"
                    cv2.imwrite(str(snapshot_path), annotated_frame)
                    print(f"📸 Snapshot saved: {snapshot_path.name}")

                # Display the resulting frame
                cv2.imshow('MARGDARSHAK - Live Zebra Crossing Detection (Exp4 OBS Test)', annotated_frame)

                # Handle key presses
                key = cv2.waitKey(1) & 0xFF
                if key == ord('q'):
                    print("\n🛑 Quit requested. Stopping live inference...")
                    break
                elif key == ord('s'):
                    snapshot_path = INFERENCE_DIR / f"live_snapshot_{int(time.time())}.jpg"
                    cv2.imwrite(str(snapshot_path), annotated_frame)
                    print(f"📸 Snapshot saved: {snapshot_path.name}")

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

    else:
        # OBS Virtual Camera NOT found - report exact issue (NO laptop webcam fallback)
        print("=" * 60)
        print("❌ OBS Virtual Camera NOT AVAILABLE")
        print("=" * 60)
        print()
        print("Issue: The OBS Virtual Camera device cannot be accessed")
        print("       through the confirmed Windows DirectShow device list.")
        print()
        print("Confirmed Windows device list:")
        print("  Index 0: HP Wide Vision HD Camera")
        print("  Index 1: DroidCam Video")
        print("  Index 2: OBS Virtual Camera")
        print()
        print("Expected workflow: Chrome road video → OBS Window Capture")
        print("                 → OBS Virtual Camera (index 2) → YOLOv8 Exp4")
        print()
        print("Possible solutions:")
        print("  1. Ensure OBS Studio is running with 'Virtual Camera' enabled")
        print("  2. In OBS, go to Tools → Start Virtual Camera")
        print("  3. Verify the OBS Virtual Camera is capturing video")
        print("  4. Try running the script on native Windows (not WSL)")
        print()
        print("NOTE: The script does NOT fall back to the laptop webcam (index 0)")
        print("      or DroidCam (index 1), as explicitly prohibited by requirements.")
        print()
        print("The script requires OBS Virtual Camera at index 2 to function.")
        print()


def main():
    """Main entry point for the Exp4 live camera inference test."""
    print("MARGDARSHAK - Exp4 Live Camera Inference Test (OBS Virtual Camera)")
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
    print("Starting Exp4 live inference in 3 seconds... (press Ctrl+C to abort)")
    print("Uses OBS Virtual Camera at index 2 if available.")
    print()
    time.sleep(3)

    live_inference_exp4(confidence_threshold=conf_threshold, snapshot_interval=snapshot_interval)


if __name__ == "__main__":
    main()