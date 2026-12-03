#!/usr/bin/env python3
"""
Unit and end-to-end tests for Afterburner v2.4 PDF/EPS export extension.
Verifies SVG document normalization, physical unit scaling, text node handling,
multi-page extraction, and real Inkscape CLI PDF/EPS exports.
"""

import importlib.util
import os
import shutil
import subprocess
import sys
import tempfile
import types
import unittest
import xml.etree.ElementTree as ET

import pytest

# Add config-payload/inkscape/extensions to python path for importing
EXTENSIONS_DIR = os.path.abspath(
    os.path.join(os.path.dirname(__file__), '../config-payload/inkscape/extensions')
)
if EXTENSIONS_DIR not in sys.path:
    sys.path.insert(0, EXTENSIONS_DIR)

import export_pdf_eps
from export_pdf_eps import PdfEpsExporter, NAMESPACES, find_inkscape


MM_TO_PT = 72.0 / 25.4
HAS_INKSCAPE = find_inkscape() is not None
HAS_PDFFONTS = shutil.which("pdffonts") is not None


def _make_multipage_svg_tree(
    width="210mm",
    height="297mm",
    viewbox="0 0 210 297",
    pages=None,
    with_text=False,
):
    """Build an ET.ElementTree for an Inkscape SVG with optional pages and text."""
    vb_attr = f' viewBox="{viewbox}"' if viewbox is not None else ""
    parts = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<svg xmlns="http://www.w3.org/2000/svg"',
        '     xmlns:inkscape="http://www.inkscape.org/namespaces/inkscape"',
        '     xmlns:sodipodi="http://sodipodi.sourceforge.net/DTD/sodipodi-0.dtd"',
        f'     width="{width}" height="{height}"{vb_attr}>',
        '  <sodipodi:namedview id="namedview1">',
    ]
    if pages:
        for idx, pg in enumerate(pages, start=1):
            label = pg.get("label", f"Page {idx}")
            parts.append(
                f'    <inkscape:page id="page{idx}" x="{pg["x"]}" y="{pg["y"]}" '
                f'width="{pg["width"]}" height="{pg["height"]}" inkscape:label="{label}" />'
            )
    parts.append('  </sodipodi:namedview>')
    parts.append('  <g inkscape:groupmode="layer" inkscape:label="Layer 1">')
    parts.append('    <rect x="10" y="10" width="50" height="50" fill="#cc0000" />')
    if with_text:
        parts.append(
            '    <text x="20" y="90" font-family="DejaVu Sans" font-size="12">'
            '<tspan x="20" y="90">Afterburner Interop Text</tspan></text>'
        )
    parts.append('  </g>')
    parts.append('</svg>')
    root = ET.fromstring("\n".join(parts))
    return ET.ElementTree(root)


class TestPdfEpsExporter(unittest.TestCase):

    def setUp(self):
        self.exporter = PdfEpsExporter(
            font_strategy="path",
            dpi_normalization=True,
            export_format="pdf",
            export_multipage=True,
        )

    def create_mock_svg(self, width="800px", height="600px", with_text=True, with_pages=True):
        """Create mock SVG root element."""
        svg_xml = f"""<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg"
     xmlns:inkscape="http://www.inkscape.org/namespaces/inkscape"
     xmlns:sodipodi="http://sodipodi.sourceforge.net/DTD/sodipodi-0.dtd"
     width="{width}" height="{height}">
  <sodipodi:namedview id="namedview1">
"""
        if with_pages:
            svg_xml += """
    <inkscape:page id="page1" x="0" y="0" width="800" height="600" label="Cover Page" />
    <inkscape:page id="page2" x="820" y="0" width="800" height="600" label="Back Page" />
"""
        svg_xml += """
  </sodipodi:namedview>
  <g inkscape:groupmode="layer" inkscape:label="Layer 1">
    <rect x="10" y="10" width="200" height="100" fill="red" />
"""
        if with_text:
            svg_xml += """
    <text x="50" y="50" font-family="Arial" font-size="24">
      <tspan x="50" y="50">PDF/EPS export test</tspan>
    </text>
"""
        svg_xml += """
  </g>
</svg>
"""
        return ET.fromstring(svg_xml)

    def test_unit_conversions(self):
        """Test pixel to mm conversions."""
        mm = PdfEpsExporter.px_to_mm(377.9527559055118)
        self.assertAlmostEqual(mm, 100.0, places=2)

    def test_viewport_normalization(self):
        """Test viewport normalization to physical millimeters (mm)."""
        root = self.create_mock_svg(width="800px", height="600px")
        w_mm, h_mm = self.exporter.normalize_viewport_units(root)

        self.assertAlmostEqual(w_mm, 800.0 * 25.4 / 96.0, places=4)
        self.assertAlmostEqual(h_mm, 600.0 * 25.4 / 96.0, places=4)
        self.assertTrue(root.get('width').endswith('mm'))
        self.assertTrue(root.get('height').endswith('mm'))
        self.assertEqual(root.get('viewBox'), "0 0 800.0000 600.0000")

    def test_text_to_path_targeting(self):
        """Test counting of text nodes without mutating junk attributes."""
        root = self.create_mock_svg(with_text=True)
        count = self.exporter.convert_text_to_vector_paths(root)
        self.assertEqual(count, 2, "Expected 2 text/tspan nodes targeted for path conversion")
        bogus_attr = f"{{{NAMESPACES['inkscape']}}}export-text-to-path"
        for elem in root.iter():
            self.assertNotIn(bogus_attr, elem.attrib)

    def test_extract_inkscape_pages(self):
        """Test extraction of Inkscape 1.2+ multi-page boundaries."""
        root = self.create_mock_svg(with_pages=True)
        pages = self.exporter.extract_inkscape_pages(root)

        self.assertEqual(len(pages), 2, "Expected 2 pages extracted")
        self.assertEqual(pages[0]['label'], "Cover Page")
        self.assertEqual(pages[1]['label'], "Back Page")
        self.assertEqual(pages[1]['x'], 820.0)
        self.assertFalse(pages[0]['implicit'])


