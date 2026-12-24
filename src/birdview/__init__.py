"""Set the process privacy policy before any native inference libraries load."""

import os

# This must precede the ONNX Runtime import, including during model checks.
os.environ["ORT_DISABLE_TELEMETRY"] = "1"
