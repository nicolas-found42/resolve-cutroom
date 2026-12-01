"""Decode in presentation order and keep only a bounded working set of pictures."""

from collections import deque
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path

import av
import cv2
import numpy as np

from .grade import measure
from .semantic import classify


@dataclass
class Source:
    path: Path
    rate: Fraction
    width: int
    height: int
    channels: int
    timecode: str
    frames: int = 0
    transfer: int = 0
    primaries: int = 0
    vfr: bool = False
    unsafe_color: bool = False
    audio_sources: int = 0
    audio_rate: int = 0


@dataclass
class Shot:
    source: Source
    start: int
    end: int
    image: np.ndarray
    role: str
    motif: str
    energy: int
    camera: int
    action: bool
    grade: dict
    enabled: bool = True
    subject: int = 0
    preview_frame: int = 0


def movement(previous, current):
    pts = cv2.goodFeaturesToTrack(previous, 160, 0.012, 4)
    if pts is None or len(pts) < 7:
        return 0.0, 0.0
    nxt, status, _ = cv2.calcOpticalFlowPyrLK(
        previous, current, pts, None, winSize=(19, 19), maxLevel=2
    )
    back, valid, _ = cv2.calcOpticalFlowPyrLK(
        current, previous, nxt, None, winSize=(19, 19), maxLevel=2
    )
    error = np.linalg.norm((pts - back)[:, 0], axis=1)
    ok = status.ravel().astype(bool) & valid.ravel().astype(bool) & (error < 1.5)
    a, b = pts[ok, 0], nxt[ok, 0]
    if len(a) < 6:
        return 0.0, 0.0
    M, mask = cv2.estimateAffinePartial2D(
        a, b, method=cv2.RANSAC, ransacReprojThreshold=1.8
    )
    observed = b - a
    camera = 0.0
    residual = observed
    if M is not None and np.mean(mask) >= 0.55:
        predicted = a @ M[:, :2].T + M[:, 2] - a
        residual = observed - predicted
        camera = np.median(np.linalg.norm(predicted, axis=1))
    scale = max(previous.shape)
    return float(np.percentile(np.linalg.norm(residual, axis=1), 85) / scale), float(
        camera / scale
    )


