<div align="center">

# AURA 5.1

**Cross-Platform Modular Desktop AI Overlay, Vision, Automation & Local Voice Pipeline**

![Version](https://img.shields.io/badge/version-5.1-111111?style=flat-square)
![Platform](https://img.shields.io/badge/platform-Linux%20%7C%20Windows-111111?style=flat-square)
![Python](https://img.shields.io/badge/python-3.12+-111111?style=flat-square)
![UI](https://img.shields.io/badge/UI-PyQt6-111111?style=flat-square)
![Automation](https://img.shields.io/badge/engine-Patchright%20%2F%20DeepSeek-111111?style=flat-square)
![TTS](https://img.shields.io/badge/audio-Silero%20%2B%20RVC%20v2-111111?style=flat-square)

</div>

---

## Обзор

**AURA 5.1** — кроссплатформенный (Linux и Windows) модульный аниме-оверлей поверх всех окон, объединяющий веб-автоматизацию DeepSeek, компьютерное зрение, управление мышью по координатной сетке, работу с Telegram Web, музыку (локальные файлы, YouTube, SoundCloud), локальные таймеры/заметки, двойную долгосрочную память, «Второй мозг» и офлайн-озвучку.

---

## Возможности AURA 5.1

- **Мастер первого запуска (`SetupWizard`)** — автоматическое сканирование программ на ПК (`VS Code`, `FFmpeg`, `MPV`, `yt-dlp`, микрофон, `pyautogui`), выбор имени помощницы и подключение нужных модулей. В промпт попадают только команды, реально работающие на текущей системе.
- **Модульная архитектура (`core/module_manager.py`)**:
  - *Базовые (взаимоисключающие):* `DeepSeek Web (Chromium)` или `Своя LLM + свой API голоса` (заглушка).
  - *Дополнительные:* `Telegram Web`, `Режим стрима (1 мин)`, `Второй мозг`, `Голосовой ввод + отклик по имени`, `Таймеры и заметки`, `Реакция на бездействие`, `SoundCloud`, `Управление мышью по экрану`, `Мониторинг ресурсов ПК`.
  - *Расширенные:* `UNO` (заглушка).
- **Стабильный PyQt6-оверлей + боковое окно (`LongTextPanel`)** — фиксированный слот баббла (спрайт не прыгает при длинных ответах и не моргает на Windows), 9 спрайтов эмоций (включая `explain.png`), отдельная выдвижная панель слева/справа для больших ответов с копированием, кнопка мгновенного скриншота и «красный глазик» с настраиваемой задержкой (1–10 сек).
- **Второй мозг (`modules/second_brain.py`)** — раз в `50 / 75 / 100` ответов открывает вторую вкладку DeepSeek, сжимает историю диалога, переносит новые факты в `memory.json` и запускает чистый чат с сохранением контекста.
- **Двойная память и самонастройка** — при сбросе чата текущая `memory.json` архивируется в `memory_old.json` с отметкой времени (можно восстановить из меню). Помощница сама меняет свои настройки и модули по просьбе пользователя через `[SET_OPT]`.
- **Telegram Web (командный режим + inline-боты)** — в режиме общения отправка идёт строго через `[TG_SAY]`, чтение до 30 сообщений (`[TG_READ]`), а раз в 3–10 сообщений модель может разбавлять чат через `@gif`, `@pic`, `@vid`, `@sticker` и `@wiki`.
- **Таймеры, заметки и бездействие** — локальные таймеры срабатывают без обращения к DeepSeek (3 случайные реплики), заметки хранятся в `notes.json` с ежечасной проверкой, а через 10 минут тишины помощница отправляет случайную реплику.
- **Управление экраном (`modules/screen_control.py`)** — координатная сетка `A1..L8` поверх скриншота, клики мышкой, ввод текста, горячие клавиши и самопроверка результата через повторный скриншот.
- **Голосовой ввод, TTS / RVC и медиа** — ввод с микрофона, фоновый отклик на текущее имя, локальный `Silero TTS v4` + `RVC v2`, YouTube (`browser` / `ffplay` / `mpv`), SoundCloud (`sc_play`) и мониторинг `CPU / RAM / GPU` прямо в меню настроек.

---

## Архитектура

```text
.
├── main.py                      # Точка входа: SetupWizard при первом запуске -> WaifuOverlay
├── config.py                    # Пути и значения по умолчанию
├── requirements.txt             # Зависимости Python
├── AGENTS.md                    # Техническая карта проекта для ИИ-ассистентов
├── core/
│   ├── module_manager.py        # Реестр модулей, автопроверка ПК, имя помощницы
│   ├── prompts.py               # Динамический системный промпт, триггеры, случайные реплики
│   ├── settings.py              # Потокобезопасные настройки + парсер [SET_OPT]
│   ├── memory.py                # Двойная память: memory.json + архив memory_old.json
│   ├── deepseek_client.py       # Ядро DeepSeek, маршрутизация команд, Второй мозг
│   ├── telegram_web.py          # Telegram Web K: чтение, отправка, inline-боты (@gif/@sticker/...)
│   ├── system_control.py        # Кроссплатформенное управление ПК, музыкой, YouTube и SoundCloud
│   └── tts.py                   # VoiceEngine: Silero TTS, RVC v2, эмоциональные FX
├── modules/
│   ├── api_llm.py               # [Базовый, заглушка] Своя LLM + свой API голоса
│   ├── second_brain.py          # Сжатие диалога во 2-й вкладке и перенос фактов в память
│   ├── voice_input.py           # Микрофон (STT) и фоновый отклик по имени (wake-word)
│   ├── timers_notes.py          # Локальные таймеры и список дел/заметок
│   ├── idle_chat.py             # Реакция на бездействие пользователя
│   ├── soundcloud.py            # Поиск и воспроизведение треков SoundCloud
│   ├── screen_control.py        # Координатная сетка A1..L8 и управление мышью/клавиатурой
│   ├── resource_monitor.py      # Мониторинг CPU / RAM / GPU
│   └── uno_pro.py               # [Платный, заглушка] UNO
├── ui/
│   ├── overlay.py               # Основной PyQt6-оверлей, BrainWorker и меню настроек
│   ├── setup_wizard.py          # Стартовое окно настройки ПК, модулей и титров (Apex • Nightshot)
│   └── long_text_panel.py       # Боковая панель (слева/справа) для больших ответов
├── assets/
│   ├── sprites/                 # neutral, happy, sad, shy, angry, love, surprised, wink, explain, heart (.png)
│   ├── rvc/                     # Локальные модели RVC v2 (.pth / .index) — не в репозитории
│   ├── music/                   # Локальные аудиофайлы — не в репозитории
│   └── models/                  # Кэш Silero (v4_ru.pt) — загружается автоматически
└── browser_profile/             # Профиль Chromium, settings.json, memory.json, memory_old.json, notes.json, timers.json
```

---

## Требования

- **ОС:** Linux (X11 / Wayland, Ubuntu 24.04 LTS) или Windows 10 / 11
- **Python:** `3.12+`
- **Системные утилиты:**
  - **Общие:** `ffmpeg` (`ffplay` в `PATH`), `mpv` (опционально)
  - **Только Linux:** `gnome-screenshot` (или `spectacle` / `grim` для Wayland), `playerctl` (опционально), `portaudio19-dev` (если нужен голосовой ввод `PyAudio`)

---

## Установка и запуск

### Linux (Ubuntu / Debian)

```bash
git clone https://github.com/ORBITUMS/AURA.git
cd AURA

sudo apt update && sudo apt install -y ffmpeg gnome-screenshot mpv playerctl

python3 -m venv .venv
source .venv/bin/activate

pip install --upgrade "pip>=24" "setuptools<=80.6.0"
pip install -r requirements.txt
pip install --force-reinstall --no-deps torch torchvision torchaudio --index-url https://download.pytorch.org/whl/cpu
patchright install chromium

# Полная установка ВСЕХ зависимостей (включая микрофон, мышь и мониторинг):
sudo apt install -y portaudio19-dev python3-dev x11-xserver-utils
pip install PyAudio
# Разрешить управление мышью (pyautogui) в текущей X11-сессии:
xhost +local: || true

python -c "print('[HAPPY] Хи-хи, все зависимости AURA 5.1 установлены — OK! <3')"
python main.py
```

### Windows 10 / 11 (PowerShell)

```powershell
git clone https://github.com/ORBITUMS/AURA.git
cd AURA

# Установка ffmpeg (после установки перезапустите терминал)
winget install Gyan.FFmpeg

py -3.12 -m venv .venv
# Если PowerShell блокирует скрипты: Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
.\.venv\Scripts\Activate.ps1

pip install --upgrade "pip>=24" "setuptools<=80.6.0"
pip install -r requirements.txt
pip install --force-reinstall --no-deps torch torchvision torchaudio --index-url https://download.pytorch.org/whl/cpu
patchright install chromium

# Полная установка для микрофона и всех модулей:
pip install PyAudio

python -c "print('[HAPPY] Хи-хи, все зависимости AURA 5.1 установлены — OK! <3')"

# Запуск (с консолью или в фоне без консоли):
python main.py
# или:
pythonw main.py
```

> **Совет для Windows (если `pyworld` требует C++ Build Tools):** установите готовый wheel без компилятора:
> ```powershell
> pip install pyworld-prebuilt soundfile "transformers<5" av faiss-cpu librosa praat-parselmouth scipy tqdm ffmpeg-python torchcrepe torchfcpe resampy pydub einops local-attention typeguard==4.2.0
> pip install --no-deps infer_rvc_python
> ```

---

## Автозапуск при старте системы

### Linux (XDG Autostart — Ubuntu / GNOME / KDE)

Создайте файл `~/.config/autostart/aura.desktop` (замените `/home/USER/AURA` на свой путь к папке проекта):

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

Чтобы отключить автозапуск, просто удалите `~/.config/autostart/aura.desktop`.

### Windows 10 / 11 (папка «Автозагрузка» без чёрного окна консоли)

1. Нажмите `Win + R`, введите `shell:startup` и нажмите **Enter** — откроется папка автозагрузки.
2. Создайте внутри неё файл `start_aura.vbs` (укажите свой путь к папке `AURA`):

```vbscript
Set WshShell = CreateObject("WScript.Shell")
WshShell.CurrentDirectory = "C:\Path\To\AURA"
WshShell.Run """C:\Path\To\AURA\.venv\Scripts\pythonw.exe"" ""C:\Path\To\AURA\main.py""", 0, False
```

3. Перезагрузите ПК (или дважды кликните `start_aura.vbs` для проверки) — AURA запустится автоматически в фоне без окна консоли.

*(Альтернатива: Планировщик заданий Windows → Создать задачу → Триггер «При входе в систему» → Действие: `pythonw.exe`, аргумент `main.py`, рабочая папка `C:\Path\To\AURA`.)*

---

## Подключение голосов RVC и музыки

- **Голоса RVC:** положите `.pth` (и опционально `.index`) в `assets/rvc/` (можно открыть прямо из **ПКМ → Настройки → Голос → Открыть папку голосов**). Файл `rmvpe.pt` (веса определения тона для RVC) хранится в корне проекта и скачивается автоматически при первом запуске RVC.
- **Локальная музыка:** положите `.mp3`, `.wav`, `.ogg`, `.flac` в `assets/music/`.

---

## Команды и управление

- **ЛКМ + перетаскивание** — перемещение оверлея (позиция сохраняется автоматически).
- **Кнопка микрофона** — голосовой ввод (при включённом модуле `Голосовой ввод`).
- **Белый глазик / Красный глазик** — мгновенный скриншот / скриншот с настраиваемой задержкой (1–10 сек).
- **Команды в чате и Telegram:** `//выкл`, `//стоп`, `//статистика`, `//стабильность`, а также естественные просьбы («поставь таймер на 5 минут», «запиши дело ...», «включи на SoundCloud ...», «смени громкость голоса на 60», «кликни по кнопке ...»).

---

<div align="center">
<sub>Powered by Apex • Nightshot</sub>
</div>
