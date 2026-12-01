# Cutroom for DaVinci Resolve

Turn a folder of rushes into editable B-roll, presentation and high-energy selects. Cutroom runs a visual AI model on your computer, marks exact source ranges, and builds a separate grade for each SDR range. A fast-moving cutaway can appear in both B-roll and High energy.

![Cutroom reviewing a seascape with the original frame on the left and a warm grade on the right](docs/workbench.png)

## Get started

1. **[Download the starter kit](https://github.com/nicolas-found42/resolve-cutroom/releases/latest/download/Cutroom-Starter-Kit.zip)** and extract the whole folder somewhere you’ll keep it. On Windows, use **Extract All**.
2. Double-click **Open Cutroom.command** on an Apple Silicon Mac, or **Open Cutroom.cmd** on Windows x64. The first launch needs internet to install Python and the pinned libraries into your user account. The kit includes the image model. Later sessions work offline. On macOS the dependency wheels require macOS 15 or newer. The launchers are unsigned. [Apple’s instructions for opening an app you trust](https://support.apple.com/guide/mac-help/open-a-mac-app-from-an-unidentified-developer-mh40616/mac)
3. Drop your footage folder onto the window. Select a range to see its frame, scrub through the shot, or filter for **B-roll**, **High energy**, **Subject movement**, **Camera movement**, **Presentation**, or **Review**. Use the **Motion cutoff** menu to broaden the search or isolate the strongest moves. Adjust a range’s role and High energy checkbox independently. Manual motion selections survive cutoff changes. Clear **Include** to leave a range out.
4. For color, enable **My footage is display-ready SDR**, choose **Clean**, **Warm print**, or **Cool dusk**, and set the strength. The right half of the preview shows exactly the transform written into the LUT. Leave grading off for camera log, HDR, or color-managed inputs that still need an input transform.
5. Click **Export to Resolve**. In Resolve, use **File → Import → Timeline** and select a generated `.fcpxml`. Start with **All selects** for a complete stringout or **High energy** for a movement pass. Enable automatic source import if Resolve offers it. Timelines refer to the original files and include source audio when present. Keep the source files available at the same paths, or relink them in the Media Pool.

## Use the grades

**Shot-specific automatic grade.** Each range has a stable shot ID, such as `S0004`. The matching 33³ RGB `.cube` in the export’s **LUTs** folder combines measured tonal balance with your chosen look. In Resolve, open **Project Settings → Color Management → Open LUT Folder**. Back in Cutroom choose **Install shot LUTs**, select that folder, then use **Update Lists** in Resolve. Apply the matching LUT to a serial node on the Color page. Its intended input and output are display-ready SDR RGB. In a managed workflow, check that the node receives the matching display-referred signal.

**Batch import.** After exporting, **Install import menu** installs a small per-user Lua script. Restart Resolve, open the destination project and choose **Workspace → Scripts → Cutroom - Import Latest**. It imports the latest export’s timelines and attempts to apply already-installed LUTs to the first node of newly imported shots with matching IDs. Re-running skips timelines with names already in the project. If Resolve changes a clip name or its scripting permissions prevent a grade from attaching, use the shot index and apply its LUT manually. The console reports LUT application failures when a named shot matches. Manual timeline import and Color page LUT selection are available independently.

**Native finishing effect.** Double-click **Cutroom-Trim.drfx** from the kit, confirm installation in Resolve, then find **Cutroom Trim** under **Effects** on the Edit page. Drag it onto a clip and use the Inspector to trim gain, midtones, contrast, saturation and mix. The defaults preserve the source image. The native effect is also available as a [separate download](https://github.com/nicolas-found42/resolve-cutroom/releases/latest/download/Cutroom-Trim.drfx).

## How to read the results

- **Editorial role** compares three sampled images per range against CLIP prompt groups for presenters, detail, environments, action, wildlife, and observational footage. Strong screen, title, or animation matches go to Review. Cutroom does not listen to dialogue. Treat a B-roll suggestion as a possible cutaway for the story you’re telling.
- **Movement** tracks features across frames and estimates the camera transform. The Subject and Camera values help distinguish movement inside the shot from a pan or tracking move. A fast pan can make a stationary subject high energy. Tiny subjects, dark grain and violent camera shake can fool the tracker.
- **Ranges** start at estimated hard cuts and are limited to roughly five seconds so peaks inside long takes are discoverable. Flashes, dissolves and very short edits can affect boundaries. Mixed frame rates export into separate timelines per rate, preserving each source trim on its own grid. VFR clips show a sync warning. Check phone and screen-recording edits against the original.
- **Color** uses one fixed correction for a range, with a restrained midtone adjustment and a neutral-pixel check for cast correction. Tagged HDR, log and wide-gamut sources skip LUT export. Cameras can leave their metadata blank or incorrect. Confirm the actual clip and working space before turning on SDR grading.
- **Format support** depends on the bundled decoder libraries and what your Resolve edition can import. Files that fail to decode are reported individually. Camera RAW workflows should use appropriate SDR proxies for analysis and grading. Review work is held in memory until export.

## Source and verification

Use Python 3.12. Install `requirements.txt`, run `python tools/model.py`, then `python run_cutroom.py`. The source build reads the same pinned encoder as the release. To rebuild the published kit, run `python tools/release.py`. For headless checks, install pytest and run `python -m pytest -q` and `python tools/verify_app.py path/to/clip.mov`.

Read the [research and validation notes](docs/research.md) for the footage, timing, color and Resolve host test boundaries. The screenshot uses bellergy’s CC0 [aerial speedboat footage](https://commons.wikimedia.org/wiki/File:Aerial_Shot_Of_Sea_With_Speedboat.webm). [Licensing](THIRD_PARTY.md)
