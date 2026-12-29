<div align="center">

# AURA 5.8

**Cross-Platform Modular Desktop AI Overlay, Vision, Automation & Local Voice Pipeline**

![Version](https://img.shields.io/badge/version-5.8-111111?style=flat-square)
![Platform](https://img.shields.io/badge/platform-Linux%20%7C%20Windows-111111?style=flat-square)
![Python](https://img.shields.io/badge/python-3.12+-111111?style=flat-square)
![UI](https://img.shields.io/badge/UI-PyQt6-111111?style=flat-square)
![Memory](https://img.shields.io/badge/memory-SQLite%20FTS5%20%2B%20BM25-111111?style=flat-square)
![TTS](https://img.shields.io/badge/audio-Silero%20%2B%20RVC%20v2%20%2F%20API-111111?style=flat-square)

</div>

---

## Обзор

**AURA 5.8** (*Automated User Runtime Assistant*) — кроссплатформенный (Linux и Windows) модульный десктопный ИИ-агент и аниме-оверлей поверх всех окон. Работает на выбор через **DeepSeek Web** (бесплатно через Chromium), **локальную LLM** (Ollama / LM Studio) или **OpenAI-совместимый API**.

Объединяет компьютерное зрение, управление ПК и окнами (включая закрытие всех окон), файловый менеджер с самосозданием модулей, единый модуль Telegram Web (текст, серийная отправка с антибан-печатью, отправка без тега, голосовые MP3, файлы с ПК, анализ всей переписки и наблюдатель входящих без LLM), интеграцию с Obsidian (3 режима), память на **SQLite FTS5 + BM25** с 3 независимыми ячейками, «Второй мозг», локальную и API-озвучку (`Silero TTS v4 + RVC v2`), звуковые реакции, мини-плеер SoundCloud и встроенные мини-игры.

---

## Ключевые возможности AURA 5.8

- **Три ядра ИИ и два режима озвучки**
  - *Ядра LLM:* DeepSeek Web (Patchright/Chromium), Локальная LLM (Ollama / LM Studio) и внешний OpenAI-совместимый API.
  - *Озвучка:* локальный офлайн-конвейер `Silero TTS v4 + RVC v2` (с кэшем `tts_cache` и звуковыми реакциями из `assets/reactions/`: смех и «ня») или внешний OpenAI-совместимый TTS API (`/v1/audio/speech`).
- **Мастер первого запуска (`SetupWizard`)** — окно по центру экрана со спрайтом на фоне (плавный кроссфейд по шагам), розовой шкалой прогресса с частицами, выбором ядра ИИ и голоса, имени, прав доступа (**Только хозяин** / **Все собеседники**) и автопроверкой программ на ПК.
- **Четыре стиля интерфейса, статус-лампочка, сакура и плавные анимации (`WaifuOverlay` + `PixelDialogueBox`)**
  - *Стили:* **Пиксельный розовый VN** (`vn_pixel`, по умолчанию), **Пиксельный Неко** (`neko_pixel`), **Пиксельный Монохром / Терминал** (`cyber_mono`), **Классический тёмный** (`classic`). Панель ввода и SoundCloud рисуются в единой ступенчатой пиксельной рамке с баблом Ауры.
  - *Индикатор-лампочка слева от имени:* красный (выполняет задачу / читает чат) > жёлтый (многошаговый `next`) > розовый (режим общения в Telegram) > зелёный (ждёт сообщения).
  - *Плавное появление чата:* строка ввода и твоё последнее сообщение плавно выезжают снизу вверх с затуханием прозрачности при наведении или клике и уходят вниз при бездействии.
  - *Плавное завершение:* при выходе прощальная фраза допечатывается до конца, после чего оверлей плавно уходит вниз.
  - *Большие ответы (`LongTextPanel`):* выезжающая боковая панель со спрайтом `explain.png`.
  - *Лепестки сакуры на все мониторы:* вылетают из-под бабла Ауры с регулируемым количеством, разлётом и силой ветра.
  - *Анимации UI:* глобальная подсветка кнопок при наведении, пиксельный выпадающий список `PinkComboBox` с плавной выпирающей подсветкой и `PinkHoverNavButton` в Настройках и Инструкции.
- **Память SQLite FTS5 + BM25 и 3 независимые ячейки**
  - Полнотекстовый поиск `SQLite FTS5` с ранжированием `BM25`, авто-тегами (`#правила`, `#ссылки`, `#файлы`, `#люди`, `#проекты`, `#общее`) и учётом даты последнего упоминания (`last_used_at`), синхронизированный с человекочитаемым `memory.json` (до 250 фактов).
  - **3 слота памяти** — у каждой ячейки свои `memory.json`, `memory_fts.db`, `file_paths.json`, заметки, таймеры, сценарии и отдельный чат DeepSeek.
  - **Второй мозг** (включён по умолчанию) — периодически сжимает длинный диалог во второй вкладке и переносит новые факты в память.
- **Единый модуль Telegram Web**
  - Один общий подключаемый модуль в **Настройки → Модули**; все подмодули и настройки собраны на вкладке **Telegram**.
  - *Чтение и анализ:* чтение любого числа сообщений (`[TG_READ]`) и выгрузка всей текстовой переписки без файлов (`[TG_HISTORY]`).
  - *Отправка:* одиночная (мгновенно), серийная до 25 сообщений подряд с имитацией живой печати (`human_typing`) и антибан-паузами, а также отправка **без тега / от имени пользователя** (`[TG_SEND_RAW]`, `[TG_SAY_RAW]`).
  - *Режим общения:* плавающая кнопка «Продолжить общение?» слева от окна ответа (стилизована под все 4 скина), защита от двойных ответов, inline-боты (`@gif/@pic/@vid/@sticker/@wiki`), разграничение прав (**Только хозяин** / **Все собеседники**).
  - *Голосовые (MP3)* и *отправка файлов с ПК* (только для хозяина).
  - *Наблюдатель входящих (без LLM):* отслеживает непрочитанные чаты, спрашивает «Тебе/вам написали в Telegram, посмотреть?» и принимает ответ «да»/«нет» текстом или голосом без обращения к ИИ.
- **Управление файлами, папками и самосоздание модулей (`file_manager.py`)**
  - Поиск файлов, создание папок (`[DIR_CREATE]`), создание/запись файлов (`[FILE_WRITE]`), замена текста (`[FILE_REPLACE]`), перенос (`[FILE_MOVE]`).
  - Собственный реестр путей `file_paths.json` + запись в память; подтверждение «Это тот файл?» ответом «да»/«нет» голосом или текстом без ИИ (отключается в настройках).
  - **Самосоздание модулей:** по просьбе «создай модуль ...» АУРА генерирует готовый Python-модуль в `modules/custom/<id>/module.py` (+ `data.json`) в отдельной вкладке DeepSeek или в текущем чате, проверяет синтаксис и сразу подключает его.
- **Самостоятельные пользовательские модули (`.py` и папки с JSON)**
  - Подключение через **Настройки → Модули**: **«+ Модуль (.py)»** или **«+ Папка модуля»** (копирует папку целиком вместе с соседними `.json`/ресурсами в `modules/custom/`).
- **Интеграции, медиа и утилиты**
  - `Obsidian` — 3 режима подключения: прямая папка Vault (`.md`), `obsidian://` URI и Local REST API.
  - `SoundCloud` + мини-плеер (`SoundCloudWidget`) — включён по умолчанию прямо под полем ввода, очередь треков, плейлисты/аккаунты, живая громкость.
  - `Закрытие окон и программ` — закрытие конкретных программ или сразу всех пользовательских окон («закрой все окна») с защитой AURA и системных процессов.
  - `Мониторинг ресурсов ПК` — на Linux и Windows (кэш `psutil` + WinAPI-фоллбэк), показывает нагрузку именно процесса AURA.
  - `Секретная инструкция` — на фразу «посмотри секретную инструкцию» подмешивается системная директива высшего приоритета (`A.U.R.A. — Automated User Runtime Assistant`) со списком активных модулей.
  - `Забота о глазах (20-20-20)`, `Сценарии (ответы без ИИ)`, `Глобальные хоткеи` (с индивидуальным вкл/выкл каждого хоткея), `Автообновление (GitHub ZIP)`, `Поиск в Google (AI Mode)`, `Свадьба ♡`, `Мемология (20 мемов TikTok)`, `Опечатки при печати` (по умолчанию выкл, 20%, озвучка остаётся чистой), `Контекст активного окна` (`WindowWatcher`).
- **Встроенные мини-игры (бесплатная разблокировка в «Расширенных модулях»)**
  - *Пинг-Понг 90-х* прямо поверх всех окон против Ауры (мышь / `W-S`).
  - *Двадцать одно (21)* — 2D-стол с плавной раздачей, пошаговым раскрытием карт оппонента и выбором правил (Русское 21 / Блэкджек).

---

## Архитектура

```text
.
├── main.py                      # Точка входа, SetupWizard -> WaifuOverlay
├── config.py                    # APP_VERSION, пути, слоты памяти, 14 VALID_EMOTIONS
├── requirements.txt             # Зависимости Python
├── AGENT.json                   # Конфигурация и правила для ИИ-ассистентов
├── AGENTS.md                    # Техническая карта проекта и гайд для LLM
├── aura_sync_gui.py             # [Опционально] Локальная GUI-утилита переноса файлов из Загрузок
├── sync_map.json                # Манифест раскладки файлов для aura_sync_gui.py
├── install.py                   # Кроссплатформенный установщик (Linux / Windows)
├── core/
│   ├── deepseek_client.py       # Ядро DeepSeek/API, маршрутизация команд, Второй мозг
│   ├── mock_client.py           # Тестовый режим (--mock) без браузера Chromium
│   ├── event_bus.py             # Внутренняя шина событий PyQt6
│   ├── logger.py                # Логирование в browser_profile/aura.log
│   ├── memory.py                # Память: SQLite FTS5 + BM25 + memory.json + авто-теги
│   ├── module_manager.py        # Реестр модулей, .py и папки modules/custom/, разблокировка игр
│   ├── prompts.py               # Динамические промпты, Секретная инструкция, права доступа
│   ├── quick_router.py          # Zero-Latency роутер (сценарии, да/нет без ИИ, плеер, таймеры)
│   ├── reaction_sounds.py       # Звуковые реакции из assets/reactions/ (смех, ня)
│   ├── settings.py              # Настройки, права доступа, парсер [SET_OPT]
│   ├── system_control.py        # ПК, музыка, YouTube/SoundCloud очередь, Google AI, файлы
│   ├── telegram_web.py          # Telegram Web K: скролл истории, антибан-печать, MP3, файлы, unread
│   ├── tts.py                   # VoiceEngine: Silero TTS v4, RVC v2, FX
│   └── tts_cache.py             # Кэш синтезированных аудиофраз (assets/models/tts_cache)
├── modules/
│   ├── api_llm.py               # Локальная LLM (Ollama/LM Studio), API LLM и TTS API
│   ├── auto_updater.py          # Автообновление проекта из ZIP ветки main на GitHub
│   ├── desktop_shortcut.py      # Ярлык на Рабочем столе (Win/Linux) с иконкой neko.png
│   ├── eye_care.py              # Локальный таймер заботы о глазах 20-20-20
│   ├── file_manager.py          # Поиск, создание папок/файлов, замена, перенос, self-mod
│   ├── game_blackjack.py        # Мини-игра «Двадцать одно (21)»
│   ├── game_pingpong.py         # Мини-игра «Пинг-Понг 90-х» поверх окон
│   ├── global_hotkey.py         # Глобальные горячие клавиши (WinAPI / pynput)
│   ├── idle_chat.py             # Реакция на бездействие пользователя
│   ├── letter_swap.py           # Опечатки при печати (20%, только UI — TTS озвучивает чисто)
│   ├── memology.py              # Модуль мемологии (20 мемов TikTok)
│   ├── obsidian_sync.py         # Интеграция с Obsidian (Vault .md / URI / Local REST API)
│   ├── resource_monitor.py      # Мониторинг CPU / RAM / GPU именно процесса AURA (Win/Linux)
│   ├── scenarios.py             # Пользовательские сценарии без ИИ
│   ├── screen_control.py        # Сетка A1..L8 и управление мышью (X11 / Wayland / Win)
│   ├── second_brain.py          # Сжатие диалога во 2-й вкладке и перенос фактов в память
│   ├── soundcloud.py            # Поиск треков SoundCloud
│   ├── tg_files.py              # Поиск и отправка файлов с ПК в Telegram
│   ├── tg_full_history.py       # Форматирование выгруженной переписки Telegram
│   ├── tg_voice.py              # Синтез голосовых MP3 для Telegram текущим голосом
│   ├── tg_watcher.py            # Наблюдатель входящих Telegram без LLM
│   ├── timers_notes.py          # Локальные таймеры и список дел/заметок
│   ├── voice_input.py           # Микрофон (STT) и фоновый отклик по имени
│   ├── wedding.py               # Романтический модуль «Свадьба ♡»
│   ├── window_control.py        # Закрытие указанного окна или всех окон сразу
│   ├── window_watcher.py        # Тихий режим в IDE/играх + ленивый контекст активного окна
│   └── custom/                  # Пользовательские модули (.py или папки со своим JSON)
├── ui/
│   ├── overlay.py               # Основной PyQt6-оверлей, BrainWorker, 4 скина, сакура, чистый выход
│   ├── settings_window.py       # macOS-окно настроек с динамическими вкладками
│   ├── setup_wizard.py          # Мастер первого запуска + PinkHoverNavButton + MacToggleSwitch
│   ├── guide_window.py          # Пошаговая инструкция с автоподключением модулей
│   ├── long_text_panel.py       # Боковая панель больших ответов
│   ├── soundcloud_widget.py     # Плавающий мини-плеер SoundCloud (под все 4 скина)
│   └── vn_chat_box.py           # Диалоговое окно с посимвольной печатью и статус-лампочкой
├── assets/
│   ├── sprites/                 # 14 эмоций + heart.png
│   ├── reactions/               # laugh_1..3.mp3, nya.mp3 — звуковые реакции
│   ├── rvc/                     # Локальные модели RVC v2 (.pth / .index) — не в репозитории
│   ├── music/                   # Локальные аудиофайлы — не в репозитории
│   └── models/                  # Кэш Silero (v4_ru.pt) и tts_cache/
└── browser_profile/             # Профиль Chromium, settings.json, aura.log, slots/slot_1..3/
```

---

## Требования

- **ОС:** Linux (X11 / Wayland, протестировано на Ubuntu 24.04 LTS) или Windows 10 / 11
- **Python:** `3.12+`
- **Системные утилиты:**
  - **Общие:** `ffmpeg` (`ffplay` в `PATH`), `mpv` (рекомендуется для YouTube и SoundCloud с живой громкостью)
  - **Только Linux:** `gnome-screenshot` (или `spectacle` / `grim`), `playerctl`, `wmctrl` (для закрытия окон), `portaudio19-dev` (для микрофона), `x11-xserver-utils` (`xhost`) или `ydotool` (для кликов мышью на Wayland)

---

## Установка и запуск

### Linux (Ubuntu / Debian)

```bash
git clone https://github.com/ORBITUMS/AURA.git
cd AURA

sudo apt update && sudo apt install -y \
  ffmpeg mpv gnome-screenshot playerctl wmctrl \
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
# Автоустановщик:
python install.py
# Тестовый режим без браузера:
python main.py --mock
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

python main.py
# или без окна консоли:
pythonw main.py
```

---

## Приятная мелочь: утилита AURA Sync (`aura_sync_gui.py`)

Если вы часто тестируете или обновляете отдельные файлы проекта вручную (скачивая их в папку Загрузок), в корне лежит лёгкое вспомогательное окошко **`aura_sync_gui.py`**:

- По умолчанию поля **«Откуда»** и **«Куда»** пустые — каждый пользователь один раз выбирает свои папки (сохраняются в `aura_sync_config.json`).
- По нажатию одной кнопки находит самые свежие версии файлов (даже с суффиксами `_1`, `_2`, `(1)`), проверяет `.py` через `py_compile`, раскладывает по `core/`, `modules/`, `ui/` (используя автоскан проекта + манифест `sync_map.json`) и при включённой галочке очищает перенесённые дубли из Загрузок.
- Умеет безопасно обновлять сам себя прямо во время работы и перезапускаться.

```bash
# Запуск из папки проекта:
.venv/bin/python aura_sync_gui.py
```

---

## Автозапуск при старте системы

### Linux (XDG Autostart — Ubuntu / GNOME / KDE)

```bash
mkdir -p ~/.config/autostart
cat << 'EOF' > ~/.config/autostart/aura.desktop
[Desktop Entry]
Type=Application
Name=AURA
Comment=Desktop AI Overlay
Exec=/home/USER/AURA/.venv/bin/python /home/USER/AURA/main.py
Path=/home/USER/AURA
Terminal=false
X-GNOME-Autostart-enabled=true
EOF
```

### Windows 10 / 11 (без чёрного окна консоли)

1. Нажмите `Win + R`, введите `shell:startup` и нажмите **Enter**.
2. Создайте файл `start_aura.vbs`:

```vbscript
Set WshShell = CreateObject("WScript.Shell")
WshShell.CurrentDirectory = "C:\Path\To\AURA"
WshShell.Run """C:\Path\To\AURA\.venv\Scripts\pythonw.exe"" ""C:\Path\To\AURA\main.py""", 0, False
```

---

## Подключение голосов, реакций и своих модулей

- **Голоса RVC:** положите `.pth` (и `.index`) в `assets/rvc/`. Файл `rmvpe.pt` скачивается автоматически при первом запуске RVC.
- **Звуковые реакции:** положите `laugh_1.mp3`, `laugh_2.mp3`, `laugh_3.mp3` и `nya.mp3` (или `.wav`) в `assets/reactions/` — они будут проигрываться вместо синтеза на смех и «ня».
- **Локальная музыка:** положите `.mp3`, `.wav`, `.ogg`, `.flac` в `assets/music/`.
- **Свои модули:** подключите один `.py` файл (**«+ Модуль (.py)»**) или целую папку с соседним `.json` (**«+ Папка модуля»**) в **Настройки → Модули** (либо попросите саму AURA создать модуль для себя).

---

<div align="center">
<sub>Powered by Apex • Nightshot</sub>
</div>
