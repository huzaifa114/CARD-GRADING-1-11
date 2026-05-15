import sys
import os

try:
    from ultralytics import YOLO
except ImportError:
    print("ultralytics not installed")
    sys.exit(1)

model_path = os.getenv("MODEL_WEIGHTS_PATH", "services/inference-worker/models/best.pt")

if not os.path.exists(model_path):
    print(f"Model not found at {model_path}")
    sys.exit(1)

try:
    model = YOLO(model_path)
    print(f"Model Task: {model.task}")
    print(f"Model Names: {model.names}")
    
    # Check for segmentation vs detection
    if model.task == 'segment':
        print("Capability: Segmentation")
    elif model.task == 'detect':
        print("Capability: Detection")
    else:
        print(f"Capability: Unknown ({model.task})")

except Exception as e:
    print(f"Error loading model: {e}")
    sys.exit(1)
