# SofaDrums — контекст для агента

- **Назначение**: приложение реального времени (Python/CV/Audio), превращающее диван, подушки и напольные зоны в виртуальную барабанную установку на 9 ударных зон с HUD-телеметрией, MIDI-выходом и записью сессий.
- **Стек**: Python 3.9+, OpenCV, NumPy, SoundDevice, Mido/python-rtmidi (ядро, генератор сэмплов, MIDI-экспорт и `mock/replay` работают на стандартной библиотеке без железа).
- **Ключевые файлы**:
  - `sofa_drums/__main__.py` — CLI (`run`, `calibrate`, `generate-samples`, `replay`).
  - `sofa_drums/vision/` — геометрия 9 зон, трекинг палочек и ног, калибровка.
  - `sofa_drums/audio/` — генератор WAV-заглушек, низколатентный движок, детектор транзиентов, MIDI-выход.
  - `sofa_drums/fusion/detector.py` — мультимодальный детектор ударов, velocity (1–127), антидребезг.
  - `sofa_drums/ui/hud.py` — оверлей HUD (`01 PERFORMANCE` / `02 HIT MAP`).
  - `sofa_drums/recording/session.py` — запись и экспорт сессий в JSON и `.mid`.
- **Документация**: `docs/README.md`, `docs/ADR.md`, `docs/TASKS.md`, `docs/DoD.md`, корневой `README.md`.
- **Проверка сборки**: `python3 -m unittest discover -s tests -v` и `python3 -m sofa_drums replay --demo`.
