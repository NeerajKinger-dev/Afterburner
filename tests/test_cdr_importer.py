#!/usr/bin/env python3
"""
Unit and end-to-end tests for Afterburner v2.4 multi-page .cdr importer extension.
Verifies SVG DOM manipulation, <inkscape:page> creation, unit scaling, <defs>/ID namespacing,
cdr2xhtml & LibreOffice conversion routes, PDF page splitters, and import->export round-trip.
"""

import importlib.util
import os
import re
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

import cdr_multipage_importer
from cdr_multipage_importer import (
    CdrMultiPageImporter,
    NAMESPACES,
    PX_PER_INCH,
    find_cdr2xhtml,
    find_inkscape,
    find_soffice,
)
from export_pdf_eps import PdfEpsExporter

FIXTURE_CDR = os.path.abspath(
    os.path.join(os.path.dirname(__file__), 'fixtures', 'multipage-3.cdr')
)

MM_TO_PT = 72.0 / 25.4
PX_TO_PT = 72.0 / PX_PER_INCH

HAS_CDR2XHTML = find_cdr2xhtml() is not None
HAS_SOFFICE = find_soffice() is not None
HAS_PDFTOCAIRO = shutil.which("pdftocairo") is not None
HAS_PDF2SVG = shutil.which("pdf2svg") is not None
HAS_INKSCAPE = find_inkscape() is not None
HAS_ANY_SPLITTER = HAS_PDFTOCAIRO or HAS_PDF2SVG or HAS_INKSCAPE

INKSCAPE_LABEL = f"{{{NAMESPACES['inkscape']}}}label"
INKSCAPE_PAGE = f"{{{NAMESPACES['inkscape']}}}page"
SODIPODI_NAMEDVIEW = f"{{{NAMESPACES['sodipodi']}}}namedview"
XLINK_HREF = f"{{{NAMESPACES['xlink']}}}href"
URL_REF_RE = re.compile(r'url\(\s*[\'"]?#([^)\'"\s]+)[\'"]?\s*\)')


def _collect_ids_and_check_unique(root):
    """Return set of all id attributes in root and assert there are no duplicates."""
    ids = [el.get('id') for el in root.iter() if el.get('id')]
    assert len(ids) == len(set(ids)), f"Duplicate id attributes found: {ids}"
    return set(ids)


def _find_broken_references(root, id_set):
    """Return list of (element_tag, attr_or_style, missing_id) for any unresolved #id reference."""
    broken = []
    for el in root.iter():
        for attr_name, attr_val in el.attrib.items():
            if not isinstance(attr_val, str):
                continue
            if attr_name in ('href', XLINK_HREF) and attr_val.startswith('#'):
                ref = attr_val[1:]
                if ref not in id_set:
                    broken.append((el.tag, attr_name, ref))
            elif 'url(' in attr_val:
                for ref in URL_REF_RE.findall(attr_val):
                    if ref not in id_set:
                        broken.append((el.tag, attr_name, ref))
        if el.tag.endswith('style') and el.text:
            for ref in URL_REF_RE.findall(el.text):
                if ref not in id_set:
                    broken.append((el.tag, 'style.text', ref))
    return broken


def _make_blank_svg_root():
    """Return a typical blank Inkscape SVG root (no artwork)."""
    return ET.fromstring(
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<svg xmlns="http://www.w3.org/2000/svg" '
        'xmlns:inkscape="http://www.inkscape.org/namespaces/inkscape" '
        'xmlns:sodipodi="http://sodipodi.sourceforge.net/DTD/sodipodi-0.dtd" '
        'width="210mm" height="297mm" viewBox="0 0 210 297">\n'
        '  <sodipodi:namedview id="namedview1">\n'
        '    <inkscape:page x="0" y="0" width="210" height="297" id="page0" inkscape:label="Default" />\n'
        '  </sodipodi:namedview>\n'
        '  <defs id="defs1" />\n'
        '  <g inkscape:groupmode="layer" inkscape:label="Layer 1" id="layer1" />\n'
        '</svg>\n'
    )


