# Test Fixtures

## `multipage-3.cdr`

A 3-page CorelDRAW (`.cdr`) test fixture created with the open-source TraceDraw writer.

Pages:
1. **Page 1:** A4 portrait (`210 x 297 mm` / `595.28 x 841.89 pt`)
2. **Page 2:** Square (`100 x 100 mm` / `283.46 x 283.46 pt`)
3. **Page 3:** A4 landscape (`297 x 210 mm` / `841.89 x 595.28 pt`)

Used by the multi-page `.cdr` importer unit and end-to-end tests (`tests/test_cdr_importer.py`) to verify multi-page extraction (`cdr2xhtml` and LibreOffice routes), SVG DOM construction, `<defs>`/ID preservation, and import-to-export round-trip fidelity.
