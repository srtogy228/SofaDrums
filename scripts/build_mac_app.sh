#!/bin/zsh
set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
APP_DIR="$PROJECT_DIR/SofaDrums.app"
ICON_SRC="$PROJECT_DIR/assets/icon.png"
PYTHON_BIN="$PROJECT_DIR/.venv/bin/python"

if [ ! -f "$ICON_SRC" ]; then
  echo "Ошибка: не найдена иконка $ICON_SRC" >&2
  exit 1
fi

echo "1/4 Подготовка структуры SofaDrums.app..."
rm -rf "$APP_DIR"
mkdir -p "$APP_DIR/Contents/MacOS" "$APP_DIR/Contents/Resources"

echo "2/4 Сборка macOS AppIcon.icns из PNG..."
"$PYTHON_BIN" - "$ICON_SRC" "$APP_DIR/Contents/Resources/AppIcon.icns" <<'PY'
import struct
import sys
import cv2

src_path, dst_path = sys.argv[1], sys.argv[2]
img = cv2.imread(src_path, cv2.IMREAD_UNCHANGED)
if img is None:
    raise SystemExit(f"Не удалось открыть {src_path}")

# Стандартные PNG-чанки Apple ICNS (macOS 10.7+ / Big Sur / Sequoia)
chunks_spec = [
    (b"icp4", 16),
    (b"icp5", 32),
    (b"icp6", 64),
    (b"ic07", 128),
    (b"ic08", 256),
    (b"ic09", 512),
    (b"ic10", 1024),
    (b"ic11", 32),
    (b"ic12", 64),
    (b"ic13", 256),
    (b"ic14", 512),
]

body = bytearray()
for tag, size in chunks_spec:
    resized = cv2.resize(img, (size, size), interpolation=cv2.INTER_AREA)
    ok, encoded = cv2.imencode(".png", resized)
    if not ok:
        raise SystemExit(f"Ошибка кодирования PNG {size}x{size}")
    png_bytes = encoded.tobytes()
    body.extend(struct.pack(">4sI", tag, 8 + len(png_bytes)))
    body.extend(png_bytes)

with open(dst_path, "wb") as f:
    f.write(struct.pack(">4sI", b"icns", 8 + len(body)))
    f.write(body)
PY

echo "3/4 Создание Info.plist и исполняемого лаунчера..."
cat > "$APP_DIR/Contents/Info.plist" <<'EOF'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>CFBundleDevelopmentRegion</key>
  <string>ru</string>
  <key>CFBundleExecutable</key>
  <string>SofaDrums</string>
  <key>CFBundleIconFile</key>
  <string>AppIcon</string>
  <key>CFBundleIdentifier</key>
  <string>com.srtogy228.sofadrums</string>
  <key>CFBundleInfoDictionaryVersion</key>
  <string>6.0</string>
  <key>CFBundleName</key>
  <string>SofaDrums</string>
  <key>CFBundlePackageType</key>
  <string>APPL</string>
  <key>CFBundleShortVersionString</key>
  <string>0.1.0</string>
  <key>CFBundleVersion</key>
  <string>1</string>
  <key>LSMinimumSystemVersion</key>
  <string>13.0</string>
  <key>NSHighResolutionCapable</key>
  <true/>
  <key>NSCameraUsageDescription</key>
  <string>SofaDrums использует камеру для отслеживания палочек, стоп и 9 ударных зон.</string>
  <key>NSMicrophoneUsageDescription</key>
  <string>SofaDrums использует микрофон для точного определения момента удара.</string>
</dict>
</plist>
EOF

cat > "$APP_DIR/Contents/MacOS/SofaDrums" <<EOF
#!/bin/zsh
set -euo pipefail
LOG_FILE="/tmp/sofa_drums_app.log"
PROJECT_DIR="$PROJECT_DIR"
cd "\$PROJECT_DIR"

{
  echo "=== SofaDrums launch \$(date) ==="
  if [ ! -f "assets/samples/manifest.json" ]; then
    .venv/bin/python -m sofa_drums generate-samples
  fi
  exec .venv/bin/python -m sofa_drums run "\$@"
} >>"\$LOG_FILE" 2>&1
EOF
chmod +x "$APP_DIR/Contents/MacOS/SofaDrums"

echo "4/4 Ad-hoc подпись SofaDrums.app..."
codesign --force --deep --sign - "$APP_DIR" >/dev/null 2>&1 || true

echo "Готово: $APP_DIR"
