# PBR Texture Atlas Generator

A desktop application built with Python and PySide6 that packs multiple PBR materials into **one atlas per channel** (Base Color, Normal, Roughness, Metallic), ensuring that **each material occupies exactly the same coordinates and dimensions across all atlases**.

## Screenshots

### Main Window

![PBR Atlas main window](assets/screenshots/main-window.png)

### Atlas Settings

![Atlas configuration](assets/screenshots/atlas-settings.png)

### Exported Atlas

![Exported PBR texture atlas](assets/screenshots/exported-atlas.png)

## Download

Pre-built Windows releases are available on the [GitHub Releases page](https://github.com/Grabthesky/PBR-Texture-Atlas-Generator/releases).

For Windows, you can choose between:

- **Windows Installer (`.exe`):** Standard installation with a setup wizard.
- **Portable Version (`.zip`):** No installation required. Extract the archive and run `PBRAtlasGenerator.exe`.

Both versions include everything needed to run the application. Python does not need to be installed.

## Installation and Running on Windows

Requirements: Python 3.10–3.13 (make sure to select "Add Python to PATH" when installing).

**Quick start:** Double-click `run.bat` (creates `.venv`, installs dependencies, and launches the app).

**Manual installation** (PowerShell or CMD, from the project folder):

```bat
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python main.py
```

You can also pass images or folders as arguments: `python main.py test_textures`.

### Automated Tests

Double-click `run_tests.bat`, or run:

```bat
pip install -r requirements-dev.txt
python -m pytest -v
```

(202 tests; GUI tests use Qt in `offscreen` mode and do not open windows.)

## Quick Start

1. Select `File → Load sample test materials` (or drag the `test_textures` folder onto the window).
2. Check the **Materials** tree: each material is listed with its 4 channels, thumbnails, and dimensions.
3. **Custom channels:** Click **Channels…** (or `File → Manage channels…`) to add channels such as Ambient Occlusion, Alpha/Opacity, Height, Emissive, or Specular (presets are available), or define your own with a name, file suffix, detection keywords, default value, and unused-area color. When a channel is added, previously "Unassigned" images matching its keywords are automatically assigned. Each new channel gets its own atlas with **exactly the same layout** and undergoes the same verification checks.

   To edit a channel (keywords, default value, etc.), double-click it or use *Edit selected…*. Already assigned images are preserved, while images waiting in "Unassigned" are re-detected. Base channels retain their names and suffixes, but you can change their keywords. Only custom channels can be deleted (their images are moved to "Unassigned"). Every channel containing images (or a custom channel) gets its own tab in the preview as soon as it exists, marked "not generated" until you click *Generate atlases*.

4. **Groups (materials that must stay together):** Select two or more materials in the tree (Ctrl+Shift+click) and click **Group selected…** (or `File → Group selected materials…`). Choose a name, direction (horizontal = side by side, vertical = stacked), alignment (start / center / end), and the order of the group members.

   The group is packed as **a single rigid block**, so its members always remain adjacent, regardless of how the other materials are arranged. Each member retains its padding and extrusion (gap between content areas = `2 × (padding + extrusion)`). A material can belong to only one group; renaming a material preserves its group.

   A block containing pieces of very different sizes may waste space and require a larger atlas: the report shows the unused space inside each block. **Edit group…** (or double-clicking the *Group* cell of a material, or right-clicking it) lets you change the name, direction, alignment, order, and add or remove members (by checking/unchecking them; materials from another group display "now in …" and are moved into this group when selected).

   The group retains its position in the list. **Ungroup** removes the group. In the preview, the block is outlined with a dashed white border, and the exported JSON includes the groups.

5. If any file was assigned incorrectly, fix it in the **Imported images** table using the *Material* and *Channel* combo boxes.
6. Choose the atlas width and height (or *Auto*), padding, extrusion, and heuristic, then click **Generate atlases**.
7. The preview has **one tab per channel** (base and custom), displaying "(not generated)" until its atlas has been generated, and showing a warning if that channel has no assigned images. Switching between channel tabs preserves zoom and pan, making it easy to check whether anything has shifted. The checkboxes overlay each material's regions and *slots* (the area including padding and extrusion). Mouse wheel = zoom; drag = pan.
8. The report at the bottom displays the 7 verification checks performed after each generation.
9. **Export PNG…** writes `<name>_<Suffix>.png` for each channel (`_BaseColor`, `_Normal`, `_Roughness`, `_Metallic`, and custom channels, e.g. `_AmbientOcclusion`), plus `<name>.json` containing the coordinates and UVs of each material.

### Channel Detection by Filename

The channel keyword must be the last significant word in the filename:

- Base Color: `BaseColor`, `Base_Color`, `Albedo`, `Diffuse`, `Color`, `BC`
- Normal: `Normal`, `Nrm`, `NormalGL`
- Roughness: `Roughness`, `Rough`
- Metallic: `Metallic`, `Metalness`, `Metal`
- Custom channels: their configured keywords (e.g. `AO`, `Ambient_Occlusion`, `Opacity`).

If two channels share a keyword, the oldest one takes precedence. Trailing terms such as `map`, `gl`, `dx`, `2K`, and `16bit` are ignored. For example, `Rock_Normal_GL_2K.png` is detected as material `Rock_2K`, channel Normal.

## Building the Windows Executable and Installer

The executable (`PBRAtlasGenerator.exe`) can only be built **on Windows**. Everything is prepared to build it with a single command:

1. Install **Python 3.10–3.13** (with *Add Python to PATH*) and, for the installer, **Inno Setup 6.3 or later** (jrsoftware.org; optional: without it, the application folder and portable ZIP are still generated).
2. Double-click `build_windows.bat` (or run `build_windows.bat --skip-tests` to build faster). The script:
   - Runs the tests.
   - Packages the application with PyInstaller (`pbr_atlas.spec`).
   - **Runs the packaged application's self-diagnostic test** (`PBRAtlasGenerator.exe --selftest`) and aborts if it fails.
   - Creates the portable ZIP.
   - Builds the installer.
3. Build outputs are placed in `dist\`:
   - `dist\PBRAtlasGenerator\PBRAtlasGenerator.exe` — the application in a folder (does not require Python).
   - `dist\PBRAtlasGenerator-<version>-portable.zip` — the compressed application folder, ready to use without installation.
   - `dist\installer\PBRAtlasGenerator-Setup-<version>.exe` — the installer.

**The installer** installs the application *for the current user only* by default (no administrator privileges required; you can choose "for all users" in the installer dialog). It creates a Start Menu shortcut, an optional desktop shortcut, and, if the corresponding checkbox is selected, **associates `.pbratlas` files**: double-clicking a project opens the application with that project (internally running `PBRAtlasGenerator.exe "path\to\project.pbratlas"`).

The application can be uninstalled from *Apps*, which also removes the file association. A new version installs over the previous one (the `.iss` `AppId` is fixed: do not change it). The version is read from `pbr_atlas/__init__.py` (`__version__`) and propagated to the executable, installer filename, and *Help → About*.

### Useful Details

- The packaged application **has no console**: any unexpected error is displayed in a dialog with details and saved to `%APPDATA%\PBRAtlasGenerator\error.log` (`Help → Open settings folder` opens that folder). If something goes wrong, this is the file to send.
- `PBRAtlasGenerator.exe --selftest` checks an installation in about 2 seconds (importing, packing, verifying, exporting, saving/opening a project, window, and threads) without touching your settings. It writes `selftest.log` and returns 0 if everything passes.
- The executable **is not digitally signed**: Windows SmartScreen may display "Windows protected your PC" the first time you run it (*More info → Run anyway*). Signing it requires a paid code-signing certificate. UPX is not used, to reduce antivirus false positives.
- Size: PySide6 is quite large. In the Linux test, the application folder takes about 240 MB and 146 MB compressed; on Windows it is usually somewhat smaller.
- Preferences (`settings.json`) and projects are not affected by reinstalling or uninstalling the application.

## What Is Saved and Where

- **Preferences (automatic):** when the app closes (and when channels are changed or atlases are generated), it saves **channels** (custom channels and edited keywords/colors for base channels), **atlas settings** (size, padding, extrusion, heuristic), the **export name**, and the window size and position. These settings are automatically loaded when the app starts.

  File: `%APPDATA%\PBRAtlasGenerator\settings.json` on Windows. If the file is corrupted, it is renamed to `settings.json.bad` and the app starts with default values (it never crashes because of this).

- **Projects (explicit, `File → Save project`, `Ctrl+S`):** a `.pbratlas` file containing the imported **images**, each image's **material and channel assignment** (including your manual corrections), **groups**, atlas settings, export name, and the custom channels it uses.

  Pixel data is not saved, only file paths: paths are stored relative to the project (so you can move the project and its textures together), with the absolute path as a fallback.

  `File` menu: *New project*, *Open project…* (`Ctrl+Shift+P`), *Save project* (`Ctrl+S`), *Save project as…*.

- Opening a project replaces the currently loaded materials. If files are missing or a group cannot be restored, a warning is shown and the remaining content is loaded. Your channels are never overwritten: project channels are only added if they do not already exist.
- Groups are stored in the project rather than in preferences because they depend on the specific materials you have imported.
- **Unsaved changes warning:** when closing the app, starting a new project, or opening another one, if there are unsaved changes (imported materials, assignments, groups, settings, or export name), a *Save / Discard / Cancel* dialog appears with a **"Don't remind me again"** checkbox.

  The window title displays `*` while there are unsaved changes. The checkbox is only remembered if you choose Save or Discard (Cancel does not apply it). Once enabled, the app stops asking and closes without saving. You can re-enable the warning at any time using `File → Warn about unsaved changes`. No warning is shown if there is nothing to lose (for example, an empty window with no project).

- **Recent projects:** `File → Open recent` (up to 10, most recent first; the list is saved between sessions). Files that no longer exist are disabled and marked "not found"; `Clear list` empties the list.
- **Opening a project externally:** `python main.py project.pbratlas` (or drag the file onto `run.bat`) opens the project; any additional arguments are imported as images or folders. This is what double-clicking will do once the `.pbratlas` extension is associated by the Windows installer.

## How Packing Works

1. **One material = one rectangle.** The material size is taken from its Base Color map (or the largest map if there is no Base Color). If another channel has a different resolution, it is resized to match (with a warning), so *all maps belonging to a material always have the same dimensions*.
2. **Margin.** Each material reserves a *slot* of `(w + 2m) × (h + 2m)`, where `m = padding + extrusion`. Inside the slot: padding (background) → extrusion (replicated edge pixels) → original content.
3. **MaxRects (no rotation).** The algorithm maintains a list of *maximal free rectangles*. Slots are sorted by longest side (descending), area, and name (deterministic result, independent of import order). Each slot is placed in the best-scoring free space using one of four heuristics: Best Short Side Fit, Best Long Side Fit, Best Area Fit, or Bottom-Left, positioned at the free rectangle's top-left corner. Each free rectangle overlapping the slot is then split into up to 4 maximal rectangles, and rectangles contained within others are removed.
4. **Automatic size.** Power-of-two sizes (up to 8192) are tested in increasing order of area. All 4 heuristics are tried for each size, and the one with the least wasted space is selected. With a fixed size, an error is reported if everything does not fit (nothing is silently scaled or cropped).
5. **One layout for all channels.** Packing is performed **once**, using only the material sizes. The resulting `Layout` (name → `slot` and `rect`) is the single source of coordinates; every channel is rendered using that same layout. If a material does not have a particular channel, its region is filled with a neutral value (flat Normal, Roughness 1, Metallic 0, gray Base Color) so the other channels remain aligned.
6. **Groups.** A group becomes a composite rectangle (the sum of its members' slots along its direction × the largest slot across the other dimension), which MaxRects places as a single item. It is then distributed among its members according to their alignment. Adjacency is a property of the block, not a coincidence of the packing algorithm.
7. **Independent verification** (`core/verification.py`) runs after every generation: all atlases have the same dimensions, all maps have the same region dimensions, there are no overlaps or regions outside the atlas, content is pixel-identical in every channel, padding and extrusion are exact, nothing is written outside the slots, and group members remain adjacent and aligned.

## Tests (`tests/` folder)

| Requirement | Test |
|---|---|
| Same coordinates across all channels | `test_each_material_occupies_the_same_coordinates_in_all_channels` (comparison + independent search for the map inside the atlas) |
| Same region dimensions | `test_all_maps_have_the_same_region_dimensions` |
| No overlaps | `test_no_material_overlaps_another` (geometric and pixel-property checks) |
| Padding/extrusion do not alter coordinates | `test_padding_and_extrusion_do_not_alter_original_coordinates` (5 combinations) and `test_extrusion_changes_only_pixels_outside_the_content_regions` |
| No information loss | `test_materials_lose_no_information` (against original PNGs read with PIL) and `test_export.py` (PNG round trip) |
| The verifier detects errors | `test_verifier_detects_a_one_pixel_shift`, `test_verifier_detects_a_dimension_mismatch` |
| Packer | `test_packer.py` (4 heuristics × 5 random seeds, perfect fit, determinism, etc.) |
| Groups | `test_groups.py` (group editing, adjacency and alignment in all combinations, ordering, stability when adding materials, validation, broken-adjacency detection, library) and `test_gui_smoke.py` |
| Packaging | `test_packaging.py` (icon, executable version, `.spec`, `.iss` and `.pbratlas` association, build script, error logging, self-diagnostic test) |
| Persistence | `test_persistence.py` (preferences, projects, corrupted or moved files, missing files) and `test_gui_smoke.py` (consecutive sessions, saving/opening projects, close warnings in all paths, recent projects, command line, tabs) |
| Custom channels | `test_channels.py` (registry, detection), `test_library.py` (reassignment when adding/removing channels), `test_atlas_sync.py` (AO + Alpha with the same layout, default fill, export) |
| Real GUI | `test_gui_smoke.py` (drop, combo boxes, generation, preview, export, custom channel, **multiple consecutive generations**) |

## Test Textures

`test_textures/` contains 4 materials × 4 maps with different resolutions (256×256, 320×192, 128×224, 200×120) and different patterns (checkerboard, stripes, rings, dots). Each map has different color/grayscale edges on each side and a label showing the material, channel, and dimensions.

Regenerate them with: `python generate_test_textures.py`.

## Project Structure

```text
main.py                      entry point
pbr_atlas/core/              no Qt dependencies
  channels.py                Channel, ChannelRegistry (base + custom channels), filename detection
  imageio.py / material.py   RGBA loading and Material (single size per material)
  library.py                 importing, manual assignment, conflicts
  packer.py                  MaxRects (Rect, heuristics, pack_rects)
  atlas.py                   plan_layout() + render_channel()/render_atlases()
  verification.py            synchronization checks
  export.py                  PNG + JSON
  persistence.py             preferences (%APPDATA%) and .pbratlas project files
pbr_atlas/crashlog.py        unexpected error logging (error.log) · selftest.py: self-diagnostic test
pbr_atlas/assets/            icon (icon.png / icon.ico; regenerated with generate_icon.py)
pbr_atlas.spec, packaging/   PyInstaller recipe and executable version generator
installer/                   Inno Setup script (installer and .pbratlas association)
build_windows.bat            builds everything (tests → exe → self-diagnostic → ZIP → installer)
  testdata.py                synthetic texture generator
pbr_atlas/ui/                PySide6: window, library panel, channel and group dialogs, settings, preview, background worker
tests/                       pytest

```

## Known Prototype Limitations

- Everything is processed at 8 bits per channel (a 16-bit PNG is reduced to 8 bits with a warning). Each 8192² RGBA atlas takes 256 MB of memory; 4 are held at once.
- No rectangle rotation (rotating would break normal maps); only one atlas is supported (no multiple pages).
- Padding is filled with the background color; extrusion replicates the edge pixel.
- The interface, code, and comments are in English.