# ---------------------------------------------------------------------------
# Unit tests for normalization, page parsing, error handling, and extension
# ---------------------------------------------------------------------------

def test_normalization_preserves_mm_and_viewbox():
    """(h) A 210mm x 297mm viewBox='0 0 210 297' doc stays at 210x297mm with viewBox intact."""
    tree = _make_multipage_svg_tree(width="210mm", height="297mm", viewbox="0 0 210 297")
    root = tree.getroot()
    exporter = PdfEpsExporter()
    w_mm, h_mm = exporter.normalize_viewport_units(root)

    assert w_mm == pytest.approx(210.0, abs=1e-4)
    assert h_mm == pytest.approx(297.0, abs=1e-4)
    assert root.get("width") == "210.0000mm"
    assert root.get("height") == "297.0000mm"
    assert root.get("viewBox") == "0 0 210 297"


@pytest.mark.parametrize(
    "width,height,expected_w_mm,expected_h_mm,expected_vb",
    [
        ("800px", "600px", 800 * 25.4 / 96, 600 * 25.4 / 96, "0 0 800.0000 600.0000"),
        ("800", "600", 800 * 25.4 / 96, 600 * 25.4 / 96, "0 0 800.0000 600.0000"),
        ("10cm", "2in", 100.0, 50.8, f"0 0 {100.0 * 96 / 25.4:.4f} 192.0000"),
        ("72pt", "6pc", 25.4, 25.4, "0 0 96.0000 96.0000"),
    ],
)
def test_normalization_units_without_viewbox(width, height, expected_w_mm, expected_h_mm, expected_vb):
    """(h) Physical and px/unitless dimensions without a viewBox normalize to mm and add viewBox in px."""
    tree = _make_multipage_svg_tree(width=width, height=height, viewbox=None)
    root = tree.getroot()
    exporter = PdfEpsExporter()
    w_mm, h_mm = exporter.normalize_viewport_units(root)

    assert w_mm == pytest.approx(expected_w_mm, abs=1e-3)
    assert h_mm == pytest.approx(expected_h_mm, abs=1e-3)
    assert root.get("width") == f"{expected_w_mm:.4f}mm"
    assert root.get("height") == f"{expected_h_mm:.4f}mm"
    assert root.get("viewBox") == expected_vb


