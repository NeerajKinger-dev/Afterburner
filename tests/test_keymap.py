#!/usr/bin/env python3
"""
Tests for Afterburner CorelDRAW Inkscape 1.2+ keymap overrides
(config-payload/inkscape/keys/default.xml).

Verifies XML structure, absence of obsolete pre-1.2 bind attributes,
coverage of every shortcut documented in the README keybinding table,
and validity of every gaction against an installed Inkscape CLI.
"""

import os
import re
import shutil
import subprocess
import xml.etree.ElementTree as ET

import pytest


KEYMAP_PATH = os.path.abspath(
    os.path.join(
        os.path.dirname(__file__),
        "..",
        "config-payload",
        "inkscape",
        "keys",
        "default.xml",
    )
)

INKSCAPE_BIN = shutil.which("inkscape")
HAS_INKSCAPE = INKSCAPE_BIN is not None

GACTION_PREFIX_RE = re.compile(r"^(?:app|win|doc)\.")
GACTION_ARGS_RE = re.compile(r"\(.*\)$")


def _parse_keymap(path=KEYMAP_PATH):
    """Parse a keymap XML file and return its root element."""
    assert os.path.isfile(path), f"Keymap file not found: {path}"
    return ET.parse(path).getroot()


def _split_keys(keys_attr):
    """Split a comma-separated Inkscape keys attribute into individual key tokens."""
    return [token.strip() for token in keys_attr.split(",") if token.strip()]


def _strip_gaction_base(gaction):
    """Strip 'app.'/'win.'/'doc.' prefix and any '(...)' argument from a gaction."""
    without_prefix = GACTION_PREFIX_RE.sub("", gaction)
    return GACTION_ARGS_RE.sub("", without_prefix)


def test_keymap_xml_uses_inkscape_1_2_bind_format():
    """Every <bind> uses gaction+keys attributes and none uses obsolete action/key attributes."""
    root = _parse_keymap()

    assert root.tag == "keys"
    assert root.get("name") == "Afterburner CorelDRAW Overrides"

    # User-profile default.xml is merged on top of Inkscape's defaults; do not use xi:include.
    for elem in root.iter():
        assert not elem.tag.endswith("}include") and elem.tag != "xi:include", (
            "User-profile default.xml must only list overrides and must not use xi:include"
        )

    binds = root.findall("bind")
    assert len(binds) > 0, "Keymap must contain at least one <bind> element"

    seen_keys = {}
    for bind in binds:
        assert "action" not in bind.attrib, (
            f"Obsolete 'action' attribute found on <bind>: {bind.attrib}"
        )
        assert "key" not in bind.attrib, (
            f"Obsolete 'key' attribute found on <bind>: {bind.attrib}"
        )

        gaction = bind.get("gaction")
        keys = bind.get("keys")
        assert gaction and gaction.strip(), f"<bind> missing non-empty 'gaction': {bind.attrib}"
        assert keys and keys.strip(), f"<bind> missing non-empty 'keys': {bind.attrib}"

        tokens = _split_keys(keys)
        assert tokens, f"<bind> has no key tokens for gaction={gaction!r}"
        for token in tokens:
            assert token not in seen_keys, (
                f"Duplicate key binding {token!r} for {gaction!r} and {seen_keys[token]!r}"
            )
            seen_keys[token] = gaction


def test_keymap_covers_readme_shortcuts():
    """Every shortcut in the README keybinding table (plus Z for Zoom) is bound."""
    root = _parse_keymap()

    bindings = {}
    for bind in root.findall("bind"):
        gaction = bind.get("gaction")
        tokens = set(_split_keys(bind.get("keys", "")))
        bindings.setdefault(gaction, set()).update(tokens)

    expected = [
        ("win.tool-switch('Select')", {"space"}),
        ("win.tool-switch('Node')", {"F10"}),
        ("win.tool-switch('Pencil')", {"F5"}),
        ("win.tool-switch('Rect')", {"F6"}),
        ("win.tool-switch('Arc')", {"F7"}),
        ("win.canvas-zoom-in", {"F2"}),
        ("win.canvas-zoom-out", {"F3"}),
        ("app.selection-group", {"<ctrl>g", "<ctrl>G"}),
        ("app.selection-ungroup", {"<ctrl>u", "<ctrl>U"}),
        ("win.tool-switch('Zoom')", {"z", "Z"}),
    ]

    for gaction, required_keys in expected:
        assert gaction in bindings, f"Missing binding for {gaction!r}"
        actual_keys = bindings[gaction]
        # Require at least the canonical key(s); for case-paired bindings accept case variants.
        missing = required_keys - actual_keys
        assert not missing, (
            f"Binding for {gaction!r} missing keys {sorted(missing)}; found {sorted(actual_keys)}"
        )


@pytest.mark.skipif(not HAS_INKSCAPE, reason="inkscape not on PATH")
def test_keymap_gactions_exist_in_inkscape(tmp_path):
    """
    Validate every gaction in default.xml against the installed Inkscape.

    Runs `inkscape --action-list` to verify application-scoped (`app.*`) base
    action names. Because Inkscape's `app.action-list` only enumerates
    Gio::Application (`app.*`) actions and omits window-scoped (`win.*`) actions
    such as `tool-switch` and `canvas-zoom-in`/`canvas-zoom-out`, `win.*`
    gactions (including `tool-switch(...)` tool names) are also cross-checked
    against Inkscape's installed `<system-data-directory>/keys/default.xml`.
    """
    env = os.environ.copy()
    env["INKSCAPE_PROFILE_DIR"] = str(tmp_path)

    action_proc = subprocess.run(
        [INKSCAPE_BIN, "--action-list"],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        env=env,
        check=True,
    )
    action_list_names = {
        line.split(":", 1)[0].strip()
        for line in action_proc.stdout.splitlines()
        if ":" in line
    }
    assert action_list_names, "inkscape --action-list returned no actions"

    sysdata_proc = subprocess.run(
        [INKSCAPE_BIN, "--system-data-directory"],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        env=env,
        check=True,
    )
    sysdata_dir = sysdata_proc.stdout.strip().splitlines()[-1].strip()
    sys_default_keymap = os.path.join(sysdata_dir, "keys", "default.xml")
    system_gactions = set()
    if os.path.isfile(sys_default_keymap):
        sys_root = ET.parse(sys_default_keymap).getroot()
        system_gactions = {
            b.get("gaction") for b in sys_root.findall(".//bind") if b.get("gaction")
        }

    root = _parse_keymap()
    binds = root.findall("bind")
    assert binds

    app_checked = 0
    for bind in binds:
        gaction = bind.get("gaction")
        base_action = _strip_gaction_base(gaction)

        if gaction.startswith("app."):
            assert base_action in action_list_names, (
                f"Base action {base_action!r} (from {gaction!r}) not found in `inkscape --action-list`"
            )
            app_checked += 1
        else:
            in_action_list = base_action in action_list_names
            in_system_keymap = gaction in system_gactions
            assert in_action_list or in_system_keymap, (
                f"Action {gaction!r} (base {base_action!r}) not found in `inkscape --action-list` "
                f"or Inkscape system keymap ({sys_default_keymap})"
            )

        # For tool-switch bindings, also confirm the tool name argument is valid in Inkscape.
        if gaction.startswith("win.tool-switch(") and system_gactions:
            assert gaction in system_gactions, (
                f"Tool action {gaction!r} not found in Inkscape system keymap ({sys_default_keymap})"
            )

    assert app_checked > 0, "Expected at least one app.* gaction validated against --action-list"
