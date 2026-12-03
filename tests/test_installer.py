#!/usr/bin/env python3
"""
Tests for Afterburner installers (install.sh and install.ps1):
backup before overwrite, manifest creation & idempotency, safe uninstall,
CLI flags, and PowerShell static / syntax checks.
"""

import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest


REPO_ROOT = Path(__file__).resolve().parent.parent
INSTALL_SH = REPO_ROOT / "install.sh"
INSTALL_PS1 = REPO_ROOT / "install.ps1"
PAYLOAD_ROOT = REPO_ROOT / "config-payload" / "inkscape"
MANIFEST_NAME = "afterburner-manifest.txt"
MANIFEST_HEADER = "# Afterburner install manifest v1"
BACKUP_DIR_NAME = "afterburner-backup"

EXPECTED_PAYLOAD_FILES = sorted(
    [
        "keys/default.xml",
        "palettes/classic-swatches.gpl",
        "extensions/cdr_multipage_importer.inx",
        "extensions/cdr_multipage_importer.py",
        "extensions/export_pdf_eps.inx",
        "extensions/export_pdf_eps.py",
    ]
)

# Legacy filenames from earlier Afterburner releases
LEGACY_PAYLOAD_FILES = [
    "palettes/CorelDRAW.gpl",
    "extensions/export_corel_interop.py",
    "extensions/export_corel_interop.inx",
]

TIMESTAMP_DIR_RE = re.compile(r"^\d{8}-\d{6}$")


def _run_install_sh(args, profile_dir, home_dir):
    """Run install.sh in an isolated temp environment."""
    env = os.environ.copy()
    env["INKSCAPE_PROFILE_DIR"] = str(profile_dir)
    env["HOME"] = str(home_dir)
    env["TERM"] = "dumb"
    return subprocess.run(
        ["bash", str(INSTALL_SH), *args],
        cwd=str(REPO_ROOT),
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def _parse_manifest(manifest_path):
    """Parse afterburner-manifest.txt and return (header, dict[rel_path -> backup_rel])."""
    lines = manifest_path.read_text(encoding="utf-8").splitlines()
    assert lines, "Manifest must not be empty"
    header = lines[0]
    entries = {}
    for line in lines[1:]:
        parts = line.split("|")
        assert len(parts) == 3, f"Malformed manifest line: {line!r}"
        assert parts[0] == "FILE", f"Unexpected manifest record type: {line!r}"
        rel_path, backup_rel = parts[1], parts[2]
        assert "\\" not in rel_path, f"Manifest rel path must use forward slashes: {rel_path!r}"
        assert "\\" not in backup_rel, f"Manifest backup path must use forward slashes: {backup_rel!r}"
        assert rel_path not in entries, f"Duplicate manifest entry: {rel_path!r}"
        entries[rel_path] = backup_rel
    return header, entries


def test_fresh_install_creates_files_and_manifest(tmp_path):
    """(a) Fresh install creates all payload files and manifest without touching HOME."""
    profile_dir = tmp_path / "profile"
    home_dir = tmp_path / "home"
    home_dir.mkdir()

    result = _run_install_sh([], profile_dir, home_dir)
    assert result.returncode == 0, f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}"

    # Verify HOME was not touched
    assert list(home_dir.iterdir()) == []

    # Verify all payload files were copied accurately and no legacy files were written
    for rel in EXPECTED_PAYLOAD_FILES:
        installed = profile_dir / rel
        source = PAYLOAD_ROOT / rel
        assert installed.is_file(), f"Missing installed file: {rel}"
        assert installed.read_bytes() == source.read_bytes()

    for legacy_rel in LEGACY_PAYLOAD_FILES:
        assert not (profile_dir / legacy_rel).exists(), f"Legacy file must not be written: {legacy_rel}"

    # Verify __pycache__ and .pyc were never installed
    assert not (profile_dir / "extensions" / "__pycache__").exists()
    assert list(profile_dir.rglob("*.pyc")) == []

    # Verify manifest format and entries
    manifest_path = profile_dir / MANIFEST_NAME
    assert manifest_path.is_file()
    header, entries = _parse_manifest(manifest_path)
    assert header == MANIFEST_HEADER
    assert sorted(entries.keys()) == EXPECTED_PAYLOAD_FILES
    for rel, backup_rel in entries.items():
        assert backup_rel == "", f"Fresh install should not back up non-existent file {rel}"

    # Fresh install should not create an empty backup dir
    assert not (profile_dir / BACKUP_DIR_NAME).exists()

    # Summary mentions v2.4 completion, no disallowed branding, and how to uninstall
    assert "v2.4" in result.stdout
    assert "injected successfully" in result.stdout
    assert "--uninstall" in result.stdout
    assert "corel" not in result.stdout.lower()