def picture(frame):
    rotation = int(getattr(frame, "rotation", 0) or 0)
    w = min(448, frame.width)
    h = max(2, round(w * frame.height / frame.width))
    if h > 448:
        w, h = max(2, round(w * 448 / h)), 448
    kwargs = {}
    if (
        frame.colorspace == 2
        and frame.format.name.startswith(("yuv", "nv", "p01"))
        and (frame.width >= 1280 or frame.height >= 720)
    ):
        kwargs["src_colorspace"] = "ITU709"
    pic = frame.reformat(width=w, height=h, format="rgb24", **kwargs).to_ndarray()
    if rotation % 360 in (90, 180, 270):
        pic = np.ascontiguousarray(np.rot90(pic, (rotation // 90) % 4))
    return pic


def unsupported_color(transfer, primaries):
    return transfer in (8, 9, 10, 14, 15, 16, 17, 18, 256) or primaries in (
        9,
        10,
        11,
        12,
        256,
    )


def difference(a, b):
    change = float(cv2.absdiff(a, b).mean())
    correlation = cv2.compareHist(
        a.astype(np.float32).ravel(), b.astype(np.float32).ravel(), cv2.HISTCMP_CORREL
    )
    # OpenCV returns 1 even for two distinct constant images (undefined correlation).
    if a.std() < 1 or b.std() < 1:
        correlation = float(change < 4)
    return change, correlation


def with_boundaries(frames):
    """Buffer two frames to distinguish an edit from a returning flash."""
    pending = deque()
    history = deque(maxlen=15)
    prev = None
    ignore = 0

    def process():
        nonlocal prev, ignore
        frame, gray = pending.popleft()
        cut = False
        if prev is not None:
            delta, corr = difference(prev, gray)
            noise = np.median(history) if history else 0
            contrast = min(prev.std(), gray.std())
            candidate = delta > max(21, 4 * noise) and corr < 0.78
            candidate |= (
                corr < 0.22
                and delta > max(8, 4.5 * noise, 0.64 * contrast)
                and contrast >= 5
            )
            if ignore:
                ignore -= 1
            elif candidate:
                cut = True
                for step, (_, future) in enumerate(pending, 1):
                    bounce, similar = difference(prev, future)
                    if bounce < max(3, delta * 0.24) or similar > 0.94:
                        ignore, cut = step, False
                        break
            history.append(delta)
        prev = gray
        return frame, cut

    for frame in frames:
        small = frame.reformat(width=80, height=48, format="gray").to_ndarray()
        pending.append((frame, small))
        if len(pending) == 3:
            yield process()
    while pending:
        yield process()


def analyze(path, classifier, progress=lambda _: None, cancelled=lambda: False):
    shots = []
    with av.open(str(path)) as container:
        # attached_pic is a flag in the stream's disposition bit mask.
        stream = next(
            (v for v in container.streams.video if not (int(v.disposition) & 1024)),
            None,
        )
        if stream is None:
            raise ValueError("No video stream")
        stream.thread_type = "AUTO"
        rate = Fraction(
            stream.guessed_rate or stream.base_rate or stream.average_rate or 24
        )
        for expected in (
            Fraction(24000, 1001),
            Fraction(30000, 1001),
            Fraction(60000, 1001),
            Fraction(120000, 1001),
            24,
            25,
            30,
            48,
            50,
            60,
            100,
            120,
        ):
            if abs(float(rate) - float(expected)) < 0.008:
                rate = Fraction(expected)
                break
        audio = next(iter(container.streams.audio), None)
        tc = stream.metadata.get("timecode") or container.metadata.get("timecode") or ""
        source = Source(
            Path(path).resolve(),
            rate,
            stream.width,
            stream.height,
            sum(a.codec_context.channels for a in container.streams.audio),
            tc,
            transfer=int(stream.codec_context.color_trc),
            primaries=int(stream.codec_context.color_primaries),
        )
        source.audio_sources = len(container.streams.audio)
        source.audio_rate = audio.codec_context.sample_rate if audio else 0
        fps = float(rate)
        # Use presentation timestamps for source ranges when a phone records VFR.
        position = 0
        stride = max(1, round(fps / 5))
        prev_gray = None
        start = n = 0
        samples, flows = [], []
        first_ts = last_ts = None
        sample_pos = []
        last_cut = -1000

        def finish(end):
            nonlocal samples, flows, start, sample_pos
            if not samples or end <= start:
                return
            indices = sorted(
                set([len(samples) // 4, len(samples) // 2, 3 * len(samples) // 4])
            )
            pictures = [samples[i] for i in indices]
            if all(np.max(np.std(pic.reshape(-1, 3), axis=0)) < 3 for pic in pictures):
                role, motif = "Review", "Blank"
            else:
                role, motif, _ = classify([classifier.read(pic) for pic in pictures])
            subj, cam = np.percentile(flows or [(0.0, 0.0)], 75, axis=0)
            energy = int(np.clip(max(subj * 1300, cam * 700), 0, 100))
            camera = int(np.clip(cam * 700, 0, 100))
            recipe = measure(
                np.concatenate([p[::5, ::5].reshape(-1, 3) for p in pictures])
            )
            shots.append(
                Shot(
                    source,
                    start,
                    end,
                    samples[len(samples) // 2],
                    role,
                    motif,
                    energy,
                    camera,
                    energy >= 48,
                    recipe,
                )
            )
            shots[-1].subject = int(np.clip(subj * 1300, 0, 100))
            shots[-1].preview_frame = sample_pos[len(samples) // 2]
            start, samples, flows, sample_pos = end, [], [], []

        for frame, cut in with_boundaries(container.decode(stream)):
            if cancelled():
                raise InterruptedError("Analysis cancelled")
            source.unsafe_color |= unsupported_color(
                frame.color_trc, frame.color_primaries
            )
            if frame.pts is not None:
                ts = float(frame.pts * frame.time_base)
                if first_ts is None:
                    first_ts = ts
                position = max(position, round((ts - first_ts) * fps))
                if (
                    last_ts is not None and abs((ts - last_ts) * fps - 1) > 0.20
                ) or abs((ts - first_ts) * fps - n) > 0.8:
                    source.vfr = True
                last_ts = ts
            else:
                position = n
            if cut and position - last_cut >= max(2, round(0.12 * fps)):
                finish(position)
                last_cut, prev_gray = position, None
            if not samples or n % stride == 0:
                pic = picture(frame)
                gray = cv2.resize(
                    cv2.cvtColor(pic, cv2.COLOR_RGB2GRAY),
                    (200, max(12, round(200 * pic.shape[0] / pic.shape[1]))),
                )
                if prev_gray is not None:
                    flows.append(movement(prev_gray, gray))
                samples.append(pic)
                sample_pos.append(position)
                prev_gray = gray
            n += 1
            if n % max(1, round(2 * fps)) == 0:
                progress(f"{source.path.name}  ·  {n / fps:.0f}s")
            # Short ranges keep a movement burst inside a long take discoverable.
            if position + 1 - start >= round(5 * fps):
                finish(position + 1)
                prev_gray = None
        finish(position + 1)
        source.frames = position + 1
        if not shots:
            raise ValueError("The video contained no decodable frames")
    return shots
