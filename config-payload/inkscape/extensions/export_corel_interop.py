#!/usr/bin/env python3
"""
Afterburner v2.1: CorelDRAW Interoperable Export Extension for Inkscape
----------------------------------------------------------------------
Normalizes Inkscape SVG document viewports to physical millimeters (96 DPI),
handles text-to-path vs. font embedding via Inkscape CLI, and exports
single- or multi-page PDF/EPS files compatible with CorelDRAW.
"""

import argparse
import copy
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
import zlib

try:
    import inkex
    from inkex import etree
except ImportError:
    etree = ET
    inkex = None


NAMESPACES = {
    'svg': 'http://www.w3.org/2000/svg',
    'inkscape': 'http://www.inkscape.org/namespaces/inkscape',
    'sodipodi': 'http://sodipodi.sourceforge.net/DTD/sodipodi-0.dtd',
    'xlink': 'http://www.w3.org/1999/xlink',
}

ET.register_namespace('', NAMESPACES['svg'])
ET.register_namespace('inkscape', NAMESPACES['inkscape'])
ET.register_namespace('sodipodi', NAMESPACES['sodipodi'])
ET.register_namespace('xlink', NAMESPACES['xlink'])

PX_PER_INCH = 96.0
MM_PER_INCH = 25.4
PX_PER_MM = PX_PER_INCH / MM_PER_INCH  # 3.7795275590551185

UNIT_TO_MM = {
    '': MM_PER_INCH / PX_PER_INCH,
    'px': MM_PER_INCH / PX_PER_INCH,
    'mm': 1.0,
    'cm': 10.0,
    'in': MM_PER_INCH,
    'pt': MM_PER_INCH / 72.0,
    'pc': MM_PER_INCH / 6.0,
}

UNIT_TO_PX = {
    '': 1.0,
    'px': 1.0,
    'mm': PX_PER_MM,
    'cm': 10.0 * PX_PER_MM,
    'in': PX_PER_INCH,
    'pt': PX_PER_INCH / 72.0,
    'pc': PX_PER_INCH / 6.0,
}

_SVG_LENGTH_RE = re.compile(
    r'^\s*([+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)\s*([a-zA-Z%]*)\s*$'
)
_INKSCAPE_VERSION_RE = re.compile(r'Inkscape\s+(\d+)\.(\d+)(?:\.(\d+))?')
_MIN_INKSCAPE_VERSION = (1, 2)


def _is_executable_file(path):
    """Return True if path points to an executable file on the current OS."""
    if not path or not os.path.isfile(path):
        return False
    if os.name == 'nt':
        return True
    return os.access(path, os.X_OK)


def find_inkscape():
    """
    Locate the Inkscape CLI binary across operating systems.

    Search order:
      1. INKSCAPE_COMMAND environment variable (set by Inkscape for extensions)
      2. PATH via shutil.which (inkscape / inkscape.com)
      3. Well-known platform installation paths
    """
    env_cmd = os.environ.get('INKSCAPE_COMMAND', '').strip()
    if env_cmd:
        expanded = os.path.expanduser(env_cmd)
        if _is_executable_file(expanded):
            return expanded
        found = shutil.which(expanded)
        if found:
            return found

    which_names = ('inkscape.com', 'inkscape') if os.name == 'nt' else ('inkscape', 'inkscape.com')
    for name in which_names:
        found = shutil.which(name)
        if found:
            return found

    well_known_paths = (
        '/Applications/Inkscape.app/Contents/MacOS/inkscape',
        r'C:\Program Files\Inkscape\bin\inkscape.com',
        r'C:\Program Files (x86)\Inkscape\bin\inkscape.com',
        os.path.expanduser(r'~/AppData/Local/Programs/Inkscape/bin/inkscape.com'),
        '/snap/bin/inkscape',
    )
    for candidate in well_known_paths:
        if _is_executable_file(candidate):
            return candidate

    return None


class _NoPdfMergeToolError(RuntimeError):
    """Raised by _merge_pdfs when no external PDF merge tool is available."""


