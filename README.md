<p align="center">
  <img src="assets/logo.png" alt="Afterburner logo" width="280">
</p>

<h1 align="center">Afterburner 🚀</h1>

<p align="center">
  <b>A free Inkscape add-on with .cdr import, familiar shortcuts, and PDF/EPS export</b>
</p>

<p align="center">
  <a href="https://github.com/NeerajKinger-dev/Afterburner/blob/main/LICENSE"><img src="https://img.shields.io/badge/License-MIT-blue.svg" alt="License: MIT"></a>
  <img src="https://img.shields.io/badge/Version-v2.4--release-red.svg" alt="Version: v2.4">
  <img src="https://img.shields.io/badge/Platform-Linux%20%7C%20macOS%20%7C%20Windows-brightgreen.svg" alt="Platform: Linux | macOS | Windows">
  <img src="https://img.shields.io/badge/Inkscape-1.2%2B-orange.svg" alt="Inkscape 1.2+ Supported">
  <img src="https://img.shields.io/badge/.cdr-import-purple.svg" alt=".cdr import">
</p>

---

## 📌 What Afterburner adds to Inkscape

**Afterburner v2.4** is a free, open-source Inkscape add-on with `.cdr` import, familiar shortcuts, and PDF/EPS export across **Linux**, **macOS**, and **Windows**. It installs a keyboard shortcut override profile (`Afterburner shortcut overrides`), a 9-colour **`Classic Swatches`** starter palette (`classic-swatches.gpl`), a **Multi-page .cdr import** extension, and a **PDF/EPS export** extension directly into your Inkscape user profile—with automatic backups and clean uninstall support.

