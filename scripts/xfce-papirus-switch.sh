#!/usr/bin/env bash
# xfce-papirus-switch.sh — Comprehensive XFCE Icon Theme Switcher & Papirus Integration Engine
# Supports Papirus, Papirus-Dark, and Papirus-Light across Arch, Debian/Ubuntu, and Fedora.
set -euo pipefail

TARGET_THEME="Papirus"
FOLDER_COLOR=""
INSPECT_ONLY=0
OPTIMIZE_XFCE=1
APPLY_FLATPAK=0
FORCE_USER_INSTALL=0
SKIP_INSTALL=0

usage() {
  cat <<'EOF'
Usage: xfce-papirus-switch.sh [OPTIONS]

Options:
  -t, --theme <NAME>      Target icon theme (Papirus, Papirus-Dark, Papirus-Light, or custom) [default: Papirus]
  -c, --color <COLOR>     Apply Papirus folder color via papirus-folders (e.g. teal, blue, nordic, carmine, yaru, orange)
  -i, --inspect           Phase 1 discovery only — inspect host tooling, themes, xfconf, and GTK files without changes
  -u, --user-install      Install Papirus into ~/.local/share/icons without package manager / sudo
      --no-optimize       Skip XFCE panel systray (24px, no frame) and Thunar side-pane adjustments
      --flatpak           Apply Flatpak read-only override for ~/.local/share/icons
      --skip-install      Fail instead of attempting package/script installation when theme is missing
  -h, --help              Show this help message
EOF
}

log_info() { printf '[INFO] %s\n' "$*"; }
log_warn() { printf '[WARN] %s\n' "$*" >&2; }
log_err()  { printf '[ERROR] %s\n' "$*" >&2; }

while [[ $# -gt 0 ]]; do
  case "$1" in
    -t|--theme)
      [[ $# -ge 2 ]] || { log_err "Missing argument for $1"; exit 2; }
      TARGET_THEME="$2"
      shift 2
      ;;
    -c|--color)
      [[ $# -ge 2 ]] || { log_err "Missing argument for $1"; exit 2; }
      FOLDER_COLOR="$2"
      shift 2
      ;;
    -i|--inspect)
      INSPECT_ONLY=1
      shift
      ;;
    -u|--user-install)
      FORCE_USER_INSTALL=1
      shift
      ;;
    --no-optimize)
      OPTIMIZE_XFCE=0
      shift
      ;;
    --flatpak)
      APPLY_FLATPAK=1
      shift
      ;;
    --skip-install)
      SKIP_INSTALL=1
      shift
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      log_err "Unknown option: $1"
      usage
      exit 2
      ;;
  esac
done

ICON_DIRS=(
  "/usr/share/icons"
  "$HOME/.local/share/icons"
  "$HOME/.icons"
)

find_theme_dir() {
  local name="$1"
  local dir
  for dir in "${ICON_DIRS[@]}"; do
    if [[ -f "$dir/$name/index.theme" ]]; then
      printf '%s\n' "$dir/$name"
      return 0
    fi
  done
  return 1
}

discover_environment() {
  log_info "=== Phase 1: Discovery & System Inspection ==="
  local bin
  for bin in xfconf-query xfsettingsd xfce4-panel thunar gtk-update-icon-cache papirus-folders flatpak; do
    if command -v "$bin" >/dev/null 2>&1; then
      printf '  tool %-24s : %s\n' "$bin" "$(command -v "$bin")"
    else
      printf '  tool %-24s : MISSING\n' "$bin"
    fi
  done

  local variant path
  for variant in Papirus Papirus-Dark Papirus-Light; do
    if path="$(find_theme_dir "$variant")"; then
      printf '  theme %-23s : %s\n' "$variant" "$path"
    else
      printf '  theme %-23s : not installed\n' "$variant"
    fi
  done

  if command -v xfconf-query >/dev/null 2>&1; then
    local current
    current="$(xfconf-query -c xsettings -p /Net/IconThemeName 2>/dev/null || echo '<unset>')"
    printf '  xfconf /Net/IconThemeName     : %s\n' "$current"
  else
    printf '  xfconf /Net/IconThemeName     : unavailable (xfconf-query missing)\n'
  fi

  local cfg
  for cfg in "$HOME/.config/gtk-3.0/settings.ini" "$HOME/.gtkrc-2.0" "$HOME/.config/gtk-4.0/settings.ini"; do
    if [[ -f "$cfg" ]]; then
      printf '  gtk config %-18s : present\n' "$cfg"
    else
      printf '  gtk config %-18s : absent\n' "$cfg"
    fi
  done
}

