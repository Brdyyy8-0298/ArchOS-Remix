#!/usr/bin/env bash
# xfce-fix-touchscreen.sh — XFCE Touchscreen Input Diagnosis & Permanent Fix Utility
# Supports X11 + libinput + xinput + xfconf (pointers channel) + Xorg drop-in + XFCE autostart.
set -euo pipefail

INSPECT_ONLY=0
RUN_TEST=0
DEVICE_OVERRIDE=""
OUTPUT_OVERRIDE=""
SKIP_AUTOSTART=0
SKIP_XORG_CONF=0

usage() {
  cat <<'EOF'
Usage: xfce-fix-touchscreen.sh [OPTIONS]

Options:
  -i, --inspect             Phase 1 diagnostic sweep only (no modifications)
  -d, --device <NAME|ID>    Explicit XInput touchscreen device name or numeric ID
  -o, --output <OUTPUT>     Explicit xrandr display output name (e.g. eDP-1)
  -t, --test-events         Run brief live xinput test (5s) after applying fixes
      --no-xorg-conf        Skip writing 99-touchscreen.conf Xorg InputClass rule
      --no-autostart        Skip writing ~/.config/autostart/fix-touchscreen.desktop
  -h, --help                Show this help message
EOF
}

log_info() { printf '[INFO] %s\n' "$*"; }
log_warn() { printf '[WARN] %s\n' "$*" >&2; }
log_err()  { printf '[ERROR] %s\n' "$*" >&2; }

while [[ $# -gt 0 ]]; do
  case "$1" in
    -i|--inspect) INSPECT_ONLY=1; shift ;;
    -t|--test-events) RUN_TEST=1; shift ;;
    -d|--device)
      [[ $# -ge 2 ]] || { log_err "Missing argument for $1"; exit 2; }
      DEVICE_OVERRIDE="$2"; shift 2 ;;
    -o|--output)
      [[ $# -ge 2 ]] || { log_err "Missing argument for $1"; exit 2; }
      OUTPUT_OVERRIDE="$2"; shift 2 ;;
    --no-xorg-conf) SKIP_XORG_CONF=1; shift ;;
    --no-autostart) SKIP_AUTOSTART=1; shift ;;
    -h|--help) usage; exit 0 ;;
    *) log_err "Unknown option: $1"; usage; exit 2 ;;
  esac
done

detect_touchscreen() {
  if ! command -v xinput >/dev/null 2>&1; then
    return 1
  fi
  if [[ -n "$DEVICE_OVERRIDE" ]]; then
    if [[ "$DEVICE_OVERRIDE" =~ ^[0-9]+$ ]]; then
      local nm
      nm="$(xinput list --name-only "$DEVICE_OVERRIDE" 2>/dev/null || true)"
      [[ -n "$nm" ]] && printf '%s\t%s\n' "$DEVICE_OVERRIDE" "$nm" && return 0
    else
      local did
      did="$(xinput list --id-only "$DEVICE_OVERRIDE" 2>/dev/null || true)"
      [[ -n "$did" ]] && printf '%s\t%s\n' "$did" "$DEVICE_OVERRIDE" && return 0
    fi
    return 1
  fi
  xinput list 2>/dev/null | awk '
    tolower($0) ~ /(touchscreen|touch screen|elan.*touch|atmel|goodix|wacom.*finger|ft5x06|hid-over-i2c.*touch|multitouch)/ && $0 ~ /slave[[:space:]]+pointer/ {
      line = $0
      sub(/^[^A-Za-z0-9]*/, "", line)
      if (match(line, /id=([0-9]+)/, m)) {
        id = m[1]
        sub(/[[:space:]]+id=[0-9]+.*$/, "", line)
        gsub(/^[[:space:]]+|[[:space:]]+$/, "", line)
        print id "\t" line
        exit
      }
    }
  '
}

detect_primary_output() {
  if [[ -n "$OUTPUT_OVERRIDE" ]]; then
    printf '%s\n' "$OUTPUT_OVERRIDE"
    return 0
  fi
  if command -v xrandr >/dev/null 2>&1; then
    local out
    out="$(xrandr --query 2>/dev/null | awk '/ connected primary / {print $1; exit}')"
    if [[ -z "$out" ]]; then
      out="$(xrandr --query 2>/dev/null | awk '/ connected / {print $1; exit}')"
    fi
    [[ -n "$out" ]] && printf '%s\n' "$out" && return 0
  fi
  return 1
}