def test_normalization_percent_and_missing_with_viewbox():
    """Percent or missing width/height with a viewBox derive physical size from viewBox as px."""
    exporter = PdfEpsExporter()

    root_pct = ET.fromstring(
        '<svg xmlns="http://www.w3.org/2000/svg" width="100%" height="50%" viewBox="0 0 400 200"/>'
    )
    w_mm, h_mm = exporter.normalize_viewport_units(root_pct)
    assert w_mm == pytest.approx(400 * 25.4 / 96, abs=1e-3)
    assert h_mm == pytest.approx(200 * 25.4 / 96, abs=1e-3)
    assert root_pct.get("viewBox") == "0 0 400 200"

    root_missing = ET.fromstring(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 400 200"/>'
    )
    w2, h2 = exporter.normalize_viewport_units(root_missing)
    assert w2 == pytest.approx(400 * 25.4 / 96, abs=1e-3)
    assert h2 == pytest.approx(200 * 25.4 / 96, abs=1e-3)
    assert root_missing.get("viewBox") == "0 0 400 200"

    root_no_vb = ET.fromstring('<svg xmlns="http://www.w3.org/2000/svg" width="100%" height="100%"/>')
    with pytest.raises(ValueError, match="viewBox"):
        exporter.normalize_viewport_units(root_no_vb)


def test_extract_inkscape_pages_rejects_missing_or_invalid_attrs():
    """extract_inkscape_pages must raise ValueError instead of inventing 800x600 defaults."""
    exporter = PdfEpsExporter()

    missing_w = ET.fromstring(
        '<svg xmlns="http://www.w3.org/2000/svg" '
        'xmlns:inkscape="http://www.inkscape.org/namespaces/inkscape" '
        'xmlns:sodipodi="http://sodipodi.sourceforge.net/DTD/sodipodi-0.dtd" '
        'width="210mm" height="297mm" viewBox="0 0 210 297">'
        '<sodipodi:namedview><inkscape:page x="0" y="0" height="297"/></sodipodi:namedview></svg>'
    )
    with pytest.raises(ValueError, match="missing required 'width'"):
        exporter.extract_inkscape_pages(missing_w)

    bad_h = ET.fromstring(
        '<svg xmlns="http://www.w3.org/2000/svg" '
        'xmlns:inkscape="http://www.inkscape.org/namespaces/inkscape" '
        'xmlns:sodipodi="http://sodipodi.sourceforge.net/DTD/sodipodi-0.dtd" '
        'width="210mm" height="297mm" viewBox="0 0 210 297">'
        '<sodipodi:namedview><inkscape:page x="0" y="0" width="210" height="notanumber"/></sodipodi:namedview></svg>'
    )
    with pytest.raises(ValueError, match="invalid 'height'"):
        exporter.extract_inkscape_pages(bad_h)

    non_pos = ET.fromstring(
        '<svg xmlns="http://www.w3.org/2000/svg" '
        'xmlns:inkscape="http://www.inkscape.org/namespaces/inkscape" '
        'xmlns:sodipodi="http://sodipodi.sourceforge.net/DTD/sodipodi-0.dtd" '
        'width="210mm" height="297mm" viewBox="0 0 210 297">'
        '<sodipodi:namedview><inkscape:page x="0" y="0" width="0" height="297"/></sodipodi:namedview></svg>'
    )
    with pytest.raises(ValueError, match="non-positive 'width'"):
        exporter.extract_inkscape_pages(non_pos)


def test_extract_inkscape_pages_implicit_single_page():
    """A document without <inkscape:page> yields a single implicit page in viewBox user units."""
    exporter = PdfEpsExporter()
    tree = _make_multipage_svg_tree(width="420mm", height="594mm", viewbox="0 0 210 297", pages=None)
    pages = exporter.extract_inkscape_pages(tree.getroot())

    assert len(pages) == 1
    assert pages[0]["implicit"] is True
    assert pages[0]["x"] == 0.0
    assert pages[0]["y"] == 0.0
    assert pages[0]["width"] == 210.0
    assert pages[0]["height"] == 297.0


def test_find_inkscape_honors_env_var(tmp_path, monkeypatch):
    """INKSCAPE_COMMAND takes precedence when locating Inkscape."""
    fake_bin = tmp_path / "custom_inkscape"
    fake_bin.write_text("#!/bin/sh\necho Inkscape 1.4\n")
    fake_bin.chmod(0o755)
    monkeypatch.setenv("INKSCAPE_COMMAND", str(fake_bin))

    assert find_inkscape() == str(fake_bin)


def test_inkscape_version_below_1_2_raises(tmp_path, monkeypatch):
    """Inkscape < 1.2 must fail with a clear error and create no output files."""
    monkeypatch.setattr(PdfEpsExporter, "find_inkscape", staticmethod(lambda: "/fake/inkscape"))

    def fake_run(cmd, **kwargs):
        return subprocess.CompletedProcess(cmd, 0, stdout="Inkscape 1.1.2 (0a00cf5339, 2022-02-04)\n", stderr="")

    monkeypatch.setattr(subprocess, "run", fake_run)

    tree = _make_multipage_svg_tree()
    dest = tmp_path / "out.pdf"
    exporter = PdfEpsExporter()

    with pytest.raises(RuntimeError, match="1.2"):
        exporter.perform_export(tree, str(dest))

    assert list(tmp_path.iterdir()) == []


