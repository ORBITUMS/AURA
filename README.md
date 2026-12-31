<div align="center">

# AURA 5.9.1

**Cross-Platform Modular Desktop AI Overlay, JARVIS Automation Suite, Vision & Local/VOXRA Voice Pipeline**

![Version](https://img.shields.io/badge/version-5.9.1-111111?style=flat-square)
![Platform](https://img.shields.io/badge/platform-Linux%20%7C%20Windows-111111?style=flat-square)
![Python](https://img.shields.io/badge/python-3.12+-111111?style=flat-square)
![UI](https://img.shields.io/badge/UI-PyQt6-111111?style=flat-square)
![Memory](https://img.shields.io/badge/memory-SQLite%20FTS5%20%2B%20BM25%20%2B%20Semantic-111111?style=flat-square)
![TTS](https://img.shields.io/badge/audio-Silero%20%2B%20RVC%20v2%20%2F%20VOXRA%20%2F%20API-111111?style=flat-square)

</div>

---

## Обзор

**AURA 5.9.1** (*Automated User Runtime Assistant*) — кроссплатформенный (Linux и Windows) модульный десктопный ИИ-агент, аниме-оверлей поверх всех окон и полноценный JARVIS-комбайн для работы, кода и повседневной автоматизации.

Работает на выбор через **DeepSeek Web** (бесплатно через Chromium), **локальную LLM** (Ollama / LM Studio) или **OpenAI-совместимый API** (с поддержкой **отдельной Vision-модели** для скриншотов и фото, сохранением истории диалога в `api_history.json` по ячейкам памяти и полноценным «Вторым мозгом» в API-режиме).

---

## Ключевые возможности AURA 5.9.1

- **Три ядра ИИ, раздельная Vision-модель и три режима озвучки**
  - *Ядра LLM:* DeepSeek Web (Patchright/Chromium), Локальная LLM (Ollama / LM Studio) и внешний OpenAI-совместимый API. При перезапуске в API-режиме сохраняется история последних реплик (`api_history.json`), и Аура сама естественно продолжает прошлый диалог.
  - *Разделение Text + Vision:* обычную переписку может вести дешёвая/локальная текстовая модель, а скриншоты и картинки автоматически уходят в отдельную Vision-модель (без сохранения base64 в историю). Если используется модель без Vision, кнопки скриншота («глазик» и «фотоаппарат») можно отключить одним тумблером.
  - *Озвучка:* локальный офлайн-конвейер `Silero TTS v4 + RVC v2`, **VOXRA Studio** (автозапуск `--headless-api` в фоне, автоподхват ключа и активного голоса, остановка при выходе) или внешний OpenAI-совместимый TTS API с фоновой предзагрузкой по предложениям и звуковыми реакциями (`assets/reactions/`).
- **JARVIS 5.9.1: Система, ОС, Workspaces, Обои и Dev Co-Pilot**
  - *Безопасный Shell-агент (`shell_agent.py`):* выполнение команд bash/PowerShell с подтверждением «да/нет» для опасных операций.
  - *Управление ПК (`pc_control.py`):* яркость, переключение аудиовыхода (наушники/колонки), Wi-Fi/Bluetooth, блокировка/сон/таймер выключения, **смена обоев рабочего стола** по теме, ссылке или локальному файлу (Ubuntu GNOME светлая/тёмная, KDE, feh, Windows), **Workspaces** («режим кода», «режим игры», «режим фокуса») и **умная сортировка Загрузок** с поиском и удалением дублей по SHA-256.
  - *Dev Co-Pilot (`dev_copilot.py`) и Документы (`doc_reader.py`):* Watch-режим на логи, `git diff`, коммит/пуш, мониторинг GitHub, поиск по проектам, ревью кода из буфера, список занятых портов, SSH-туннели (`Pinggy` / `localhost.run`) с автокопированием URL, чтение **PDF, DOCX, XLSX, CSV** через Drag & Drop.
  - *Проактивный мозг (`proactive_brain.py`), Семантика (`semantic_memory.py`) и Agent Loop (`agent_planner.py`):* утренние/вечерние брифинги, хронология дня (с выгрузкой в Obsidian), Cron-привычки, семантический поиск по памяти + Obsidian, многошаговое планирование и песочница динамических `[SYS_CMD]`-инструментов с AST-проверкой.
  - *Монитор аномалий (`anomaly_monitor.py`), Умный буфер (`clipboard_sense.py`) и JARVIS HUD (`jarvis_hud.py`):* контроль перегрева CPU/RAM/батареи, реакция на скопированные ошибки/ссылки/английский текст, компактный полупрозрачный HUD-виджет над персонажем.
- **Высокоточное управление мышью и экранный OCR (`screen_control.py`, `screen_ocr_tools.py`)**
  - Клик по тексту кнопки через Tesseract OCR (`[SYS_CMD: click_text | Скачать]`).
  - Сетка 16×10 (`A1..P10`) с 9 подзонами (`E4.1..E4.9`), шкалой `0..1000`, микро-зумом (`[SYS_CMD: screen_zoom | ячейка]` → `Z:A1..Z:H6`) и красным маркером последнего клика.
  - Интерактивный скрин области экрана, OCR в буфер обмена, мгновенный перевод выделенной области и буфера, суммаризация YouTube-видео и статей (`web_summarizer.py`).
- **Telegram Web (личка + группы) и Telegram-бот с русскими командами `//`**
  - Поддержка личных чатов, групп и групп-форумов, серийная отправка до 25 сообщений с антибан-печатью, отправка без тега (`RAW`), **отправка сразу нескольких файлов за один ответ** (`[TG_FILE]` × N), голосовые MP3, анализ всей переписки, индивидуальные стили по контактам и наблюдатель входящих с тумблером **автоответа без спроса**.
  - Удалённый **Telegram-бот (`tg_remote_bot.py`)** для управления ПК и общения из любого чата/группы: `//хелп` (все команды без ИИ), `//статус`, `//скрин`, `//пауза`, `//файл`, `//выкл`, `//спроси`.
- **Быстрые системные команды без LLM и Директива `//и1`**
  - `//хелп` — мгновенный вывод полного списка всех команд AURA и бота без обращения к LLM.
  - `//и1` — системная директива высшего приоритета (*Инструкция 1*), передающая модели полный актуальный реестр возможностей, активных модулей и тегов AURA 5.9.1.
- **Интерфейс, Мастер запуска и Настройки**
  - 4 скина (`vn_pixel`, `neko_pixel`, `cyber_mono`, `classic`), лепестки сакуры на все мониторы, встроенный компактный плеер SoundCloud (подключение по ссылке профиля или через Chromium), Drag & Drop файлов, 6 тематических категорий модулей и **плавный поиск по `#хештегам`** в Настройках, мини-игры **Пинг-Понг 90-х** и **21 (Блэкджек)**.

---

## Быстрый старт

### Linux (Ubuntu 24.04 / Debian)

```bash
git clone https://github.com/ORBITUMS/AURA.git
cd AURA

sudo apt update && sudo apt install -y \
  ffmpeg mpv gnome-screenshot playerctl wmctrl tesseract-ocr tesseract-ocr-rus \
  portaudio19-dev python3-dev x11-xserver-utils ydotool

python3 -m venv .venv
source .venv/bin/activate
pip install --upgrade "pip>=24" "setuptools<=80.6.0"
pip install -r requirements.txt
pip install PyAudio pynput
pip install --force-reinstall --no-deps torch torchvision torchaudio --index-url https://download.pytorch.org/whl/cpu
patchright install chromium

xhost +local: || true
python main.py
```

### Windows 10 / 11 (PowerShell)

```powershell
git clone https://github.com/ORBITUMS/AURA.git
cd AURA
winget install Gyan.FFmpeg

py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install --upgrade "pip>=24" "setuptools<=80.6.0"
pip install pyworld-prebuilt
pip install -r requirements.txt
pip install PyAudio
pip install --force-reinstall --no-deps torch torchvision torchaudio --index-url https://download.pytorch.org/whl/cpu
patchright install chromium

pythonw main.py
```

---

## Утилита локальной синхронизации (`aura_sync_gui.py` / `pop`)

Для быстрого деплоя обновлённых файлов из Загрузок в проект используется лёгкая GUI-утилита `aura_sync_gui.py` (алиас `pop`) с манифестом `sync_map.json`: автоматически находит свежие версии файлов (даже с суффиксами `_1`, `_2`, `(1)`), проверяет `.py` через `py_compile`, раскладывает по `core/`, `modules/`, `ui/` и очищает Загрузки.

---

<div align="center">
<sub>Powered by Apex • Nightshot</sub>
</div>
