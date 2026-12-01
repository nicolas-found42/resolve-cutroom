"""A spatially uniform, shot-locked display-referred RGB transform."""

import numpy as np

LOOKS = ("Clean", "Warm print", "Cool dusk")
LUMA = np.array([0.2126, 0.7152, 0.0722], dtype=np.float32)


def measure(pixels):
    rgb = np.asarray(pixels, dtype=np.float32).reshape(-1, 3) / 255
    luma = rgb @ LUMA
    lo, mid, hi = np.percentile(luma, [3, 50, 97])
    # Protect high-key/low-key intent, with a smaller correction for flat shots.
    exposure = np.clip((0.45 - mid) * 0.34, -0.085, 0.085) * min(1.0, (hi - lo) * 3)
    spread = rgb.max(1) - rgb.min(1)
    neutrals = rgb[(spread < 0.12) & (luma > 0.20) & (luma < 0.80)]
    bias = np.zeros(3)
    if len(neutrals) > 0.09 * len(rgb):
        neutral = np.median(neutrals, axis=0)
        bias = np.clip(neutral.mean() - neutral, -0.04, 0.04) * 0.45
    return {"exposure": float(exposure), "balance": bias.tolist(), "median": float(mid)}


def transform(rgb, recipe, look="Clean", strength=1.0):
    rgb = np.asarray(rgb, dtype=np.float32)
    y = rgb @ LUMA
    midweight = (4 * y * (1 - y))[..., None]
    tone = rgb + midweight * (
        recipe["exposure"] + np.asarray(recipe["balance"], dtype=np.float32)
    )
    y2 = tone @ LUMA
    contrast = 0.085 if look == "Clean" else 0.15
    tone += (4 * y2 * (1 - y2) * (y2 - 0.5) * contrast)[..., None]
    if look != "Clean":
        tint = (
            [0.042, 0.008, -0.034] if look == "Warm print" else [-0.032, 0.004, 0.042]
        )
        tone += midweight * np.asarray(tint, dtype=np.float32)
        sat = 0.94 if look == "Warm print" else 0.91
        gray = (tone @ LUMA)[..., None]
        tone = gray + (tone - gray) * sat
    return np.clip(rgb + strength * (tone - rgb), 0, 1)


def write_cube(path, recipe, look, strength, size=33):
    ramp = np.linspace(0, 1, size, dtype=np.float32)
    b, g, r = np.meshgrid(ramp, ramp, ramp, indexing="ij")
    values = transform(np.stack([r, g, b], axis=-1), recipe, look, strength).reshape(
        -1, 3
    )
    with path.open("w", encoding="ascii", newline="\n") as f:
        f.write(f"LUT_3D_SIZE {size}\n")
        np.savetxt(f, values, fmt="%.6f")
