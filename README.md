<p align="center">
  <img src="assets/logo.png" alt="Afterburner Logo - Ultimate Free CorelDRAW Alternative with Corel Shortcuts" width="280">
</p>

<h1 align="center">Afterburner 🚀</h1>

<p align="center">
  <b>The Drop-In Bridge Turning Inkscape into the Ultimate Free CorelDRAW Alternative</b>
</p>

<p align="center">
  <a href="https://github.com/NeerajKinger-dev/Afterburner/blob/main/LICENSE"><img src="https://img.shields.io/badge/License-MIT-blue.svg" alt="License: MIT"></a>
  <img src="https://img.shields.io/badge/Version-v2.2--release-red.svg" alt="Version: v2.2">
  <img src="https://img.shields.io/badge/Platform-Linux%20%7C%20macOS%20%7C%20Windows-brightgreen.svg" alt="Platform: Linux | macOS | Windows">
  <img src="https://img.shields.io/badge/Inkscape-1.2%2B-orange.svg" alt="Inkscape 1.2+ Supported">
  <img src="https://img.shields.io/badge/CorelDRAW-Interop-purple.svg" alt="CorelDRAW Interop Suite">
</p>

---

## 📌 The Best Free Open Source CorelDRAW Alternative with Corel Shortcuts

Looking for **free vector software that feels like CorelDRAW** without breaking your workflow or muscle memory? 

**Afterburner v2.2** is an automated workspace engine and extension suite that instantly transforms **Inkscape** into the ultimate **free open source CorelDRAW alternative**. By injecting CorelDRAW-style keymappings, a 9-colour `CorelDRAW Classic` starter swatch strip, a **Multi-Page CorelDRAW (.cdr) Import Extension**, and a **CorelDRAW Compatible Export Extension**, Afterburner provides a zero-learning-curve transition for vector designers, illustrators, and print shops migrating to open-source software on **Linux**, **macOS**, and **Windows**.

---