class TestCdrMultiPageImporter(unittest.TestCase):

    def setUp(self):
        self.importer = CdrMultiPageImporter(target_dpi=300, page_margin=20.0, extract_multipage=True)
        self.temp_dir = tempfile.TemporaryDirectory()

    def tearDown(self):
        self.temp_dir.cleanup()

    def create_mock_svg_page(self, filename, width=800, height=600, circle_color="red"):
        """Create a mock SVG page file."""
        filepath = os.path.join(self.temp_dir.name, filename)
        svg_content = f"""<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" width="{width}px" height="{height}px" viewBox="0 0 {width} {height}">
  <rect width="{width}" height="{height}" fill="white" />
  <circle cx="100" cy="100" r="50" fill="{circle_color}" />
</svg>
"""
        with open(filepath, "w", encoding="utf-8") as f:
            f.write(svg_content)
        return filepath

    def test_dependency_check(self):
        """Test system dependency checker function."""
        missing = CdrMultiPageImporter.check_system_dependencies()
        self.assertIsInstance(missing, list)

    def test_multipage_svg_dom_reconstruction(self):
        """Verify that multi-page SVG DOM nodes (<inkscape:page> in <sodipodi:namedview>) are created properly."""
        page1 = self.create_mock_svg_page("page1.svg", width=800, height=600, circle_color="red")
        page2 = self.create_mock_svg_page("page2.svg", width=800, height=600, circle_color="blue")
        page3 = self.create_mock_svg_page("page3.svg", width=800, height=600, circle_color="green")

        svg_files = [page1, page2, page3]
        root_element = self.importer.build_multipage_svg(svg_files)

        # Check <sodipodi:namedview>
        namedview = root_element.find(SODIPODI_NAMEDVIEW)
        self.assertIsNotNone(namedview, "sodipodi:namedview element must be present in SVG root")

        # Check <inkscape:page> elements
        pages = namedview.findall(INKSCAPE_PAGE)
        self.assertEqual(len(pages), 3, "Expected 3 <inkscape:page> elements for 3 extracted pages")

        # Verify page 1 coordinates & namespaced inkscape:label
        self.assertEqual(pages[0].get('x'), '0.0')
        self.assertEqual(pages[0].get('width'), '800.0')
        self.assertEqual(pages[0].get(INKSCAPE_LABEL), 'Page 1')
        self.assertIsNone(pages[0].get('label'))

        # Verify page 2 coordinates (800 + margin 20 = 820.0)
        self.assertEqual(pages[1].get('x'), '820.0')
        self.assertEqual(pages[1].get('width'), '800.0')
        self.assertEqual(pages[1].get(INKSCAPE_LABEL), 'Page 2')
        self.assertIsNone(pages[1].get('label'))

        # Verify page 3 coordinates (820 + 800 + margin 20 = 1640.0)
        self.assertEqual(pages[2].get('x'), '1640.0')
        self.assertEqual(pages[2].get('width'), '800.0')
        self.assertEqual(pages[2].get(INKSCAPE_LABEL), 'Page 3')
        self.assertIsNone(pages[2].get('label'))

        # Check Layer Groups
        layers = root_element.findall(f"{{{NAMESPACES['svg']}}}g")
        page_layers = [l for l in layers if l.get(f"{{{NAMESPACES['inkscape']}}}groupmode") == 'layer']
        self.assertEqual(len(page_layers), 3, "Expected 3 layer groups for extracted page content")

        self.assertEqual(page_layers[0].get(INKSCAPE_LABEL), "Page 1 Content")
        self.assertEqual(page_layers[0].get("transform"), "translate(0.0, 0)")

        self.assertEqual(page_layers[1].get(INKSCAPE_LABEL), "Page 2 Content")
        self.assertEqual(page_layers[1].get("transform"), "translate(820.0, 0)")

        self.assertEqual(page_layers[2].get(INKSCAPE_LABEL), "Page 3 Content")
        self.assertEqual(page_layers[2].get("transform"), "translate(1640.0, 0)")


