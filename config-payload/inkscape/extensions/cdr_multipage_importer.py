#!/usr/bin/env python3
"""
Afterburner v2.1: Multi-Page CorelDRAW (.cdr) Importer for Inkscape
------------------------------------------------------------------
Extracts multi-page CorelDRAW (.cdr) documents using libcdr-tools (cdr2xhtml)
or LibreOffice + per-page PDF-to-SVG splitting (pdftocairo / pdf2svg / Inkscape),
preserves <defs> and referenced resources with per-page ID namespacing, and
constructs native Inkscape 1.2+ multi-page SVG DOM nodes
(<inkscape:page> inside <sodipodi:namedview>).
"""

import argparse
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
    from inkex import etree as _inkex_etree
except ImportError:
    inkex = None
    _inkex_etree = None

try:
    from lxml import etree as _lxml_etree
except ImportError:
    _lxml_etree = None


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
_URL_REF_RE = re.compile(r'url\(\s*([\'"]?)#([^)\'"\s]+)\1\s*\)')
_CSS_ID_SEL_RE = re.compile(r'#([A-Za-z_][A-Za-z0-9_.:-]*)(?=[\s,{.:>+~\[])')

_RESOURCE_LOCAL_TAGS = frozenset({
    'style',
    'linearGradient',
    'radialGradient',
    'clipPath',
    'mask',
    'filter',
    'pattern',
    'symbol',
    'marker',
})
_NON_VISUAL_LOCAL_TAGS = frozenset({
    'namedview',
    'metadata',
    'defs',
    'title',
    'desc',
})


def natural_sort_key(s):
    """Sort strings containing numbers in human/natural order (page1, page2, page10)."""
    return [int(text) if text.isdigit() else text.lower() for text in re.split(r'(\d+)', s)]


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
      1. INKSCAPE_COMMAND environment variable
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


def find_soffice():
    """
    Locate LibreOffice (soffice / libreoffice) across operating systems.

    Search order:
      1. PATH via shutil.which (soffice, libreoffice)
      2. Well-known macOS, Windows, and Linux Snap paths
    """
    for name in ('soffice', 'libreoffice'):
        found = shutil.which(name)
        if found:
            return found

    well_known_paths = (
        '/Applications/LibreOffice.app/Contents/MacOS/soffice',
        r'C:\Program Files\LibreOffice\program\soffice.exe',
        r'C:\Program Files (x86)\LibreOffice\program\soffice.exe',
        '/snap/bin/libreoffice',
    )
    for candidate in well_known_paths:
        if _is_executable_file(candidate):
            return candidate

    return None


def find_cdr2xhtml():
    """Locate the cdr2xhtml binary from libcdr-tools."""
    return shutil.which('cdr2xhtml')


def find_pdf_splitters():
    """
    Return available PDF-to-SVG page splitters in preference order:
    pdftocairo -> pdf2svg -> inkscape.
    """
    splitters = []
    pdftocairo_bin = shutil.which('pdftocairo')
    if pdftocairo_bin:
        splitters.append(('pdftocairo', pdftocairo_bin))

    pdf2svg_bin = shutil.which('pdf2svg')
    if pdf2svg_bin:
        splitters.append(('pdf2svg', pdf2svg_bin))

    inkscape_bin = find_inkscape()
    if inkscape_bin:
        splitters.append(('inkscape', inkscape_bin))

    return splitters


def _local_tag(tag):
    """Return the local XML tag name without any '{namespace}' prefix."""
    if not isinstance(tag, str):
        return ''
    if '}' in tag:
        return tag.rsplit('}', 1)[1]
    return tag


def _fmt_num(val):
    """Format a float cleanly for SVG coordinates/dimensions without -0.0 or float noise."""
    rounded = round(float(val), 4)
    if rounded == 0.0:
        rounded = 0.0
    return str(rounded)


def _filter_stderr(stderr_text):
    """Strip noisy GTK/AT-SPI/dbind warnings from Inkscape/LibreOffice stderr."""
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


def _etree_for_element(elem):
    """
    Return the consistent ElementTree implementation (lxml via inkex or stdlib xml.etree)
    matching elem so we never mix ET and lxml nodes in the same DOM tree.
    """
    if elem is not None:
        if isinstance(elem, ET.Element):
            return ET
        if _inkex_etree is not None:
            el_cls = getattr(_inkex_etree, '_Element', None)
            if el_cls is not None and isinstance(elem, el_cls):
                return _inkex_etree
        if _lxml_etree is not None and isinstance(elem, _lxml_etree._Element):
            return _lxml_etree
        if 'lxml' in type(elem).__module__:
            return _inkex_etree or _lxml_etree or ET
        return ET

    if _inkex_etree is not None:
        return _inkex_etree
    return ET


def _is_lxml_etree(etree_mod):
    """Return True if etree_mod is an lxml.etree-compatible module."""
    return hasattr(etree_mod, 'XMLParser') and hasattr(etree_mod, '_Element')


def _create_svg_root(etree_mod):
    """Create a fresh <svg> root element using etree_mod with proper namespace bindings."""
    svg_tag = f"{{{NAMESPACES['svg']}}}svg"
    if _is_lxml_etree(etree_mod):
        nsmap = {
            None: NAMESPACES['svg'],
            'inkscape': NAMESPACES['inkscape'],
            'sodipodi': NAMESPACES['sodipodi'],
            'xlink': NAMESPACES['xlink'],
        }
        return etree_mod.Element(svg_tag, {'version': '1.1'}, nsmap=nsmap)
    return etree_mod.Element(svg_tag, {'version': '1.1'})