install_papirus_userspace() {
  mkdir -p "$HOME/.local/share/icons"
  if command -v wget >/dev/null 2>&1; then
    log_info "Installing Papirus icon theme to $HOME/.local/share/icons via official script..."
    wget -qO- https://git.io/papirus-icon-theme-install | env DESTDIR="$HOME/.local/share/icons" sh
  elif command -v curl >/dev/null 2>&1; then
    log_info "Installing Papirus icon theme to $HOME/.local/share/icons via curl..."
    curl -fsSL https://git.io/papirus-icon-theme-install | env DESTDIR="$HOME/.local/share/icons" sh
  else
    log_err "Neither wget nor curl is available for user-space Papirus installation."
    return 1
  fi
}

install_papirus_theme() {
  if [[ "$FORCE_USER_INSTALL" -eq 1 ]]; then
    install_papirus_userspace
    return $?
  fi

  local can_sudo=0
  if [[ "${EUID:-$(id -u)}" -eq 0 ]]; then
    can_sudo=1
  elif command -v sudo >/dev/null 2>&1 && sudo -n true 2>/dev/null; then
    can_sudo=1
  fi

  if [[ "$can_sudo" -eq 1 ]]; then
    local elev=()
    [[ "${EUID:-$(id -u)}" -ne 0 ]] && elev=(sudo)
    if command -v pacman >/dev/null 2>&1; then
      log_info "Installing papirus-icon-theme via pacman..."
      "${elev[@]}" pacman -S --noconfirm papirus-icon-theme
      return $?
    elif command -v apt-get >/dev/null 2>&1; then
      log_info "Installing papirus-icon-theme via apt-get..."
      "${elev[@]}" apt-get update -qq
      if ! "${elev[@]}" apt-get install -y papirus-icon-theme; then
        if command -v add-apt-repository >/dev/null 2>&1; then
          "${elev[@]}" add-apt-repository -y ppa:papirus/papirus
          "${elev[@]}" apt-get update -qq
          "${elev[@]}" apt-get install -y papirus-icon-theme
          return $?
        fi
        return 1
      fi
      return 0
    elif command -v dnf >/dev/null 2>&1; then
      log_info "Installing papirus-icon-theme via dnf..."
      "${elev[@]}" dnf install -y papirus-icon-theme
      return $?
    fi
  fi

  log_warn "Non-interactive root package installation unavailable; falling back to user-space installer."
  install_papirus_userspace
}

upsert_ini_key() {
  local file="$1"
  local key="$2"
  local value="$3"
  mkdir -p "$(dirname "$file")"
  touch "$file"

  awk -v k="$key" -v v="$value" '
    BEGIN { in_sec=0; found_sec=0; replaced=0 }
    /^\[.*\]$/ {
      if (in_sec && !replaced) {
        print k " = " v
        replaced=1
      }
      in_sec = ($0 == "[Settings]")
      if (in_sec) found_sec=1
      print
      next
    }
    in_sec && $0 ~ "^[[:space:]]*" k "[[:space:]]*=" {
      print k " = " v
      replaced=1
      next
    }
    { print }
    END {
      if (!found_sec) {
        print "[Settings]"
        print k " = " v
      } else if (in_sec && !replaced) {
        print k " = " v
      }
    }
  ' "$file" > "${file}.tmp.$$"
  mv "${file}.tmp.$$" "$file"
}