# ---------------------------------------------------------------------------
# Unit tests: unit conversion, viewBox scaling, defs/ID rewriting, non-empty base,
# dependency errors, inkex extension, and .inx validation
# ---------------------------------------------------------------------------

def test_unit_parsing_and_viewbox_scaling_with_nonzero_origin(tmp_path):
    """Physical units (in, mm, pt) convert to 96 DPI px and viewBox scale/offset transforms are applied."""
    p1 = tmp_path / "p1.svg"
    p1.write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" width="8.2677in" height="11.6929in" '
        'viewBox="10 20 595.2756 841.8898"><rect x="10" y="20" width="100" height="50"/></svg>',
        encoding="utf-8",
    )
    p2 = tmp_path / "p2.svg"
    p2.write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" width="100mm" height="100mm" '
        'viewBox="0 0 100 100"><circle cx="50" cy="50" r="25"/></svg>',
        encoding="utf-8",
    )

    importer = CdrMultiPageImporter(page_margin=20.0)
    root = importer.build_multipage_svg([str(p1), str(p2)])

    pages = root.find(SODIPODI_NAMEDVIEW).findall(INKSCAPE_PAGE)
    assert len(pages) == 2
    assert float(pages[0].get("width")) == pytest.approx(8.2677 * 96.0, abs=0.05)
    assert float(pages[0].get("height")) == pytest.approx(11.6929 * 96.0, abs=0.05)
    assert float(pages[1].get("width")) == pytest.approx(100.0 * 96.0 / 25.4, abs=0.05)
    assert float(pages[1].get("x")) == pytest.approx(8.2677 * 96.0 + 20.0, abs=0.05)

    layers = [
        g for g in root.findall(f"{{{NAMESPACES['svg']}}}g")
        if g.get(f"{{{NAMESPACES['inkscape']}}}groupmode") == "layer"
    ]
    assert "scale(1.33333" in layers[0].get("transform")
    assert "translate(-10.000000, -20.000000)" in layers[0].get("transform")
    assert "scale(3.77952" in layers[1].get("transform")


def test_defs_style_and_id_namespacing_across_pages(tmp_path):
    """Conflicting ids across pages are prefixed and href/xlink:href/url(#id)/<style> refs are rewritten."""
    svg_template = """<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink"
     width="200px" height="200px" viewBox="0 0 200 200">
  <defs>
    <linearGradient id="grad1"><stop offset="0%" stop-color="red"/></linearGradient>
    <linearGradient id="grad2" xlink:href="#grad1"/>
    <clipPath id="clip0"><rect width="100" height="100"/></clipPath>
    <g id="glyph0"><path d="M0 0 L10 10"/></g>
  </defs>
  <style>.box {{ fill: url(#grad2); }} #shape1 {{ stroke: black; }}</style>
  <g clip-path="url(#clip0)">
    <rect id="shape1" class="box" width="50" height="50" style="fill: url(#grad2)"/>
    <use href="#glyph0" x="10" y="10"/>
    <use xlink:href="#glyph0" x="20" y="20"/>
  </g>
</svg>
"""
    p1 = tmp_path / "p1.svg"
    p2 = tmp_path / "p2.svg"
    p1.write_text(svg_template, encoding="utf-8")
    p2.write_text(svg_template, encoding="utf-8")

    root = CdrMultiPageImporter().build_multipage_svg([str(p1), str(p2)])
    id_set = _collect_ids_and_check_unique(root)
    assert "p1-grad1" in id_set and "p2-grad1" in id_set
    assert "p1-clip0" in id_set and "p2-clip0" in id_set
    assert "p1-glyph0" in id_set and "p2-glyph0" in id_set
    assert _find_broken_references(root, id_set) == []

    style_texts = [el.text for el in root.iter() if el.tag.endswith("style") and el.text]
    assert any("url(#p1-grad2)" in t and "#p1-shape1" in t for t in style_texts)
    assert any("url(#p2-grad2)" in t and "#p2-shape1" in t for t in style_texts)