Afterburner opens multi-page `.cdr` files into native Inkscape pages (Inkscape's built-in `.cdr` importer only brings in page 1, so Afterburner uses an external converter such as `libcdr-tools` or LibreOffice). Inkscape also ships its own built-in extra keymap presets in Preferences if you prefer to switch keymaps without an add-on.

---

## 📑 Table of Contents
- [What Afterburner adds to Inkscape](#-what-afterburner-adds-to-inkscape)
- [Key Features](#-key-features)
- [PDF/EPS export extension](#-pdfeps-export-extension)
- [Multi-page .cdr import extension](#-multi-page-cdr-import-extension)
- [Shortcut map (Inkscape defaults and Afterburner overrides)](#-shortcut-map-inkscape-defaults-and-afterburner-overrides)
- [Installation & Uninstall](#-installation--uninstall)
  - [Backup & Uninstall](#-backup--uninstall)
  - [Activating Classic Swatches](#-activating-classic-swatches)
  - [Requirements & Limitations](#-requirements--limitations)
- [Roadmap & Status](#-roadmap--status)
- [Frequently Asked Questions (FAQ)](#-frequently-asked-questions-faq)
- [License](#-license)
- [Trademarks](#trademarks)

---

## ⚡ Key Features

* 📄 **Multi-page .cdr import**: Extracts all pages from multi-page `.cdr` files into native Inkscape 1.2+ `<inkscape:page>` elements with offset coordinates, layer groups, and collision-free `<defs>` IDs.
* 📤 **PDF/EPS export**: Converts text to vector paths by default (`path` strategy; `embed` keeps live text), normalizes viewBox physical units (`mm`) at 96 DPI without mutating the open document, and writes multi-page PDF or per-page EPS files.
* 🎯 **Familiar keyboard shortcuts**: Adds tool, zoom, and grouping overrides (`Spacebar`, `F2`/`F3`, `F5`, `F6`, `F7`, `F10`, `Z`, `Ctrl+G`, `Ctrl+U`) in Inkscape 1.2+ `gaction` format (`keys/default.xml`, named `Afterburner shortcut overrides`). Verified on Inkscape 1.4 (Linux).
* 🎨 **Classic Swatches starter palette**: Installs `classic-swatches.gpl`, a 9-colour swatch strip named **`Classic Swatches`**, into Inkscape's palette menu.
* 🪟 **Right-side dialogs (Inkscape default)**: Inkscape 1.2+ already docks Layers, Objects, and Fill & Stroke dialogs on the right. Afterburner does not alter dialog or docker layout.
* 🤖 **Automated multi-platform installer**: Detects Inkscape user profiles across Linux (APT, Snap, Flatpak), macOS, and Windows.
* 🛟 **Backup & uninstall**: Backs up any file it overwrites (including your existing `keys/default.xml`), tracks installed files in a manifest, upgrades cleanly from earlier Afterburner releases, and restores backups on `--uninstall` / `-Uninstall`.

---

## 📤 PDF/EPS export extension

Afterburner includes `export_pdf_eps` (`org.afterburner.export.pdfeps`), an Inkscape Python extension located under:
`Extensions -> Afterburner -> Import & Export -> PDF/EPS export`.

### Features & Settings:
- **Font Strategy**: `path` (the default) converts all text to vector paths/outlines; choose `embed` to keep live text with fonts embedded in the output.
- **DPI Viewport Calibration**: Normalizes SVG `width`/`height` to physical millimeters (`mm`) at 96 DPI without modifying your open document.
- **Export Format**: **PDF (multi-page vector)** or **EPS** (PostScript).
- **Multi-page Canvas Export**:
  - **PDF (Multi-page ON)**: Exports one multi-page PDF containing every `<inkscape:page>` in order with its own page size (uses `pypdf`/`qpdf`/`pdfunite`, or falls back to Inkscape's native multi-page export).
  - **PDF (Multi-page OFF)**: Exports the first page only.
  - **EPS (Multi-page ON)**: Writes one EPS file per page (`name-p1.eps`, `name-p2.eps`, ...); when OFF, exports the first page only.
- **Platform & Version Support**: Requires **Inkscape >= 1.2** and works on **Linux**, **macOS**, and **Windows**.

---

## 📄 Multi-page .cdr import extension

Afterburner includes `cdr_multipage_importer` (`org.afterburner.import.cdr.multipage`), an Inkscape Python extension located under:
`Extensions -> Afterburner -> Import & Export -> Multi-page .cdr import`.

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

## ⌨️ Shortcut map (Inkscape defaults and Afterburner overrides)

| Action / Tool | Common shortcut | Default Inkscape | Afterburner |
| :--- | :--- | :--- | :--- |
| **Pick / Selection Tool** | `Spacebar` | `S` or `F1` | `Spacebar` |
| **Shape / Node Tool** | `F10` | `N` or `F2` | `F10` |
| **Freehand / Curve Tool** | `F5` | `P` or `F6` | `F5` (Pencil tool) |
| **Rectangle Tool** | `F6` | `R` or `F4` | `F6` |
| **Ellipse / Circle Tool** | `F7` | `E` or `F5` | `F7` |
| **Zoom Tool** | `Z` | `Z` or `F3` | `Z` |
| **Zoom In / Out** | `F2` / `F3` | `+` / `-` | `F2` / `F3` (`F3` no longer selects the Zoom tool; use `Z`) |
| **Group / Ungroup** | `Ctrl + G` / `Ctrl + U` | `Ctrl + G` / `Ctrl + Shift + G` (`Ctrl + U` also works) | `Ctrl + G` / `Ctrl + U` (bound explicitly) |

> Afterburner's keymap is installed as your profile's `keys/default.xml`, which Inkscape merges on top of its built-in shortcuts. Your previous `keys/default.xml` is backed up and replaced; to keep custom shortcuts, merge them in from the backup (see below). Inkscape also ships its own extra keymap presets in Preferences if you prefer to manage shortcuts directly inside Inkscape.

---

## 💻 Installation & Uninstall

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

### 🪟 Windows (Inkscape 1.2+)
Open PowerShell inside the `Afterburner` directory:
```powershell
.\install.ps1
```
*(If PowerShell script execution is restricted, run `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass` before running).*

### 🛟 Backup & Uninstall
- **Before** it changes anything, the installer copies every file it is about to overwrite (for example your own `keys/default.xml`) to `<profile>/afterburner-backup/<YYYYmmdd-HHMMSS>/`, keeping the same sub-folder layout.
- It writes `<profile>/afterburner-manifest.txt`, listing every file it installed and where its backup (if any) lives. Re-running the installer is safe: your original files stay the ones that are backed up.
- Upgrading from an earlier Afterburner release automatically removes legacy palette and export extension filenames from the live profile while keeping any user backup records intact.
- To undo: run `./install.sh --uninstall` (Linux/macOS) or `.\install.ps1 -Uninstall` (Windows). Afterburner-installed files are removed, backed-up originals are restored, and the manifest is deleted. Your other files and the `afterburner-backup` folder are left in place.
- Uninstall does nothing (and creates nothing) if no manifest is found.

### 🎨 Activating Classic Swatches

After running the installer script, follow these steps to enable the starter colour bar in Inkscape:

1. Launch **Inkscape**.
2. Look at the **far right corner of the bottom color bar** (next to the scroll arrow `>`).
3. Click the tiny **palette menu icon** (hamburger menu/arrow).
4. Select **`Classic Swatches`** from the dropdown list.

> The palette (`classic-swatches.gpl`) is named **`Classic Swatches`** and contains 9 colours (Black, White, Red, Green, Blue, Yellow, Magenta, Cyan, and Gray).

> **Tip:** You can also adjust swatch size and row height from that same menu to customize the palette strip density.

### 📋 Requirements & Limitations
- **Inkscape >= 1.2**: Required for native `<inkscape:page>` multi-page documents and the PDF/EPS export extension.
- **Optional PDF merge tools (`pypdf` / `qpdf` / `pdfunite`)**: Recommended for multi-page PDF assembly with exact per-page dimensions; if none are installed, export falls back to Inkscape's native multi-page PDF export.
- **EPS bounding boxes**: Exported EPS `BoundingBox` bounds are tight to the drawn content on each page (standard EPS behavior).
- **`.cdr` page sizes**: The `cdr2xhtml` (`libcdr-tools`) import route preserves exact page sizes; the LibreOffice (`soffice`) route may not preserve exact original page dimensions.
- **Font embedding**: When using the `embed` font strategy, the document's fonts must be installed on your system (use the `path` strategy to convert text to outlines when sharing across systems).
- **Windows installer**: `install.ps1` must be run from **PowerShell**.
- **Tested on**: the keymap and install/uninstall scripts were verified on Linux with Inkscape 1.4 (the PowerShell script was also run under PowerShell 7 on Linux). The macOS and Windows installers (paths, Store/Snap/Flatpak profiles) have been reviewed but not tested on real macOS or Windows machines.
- **Your shortcuts**: the installer replaces your profile's `keys/default.xml` with Afterburner's (after backing it up). `F3` no longer selects the Zoom tool (use `Z`); `F2` zooms in instead of selecting the Node tool (use `F10`).
- **Layout**: Afterburner does not change dialog/docker layout. Inkscape 1.2+ already docks dialogs on the right by default.

---

## 🚀 Roadmap & Status

### Phase 1: Core Workspace Add-on
* [x] Automated path-detection installer framework (`install.sh` for Linux/macOS & `install.ps1` for Windows)
* [x] Keyboard shortcut override profile (`keys/default.xml`, Inkscape 1.2+ `gaction` format, verified on Inkscape 1.4)
* [x] 9-colour **`Classic Swatches`** starter palette (`classic-swatches.gpl`)
* [x] Installer backup of overwritten files, install manifest, upgrade cleanup, and `--uninstall` / `-Uninstall`
* [ ] Docker/dialog layout presets (not implemented; Inkscape docks dialogs on the right by default)
* [ ] Expanded starter swatch palettes

### Phase 2: Multi-page .cdr import (v2.0)
* [x] Multi-page `.cdr` import extension (`cdr_multipage_importer.inx` & `.py`)
* [x] Automatic SVG DOM reconstruction (`<inkscape:page>` in `<sodipodi:namedview>`)
* [x] Automated unit and end-to-end test suite (`tests/test_cdr_importer.py`)
* [x] Cross-platform extension installer integration

### Phase 3: PDF/EPS export (v2.1)
* [x] PDF/EPS export extension (`export_pdf_eps.inx` & `.py`)
* [x] Text-to-path vector outlines by default (`path` strategy) and live-text font embedding (`embed` strategy)
* [x] Physical unit viewBox calibration (96 DPI / mm scaling normalization)
* [x] Automated unit and end-to-end test suite (`tests/test_export_interop.py`)

---

## ❓ Frequently Asked Questions (FAQ)

### How do I export Inkscape files to PDF or EPS without font or scaling issues?
Use Afterburner v2.4's **PDF/EPS export** extension (`Extensions -> Afterburner -> Import & Export -> PDF/EPS export`). By default (`path` strategy) it converts live text to vector paths, and it normalizes SVG viewport physical units (`mm`) at 96 DPI without mutating your open document.

### How does Inkscape handle multi-page `.cdr` files?
Inkscape's built-in `.cdr` import only brings in page 1. Afterburner provides `cdr_multipage_importer` (`Extensions -> Afterburner -> Import & Export -> Multi-page .cdr import`), which uses `libcdr-tools` or LibreOffice to extract all `.cdr` pages into a native Inkscape 1.2+ multi-page document.

### What does Afterburner add if you already know another vector editor?
**Afterburner v2.4** is a free Inkscape add-on with `.cdr` import, familiar shortcuts, and PDF/EPS export. It installs a compact set of tool/zoom/grouping shortcut overrides (`Spacebar`, `F10`, `F5`–`F7`, `F2`/`F3`, `Z`, `Ctrl+G`/`Ctrl+U`), the 9-colour **`Classic Swatches`** starter palette, multi-page `.cdr` import, and normalized PDF/EPS export—while backing up any overwritten profile files so everything can be undone cleanly.

### Will Afterburner delete my custom vector files or existing artwork?
No. Afterburner only writes configuration XML keymaps (`keys/default.xml`), the palette swatch file (`classic-swatches.gpl`), and extension scripts in your Inkscape user configuration directory. It never touches your artwork. Any file it overwrites, including your own `keys/default.xml`, is first copied to `afterburner-backup/<timestamp>/` in the profile, and `./install.sh --uninstall` (or `.\install.ps1 -Uninstall`) restores it. To keep custom shortcuts alongside Afterburner's, merge them in from the backup.

### Does Afterburner move Inkscape's dockers to the right side?
No. Inkscape 1.2+ docks Layers, Objects, and Fill & Stroke on the right by default; Afterburner does not change dialog or docker layout.

---

## 📄 License
Distributed under the MIT License. See `LICENSE` for more information.

## Trademarks
Corel and CorelDRAW are trademarks or registered trademarks of Corel Corporation and/or its subsidiaries in Canada, the United States and/or other countries. Afterburner is an independent project and is not affiliated with, sponsored by, or endorsed by Corel Corporation or Cascade Parent Limited (which trades as Alludo).