def test_cli_failure_includes_filtered_stderr_and_no_partial_file(tmp_path, monkeypatch):
    """Failed Inkscape CLI raises stderr without dbind/AT-SPI noise and leaves no output file."""
    monkeypatch.setattr(PdfEpsExporter, "find_inkscape", staticmethod(lambda: "/fake/inkscape"))

    def fake_run(cmd, **kwargs):
        if "--version" in cmd:
            return subprocess.CompletedProcess(cmd, 0, stdout="Inkscape 1.4 (e7c3feb100, 2024-10-09)\n", stderr="")
        noisy_stderr = (
            "(inkscape:999): dbind-WARNING **: 12:00:00: AT-SPI: Error retrieving accessibility bus address\n"
            "ERROR: Could not parse SVG document\n"
        )
        return subprocess.CompletedProcess(cmd, 1, stdout="", stderr=noisy_stderr)

    monkeypatch.setattr(subprocess, "run", fake_run)

    tree = _make_multipage_svg_tree()
    dest = tmp_path / "out.pdf"
    exporter = PdfEpsExporter()

    with pytest.raises(RuntimeError) as exc_info:
        exporter.perform_export(tree, str(dest))

    msg = str(exc_info.value)
    assert "Could not parse SVG document" in msg
    assert "dbind-WARNING" not in msg
    assert "AT-SPI:" not in msg
    assert list(tmp_path.iterdir()) == []


def test_merge_pdfs_without_any_tool_names_all_tools(tmp_path, monkeypatch):
    """When pypdf, qpdf, and pdfunite are all unavailable, error names all three tools."""
    exporter = PdfEpsExporter()
    monkeypatch.setattr(PdfEpsExporter, "_import_pypdf", staticmethod(lambda: None))
    monkeypatch.setattr(shutil, "which", lambda name: None)

    with pytest.raises(RuntimeError) as exc_info:
        exporter._merge_pdfs([str(tmp_path / "a.pdf"), str(tmp_path / "b.pdf")], str(tmp_path / "out.pdf"))

    msg = str(exc_info.value)
    assert "pypdf" in msg
    assert "qpdf" in msg
    assert "pdfunite" in msg


def test_output_suffix_normalization():
    """Output filename suffix always matches the chosen export format."""
    pdf_exp = PdfEpsExporter(export_format="pdf")
    eps_exp = PdfEpsExporter(export_format="eps")

    assert pdf_exp._normalize_output_path("/tmp/doc.pdf") == "/tmp/doc.pdf"
    assert pdf_exp._normalize_output_path("/tmp/doc.eps") == "/tmp/doc.pdf"
    assert pdf_exp._normalize_output_path("/tmp/doc") == "/tmp/doc.pdf"
    assert eps_exp._normalize_output_path("/tmp/doc.pdf") == "/tmp/doc.eps"
    assert eps_exp._normalize_output_path("/tmp/doc") == "/tmp/doc.eps"
    assert eps_exp._normalize_output_path("/tmp/my.v2") == "/tmp/my.v2.eps"


