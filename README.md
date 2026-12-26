<div align="center">

# AURA

**Cross-Platform Desktop AI Overlay, Vision, Telegram Automation & Local Voice Pipeline**

![Platform](https://img.shields.io/badge/platform-Linux%20%7C%20Windows-111111?style=flat-square)
![Python](https://img.shields.io/badge/python-3.12+-111111?style=flat-square)
![UI](https://img.shields.io/badge/UI-PyQt6-111111?style=flat-square)
![Automation](https://img.shields.io/badge/engine-Patchright%20%2F%20DeepSeek-111111?style=flat-square)
![TTS](https://img.shields.io/badge/audio-Silero%20%2B%20RVC%20v2-111111?style=flat-square)

</div>

---

## Обзор

**AURA** — кроссплатформенный (Linux и Windows) прозрачный аниме-оверлей поверх всех окон, объединяющий веб-автоматизацию DeepSeek, компьютерное зрение, полноценную работу с Telegram Web, управление музыкой/YouTube, долгосрочную память и локальный синтез речи. Приложение работает без платных LLM API-ключей, сохраняет контекст и настройки между перезапусками и подходит для любого пользователя (без зашитых имён и личных данных).

---

## Возможности

- **Frameless Overlay (PyQt6)** — прозрачное окно без рамок поверх всех окон, перетаскивание с запоминанием позиции, плавное автоскрытие реплик, 8 эмоциональных спрайтов и анимация сердечка.
- **DeepSeek Session Engine & Multi-Step Actions** — постоянный профиль Chromium (`Patchright` / `Playwright`) с автоподбором User-Agent под ОС, автоотключением `DeepThink` / `Search`, инъекцией локального времени суток, сетевыми ретраями и восстановлением чата. Поддерживает цепочки до **4 действий подряд** (чтение других чатов, просмотр экрана, самозапуск следующего шага через `[SYS_CMD: next]`).
- **Active Monitor Vision** — захват именно того монитора, на котором находится оверлей (нативный Qt-захват на Windows и Linux X11, автоматический фоллбек через `gnome-screenshot` / `spectacle` / `grim` с учётом HiDPI на Wayland). Работает как по кнопке глаза, так и **автономно** по просьбе пользователя (`[SYS_CMD: look_screen]`) — в том числе из Telegram.
- **Telegram Web Automation & Chat Mode** — чтение истории любых чатов (`[TG_READ]`), разовая отправка (`[TG_SEND]`) и полноценный интерактивный **режим общения** (`[TG_CHAT_START]` / `[TG_CHAT_STOP]`). Аура умеет работать с одного аккаунта вместе с пользователем: отличает свои подписанные сообщения от сообщений пользователя и собеседников, отвечает всем, может сбегать в другой чат за информацией и вернуться обратно, а также выполнять системные команды прямо из Telegram.
- **Structured Long-Term Memory (`memory.json`)** — нумерованная долгосрочная память с поддержкой добавления, редактирования и удаления записей самой моделью (`[MEM_ADD]`, `[MEM_EDIT]`, `[MEM_DEL]`). Оптимизирована по контексту: напоминания отправляются периодически (раз в 8 сообщений) или мгновенно при ручном редактировании файла / вызове команд.
- **Пользовательские команды (`//` и `..`)** — инструкции для команд хранятся в `memory.json` и легко расширяются пользователем. Встроены по умолчанию: `//выкл` (самовыключение), `//стоп` (остановка музыки и режима общения в ТГ), `//статистика`, `//стабильность` и игривая пасхалка на команды с `..`.
- **Music, YouTube & PC Control** — локальный плеер (`assets/music/`), поиск и воспроизведение с YouTube через `yt-dlp` + `ffplay` / `mpv` (мини-окно с видео или режим «только звук», поддержка куки браузера), управление системными плеерами (медиа-клавиши на Windows, `playerctl` на Linux) и запуск VS Code.
- **Local Audio & Voice Conversion** — офлайн-озвучка через `Silero TTS v4` (`CPU`) с нормализацией чисел (`num2words`), динамическим подключением `RVC v2` моделей (`.pth` / `.index`), настройкой громкости и тона (pitch), эмоциональными `ffmpeg`-эффектами и опциональной поддержкой `ElevenLabs` / `Fish Audio`.

---

## Архитектура

```text
.
├── main.py                  # Точка входа, инициализация QApplication и обработка Ctrl+C
├── config.py                # Пути, системный промпт, параметры TTS/RVC, Telegram, YouTube и UI
├── requirements.txt         # Зависимости Python
├── core/
│   ├── deepseek_client.py   # Клиент DeepSeek, парсинг эмоций/тегов, многошаговая логика и память
│   ├── telegram_web.py      # Автоматизация Telegram Web K (поиск, чтение, отправка, режим чата)
│   ├── memory.py            # Потокобезопасная работа с memory.json (CRUD, шаблон команд, синхронизация)
│   ├── system_control.py    # Кроссплатформенное управление ПК, музыкой и YouTube (yt-dlp + ffplay/mpv)
│   ├── settings.py          # Потокобезопасное хранение настроек в browser_profile/settings.json
│   └── tts.py               # VoiceEngine: Silero TTS, RVC v2, эмоциональные FX, облачные TTS
├── ui/
│   └── overlay.py           # PyQt6-оверлей, BrainWorker, захват экрана, структурированное меню настроек
├── assets/
│   ├── sprites/             # PNG-спрайты эмоций (neutral, happy, sad, shy, angry, love, surprised, wink, heart)
│   ├── rvc/                 # Локальные модели RVC v2 (.pth / .index) — не включены в репозиторий
│   ├── music/               # Локальные аудиофайлы для плеера — не включены в репозиторий
│   └── models/              # Кэш весов Silero (v4_ru.pt) — загружается автоматически
└── browser_profile/         # Профиль Chromium, settings.json, memory.json, last_chat_url.txt (в .gitignore)
```

---

## Требования

- **ОС:** Linux (X11 / Wayland, протестировано на Ubuntu 24.04 LTS) или Windows 10 / 11
- **Python:** `3.12+`
- **Системные утилиты:**
  - **Общие:** `ffmpeg` (включая `ffplay`, должен быть в `PATH`), `mpv` (опционально, для YouTube)
  - **Только Linux:** `gnome-screenshot` (или `spectacle` / `grim` для Wayland), `playerctl` (опционально, для управления системными плеерами)

---

## Установка и запуск

### Linux (Ubuntu / Debian)

```bash
# 1. Клонирование репозитория
git clone https://github.com/ORBITUMS/AURA.git
cd AURA

# 2. Системные зависимости
sudo apt update && sudo apt install -y ffmpeg gnome-screenshot mpv playerctl

# 3. Виртуальное окружение и зависимости Python
python3 -m venv .venv
source .venv/bin/activate

pip install --upgrade "pip>=24" "setuptools<=80.6.0"
pip install -r requirements.txt
pip install --force-reinstall --no-deps torch torchvision torchaudio --index-url https://download.pytorch.org/whl/cpu
patchright install chromium

# 4. Запуск
python main.py
```

### Windows 10 / 11 (PowerShell)

```powershell
# 1. Клонирование репозитория
git clone https://github.com/ORBITUMS/AURA.git
cd AURA

# 2. Установка ffmpeg (после установки перезапустите терминал, чтобы обновился PATH)
winget install Gyan.FFmpeg

# 3. Виртуальное окружение и зависимости Python
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1

pip install --upgrade "pip>=24" "setuptools<=80.6.0"
pip install -r requirements.txt
pip install --force-reinstall --no-deps torch torchvision torchaudio --index-url https://download.pytorch.org/whl/cpu
patchright install chromium

# 4. Запуск (с консолью для логов или без окна консоли)
python main.py
# или:
pythonw main.py
```

> При первом запуске Chromium откроется в видимом режиме с вкладками **DeepSeek** и **Telegram Web** для авторизации. После входа снимите галочку **ПКМ → Настройки → Показывать браузер (Chromium)**, чтобы перевести браузер в фоновый режим.
>
> **Важно:** папка `browser_profile/` содержит ваши куки, настройки и `memory.json` — убедитесь, что она добавлена в `.gitignore` перед публикацией форка.

---

## Конфигурация

Большинство параметров переключается прямо из контекстного меню (**ПКМ → Настройки**), а значения по умолчанию задаются в `config.py`:

| Параметр                             | Описание                                                                             |
| :----------------------------------- | :----------------------------------------------------------------------------------- |
| `HEADLESS`                           | Режим браузера по умолчанию (`True` — скрытый, `False` — видимый)                    |
| `MEMORY_REMIND_EVERY`                | Интервал напоминания памяти в сообщениях (по умолчанию `8`)                          |
| `TG_CHAT_DEFAULT_MINUTES`            | Длительность режима общения в Telegram по умолчанию (`10` мин)                       |
| `TG_CHAT_HISTORY_LIMIT`              | Глубина чтения истории чата Telegram (`15` сообщений)                                |
| `TG_PREFIX_TEXT`                     | Подпись Ауры в Telegram (5 пресетов + свой вариант в меню)                           |
| `YT_PLAYER` / `YT_AUDIO_ONLY`        | Плеер YouTube (`"ffplay"` или `"mpv"`) и режим «только звук»                         |
| `YT_COOKIES_BROWSER`                 | Браузер для куки `yt-dlp` (`"firefox"`, `"chrome"`, `"edge"`, `"chromium"` или `""`) |
| `TTS_BACKEND`                        | Движок озвучки: `"silero"` (локально + RVC), `"elevenlabs"` или `"fish"`             |
| `RVC_PITCH_SHIFT` / `RVC_INDEX_RATE` | Сдвиг тона RVC в полутонах и влияние `.index`-файла                                  |
| `BUBBLE_AUTOHIDE_MS`                 | Таймер автоскрытия баббла реплик (`20_000` мс; `0` — не скрывать)                    |

### Подключение RVC-моделей и музыки

- **Голоса RVC:** поместите файлы `.pth` (и опционально `.index`) в `assets/rvc/` или в подпапки `assets/rvc/<ModelName>/`. Они автоматически появятся в **ПКМ → Настройки → Голос (TTS / RVC) → Пресет голоса**.
- **Локальная музыка:** положите `.mp3` / `.wav` / `.ogg` файлы в `assets/music/`.

---

## Управление и команды

- **ЛКМ + перетаскивание** — перемещение оверлея по экрану (позиция сохраняется автоматически).
- **Enter** — отправка текстового сообщения.
- **Кнопка глаза** — ручной скриншот текущего монитора и отправка вместе с текстом.
- **Команды в чате и Telegram:**
  - `//выкл` — попрощаться и закрыть приложение.
  - `//стоп` — остановить музыку и выйти из режима общения в Telegram.
  - `//статистика` — развёрнутый итог и мысли по текущему диалогу.
  - `//стабильность` — честная оценка от 1 до 10, насколько собеседник достал Ауру.
  - Свои команды с префиксом `//` можно в любой момент дописать в `browser_profile/memory.json`.
- **ПКМ → Настройки** — 4 раздела:
  1. **Голос (TTS / RVC)** — вкл/выкл, пресет, громкость, тон RVC, аудио-эффекты эмоций.
  2. **Музыка и YouTube** — громкость, плеер (`ffplay` / `mpv`), режим «только звук», размер окна, куки браузера.
  3. **Telegram** — доступ, автономная отправка, подпись и её стиль, длительность режима общения, глубина истории, открытие Telegram Web.
  4. **Память и интерфейс** — долгосрочная память, открытие `memory.json`, автоскрытие баббла, видимость Chromium, сброс чата и выход.
