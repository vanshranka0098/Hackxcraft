#!/usr/bin/env python3
"""
MARGDARSHAK Zebra Crossing Inference Tool
------------------------------------------
A simple visual interface for running inference with the trained YOLOv8 model.

Features:
- Image and video input support
- Bounding box visualization with class names and confidence scores
- Output saving to inference_results/
- Graceful error handling
- Works in WSL + Windows

Usage:
    python inference_tool.py

or run from WSL:
    cd /mnt/c/Users/vansh/Desktop/Margdarshak Vansh/annotation-studio
    python inference_tool.py
"""

import os
import sys
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from pathlib import Path
import cv2
import numpy as np

# Add the project directory to path
PROJECT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(PROJECT_DIR))

# Paths
MODEL_PATH = PROJECT_DIR / "runs" / "train" / "zebra_crossing_exp2" / "weights" / "best.pt"
INFERENCE_DIR = PROJECT_DIR / "inference_results"
CLASS_NAMES = ["clear_zebra_crossing", "faded_zebra_crossing"]  # Our trained class names (for reference)

# Ensure inference directory exists
INFERENCE_DIR.mkdir(parents=True, exist_ok=True)


def verify_model():
    """Verify that the model file exists and can be loaded."""
    if not MODEL_PATH.exists():
        return False, f"Model not found at: {MODEL_PATH}"
    
    try:
        from ultralytics import YOLO
        model = YOLO(str(MODEL_PATH))
        # Report model type
        if model.nc == 2:
            custom_names = list(model.names.values())
            return True, f"Custom 2-class model verified: {custom_names}"
        else:
            # Model has COCO classes (80 classes) - this is what we have
            coco_count = model.nc
            return True, f"COCO model verified ({coco_count} classes). Note: Custom zebra crossing classes not in head."
    except Exception as e:
        return False, f"Error loading model: {e}"


def get_class_name(model, cls_id):
    """Get class name from model, handling both custom and COCO classes."""
    if cls_id < len(model.names):
        return model.names[cls_id]
    return f"class_{cls_id}"


def run_inference_image(image_path, conf_threshold=0.25):
    """Run inference on a single image."""
    try:
        from ultralytics import YOLO
        
        # Load model
        model = YOLO(str(MODEL_PATH))
        
        # Get class name mapping
        class_names = [get_class_name(model, i) for i in range(model.nc)]
        
        # Run inference
        results = model(image_path, conf=conf_threshold, verbose=False)
        
        # Get the first (and only) result
        result = results[0]
        
        # Read the original image
        img = cv2.imread(str(image_path))
        if img is None:
            return False, "Could not read image file"
        
        # Get results
        boxes = result.boxes
        if len(boxes) == 0:
            # No detections - save original image
            output_path = INFERENCE_DIR / f"annotated_{Path(image_path).name}"
            cv2.imwrite(str(output_path), img)
            return True, f"No objects detected. Original image saved as: {output_path.name}"
        
        # Convert from BGR to RGB for display
        img_rgb = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
        
        # Draw bounding boxes
        for box in boxes:
            x1, y1, x2, y2 = map(int, box.xyxy[0])
            conf = float(box.conf[0]) if len(box.conf) > 0 else conf_threshold
            cls_id = int(box.cls[0])
            class_name = get_class_name(model, cls_id)
            
            # Draw rectangle
            color = (0, 255, 0)  # Green in BGR
            cv2.rectangle(img_rgb, (x1, y1), (x2, y2), color, 2)
            
            # Draw label
            label = f"{class_name}: {conf:.2f}"
            font = cv2.FONT_HERSHEY_SIMPLEX
            font_scale = 0.5
            thickness = 1
            (label_w, label_h), _ = cv2.getTextSize(label, font, font_scale, thickness)
            cv2.rectangle(img_rgb, (x1, y1 - label_h - 5), (x1 + label_w, y1), color, -1)
            cv2.putText(img_rgb, label, (x1, y1 - 5), font, font_scale, (255, 255, 255), thickness)
        
        # Save annotated image
        output_path = INFERENCE_DIR / f"annotated_{Path(image_path).name}"
        cv2.imwrite(str(output_path), cv2.cvtColor(img_rgb, cv2.COLOR_RGB2BGR))
        
        # Prepare summary text
        summary = f"Detected {len(boxes)} object(s) using model with {model.nc} classes\n"
        summary += f"Saved to: {output_path.name}\n"
        for box in boxes:
            cls_id = int(box.cls[0])
            conf = float(box.conf[0])
            class_name = get_class_name(model, cls_id)
            summary += f"  {class_name}: {conf:.2f}\n"
        
        return True, summary
        
    except Exception as e:
        return False, f"Error during inference: {e}"