def test_install_over_existing_files_creates_timestamped_backup(tmp_path):
    """(b) Installing over custom keys/default.xml and palettes/classic-swatches.gpl backs up original bytes."""
    profile_dir = tmp_path / "profile"
    home_dir = tmp_path / "home"
    home_dir.mkdir()

    orig_keys = b'<?xml version="1.0"?>\n<keys name="My Custom Keys"><!-- custom-bytes-\x01\x02 --></keys>\n'
    orig_palette = b"GIMP Palette\nName: My Custom Starter Palette\n255 0 0 Custom Red\n"

    (profile_dir / "keys").mkdir(parents=True)
    (profile_dir / "palettes").mkdir(parents=True)
    (profile_dir / "keys" / "default.xml").write_bytes(orig_keys)
    (profile_dir / "palettes" / "classic-swatches.gpl").write_bytes(orig_palette)

    result = _run_install_sh([], profile_dir, home_dir)
    assert result.returncode == 0, f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}"
    assert list(home_dir.iterdir()) == []

    # Installed files now match payload
    assert (profile_dir / "keys" / "default.xml").read_bytes() == (
        PAYLOAD_ROOT / "keys" / "default.xml"
    ).read_bytes()
    assert (profile_dir / "palettes" / "classic-swatches.gpl").read_bytes() == (
        PAYLOAD_ROOT / "palettes" / "classic-swatches.gpl"
    ).read_bytes()

    # Timestamped backup dir exists and contains exact original bytes
    backup_root = profile_dir / BACKUP_DIR_NAME
    assert backup_root.is_dir()
    ts_dirs = [p for p in backup_root.iterdir() if p.is_dir()]
    assert len(ts_dirs) == 1
    ts_dir = ts_dirs[0]
    assert TIMESTAMP_DIR_RE.match(ts_dir.name), f"Unexpected backup dir name: {ts_dir.name}"

    assert (ts_dir / "keys" / "default.xml").read_bytes() == orig_keys
    assert (ts_dir / "palettes" / "classic-swatches.gpl").read_bytes() == orig_palette
    # Non-pre-existing files were not backed up
    assert not (ts_dir / "extensions").exists()

    # Manifest records exact backup paths
    header, entries = _parse_manifest(profile_dir / MANIFEST_NAME)
    assert header == MANIFEST_HEADER
    assert entries["keys/default.xml"] == f"{BACKUP_DIR_NAME}/{ts_dir.name}/keys/default.xml"
    assert entries["palettes/classic-swatches.gpl"] == f"{BACKUP_DIR_NAME}/{ts_dir.name}/palettes/classic-swatches.gpl"
    for rel in EXPECTED_PAYLOAD_FILES:
        if rel not in ("keys/default.xml", "palettes/classic-swatches.gpl"):
            assert entries[rel] == ""

    # Summary prints backup directory path and uninstall instructions
    assert str(ts_dir) in result.stdout
    assert "--uninstall" in result.stdout