def test_non_empty_base_document_appends_pages_to_right(tmp_path):
    """When base_root already contains artwork and pages, new pages append to the right without clearing existing content."""
    base_root = ET.fromstring(
        '<svg xmlns="http://www.w3.org/2000/svg" '
        'xmlns:inkscape="http://www.inkscape.org/namespaces/inkscape" '
        'xmlns:sodipodi="http://sodipodi.sourceforge.net/DTD/sodipodi-0.dtd" '
        'width="500" height="400" viewBox="0 0 500 400">'
        '  <sodipodi:namedview id="namedview1">'
        '    <inkscape:page x="0" y="0" width="500" height="400" id="page_1" inkscape:label="Existing Page"/>'
        '  </sodipodi:namedview>'
        '  <g inkscape:groupmode="layer" inkscape:label="Existing Art" id="layer_existing">'
        '    <rect id="existing_rect" x="10" y="10" width="100" height="100" fill="blue"/>'
        '  </g>'
        '</svg>'
    )
    p1 = tmp_path / "imported.svg"
    p1.write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" width="300px" height="200px" viewBox="0 0 300 200">'
        '<rect id="existing_rect" width="30" height="30" fill="green"/></svg>',
        encoding="utf-8",
    )

    root = CdrMultiPageImporter(page_margin=25.0).build_multipage_svg([str(p1)], base_root=base_root)
    namedviews = root.findall(SODIPODI_NAMEDVIEW)
    assert len(namedviews) == 1

    pages = namedviews[0].findall(INKSCAPE_PAGE)
    assert len(pages) == 2
    assert pages[0].get(INKSCAPE_LABEL) == "Existing Page"
    assert float(pages[1].get("x")) == pytest.approx(525.0)
    assert float(pages[1].get("width")) == pytest.approx(300.0)
    assert pages[1].get(INKSCAPE_LABEL) == "Page 2"

    id_set = _collect_ids_and_check_unique(root)
    assert "existing_rect" in id_set
    assert "p2-existing_rect" in id_set


def test_lxml_base_root_consistency(tmp_path):
    """build_multipage_svg works seamlessly on lxml.etree elements without mixing ET nodes."""
    lxml_etree = pytest.importorskip("lxml.etree")
    base = lxml_etree.fromstring(b'<svg xmlns="http://www.w3.org/2000/svg"/>')
    p1 = tmp_path / "p1.svg"
    p1.write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" width="100px" height="100px" viewBox="0 0 100 100">'
        '<defs><linearGradient id="g1"/></defs><rect id="r1" fill="url(#g1)" width="50" height="50"/></svg>',
        encoding="utf-8",
    )

    root = CdrMultiPageImporter().build_multipage_svg([str(p1)], base_root=base)
    assert isinstance(root, lxml_etree._Element)
    serialized = lxml_etree.tostring(root, encoding="utf-8")
    assert b"p1-g1" in serialized
    assert b"p1-r1" in serialized


def test_no_capable_tool_raises_clear_os_error(monkeypatch):
    """(f) With no capable multi-page tool available (even if Inkscape exists), raise a clear OS-specific error."""
    monkeypatch.setattr(cdr_multipage_importer, "find_cdr2xhtml", lambda: None)
    monkeypatch.setattr(cdr_multipage_importer, "find_soffice", lambda: None)
    # Inkscape alone is NOT capable of multi-page CDR import
    monkeypatch.setattr(cdr_multipage_importer, "find_inkscape", lambda: "/usr/bin/inkscape")

    missing = CdrMultiPageImporter.check_system_dependencies(extract_multipage=True)
    assert len(missing) >= 1

    importer = CdrMultiPageImporter(extract_multipage=True)
    with pytest.raises(RuntimeError) as exc_info:
        importer.import_cdr(FIXTURE_CDR)

    msg = str(exc_info.value)
    assert "libcdr-tools" in msg
    assert "libreoffice-draw" in msg
    assert "brew install libcdr" in msg
    assert "Windows" in msg and "LibreOffice" in msg

    # Also when shutil.which returns None for everything
    monkeypatch.setattr(cdr_multipage_importer, "find_inkscape", lambda: None)
    monkeypatch.setattr(shutil, "which", lambda name: None)
    assert CdrMultiPageImporter.check_system_dependencies(extract_multipage=False)
    with pytest.raises(RuntimeError, match="LibreOffice"):
        CdrMultiPageImporter(extract_multipage=False).import_cdr(FIXTURE_CDR)


