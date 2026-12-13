#!/bin/sh
# Install the little icon: run this once on the 230 (or any Linux box)
# from inside this folder:
#   sh install-linux.sh
# It puts a launcher in ~/.local/bin, the icon in your icon theme, and a
# "My Machine" entry in your applications menu. Your data stays in
# this folder's vault/ — uninstalling is deleting those three files.
set -e
cd "$(dirname "$0")" || exit 1
ROOT=$(pwd)
mkdir -p ~/.local/bin ~/.local/share/applications \
         ~/.local/share/icons/hicolor/scalable/apps
cp assets/my-machine.svg ~/.local/share/icons/hicolor/scalable/apps/my-machine.svg
# The O-FACE sizes: each size lands in its hicolor shelf so every panel,
# menu, and desktop grid finds the right little face automatically.
for size in 16 32 48 64 128 256; do
  mkdir -p ~/.local/share/icons/hicolor/${size}x${size}/apps
  cp assets/icon-sizes/my-machine-${size}.png \
     ~/.local/share/icons/hicolor/${size}x${size}/apps/my-machine.png
done
cat > ~/.local/bin/my-machine <<EOF
#!/bin/sh
cd "$ROOT" || exit 1
exec python3 -m personal_machine serve --port 8765 --open
EOF
chmod +x ~/.local/bin/my-machine
cat > ~/.local/share/applications/my-machine.desktop <<EOF
[Desktop Entry]
Type=Application
Name=My Machine
Comment=Your photos and writing, read by your own machine
Exec=$HOME/.local/bin/my-machine
Icon=my-machine
Terminal=false
Categories=Utility;Office;
StartupNotify=true
EOF
command -v update-desktop-database >/dev/null 2>&1 && \
  update-desktop-database ~/.local/share/applications 2>/dev/null || true
echo "Installed: look for 'My Machine' in your applications menu."
echo "Your vault lives in: $ROOT/vault"