def test_uninstall_restores_originals_and_preserves_unrelated_files(tmp_path):
    """(c) --uninstall restores backed-up files byte-for-byte, removes extensions & manifest, preserves unrelated files."""
    profile_dir = tmp_path / "profile"
    home_dir = tmp_path / "home"
    home_dir.mkdir()

    orig_keys = b"<keys name='Original User Keys'>\n  <bind gaction='app.quit' keys='q'/>\n</keys>\n"
    orig_palette = b"GIMP Palette\nName: User Original Palette\n0 128 255 Sky\n"
    unrelated_ext = b"#!/usr/bin/env python3\n# user's own extension\nprint('mine')\n"
    unrelated_prefs = b"<inkscape version='1'><group id='user-prefs'/></inkscape>\n"

    (profile_dir / "keys").mkdir(parents=True)
    (profile_dir / "palettes").mkdir(parents=True)
    (profile_dir / "extensions").mkdir(parents=True)
    (profile_dir / "keys" / "default.xml").write_bytes(orig_keys)
    (profile_dir / "palettes" / "classic-swatches.gpl").write_bytes(orig_palette)
    (profile_dir / "extensions" / "mine.py").write_bytes(unrelated_ext)
    (profile_dir / "preferences.xml").write_bytes(unrelated_prefs)

    install_res = _run_install_sh([], profile_dir, home_dir)
    assert install_res.returncode == 0, f"stderr:\n{install_res.stderr}"

    uninstall_res = _run_install_sh(["--uninstall"], profile_dir, home_dir)
    assert uninstall_res.returncode == 0, f"stdout:\n{uninstall_res.stdout}\nstderr:\n{uninstall_res.stderr}"
    assert list(home_dir.iterdir()) == []

    # Originals restored byte-for-byte
    assert (profile_dir / "keys" / "default.xml").read_bytes() == orig_keys
    assert (profile_dir / "palettes" / "classic-swatches.gpl").read_bytes() == orig_palette

    # Installed extensions removed
    for rel in EXPECTED_PAYLOAD_FILES:
        if rel.startswith("extensions/"):
            assert not (profile_dir / rel).exists(), f"Extension should be removed: {rel}"

    # Manifest removed
    assert not (profile_dir / MANIFEST_NAME).exists()

    # Unrelated files untouched
    assert (profile_dir / "extensions" / "mine.py").read_bytes() == unrelated_ext
    assert (profile_dir / "preferences.xml").read_bytes() == unrelated_prefs

    # Backup directory preserved and printed
    backup_root = profile_dir / BACKUP_DIR_NAME
    assert backup_root.is_dir()
    assert str(backup_root) in uninstall_res.stdout

    # Uninstall banner must NOT print install completion message
    assert "injected successfully" not in uninstall_res.stdout
    assert "UNINSTALL COMPLETE" in uninstall_res.stdout


def test_uninstall_after_fresh_install_removes_installed_files_only(tmp_path):
    """(d) Uninstall after fresh install removes all installed files while leaving unrelated files."""
    profile_dir = tmp_path / "profile"
    home_dir = tmp_path / "home"
    home_dir.mkdir()

    unrelated_ext = b"# keep me\n"
    unrelated_prefs = b"<inkscape/>\n"
    (profile_dir / "extensions").mkdir(parents=True)
    (profile_dir / "extensions" / "mine.py").write_bytes(unrelated_ext)
    (profile_dir / "preferences.xml").write_bytes(unrelated_prefs)

    install_res = _run_install_sh([], profile_dir, home_dir)
    assert install_res.returncode == 0

    uninstall_res = _run_install_sh(["--uninstall"], profile_dir, home_dir)
    assert uninstall_res.returncode == 0, f"stdout:\n{uninstall_res.stdout}\nstderr:\n{uninstall_res.stderr}"
    assert list(home_dir.iterdir()) == []

    for rel in EXPECTED_PAYLOAD_FILES:
        assert not (profile_dir / rel).exists(), f"Installed file not removed: {rel}"

    assert not (profile_dir / MANIFEST_NAME).exists()
    assert (profile_dir / "extensions" / "mine.py").read_bytes() == unrelated_ext
    assert (profile_dir / "preferences.xml").read_bytes() == unrelated_prefs
    assert "injected successfully" not in uninstall_res.stdout


def test_double_install_then_uninstall_restores_original_not_afterburner(tmp_path):
    """(e) Installing twice preserves original backup record; uninstall still restores user's ORIGINAL file."""
    profile_dir = tmp_path / "profile"
    home_dir = tmp_path / "home"
    home_dir.mkdir()

    orig_keys = b"<keys name='True User Original'><bind gaction='app.test' keys='F9'/></keys>\n"
    (profile_dir / "keys").mkdir(parents=True)
    (profile_dir / "keys" / "default.xml").write_bytes(orig_keys)

    # First install
    res1 = _run_install_sh([], profile_dir, home_dir)
    assert res1.returncode == 0
    _, entries_after_1 = _parse_manifest(profile_dir / MANIFEST_NAME)
    first_backup_rel = entries_after_1["keys/default.xml"]
    assert first_backup_rel != ""

    # Second install (idempotent: must NOT overwrite original backup record with Afterburner's file)
    res2 = _run_install_sh([], profile_dir, home_dir)
    assert res2.returncode == 0
    _, entries_after_2 = _parse_manifest(profile_dir / MANIFEST_NAME)
    assert entries_after_2["keys/default.xml"] == first_backup_rel
    assert entries_after_2 == entries_after_1

    # Uninstall must restore user's original bytes, NOT Afterburner's
    res_un = _run_install_sh(["--uninstall"], profile_dir, home_dir)
    assert res_un.returncode == 0
    assert list(home_dir.iterdir()) == []

    restored_bytes = (profile_dir / "keys" / "default.xml").read_bytes()
    assert restored_bytes == orig_keys
    assert restored_bytes != (PAYLOAD_ROOT / "keys" / "default.xml").read_bytes()
    assert not (profile_dir / MANIFEST_NAME).exists()


