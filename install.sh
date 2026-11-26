#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

mkdir -p "$HOME/.local/bin" "$HOME/.local/share/husky-led" "$HOME/.local/share/applications"

cp "$SCRIPT_DIR/husky-led-control.py" "$HOME/.local/bin/husky-led-control.py"
chmod +x "$HOME/.local/bin/husky-led-control.py"
cp "$SCRIPT_DIR/icon.png" "$HOME/.local/share/husky-led/icon.png"

sed "s|/home/fox|$HOME|g" "$SCRIPT_DIR/husky-led-control.desktop" > "$HOME/.local/share/applications/husky-led-control.desktop"
chmod +x "$HOME/.local/share/applications/husky-led-control.desktop"
update-desktop-database "$HOME/.local/share/applications/" 2>/dev/null || true

if [ ! -f /etc/udev/rules.d/70-husky-keyboard.rules ]; then
  echo "Instalando regra udev (requer sudo)..."
  sudo cp "$SCRIPT_DIR/70-husky-keyboard.rules" /etc/udev/rules.d/70-husky-keyboard.rules
  sudo udevadm control --reload-rules
  sudo udevadm trigger
fi

echo "Husky LED Control instalado com sucesso!"
