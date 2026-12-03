#!/usr/bin/env bash

# ==============================================================================
# Afterburner: Inkscape Workspace Engine & Add-on Deployer
# Targets: Inkscape across Linux & macOS
# ==============================================================================

set -euo pipefail

# --- ANSI 256-Color & Format Palette ---
RST='\033[0m'
BOLD='\033[1m'

# Flame & Energy Palette
FIRE_RED='\033[38;5;196m'
FIRE_ORANGE='\033[38;5;208m'
FIRE_GOLD='\033[38;5;220m'
NEON_CYAN='\033[38;5;51m'
EMERALD_GREEN='\033[38;5;46m'
DIM_GRAY='\033[38;5;242m'
BRIGHT_WHITE='\033[1;37m'

# --- Badge Logger Helpers ---
log_info()    { echo -e "  ${NEON_CYAN}ℹ [ INFO ]${RST}  $1"; }
log_patch()   { echo -e "  ${FIRE_ORANGE}🔥 [ PATCH ]${RST} $1"; }
log_success() { echo -e "  ${EMERALD_GREEN}✔ [ SUCCESS ]${RST} $1"; }
log_warn()    { echo -e "  ${FIRE_GOLD}⚠ [ WARN ]${RST}  $1"; }
log_error()   { echo -e "  ${FIRE_RED}✖ [ ERROR ]${RST} $1"; }

# --- Header Banner ---
draw_banner() {
    clear 2>/dev/null || true
    echo -e "${FIRE_RED}${BOLD}"
    cat << 'EOF'
  █████╗ ███████╗████████╗███████╗██████╗ ██████╗ ██╗   ██╗██████╗ ███╗   ██╗███████╗██████╗ 
 ██╔══██╗██╔════╝╚══██╔══╝██╔════╝██╔══██╗██╔══██╗██║   ██║██╔══██╗████╗  ██║██╔════╝██╔══██╗
 ███████║█████╗     ██║   █████╗  ██████╔╝██████╔╝██║   ██║██████╔╝██╔██╗ ██║█████╗  ██████╔╝
 ██╔══██║██╔══╝     ██║   ██╔══╝  ██╔══██╗██╔══██╗██║   ██║██╔══██╗██║╚██╗██║██╔══╝  ██╔══██╗
 ██║  ██║██║        ██║   ███████╗██║  ██║██████╔╝╚██████╔╝██║  ██║██║ ╚████║███████╗██║  ██║
 ╚═╝  ╚═╝╚═╝        ╚═╝   ╚══════╝╚═╝  ╚═╝╚═════╝  ╚═════╝ ╚═╝  ╚═╝╚═╝  ╚═══╝╚══════╝╚═╝  ╚═╝
EOF
    echo -e "${RST}"
    echo -e "  ${FIRE_ORANGE}🔥 Inkscape workspace add-on${RST} ${DIM_GRAY}|${RST} ${NEON_CYAN}v2.4${RST}"
    echo -e "  ${DIM_GRAY}─────────────────────────────────────────────────────────────────────────────────────────────${RST}"
    echo ""
}

# --- Environment & Constants ---
OS_NAME="$(uname -s)"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PAYLOAD_DIR="$SCRIPT_DIR/config-payload"
MANIFEST_FILENAME="afterburner-manifest.txt"
MANIFEST_HEADER="# Afterburner install manifest v1"
BACKUP_ROOT_DIRNAME="afterburner-backup"
MODE="install"

print_usage() {
    cat << 'EOF'
Usage: ./install.sh [OPTIONS]

Deploy or remove the Afterburner Inkscape workspace add-on
(keyboard shortcuts, palettes, and extensions).

Options:
  --uninstall    Restore backed-up original files and remove Afterburner files
                 listed in each detected profile's afterburner-manifest.txt.
  -h, --help     Show this help message and exit.

Environment:
  INKSCAPE_PROFILE_DIR   Explicit Inkscape profile directory to patch or
                         uninstall in addition to detected standard profiles.
EOF
}

