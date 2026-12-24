"""Only entry point for ONNX Runtime, shared by detection and recognition."""

import os

# The environment flag prevents 1DS startup. The API also covers other providers.
os.environ["ORT_DISABLE_TELEMETRY"] = "1"
import onnxruntime as ort

ort.disable_telemetry_events()