upsert_gtkrc2() {
  local file="$1"
  local theme="$2"
  touch "$file"
  if grep -Eq '^[[:space:]]*gtk-icon-theme-name[[:space:]]*=' "$file"; then
    sed -E "s|^[[:space:]]*gtk-icon-theme-name[[:space:]]*=.*|gtk-icon-theme-name=\"${theme}\"|" "$file" > "${file}.tmp.$$"
    mv "${file}.tmp.$$" "$file"
  else
    printf 'gtk-icon-theme-name="%s"\n' "$theme" >> "$file"
  fi
}

rebuild_cache_dir() {
  local dir="$1"
  [[ -f "$dir/index.theme" ]] || return 0
  if ! command -v gtk-update-icon-cache >/dev/null 2>&1; then
    log_warn "gtk-update-icon-cache not found; skipping cache rebuild for $dir"
    return 0
  fi
  if [[ -w "$dir" ]]; then
    rm -f "$dir/icon-theme.cache"
    gtk-update-icon-cache -f -t "$dir"
  elif command -v sudo >/dev/null 2>&1 && sudo -n true 2>/dev/null; then
    sudo rm -f "$dir/icon-theme.cache"
    sudo gtk-update-icon-cache -f -t "$dir"
  else
    log_warn "No write permission to rebuild cache in $dir"
  fi
}

discover_environment

if [[ "$INSPECT_ONLY" -eq 1 ]]; then
  exit 0
fi

# Phase 2.1: Theme Installation & Base Papirus Dependency Guardrail
if [[ "$TARGET_THEME" == "Papirus-Dark" || "$TARGET_THEME" == "Papirus-Light" ]]; then
  if ! find_theme_dir "Papirus" >/dev/null 2>&1; then
    if [[ "$SKIP_INSTALL" -eq 1 ]]; then
      log_err "Base 'Papirus' theme is required by '$TARGET_THEME' and --skip-install was set."
      exit 1
    fi
    log_info "Base 'Papirus' dependency missing for $TARGET_THEME; installing..."
    install_papirus_theme
  fi
fi

if ! THEME_PATH="$(find_theme_dir "$TARGET_THEME")"; then
  if [[ "$SKIP_INSTALL" -eq 1 ]]; then
    log_err "Icon theme '$TARGET_THEME' not found in standard icon paths."
    exit 1
  fi
  if [[ "$TARGET_THEME" == Papirus* ]]; then
    install_papirus_theme
    THEME_PATH="$(find_theme_dir "$TARGET_THEME")" || {
      log_err "Failed to locate '$TARGET_THEME' after installation."
      exit 1
    }
  else
    log_err "Custom theme '$TARGET_THEME' is not installed in /usr/share/icons, ~/.local/share/icons, or ~/.icons."
    exit 1
  fi
fi
log_info "Resolved theme path: $THEME_PATH"

# Phase 2.2: Xfconf & GTK Configuration Sync
if command -v xfconf-query >/dev/null 2>&1; then
  xfconf-query -c xsettings -p /Net/IconThemeName -s "$TARGET_THEME" --create -t string
  log_info "Updated xfconf xsettings /Net/IconThemeName -> $TARGET_THEME"
else
  log_warn "xfconf-query is missing; skipped Xfconf update."
fi

upsert_ini_key "$HOME/.config/gtk-3.0/settings.ini" "gtk-icon-theme-name" "$TARGET_THEME"
upsert_ini_key "$HOME/.config/gtk-4.0/settings.ini" "gtk-icon-theme-name" "$TARGET_THEME"
upsert_gtkrc2 "$HOME/.gtkrc-2.0" "$TARGET_THEME"
log_info "Synchronized GTK 2, GTK 3, and GTK 4 settings files."

# Phase 2.3: Folder Color Customization (papirus-folders)
if [[ -n "$FOLDER_COLOR" ]]; then
  if ! command -v papirus-folders >/dev/null 2>&1 && [[ ! -x "$HOME/.local/bin/papirus-folders" ]]; then
    log_info "Installing papirus-folders to $HOME/.local..."
    mkdir -p "$HOME/.local/bin"
    wget -qO- https://git.io/papirus-folders-install | env PREFIX="$HOME/.local" sh
  fi
  PF_BIN="$(command -v papirus-folders 2>/dev/null || printf '%s/.local/bin/papirus-folders' "$HOME")"
  "$PF_BIN" -C "$FOLDER_COLOR" --theme "$TARGET_THEME"
  log_info "Applied folder color '$FOLDER_COLOR' to $TARGET_THEME."
