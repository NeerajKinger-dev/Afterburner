---
title: Afterburner for Inkscape: Multi-Page .cdr Import, Familiar Shortcuts, and PDF/EPS Export
published: true
description: A free Inkscape add-on with .cdr import, familiar shortcuts, a starter swatch strip, and normalized PDF/EPS export—with automatic backup and uninstall.
tags: inkscape, vector, opensource, design
canonical_url: https://github.com/NeerajKinger-dev/Afterburner
---

# Afterburner for Inkscape: Multi-Page .cdr Import, Familiar Shortcuts, and PDF/EPS Export

If you work with vector graphics, print layouts, or legacy `.cdr` archives in **Inkscape**, a few small gaps can slow down your day-to-day workflow: Inkscape's built-in `.cdr` import only brings in page 1, tool shortcuts differ from what many longtime vector designers are used to, and multi-page PDF/EPS exports often need text converted to paths and physical millimeter sizing.

**[Afterburner](https://github.com/NeerajKinger-dev/Afterburner)** is a free Inkscape add-on with `.cdr` import, familiar shortcuts, and PDF/EPS export.

---

## 🚀 What Afterburner Adds to Inkscape

**Afterburner v2.4** ships a lightweight, multi-platform installer for Linux (Ubuntu/Debian/Flatpak/Snap), macOS, and Windows. It installs configuration files and extensions into your Inkscape user profile (after backing up anything it overwrites):

- 📄 **Multi-page .cdr import** (`Extensions -> Afterburner -> Import & Export -> Multi-page .cdr import`): Uses `libcdr-tools` (`cdr2xhtml`) or LibreOffice (`soffice`) to import every page of a multi-page `.cdr` file into native Inkscape 1.2+ `<inkscape:page>` elements.
- 📤 **PDF/EPS export** (`Extensions -> Afterburner -> Import & Export -> PDF/EPS export`): Normalizes viewport dimensions to physical millimeters at 96 DPI without modifying your open document, converts text to vector paths by default (or keeps live embedded fonts), and writes multi-page PDFs or per-page EPS files (`name-p1.eps`, `name-p2.eps`, ...).
- 🎯 **Familiar keyboard shortcuts**: Installs `Afterburner shortcut overrides` (`keys/default.xml`), binding `Spacebar` for Pick/Select, `F10` for Node editing, `F5` for Freehand drawing, `F6`/`F7` for Rectangle/Ellipse, `F2`/`F3` for zoom in/out, `Z` for Zoom tool, and `Ctrl+G`/`Ctrl+U` for grouping.
- 🎨 **Classic Swatches starter palette**: Adds `classic-swatches.gpl`, a 9-colour swatch strip named **`Classic Swatches`**, to Inkscape's palette menu.
- 🛟 **Backup & uninstall**: Every overwritten file (including your own `keys/default.xml`) is backed up to `afterburner-backup/<timestamp>/`, and `./install.sh --uninstall` / `.\install.ps1 -Uninstall` removes Afterburner and restores your originals.

> Dialog layout: Inkscape 1.2+ already docks Layers, Objects, and Fill & Stroke on the right by default. Afterburner does not change dialog or docker layout.

---

## ⌨️ Shortcut Map (Inkscape Defaults and Afterburner Overrides)

| Action / Tool | Common shortcut | Default Inkscape | Afterburner |
| :--- | :--- | :--- | :--- |
| **Pick / Selection Tool** | `Spacebar` | `S` or `F1` | `Spacebar` |
| **Shape / Node Tool** | `F10` | `N` or `F2` | `F10` |
| **Freehand / Curve Tool** | `F5` | `P` or `F6` | `F5` |
| **Rectangle Tool** | `F6` | `R` or `F4` | `F6` |
| **Ellipse / Circle Tool** | `F7` | `E` or `F5` | `F7` |
| **Zoom Tool** | `Z` | `Z` or `F3` | `Z` |
| **Zoom In / Out** | `F2` / `F3` | `+` / `-` | `F2` / `F3` |
| **Group / Ungroup** | `Ctrl + G` / `Ctrl + U` | `Ctrl + G` / `Ctrl + Shift + G` | `Ctrl + G` / `Ctrl + U` |

---

## 📦 Installing & Uninstalling Afterburner

### 1. Clone the Repository
```bash
git clone https://github.com/NeerajKinger-dev/Afterburner.git
cd Afterburner
```

### 2. Run the Installer

#### 🐧 Linux & 🍎 macOS:
```bash
chmod +x install.sh
./install.sh
```

#### 🪟 Windows (PowerShell):
```powershell
.\install.ps1
```

### 3. Restart Inkscape
Restart Inkscape. Your shortcut overrides and extensions under `Extensions -> Afterburner -> Import & Export` are ready, and the **`Classic Swatches`** palette is available from the palette menu at the right end of the bottom color bar.

### 4. Uninstalling
To remove Afterburner and restore any backed-up profile files:
- Linux / macOS: `./install.sh --uninstall`
- Windows (PowerShell): `.\install.ps1 -Uninstall`

---

## 🌐 Source Code

Afterburner is open-source under the MIT License and never touches your artwork files—only Inkscape profile configuration and extensions.

⭐ **Star the project on GitHub**: [github.com/NeerajKinger-dev/Afterburner](https://github.com/NeerajKinger-dev/Afterburner)