def test_uninstall_with_no_manifest_exits_zero_and_creates_nothing(tmp_path):
    """(f) --uninstall when no manifest exists exits 0 and creates no profile directories."""
    nonexistent_profile = tmp_path / "does_not_exist_profile"
    home_dir = tmp_path / "home"
    home_dir.mkdir()

    result = _run_install_sh(["--uninstall"], nonexistent_profile, home_dir)
    assert result.returncode == 0, f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}"
    assert not nonexistent_profile.exists(), "Uninstall must not create profile directory"
    assert list(home_dir.iterdir()) == [], "Uninstall must not create anything in HOME"
    assert "injected successfully" not in result.stdout
    assert "manifest" in result.stdout.lower()


def test_unknown_option_exits_2_and_help_exits_0(tmp_path):
    """(g) Unknown options exit with code 2; --help / -h exit 0."""
    profile_dir = tmp_path / "profile"
    home_dir = tmp_path / "home"
    home_dir.mkdir()

    bad = _run_install_sh(["--definitely-unknown"], profile_dir, home_dir)
    assert bad.returncode == 2
    combined_bad = bad.stdout + bad.stderr
    assert "Unknown option" in combined_bad
    assert not profile_dir.exists()
    assert list(home_dir.iterdir()) == []

    for flag in ("--help", "-h"):
        help_res = _run_install_sh([flag], profile_dir, home_dir)
        assert help_res.returncode == 0
        assert "--uninstall" in help_res.stdout
        assert not profile_dir.exists()


def test_install_ps1_static_checks():
    """(h) Static checks on install.ps1: first statement param([switch]$Uninstall) and manifest constants."""
    content = INSTALL_PS1.read_text(encoding="utf-8-sig")

    # Find first non-empty, non-comment line and verify param( is the first statement
    code_lines = [
        line.strip()
        for line in content.splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]
    assert code_lines, "install.ps1 appears empty"
    assert code_lines[0].startswith("param("), (
        f"Expected param(...) as first statement in install.ps1, got: {code_lines[0]!r}"
    )

    # Verify param(...) block declares [switch]$Uninstall
    param_match = re.search(r"param\s*\((.*?)\)", content, flags=re.DOTALL | re.IGNORECASE)
    assert param_match is not None, "param(...) block not found in install.ps1"
    assert re.search(r"\[switch\]\s*\$Uninstall\b", param_match.group(1), flags=re.IGNORECASE), (
        "param(...) block must declare [switch]$Uninstall"
    )

    # Verify manifest filename, header, and backup dir name match bash installer
    assert MANIFEST_NAME in content
    assert MANIFEST_HEADER in content
    assert BACKUP_DIR_NAME in content


def _find_pwsh():
    """Locate PowerShell: AFTERBURNER_PWSH env var first, then PATH."""
    env_path = os.environ.get("AFTERBURNER_PWSH")
    if env_path and os.path.isfile(env_path):
        return env_path
    return shutil.which("pwsh")


PWSH = _find_pwsh()
needs_pwsh = pytest.mark.skipif(PWSH is None, reason="pwsh not available (set AFTERBURNER_PWSH or put pwsh on PATH)")


def _pwsh_env(profile_dir, home_dir, tmp_root):
    env = os.environ.copy()
    env["INKSCAPE_PROFILE_DIR"] = str(profile_dir)
    env["HOME"] = str(home_dir)
    env["APPDATA"] = str(tmp_root / "appdata")
    env["LOCALAPPDATA"] = str(tmp_root / "localappdata")
    env["TERM"] = "dumb"
    env.setdefault("DOTNET_SYSTEM_GLOBALIZATION_INVARIANT", "1")
    env["POWERSHELL_TELEMETRY_OPTOUT"] = "1"
    return env


