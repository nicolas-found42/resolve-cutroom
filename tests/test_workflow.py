"""Public-input regression tests, including real encode/decode and actual local CLIP."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from fractions import Fraction
import xml.etree.ElementTree as ET

import av
import numpy as np
from cutroom.analysis import analyze, Source, Shot
from cutroom.grade import measure, transform, write_cube
from cutroom.handoff import export, hdr, origin
from cutroom.semantic import Classifier


def fixture(path, rate=24, frames=72):
    gen = np.random.default_rng(43)
    a = gen.integers(0, 100, (54, 96, 3), dtype=np.uint8)
    b = gen.integers(135, 255, (54, 96, 3), dtype=np.uint8)
    with av.open(str(path), "w") as output:
        stream = output.add_stream("mpeg4", rate=rate)
        stream.width, stream.height, stream.pix_fmt = 96, 54, "yuv420p"
        for i in range(frames):
            pixels = a if i < 36 else b
            if i == 18:
                pixels = np.full_like(a, 255)
            for packet in stream.encode(
                av.VideoFrame.from_ndarray(pixels, format="rgb24")
            ):
                output.mux(packet)
        for packet in stream.encode():
            output.mux(packet)


def test_actual_decoder_and_model_roundtrip(tmp_path):
    video = tmp_path / "Day #2.mov"
    fixture(video)
    shots = analyze(video, Classifier())
    assert [(s.start, s.end) for s in shots] == [(0, 36), (36, 72)]
    assert all(s.role in {"B-roll", "Presentation", "Review"} for s in shots)
    assert shots[0].source.rate == 24 and not shots[0].source.vfr
    shots[0].role = "B-roll"
    shots[0].action = True
    shots[1].enabled = False
    bundle = export(tmp_path, shots, "Clean", 0.8, True)
    for name in ["All selects", "B-roll", "High energy"]:
        xml = ET.parse(bundle / (name + ".fcpxml"))
        assert xml.find(".//media-rep").get("src") == video.as_uri()
        clip = xml.find(".//asset-clip")
        assert clip.get("duration") == "3/2s" and clip.get("start") == "0s"
        assert clip.get("name").startswith("S0001")
    assert len(list((bundle / "LUTs").glob("*.cube"))) == 1


def test_grade_and_mixed_rate_tail(tmp_path):
    arr = np.array([[[0.1, 0.4, 0.8], [0.8, 0.2, 0.1]]], dtype=np.float32)
    grade = measure((arr * 255).astype("uint8"))
    np.testing.assert_allclose(transform(arr, grade, "Cool dusk", 0), arr)
    cube = tmp_path / "identity.cube"
    write_cube(cube, grade, "Clean", 0, 3)
    grid = np.loadtxt(cube, skiprows=1)
    np.testing.assert_allclose(
        grid[[0, 1, 3, 9, -1]],
        [[0, 0, 0], [0.5, 0, 0], [0, 0.5, 0], [0, 0, 0.5], [1, 1, 1]],
    )
    shots = []
    for rate, tc in [
        (Fraction(24000, 1001), "01:00:00:00"),
        (Fraction(60000, 1001), "01:01:00;04"),
    ]:
        source = Source(tmp_path / str(rate.numerator), rate, 320, 180, 2, tc, 100)
        if rate > 50:
            assert origin(source) == 219384
            source.unsafe_color = True
            assert hdr(source)
        shots.append(
            Shot(
                source,
                99,
                100,
                np.zeros((3, 3, 3), np.uint8),
                "Review",
                "Detail",
                5,
                5,
                False,
                grade,
            )
        )
    dest = export(tmp_path, shots, "Clean", 0.8, True)
    paths = list(dest.glob("All selects*.fcpxml"))
    assert len(paths) == 2
    for p in paths:
        xml = ET.parse(p)
        assert xml.find(".//asset-clip").get("duration") == xml.find(".//format").get(
            "frameDuration"
        )
    assert len(list((dest / "LUTs").glob("*.cube"))) == 1


def test_install_menu_and_grade_files(tmp_path, monkeypatch):
    from cutroom import handoff

    bundle = tmp_path / "Cutroom sample"
    (bundle / "LUTs").mkdir(parents=True)
    (bundle / "Import selects.lua").write_text("return true")
    (bundle / "LUTs" / "S0001 - Clean.cube").write_text("sample")
    monkeypatch.setattr(handoff, "scripts_dir", lambda: tmp_path / "Utility")
    assert handoff.install_bridge(bundle).read_text() == "return true"
    lut_root = tmp_path / "user LUTs"
    lut_root.mkdir()
    installed = handoff.install_luts(bundle, lut_root)
    assert (installed / "S0001 - Clean.cube").is_file()