fi

# Phase 2.4: XFCE Panel & Thunar Visual Optimizations
if [[ "$OPTIMIZE_XFCE" -eq 1 ]] && command -v xfconf-query >/dev/null 2>&1; then
  for p in $(xfconf-query -c xfce4-panel -p /plugins -l -v 2>/dev/null | awk '$2=="systray" {print $1}'); do
    xfconf-query -c xfce4-panel -p "${p}/size-max" -s 24 --create -t int || true
    xfconf-query -c xfce4-panel -p "${p}/show-frame" -s false --create -t bool || true
  done
  xfconf-query -c thunar -p /shortcuts-icon-size -s "THUNAR_ICON_SIZE_16" --create -t string || true
  log_info "Applied recommended XFCE notification area (24px, no frame) and Thunar side-pane (16px) settings."
fi

# Phase 3.2: Flatpak App Isolation (optional)
if [[ "$APPLY_FLATPAK" -eq 1 ]] || { [[ "$THEME_PATH" == "$HOME/.local/share/icons/"* ]] && command -v flatpak >/dev/null 2>&1; }; then
  if command -v flatpak >/dev/null 2>&1; then
    flatpak override --user --filesystem="$HOME/.local/share/icons:ro" || true
    log_info "Applied Flatpak user override for ~/.local/share/icons:ro"
  fi
fi

# Phase 2.5: Icon Cache Regeneration & Live Process Refresh
rebuild_cache_dir "$THEME_PATH"
[[ "$TARGET_THEME" != "Papirus" ]] && find_theme_dir "Papirus" >/dev/null 2>&1 && rebuild_cache_dir "$(find_theme_dir Papirus)"
[[ -d "/usr/share/icons/hicolor" ]] && rebuild_cache_dir "/usr/share/icons/hicolor"

if command -v xfsettingsd >/dev/null 2>&1 && [[ -n "${DISPLAY:-}" ]]; then
  nohup xfsettingsd --replace >/dev/null 2>&1 &
  disown || true
fi
if command -v xfce4-panel >/dev/null 2>&1 && [[ -n "${DISPLAY:-}" ]]; then
  xfce4-panel --restart >/dev/null 2>&1 || true
fi
if command -v thunar >/dev/null 2>&1 && [[ -n "${DISPLAY:-}" ]]; then
  thunar --quit >/dev/null 2>&1 || true
fi

log_warn "Note: Some third-party apps use hardcoded tray/app icons. Consider 'hardcode-tray' or 'hardcode-fixer' if any icons fail to update."

# Phase 4: Verification
log_info "=== Phase 4: Verification ==="
if command -v xfconf-query >/dev/null 2>&1; then
  ACTIVE="$(xfconf-query -c xsettings -p /Net/IconThemeName 2>/dev/null || echo '')"
  if [[ "$ACTIVE" == "$TARGET_THEME" ]]; then
    log_info "Verified xfconf /Net/IconThemeName = $ACTIVE"
  else
    log_err "Verification mismatch: expected '$TARGET_THEME', got '$ACTIVE'"
    exit 1
  fi
fi

if [[ -s "$THEME_PATH/icon-theme.cache" ]]; then
  log_info "Verified non-zero icon-theme.cache ($(wc -c < "$THEME_PATH/icon-theme.cache") bytes)"
else
  log_warn "icon-theme.cache missing or empty in $THEME_PATH"
fi

if command -v pgrep >/dev/null 2>&1 && [[ -n "${DISPLAY:-}" ]]; then
  pgrep -x xfsettingsd >/dev/null 2>&1 && log_info "xfsettingsd running" || log_warn "xfsettingsd not running"
  pgrep -x xfce4-panel >/dev/null 2>&1 && log_info "xfce4-panel running" || log_warn "xfce4-panel not running"
fi