def _run_install_ps1(args, profile_dir, home_dir, tmp_root):
    return subprocess.run(
        [PWSH, "-NoProfile", "-File", str(INSTALL_PS1), *args],
        cwd=str(REPO_ROOT),
        env=_pwsh_env(profile_dir, home_dir, tmp_root),
        capture_output=True,
        text=True,
        check=False,
    )


@needs_pwsh
def test_install_ps1_syntax_parse_with_pwsh():
    """(h) When pwsh is available, verify install.ps1 parses with zero PowerShell syntax errors."""
    ps_cmd = (
        "$errors = $null; "
        "$tokens = $null; "
        f"[void][System.Management.Automation.Language.Parser]::ParseFile('{INSTALL_PS1}', [ref]$tokens, [ref]$errors); "
        "if ($errors -and $errors.Count -gt 0) { "
        "  $errors | ForEach-Object { [Console]::Error.WriteLine($_.ToString()) }; "
        "  exit 1 "
        "}"
    )
    res = subprocess.run(
        [PWSH, "-NoProfile", "-Command", ps_cmd],
        capture_output=True,
        text=True,
        check=False,
    )
    assert res.returncode == 0, f"PowerShell syntax errors:\n{res.stderr}\n{res.stdout}"


def _make_user_profile(tmp_path):
    profile = tmp_path / "pro file"  # space on purpose
    (profile / "keys").mkdir(parents=True)
    (profile / "palettes").mkdir()
    (profile / "extensions").mkdir()
    (profile / "keys" / "default.xml").write_bytes(b"<keys name='mine'/>\n")
    (profile / "palettes" / "classic-swatches.gpl").write_bytes(b"GIMP Palette\nmine\n")
    (profile / "extensions" / "mine.py").write_bytes(b"# mine\n")
    (profile / "preferences.xml").write_bytes(b"<inkscape/>\n")
    return profile


def _assert_user_files_restored(profile):
    assert (profile / "keys" / "default.xml").read_bytes() == b"<keys name='mine'/>\n"
    assert (profile / "palettes" / "classic-swatches.gpl").read_bytes() == b"GIMP Palette\nmine\n"
    assert (profile / "extensions" / "mine.py").read_bytes() == b"# mine\n"
    assert (profile / "preferences.xml").read_bytes() == b"<inkscape/>\n"
    assert not (profile / MANIFEST_NAME).exists()
    for rel in EXPECTED_PAYLOAD_FILES:
        if rel not in ("keys/default.xml", "palettes/classic-swatches.gpl"):
            assert not (profile / rel).exists(), f"{rel} should have been removed"
    assert (profile / BACKUP_DIR_NAME).is_dir(), "backup directory must be kept"


def _setup_legacy_profile(profile_dir, legacy_palette_backup=True):
    """Simulate a profile installed by an earlier Afterburner release with legacy filenames."""
    (profile_dir / "keys").mkdir(parents=True, exist_ok=True)
    (profile_dir / "palettes").mkdir(parents=True, exist_ok=True)
    (profile_dir / "extensions").mkdir(parents=True, exist_ok=True)

    orig_keys = b"<keys name='User Original Keys'/>\n"
    orig_legacy_palette = b"GIMP Palette\nName: User Legacy Custom Palette\n10 20 30 Custom\n"
    backup_ts = "20260101-120000"
    backup_root = profile_dir / BACKUP_DIR_NAME / backup_ts
    (backup_root / "keys").mkdir(parents=True, exist_ok=True)
    (backup_root / "keys" / "default.xml").write_bytes(orig_keys)

    # Live files from the earlier Afterburner release
    (profile_dir / "keys" / "default.xml").write_bytes(b"<keys name='old-afterburner'/>\n")
    (profile_dir / "palettes" / "CorelDRAW.gpl").write_bytes(b"GIMP Palette\nold-afterburner\n")
    (profile_dir / "extensions" / "cdr_multipage_importer.inx").write_bytes(b"<old-importer-inx/>\n")
    (profile_dir / "extensions" / "cdr_multipage_importer.py").write_bytes(b"# old importer\n")
    (profile_dir / "extensions" / "export_corel_interop.inx").write_bytes(b"<old-export-inx/>\n")
    (profile_dir / "extensions" / "export_corel_interop.py").write_bytes(b"# old export\n")

    legacy_palette_bak_rel = ""
    if legacy_palette_backup:
        (backup_root / "palettes").mkdir(parents=True, exist_ok=True)
        (backup_root / "palettes" / "CorelDRAW.gpl").write_bytes(orig_legacy_palette)
        legacy_palette_bak_rel = f"{BACKUP_DIR_NAME}/{backup_ts}/palettes/CorelDRAW.gpl"

    manifest_lines = [
        MANIFEST_HEADER,
        f"FILE|keys/default.xml|{BACKUP_DIR_NAME}/{backup_ts}/keys/default.xml",
        f"FILE|palettes/CorelDRAW.gpl|{legacy_palette_bak_rel}",
        "FILE|extensions/cdr_multipage_importer.inx|",
        "FILE|extensions/cdr_multipage_importer.py|",
        "FILE|extensions/export_corel_interop.inx|",
        "FILE|extensions/export_corel_interop.py|",
    ]
    (profile_dir / MANIFEST_NAME).write_text("\n".join(manifest_lines) + "\n", encoding="utf-8")
    return orig_keys, orig_legacy_palette