class CorelInteropExporter:
    """Core normalization and export engine for CorelDRAW interop."""

    def __init__(self, font_strategy="path", dpi_normalization=True, export_format="pdf", export_multipage=True):
        strategy = (font_strategy or "").strip().lower()
        if strategy not in ("path", "embed"):
            raise ValueError(f"Unsupported font_strategy {font_strategy!r}; expected 'path' or 'embed'.")
        fmt = (export_format or "").strip().lower()
        if fmt not in ("pdf", "eps"):
            raise ValueError(f"Unsupported export_format {export_format!r}; expected 'pdf' or 'eps'.")

        self.font_strategy = strategy
        self.dpi_normalization = bool(dpi_normalization)
        self.export_format = fmt
        self.export_multipage = bool(export_multipage)

    @staticmethod
    def px_to_mm(px_val):
        """Convert pixel float (at 96 DPI) to millimeters."""
        return px_val / PX_PER_MM

    @staticmethod
    def mm_to_px(mm_val):
        """Convert millimeter float to pixels (at 96 DPI)."""
        return mm_val * PX_PER_MM

    @staticmethod
    def find_inkscape():
        """Locate the Inkscape CLI executable."""
        return find_inkscape()

    @staticmethod
    def _filter_stderr(stderr_text):
        """Strip noisy GTK/AT-SPI/dbind warnings from Inkscape stderr."""
        if not stderr_text:
            return ""
        kept = []
        for line in stderr_text.splitlines():
            stripped = line.strip()
            if not stripped:
                continue
            if "dbind-WARNING" in stripped or "AT-SPI:" in stripped or "org.a11y.Bus" in stripped:
                continue
            kept.append(line)
        return "\n".join(kept).strip()

    @classmethod
    def check_inkscape_version(cls, inkscape_bin):
        """Verify that the located Inkscape binary is version 1.2 or newer."""
        try:
            res = subprocess.run(
                [inkscape_bin, "--version"],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
        except OSError as exc:
            raise RuntimeError(f"Failed to execute Inkscape at '{inkscape_bin}': {exc}") from exc

        if res.returncode != 0:
            err = cls._filter_stderr(res.stderr) or res.stdout.strip() or "no error output"
            raise RuntimeError(
                f"Inkscape version check failed (exit code {res.returncode}): {err}"
            )

        combined = f"{res.stdout}\n{cls._filter_stderr(res.stderr)}"
        match = _INKSCAPE_VERSION_RE.search(combined)
        if not match:
            raise RuntimeError(
                f"Unable to parse Inkscape version from '{inkscape_bin} --version' output: {combined.strip()!r}"
            )

        major, minor = int(match.group(1)), int(match.group(2))
        if (major, minor) < _MIN_INKSCAPE_VERSION:
            raise RuntimeError(
                f"Inkscape >= {_MIN_INKSCAPE_VERSION[0]}.{_MIN_INKSCAPE_VERSION[1]} is required, "
                f"but found Inkscape {major}.{minor} at '{inkscape_bin}'."
            )
        return major, minor

    @staticmethod
    def _parse_viewbox(viewbox_str):
        """Parse an SVG viewBox string into (min_x, min_y, width, height) floats."""
        if viewbox_str is None or not viewbox_str.strip():
            return None
        parts = [p for p in re.split(r'[\s,]+', viewbox_str.strip()) if p]
        if len(parts) != 4:
            raise ValueError(f"Invalid SVG viewBox attribute: {viewbox_str!r}")
        try:
            vals = tuple(float(p) for p in parts)
        except ValueError as exc:
            raise ValueError(f"Invalid numeric values in SVG viewBox: {viewbox_str!r}") from exc
        if not all(math.isfinite(v) for v in vals) or vals[2] <= 0 or vals[3] <= 0:
            raise ValueError(f"SVG viewBox dimensions must be finite and positive: {viewbox_str!r}")
        return vals

    @staticmethod
    def _parse_svg_length(raw_value, attr_name):
        """
        Parse an SVG length attribute into (mm_val, px_val).

        Returns None if the attribute is missing, empty, or a percentage (caller should
        fall back to viewBox). Raises ValueError for unsupported or invalid values.
        """
        if raw_value is None or not raw_value.strip():
            return None

        match = _SVG_LENGTH_RE.match(raw_value)
        if not match:
            raise ValueError(f"Invalid SVG '{attr_name}' length: {raw_value!r}")

        num_str, unit = match.group(1), match.group(2).lower()
        val = float(num_str)
        if not math.isfinite(val) or val <= 0:
            raise ValueError(f"SVG '{attr_name}' must be finite and positive: {raw_value!r}")

        if unit == '%':
            return None

        if unit not in UNIT_TO_MM:
            raise ValueError(
                f"Unsupported unit {unit!r} in SVG '{attr_name}' attribute: {raw_value!r}"
            )

        return val * UNIT_TO_MM[unit], val * UNIT_TO_PX[unit]

    def normalize_viewport_units(self, svg_root):
        """
        Calibrate SVG root width and height attributes to physical millimeters (mm)
        at 96 DPI without distorting existing viewBox user-unit geometry.

        - If a viewBox exists, keep it unchanged and only rewrite width/height to mm.
        - If no viewBox exists, add viewBox="0 0 w_px h_px".
        - Missing or percentage width/height values derive their pixel size from viewBox.
        """
        vb = self._parse_viewbox(svg_root.get('viewBox'))

        parsed_w = self._parse_svg_length(svg_root.get('width'), 'width')
        parsed_h = self._parse_svg_length(svg_root.get('height'), 'height')

        if parsed_w is None:
            if vb is None:
                raise ValueError(
                    "Cannot normalize SVG width: attribute is missing or percentage and no viewBox is set."
                )
            w_px = vb[2]
            w_mm = self.px_to_mm(w_px)
        else:
            w_mm, w_px = parsed_w

        if parsed_h is None:
            if vb is None:
                raise ValueError(
                    "Cannot normalize SVG height: attribute is missing or percentage and no viewBox is set."
                )
            h_px = vb[3]
            h_mm = self.px_to_mm(h_px)
        else:
            h_mm, h_px = parsed_h

        svg_root.set('width', f"{w_mm:.4f}mm")
        svg_root.set('height', f"{h_mm:.4f}mm")
        if vb is None:
            svg_root.set('viewBox', f"0 0 {w_px:.4f} {h_px:.4f}")

        return w_mm, h_mm

    def convert_text_to_vector_paths(self, svg_root):
        """
        Count <text> and <tspan> nodes targeted for path conversion.

        Actual conversion to vector outlines is performed by the Inkscape CLI
        via '--export-text-to-path' without mutating SVG attributes.
        """
        text_tags = (
            f"{{{NAMESPACES['svg']}}}text",
            f"{{{NAMESPACES['svg']}}}tspan",
            'text',
            'tspan',
        )
        text_count = 0
        for elem in svg_root.iter():
            if elem.tag in text_tags:
                text_count += 1
        return text_count

    @staticmethod
    def _parse_page_float(page_elem, attr_name, page_idx, positive_only=False):
        """Parse a required numeric page coordinate/dimension in root viewBox user units."""
        raw = page_elem.get(attr_name)
        if raw is None or not raw.strip():
            raise ValueError(
                f"<inkscape:page> #{page_idx} is missing required '{attr_name}' attribute."
            )
        try:
            val = float(raw.strip())
        except ValueError as exc:
            raise ValueError(
                f"<inkscape:page> #{page_idx} has invalid '{attr_name}' value: {raw!r}"
            ) from exc
        if not math.isfinite(val):
            raise ValueError(
                f"<inkscape:page> #{page_idx} has non-finite '{attr_name}' value: {raw!r}"
            )
        if positive_only and val <= 0:
            raise ValueError(
                f"<inkscape:page> #{page_idx} has non-positive '{attr_name}' value: {val}"
            )
        return val

    def extract_inkscape_pages(self, svg_root):
        """
        Extract native Inkscape 1.2+ <inkscape:page> boundaries from <sodipodi:namedview>
        in document order. Coordinates and dimensions are in user units of the root viewBox.

        A document without <inkscape:page> elements returns a single implicit page derived
        from the root viewBox (or width/height in px if no viewBox exists).
        """
        namedview = svg_root.find(f"{{{NAMESPACES['sodipodi']}}}namedview")
        pages = []
        if namedview is not None:
            page_nodes = namedview.findall(f"{{{NAMESPACES['inkscape']}}}page")
            for idx, p in enumerate(page_nodes, start=1):
                x = self._parse_page_float(p, 'x', idx, positive_only=False)
                y = self._parse_page_float(p, 'y', idx, positive_only=False)
                width = self._parse_page_float(p, 'width', idx, positive_only=True)
                height = self._parse_page_float(p, 'height', idx, positive_only=True)
                label = (
                    p.get(f"{{{NAMESPACES['inkscape']}}}label")
                    or p.get('label')
                    or f"Page {idx}"
                )
                pages.append({
                    'index': idx,
                    'x': x,
                    'y': y,
                    'width': width,
                    'height': height,
                    'label': label,
                    'implicit': False,
                })

        if not pages:
            vb = self._parse_viewbox(svg_root.get('viewBox'))
            if vb is not None:
                x, y, w, h = vb
            else:
                parsed_w = self._parse_svg_length(svg_root.get('width'), 'width')
                parsed_h = self._parse_svg_length(svg_root.get('height'), 'height')
                if parsed_w is None or parsed_h is None:
                    raise ValueError(
                        "Cannot determine implicit page size: SVG lacks a valid viewBox and physical width/height."
                    )
                x, y = 0.0, 0.0
                w, h = parsed_w[1], parsed_h[1]

            pages.append({
                'index': 1,
                'x': x,
                'y': y,
                'width': w,
                'height': h,
                'label': 'Page 1',
                'implicit': True,
            })

        return pages

    @staticmethod
    def _clone_svg_tree(svg_tree):
        """Return a deep-copied ElementTree without mutating the caller's tree."""
        cloned = copy.deepcopy(svg_tree)
        if hasattr(cloned, 'getroot'):
            return cloned
        if hasattr(cloned, 'getroottree'):
            return cloned.getroottree()
        return ET.ElementTree(cloned)

    def _normalize_output_path(self, output_destination):
        """Ensure output_destination has the extension matching self.export_format."""
        expected_ext = f".{self.export_format}"
        base, ext = os.path.splitext(output_destination)
        if ext.lower() == expected_ext:
            return base + expected_ext
        if ext.lower() in ('.pdf', '.eps', '.svg'):
            return base + expected_ext
        return output_destination + expected_ext

    def _run_inkscape_export(self, inkscape_bin, input_svg, output_file, page_index=None):
        """Invoke the Inkscape CLI to render a single PDF or EPS page."""
        cmd = [inkscape_bin, input_svg]
        if page_index is not None:
            cmd.append(f"--export-page={page_index}")
        cmd.append(f"--export-type={self.export_format}")
        if self.font_strategy == "path":
            cmd.append("--export-text-to-path")
        cmd.append(f"--export-filename={output_file}")

        try:
            res = subprocess.run(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
        except OSError as exc:
            raise RuntimeError(f"Failed to invoke Inkscape CLI: {exc}") from exc

        if res.returncode != 0 or not os.path.isfile(output_file) or os.path.getsize(output_file) == 0:
            clean_err = self._filter_stderr(res.stderr)
            details = clean_err or res.stdout.strip() or "no output file produced"
            raise RuntimeError(
                f"Inkscape CLI export failed (exit code {res.returncode}): {details}"
            )

    @staticmethod
    def _import_pypdf():
        """Return the pypdf module if installed, otherwise None."""
        try:
            import pypdf
            return pypdf
        except ImportError:
            return None

    def _has_pdf_merge_tool(self):
        """Return True if at least one PDF merge tool (pypdf, qpdf, or pdfunite) is available."""
        return (
            self._import_pypdf() is not None
            or bool(shutil.which("qpdf"))
            or bool(shutil.which("pdfunite"))
        )

    def _merge_pdfs(self, pdf_paths, output_pdf):
        """
        Merge per-page PDFs in order while preserving each page's individual size.
        Preference order: pypdf -> qpdf -> pdfunite.
        """
        pypdf_mod = self._import_pypdf()
        if pypdf_mod is not None:
            writer = pypdf_mod.PdfWriter()
            for pdf_path in pdf_paths:
                writer.append(pdf_path)
            with open(output_pdf, "wb") as fh:
                writer.write(fh)
            return

        qpdf_bin = shutil.which("qpdf")
        if qpdf_bin:
            cmd = [qpdf_bin, "--empty", "--pages", *pdf_paths, "--", output_pdf]
            res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            if res.returncode != 0 or not os.path.isfile(output_pdf):
                err = self._filter_stderr(res.stderr) or res.stdout.strip() or "no error output"
                raise RuntimeError(f"qpdf failed to merge PDFs (exit code {res.returncode}): {err}")
            return

        pdfunite_bin = shutil.which("pdfunite")
        if pdfunite_bin:
            cmd = [pdfunite_bin, *pdf_paths, output_pdf]
            res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            if res.returncode != 0 or not os.path.isfile(output_pdf):
                err = self._filter_stderr(res.stderr) or res.stdout.strip() or "no error output"
                raise RuntimeError(
                    f"pdfunite failed to merge PDFs (exit code {res.returncode}): {err}"
                )
            return

        raise _NoPdfMergeToolError(
            "Cannot merge multi-page PDF: none of the supported PDF merge tools are available. "
            "Install 'pypdf' (Python package), 'qpdf', or 'pdfunite' (poppler-utils)."
        )

    @staticmethod
    def _count_pdf_pages_pure_python(pdf_path):
        """
        Count PDF pages without external tools by scanning raw bytes and
        FlateDecode /ObjStm streams (used by Cairo/Inkscape PDF 1.5+ output).
        """
        with open(pdf_path, "rb") as fh:
            data = fh.read()
        chunks = [data]
        for match in re.finditer(
            rb'<<[^>]*?/Type\s*/ObjStm[^>]*?>>\s*stream\r?\n(.*?)\r?\nendstream',
            data,
            re.DOTALL,
        ):
            try:
                chunks.append(zlib.decompress(match.group(1)))
            except zlib.error:
                pass
        combined = b"\n".join(chunks)
        page_matches = re.findall(rb'/Type\s*/Page(?![a-zA-Z])', combined)
        if page_matches:
            return len(page_matches)
        counts = [
            int(m.group(1))
            for m in re.finditer(
                rb'/Type\s*/Pages(?![a-zA-Z])[^>]*?/Count\s+(\d+)',
                combined,
                re.DOTALL,
            )
        ]
        if counts:
            return max(counts)
        return None

    def _get_pdf_page_count(self, pdf_path):
        """Return the number of pages in a PDF using pypdf, qpdf, pdfinfo, or pure-Python inspection."""
        pypdf_mod = self._import_pypdf()
        if pypdf_mod is not None:
            reader = pypdf_mod.PdfReader(pdf_path)
            return len(reader.pages)

        qpdf_bin = shutil.which("qpdf")
        if qpdf_bin:
            res = subprocess.run(
                [qpdf_bin, "--show-npages", pdf_path],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
            if res.returncode == 0 and res.stdout.strip().isdigit():
                return int(res.stdout.strip())
            err = self._filter_stderr(res.stderr) or res.stdout.strip()
            raise RuntimeError(f"qpdf failed to inspect merged PDF page count: {err}")

        pdfinfo_bin = shutil.which("pdfinfo")
        if pdfinfo_bin:
            res = subprocess.run(
                [pdfinfo_bin, pdf_path],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
            if res.returncode == 0:
                match = re.search(r'^Pages:\s*(\d+)', res.stdout, re.MULTILINE)
                if match:
                    return int(match.group(1))
            err = self._filter_stderr(res.stderr) or res.stdout.strip()
            raise RuntimeError(f"pdfinfo failed to inspect merged PDF page count: {err}")

        pure_count = self._count_pdf_pages_pure_python(pdf_path)
        if pure_count is not None:
            return pure_count

        raise RuntimeError(
            "Cannot verify merged PDF page count: install 'pypdf', 'qpdf', or 'pdfinfo'."
        )

    def _export_multipage_pdf_native(self, inkscape_bin, temp_svg, staged_pdf, expected_pages):
        """
        Fallback for environments without PDF merge tools (pypdf/qpdf/pdfunite),
        such as stock Windows/macOS Inkscape bundles: use Inkscape's built-in
        multi-page PDF export and verify that the page count matches <inkscape:page>.

        Note: Inkscape 1.2+ exports all pages to PDF by default when --export-page
        is omitted; on Inkscape 1.4 passing --export-page=all can export only page 1,
        so we try omitting --export-page first and fall back to --export-page=all if
        the page count does not match.
        """
        self._run_inkscape_export(inkscape_bin, temp_svg, staged_pdf, page_index=None)
        actual_count = self._get_pdf_page_count(staged_pdf)
        if actual_count != expected_pages:
            try:
                self._run_inkscape_export(inkscape_bin, temp_svg, staged_pdf, page_index="all")
                actual_count = self._get_pdf_page_count(staged_pdf)
            except RuntimeError:
                pass

        if actual_count != expected_pages:
            raise RuntimeError(
                f"Native Inkscape multi-page PDF export page count mismatch: "
                f"expected {expected_pages}, got {actual_count}. "
                "Install 'pypdf', 'qpdf', or 'pdfunite' for per-page PDF merging."
            )

    @staticmethod
    def _atomic_move_files(src_dst_pairs):
        """
        Move completed temp files to final destination paths without leaving partial files on failure.
        Copies each file to a temporary file inside the target directory, then atomically replaces.
        """
        staged_in_target = []
        try:
            for src_path, dst_path in src_dst_pairs:
                dst_dir = os.path.dirname(os.path.abspath(dst_path))
                fd, tmp_dst = tempfile.mkstemp(prefix=".afterburner_export_", dir=dst_dir)
                os.close(fd)
                shutil.copy2(src_path, tmp_dst)
                staged_in_target.append((tmp_dst, dst_path))

            for tmp_dst, dst_path in staged_in_target:
                os.replace(tmp_dst, dst_path)
        except Exception:
            for tmp_dst, _ in staged_in_target:
                if os.path.exists(tmp_dst):
                    try:
                        os.unlink(tmp_dst)
                    except OSError:
                        pass
            raise

    def perform_export(self, svg_tree, output_destination):
        """
        Export an SVG tree to PDF or EPS file(s) using the Inkscape CLI.

        Does not mutate svg_tree. Returns a list of written output file paths.
        """
        if not output_destination or not str(output_destination).strip():
            raise ValueError("Output destination path must not be empty.")

        final_dest = self._normalize_output_path(os.path.abspath(output_destination))
        target_dir = os.path.dirname(final_dest)
        if not os.path.isdir(target_dir):
            raise IOError(f"Output directory '{target_dir}' does not exist.")

        inkscape_bin = self.find_inkscape()
        if not inkscape_bin:
            raise RuntimeError(
                "Inkscape (>= 1.2) executable was not found. Checked INKSCAPE_COMMAND, PATH, "
                "and standard installation locations."
            )

        self.check_inkscape_version(inkscape_bin)

        work_tree = self._clone_svg_tree(svg_tree)
        work_root = work_tree.getroot()

        if self.dpi_normalization:
            self.normalize_viewport_units(work_root)

        pages = self.extract_inkscape_pages(work_root)
        has_explicit_pages = not pages[0].get('implicit', False)

        with tempfile.TemporaryDirectory(prefix="afterburner_export_") as temp_dir:
            temp_svg = os.path.join(temp_dir, "normalized.svg")
            work_tree.write(temp_svg, encoding="utf-8", xml_declaration=True)

            if self.export_format == "pdf":
                if self.export_multipage and has_explicit_pages and len(pages) > 1:
                    staged_pdf = os.path.join(temp_dir, "merged.pdf")
                    if self._has_pdf_merge_tool():
                        per_page_pdfs = []
                        for page in pages:
                            page_pdf = os.path.join(temp_dir, f"tmp_p{page['index']}.pdf")
                            self._run_inkscape_export(
                                inkscape_bin, temp_svg, page_pdf, page_index=page['index']
                            )
                            per_page_pdfs.append(page_pdf)

                        try:
                            self._merge_pdfs(per_page_pdfs, staged_pdf)
                        except _NoPdfMergeToolError:
                            self._export_multipage_pdf_native(
                                inkscape_bin, temp_svg, staged_pdf, len(pages)
                            )
                        else:
                            actual_count = self._get_pdf_page_count(staged_pdf)
                            if actual_count != len(pages):
                                raise RuntimeError(
                                    f"Merged PDF page count mismatch: expected {len(pages)}, got {actual_count}."
                                )
                    else:
                        self._export_multipage_pdf_native(
                            inkscape_bin, temp_svg, staged_pdf, len(pages)
                        )
                else:
                    staged_pdf = os.path.join(temp_dir, "single.pdf")
                    page_idx = 1 if has_explicit_pages else None
                    self._run_inkscape_export(
                        inkscape_bin, temp_svg, staged_pdf, page_index=page_idx
                    )

                self._atomic_move_files([(staged_pdf, final_dest)])
                return [final_dest]

            # EPS export (single-page format)
            if self.export_multipage and has_explicit_pages and len(pages) > 1:
                stem, _ = os.path.splitext(final_dest)
                src_dst_pairs = []
                for page in pages:
                    page_eps = os.path.join(temp_dir, f"tmp_p{page['index']}.eps")
                    self._run_inkscape_export(
                        inkscape_bin, temp_svg, page_eps, page_index=page['index']
                    )
                    dest_eps = f"{stem}-p{page['index']}.eps"
                    src_dst_pairs.append((page_eps, dest_eps))

                self._atomic_move_files(src_dst_pairs)
                return [dst for _, dst in src_dst_pairs]

            staged_eps = os.path.join(temp_dir, "single.eps")
            page_idx = 1 if has_explicit_pages else None
            self._run_inkscape_export(
                inkscape_bin, temp_svg, staged_eps, page_index=page_idx
            )
            self._atomic_move_files([(staged_eps, final_dest)])
            return [final_dest]


if inkex is not None:
    class CorelInteropExporterExtension(inkex.EffectExtension):
        def add_arguments(self, pars):
            pars.add_argument("--output_path", type=str, default="", help="Export Destination Path")
            pars.add_argument("--font_strategy", type=str, default="path", help="Font Strategy (path/embed)")
            pars.add_argument("--dpi_normalization", type=inkex.Boolean, default=True, help="Force 96 DPI mm viewport")
            pars.add_argument("--export_format", type=str, default="pdf", help="Export Format (pdf/eps)")
            pars.add_argument("--export_multipage", type=inkex.Boolean, default=True, help="Export Multi-Page Document")

        def effect(self):
            output_dest = (self.options.output_path or "").strip()
            if not output_dest:
                raise inkex.AbortExtension("Please select a valid output destination path.")

            try:
                doc_copy = copy.deepcopy(self.document)
                exporter = CorelInteropExporter(
                    font_strategy=self.options.font_strategy,
                    dpi_normalization=self.options.dpi_normalization,
                    export_format=self.options.export_format,
                    export_multipage=self.options.export_multipage,
                )
                written_files = exporter.perform_export(doc_copy, output_dest)
            except inkex.AbortExtension:
                raise
            except Exception as err:
                raise inkex.AbortExtension(f"CorelDRAW Interop Export Failed:\n{err}") from err

            files_list = "\n".join(written_files)
            inkex.errormsg(f"Success: Exported CorelDRAW compatible file(s):\n{files_list}")


def _parse_bool_arg(value):
    val = str(value).strip().lower()
    if val in ("true", "1", "yes"):
        return True
    if val in ("false", "0", "no"):
        return False
    raise argparse.ArgumentTypeError(f"Expected boolean value, got {value!r}")


def _run_standalone_cli(argv):
    parser = argparse.ArgumentParser(description="Afterburner CorelDRAW Interop Exporter")
    parser.add_argument("--output_path", type=str, required=True, help="Export Destination Path")
    parser.add_argument("--font_strategy", type=str, default="path", choices=("path", "embed"))
    parser.add_argument("--dpi_normalization", type=_parse_bool_arg, default=True)
    parser.add_argument("--export_format", type=str, default="pdf", choices=("pdf", "eps"))
    parser.add_argument("--export_multipage", type=_parse_bool_arg, default=True)
    parser.add_argument("input_file", type=str, help="Input SVG file path")
    args = parser.parse_args(argv)

    tree = ET.parse(args.input_file)
    exporter = CorelInteropExporter(
        font_strategy=args.font_strategy,
        dpi_normalization=args.dpi_normalization,
        export_format=args.export_format,
        export_multipage=args.export_multipage,
    )
    written_files = exporter.perform_export(tree, args.output_path)
    sys.stderr.write("Success: Exported CorelDRAW compatible file(s):\n" + "\n".join(written_files) + "\n")


if __name__ == "__main__":
    if inkex is not None and len(sys.argv) > 1:
        CorelInteropExporterExtension().run()
    elif len(sys.argv) > 1:
        try:
            _run_standalone_cli(sys.argv[1:])
        except Exception as exc:
            sys.stderr.write(f"CorelDRAW Interop Export Failed:\n{exc}\n")
            sys.exit(1)
