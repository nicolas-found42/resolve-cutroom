"""Reproduce prompt vectors using tokenizer.json and text_model_quantized.onnx from tools/model.py's revision."""

import argparse
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from cutroom.semantic import ASSETS, PROMPTS
from tokenizers import Tokenizer
import onnxruntime as ort
import numpy as np


def main():
    p = argparse.ArgumentParser()
    p.add_argument("model")
    p.add_argument("tokenizer")
    args = p.parse_args()
    tok = Tokenizer.from_file(args.tokenizer)
    session = ort.InferenceSession(args.model, providers=["CPUExecutionProvider"])
    anchors = []
    for prompts in PROMPTS.values():
        vectors = []
        for prompt in prompts:
            ids = np.array([tok.encode(prompt).ids], dtype=np.int64)
            feed = {"input_ids": ids, "attention_mask": np.ones_like(ids)}
            v = session.run(
                ["text_embeds"], {i.name: feed[i.name] for i in session.get_inputs()}
            )[0][0]
            vectors.append(v / np.linalg.norm(v))
        mean = np.mean(vectors, axis=0)
        anchors.append(mean / np.linalg.norm(mean))
    np.save(ASSETS / "prompts.npy", np.asarray(anchors, dtype=np.float32))


if __name__ == "__main__":
    main()
