#!/usr/bin/env bash
# mac-keymap: make an Apple keyboard behave like macOS on Linux (X11).
#
# Usage:
#   mac-keymap            Apply the Mac-like keymap (default).
#   mac-keymap apply      Same as above.
#   mac-keymap revert     Restore the keymap captured before the first apply.
#   mac-keymap status     Show the current XKB keymap.
#
# Environment overrides:
#   LAYOUT=za MODEL=applealu_ansi VARIANT= OPTIONS="..." mac-keymap apply
#
# What it does:
#   - Uses the Apple Aluminium (ANSI) keyboard model so F-keys, Clear, etc.
#     match the engraving on an Apple keyboard.
#   - Keeps your current layout (auto-detected) so typing is unchanged.
#   - Swaps Command<->Control so Cmd+C / Cmd+V / Cmd+Z etc. work in apps.
#   - Enables macOS-style numpad (always digits) and Apple Aluminium PC keys.
set -eu

STATE_FILE="${XDG_CACHE_HOME:-$HOME/.cache}/mac-keymap.state"
DEFAULT_LAYOUT="za"
DEFAULT_MODEL="pc105"

if [ -z "${DISPLAY:-}" ]; then
    echo "mac-keymap: no DISPLAY set; this script must run inside an X11 session." >&2
    exit 1
fi

save_state() {
    mkdir -p "$(dirname "$STATE_FILE")"
    {
        echo "LAYOUT=$(setxkbmap -query | awk '/^layout:/{print $2}')"
        echo "MODEL=$(setxkbmap -query | awk '/^model:/{print $2}')"
        echo "VARIANT=$(setxkbmap -query | awk '/^variant:/{print $2}')"
        opts="$(setxkbmap -query | awk '/^options:/{sub(/^options:[[:space:]]*/,""); print}')"
        echo "OPTIONS=$opts"
    } > "$STATE_FILE"
}

load_state() {
    # shellcheck disable=SC1090
    [ -f "$STATE_FILE" ] && . "$STATE_FILE"
}

apply() {
    if [ ! -f "$STATE_FILE" ]; then
        save_state
    fi
    LAYOUT="${LAYOUT:-$(setxkbmap -query | awk '/^layout:/{print $2}')}"
    LAYOUT="${LAYOUT:-$DEFAULT_LAYOUT}"
    MODEL="${MODEL:-applealu_ansi}"
    VARIANT="${VARIANT:-}"
    OPTIONS="ctrl:swap_lwin_lctl,ctrl:swap_rwin_rctl,numpad:mac,apple:alupckeys"

    if [ -n "$VARIANT" ]; then
        setxkbmap -model "$MODEL" -layout "$LAYOUT" -variant "$VARIANT" -option "$OPTIONS"
    else
        setxkbmap -model "$MODEL" -layout "$LAYOUT" -option "$OPTIONS"
    fi
    echo "Applied Mac keymap: model=$MODEL layout=$LAYOUT options=$OPTIONS"
}

revert() {
    load_state || true
    LAYOUT="${LAYOUT:-$DEFAULT_LAYOUT}"
    MODEL="${MODEL:-$DEFAULT_MODEL}"
    VARIANT="${VARIANT:-}"
    OPTIONS="${OPTIONS:-}"

    if [ -n "$VARIANT" ]; then
        if [ -n "$OPTIONS" ]; then
            setxkbmap -model "$MODEL" -layout "$LAYOUT" -variant "$VARIANT" -option "$OPTIONS"
        else
            setxkbmap -model "$MODEL" -layout "$LAYOUT" -variant "$VARIANT" -option ""
        fi
    else
        if [ -n "$OPTIONS" ]; then
            setxkbmap -model "$MODEL" -layout "$LAYOUT" -option "$OPTIONS"
        else
            setxkbmap -model "$MODEL" -layout "$LAYOUT" -option ""
        fi
    fi
    rm -f "$STATE_FILE"
    echo "Reverted keymap: model=$MODEL layout=$LAYOUT options=${OPTIONS:-<none>}"
}

status() {
    setxkbmap -query
}

cmd="${1:-apply}"
case "$cmd" in
    apply)   apply ;;
    revert)  revert ;;
    status)  status ;;
    -h|--help|help)
        sed -n '1,40p' "$0" | grep '^#' | sed 's/^# \?//'
        ;;
    *)
        echo "mac-keymap: unknown command '$cmd' (use apply|revert|status)" >&2
        exit 2
        ;;
esac