run_discovery() {
  log_info "=== Phase 1: Discovery & Root Cause Inspection ==="
  local bin
  for bin in xinput libinput evtest xfconf-query xfsettingsd xrandr xev journalctl; do
    if command -v "$bin" >/dev/null 2>&1; then
      printf '  tool %-18s : %s\n' "$bin" "$(command -v "$bin")"
    else
      printf '  tool %-18s : MISSING\n' "$bin"
    fi
  done

  printf '  user groups             : %s\n' "$(id -Gn 2>/dev/null || groups 2>/dev/null || echo unknown)"
  if ! id -Gn 2>/dev/null | grep -Eq '\b(input|seat|root)\b'; then
    log_warn "Current user is not in 'input' or 'seat' group; raw /dev/input/event* inspection may require sudo."
  fi

  if [[ -r /proc/bus/input/devices ]]; then
    log_info "Kernel input devices matching touch:"
    grep -iE 'Name=.*touch|Handlers=.*event' /proc/bus/input/devices | head -n 16 || true
  else
    log_warn "/proc/bus/input/devices is not accessible in this environment."
  fi

  if command -v libinput >/dev/null 2>&1; then
    log_info "libinput touch devices:"
    libinput list-devices 2>/dev/null | grep -iE 'Device:|Kernel:|Capabilities:|Tap-to-click:' | head -n 20 || true
  fi

  if command -v xinput >/dev/null 2>&1 && [[ -n "${DISPLAY:-}" ]]; then
    log_info "XInput device list:"
    xinput list 2>/dev/null || true
    local found
    if found="$(detect_touchscreen)" && [[ -n "$found" ]]; then
      local tid tname
      tid="$(printf '%s' "$found" | cut -f1)"
      tname="$(printf '%s' "$found" | cut -f2-)"
      log_info "Detected touchscreen: id=${tid}, name=\"${tname}\""
      xinput list-props "$tid" 2>/dev/null | grep -iE 'Device Enabled|Send Events|Tapping Enabled|Transformation Matrix' || true
    else
      log_warn "No XInput touchscreen slave pointer detected."
    fi
  else
    log_warn "xinput unavailable or DISPLAY unset; skipping live X11 device query."
  fi

  if command -v xfconf-query >/dev/null 2>&1; then
    log_info "Xfconf pointers channel:"
    xfconf-query -c pointers -l -v 2>/dev/null || echo "  (empty or channel not initialized)"
  fi

  if command -v journalctl >/dev/null 2>&1; then
    log_info "Recent xfsettingsd journal entries:"
    journalctl -b -t xfsettingsd -n 10 --no-pager 2>/dev/null || true
  fi

  local xlog
  for xlog in /var/log/Xorg.0.log "$HOME/.local/share/xorg/Xorg.0.log" "$HOME/.xsession-errors"; do
    if [[ -r "$xlog" ]]; then
      log_info "Relevant input lines from $xlog:"
      grep -iE 'touch|libinput|evdev|xfsettingsd|pointer' "$xlog" | tail -n 10 || true
    fi
  done
}

run_discovery

if [[ "$INSPECT_ONLY" -eq 1 ]]; then
  exit 0
fi

# Resolve touchscreen device (always quote names containing spaces/special chars)
TOUCH_ID=""
TOUCH_NAME=""
if found="$(detect_touchscreen)" && [[ -n "$found" ]]; then
  TOUCH_ID="$(printf '%s' "$found" | cut -f1)"
  TOUCH_NAME="$(printf '%s' "$found" | cut -f2-)"
  log_info "Target touchscreen: ID=${TOUCH_ID}, Name=\"${TOUCH_NAME}\""
else
  log_err "Unable to identify an active X11 touchscreen device. Pass -d <NAME|ID> once X11 is active."
  exit 1
fi

PRIMARY_OUTPUT="$(detect_primary_output || true)"
XFCONF_BASE="/Pointers/${TOUCH_NAME}/Properties"

# Phase 2.1: Update Xfconf pointers channel (persistent in ~/.config/xfce4/xfconf/xfce-perchannel-xml/pointers.xml)
if command -v xfconf-query >/dev/null 2>&1; then
  xfconf-query -c pointers -p "${XFCONF_BASE}/Device_Enabled" -s 1 --create -t int
  xfconf-query -c pointers -p "${XFCONF_BASE}/libinput_Tapping_Enabled" -s 1 --create -t int
  log_info "Updated Xfconf pointers properties for \"${TOUCH_NAME}\"."
else
  log_warn "xfconf-query missing; skipping Xfconf update."
fi

# Live XInput property sync & multi-monitor output mapping
if command -v xinput >/dev/null 2>&1 && [[ -n "${DISPLAY:-}" ]]; then
  xinput set-prop "$TOUCH_ID" "Device Enabled" 1 || true
  xinput set-prop "$TOUCH_ID" "libinput Tapping Enabled" 1 2>/dev/null || true
  if [[ -n "$PRIMARY_OUTPUT" ]]; then
    xinput map-to-output "$TOUCH_ID" "$PRIMARY_OUTPUT" || true
    log_info "Mapped touchscreen ID ${TOUCH_ID} to output ${PRIMARY_OUTPUT}."
  fi