def test_upgrade_from_legacy_install_cleans_legacy_and_preserves_user_backup(tmp_path):
    """Upgrading from an earlier release removes legacy live files, preserves user backups, and uninstall restores them."""
    profile_dir = tmp_path / "profile"
    home_dir = tmp_path / "home"
    home_dir.mkdir()

    orig_keys, orig_legacy_palette = _setup_legacy_profile(profile_dir, legacy_palette_backup=True)

    # Upgrade install
    res = _run_install_sh([], profile_dir, home_dir)
    assert res.returncode == 0, f"stdout:\n{res.stdout}\nstderr:\n{res.stderr}"

    # Legacy live files are removed; new payload files are installed
    for legacy_rel in LEGACY_PAYLOAD_FILES:
        assert not (profile_dir / legacy_rel).exists(), f"Legacy file should be removed: {legacy_rel}"
    for rel in EXPECTED_PAYLOAD_FILES:
        assert (profile_dir / rel).read_bytes() == (PAYLOAD_ROOT / rel).read_bytes()

    # Manifest lists all new files plus the preserved legacy user-backup record (drops empty-backup legacy entries)
    header, entries = _parse_manifest(profile_dir / MANIFEST_NAME)
    assert header == MANIFEST_HEADER
    expected_manifest_keys = sorted(EXPECTED_PAYLOAD_FILES + ["palettes/CorelDRAW.gpl"])
    assert sorted(entries.keys()) == expected_manifest_keys
    assert entries["palettes/CorelDRAW.gpl"].endswith("/palettes/CorelDRAW.gpl")
    assert (profile_dir / entries["palettes/CorelDRAW.gpl"]).read_bytes() == orig_legacy_palette
    assert "extensions/export_corel_interop.py" not in entries
    assert "extensions/export_corel_interop.inx" not in entries

    # Re-running install stays idempotent and keeps the preserved legacy backup record
    res2 = _run_install_sh([], profile_dir, home_dir)
    assert res2.returncode == 0, f"stdout:\n{res2.stdout}\nstderr:\n{res2.stderr}"
    _, entries2 = _parse_manifest(profile_dir / MANIFEST_NAME)
    assert entries2 == entries

    # Uninstall restores user's original keys/default.xml and legacy palettes/CorelDRAW.gpl, removes new files
    un_res = _run_install_sh(["--uninstall"], profile_dir, home_dir)
    assert un_res.returncode == 0, f"stdout:\n{un_res.stdout}\nstderr:\n{un_res.stderr}"
    assert (profile_dir / "keys" / "default.xml").read_bytes() == orig_keys
    assert (profile_dir / "palettes" / "CorelDRAW.gpl").read_bytes() == orig_legacy_palette
    assert not (profile_dir / MANIFEST_NAME).exists()
    for rel in EXPECTED_PAYLOAD_FILES:
        if rel != "keys/default.xml":
            assert not (profile_dir / rel).exists(), f"New payload file should be removed: {rel}"
    assert not (profile_dir / "extensions" / "export_corel_interop.py").exists()
    assert not (profile_dir / "extensions" / "export_corel_interop.inx").exists()


