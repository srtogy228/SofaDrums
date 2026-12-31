#!/bin/zsh
set -e
cd "$(dirname "$0")"

if [ -d "/Applications/GarageBand.app" ]; then
  open -a "GarageBand"
fi

echo "SofaDrums (MIDI-only → GarageBand)"
echo "В GarageBand выберите дорожку: Software Instrument → Drum Kit (например, Heavy / SoCal)."
echo "Горячие клавиши: [Tab/M] режим HUD | [E] экспорт JSON+MIDI | [Q/Esc] выход"
.venv/bin/python -m sofa_drums run --midi-only "$@"