fi

# Phase 2.2: Persistent Xorg drop-in rule
if [[ "$SKIP_XORG_CONF" -eq 0 ]]; then
  XORG_RULE=$(cat <<'XORG_EOF'
Section "InputClass"
    Identifier "Touchscreen Calibration & Click Catch-All"
    MatchIsTouchscreen "on"
    MatchDevicePath "/dev/input/event*"
    Driver "libinput"
    Option "Tapping" "on"
    Option "SendCoreEvents" "true"
EndSection
XORG_EOF
)
  if [[ "${EUID:-$(id -u)}" -eq 0 ]]; then
    mkdir -p /etc/X11/xorg.conf.d
    printf '%s\n' "$XORG_RULE" > /etc/X11/xorg.conf.d/99-touchscreen.conf
    log_info "Wrote /etc/X11/xorg.conf.d/99-touchscreen.conf"
  elif command -v sudo >/dev/null 2>&1 && sudo -n true 2>/dev/null; then
    sudo mkdir -p /etc/X11/xorg.conf.d
    printf '%s\n' "$XORG_RULE" | sudo tee /etc/X11/xorg.conf.d/99-touchscreen.conf >/dev/null
    log_info "Wrote /etc/X11/xorg.conf.d/99-touchscreen.conf via sudo"
  else
    mkdir -p "$HOME/.config/xorg.conf.d"
    printf '%s\n' "$XORG_RULE" > "$HOME/.config/xorg.conf.d/99-touchscreen.conf"
    log_warn "No root permission; wrote user-space reference rule to $HOME/.config/xorg.conf.d/99-touchscreen.conf"
  fi
fi

# Phase 2.2 (Option 3): Defensive XFCE Autostart Hook
if [[ "$SKIP_AUTOSTART" -eq 0 ]]; then
  mkdir -p "$HOME/.config/autostart" "$HOME/.local/bin"
  HELPER="$HOME/.local/bin/xfce-reassert-touchscreen.sh"
  cat > "$HELPER" <<EOF
#!/usr/bin/env bash
set -euo pipefail
DEV_NAME=$(printf '%q' "$TOUCH_NAME")
OUT_NAME=$(printf '%q' "$PRIMARY_OUTPUT")
command -v xinput >/dev/null 2>&1 || exit 0
DEV_ID="\$(xinput list --id-only "\$DEV_NAME" 2>/dev/null || true)"
[[ -n "\$DEV_ID" ]] || exit 0
xinput set-prop "\$DEV_ID" "Device Enabled" 1 || true
xinput set-prop "\$DEV_ID" "libinput Tapping Enabled" 1 2>/dev/null || true
[[ -n "\$OUT_NAME" ]] && xinput map-to-output "\$DEV_ID" "\$OUT_NAME" || true
EOF
  chmod +x "$HELPER"
  cat > "$HOME/.config/autostart/fix-touchscreen.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=Fix XFCE Touchscreen Mapping
Comment=Re-asserts touchscreen enabled state, tapping, and display output mapping on login
Exec=${HELPER}
OnlyShowIn=XFCE;
X-GNOME-Autostart-enabled=true
Terminal=false
EOF
  log_info "Created autostart hook at $HOME/.config/autostart/fix-touchscreen.desktop"
fi

# Phase 2.3: Live xfsettingsd reload
if command -v xfsettingsd >/dev/null 2>&1 && [[ -n "${DISPLAY:-}" ]]; then
  nohup xfsettingsd --replace >/dev/null 2>&1 &
  disown || true
  sleep 1
  log_info "Reloaded xfsettingsd via --replace."
fi

# Phase 4: Verification
log_info "=== Phase 4: Verification ==="
if command -v xfconf-query >/dev/null 2>&1; then
  EN="$(xfconf-query -c pointers -p "${XFCONF_BASE}/Device_Enabled" 2>/dev/null || echo '')"
  TP="$(xfconf-query -c pointers -p "${XFCONF_BASE}/libinput_Tapping_Enabled" 2>/dev/null || echo '')"
  printf '  xfconf Device_Enabled           = %s\n' "$EN"
  printf '  xfconf libinput_Tapping_Enabled = %s\n' "$TP"
  [[ "$EN" == "1" ]] || { log_err "Device_Enabled was reset after xfsettingsd reload!"; exit 1; }
fi

if [[ "$RUN_TEST" -eq 1 ]] && command -v xinput >/dev/null 2>&1 && [[ -n "${DISPLAY:-}" ]]; then
  log_info "Tap the touchscreen now (listening for 5 seconds)..."
  timeout 5 xinput test "$TOUCH_ID" || true
fi
