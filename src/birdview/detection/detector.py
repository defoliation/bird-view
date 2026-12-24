"""CPU bird detection on a fixed-size input."""

import numpy as np

from birdview.core.inference import ort
from birdview.core.models import model_file
from birdview.detection.stay import Detection


class Detector:
    def __init__(self, models):
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = 4
        self.session = ort.InferenceSession(
            str(model_file(models, "bird.onnx")), opts, providers=["CPUExecutionProvider"]
        )

    def detect(self, frame):
        rgb = frame.reformat(width=768, height=432, format="rgb24").to_ndarray()
        data = np.full((448, 768, 3), 114, np.uint8)
        data[8:440] = rgb
        x = np.ascontiguousarray(data.transpose(2, 0, 1)[None], dtype=np.float32) / 255
        pred = self.session.run(None, {self.session.get_inputs()[0].name: x})[0][0]
        scores = pred[4 + 14]
        i = int(scores.argmax())
        return Detection(float(scores[i]), *map(float, pred[:4, i]))

    def score(self, frame):
        return self.detect(frame).score
