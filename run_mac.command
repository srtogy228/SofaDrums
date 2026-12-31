#!/bin/zsh
set -e
cd "$(dirname "$0")"

if [ ! -d ".venv" ]; then
  echo "Создаю окружение .venv..."
  python3 -m venv .venv
  .venv/bin/pip install --upgrade pip
  .venv/bin/pip install -r requirements.txt
fi

if [ ! -f "assets/samples/manifest.json" ]; then
  .venv/bin/python -m sofa_drums generate-samples
fi

echo "Запускаю SofaDrums (Tab/M — режим HUD, E — экспорт JSON+MIDI, Q — выход)..."
.venv/bin/python -m sofa_drums run "$@"
