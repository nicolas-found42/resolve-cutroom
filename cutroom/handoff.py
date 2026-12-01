"""Export frame-addressed FCPXML projects, Resolve import scripts, and shot LUTs."""

from collections import defaultdict
from datetime import datetime
from fractions import Fraction
from pathlib import Path
import csv
import os
import re
import shutil
import sys
import tempfile
import uuid
import xml.etree.ElementTree as ET

from .grade import write_cube
from .analysis import unsupported_color


def seconds(n):
    value = Fraction(n)
    return f"{value}s"


def origin(source):
    match = re.fullmatch(r"(\d\d):(\d\d):(\d\d)([:;])(\d\d)", source.timecode)
    if not match:
        return 0
    h, m, s, sep, f = match.groups()
    minutes = int(h) * 60 + int(m)
    nominal = round(source.rate)
    total = (minutes * 60 + int(s)) * nominal + int(f)
    if sep == ";" and source.rate in (Fraction(30000, 1001), Fraction(60000, 1001)):
        total -= (nominal // 15) * (minutes - minutes // 10)
    return total


def timeline(path, title, rows):
    root = ET.Element("fcpxml", version="1.9")
    res = ET.SubElement(root, "resources")
    formats, assets = {}, {}
    for _, shot in rows:
        s = shot.source
        k = (s.width, s.height, s.rate)
        if k not in formats:
            ref = formats[k] = f"r{len(res) + 1}"
            ET.SubElement(
                res,
                "format",
                id=ref,
                width=str(s.width),
                height=str(s.height),
                frameDuration=seconds(1 / s.rate),
            )
        if s.path not in assets:
            ref = assets[s.path] = f"r{len(res) + 1}"
            attrs = dict(
                id=ref,
                name=s.path.name,
                start=seconds(origin(s) / s.rate),
                duration=seconds(s.frames / s.rate),
                hasVideo="1",
                format=formats[k],
            )
            if s.channels:
                attrs.update(hasAudio="1", audioChannels=str(s.channels))
                if s.audio_sources:
                    attrs.update(
                        audioSources=str(s.audio_sources), audioRate=str(s.audio_rate)
                    )
            asset = ET.SubElement(res, "asset", attrs)
            ET.SubElement(
                asset, "media-rep", kind="original-media", src=s.path.as_uri()
            )
    event = ET.SubElement(ET.SubElement(root, "library"), "event", name="Cutroom")
    project = ET.SubElement(event, "project", name=title)
    seq = ET.SubElement(
        project,
        "sequence",
        format=next(iter(formats.values())),
        tcStart="0s",
        tcFormat="NDF",
    )
    spine = ET.SubElement(seq, "spine")
    rate = rows[0][1].source.rate
    elapsed = Fraction(0)
    cursor = 0
    for key, shot in rows:
        s = shot.source
        elapsed += (shot.end - shot.start) / s.rate
        end = max(cursor + 1, round(elapsed * rate))
        src_in = seconds((origin(s) + shot.start) / s.rate)
        clip = ET.SubElement(
            spine,
            "asset-clip",
            name=f"{key} · {s.path.stem}",
            ref=assets[s.path],
            offset=seconds(cursor / rate),
            start=src_in,
            duration=seconds((end - cursor) / rate),
            format=formats[s.width, s.height, s.rate],
        )
        ET.SubElement(
            clip,
            "marker",
            start=src_in,
            duration=seconds(1 / s.rate),
            value=f"{shot.role} | {shot.motif} | Motion {shot.energy}",
        )
        cursor = end
    seq.set("duration", seconds(cursor / rate))
    ET.indent(root)
    path.write_bytes(
        b'<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE fcpxml>\n'
        + ET.tostring(root, encoding="utf-8")
    )


def hdr(source):
    return source.unsafe_color or unsupported_color(source.transfer, source.primaries)


def lua_string(value):
    return (
        '"'
        + str(value)
        .replace("\\", "\\\\")
        .replace('"', '\\"')
        .replace("\n", "\\n")
        .replace("\r", "\\r")
        + '"'
    )


def scripts_dir():
    if sys.platform == "darwin":
        base = (
            Path.home()
            / "Library/Application Support/Blackmagic Design/DaVinci Resolve/Fusion"
        )
    elif os.name == "nt":
        base = (
            Path(os.environ["APPDATA"])
            / "Blackmagic Design/DaVinci Resolve/Support/Fusion"
        )
    else:
        base = Path.home() / ".local/share/DaVinciResolve/Fusion"
    return base / "Scripts/Utility"


def install_bridge(bundle):
    target = scripts_dir() / "Cutroom - Import Latest.lua"
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as f:
        tmp = Path(f.name)
    try:
        shutil.copyfile(bundle / "Import selects.lua", tmp)
        os.replace(tmp, target)
    finally:
        tmp.unlink(missing_ok=True)
    return target


def export(parent, shots, look, strength, sdr):
    included = [(f"S{i:04}", s) for i, s in enumerate(shots, 1) if s.enabled]
    if not included:
        raise ValueError("Include at least one range to export.")
    stamp = datetime.now().strftime("%Y-%m-%d %H%M%S") + "-" + uuid.uuid4().hex[:4]
    title = "Cutroom " + stamp
    dest = Path(parent) / title
    dest.parent.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(dir=dest.parent, prefix=".cutroom-"))
    try:
        groups = defaultdict(list)
        (stage / "LUTs").mkdir()
        with (stage / "Shot index.csv").open(
            "w", encoding="utf-8-sig", newline=""
        ) as f:
            writer = csv.writer(f)
            writer.writerow(
                [
                    "Shot",
                    "File",
                    "In frame",
                    "Out frame (exclusive)",
                    "FPS",
                    "Role",
                    "Motif",
                    "Motion",
                    "High energy",
                    "LUT",
                    "Timing",
                ]
            )
            for key, s in included:
                groups["All selects"].append((key, s))
                groups[s.role].append((key, s))
                if s.action:
                    groups["High energy"].append((key, s))
                lut = ""
                if sdr and strength > 0 and not hdr(s.source):
                    lut = f"{key} - {look}.cube"
                    write_cube(stage / "LUTs" / lut, s.grade, look, strength)
                writer.writerow(
                    [
                        key,
                        str(s.source.path),
                        s.start,
                        s.end,
                        str(s.source.rate),
                        s.role,
                        s.motif,
                        s.energy,
                        s.action,
                        lut,
                        "VFR - check sync" if s.source.vfr else "CFR",
                    ]
                )
        lines = [
            "local app = resolve or Resolve()",
            "local project = assert(app:GetProjectManager():GetCurrentProject(), 'Open a project first')",
            "local pool = project:GetMediaPool()",
            "local failed = {}",
            "local existing = {}",
            "local grades = {}",
            "for i=1,project:GetTimelineCount() do existing[project:GetTimelineByIndex(i):GetName()] = true end",
            "pcall(function() project:RefreshLUTList() end)",
        ]
        for lut in sorted((stage / "LUTs").glob("*.cube")):
            key = lut.name.split(" ", 1)[0]
            lines.append(
                "grades["
                + lua_string(key)
                + "] = "
                + lua_string(title + "/" + lut.name)
            )
        lines.extend(
            [
                "local function importSelects(path, title)",
                "  if existing[title] then print('Already imported: ' .. title) return end",
                "  local tl = pool:ImportTimelineFromFile(path, {timelineName=title})",
                "  if not tl then table.insert(failed,title) return end",
                "  for _,item in ipairs(tl:GetItemListInTrack('video',1) or {}) do",
                "    local key = string.match(item:GetName(), '^(S%d+) ')",
                "    if key and grades[key] then",
                "      local ok, applied = pcall(function() return item:GetNodeGraph():SetLUT(1, grades[key]) end)",
                "      if not (ok and applied) then print('LUT unavailable for ' .. key .. ': ' .. grades[key]) end",
                "    end",
                "  end",
                "end",
            ]
        )
        # Preserve every source trim exactly, including the last frame at EOF.
        # Source and timeline frame grids coincide within each exported project.
        exports = {}
        for name, group in groups.items():
            by_rate = defaultdict(list)
            for key, shot in group:
                by_rate[shot.source.rate].append((key, shot))
            for rate, rows in by_rate.items():
                label = (
                    name
                    if len(by_rate) == 1
                    else f"{name} - {float(rate):.3f} fps ({rate.numerator}-{rate.denominator})"
                )
                exports[label] = rows
        for name, rows in exports.items():
            file = name + ".fcpxml"
            timeline(stage / file, name + " · " + stamp, rows)
            lines.append(
                "importSelects("
                + lua_string(dest / file)
                + ", "
                + lua_string(name + " · " + stamp)
                + ")"
            )
        lines.append(
            'if #failed > 0 then error("Import failed for: " .. table.concat(failed, ", ")) end'
        )
        (stage / "Import selects.lua").write_text(
            "\n".join(lines) + "\n", encoding="utf-8"
        )
        os.rename(stage, dest)
    except BaseException:
        shutil.rmtree(stage, ignore_errors=True)
        raise
    return dest


def install_luts(bundle, root):
    """Publish one run as a single directory inside an editor-selected Resolve LUT root."""
    target = Path(root) / bundle.name
    if not any((bundle / "LUTs").glob("*.cube")):
        raise ValueError("This export contains no SDR LUTs.")
    if target.exists():
        raise FileExistsError(f"This LUT folder already exists: {target}")
    tmp = Path(tempfile.mkdtemp(dir=root, prefix=".cutroom-luts-"))
    try:
        shutil.copytree(bundle / "LUTs", tmp, dirs_exist_ok=True)
        os.rename(tmp, target)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return target
