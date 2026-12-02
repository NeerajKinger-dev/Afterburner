#!/usr/bin/env bash

# ==============================================================================
# Afterburner: Workspace Engine & CorelDRAW Patch Deployer
# Targets: Inkscape (CorelDRAW Profile) across Linux & macOS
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
    echo -e "  ${FIRE_ORANGE}🔥 CorelDRAW to Inkscape Workspace Engine${RST} ${DIM_GRAY}|${RST} ${NEON_CYAN}v2.2 Release${RST}"
    echo -e "  ${DIM_GRAY}─────────────────────────────────────────────────────────────────────────────────────────────${RST}"
    echo ""
}

# --- Environment & Payload Verification ---
OS_NAME="$(uname -s)"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PAYLOAD_DIR="$SCRIPT_DIR/config-payload"

if [[ ! -d "$PAYLOAD_DIR" ]]; then
    draw_banner
    log_error "Payload directory '${PAYLOAD_DIR}' not found."
    log_error "Please run this script from the root of the Afterburner folder."
    echo ""
    exit 1
fi

# --- Target Paths ---
declare -a INKSCAPE_TARGETS=(
    "$HOME/.var/app/org.inkscape.Inkscape/config/inkscape" # Linux Flatpak
    "$HOME/snap/inkscape/current/.config/inkscape"         # Linux Snap
    "$HOME/.config/inkscape"                               # Linux Native APT / Standard
    "$HOME/Library/Application Support/org.inkscape.Inkscape/config/inkscape" # macOS App (1.2+)
    "$HOME/Library/Application Support/Inkscape"           # macOS Native / Homebrew
)

declare -a PATCHED_PATHS=()

normalize_path() {
    local p="$1"
    while [[ "$p" != "/" && "$p" == */ ]]; do
        p="${p%/}"
    done
    printf '%s' "$p"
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

copy_dir_contents() {
    local src_dir="$1"
    local dst_dir="$2"
    if [[ ! -d "$src_dir" ]]; then
        return 0
    fi
    mkdir -p "$dst_dir"
    local item base
    for item in "$src_dir"/*; do
        if [[ ! -e "$item" && ! -L "$item" ]]; then
            continue
        fi
        base="$(basename "$item")"
        if [[ "$base" == "__pycache__" || "$base" == *.pyc ]]; then
            continue
        fi
        if [[ -d "$item" && ! -L "$item" ]]; then
            copy_dir_contents "$item" "$dst_dir/$base"
        else
            cp -R "$item" "$dst_dir/"
        fi
    done
}

install_to_profile() {
    local target_dir
    target_dir="$(normalize_path "$1")"
    local source_inkscape="$2"

    mkdir -p "$target_dir/keys" "$target_dir/palettes" "$target_dir/extensions"

    copy_dir_contents "$source_inkscape/keys" "$target_dir/keys"
    copy_dir_contents "$source_inkscape/palettes" "$target_dir/palettes"
    copy_dir_contents "$source_inkscape/extensions" "$target_dir/extensions"

    local ext_script
    for ext_script in "cdr_multipage_importer.py" "export_corel_interop.py"; do
        if [[ -f "$target_dir/extensions/$ext_script" ]]; then
            chmod +x "$target_dir/extensions/$ext_script"
        fi
    done

    PATCHED_PATHS+=("$target_dir")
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
        log_success "Injected CorelDRAW shortcuts, palettes & extensions."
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
            log_success "Injected CorelDRAW shortcuts, palettes & extensions."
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
        log_success "Created profile & injected Afterburner v2.2 payload."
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
    draw_banner
    deploy_inkscape_patch
    check_runtime_tools

    echo -e "  ${DIM_GRAY}─────────────────────────────────────────────────────────────────────────────────────────────${RST}"
    echo -e "  ${EMERALD_GREEN}🚀 [ COMPLETE ] Afterburner v2.2 injected successfully!${RST}"
    if (( ${#PATCHED_PATHS[@]} > 0 )); then
        echo -e "  ${NEON_CYAN}Patched profile path(s):${RST}"
        local patched_path
        for patched_path in "${PATCHED_PATHS[@]}"; do
            echo -e "    ${BRIGHT_WHITE}- ${patched_path}${RST}"
        done
    fi
    echo -e "  ${FIRE_GOLD}👉 Restart Inkscape to activate your CorelDRAW workspace & extensions.${RST}"
    echo -e "  ${DIM_GRAY}─────────────────────────────────────────────────────────────────────────────────────────────${RST}"
    echo ""
}

main "$@"