def test_convert_cdr_to_pdf_no_soffice_raises_clean_error(tmp_path, monkeypatch):
    """convert_cdr_to_pdf must raise an informative error when LibreOffice is missing (no empty errors bug)."""
    monkeypatch.setattr(cdr_multipage_importer, "find_soffice", lambda: None)
    with pytest.raises(RuntimeError, match="LibreOffice"):
        CdrMultiPageImporter().convert_cdr_to_pdf(FIXTURE_CDR, str(tmp_path))


def test_extension_effect_uses_abort_and_reports_route(monkeypatch):
    """CdrMultiPageImporterExtension.effect() raises AbortExtension on error and reports page count + route via errormsg."""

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
        "cdr_multipage_importer_with_mock_inkex",
        os.path.join(EXTENSIONS_DIR, "cdr_multipage_importer.py"),
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    ext = mod.CdrMultiPageImporterExtension()
    ext.document = ET.ElementTree(_make_blank_svg_root())

    # Non-existent input -> AbortExtension
    ext.options = types.SimpleNamespace(
        input_file="/nonexistent/file.cdr",
        extract_multipage=True,
        target_dpi=300,
        page_margin=20.0,
    )
    with pytest.raises(FakeAbortExtension, match="does not exist"):
        ext.effect()

    # Missing deps -> AbortExtension
    ext.options.input_file = FIXTURE_CDR
    monkeypatch.setattr(mod, "find_cdr2xhtml", lambda: None)
    monkeypatch.setattr(mod, "find_soffice", lambda: None)
    with pytest.raises(FakeAbortExtension, match="libcdr-tools"):
        ext.effect()

    # Success -> errormsg with page count and route
    monkeypatch.setattr(
        mod.CdrMultiPageImporter,
        "check_system_dependencies",
        staticmethod(lambda extract_multipage=True: []),
    )
    monkeypatch.setattr(
        mod.CdrMultiPageImporter,
        "import_cdr",
        lambda self, path, base_root=None: (base_root, 3, "cdr2xhtml"),
    )
    ext.effect()
    assert len(messages) == 1
    assert "3 page(s)" in messages[0]
    assert "cdr2xhtml" in messages[0]


def test_importer_inx_valid_and_accurate():
    """cdr_multipage_importer.inx is valid XML documenting px spacing, metadata, and tool requirements."""
    inx_path = os.path.join(EXTENSIONS_DIR, "cdr_multipage_importer.inx")
    root = ET.parse(inx_path).getroot()
    text_dump = ET.tostring(root, encoding="unicode")
    ns = "{http://www.inkscape.org/namespace/inkscape/extension}"

    assert root.findtext(f"{ns}name") == "Multi-page .cdr import"
    assert root.findtext(f"{ns}id") == "org.afterburner.import.cdr.multipage"
    submenus = [el.get("name") for el in root.findall(f".//{ns}submenu")]
    assert "Afterburner" in submenus
    assert "Import & Export" in submenus
    assert "Select .cdr file:" in text_dump
    assert "corel" not in text_dump.lower()
    assert "px" in text_dump
    assert "libcdr-tools" in text_dump
    assert "LibreOffice" in text_dump
    assert "Page 1" in text_dump or "page 1" in text_dump


# ---------------------------------------------------------------------------
# End-to-End Tests with Real Fixture tests/fixtures/multipage-3.cdr
# ---------------------------------------------------------------------------