def run_inference_video(video_path, conf_threshold=0.25, progress_callback=None):
    """Run inference on a video file."""
    try:
        from ultralytics import YOLO
        
        # Load model
        model = YOLO(str(MODEL_PATH))
        
        # Get class name mapping
        class_names = [get_class_name(model, i) for i in range(model.nc)]
        
        # Get video properties
        cap = cv2.VideoCapture(str(video_path))
        if not cap.isOpened():
            return False, "Could not open video file"
        
        width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        fps = cap.get(cv2.CAP_PROP_FPS)
        frame_count = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        
        # Output video path
        output_path = INFERENCE_DIR / f"annotated_{Path(video_path).name}"
        fourcc = cv2.VideoWriter_fourcc(*'mp4v')
        out = cv2.VideoWriter(str(output_path), fourcc, fps, (width, height))
        
        frame_num = 0
        while True:
            ret, frame = cap.read()
            if not ret:
                break
            
            frame_num += 1
            
            # Run inference on frame
            results = model(frame, conf=conf_threshold, verbose=False)
            result = results[0]
            boxes = result.boxes
            
            # Draw bounding boxes
            for box in boxes:
                x1, y1, x2, y2 = map(int, box.xyxy[0])
                cls_id = int(box.cls[0])
                conf = float(box.conf[0]) if len(box.conf) > 0 else conf_threshold
                class_name = get_class_name(model, cls_id)
                
                color = (0, 255, 0)
                cv2.rectangle(frame, (x1, y1), (x2, y2), color, 2)
                label = f"{class_name}: {conf:.2f}"
                font = cv2.FONT_HERSHEY_SIMPLEX
                cv2.putText(frame, label, (x1, y1 - 10), font, 0.5, (255, 255, 255), 1)
            
            # Write frame
            out.write(frame)
            
            if progress_callback:
                progress_callback(frame_num, frame_count)
        
        # Release resources
        cap.release()
        out.release()
        
        summary = f"Processed {frame_num} frames\n"
        summary += f"Saved to: {output_path.name}\n"
        return True, summary
        
    except Exception as e:
        return False, f"Error during video inference: {e}"