def test_upgrade_cleans_unmanifested_legacy_files_without_inventing_backup(tmp_path):
    """Leftover legacy files with no manifest entry are deleted on install without creating a backup."""
    profile_dir = tmp_path / "profile"
    home_dir = tmp_path / "home"
    home_dir.mkdir()

    (profile_dir / "palettes").mkdir(parents=True)
    (profile_dir / "extensions").mkdir(parents=True)
    for legacy_rel in LEGACY_PAYLOAD_FILES:
        (profile_dir / legacy_rel).write_bytes(b"leftover from earlier release\n")

    res = _run_install_sh([], profile_dir, home_dir)
    assert res.returncode == 0, f"stdout:\n{res.stdout}\nstderr:\n{res.stderr}"

    for legacy_rel in LEGACY_PAYLOAD_FILES:
        assert not (profile_dir / legacy_rel).exists()
    _, entries = _parse_manifest(profile_dir / MANIFEST_NAME)
    assert sorted(entries.keys()) == EXPECTED_PAYLOAD_FILES
    assert not (profile_dir / BACKUP_DIR_NAME).exists()


def test_uninstall_legacy_only_profile_removes_legacy_and_restores_backups(tmp_path):
    """Uninstalling a profile with only a legacy manifest (no upgrade yet) restores backups and deletes legacy files."""
    home_dir = tmp_path / "home"
    home_dir.mkdir()

    # Case 1: legacy palette had a user backup -> must be restored and survive leftover sweep
    profile_backed = tmp_path / "profile_backed"
    orig_keys, orig_legacy_palette = _setup_legacy_profile(profile_backed, legacy_palette_backup=True)
    res1 = _run_install_sh(["--uninstall"], profile_backed, home_dir)
    assert res1.returncode == 0, f"stdout:\n{res1.stdout}\nstderr:\n{res1.stderr}"
    assert (profile_backed / "keys" / "default.xml").read_bytes() == orig_keys
    assert (profile_backed / "palettes" / "CorelDRAW.gpl").read_bytes() == orig_legacy_palette
    assert not (profile_backed / MANIFEST_NAME).exists()
    assert not (profile_backed / "extensions" / "export_corel_interop.py").exists()
    assert not (profile_backed / "extensions" / "export_corel_interop.inx").exists()
    assert not (profile_backed / "extensions" / "cdr_multipage_importer.py").exists()
    assert not (profile_backed / "extensions" / "cdr_multipage_importer.inx").exists()

    # Case 2: legacy palette was Afterburner-created (empty backup) -> must be deleted
    profile_owned = tmp_path / "profile_owned"
    orig_keys2, _ = _setup_legacy_profile(profile_owned, legacy_palette_backup=False)
    res2 = _run_install_sh(["--uninstall"], profile_owned, home_dir)
    assert res2.returncode == 0, f"stdout:\n{res2.stdout}\nstderr:\n{res2.stderr}"
    assert (profile_owned / "keys" / "default.xml").read_bytes() == orig_keys2
    assert not (profile_owned / "palettes" / "CorelDRAW.gpl").exists()
    assert not (profile_owned / MANIFEST_NAME).exists()
    assert not (profile_owned / "extensions" / "export_corel_interop.py").exists()
    assert not (profile_owned / "extensions" / "export_corel_interop.inx").exists()


@needs_pwsh
def test_install_ps1_install_twice_uninstall_restores_originals(tmp_path):
    """PowerShell: backup, idempotent second install, -Uninstall restores originals and keeps unrelated files."""
    home = tmp_path / "home"
    home.mkdir()
    profile = _make_user_profile(tmp_path)

    for _ in range(2):
        res = _run_install_ps1([], profile, home, tmp_path)
        assert res.returncode == 0, res.stdout + res.stderr

    manifest = profile / MANIFEST_NAME
    raw = manifest.read_bytes()
    assert b"\r" not in raw, "manifest must use LF line endings"
    header, entries = _parse_manifest(manifest)
    assert header == MANIFEST_HEADER
    assert sorted(entries) == EXPECTED_PAYLOAD_FILES
    assert entries["keys/default.xml"].startswith(BACKUP_DIR_NAME + "/")
    assert "\\" not in raw.decode("utf-8")
    assert (profile / "keys" / "default.xml").read_bytes() == (PAYLOAD_ROOT / "keys" / "default.xml").read_bytes()

    res = _run_install_ps1(["-Uninstall"], profile, home, tmp_path)
    assert res.returncode == 0, res.stdout + res.stderr
    _assert_user_files_restored(profile)


