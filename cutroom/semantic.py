"""Local CLIP zero-shot inference. Editorial role and motion are independent."""

from pathlib import Path
import sys

import cv2
import numpy as np
import onnxruntime as ort

ASSETS = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[1])) / "assets"
PROMPTS = {
    "Presentation": [
        "a video frame of a presenter speaking directly to the camera",
        "a seated interview with a person answering questions",
        "a close up of a vlogger narrating to the viewer",
    ],
    "Detail": [
        "a cinematic close-up cutaway of an object or hands doing a task",
        "an insert shot showing product details and textures",
        "a close up of food, machinery, or a prop",
    ],
    "Establishing": [
        "a wide establishing shot of a street, landscape or architecture",
        "a scenic cutaway of an environment",
        "an exterior view showing where the story takes place",
    ],
    "Action": [
        "a candid shot of an athlete or dancer in motion",
        "a moving vehicle or sports action shot",
        "people actively performing a physical task",
    ],
    "Wildlife": [
        "a nature documentary close-up of a wild animal, bird or insect",
        "wildlife in its natural habitat filmed for a documentary",
        "a macro video of a plant or insect",
    ],
    "Observational": [
        "a documentary cutaway of people working, shopping, or walking outdoors",
        "candid footage showing people interacting with their surroundings",
        "an observational scene of a craft, event or everyday activity",
    ],
    "Screen": [
        "a computer desktop screenshot of a software application with menus and a toolbar",
        "a screen recording of an app or website with an interface",
        "a screen capture of a computer with text panels and windows",
        "a video frame showing a computer or video game interface",
    ],
    "Graphics": [
        "a graphic title card with large text",
        "a still slide with words and small text",
        "an abstract animated motion graphic with shapes and colors",
    ],
    "Animation": [
        "a frame from an animated cartoon with drawings and colorful shapes",
        "a frame from a stylized 2D animated film",
        "an animated movie frame with stylized scenery",
    ],
}
MEAN = np.array([0.48145466, 0.4578275, 0.40821073], np.float32)
STD = np.array([0.26862954, 0.26130258, 0.27577711], np.float32)


class Classifier:
    def __init__(self):
        if not (ASSETS / "vision.onnx").is_file():
            raise RuntimeError(
                "Image encoder missing. Source installs must run python tools/model.py."
            )
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = 2
        self.model = ort.InferenceSession(
            str(ASSETS / "vision.onnx"),
            sess_options=opts,
            providers=["CPUExecutionProvider"],
        )
        self.anchors = np.load(ASSETS / "prompts.npy", allow_pickle=False)

    def read(self, rgb):
        h, w = rgb.shape[:2]
        side = min(h, w)
        x, y = (w - side) // 2, (h - side) // 2
        crop = cv2.resize(
            rgb[y : y + side, x : x + side], (224, 224), interpolation=cv2.INTER_CUBIC
        )
        pixels = ((crop.astype(np.float32) / 255 - MEAN) / STD).transpose(2, 0, 1)[None]
        v = self.model.run(["image_embeds"], {"pixel_values": pixels})[0][0]
        return self.anchors @ (v / max(1e-8, np.linalg.norm(v)))


def classify(similarities):
    scores = np.mean(similarities, axis=0)
    live_count = list(PROMPTS).index("Screen")
    if (
        len(scores) > live_count
        and max(scores[live_count:]) - max(scores[:live_count]) >= 0.020
    ):
        return (
            "Review",
            list(PROMPTS)[int(np.argmax(scores))],
            float(max(scores[live_count:]) - max(scores[:live_count])),
        )
    scores = scores[:live_count]
    order = np.argsort(scores)
    best, second = order[-1], order[-2]
    hint = list(PROMPTS)[best]
    # Decide editorial role by separation from the opposite role. Two different
    # cutaway motifs can tie without making the presenter comparison ambiguous.
    margin = float(max(scores[1:]) - scores[0])
    role = (
        "B-roll"
        if margin >= 0.020
        else "Presentation"
        if margin <= -0.020
        else "Review"
    )
    return role, hint, float(scores[best] - scores[second])
