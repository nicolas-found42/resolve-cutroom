"""Fetch the pinned CLIP image encoder. Only needed for source builds."""

import hashlib
import os
from pathlib import Path
import urllib.request
import tempfile

REV = "6b7c523703ae26e39be4b03774966f8571c7f523"
BASE = f"https://huggingface.co/Xenova/clip-vit-base-patch32/resolve/{REV}/"
DEST = Path(__file__).resolve().parents[1] / "assets" / "vision.onnx"
SHA = "583fd1110a514667812fee7d684952aaf82a99b959760c8d7dca7e0ab9839299"


def main():
    if (
        DEST.exists()
        and hashlib.file_digest(DEST.open("rb"), "sha256").hexdigest() == SHA
    ):
        return
    DEST.parent.mkdir(exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=DEST.parent, delete=False) as f:
        tmp = Path(f.name)
    try:
        urllib.request.urlretrieve(BASE + "onnx/vision_model_quantized.onnx", tmp)
        with tmp.open("rb") as f:
            if hashlib.file_digest(f, "sha256").hexdigest() != SHA:
                raise ValueError("Image encoder download failed its SHA-256 check.")
        os.replace(tmp, DEST)
    finally:
        tmp.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