def test_extension_effect_abort_and_success_and_immutability(tmp_path, monkeypatch):
    """PdfEpsExporterExtension.effect() uses AbortExtension on error, lists files on success, and never mutates self.document."""

    class FakeAbortExtension(Exception):
        pass

    class FakeEffectExtension:
        def __init__(self):
            self.options = types.SimpleNamespace()
            self.document = None

    messages = []
    fake_inkex = types.ModuleType("inkex")
    fake_inkex.EffectExtension = FakeEffectExtension
    fake_inkex.AbortExtension = FakeAbortExtension
    fake_inkex.Boolean = bool
    fake_inkex.etree = ET
    fake_inkex.errormsg = lambda msg: messages.append(msg)

    monkeypatch.setitem(sys.modules, "inkex", fake_inkex)
    spec = importlib.util.spec_from_file_location(
        "export_pdf_eps_with_mock_inkex",
        os.path.join(EXTENSIONS_DIR, "export_pdf_eps.py"),
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    ext = mod.PdfEpsExporterExtension()
    ext.document = _make_multipage_svg_tree(width="800px", height="600px", viewbox=None, with_text=True)
    before_xml = ET.tostring(ext.document.getroot(), encoding="unicode")

    # Missing output_path -> AbortExtension
    ext.options = types.SimpleNamespace(
        output_path="",
        font_strategy="path",
        dpi_normalization=True,
        export_format="pdf",
        export_multipage=True,
    )
    with pytest.raises(FakeAbortExtension, match="destination path"):
        ext.effect()

    # Export failure -> AbortExtension
    ext.options.output_path = str(tmp_path / "fail.pdf")
    monkeypatch.setattr(
        mod.PdfEpsExporter,
        "perform_export",
        lambda self, doc, dest: (_ for _ in ()).throw(RuntimeError("boom")),
    )
    with pytest.raises(FakeAbortExtension, match=r"PDF/EPS export failed:\nboom"):
        ext.effect()

    # Export success -> errormsg lists every written file & self.document is unchanged
    fake_outputs = [str(tmp_path / "design-p1.eps"), str(tmp_path / "design-p2.eps")]
    monkeypatch.setattr(
        mod.PdfEpsExporter,
        "perform_export",
        lambda self, doc, dest: fake_outputs,
    )
    ext.options.output_path = str(tmp_path / "design.eps")
    ext.effect()

    assert len(messages) == 1
    assert "Success: Exported file(s):" in messages[0]
    assert fake_outputs[0] in messages[0]
    assert fake_outputs[1] in messages[0]
    after_xml = ET.tostring(ext.document.getroot(), encoding="unicode")
    assert after_xml == before_xml


def test_inx_file_valid_and_accurate():
    """export_pdf_eps.inx is valid XML with accurate metadata and option wording."""
    inx_path = os.path.join(EXTENSIONS_DIR, "export_pdf_eps.inx")
    root = ET.parse(inx_path).getroot()
    text_dump = ET.tostring(root, encoding="unicode")
    ns = "{http://www.inkscape.org/namespace/inkscape/extension}"

    assert root.findtext(f"{ns}name") == "PDF/EPS export"
    assert root.findtext(f"{ns}id") == "org.afterburner.export.pdfeps"
    submenus = [el.get("name") for el in root.findall(f".//{ns}submenu")]
    assert "Afterburner" in submenus
    assert "Import & Export" in submenus
    assert "PDF (multi-page vector)" in text_dump
    assert "export_pdf_eps.py" in text_dump
    assert "X3" not in text_dump
    assert "corel" not in text_dump.lower()
    assert 'mode="file_new"' in text_dump
    assert "name-p1.eps" in text_dump
    assert 'value="path"' in text_dump
    assert 'value="embed"' in text_dump
    assert "Keep Live Text with Embedded Fonts" in text_dump


# ---------------------------------------------------------------------------
# Real Inkscape CLI End-to-End Tests
# ---------------------------------------------------------------------------

THREE_PAGES_MM = [
    {"x": 0, "y": 0, "width": 210, "height": 297, "label": "A4 Portrait"},
    {"x": 220, "y": 0, "width": 100, "height": 100, "label": "Square 100"},
    {"x": 330, "y": 0, "width": 297, "height": 210, "label": "A4 Landscape"},
]


@pytest.mark.skipif(not HAS_INKSCAPE, reason="Inkscape CLI not installed")
def test_e2e_multipage_pdf_distinct_sizes(tmp_path):
    """(a) 3-page SVG with A4 portrait, 100x100mm square, A4 landscape -> 3-page PDF with matching page sizes."""
    import pypdf

    tree = _make_multipage_svg_tree(
        width="210mm",
        height="297mm",
        viewbox="0 0 210 297",
        pages=THREE_PAGES_MM,
    )
    dest = tmp_path / "multipage.pdf"
    exporter = PdfEpsExporter(
        font_strategy="path",
        dpi_normalization=True,
        export_format="pdf",
        export_multipage=True,
    )
    written = exporter.perform_export(tree, str(dest))

    assert written == [str(dest)]
    assert dest.is_file()

    reader = pypdf.PdfReader(str(dest))
    assert len(reader.pages) == 3

    expected_mm = [(210, 297), (100, 100), (297, 210)]
    for page, (exp_w_mm, exp_h_mm) in zip(reader.pages, expected_mm):
        w_pt = float(page.mediabox.width)
        h_pt = float(page.mediabox.height)
        assert abs(w_pt - exp_w_mm * MM_TO_PT) <= 1.0
        assert abs(h_pt - exp_h_mm * MM_TO_PT) <= 1.0


@pytest.mark.skipif(not HAS_INKSCAPE, reason="Inkscape CLI not installed")
def test_e2e_multipage_off_exports_first_page_only(tmp_path):
    """(b) multipage OFF exports 1 page matching the first page's size."""
    import pypdf

    tree = _make_multipage_svg_tree(
        width="210mm",
        height="297mm",
        viewbox="0 0 210 297",
        pages=THREE_PAGES_MM,
    )
    dest = tmp_path / "single_from_multi.pdf"
    exporter = PdfEpsExporter(
        font_strategy="path",
        dpi_normalization=True,
        export_format="pdf",
        export_multipage=False,
    )
    written = exporter.perform_export(tree, str(dest))

    assert written == [str(dest)]
    reader = pypdf.PdfReader(str(dest))
    assert len(reader.pages) == 1
    assert abs(float(reader.pages[0].mediabox.width) - 210 * MM_TO_PT) <= 1.0
    assert abs(float(reader.pages[0].mediabox.height) - 297 * MM_TO_PT) <= 1.0


@pytest.mark.skipif(not HAS_INKSCAPE, reason="Inkscape CLI not installed")
def test_e2e_multipage_eps_writes_per_page_files(tmp_path):
    """(c) EPS multipage writes name-p1.eps..name-p3.eps with valid PS header and BoundingBox."""
    tree = _make_multipage_svg_tree(
        width="210mm",
        height="297mm",
        viewbox="0 0 210 297",
        pages=THREE_PAGES_MM,
    )
    dest = tmp_path / "brochure.eps"
    exporter = PdfEpsExporter(
        font_strategy="path",
        dpi_normalization=True,
        export_format="eps",
        export_multipage=True,
    )
    written = exporter.perform_export(tree, str(dest))

    expected = [
        str(tmp_path / "brochure-p1.eps"),
        str(tmp_path / "brochure-p2.eps"),
        str(tmp_path / "brochure-p3.eps"),
    ]
    assert written == expected
    assert not dest.exists()

    for path in expected:
        assert os.path.isfile(path)
        content = open(path, "r", encoding="latin-1").read()
        assert content.startswith("%!PS-Adobe")
        assert "%%BoundingBox:" in content

    # EPS with multipage OFF writes the requested destination directly
    single_dest = tmp_path / "single.eps"
    exporter_single = PdfEpsExporter(
        font_strategy="path",
        dpi_normalization=True,
        export_format="eps",
        export_multipage=False,
    )
    written_single = exporter_single.perform_export(tree, str(single_dest))
    assert written_single == [str(single_dest)]
    content_single = single_dest.read_text(encoding="latin-1")
    assert content_single.startswith("%!PS-Adobe")
    assert "%%BoundingBox:" in content_single


@pytest.mark.skipif(not HAS_INKSCAPE, reason="Inkscape CLI not installed")
def test_e2e_no_inkscape_pages_exports_single_pdf(tmp_path):
    """(d) A document with no <inkscape:page> exports as a 1-page PDF."""
    import pypdf

    tree = _make_multipage_svg_tree(
        width="150mm",
        height="100mm",
        viewbox="0 0 150 100",
        pages=None,
    )
    dest = tmp_path / "implicit.pdf"
    exporter = PdfEpsExporter(export_format="pdf", export_multipage=True)
    written = exporter.perform_export(tree, str(dest))

    assert written == [str(dest)]
    reader = pypdf.PdfReader(str(dest))
    assert len(reader.pages) == 1
    assert abs(float(reader.pages[0].mediabox.width) - 150 * MM_TO_PT) <= 1.0
    assert abs(float(reader.pages[0].mediabox.height) - 100 * MM_TO_PT) <= 1.0


def test_e2e_missing_inkscape_raises_and_creates_no_file(tmp_path, monkeypatch):
    """(e) With Inkscape missing, a clear error is raised and NO file is created."""
    monkeypatch.setattr(export_pdf_eps, "find_inkscape", lambda: None)

    tree = _make_multipage_svg_tree(pages=THREE_PAGES_MM)
    dest = tmp_path / "should_not_exist.pdf"
    exporter = PdfEpsExporter()

    with pytest.raises(RuntimeError, match="Inkscape"):
        exporter.perform_export(tree, str(dest))

    assert not dest.exists()
    assert list(tmp_path.iterdir()) == []


@pytest.mark.skipif(not (HAS_INKSCAPE and HAS_PDFFONTS), reason="Inkscape or pdffonts not installed")
def test_e2e_font_strategy_path_vs_embed(tmp_path):
    """(f) 'path' strategy yields no fonts in pdffonts; 'embed' strategy embeds at least one font."""
    tree = _make_multipage_svg_tree(
        width="210mm",
        height="297mm",
        viewbox="0 0 210 297",
        pages=None,
        with_text=True,
    )

    path_pdf = tmp_path / "text_paths.pdf"
    PdfEpsExporter(font_strategy="path").perform_export(tree, str(path_pdf))
    res_path = subprocess.run(["pdffonts", str(path_pdf)], capture_output=True, text=True, check=True)
    path_font_rows = [
        ln for ln in res_path.stdout.splitlines()[2:] if ln.strip()
    ]
    assert path_font_rows == [], f"Expected no fonts with strategy='path', got: {path_font_rows}"

    embed_pdf = tmp_path / "text_embed.pdf"
    PdfEpsExporter(font_strategy="embed").perform_export(tree, str(embed_pdf))
    res_embed = subprocess.run(["pdffonts", str(embed_pdf)], capture_output=True, text=True, check=True)
    embed_font_rows = [
        ln for ln in res_embed.stdout.splitlines()[2:] if ln.strip()
    ]
    assert len(embed_font_rows) >= 1, f"Expected embedded fonts with strategy='embed', got:\n{res_embed.stdout}"
    # pdffonts columns: name, type, encoding, emb, sub, uni, object ID
    has_embedded = any(" yes " in f" {row} " for row in embed_font_rows)
    assert has_embedded, f"Expected emb=yes in pdffonts output:\n{res_embed.stdout}"


@pytest.mark.skipif(not HAS_INKSCAPE, reason="Inkscape CLI not installed")
def test_e2e_input_document_unchanged_after_export(tmp_path):
    """(g) The caller's SVG document tree must remain completely unchanged after export."""
    tree = _make_multipage_svg_tree(
        width="800px",
        height="600px",
        viewbox=None,
        pages=[
            {"x": 0, "y": 0, "width": 800, "height": 600, "label": "P1"},
            {"x": 820, "y": 0, "width": 400, "height": 400, "label": "P2"},
        ],
        with_text=True,
    )
    before_bytes = ET.tostring(tree.getroot(), encoding="utf-8")

    dest = tmp_path / "immutability.pdf"
    exporter = PdfEpsExporter(
        font_strategy="path",
        dpi_normalization=True,
        export_format="pdf",
        export_multipage=True,
    )
    written = exporter.perform_export(tree, str(dest))

    assert written == [str(dest)]
    after_bytes = ET.tostring(tree.getroot(), encoding="utf-8")
    assert after_bytes == before_bytes


@pytest.mark.skipif(not HAS_INKSCAPE, reason="Inkscape CLI not installed")
def test_e2e_viewbox_scaled_pages_preserve_sizes(tmp_path):
    """(i) viewBox-scaled docs (width=420mm, height=594mm, viewBox='0 0 210 297') preserve scaled PDF page sizes."""
    import pypdf

    scaled_pages = [
        {"x": 0, "y": 0, "width": 210, "height": 297, "label": "Scaled A3"},
        {"x": 220, "y": 0, "width": 100, "height": 100, "label": "Scaled 200mm Square"},
    ]
    tree = _make_multipage_svg_tree(
        width="420mm",
        height="594mm",
        viewbox="0 0 210 297",
        pages=scaled_pages,
    )
    dest = tmp_path / "scaled.pdf"
    exporter = PdfEpsExporter(
        font_strategy="path",
        dpi_normalization=True,
        export_format="pdf",
        export_multipage=True,
    )
    written = exporter.perform_export(tree, str(dest))

    assert written == [str(dest)]
    reader = pypdf.PdfReader(str(dest))
    assert len(reader.pages) == 2

    # Scale factor is 2mm per user unit -> 210x297 user units = 420x594mm; 100x100 = 200x200mm
    expected_mm = [(420, 594), (200, 200)]
    for page, (exp_w_mm, exp_h_mm) in zip(reader.pages, expected_mm):
        w_pt = float(page.mediabox.width)
        h_pt = float(page.mediabox.height)
        assert abs(w_pt - exp_w_mm * MM_TO_PT) <= 1.0
        assert abs(h_pt - exp_h_mm * MM_TO_PT) <= 1.0


@pytest.mark.skipif(
    not (HAS_INKSCAPE and shutil.which("qpdf") and shutil.which("pdfunite")),
    reason="Inkscape, qpdf, and pdfunite required",
)
def test_e2e_pdf_merge_fallbacks_qpdf_and_pdfunite(tmp_path, monkeypatch):
    """Verify qpdf and pdfunite fallback merge paths preserve page count and dimensions."""
    import pypdf

    tree = _make_multipage_svg_tree(
        width="210mm",
        height="297mm",
        viewbox="0 0 210 297",
        pages=THREE_PAGES_MM,
    )
    exporter = PdfEpsExporter(export_format="pdf", export_multipage=True)

    # 1. Force qpdf by disabling pypdf
    monkeypatch.setattr(PdfEpsExporter, "_import_pypdf", staticmethod(lambda: None))
    qpdf_dest = tmp_path / "merged_qpdf.pdf"
    exporter.perform_export(tree, str(qpdf_dest))
    r_qpdf = pypdf.PdfReader(str(qpdf_dest))
    assert len(r_qpdf.pages) == 3
    assert abs(float(r_qpdf.pages[1].mediabox.width) - 100 * MM_TO_PT) <= 1.0

    # 2. Force pdfunite by also hiding qpdf
    real_which = shutil.which
    monkeypatch.setattr(shutil, "which", lambda name: None if name == "qpdf" else real_which(name))
    unite_dest = tmp_path / "merged_pdfunite.pdf"
    exporter.perform_export(tree, str(unite_dest))
    r_unite = pypdf.PdfReader(str(unite_dest))
    assert len(r_unite.pages) == 3
    assert abs(float(r_unite.pages[2].mediabox.width) - 297 * MM_TO_PT) <= 1.0


@pytest.mark.skipif(not HAS_INKSCAPE, reason="Inkscape CLI not installed")
def test_e2e_multipage_pdf_no_merge_tools_uses_native_inkscape(tmp_path, monkeypatch):
    """When pypdf, qpdf, pdfunite (and pdfinfo) are unavailable, fall back to Inkscape's native multi-page PDF export."""
    import pypdf

    tree = _make_multipage_svg_tree(
        width="210mm",
        height="297mm",
        viewbox="0 0 210 297",
        pages=THREE_PAGES_MM,
    )
    exporter = PdfEpsExporter(
        font_strategy="path",
        dpi_normalization=True,
        export_format="pdf",
        export_multipage=True,
    )

    real_which = shutil.which
    monkeypatch.setattr(PdfEpsExporter, "_import_pypdf", staticmethod(lambda: None))
    monkeypatch.setattr(
        shutil,
        "which",
        lambda name: None if name in ("qpdf", "pdfunite", "pdfinfo") else real_which(name),
    )

    dest = tmp_path / "native_multipage.pdf"
    written = exporter.perform_export(tree, str(dest))

    assert written == [str(dest)]
    assert dest.is_file()

    reader = pypdf.PdfReader(str(dest))
    assert len(reader.pages) == 3

    expected_mm = [(210, 297), (100, 100), (297, 210)]
    for page, (exp_w_mm, exp_h_mm) in zip(reader.pages, expected_mm):
        w_pt = float(page.mediabox.width)
        h_pt = float(page.mediabox.height)
        assert abs(w_pt - exp_w_mm * MM_TO_PT) <= 1.0
        assert abs(h_pt - exp_h_mm * MM_TO_PT) <= 1.0


def test_native_multipage_pdf_page_count_mismatch_raises(tmp_path, monkeypatch):
    """If Inkscape's native multi-page PDF fallback yields the wrong page count, raise a clear error."""
    monkeypatch.setattr(PdfEpsExporter, "find_inkscape", staticmethod(lambda: "/fake/inkscape"))
    monkeypatch.setattr(PdfEpsExporter, "check_inkscape_version", classmethod(lambda cls, b: (1, 4)))
    monkeypatch.setattr(PdfEpsExporter, "_import_pypdf", staticmethod(lambda: None))
    monkeypatch.setattr(shutil, "which", lambda name: None)

    def fake_export(self, inkscape_bin, input_svg, output_file, page_index=None):
        with open(output_file, "wb") as fh:
            fh.write(b"%PDF-1.4\n1 0 obj << /Type /Page >> endobj\n%%EOF\n")

    monkeypatch.setattr(PdfEpsExporter, "_run_inkscape_export", fake_export)

    tree = _make_multipage_svg_tree(pages=THREE_PAGES_MM)
    dest = tmp_path / "mismatch.pdf"
    exporter = PdfEpsExporter(export_format="pdf", export_multipage=True)

    with pytest.raises(RuntimeError, match="expected 3, got 1"):
        exporter.perform_export(tree, str(dest))

    assert not dest.exists()


if __name__ == "__main__":
    unittest.main()