@pytest.mark.skipif(not HAS_CDR2XHTML, reason="cdr2xhtml (libcdr-tools) not installed")
def test_e2e_cdr2xhtml_route_yields_3_pages_exact_sizes(tmp_path):
    """(a) cdr2xhtml route on multipage-3.cdr yields 3 SVG pages with sizes ≈ 595x842pt, 283x283pt, 842x595pt."""
    importer = CdrMultiPageImporter()
    svg_files = importer.extract_svgs_via_cdr2xhtml(FIXTURE_CDR, str(tmp_path))

    assert len(svg_files) == 3

    expected_pt = [
        (210.0 * MM_TO_PT, 297.0 * MM_TO_PT),  # ~595.28 x 841.89 pt
        (100.0 * MM_TO_PT, 100.0 * MM_TO_PT),  # ~283.46 x 283.46 pt
        (297.0 * MM_TO_PT, 210.0 * MM_TO_PT),  # ~841.89 x 595.28 pt
    ]
    for svg_path, (exp_w_pt, exp_h_pt) in zip(svg_files, expected_pt):
        page_root = ET.parse(svg_path).getroot()
        assert page_root.tag == f"{{{NAMESPACES['svg']}}}svg"
        w_px, h_px, _ = CdrMultiPageImporter._extract_page_geometry(page_root)
        w_pt = w_px * PX_TO_PT
        h_pt = h_px * PX_TO_PT
        assert abs(w_pt - exp_w_pt) <= 2.0, f"Width {w_pt}pt != expected {exp_w_pt}pt"
        assert abs(h_pt - exp_h_pt) <= 2.0, f"Height {h_pt}pt != expected {exp_h_pt}pt"


@pytest.mark.skipif(
    not (HAS_SOFFICE and HAS_ANY_SPLITTER),
    reason="LibreOffice (soffice) and a PDF splitter required",
)
def test_e2e_libreoffice_route_yields_3_pages(tmp_path, monkeypatch):
    """(b) LibreOffice -> PDF -> per-page SVG route yields 3 pages on multipage-3.cdr."""
    monkeypatch.setattr(cdr_multipage_importer, "find_cdr2xhtml", lambda: None)

    importer = CdrMultiPageImporter(extract_multipage=True)
    svg_files, route = importer.extract_cdr_pages(FIXTURE_CDR, str(tmp_path))

    assert len(svg_files) == 3
    assert "LibreOffice" in route
    for path in svg_files:
        assert os.path.isfile(path) and os.path.getsize(path) > 0


