# Third-party software

Cutroom uses OpenAI CLIP ViT-B/32, converted to quantized ONNX by Xenova. The release kit includes the image encoder and normalized embedding vectors derived from the prompt strings in `cutroom/semantic.py`. The source repository keeps the vectors and the checksum-verified download recipe. The model retains its upstream MIT license, reproduced in `assets/CLIP-LICENSE.txt`. [Model revision](https://huggingface.co/Xenova/clip-vit-base-patch32/tree/6b7c523703ae26e39be4b03774966f8571c7f523) · [OpenAI CLIP](https://github.com/openai/CLIP)

The starter kit obtains Python and packages on the editor's computer at first launch. The upstream distributions carry their own license files. Dependencies include [PySide6 and Qt](https://doc.qt.io/qtforpython-6/licenses.html), [NumPy](https://numpy.org/doc/stable/license.html), [OpenCV](https://opencv.org/license/), [PyAV](https://github.com/PyAV-Org/PyAV), [FFmpeg](https://ffmpeg.org/legal.html), [ONNX Runtime](https://github.com/microsoft/onnxruntime) and [uv](https://github.com/astral-sh/uv). For the pinned wheels see `requirements.txt`.

DaVinci Resolve and Fusion are trademarks of Blackmagic Design. Blackmagic distributes and licenses Resolve separately. Reference footage belongs to its respective providers and is excluded from the release.
