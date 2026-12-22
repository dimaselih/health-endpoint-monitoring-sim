#!/bin/zsh
# Запуск веб-приложения модели на macOS: при первом запуске создаёт виртуальное окружение.
cd "$(dirname "$0")"
if [ ! -d .venv ]; then
  python3 -m venv .venv
  .venv/bin/pip install -q -r requirements.txt
fi
.venv/bin/streamlit run app.py