class InferenceTool:
    """Main application class for the inference tool."""
    
    def __init__(self, root):
        self.root = root
        self.root.title("MARGDARSHAK Zebra Crossing Inference Tool")
        self.root.geometry("600x500")
        self.root.resizable(True, True)
        
        # Verify model first
        self.model_verified, self.model_message = verify_model()
        
        # UI Setup
        self.setup_ui()
        
    def setup_ui(self):
        """Set up the user interface."""
        # Main frame
        main_frame = ttk.Frame(self.root, padding=10)
        main_frame.pack(fill=tk.BOTH, expand=True)
        
        # Status bar
        self.status_var = tk.StringVar()
        self.status_var.set("Ready")
        status_bar = ttk.Label(main_frame, textvariable=self.status_var, relief=tk.SUNKEN, anchor=tk.W)
        status_bar.pack(fill=tk.X, pady=(5, 0))
        
        # Model verification status
        ttk.Label(main_frame, text=f"Model: {self.model_message}", anchor=tk.W).pack(anchor=tk.W, pady=2)
        
        # Note about classes
        if "COCO" in self.model_message:
            ttk.Label(main_frame, text="Note: Model has COCO 80 classes. Detection results will show COCO class names.", 
                      foreground="blue", anchor=tk.W).pack(anchor=tk.W, pady=2)
        
        # Instructions
        ttk.Label(main_frame, text="Select input type:").pack(anchor=tk.W, pady=(5, 0))
        
        # Input type selection
        self.input_type = tk.StringVar(value="image")
        ttk.Radiobutton(main_frame, text="Image", variable=self.input_type, value="image").pack(anchor=tk.W)
        ttk.Radiobutton(main_frame, text="Video", variable=self.input_type, value="video").pack(anchor=tk.W)
        
        # File selection
        ttk.Label(main_frame, text="Input file:").pack(anchor=tk.W, pady=(10, 0))
        self.file_path_var = tk.StringVar()
        file_entry = ttk.Entry(main_frame, textvariable=self.file_path_var, width=50)
        file_entry.pack(fill=tk.X, pady=2)
        ttk.Button(main_frame, text="Browse...", command=self.browse_file).pack(anchor=tk.W, pady=2)
        
        # Confidence threshold
        ttk.Label(main_frame, text="Confidence threshold:").pack(anchor=tk.W, pady=(10, 0))
        self.conf_threshold = tk.DoubleVar(value=0.25)
        ttk.Scale(main_frame, from_=0.0, to=1.0, orient=tk.HORIZONTAL, 
                  variable=self.conf_threshold, length=200).pack(anchor=tk.W)
        
        # Run button
        ttk.Button(main_frame, text="Run Inference", command=self.run_inference, 
                   style="Accent.TButton").pack(fill=tk.X, pady=15)
        
        # Results area
        ttk.Label(main_frame, text="Results:").pack(anchor=tk.W, pady=(10, 0))
        self.results_text = tk.Text(main_frame, height=8, width=60, state=tk.DISABLED)
        self.results_text.pack(fill=tk.X, pady=2)
        
        # Output folder button
        ttk.Button(main_frame, text="Open Output Folder", command=self.open_output_folder).pack(anchor=tk.W, pady=2)
        
        # Initial status update
        self.update_status()
    
    def browse_file(self):
        """Open file browser for image or video."""
        input_type = self.input_type.get()
        if input_type == "image":
            filetypes = [("Image files", "*.jpg *.jpeg *.png *.bmp *.webp"),
                        ("All files", "*.*")]
        else:
            filetypes = [("Video files", "*.mp4 *.avi *.mov *.mkv *.webm"),
                        ("All files", "*.*")]
        
        filepath = filedialog.askopenfilename(filetypes=filetypes)
        if filepath:
            self.file_path_var.set(filepath)
    
    def update_status(self, message=None):
        """Update the status bar."""
        if message is not None:
            self.status_var.set(message)
        else:
            if self.model_verified:
                self.status_var.set("Model ready - select input and run inference")
            else:
                self.status_var.set(self.model_message)
    
    def log_result(self, text):
        """Add a result line to the results text area."""
        self.results_text.config(state=tk.NORMAL)
        self.results_text.insert(tk.END, text + "\n")
        self.results_text.config(state=tk.DISABLED)
        self.results_text.see(tk.END)
    
    def open_output_folder(self):
        """Open the inference results folder."""
        import subprocess
        import sys
        try:
            if sys.platform == "win32":
                os.startfile(str(INFERENCE_DIR))
            elif sys.platform == "darwin":
                subprocess.run(["open", str(INFERENCE_DIR)], check=True)
            else:
                subprocess.run(["xdg-open", str(INFERENCE_DIR)], check=True)
        except Exception as e:
            messagebox.showerror("Error", f"Could not open folder: {e}")
    
    def run_inference(self):
        """Run inference based on user selection."""
        input_type = self.input_type.get()
        filepath = self.file_path_var.get()
        conf = self.conf_threshold.get()
        
        if not filepath:
            messagebox.showerror("Error", "Please select an input file first.")
            return
        
        if not Path(filepath).exists():
            messagebox.showerror("Error", f"File not found: {filepath}")
            return
        
        # Clear previous results
        self.results_text.config(state=tk.NORMAL)
        self.results_text.delete(1.0, tk.END)
        self.results_text.config(state=tk.DISABLED)
        
        self.update_status(f"Running {input_type} inference...")
        self.root.update()
        
        success, message = False, ""
        
        if input_type == "image":
            success, message = run_inference_image(filepath, conf)
        elif input_type == "video":
            success, message = run_inference_video(filepath, conf)
        
        self.log_result(message)
        self.update_status("Inference complete" if success else "Inference failed")
        
        if success:
            messagebox.showinfo("Success", message)
        else:
            messagebox.showerror("Error", message)


def main():
    """Main entry point."""
    root = tk.Tk()
    app = InferenceTool(root)
    root.mainloop()


if __name__ == "__main__":
    main()