parse_args() {
    while (( $# > 0 )); do
        case "$1" in
            --uninstall)
                MODE="uninstall"
                shift
                ;;
            -h|--help)
                print_usage
                exit 0
                ;;
            *)
                log_error "Unknown option: $1" >&2
                echo "  Run './install.sh --help' for usage." >&2
                exit 2
                ;;
        esac
    done
}

# --- Target Paths ---
declare -a INKSCAPE_TARGETS=(
    "$HOME/.var/app/org.inkscape.Inkscape/config/inkscape" # Linux Flatpak
    "$HOME/snap/inkscape/current/.config/inkscape"         # Linux Snap
    "$HOME/.config/inkscape"                               # Linux Native APT / Standard
    "$HOME/Library/Application Support/org.inkscape.Inkscape/config/inkscape" # macOS App (1.2+)
    "$HOME/Library/Application Support/Inkscape"           # macOS Native / Homebrew
)

declare -a PATCHED_PATHS=()
declare -a BACKUP_DIRS=()
declare -a UNINSTALLED_PATHS=()
declare -a PRESERVED_BACKUP_ROOTS=()
declare -a PAYLOAD_REL_FILES=()
declare -a MANIFEST_REL_PATHS=()
declare -a MANIFEST_BACKUP_PATHS=()

# Legacy filenames from earlier Afterburner releases removed on upgrade/uninstall
declare -a LEGACY_REL_FILES=(
    "palettes/CorelDRAW.gpl"
    "extensions/export_corel_interop.py"
    "extensions/export_corel_interop.inx"
)

# Current and legacy payload paths checked during uninstall leftover sweep
declare -a UNINSTALL_SWEEP_FILES=(
    "palettes/classic-swatches.gpl"
    "palettes/CorelDRAW.gpl"
    "extensions/export_pdf_eps.py"
    "extensions/export_pdf_eps.inx"
    "extensions/export_corel_interop.py"
    "extensions/export_corel_interop.inx"
)

normalize_path() {
    local p="$1"
    while [[ "$p" != "/" && "$p" == */ ]]; do
        p="${p%/}"
    done
    printf '%s' "$p"
}