@pytest.mark.skipif(
    not (HAS_CDR2XHTML or (HAS_SOFFICE and HAS_ANY_SPLITTER)),
    reason="cdr2xhtml or LibreOffice + PDF splitter required",
)
def test_e2e_full_importer_on_blank_svg_and_standalone_cli(tmp_path):
    """(c) Full importer on blank SVG yields 3 <inkscape:page> elements (namespaced labels, left-to-right, unique IDs)."""
    blank_root = _make_blank_svg_root()
    importer = CdrMultiPageImporter(page_margin=20.0, extract_multipage=True)
    root, page_count, route = importer.import_cdr(FIXTURE_CDR, base_root=blank_root)

    assert page_count == 3
    assert route

    namedview = root.find(SODIPODI_NAMEDVIEW)
    assert namedview is not None
    pages = namedview.findall(INKSCAPE_PAGE)
    assert len(pages) == 3

    prev_right = -1.0
    for idx, page in enumerate(pages, start=1):
        assert page.get(INKSCAPE_LABEL) == f"Page {idx}"
        assert page.get("label") is None
        x = float(page.get("x"))
        w = float(page.get("width"))
        h = float(page.get("height"))
        assert w > 0 and h > 0
        if idx > 1:
            assert x >= prev_right
        prev_right = x + w

    id_set = _collect_ids_and_check_unique(root)
    assert _find_broken_references(root, id_set) == []

    # Also verify standalone CLI invocation prints valid 3-page SVG to stdout
    blank_file = tmp_path / "blank.svg"
    ET.ElementTree(_make_blank_svg_root()).write(str(blank_file), encoding="utf-8", xml_declaration=True)
    script_path = os.path.join(EXTENSIONS_DIR, "cdr_multipage_importer.py")
    res = subprocess.run(
        [sys.executable, script_path, f"--input_file={FIXTURE_CDR}", str(blank_file)],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    assert res.returncode == 0, f"Standalone CLI failed: {res.stderr.decode('utf-8', 'replace')}"
    cli_root = ET.fromstring(res.stdout)
    cli_pages = cli_root.findall(f".//{INKSCAPE_PAGE}")
    assert len(cli_pages) == 3
    _collect_ids_and_check_unique(cli_root)


@pytest.mark.skipif(
    not (HAS_CDR2XHTML and HAS_INKSCAPE),
    reason="cdr2xhtml and Inkscape CLI required for exact import->export round-trip",
)
def test_e2e_import_to_export_roundtrip_preserves_page_sizes(tmp_path):
    """(d) Import multipage-3.cdr -> PdfEpsExporter (multipage PDF) -> 3-page PDF matching A4 portrait, 100mm square, A4 landscape."""
    import pypdf

    blank_root = _make_blank_svg_root()
    importer = CdrMultiPageImporter(page_margin=20.0, extract_multipage=True)
    imported_root, page_count, _ = importer.import_cdr(FIXTURE_CDR, base_root=blank_root)
    assert page_count == 3

    out_pdf = tmp_path / "roundtrip.pdf"
    exporter = PdfEpsExporter(
        font_strategy="path",
        dpi_normalization=True,
        export_format="pdf",
        export_multipage=True,
    )
    written = exporter.perform_export(ET.ElementTree(imported_root), str(out_pdf))
    assert written == [str(out_pdf)]
    assert out_pdf.is_file()

    reader = pypdf.PdfReader(str(out_pdf))
    assert len(reader.pages) == 3

    expected_mm = [(210.0, 297.0), (100.0, 100.0), (297.0, 210.0)]
    for idx, (pdf_page, (exp_w_mm, exp_h_mm)) in enumerate(zip(reader.pages, expected_mm), start=1):
        w_pt = float(pdf_page.mediabox.width)
        h_pt = float(pdf_page.mediabox.height)
        assert abs(w_pt - exp_w_mm * MM_TO_PT) <= 2.0, f"Page {idx} width {w_pt}pt != {exp_w_mm * MM_TO_PT}pt"
        assert abs(h_pt - exp_h_mm * MM_TO_PT) <= 2.0, f"Page {idx} height {h_pt}pt != {exp_h_mm * MM_TO_PT}pt"


@pytest.mark.skipif(
    not (HAS_CDR2XHTML or (HAS_SOFFICE and HAS_ANY_SPLITTER) or HAS_INKSCAPE),
    reason="At least one CDR converter required",
)
def test_e2e_extract_multipage_false_gives_one_page():
    """(e) extract_multipage=False imports exactly 1 page."""
    importer = CdrMultiPageImporter(extract_multipage=False)
    root, page_count, route = importer.import_cdr(FIXTURE_CDR, base_root=_make_blank_svg_root())

    assert page_count == 1
    assert "page 1 only" in route
    pages = root.findall(f".//{INKSCAPE_PAGE}")
    assert len(pages) == 1


@pytest.mark.skipif(not HAS_INKSCAPE, reason="Inkscape CLI required to generate test PDF")
@pytest.mark.parametrize("splitter_name", ["pdftocairo", "pdf2svg", "inkscape"])
def test_e2e_pdf_page_splitters_individually(tmp_path, splitter_name):
    """(g) Each available PDF splitter (pdftocairo, pdf2svg, inkscape) returns N SVGs for a 3-page PDF."""
    if splitter_name == "pdftocairo" and not HAS_PDFTOCAIRO:
        pytest.skip("pdftocairo not installed")
    if splitter_name == "pdf2svg" and not HAS_PDF2SVG:
        pytest.skip("pdf2svg not installed")
    if splitter_name == "inkscape" and not HAS_INKSCAPE:
        pytest.skip("inkscape not installed")

    # Build a real 3-page PDF using PdfEpsExporter
    src_svg = ET.fromstring(
        '<svg xmlns="http://www.w3.org/2000/svg" '
        'xmlns:inkscape="http://www.inkscape.org/namespaces/inkscape" '
        'xmlns:sodipodi="http://sodipodi.sourceforge.net/DTD/sodipodi-0.dtd" '
        'width="210mm" height="297mm" viewBox="0 0 210 297">'
        '  <sodipodi:namedview id="nv1">'
        '    <inkscape:page id="p1" x="0" y="0" width="210" height="297" inkscape:label="P1"/>'
        '    <inkscape:page id="p2" x="220" y="0" width="100" height="100" inkscape:label="P2"/>'
        '    <inkscape:page id="p3" x="330" y="0" width="297" height="210" inkscape:label="P3"/>'
        '  </sodipodi:namedview>'
        '  <rect x="10" y="10" width="50" height="50" fill="red"/>'
        '  <rect x="230" y="10" width="50" height="50" fill="green"/>'
        '  <rect x="340" y="10" width="50" height="50" fill="blue"/>'
        '</svg>'
    )
    pdf_path = tmp_path / "three_pages.pdf"
    PdfEpsExporter(export_format="pdf", export_multipage=True).perform_export(
        ET.ElementTree(src_svg), str(pdf_path)
    )

    importer = CdrMultiPageImporter(extract_multipage=True)
    out_dir = tmp_path / f"out_{splitter_name}"
    svg_files = importer.extract_pdf_pages_to_svg(str(pdf_path), str(out_dir), splitter=splitter_name)

    assert len(svg_files) == 3
    for svg_file in svg_files:
        assert os.path.isfile(svg_file) and os.path.getsize(svg_file) > 0
        parsed = ET.parse(svg_file).getroot()
        assert parsed.tag.endswith("svg")


@pytest.mark.skipif(
    not (HAS_SOFFICE and HAS_PDFTOCAIRO),
    reason="LibreOffice (soffice) and pdftocairo required for pdftocairo rendering sanity test",
)
def test_e2e_pdftocairo_defs_and_references_survive(tmp_path):
    """(h) pdftocairo-derived glyph defs and clipPaths survive with p{N}- prefixed ids and all references resolve."""
    importer = CdrMultiPageImporter(extract_multipage=True)
    pdf_path = importer.convert_cdr_to_pdf(FIXTURE_CDR, str(tmp_path))
    svg_files = importer.extract_pdf_pages_to_svg(pdf_path, str(tmp_path), splitter="pdftocairo")
    assert len(svg_files) == 3

    root = importer.build_multipage_svg(svg_files, base_root=_make_blank_svg_root())
    id_set = _collect_ids_and_check_unique(root)

    defs = root.find(f"{{{NAMESPACES['svg']}}}defs")
    assert defs is not None
    defs_ids = {el.get("id") for el in defs.iter() if el.get("id")}

    # Verify prefixed clipPath and/or glyph defs survived for each page
    assert any(i.startswith("p1-clip") for i in defs_ids), f"Missing p1 clipPath defs in {sorted(defs_ids)[:10]}"
    assert any(i.startswith("p2-clip") for i in defs_ids), f"Missing p2 clipPath defs in {sorted(defs_ids)[:10]}"
    assert any(i.startswith("p3-clip") for i in defs_ids), f"Missing p3 clipPath defs in {sorted(defs_ids)[:10]}"
    assert any("glyph" in i for i in defs_ids), f"Expected glyph defs to survive in {sorted(defs_ids)[:20]}"

    # Every url(#x) and href/xlink:href "#x" must resolve to an existing id
    broken = _find_broken_references(root, id_set)
    assert broken == [], f"Found unresolved SVG references: {broken[:10]}"


if __name__ == "__main__":
    unittest.main()
