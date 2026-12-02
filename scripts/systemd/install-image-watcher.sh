#!/usr/bin/env bash
# Install (or remove) the user-level watcher that publishes new scripture images.
#
#   ./scripts/systemd/install-image-watcher.sh            # install and start
#   ./scripts/systemd/install-image-watcher.sh --remove   # stop and uninstall
#   journalctl --user -u manofgod-images.service -f      # watch what it does
#
# When anything in Resources/Scripture-Images changes, systemd runs
# scripts/publish-images.sh --wait 30 (signed commit of only those images, then push).
set -euo pipefail

VAULT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
UNIT_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"

if [[ "${1:-}" == "--remove" ]]; then
  systemctl --user disable --now manofgod-images.path 2>/dev/null || true
  rm -f "$UNIT_DIR/manofgod-images.path" "$UNIT_DIR/manofgod-images.service"
  systemctl --user daemon-reload
  echo "Image watcher removed."
  exit 0
fi

mkdir -p "$UNIT_DIR"
cat > "$UNIT_DIR/manofgod-images.service" <<EOF
[Unit]
Description=Publish Man of God scripture images to the site

[Service]
Type=oneshot
WorkingDirectory=$VAULT
Environment=PATH=/usr/local/bin:/usr/bin:/bin
ExecStart=$VAULT/scripts/publish-images.sh --wait 30
EOF

cat > "$UNIT_DIR/manofgod-images.path" <<EOF
[Unit]
Description=Watch Man of God scripture images for changes

[Path]
PathChanged=$VAULT/Resources/Scripture-Images
Unit=manofgod-images.service

[Install]
WantedBy=default.target
EOF

systemctl --user daemon-reload
systemctl --user enable --now manofgod-images.path
echo "Image watcher installed. It publishes changes to $VAULT/Resources/Scripture-Images."
echo "Log: journalctl --user -u manofgod-images.service -f"