is_safe_rel_path() {
    local rel="$1"
    if [[ -z "$rel" || "$rel" == /* || "$rel" == "." || "$rel" == ".." || "$rel" == ../* || "$rel" == */.. || "$rel" == */../* ]]; then
        return 1
    fi
    return 0
}

is_already_patched() {
    local candidate
    candidate="$(normalize_path "$1")"
    if (( ${#PATCHED_PATHS[@]} == 0 )); then
        return 1
    fi
    local existing
    for existing in "${PATCHED_PATHS[@]}"; do
        if [[ "$(normalize_path "$existing")" == "$candidate" ]]; then
            return 0
        fi
    done
    return 1
}

is_already_uninstalled() {
    local candidate
    candidate="$(normalize_path "$1")"
    if (( ${#UNINSTALLED_PATHS[@]} == 0 )); then
        return 1
    fi
    local existing
    for existing in "${UNINSTALLED_PATHS[@]}"; do
        if [[ "$(normalize_path "$existing")" == "$candidate" ]]; then
            return 0
        fi
    done
    return 1
}

collect_dir_files() {
    local base_dir="$1"
    local rel_prefix="$2"
    local src_dir="$base_dir/$rel_prefix"
    if [[ ! -d "$src_dir" ]]; then
        return 0
    fi
    local item base rel_path
    for item in "$src_dir"/*; do
        if [[ ! -e "$item" && ! -L "$item" ]]; then
            continue
        fi
        base="$(basename "$item")"
        if [[ "$base" == "__pycache__" || "$base" == *.pyc ]]; then
            continue
        fi
        rel_path="${rel_prefix}/${base}"
        if [[ -d "$item" && ! -L "$item" ]]; then
            collect_dir_files "$base_dir" "$rel_path"
        else
            PAYLOAD_REL_FILES+=("$rel_path")
        fi
    done
}

load_manifest() {
    local manifest_file="$1"
    MANIFEST_REL_PATHS=()
    MANIFEST_BACKUP_PATHS=()
    if [[ ! -f "$manifest_file" ]]; then
        return 0
    fi
    local line kind rel_path backup_rel
    while IFS= read -r line || [[ -n "$line" ]]; do
        line="${line%$'\r'}"
        if [[ -z "$line" || "$line" == \#* ]]; then
            continue
        fi
        IFS='|' read -r kind rel_path backup_rel <<< "$line"
        if [[ "$kind" == "FILE" && -n "$rel_path" ]]; then
            MANIFEST_REL_PATHS+=("$rel_path")
            MANIFEST_BACKUP_PATHS+=("$backup_rel")
        fi
    done < "$manifest_file"
}

manifest_has_rel_path() {
    local needle="$1"
    if (( ${#MANIFEST_REL_PATHS[@]} == 0 )); then
        return 1
    fi
    local existing
    for existing in "${MANIFEST_REL_PATHS[@]}"; do
        if [[ "$existing" == "$needle" ]]; then
            return 0
        fi
    done
    return 1
}

write_manifest() {
    local manifest_file="$1"
    local tmp_file="${manifest_file}.tmp.$$"
    {
        printf '%s\n' "$MANIFEST_HEADER"
        local count="${#MANIFEST_REL_PATHS[@]}"
        local i=0
        while (( i < count )); do
            printf 'FILE|%s|%s\n' "${MANIFEST_REL_PATHS[$i]}" "${MANIFEST_BACKUP_PATHS[$i]}"
            i=$((i + 1))
        done
    } > "$tmp_file"
    mv -f "$tmp_file" "$manifest_file"
}

cleanup_empty_parents() {
    local dir="$1"
    local stop_root="$2"
    dir="$(normalize_path "$dir")"
    stop_root="$(normalize_path "$stop_root")"
    while [[ -n "$dir" && "$dir" != "/" && "$dir" != "$stop_root" ]]; do
        case "$dir" in
            "$stop_root"/*)
                rmdir "$dir" 2>/dev/null || break
                dir="$(dirname "$dir")"
                ;;
            *)
                break
                ;;
        esac
    done
}

install_to_profile() {
    local target_dir
    target_dir="$(normalize_path "$1")"
    local source_inkscape="$2"
    local manifest_file="$target_dir/$MANIFEST_FILENAME"
    local timestamp
    timestamp="$(date +"%Y%m%d-%H%M%S")"
    local backup_rel_root="${BACKUP_ROOT_DIRNAME}/${timestamp}"
    local backup_abs_root="${target_dir}/${backup_rel_root}"
    local backed_up_count=0

    # Collect payload relative file paths (skipping __pycache__ and *.pyc)
    PAYLOAD_REL_FILES=()
    local sub
    for sub in "keys" "palettes" "extensions"; do
        collect_dir_files "$source_inkscape" "$sub"
    done

    # Load any existing manifest so re-running install keeps original backup records
    load_manifest "$manifest_file"

    # Phase 1: Backup pre-existing files before copying anything
    local rel_path dst_file backup_rel backup_file backup_parent
    if (( ${#PAYLOAD_REL_FILES[@]} > 0 )); then
        for rel_path in "${PAYLOAD_REL_FILES[@]}"; do
            if manifest_has_rel_path "$rel_path"; then
                continue
            fi
            dst_file="$target_dir/$rel_path"
            if [[ -f "$dst_file" ]]; then
                backup_rel="${backup_rel_root}/${rel_path}"
                backup_file="${target_dir}/${backup_rel}"
                backup_parent="$(dirname "$backup_file")"
                mkdir -p "$backup_parent"
                cp -p "$dst_file" "$backup_file"
                MANIFEST_REL_PATHS+=("$rel_path")
                MANIFEST_BACKUP_PATHS+=("$backup_rel")
                backed_up_count=$((backed_up_count + 1))
            else
                MANIFEST_REL_PATHS+=("$rel_path")
                MANIFEST_BACKUP_PATHS+=("")
            fi
        done
    fi

    if (( backed_up_count > 0 )); then
        BACKUP_DIRS+=("$backup_abs_root")
        log_info "Backed up ${backed_up_count} pre-existing file(s) to: ${BRIGHT_WHITE}${backup_abs_root}${RST}"
    fi

    # Phase 2: Create profile subdirs and copy payload files
    mkdir -p "$target_dir/keys" "$target_dir/palettes" "$target_dir/extensions"

    local src_file dst_parent
    if (( ${#PAYLOAD_REL_FILES[@]} > 0 )); then
        for rel_path in "${PAYLOAD_REL_FILES[@]}"; do
            src_file="$source_inkscape/$rel_path"
            dst_file="$target_dir/$rel_path"
            dst_parent="$(dirname "$dst_file")"
            mkdir -p "$dst_parent"
            if [[ -f "$dst_file" || -L "$dst_file" ]]; then
                rm -f "$dst_file"
            fi
            cp -R "$src_file" "$dst_file"
        done
    fi

    local ext_script
    for ext_script in "cdr_multipage_importer.py" "export_pdf_eps.py"; do
        if [[ -f "$target_dir/extensions/$ext_script" ]]; then
            chmod +x "$target_dir/extensions/$ext_script"
        fi
    done

    # Phase 2b: Clean up legacy filenames from earlier Afterburner releases
    local legacy_rel legacy_file
    local -a new_manifest_rels=()
    local -a new_manifest_backups=()
    local m_count="${#MANIFEST_REL_PATHS[@]}"
    local m_idx=0
    local m_rel m_bak drop_entry

    for legacy_rel in "${LEGACY_REL_FILES[@]}"; do
        legacy_file="$target_dir/$legacy_rel"
        if [[ -e "$legacy_file" || -L "$legacy_file" ]]; then
            rm -f "$legacy_file"
        fi
    done

    while (( m_idx < m_count )); do
        m_rel="${MANIFEST_REL_PATHS[$m_idx]}"
        m_bak="${MANIFEST_BACKUP_PATHS[$m_idx]}"
        m_idx=$((m_idx + 1))
        drop_entry=0
        if [[ -z "$m_bak" ]]; then
            for legacy_rel in "${LEGACY_REL_FILES[@]}"; do
                if [[ "$m_rel" == "$legacy_rel" ]]; then
                    drop_entry=1
                    break
                fi
            done
        fi
        if (( drop_entry == 0 )); then
            new_manifest_rels+=("$m_rel")
            new_manifest_backups+=("$m_bak")
        fi
    done

    MANIFEST_REL_PATHS=()
    MANIFEST_BACKUP_PATHS=()
    if (( ${#new_manifest_rels[@]} > 0 )); then
        MANIFEST_REL_PATHS=("${new_manifest_rels[@]}")
        MANIFEST_BACKUP_PATHS=("${new_manifest_backups[@]}")
    fi

    # Phase 3: Write manifest
    write_manifest "$manifest_file"

    PATCHED_PATHS+=("$target_dir")
}

uninstall_from_profile() {
    local target_dir
    target_dir="$(normalize_path "$1")"
    local manifest_file="$target_dir/$MANIFEST_FILENAME"

    if [[ ! -f "$manifest_file" ]]; then
        return 0
    fi

    log_patch "Found Afterburner manifest at: ${BRIGHT_WHITE}${manifest_file}${RST}"

    load_manifest "$manifest_file"

    local restored_count=0
    local removed_count=0
    local count="${#MANIFEST_REL_PATHS[@]}"
    local i=0
    local rel_path backup_rel dst_file backup_file dst_parent
    local -a restored_rel_paths=()

    while (( i < count )); do
        rel_path="${MANIFEST_REL_PATHS[$i]}"
        backup_rel="${MANIFEST_BACKUP_PATHS[$i]}"
        i=$((i + 1))

        if ! is_safe_rel_path "$rel_path"; then
            log_warn "Skipping unsafe manifest path: ${rel_path}"
            continue
        fi

        dst_file="$target_dir/$rel_path"

        if [[ -n "$backup_rel" ]]; then
            if ! is_safe_rel_path "$backup_rel"; then
                log_warn "Skipping unsafe backup path for '${rel_path}': ${backup_rel}"
                continue
            fi
            backup_file="$target_dir/$backup_rel"
            if [[ -e "$backup_file" ]]; then
                dst_parent="$(dirname "$dst_file")"
                mkdir -p "$dst_parent"
                rm -f "$dst_file"
                cp -p "$backup_file" "$dst_file"
                restored_count=$((restored_count + 1))
                restored_rel_paths+=("$rel_path")
            else
                log_warn "Backup file missing for '${rel_path}': ${backup_file}"
                if [[ -e "$dst_file" || -L "$dst_file" ]]; then
                    rm -f "$dst_file"
                    removed_count=$((removed_count + 1))
                    cleanup_empty_parents "$(dirname "$dst_file")" "$target_dir"
                fi
            fi
        else
            if [[ -e "$dst_file" || -L "$dst_file" ]]; then
                rm -f "$dst_file"
                removed_count=$((removed_count + 1))
                cleanup_empty_parents "$(dirname "$dst_file")" "$target_dir"
            fi
        fi
    done

    # Leftover sweep for current and legacy Afterburner payload files not restored from backup
    local sweep_rel sweep_file was_restored r_path
    for sweep_rel in "${UNINSTALL_SWEEP_FILES[@]}"; do
        was_restored=0
        if (( ${#restored_rel_paths[@]} > 0 )); then
            for r_path in "${restored_rel_paths[@]}"; do
                if [[ "$r_path" == "$sweep_rel" ]]; then
                    was_restored=1
                    break
                fi
            done
        fi
        if (( was_restored == 1 )); then
            continue
        fi
        sweep_file="$target_dir/$sweep_rel"
        if [[ -e "$sweep_file" || -L "$sweep_file" ]]; then
            rm -f "$sweep_file"
            removed_count=$((removed_count + 1))
            cleanup_empty_parents "$(dirname "$sweep_file")" "$target_dir"
        fi
    done

    rm -f "$manifest_file"

    log_success "Restored ${restored_count} original file(s) and removed ${removed_count} Afterburner file(s)."
    if [[ -d "$target_dir/$BACKUP_ROOT_DIRNAME" ]]; then
        log_info "Backup directory preserved at: ${BRIGHT_WHITE}${target_dir}/${BACKUP_ROOT_DIRNAME}${RST}"
        PRESERVED_BACKUP_ROOTS+=("$target_dir/$BACKUP_ROOT_DIRNAME")
    fi
    echo ""

    UNINSTALLED_PATHS+=("$target_dir")
}

run_uninstall() {
    log_info "Scanning active system environment for Afterburner installation manifests..."
    echo ""

    # 1. Check INKSCAPE_PROFILE_DIR override first (never create directories)
    if [[ -n "${INKSCAPE_PROFILE_DIR:-}" ]]; then
        local override_path
        override_path="$(normalize_path "$INKSCAPE_PROFILE_DIR")"
        if [[ -f "$override_path/$MANIFEST_FILENAME" ]]; then
            uninstall_from_profile "$override_path"
        fi
    fi

    # 2. Check standard detected profile locations (skipping duplicates)
    local base_path
    for base_path in "${INKSCAPE_TARGETS[@]}"; do
        if [[ -f "$base_path/$MANIFEST_FILENAME" ]]; then
            if is_already_uninstalled "$base_path"; then
                continue
            fi
            uninstall_from_profile "$base_path"
        fi
    done
}

default_profile_path() {
    if [[ "$OS_NAME" == "Darwin" ]]; then
        printf '%s' "$HOME/Library/Application Support/org.inkscape.Inkscape/config/inkscape"
    else
        printf '%s' "$HOME/.config/inkscape"
    fi
}

deploy_inkscape_patch() {
    log_info "Scanning active system environment for Inkscape profiles..."
    echo ""
    local source_inkscape="$PAYLOAD_DIR/inkscape"

    if [[ ! -d "$source_inkscape" ]]; then
        log_warn "No Inkscape payload found in '$source_inkscape'. Skipping Module."
        return 0
    fi

    # 1. Honor INKSCAPE_PROFILE_DIR override if set and non-empty
    if [[ -n "${INKSCAPE_PROFILE_DIR:-}" ]]; then
        local override_path
        override_path="$(normalize_path "$INKSCAPE_PROFILE_DIR")"
        if [[ -d "$override_path" ]]; then
            log_patch "Found INKSCAPE_PROFILE_DIR profile at: ${BRIGHT_WHITE}${override_path}${RST}"
        else
            log_info "INKSCAPE_PROFILE_DIR is set; initializing profile at: ${BRIGHT_WHITE}${override_path}${RST}"
        fi
        install_to_profile "$override_path" "$source_inkscape"
        log_success "Injected shortcuts, palettes & extensions."
        echo ""
    fi

    # 2. Deploy to all detected existing profiles (skipping duplicates)
    local base_path
    for base_path in "${INKSCAPE_TARGETS[@]}"; do
        if [[ -d "$base_path" ]]; then
            if is_already_patched "$base_path"; then
                continue
            fi
            log_patch "Found target Inkscape profile at: ${BRIGHT_WHITE}${base_path}${RST}"
            install_to_profile "$base_path" "$source_inkscape"
            log_success "Injected shortcuts, palettes & extensions."
            echo ""
        fi
    done

    # 3. Fallback to OS default profile if no target was found
    if (( ${#PATCHED_PATHS[@]} == 0 )); then
        local default_path
        default_path="$(default_profile_path)"
        log_warn "No active Inkscape installation paths found."
        log_info "Initializing default Inkscape profile path: ${BRIGHT_WHITE}${default_path}${RST}"
        install_to_profile "$default_path" "$source_inkscape"
        log_success "Created profile & injected Afterburner v2.4 payload."
        echo ""
    fi
}

check_runtime_tools() {
    local missing_any=0
    local hint_inkscape hint_cdr hint_pdf_svg hint_pdf_merge

    if [[ "$OS_NAME" == "Darwin" ]]; then
        hint_inkscape="brew install --cask inkscape (or download from inkscape.org; Inkscape >= 1.2 required)"
        hint_cdr="brew install libcdr  OR  brew install --cask libreoffice"
        hint_pdf_svg="brew install poppler  OR  brew install pdf2svg"
        hint_pdf_merge="brew install qpdf poppler  OR  pip install pypdf"
    else
        hint_inkscape="install Inkscape >= 1.2 via your distro package manager, Flatpak, or Snap"
        hint_cdr="sudo apt install libcdr-tools  OR  sudo apt install libreoffice (or distro equivalent)"
        hint_pdf_svg="sudo apt install poppler-utils  OR  sudo apt install pdf2svg (or distro equivalent)"
        hint_pdf_merge="sudo apt install qpdf poppler-utils  OR  pip install pypdf (or distro equivalent)"
    fi

    if ! command -v inkscape >/dev/null 2>&1; then
        log_warn "Inkscape not found on PATH (Inkscape >= 1.2 is required for PDF export): ${hint_inkscape}"
        missing_any=1
    fi

    if ! command -v cdr2xhtml >/dev/null 2>&1 && ! command -v soffice >/dev/null 2>&1; then
        log_warn "Optional .cdr importer backend not found (cdr2xhtml or soffice): ${hint_cdr}"
        missing_any=1
    fi

    if ! command -v pdftocairo >/dev/null 2>&1 && ! command -v pdf2svg >/dev/null 2>&1; then
        log_warn "Optional PDF-to-SVG tool not found (pdftocairo or pdf2svg; Inkscape's own PDF import is used if neither): ${hint_pdf_svg}"
        missing_any=1
    fi

    if ! command -v qpdf >/dev/null 2>&1 && ! command -v pdfunite >/dev/null 2>&1; then
        log_warn "Optional multi-page PDF merge tool not found (pypdf/qpdf/pdfunite; Inkscape's native multi-page export is used otherwise): ${hint_pdf_merge}"
        missing_any=1
    fi

    if (( missing_any == 1 )); then
        echo ""
    fi
}

main() {
    parse_args "$@"
    draw_banner

    if [[ "$MODE" == "uninstall" ]]; then
        run_uninstall

        echo -e "  ${DIM_GRAY}─────────────────────────────────────────────────────────────────────────────────────────────${RST}"
        if (( ${#UNINSTALLED_PATHS[@]} == 0 )); then
            echo -e "  ${NEON_CYAN}ℹ [ UNINSTALL ] No Afterburner installation manifest found; nothing to uninstall.${RST}"
        else
            echo -e "  ${EMERALD_GREEN}✔ [ UNINSTALL COMPLETE ] Afterburner removed successfully.${RST}"
            echo -e "  ${NEON_CYAN}Uninstalled from profile path(s):${RST}"
            local uninstalled_path
            for uninstalled_path in "${UNINSTALLED_PATHS[@]}"; do
                echo -e "    ${BRIGHT_WHITE}- ${uninstalled_path}${RST}"
            done
            if (( ${#PRESERVED_BACKUP_ROOTS[@]} > 0 )); then
                echo -e "  ${NEON_CYAN}Backup directory preserved at:${RST}"
                local backup_root
                for backup_root in "${PRESERVED_BACKUP_ROOTS[@]}"; do
                    echo -e "    ${BRIGHT_WHITE}- ${backup_root}${RST}"
                done
            fi
            echo -e "  ${FIRE_GOLD}👉 Restart Inkscape to apply changes.${RST}"
        fi
        echo -e "  ${DIM_GRAY}─────────────────────────────────────────────────────────────────────────────────────────────${RST}"
        echo ""
        return 0
    fi

    if [[ ! -d "$PAYLOAD_DIR" ]]; then
        log_error "Payload directory '${PAYLOAD_DIR}' not found."
        log_error "Please run this script from the root of the Afterburner folder."
        echo ""
        exit 1
    fi

    deploy_inkscape_patch
    check_runtime_tools

    echo -e "  ${DIM_GRAY}─────────────────────────────────────────────────────────────────────────────────────────────${RST}"
    echo -e "  ${EMERALD_GREEN}🚀 [ COMPLETE ] Afterburner v2.4 injected successfully!${RST}"
    if (( ${#PATCHED_PATHS[@]} > 0 )); then
        echo -e "  ${NEON_CYAN}Patched profile path(s):${RST}"
        local patched_path
        for patched_path in "${PATCHED_PATHS[@]}"; do
            echo -e "    ${BRIGHT_WHITE}- ${patched_path}${RST}"
        done
    fi
    if (( ${#BACKUP_DIRS[@]} > 0 )); then
        echo -e "  ${NEON_CYAN}Backup location(s):${RST}"
        local backup_dir
        for backup_dir in "${BACKUP_DIRS[@]}"; do
            echo -e "    ${BRIGHT_WHITE}- ${backup_dir}${RST}"
        done
    fi
    echo -e "  ${NEON_CYAN}To uninstall and restore backups:${RST} ${BRIGHT_WHITE}./install.sh --uninstall${RST}"
    echo -e "  ${FIRE_GOLD}👉 Restart Inkscape to activate your Afterburner shortcuts and extensions.${RST}"
    echo -e "  ${DIM_GRAY}─────────────────────────────────────────────────────────────────────────────────────────────${RST}"
    echo ""
}

main "$@"
