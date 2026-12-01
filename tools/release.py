"""Assemble the downloadable starter kit from public source and the verified model."""

from pathlib import Path
import sys
import zipfile
import hashlib

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import model


def main():
    model.main()
    out = ROOT / "dist"
    out.mkdir(exist_ok=True)
    effect = out / "Cutroom-Trim.drfx"
    with zipfile.ZipFile(effect, "w", zipfile.ZIP_DEFLATED) as z:
        z.write(
            ROOT / "resolve/Cutroom Trim.setting",
            "Edit/Effects/Cutroom/Cutroom Trim.setting",
        )
    kit = out / "Cutroom-Starter-Kit.zip"
    files = [
        "README.md",
        "LICENSE",
        "THIRD_PARTY.md",
        "requirements.txt",
        "run_cutroom.py",
        "Open Cutroom.command",
        "Open Cutroom.cmd",
        "packaging/start-windows.ps1",
        "tools/model.py",
        "assets/CLIP-LICENSE.txt",
        "assets/prompts.npy",
        "assets/vision.onnx",
        "docs/workbench.png",
        "docs/research.md",
        "docs/corpus.json",
        "docs/corpus-results.csv",
    ]
    with zipfile.ZipFile(kit, "w", zipfile.ZIP_DEFLATED, compresslevel=4) as z:
        for f in files:
            z.write(ROOT / f, "Cutroom/" + f)
        for f in sorted((ROOT / "cutroom").glob("*.py")):
            z.write(f, "Cutroom/cutroom/" + f.name)
        z.write(effect, "Cutroom/" + effect.name)
    with (out / "SHA256SUMS.txt").open("w") as f:
        for p in [kit, effect]:
            with p.open("rb") as data:
                f.write(
                    f"{hashlib.file_digest(data, 'sha256').hexdigest()}  {p.name}\n"
                )
    print(kit)


if __name__ == "__main__":
    main()
