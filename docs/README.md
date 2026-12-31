# SofaDrums — документация проекта

Подробное руководство пользователя (архитектура, калибровка, оптимизация задержки и дисклеймер по демо-сэмплам) находится в корневом [README.md](../README.md).

## Быстрый старт (разработка)

```bash
cd applications/SofaDrums
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# 1. Сгенерировать синтетические WAV-заглушки
python3 -m sofa_drums generate-samples

# 2. Запустить mock/replay без камеры и аудиожелеза
python3 -m sofa_drums replay --demo

# 3. Запустить автотесты
python3 -m unittest discover -s tests -v
```

## Навигация
- [Архитектурные решения (ADR)](./ADR.md)
- [Задачи и бэклог (TASKS)](./TASKS.md)
- [Критерии готовности (DoD)](./DoD.md)