def _parse_svg_root(svg_path, etree_mod):
    """Parse an SVG file using the exact etree_mod of the target tree."""
    if _is_lxml_etree(etree_mod):
        parser = etree_mod.XMLParser(huge_tree=True)
        return etree_mod.parse(svg_path, parser).getroot()
    return etree_mod.parse(svg_path).getroot()


def _serialize_svg_bytes(root, xml_declaration=True):
    """Serialize an ET or lxml SVG root element to UTF-8 XML bytes."""
    etree_mod = _etree_for_element(root)
    if _is_lxml_etree(etree_mod):
        return etree_mod.tostring(root, encoding='utf-8', xml_declaration=xml_declaration)
    return ET.tostring(root, encoding='utf-8', xml_declaration=xml_declaration)


class CdrMultiPageImporter:
    """Core logic for extracting multi-page CDR files and building Inkscape multi-page SVG DOM."""

    def __init__(self, target_dpi=300, page_margin=20.0, extract_multipage=True):
        self.target_dpi = target_dpi
        self.page_margin = float(page_margin)
        self.extract_multipage = bool(extract_multipage)

    @staticmethod
    def find_inkscape():
        return find_inkscape()

    @staticmethod
    def find_soffice():
        return find_soffice()

    @staticmethod
    def find_cdr2xhtml():
        return find_cdr2xhtml()

    @staticmethod
    def find_pdf_splitters():
        return find_pdf_splitters()

    @staticmethod
    def check_system_dependencies(extract_multipage=True):
        """
        Verify presence of CDR conversion tools.

        Note: Inkscape's built-in CDR import only imports page 1, so when
        extract_multipage=True we require either:
          - cdr2xhtml (libcdr-tools), OR
          - LibreOffice (soffice/libreoffice) + a PDF page splitter (pdftocairo, pdf2svg, or Inkscape).

        When extract_multipage=False, Inkscape alone is accepted (imports page 1 only).
        """
        has_cdr2xhtml = bool(find_cdr2xhtml())
        has_soffice = bool(find_soffice())
        has_pdf_splitter = bool(find_pdf_splitters())
        has_inkscape = bool(find_inkscape())

        if has_cdr2xhtml or (has_soffice and has_pdf_splitter):
            return []

        if not extract_multipage and has_inkscape:
            return []

        missing = []
        if extract_multipage:
            if has_soffice and not has_pdf_splitter:
                missing.append(
                    "PDF page splitter (pdftocairo from poppler-utils, pdf2svg, or Inkscape CLI)"
                )
            else:
                missing.append(
                    "libcdr-tools (cdr2xhtml) OR LibreOffice (soffice) + a PDF page splitter "
                    "(pdftocairo, pdf2svg, or Inkscape CLI)"
                )
        else:
            missing.append(
                "libcdr-tools (cdr2xhtml), LibreOffice (soffice), or Inkscape CLI"
            )
        return missing

    @classmethod
    def format_missing_dependencies_error(cls, extract_multipage=True):
        """Return a clear, OS-specific installation guide when no capable CDR route exists."""
        missing = cls.check_system_dependencies(extract_multipage=extract_multipage)
        details = "\n".join(f"- {item}" for item in missing) if missing else "- No capable CDR converter found"
        if extract_multipage:
            return (
                "No multi-page CorelDRAW (.cdr) converter is available.\n"
                "Inkscape's built-in .cdr import only reads page 1, so multi-page import requires "
                "libcdr-tools (cdr2xhtml) or LibreOffice + a PDF page splitter.\n"
                f"Missing:\n{details}\n\n"
                "Install one of the following:\n"
                "  - Linux:   libcdr-tools (recommended, exact page sizes) or libreoffice-draw\n"
                "  - macOS:   brew install libcdr  or  LibreOffice\n"
                "  - Windows: LibreOffice\n\n"
                "Tip: Uncheck 'Extract pages into native Inkscape Multi-Page document' to import "
                "only page 1 via Inkscape."
            )
        return (
            "No CorelDRAW (.cdr) converter is available.\n"
            f"Missing:\n{details}\n\n"
            "Install one of:\n"
            "  - Linux:   libcdr-tools, libreoffice-draw, or inkscape\n"
            "  - macOS:   brew install libcdr, LibreOffice, or Inkscape\n"
            "  - Windows: LibreOffice or Inkscape"
        )

    @staticmethod
    def _import_pypdf():
        """Return the pypdf module if installed, otherwise None."""
        try:
            import pypdf
            return pypdf
        except ImportError:
            return None

    @staticmethod
    def _count_pdf_pages_pure_python(pdf_path):
        """
        Inkscape-independent pure-Python PDF page count fallback.
        Scans raw PDF bytes and FlateDecode /ObjStm streams for /Type /Page objects,
        falling back to /Type /Pages /Count N if needed.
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

    @classmethod
    def get_pdf_page_count(cls, pdf_path):
        """
        Return the number of pages in a PDF.
        Preference order: pypdf -> pdfinfo -> pure-Python /Type /Page regex.
        """
        if not os.path.isfile(pdf_path):
            raise FileNotFoundError(f"PDF file not found: '{pdf_path}'")

        pypdf_mod = cls._import_pypdf()
        if pypdf_mod is not None:
            reader = pypdf_mod.PdfReader(pdf_path)
            count = len(reader.pages)
            if count > 0:
                return count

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
                if match and int(match.group(1)) > 0:
                    return int(match.group(1))

        count = cls._count_pdf_pages_pure_python(pdf_path)
        if count is not None and count > 0:
            return count

        raise RuntimeError(f"Unable to determine page count for PDF '{pdf_path}'.")

    def _extract_svgs_from_xhtml_text(self, xhtml_text, output_dir):
        """
        Parse XHTML output from cdr2xhtml as XML (with a tolerant fallback),
        collect all {http://www.w3.org/2000/svg}svg elements, and write each as
        page_001.svg, page_002.svg, ... with proper default-namespace serialization.
        """
        os.makedirs(output_dir, exist_ok=True)
        svg_ns = NAMESPACES['svg']
        svg_tag = f"{{{svg_ns}}}svg"
        extracted = []

        # 1. Strict XML parse with stdlib ElementTree (auto-serializes default SVG namespace)
        svg_elements = None
        try:
            doc_root = ET.fromstring(xhtml_text)
            found = [el for el in doc_root.iter() if el.tag == svg_tag or el.tag == 'svg']
            if found:
                svg_elements = ('et', found)
        except ET.ParseError:
            svg_elements = None

        # 2. Tolerant fallback via lxml recover parser if available
        if svg_elements is None and _lxml_etree is not None:
            try:
                parser = _lxml_etree.XMLParser(recover=True, huge_tree=True)
                doc_root = _lxml_etree.fromstring(xhtml_text.encode('utf-8', errors='replace'), parser=parser)
                if doc_root is not None:
                    found = [el for el in doc_root.iter() if el.tag == svg_tag or el.tag == 'svg']
                    if found:
                        svg_elements = ('lxml', found)
            except Exception:
                svg_elements = None

        if svg_elements is not None:
            kind, elems = svg_elements
            for idx, svg_el in enumerate(elems, start=1):
                page_file = os.path.join(output_dir, f"page_{idx:03d}.svg")
                if kind == 'et':
                    svg_bytes = ET.tostring(svg_el, encoding='utf-8', xml_declaration=True)
                else:
                    # Re-parse single recovered SVG with ET to normalize default SVG namespace cleanly
                    raw_xml = _lxml_etree.tostring(svg_el, encoding='utf-8')
                    try:
                        et_svg = ET.fromstring(raw_xml)
                        svg_bytes = ET.tostring(et_svg, encoding='utf-8', xml_declaration=True)
                    except ET.ParseError:
                        svg_bytes = b'<?xml version="1.0" encoding="UTF-8"?>\n' + raw_xml
                with open(page_file, 'wb') as out_f:
                    out_f.write(svg_bytes)
                extracted.append(page_file)
            return extracted

        # 3. Last-resort regex fallback for severely malformed XHTML
        svg_blocks = re.findall(
            r'(<(?:svg:)?svg\b[^>]*>.*?</(?:svg:)?svg>)',
            xhtml_text,
            re.DOTALL | re.IGNORECASE,
        )
        for idx, svg_code in enumerate(svg_blocks, start=1):
            cleaned = re.sub(r'<(/?)svg:', r'<\1', svg_code)
            cleaned = re.sub(r'\s+xmlns:svg="[^"]*"', '', cleaned)
            if 'xmlns=' not in cleaned.split('>', 1)[0]:
                cleaned = cleaned.replace('<svg', f'<svg xmlns="{svg_ns}"', 1)
            page_file = os.path.join(output_dir, f"page_{idx:03d}.svg")
            with open(page_file, 'w', encoding='utf-8') as out_f:
                out_f.write('<?xml version="1.0" encoding="UTF-8"?>\n' + cleaned)
            extracted.append(page_file)

        return extracted

    def _extract_svgs_from_html(self, html_path, output_dir):
        """Parse an XHTML/HTML file from cdr2xhtml and save each embedded SVG page."""
        with open(html_path, 'r', encoding='utf-8', errors='replace') as fh:
            content = fh.read()
        return self._extract_svgs_from_xhtml_text(content, output_dir)

    def extract_svgs_via_cdr2xhtml(self, cdr_path, output_dir):
        """
        Convert a .cdr file directly to per-page SVGs using libcdr-tools (cdr2xhtml).
        cdr2xhtml writes a single XHTML document containing one <svg:svg> per page to stdout,
        preserving exact individual CorelDRAW page dimensions.
        """
        cdr2xhtml_bin = find_cdr2xhtml()
        if not cdr2xhtml_bin:
            raise RuntimeError("cdr2xhtml (libcdr-tools) is not installed.")

        try:
            result = subprocess.run(
                [cdr2xhtml_bin, cdr_path],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding='utf-8',
                errors='replace',
            )
        except OSError as exc:
            raise RuntimeError(f"Failed to invoke cdr2xhtml: {exc}") from exc

        if result.returncode != 0:
            err = _filter_stderr(result.stderr) or result.stdout.strip() or "no error output"
            raise RuntimeError(f"cdr2xhtml failed (exit code {result.returncode}): {err}")

        if not result.stdout or not result.stdout.strip():
            raise RuntimeError("cdr2xhtml succeeded but produced empty stdout.")

        svg_files = self._extract_svgs_from_xhtml_text(result.stdout, output_dir)
        if not svg_files:
            raise RuntimeError("cdr2xhtml output contained no <svg> page elements.")

        return svg_files

    def convert_cdr_to_pdf(self, cdr_path, output_dir):
        """
        Convert a .cdr file to an intermediate multi-page PDF via LibreOffice Draw.

        Limitation: LibreOffice's libcdr Draw PDF export preserves every page in a
        multi-page .cdr, but mixed individual page sizes may not be preserved exactly
        (Draw may normalize pages to a uniform canvas size). Prefer cdr2xhtml when
        available for exact per-page dimensions.
        """
        soffice_bin = find_soffice()
        if not soffice_bin:
            raise RuntimeError(
                "LibreOffice (soffice / libreoffice) was not found in PATH or standard "
                "installation directories."
            )

        os.makedirs(output_dir, exist_ok=True)
        cmd = [soffice_bin, "--headless", "--convert-to", "pdf", "--outdir", output_dir, cdr_path]
        try:
            result = subprocess.run(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
        except OSError as exc:
            raise RuntimeError(f"Failed to invoke LibreOffice at '{soffice_bin}': {exc}") from exc

        base_name = os.path.splitext(os.path.basename(cdr_path))[0]
        pdf_path = os.path.join(output_dir, f"{base_name}.pdf")
        if result.returncode == 0 and os.path.isfile(pdf_path) and os.path.getsize(pdf_path) > 0:
            return pdf_path

        diag = _filter_stderr(result.stderr) or result.stdout.strip() or "no PDF output produced"
        raise RuntimeError(
            f"LibreOffice PDF conversion failed (exit code {result.returncode}): {diag}"
        )

    def _split_pdf_with_pdftocairo(self, binary, pdf_path, split_dir, page_count):
        """Split a PDF into per-page SVGs using pdftocairo (invoked once per page)."""
        svg_files = []
        for page_num in range(1, page_count + 1):
            out_svg = os.path.join(split_dir, f"page-{page_num}.svg")
            cmd = [binary, "-svg", "-f", str(page_num), "-l", str(page_num), pdf_path, out_svg]
            res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            if res.returncode != 0 or not os.path.isfile(out_svg) or os.path.getsize(out_svg) == 0:
                err = _filter_stderr(res.stderr) or res.stdout.strip() or "no output produced"
                raise RuntimeError(
                    f"pdftocairo failed on page {page_num}/{page_count} (exit code {res.returncode}): {err}"
                )
            svg_files.append(out_svg)
        return svg_files

    def _split_pdf_with_pdf2svg(self, binary, pdf_path, split_dir, page_count, total_pages):
        """Split a PDF into per-page SVGs using pdf2svg."""
        if page_count == total_pages:
            out_pattern = os.path.join(split_dir, "page_%d.svg")
            cmd = [binary, pdf_path, out_pattern, "all"]
        else:
            out_file = os.path.join(split_dir, "page_1.svg")
            cmd = [binary, pdf_path, out_file, "1"]

        res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        if res.returncode != 0:
            err = _filter_stderr(res.stderr) or res.stdout.strip() or "no output produced"
            raise RuntimeError(f"pdf2svg failed (exit code {res.returncode}): {err}")

        svg_files = sorted(
            [
                os.path.join(split_dir, f)
                for f in os.listdir(split_dir)
                if f.endswith(".svg") and os.path.isfile(os.path.join(split_dir, f))
                and os.path.getsize(os.path.join(split_dir, f)) > 0
            ],
            key=natural_sort_key,
        )
        return svg_files

    def _split_pdf_with_inkscape(self, binary, pdf_path, split_dir, page_count):
        """Split a PDF into per-page SVGs using Inkscape's built-in PDF import (--pages=N)."""
        svg_files = []
        for page_num in range(1, page_count + 1):
            out_svg = os.path.join(split_dir, f"page-{page_num}.svg")
            cmd = [
                binary,
                f"--pages={page_num}",
                pdf_path,
                "--export-type=svg",
                f"--export-filename={out_svg}",
            ]
            res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            if res.returncode != 0 or not os.path.isfile(out_svg) or os.path.getsize(out_svg) == 0:
                err = _filter_stderr(res.stderr) or res.stdout.strip() or "no output produced"
                raise RuntimeError(
                    f"Inkscape PDF import failed on page {page_num}/{page_count} "
                    f"(exit code {res.returncode}): {err}"
                )
            svg_files.append(out_svg)
        return svg_files

    def extract_pdf_pages_to_svg(self, input_container_path, output_dir, splitter=None):
        """
        Split a multi-page PDF (or XHTML container) into individual SVG files in natural page order.

        Preference order for PDF splitting:
          1. pdftocairo (-svg -f N -l N per page)
          2. pdf2svg (in.pdf page_%d.svg all)
          3. inkscape (--pages=N in.pdf --export-type=svg --export-filename=page-N.svg)

        Verifies that the returned SVG file count equals the expected page count, else raises.
        """
        lower_path = input_container_path.lower()
        if lower_path.endswith(".html") or lower_path.endswith(".xhtml"):
            svg_files = self._extract_svgs_from_html(input_container_path, output_dir)
            if not svg_files:
                raise RuntimeError(f"No <svg> pages found in '{input_container_path}'.")
            return svg_files if self.extract_multipage else svg_files[:1]

        total_pages = self.get_pdf_page_count(input_container_path)
        expected_pages = total_pages if self.extract_multipage else 1

        available = find_pdf_splitters()
        if splitter is not None:
            available = [(name, path) for name, path in available if name == splitter]
            if not available:
                raise RuntimeError(f"Requested PDF splitter '{splitter}' is not installed.")
        elif not available:
            raise RuntimeError(
                "No PDF-to-SVG page splitter is available. Install 'pdftocairo' (poppler-utils), "
                "'pdf2svg', or Inkscape CLI."
            )

        errors = []
        for name, binary in available:
            split_dir = os.path.join(output_dir, f"split_{name}")
            if os.path.exists(split_dir):
                shutil.rmtree(split_dir)
            os.makedirs(split_dir, exist_ok=True)
            try:
                if name == 'pdftocairo':
                    svg_files = self._split_pdf_with_pdftocairo(
                        binary, input_container_path, split_dir, expected_pages
                    )
                elif name == 'pdf2svg':
                    svg_files = self._split_pdf_with_pdf2svg(
                        binary, input_container_path, split_dir, expected_pages, total_pages
                    )
                elif name == 'inkscape':
                    svg_files = self._split_pdf_with_inkscape(
                        binary, input_container_path, split_dir, expected_pages
                    )
                else:
                    continue

                svg_files = sorted(svg_files, key=natural_sort_key)
                if len(svg_files) != expected_pages:
                    raise RuntimeError(
                        f"{name} produced {len(svg_files)} SVG file(s), expected {expected_pages}."
                    )
                return svg_files
            except Exception as exc:
                errors.append(f"[{name}] {exc}")

        raise RuntimeError(
            "Failed to split PDF into per-page SVGs. Diagnostics:\n" + "\n".join(errors)
        )

    def extract_cdr_pages(self, cdr_path, output_dir):
        """
        Extract per-page SVGs from a .cdr file using the best available conversion route.

        Route preference:
          1. cdr2xhtml (libcdr-tools) — exact individual page sizes
          2. LibreOffice (soffice) -> PDF -> per-page SVG (pdftocairo / pdf2svg / Inkscape)
          3. Inkscape direct import (ONLY when extract_multipage is False; imports page 1 only)

        Returns (svg_files, route_description). Raises RuntimeError with all diagnostics on failure.
        """
        if not cdr_path or not os.path.isfile(cdr_path):
            raise FileNotFoundError(f"CorelDRAW input file does not exist: '{cdr_path}'")

        missing = self.check_system_dependencies(extract_multipage=self.extract_multipage)
        if missing:
            raise RuntimeError(
                self.format_missing_dependencies_error(extract_multipage=self.extract_multipage)
            )

        diagnostics = []

        # Route 1: cdr2xhtml (preferred — preserves exact page sizes)
        if find_cdr2xhtml():
            route1_dir = os.path.join(output_dir, "route_cdr2xhtml")
            try:
                svg_files = self.extract_svgs_via_cdr2xhtml(cdr_path, route1_dir)
                if not self.extract_multipage:
                    return svg_files[:1], "cdr2xhtml (page 1 only)"
                return svg_files, "cdr2xhtml"
            except Exception as exc:
                diagnostics.append(f"[cdr2xhtml] {exc}")

        # Route 2: LibreOffice -> PDF -> per-page SVG
        if find_soffice() and find_pdf_splitters():
            route2_dir = os.path.join(output_dir, "route_libreoffice")
            try:
                pdf_path = self.convert_cdr_to_pdf(cdr_path, route2_dir)
                svg_files = self.extract_pdf_pages_to_svg(pdf_path, route2_dir)
                label = (
                    "LibreOffice -> PDF -> SVG"
                    if self.extract_multipage
                    else "LibreOffice -> PDF -> SVG (page 1 only)"
                )
                return svg_files, label
            except Exception as exc:
                diagnostics.append(f"[LibreOffice] {exc}")

        # Route 3: Single-page Inkscape fallback ONLY when extract_multipage is False
        if not self.extract_multipage:
            inkscape_bin = find_inkscape()
            if inkscape_bin:
                route3_dir = os.path.join(output_dir, "route_inkscape_page1")
                os.makedirs(route3_dir, exist_ok=True)
                page1_svg = os.path.join(route3_dir, "page-1.svg")
                cmd = [
                    inkscape_bin,
                    cdr_path,
                    "--export-type=svg",
                    f"--export-filename={page1_svg}",
                ]
                try:
                    res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
                    if res.returncode == 0 and os.path.isfile(page1_svg) and os.path.getsize(page1_svg) > 0:
                        return [page1_svg], "Inkscape direct import (page 1 only)"
                    err = _filter_stderr(res.stderr) or res.stdout.strip() or "no output produced"
                    diagnostics.append(
                        f"[Inkscape page-1] exit code {res.returncode}: {err}"
                    )
                except OSError as exc:
                    diagnostics.append(f"[Inkscape page-1] {exc}")

        if not diagnostics:
            raise RuntimeError(
                self.format_missing_dependencies_error(extract_multipage=self.extract_multipage)
            )
        raise RuntimeError(
            "All available CorelDRAW conversion routes failed. Diagnostics:\n"
            + "\n".join(diagnostics)
        )

    @staticmethod
    def _parse_svg_length_px(raw_value):
        """
        Parse an SVG length string (px, pt, in, mm, cm, pc, or unitless=px at 96 DPI)
        and return its value in px, or None if missing/empty/percentage.
        """
        if raw_value is None or not raw_value.strip():
            return None
        match = _SVG_LENGTH_RE.match(raw_value)
        if not match:
            raise ValueError(f"Invalid SVG length value: {raw_value!r}")
        num_str, unit = match.group(1), match.group(2).lower()
        val = float(num_str)
        if not math.isfinite(val) or val <= 0:
            raise ValueError(f"SVG length must be finite and positive: {raw_value!r}")
        if unit == '%':
            return None
        if unit not in UNIT_TO_PX:
            raise ValueError(f"Unsupported SVG length unit {unit!r} in {raw_value!r}")
        return val * UNIT_TO_PX[unit]

    @staticmethod
    def _parse_viewbox(viewbox_str):
        """Parse an SVG viewBox string into (min_x, min_y, width, height) floats, or None."""
        if viewbox_str is None or not viewbox_str.strip():
            return None
        parts = [p for p in re.split(r'[\s,]+', viewbox_str.strip()) if p]
        if len(parts) != 4:
            raise ValueError(f"Invalid SVG viewBox: {viewbox_str!r}")
        vals = tuple(float(p) for p in parts)
        if not all(math.isfinite(v) for v in vals) or vals[2] <= 0 or vals[3] <= 0:
            raise ValueError(f"SVG viewBox dimensions must be finite and positive: {viewbox_str!r}")
        return vals

    @classmethod
    def _extract_page_geometry(cls, page_root):
        """
        Return (page_width_px, page_height_px, viewbox_tuple_or_None) for an SVG page root.
        All returned dimensions are in root user units (96 DPI px).
        """
        vb = cls._parse_viewbox(page_root.get('viewBox'))
        w_px = cls._parse_svg_length_px(page_root.get('width'))
        h_px = cls._parse_svg_length_px(page_root.get('height'))

        if w_px is None:
            if vb is None:
                raise ValueError("Page SVG is missing both a valid 'width' attribute and 'viewBox'.")
            w_px = vb[2]
        if h_px is None:
            if vb is None:
                raise ValueError("Page SVG is missing both a valid 'height' attribute and 'viewBox'.")
            h_px = vb[3]

        return w_px, h_px, vb

    @staticmethod
    def _has_visual_content(elem):
        """Return True if elem or any descendant contains non-empty visual SVG elements."""
        for child in elem:
            local = _local_tag(child.tag)
            if not local or local in _NON_VISUAL_LOCAL_TAGS:
                continue
            if local == 'g':
                if CdrMultiPageImporter._has_visual_content(child):
                    return True
            else:
                return True
        return False

    @staticmethod
    def _collect_existing_ids(root):
        """Return a set of all id attribute values currently in root."""
        ids = set()
        for el in root.iter():
            el_id = el.get('id')
            if el_id:
                ids.add(el_id)
        return ids

    @staticmethod
    def _allocate_unique_id(base_id, existing_ids):
        """Return base_id if unused, otherwise append a numeric suffix until unique."""
        candidate = base_id
        counter = 2
        while candidate in existing_ids:
            candidate = f"{base_id}_{counter}"
            counter += 1
        existing_ids.add(candidate)
        return candidate

    @classmethod
    def _namespace_page_ids(cls, page_root, page_prefix, existing_ids):
        """
        Prefix every element id inside page_root with page_prefix (avoiding collisions
        with existing_ids), and rewrite all local references:
          - href / xlink:href ("#id")
          - url(#id) inside any attribute value (fill, stroke, clip-path, mask, filter, style, ...)
          - url(#id) and #id selectors inside <style> text
        """
        id_map = {}

        # Pass 1: collect and rewrite every id attribute in kept subtrees
        for child in page_root:
            local = _local_tag(child.tag)
            if local in ('namedview', 'metadata'):
                continue
            for el in child.iter():
                old_id = el.get('id')
                if not old_id:
                    continue
                new_id = cls._allocate_unique_id(f"{page_prefix}{old_id}", existing_ids)
                if old_id not in id_map:
                    id_map[old_id] = new_id
                el.set('id', new_id)

        if not id_map:
            return

        xlink_href = f"{{{NAMESPACES['xlink']}}}href"

        def _replace_url(match):
            quote, ref_id = match.group(1), match.group(2)
            mapped = id_map.get(ref_id)
            if mapped is None:
                return match.group(0)
            return f"url({quote}#{mapped}{quote})"

        def _replace_css_id(match):
            ref_id = match.group(1)
            mapped = id_map.get(ref_id)
            if mapped is None:
                return match.group(0)
            return f"#{mapped}"

        # Pass 2: rewrite all local ID references in attributes and <style> blocks
        for child in page_root:
            local = _local_tag(child.tag)
            if local in ('namedview', 'metadata'):
                continue
            for el in child.iter():
                for attr_name, attr_val in list(el.attrib.items()):
                    if not isinstance(attr_val, str):
                        continue
                    if attr_name in ('href', xlink_href):
                        if attr_val.startswith('#'):
                            ref_id = attr_val[1:]
                            if ref_id in id_map:
                                el.set(attr_name, f"#{id_map[ref_id]}")
                    elif 'url(' in attr_val:
                        new_val = _URL_REF_RE.sub(_replace_url, attr_val)
                        if new_val != attr_val:
                            el.set(attr_name, new_val)

                if _local_tag(el.tag) == 'style' and el.text:
                    updated_css = _URL_REF_RE.sub(_replace_url, el.text)
                    updated_css = _CSS_ID_SEL_RE.sub(_replace_css_id, updated_css)
                    el.text = updated_css

    def build_multipage_svg(self, svg_file_list, base_root=None):
        """
        Construct an Inkscape 1.2+ multi-page SVG tree from per-page SVG files.

        - Uses one consistent etree implementation matching base_root (lxml/inkex or xml.etree).
        - Preserves <defs>, <style>, gradients, clipPaths, masks, filters, and symbols,
          namespacing IDs per page ('p{N}-') and rewriting all href/xlink:href and url(#id)
          references so nothing collides across pages.
        - Parses SVG length units (px, pt, in, mm, cm, pc, unitless=px at 96 DPI) and scales
          each page's content from its viewBox into root user units (px).
        - Writes <inkscape:page> elements with namespaced inkscape:label attributes stacked
          left to right with page_margin spacing.
        - When base_root is blank/empty, replaces any empty default page entries; when base_root
          already contains artwork or pages, appends new pages to the right of existing content.
        """
        etree_mod = _etree_for_element(base_root)

        if base_root is None:
            root = _create_svg_root(etree_mod)
            is_blank = True
        else:
            root = base_root
            is_blank = not self._has_visual_content(root)

        if not svg_file_list:
            return root

        namedview_tag = f"{{{NAMESPACES['sodipodi']}}}namedview"
        page_tag = f"{{{NAMESPACES['inkscape']}}}page"
        defs_tag = f"{{{NAMESPACES['svg']}}}defs"
        g_tag = f"{{{NAMESPACES['svg']}}}g"
        inkscape_label_attr = f"{{{NAMESPACES['inkscape']}}}label"
        inkscape_groupmode_attr = f"{{{NAMESPACES['inkscape']}}}groupmode"
        inkscape_doc_units_attr = f"{{{NAMESPACES['inkscape']}}}document-units"

        existing_ids = self._collect_existing_ids(root)

        namedview = root.find(namedview_tag)
        if namedview is None:
            nv_id = self._allocate_unique_id('namedview1', existing_ids)
            namedview = etree_mod.Element(namedview_tag, {
                'id': nv_id,
                inkscape_doc_units_attr: 'px',
            })
            root.insert(0, namedview)
        elif is_blank:
            namedview.set(inkscape_doc_units_attr, 'px')

        existing_pages = namedview.findall(page_tag)

        # Determine starting X offset, existing canvas extent, and page numbering.
        # Blank documents start cleanly at x=0 (removing any stale empty default pages);
        # non-empty documents preserve existing content/pages and place imported pages to the right.
        if is_blank:
            for old_page in existing_pages:
                old_id = old_page.get('id')
                if old_id:
                    existing_ids.discard(old_id)
                namedview.remove(old_page)
            current_x_offset = 0.0
            overall_max_x = 0.0
            overall_max_y = 0.0
            next_page_num = 1
        else:
            existing_max_x = 0.0
            existing_max_y = 0.0
            if existing_pages:
                for p in existing_pages:
                    try:
                        px = float(p.get('x', '0'))
                        py = float(p.get('y', '0'))
                        pw = float(p.get('width', '0'))
                        ph = float(p.get('height', '0'))
                        existing_max_x = max(existing_max_x, px + pw)
                        existing_max_y = max(existing_max_y, py + ph)
                    except ValueError:
                        pass
                next_page_num = len(existing_pages) + 1
            else:
                try:
                    existing_max_x, existing_max_y, _ = self._extract_page_geometry(root)
                except ValueError:
                    existing_max_x, existing_max_y = 0.0, 0.0
                next_page_num = 1

            current_x_offset = (
                existing_max_x + self.page_margin if existing_max_x > 0 else 0.0
            )
            overall_max_x = existing_max_x
            overall_max_y = existing_max_y

        # Locate or create a root <defs> element to host per-page resources
        defs_node = root.find(defs_tag)
        if defs_node is None:
            defs_node = root.find('defs')
        if defs_node is None:
            defs_id = self._allocate_unique_id('defs1', existing_ids)
            defs_node = etree_mod.Element(defs_tag, {'id': defs_id})
            nv_idx = list(root).index(namedview)
            root.insert(nv_idx + 1, defs_node)

        first_page_w = None
        first_page_h = None

        for offset_idx, svg_path in enumerate(svg_file_list):
            page_num = next_page_num + offset_idx
            page_root = _parse_svg_root(svg_path, etree_mod)

            page_width, page_height, vb = self._extract_page_geometry(page_root)
            if first_page_w is None:
                first_page_w = page_width
                first_page_h = page_height

            # Namespace all IDs and references inside this page to avoid cross-page collisions
            self._namespace_page_ids(page_root, f"p{page_num}-", existing_ids)

            page_id = self._allocate_unique_id(f"page_{page_num}", existing_ids)
            etree_mod.SubElement(namedview, page_tag, {
                'x': _fmt_num(current_x_offset),
                'y': '0',
                'width': _fmt_num(page_width),
                'height': _fmt_num(page_height),
                inkscape_label_attr: f"Page {page_num}",
                'id': page_id,
            })

            # Build transform mapping page viewBox coordinates into root px coordinates
            transform_parts = [f"translate({_fmt_num(current_x_offset)}, 0)"]
            if vb is not None:
                min_x, min_y, vb_w, vb_h = vb
                kx = page_width / vb_w
                ky = page_height / vb_h
                if not (
                    math.isclose(kx, 1.0, rel_tol=1e-5, abs_tol=1e-5)
                    and math.isclose(ky, 1.0, rel_tol=1e-5, abs_tol=1e-5)
                ):
                    if math.isclose(kx, ky, rel_tol=1e-4, abs_tol=1e-4):
                        transform_parts.append(f"scale({kx:.6f})")
                    else:
                        transform_parts.append(f"scale({kx:.6f}, {ky:.6f})")
                if abs(min_x) > 1e-6 or abs(min_y) > 1e-6:
                    transform_parts.append(f"translate({-min_x:.6f}, {-min_y:.6f})")

            layer_id = self._allocate_unique_id(f"layer_page_{page_num}", existing_ids)
            layer_node = etree_mod.SubElement(root, g_tag, {
                inkscape_groupmode_attr: 'layer',
                inkscape_label_attr: f"Page {page_num} Content",
                'id': layer_id,
                'transform': " ".join(transform_parts),
            })

            for child in list(page_root):
                local = _local_tag(child.tag)
                if local in ('namedview', 'metadata'):
                    continue
                if local == 'defs':
                    for def_item in list(child):
                        defs_node.append(def_item)
                elif local in _RESOURCE_LOCAL_TAGS:
                    defs_node.append(child)
                else:
                    layer_node.append(child)

            overall_max_x = max(overall_max_x, current_x_offset + page_width)
            overall_max_y = max(overall_max_y, page_height)
            current_x_offset += page_width + self.page_margin

        # In Inkscape 1.2+, Page 1's bounding box is tied to the root <svg> viewport
        # (Inkscape overwrites <inkscape:page> #1 width/height with the root <svg>
        # width/height/viewBox on load and PDF export). Setting the root viewport to
        # Page 1's px dimensions keeps Page 1 exact while Pages 2..N extend to the right
        # in the same 1:1 px user-unit coordinate space.
        if is_blank and first_page_w is not None and first_page_h is not None:
            p1_w_str = _fmt_num(first_page_w)
            p1_h_str = _fmt_num(first_page_h)
            root.set('width', p1_w_str)
            root.set('height', p1_h_str)
            root.set('viewBox', f"0 0 {p1_w_str} {p1_h_str}")
        elif not root.get('viewBox') and overall_max_x > 0 and overall_max_y > 0:
            total_w_str = _fmt_num(overall_max_x)
            max_h_str = _fmt_num(overall_max_y)
            root.set('width', total_w_str)
            root.set('height', max_h_str)
            root.set('viewBox', f"0 0 {total_w_str} {max_h_str}")

        return root

    def import_cdr(self, cdr_path, base_root=None):
        """
        End-to-end import of a .cdr file into a multi-page Inkscape SVG root.
        Returns (svg_root, imported_page_count, route_used).
        """
        with tempfile.TemporaryDirectory(prefix="afterburner_cdr_import_") as temp_dir:
            svg_files, route_used = self.extract_cdr_pages(cdr_path, temp_dir)
            root = self.build_multipage_svg(svg_files, base_root=base_root)
            return root, len(svg_files), route_used


if inkex is not None:
    class CdrMultiPageImporterExtension(inkex.EffectExtension):
        def add_arguments(self, pars):
            pars.add_argument("--input_file", type=str, default="", help="Input CDR File")
            pars.add_argument(
                "--extract_multipage",
                type=inkex.Boolean,
                default=True,
                help="Extract multi-page document",
            )
            pars.add_argument("--target_dpi", type=int, default=300, help="Rendering DPI")
            pars.add_argument("--page_margin", type=float, default=20.0, help="Page Spacing Margin (px)")

        def effect(self):
            input_path = (self.options.input_file or "").strip()
            if not input_path or not os.path.isfile(input_path):
                raise inkex.AbortExtension(
                    f"Selected CorelDRAW (.cdr) input file '{input_path}' does not exist."
                )

            extract_mp = bool(self.options.extract_multipage)
            missing_deps = CdrMultiPageImporter.check_system_dependencies(
                extract_multipage=extract_mp
            )
            if missing_deps:
                raise inkex.AbortExtension(
                    CdrMultiPageImporter.format_missing_dependencies_error(
                        extract_multipage=extract_mp
                    )
                )

            importer = CdrMultiPageImporter(
                target_dpi=self.options.target_dpi,
                page_margin=self.options.page_margin,
                extract_multipage=extract_mp,
            )

            try:
                svg_root = self.document.getroot()
                _, page_count, route_used = importer.import_cdr(input_path, base_root=svg_root)
            except inkex.AbortExtension:
                raise
            except Exception as err:
                raise inkex.AbortExtension(f"Multi-Page CDR Import failed:\n{err}") from err

            inkex.errormsg(
                f"Imported {page_count} page(s) from '{os.path.basename(input_path)}' via {route_used}."
            )


def _parse_bool_arg(value):
    val = str(value).strip().lower()
    if val in ("true", "1", "yes"):
        return True
    if val in ("false", "0", "no"):
        return False
    raise argparse.ArgumentTypeError(f"Expected boolean value, got {value!r}")


def _run_standalone_cli(argv):
    parser = argparse.ArgumentParser(description="Afterburner Multi-Page CorelDRAW (.cdr) Importer")
    parser.add_argument("--input_file", type=str, required=True, help="Input CorelDRAW (.cdr) file")
    parser.add_argument("--extract_multipage", type=_parse_bool_arg, default=True)
    parser.add_argument("--target_dpi", type=int, default=300)
    parser.add_argument("--page_margin", type=float, default=20.0)
    parser.add_argument("--output", type=str, default=None, help="Optional output SVG path (default: stdout)")
    parser.add_argument("svg_file", nargs="?", default=None, help="Optional base SVG document (e.g. blank.svg)")
    args = parser.parse_args(argv)

    base_root = None
    if args.svg_file:
        base_root = ET.parse(args.svg_file).getroot()

    importer = CdrMultiPageImporter(
        target_dpi=args.target_dpi,
        page_margin=args.page_margin,
        extract_multipage=args.extract_multipage,
    )
    root, page_count, route_used = importer.import_cdr(args.input_file, base_root=base_root)
    svg_bytes = _serialize_svg_bytes(root, xml_declaration=True)

    if args.output:
        with open(args.output, "wb") as out_f:
            out_f.write(svg_bytes)
    else:
        sys.stdout.buffer.write(svg_bytes)
        sys.stdout.buffer.flush()

    sys.stderr.write(
        f"Imported {page_count} page(s) from '{os.path.basename(args.input_file)}' via {route_used}.\n"
    )


if __name__ == "__main__":
    if inkex is not None and len(sys.argv) > 1:
        CdrMultiPageImporterExtension().run()
    elif len(sys.argv) > 1:
        try:
            _run_standalone_cli(sys.argv[1:])
        except Exception as exc:
            sys.stderr.write(f"Multi-Page CDR Import failed:\n{exc}\n")
            sys.exit(1)