@needs_pwsh
def test_install_ps1_uninstall_without_manifest_creates_nothing(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    profile = tmp_path / "none"
    res = _run_install_ps1(["-Uninstall"], profile, home, tmp_path)
    assert res.returncode == 0, res.stdout + res.stderr
    assert not profile.exists()
    assert not (tmp_path / "appdata").exists()


@needs_pwsh
def test_manifest_is_shared_between_install_sh_and_install_ps1(tmp_path):
    """bash install -> pwsh uninstall, and pwsh install -> bash uninstall both restore originals."""
    home = tmp_path / "home"
    home.mkdir()

    profile = _make_user_profile(tmp_path)
    res = _run_install_sh([], profile, home)
    assert res.returncode == 0, res.stdout + res.stderr
    res = _run_install_ps1(["-Uninstall"], profile, home, tmp_path)
    assert res.returncode == 0, res.stdout + res.stderr
    _assert_user_files_restored(profile)

    shutil.rmtree(profile)
    profile = _make_user_profile(tmp_path)
    res = _run_install_ps1([], profile, home, tmp_path)
    assert res.returncode == 0, res.stdout + res.stderr
    res = _run_install_sh(["--uninstall"], profile, home)
    assert res.returncode == 0, res.stdout + res.stderr
    _assert_user_files_restored(profile)


@needs_pwsh
def test_install_ps1_fresh_install_writes_only_new_names(tmp_path):
    """PowerShell: fresh install writes only the new payload filenames, not legacy filenames."""
    home = tmp_path / "home"
    home.mkdir()
    profile = tmp_path / "fresh_ps1"

    res = _run_install_ps1([], profile, home, tmp_path)
    assert res.returncode == 0, res.stdout + res.stderr
    for rel in EXPECTED_PAYLOAD_FILES:
        assert (profile / rel).read_bytes() == (PAYLOAD_ROOT / rel).read_bytes()
    for legacy_rel in LEGACY_PAYLOAD_FILES:
        assert not (profile / legacy_rel).exists()
    assert "v2.4" in res.stdout
    assert "corel" not in res.stdout.lower()


@needs_pwsh
def test_install_ps1_upgrade_from_legacy_and_uninstall(tmp_path):
    """PowerShell: upgrade removes legacy live files, keeps user backups, and -Uninstall restores them."""
    home = tmp_path / "home"
    home.mkdir()
    profile = tmp_path / "upgrade_ps1"
    orig_keys, orig_legacy_palette = _setup_legacy_profile(profile, legacy_palette_backup=True)

    res = _run_install_ps1([], profile, home, tmp_path)
    assert res.returncode == 0, res.stdout + res.stderr
    for legacy_rel in LEGACY_PAYLOAD_FILES:
        assert not (profile / legacy_rel).exists()
    for rel in EXPECTED_PAYLOAD_FILES:
        assert (profile / rel).read_bytes() == (PAYLOAD_ROOT / rel).read_bytes()

    _, entries = _parse_manifest(profile / MANIFEST_NAME)
    assert sorted(entries.keys()) == sorted(EXPECTED_PAYLOAD_FILES + ["palettes/CorelDRAW.gpl"])
    assert (profile / entries["palettes/CorelDRAW.gpl"]).read_bytes() == orig_legacy_palette

    res_un = _run_install_ps1(["-Uninstall"], profile, home, tmp_path)
    assert res_un.returncode == 0, res_un.stdout + res_un.stderr
    assert (profile / "keys" / "default.xml").read_bytes() == orig_keys
    assert (profile / "palettes" / "CorelDRAW.gpl").read_bytes() == orig_legacy_palette
    assert not (profile / MANIFEST_NAME).exists()
    for rel in EXPECTED_PAYLOAD_FILES:
        if rel != "keys/default.xml":
            assert not (profile / rel).exists()


@needs_pwsh
def test_install_ps1_uninstall_legacy_only_profile(tmp_path):
    """PowerShell: -Uninstall on a legacy-only profile restores backups and deletes legacy files."""
    home = tmp_path / "home"
    home.mkdir()
    profile = tmp_path / "legacy_only_ps1"
    orig_keys, orig_legacy_palette = _setup_legacy_profile(profile, legacy_palette_backup=True)

    res = _run_install_ps1(["-Uninstall"], profile, home, tmp_path)
    assert res.returncode == 0, res.stdout + res.stderr
    assert (profile / "keys" / "default.xml").read_bytes() == orig_keys
    assert (profile / "palettes" / "CorelDRAW.gpl").read_bytes() == orig_legacy_palette
    assert not (profile / MANIFEST_NAME).exists()
    assert not (profile / "extensions" / "export_corel_interop.py").exists()
    assert not (profile / "extensions" / "export_corel_interop.inx").exists()