## 📑 Table of Contents
- [Why Inkscape + Afterburner is the Ultimate Free CorelDRAW Alternative](#-why-inkscape--afterburner-is-the-ultimate-free-coreldraw-alternative)
- [Key Features](#-key-features)
- [CorelDRAW vs Inkscape Keybinding Comparison](#-coreldraw-vs-inkscape-keybinding-comparison)
- [Multi-Page CDR Importer Extension (v2.0)](#-multi-page-cdr-importer-extension-v20)
- [CorelDRAW Compatible Export Extension (v2.1)](#-coreldraw-compatible-export-extension-v21)
- [How to Make Inkscape Work Like CorelDRAW for Free](#-how-to-make-inkscape-work-like-coreldraw-for-free)
  - [Activating the CorelDRAW Palette Swatch](#-activating-the-coreldraw-palette-swatch)
  - [Requirements & Limitations](#-requirements--limitations)
- [Roadmap & Status](#-roadmap--implementation)
- [Frequently Asked Questions (FAQ)](#-frequently-asked-questions-faq)
- [License](#-license)

---

## 💡 Why Inkscape + Afterburner is the Ultimate Free CorelDRAW Alternative

Inkscape is the leading free, open-source vector graphics editor, but transitioning from CorelDRAW to Inkscape usually causes severe muscle-memory friction. **Afterburner acts as the drop-in bridge** to eliminate that barrier:

1. **Zero Muscle-Memory Breakage**: Keep using `Spacebar` for Pick tool, `F10` for Node editing, and `F5` for Freehand drawing.
2. **Seamless CorelDRAW Export Interop**: Export normalized PDF/EPS files that convert text to paths by default (Path strategy, `Ctrl+Q` equivalent) with 96 DPI / mm physical unit scaling calibration.
3. **Multi-Page CDR File Support**: Import multi-page `.cdr` files into native Inkscape 1.2+ multi-page document structures (`<inkscape:page>`).
4. **Right-Side Dialogs (Inkscape default)**: Inkscape 1.2+ already docks Layers, Objects, and Fill & Stroke dialogs on the right. Afterburner does not change dialog or docker layout.
5. **Starter Color Swatches**: A 9-colour `CorelDRAW Classic` palette (black, white and the Corel primaries) is added to Inkscape's palette menu. It is a small starter palette, not the full CorelDRAW palette.
6. **Safe Install & Uninstall**: The installer backs up every file it overwrites and can fully undo itself (see below).
7. **Cross-Platform & 100% Free**: Deploy across Ubuntu/Debian, macOS, and Windows 10/11 (macOS and Windows installers are not yet tested on real machines; see Requirements & Limitations).

---

## ⚡ Key Features

* 📤 **CorelDRAW Compatible Export Extension (v2.1)**: Converts text to vector paths by default (Path strategy; the Embed strategy keeps live text), calibrates viewBox physical units (mm/in), and exports multi-page PDF/EPS files optimized for opening in CorelDRAW.
* 📄 **Multi-Page CDR Import Extension (v2.0)**: Extracts multi-page `.cdr` files and injects pages into native Inkscape 1.2+ `<inkscape:page>` elements with offset coordinates and layer groups.
* 🎯 **CorelDRAW Keyboard Shortcuts**: Rebinds tool, zoom, and grouping keys to CorelDRAW hotkeys (Spacebar, F2/F3, F5, F6, F7, F10, Z, Ctrl+G, Ctrl+U) using Inkscape 1.2+ `gaction` keymaps. Verified on Inkscape 1.4 (Linux).
* 🎨 **CorelDRAW Classic Starter Palette**: Installs `CorelDRAW.gpl`, a 9-colour swatch strip named `CorelDRAW Classic`, into Inkscape's palette menu.
* 🤖 **Automated Multi-Platform Installer**: Auto-detects Inkscape installations across Linux (APT, Snap, Flatpak), macOS, and Windows.
* 🛟 **Backup & Uninstall**: Backs up any file it overwrites (including your own `keys/default.xml`), records what it installed in a manifest, and `--uninstall` / `-Uninstall` removes only those files and restores the backups.

---

## 📤 CorelDRAW Compatible Export Extension (v2.1)

Afterburner v2.1 introduces `export_corel_interop`, an Inkscape Python extension located under:
`Extensions -> Afterburner -> CorelDRAW Tools -> CorelDRAW Compatible Export`.

### Features & Settings:
- **Font Mapping Strategy**: `path` (the default) converts all text to vector paths/outlines (`Ctrl+Q` equivalent); choose `embed` to keep live text with fonts embedded in the output.
- **DPI Viewport Calibration**: Forces 96 DPI physical units (`mm` or `in`) on SVG `width`/`height`/`viewBox` to eliminate scaling errors when CorelDRAW opens the file (without modifying your open document).
- **Export Format**: Vector PDF (CorelDRAW X3+) or EPS (Legacy CorelDRAW PostScript).
- **Multi-page Canvas Export**:
  - **PDF (Multi-page ON)**: Exports one multi-page PDF containing every `<inkscape:page>` in order with its own correct page size (uses `pypdf`/`qpdf`/`pdfunite`, or falls back to Inkscape's native multi-page export).
  - **PDF (Multi-page OFF)**: Exports the first page only.
  - **EPS (Multi-page ON)**: Writes one EPS file per page (`name-p1.eps`, `name-p2.eps`, ...); when OFF, exports the first page only.
- **Platform & Version Support**: Requires **Inkscape >= 1.2** and works on **Linux**, **macOS**, and **Windows**.

---

## 📄 Multi-Page CDR Importer Extension (v2.0)

Afterburner introduces `cdr_multipage_importer`, an Inkscape Python extension located under:
`Extensions -> Afterburner -> CorelDRAW Tools -> Multi-Page CDR Import`.

### How it Works:
1. Converts multi-page `.cdr` documents using `cdr2xhtml` (`libcdr-tools`, exact page sizes) or headless LibreOffice (`soffice` / `libreoffice` -> PDF).
2. Splits PDF pages cleanly via `pdftocairo`, `pdf2svg`, or Inkscape's own PDF import (when using the LibreOffice route).
3. Constructs native Inkscape 1.2+ multi-page SVG DOM elements (`<inkscape:page x="..." y="0" width="..." height="..." inkscape:label="Page N" />`).
4. Wraps page vector graphics into individual layer groups (`<g inkscape:groupmode="layer" inkscape:label="Page N Content">`).

### External Converter Requirements (by OS):
Inkscape's built-in `.cdr` import only brings in **page 1**, which is why an external converter is required for multi-page `.cdr` extraction (without one installed, the extension reports a clear error instead of silently importing only page 1):
- **Linux**: `libcdr-tools` (`cdr2xhtml`) **or** LibreOffice (`soffice`).
- **macOS**: LibreOffice (or `libcdr` via Homebrew).
- **Windows**: LibreOffice.

---

## ⌨️ CorelDRAW vs Inkscape Keybinding Comparison

| Action / Tool | CorelDRAW Shortcut | Default Inkscape | Afterburner Remap |
| :--- | :--- | :--- | :--- |
| **Pick / Selection Tool** | `Spacebar` | `S` or `F1` | `Spacebar` |
| **Shape / Node Tool** | `F10` | `N` or `F2` | `F10` |
| **Freehand / Curve Tool** | `F5` | `P` or `F6` | `F5` (Pencil tool) |
| **Rectangle Tool** | `F6` | `R` or `F4` | `F6` |
| **Ellipse / Circle Tool** | `F7` | `E` or `F5` | `F7` |
| **Zoom Tool** | `Z` | `Z` or `F3` | `Z` |
| **Zoom In / Out** | `F2` / `F3` | `+` / `-` | `F2` / `F3` (F3 no longer selects the Zoom tool; use `Z`) |
| **Group / Ungroup** | `Ctrl + G` / `Ctrl + U` | `Ctrl + G` / `Ctrl + Shift + G` (`Ctrl + U` also works) | `Ctrl + G` / `Ctrl + U` (bound explicitly) |

> Afterburner's keymap is installed as your profile's `keys/default.xml`, which Inkscape adds on top of its built-in shortcuts. Your previous `keys/default.xml` is backed up and replaced; to keep custom shortcuts, merge them in from the backup (see below).

---

## 💻 How to Make Inkscape Work Like CorelDRAW for Free

Follow these simple steps to transform Inkscape into a free vector software that feels like CorelDRAW:

### 🐧 Linux (Ubuntu / Debian / Flatpak / Snap / Native)
Open your terminal inside the cloned `Afterburner` directory:
```bash
chmod +x install.sh
./install.sh
```

### 🍎 macOS Installation
Open your Terminal inside the cloned repository directory and run:
```bash
chmod +x install.sh && ./install.sh
```

### 🪟 Windows (Inkscape 1.x+)
Open PowerShell inside the `Afterburner` directory:
```powershell
.\install.ps1
```
*(If PowerShell script execution is restricted, run `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass` before running).*

### 🛟 Backup & Uninstall
- **Before** it changes anything, the installer copies every file it is about to overwrite (for example your own `keys/default.xml`) to `<profile>/afterburner-backup/<YYYYmmdd-HHMMSS>/`, keeping the same sub-folder layout.
- It writes `<profile>/afterburner-manifest.txt`, listing every file it installed and where its backup (if any) lives. Re-running the installer is safe: your original files stay the ones that are backed up.
- To undo: run `./install.sh --uninstall` (Linux/macOS) or `.\install.ps1 -Uninstall` (Windows). Only the files in the manifest are removed, backed-up originals are restored, and the manifest is deleted. Your other files and the `afterburner-backup` folder are left in place.
- Uninstall does nothing (and creates nothing) if no manifest is found.

### 🎨 Activating the CorelDRAW Palette Swatch

After running the installer script, follow these steps to enable the CorelDRAW color bar in Inkscape:

1. Launch **Inkscape**.
2. Look at the **far right corner of the bottom color bar** (next to the scroll arrow `>`).
3. Click the tiny **palette menu icon** (hamburger menu/arrow).
4. Select **`CorelDRAW Classic`** from the dropdown list.

> The palette is named **`CorelDRAW Classic`** and contains 9 colours.

> **Tip:** You can also adjust swatch size and row height from that same menu to match CorelDRAW's dense palette layout!

### 📋 Requirements & Limitations
- **Inkscape >= 1.2**: Required for native `<inkscape:page>` multi-page documents and CorelDRAW-compatible export.
- **Optional PDF merge tools (`pypdf` / `qpdf` / `pdfunite`)**: Recommended for multi-page PDF assembly with exact per-page dimensions; if none are installed, export falls back to Inkscape's native multi-page PDF export.
- **EPS bounding boxes**: Exported EPS `BoundingBox` bounds are tight to the drawn content on each page (standard EPS behavior).
- **CDR page sizes**: The `cdr2xhtml` (`libcdr-tools`) import route preserves exact page sizes; the LibreOffice (`soffice`) route may not preserve exact original page dimensions.
- **Font embedding**: When using the `embed` font strategy, the document's fonts must be installed on your system (use the `path` strategy to convert text to outlines when sharing across systems).
- **Windows installer**: `install.ps1` must be run from **PowerShell**.
- **Tested on**: the keymap and install/uninstall scripts were verified on Linux with Inkscape 1.4 (the PowerShell script was also run under PowerShell 7 on Linux). The macOS and Windows installers (paths, Store/Snap/Flatpak profiles) have been reviewed but not tested on real macOS or Windows machines.
- **Your shortcuts**: the installer replaces your profile's `keys/default.xml` with Afterburner's (after backing it up). `F3` no longer selects the Zoom tool (use `Z`); `F2` zooms in instead of selecting the Node tool (use `F10`).
- **Layout**: Afterburner does not change dialog/docker layout. Inkscape 1.2+ already docks dialogs on the right by default.

---

## 🚀 Roadmap & Implementation

### Phase 1: Core Layout Core
* [x] Automated path-detection installer framework (`install.sh` for Linux/macOS & `install.ps1` for Windows)
* [x] CorelDRAW-style keyboard shortcut profile (Inkscape 1.2+ `gaction` format, verified on Inkscape 1.4)
* [x] 9-colour `CorelDRAW Classic` starter palette (`CorelDRAW.gpl`)
* [x] Installer backup of overwritten files, install manifest, and `--uninstall` / `-Uninstall`
* [ ] Docker/dialog layout presets (not implemented; Inkscape docks dialogs on the right by default)
* [ ] Full-size CorelDRAW palette

### Phase 2: Multi-Page CorelDRAW Support (v2.0)
* [x] Multi-Page CDR Import Extension (`cdr_multipage_importer.inx` & `.py`)
* [x] Automatic SVG DOM reconstruction (`<inkscape:page>` in `<sodipodi:namedview>`)
* [x] Automated unit test suite (`tests/test_cdr_importer.py`)
* [x] Cross-platform extension installer integration

### Phase 3: CorelDRAW Export Interoperability (v2.1)
* [x] CorelDRAW Compatible Export Extension (`export_corel_interop.inx` & `.py`)
* [x] Text-to-Path vector outlines by default (Path strategy; `Ctrl+Q` equivalent)
* [x] Physical unit viewBox calibration (96 DPI / mm scaling normalization)
* [x] Automated unit test suite (`tests/test_export_interop.py`)

---

## ❓ Frequently Asked Questions (FAQ)

### How do I export Inkscape files cleanly to CorelDRAW without font or scaling issues?
Use Afterburner v2.2's **CorelDRAW Compatible Export** extension (`Extensions -> Afterburner -> CorelDRAW Tools -> CorelDRAW Compatible Export`). By default (Path strategy) it converts live text to vector paths, and it normalizes SVG viewport physical units (`mm`) to prevent font substitution and scaling errors in CorelDRAW.

### How does Inkscape handle multi-page CorelDRAW (.cdr) files?
Inkscape standard imports often flatten secondary pages. Afterburner provides `cdr_multipage_importer`, which extracts all `.cdr` pages and builds a native Inkscape 1.2+ multi-page document automatically.

### What is the best free open source CorelDRAW alternative with Corel shortcuts?
**Inkscape combined with Afterburner v2.2** is the best free open source CorelDRAW alternative. Afterburner configures Inkscape with CorelDRAW-style keyboard shortcuts, a 9-colour CorelDRAW Classic starter palette, multi-page CDR import, and CorelDRAW export interop. (Inkscape 1.2+ already docks its dialogs on the right; Afterburner does not change the layout.)

### Will Afterburner delete my custom vector files or existing artwork?
No. Afterburner only writes configuration XML keymaps (`keys/default.xml`), the palette swatch file (`CorelDRAW.gpl`), and extension scripts in your Inkscape user configuration directory. It never touches your artwork. Any file it overwrites, including your own `keys/default.xml`, is first copied to `afterburner-backup/<timestamp>/` in the profile, and `./install.sh --uninstall` (or `.\install.ps1 -Uninstall`) restores it. To keep custom shortcuts alongside Afterburner's, merge them in from the backup.

### Does Afterburner move Inkscape's dockers to the right side?
No. Inkscape 1.2+ docks Layers, Objects, and Fill & Stroke on the right by default; Afterburner does not change dialog or docker layout.

---

## 📄 License
Distributed under the MIT License. See `LICENSE` for more information.


