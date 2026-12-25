<div align="center">

# AURA

**Desktop AI Overlay, Vision & Local Voice Pipeline for Linux**

![Platform](<https://img.shields.io/badge/platform-Linux%20(X11%20%2F%20Wayland)-111111?style=flat-square>)
![Python](https://img.shields.io/badge/python-3.12+-111111?style=flat-square)
![UI](https://img.shields.io/badge/UI-PyQt6-111111?style=flat-square)
![Automation](https://img.shields.io/badge/engine-Playwright%20%2F%20DeepSeek-111111?style=flat-square)
![TTS](https://img.shields.io/badge/audio-Silero%20%2B%20RVC%20v2-111111?style=flat-square)

</div>

---

## Обзор

**AURA** — автономный прозрачный оверлей поверх всех окон для Linux (Ubuntu), объединяющий веб-автоматизацию DeepSeek, захват активного монитора, интеграцию с Telegram Web и локальный пайплайн синтеза речи. Приложение работает без платных LLM API-ключей, сохраняет контекст диалога и настройки между перезапусками и поддерживает горячее переключение голосовых моделей и режима браузера.

---

## Возможности

- **Frameless Overlay (PyQt6)** — окно без системных рамок с поддержкой прозрачности, перетаскивания, автоматического подгона высоты текстовых блоков и 8 состояний эмоциональных спрайтов.
- **DeepSeek Session Engine** — работа через постоянный профиль Chromium (`-Playwright`-) с автоматическим отключением режимов `-DeepThink`- / `-Search`-, инъекцией локального времени суток ПК, автоповтором при обрывах сети (`-ERR_NETWORK_CHANGED`-) и восстановлением последней ветки диалога.
- **Active Monitor Vision** — захват именно того дисплея, на котором находится оверлей (нативный Qt-захват на X11, автоматический фоллбек через `-gnome-screenshot`- / `-spectacle`- / `-grim`- с учётом HiDPI и мультимониторных координат на Wayland) и прямая отправка изображения в чат.
- **Telegram Web Automation** — отправка сообщений в любые чаты через соседнюю вкладку Telegram Web K (`-web.telegram.org/k/`-) в том же профиле браузера по команде модели (`-[TG_SEND: Чат | Текст]-`). В настройках доступны отдельный переключатель доступа и опция автономной отправки без запроса с обязательным отчётом адресата.
- **Live Mode (Experimental)** — периодический автономный мониторинг активного экрана (8 проверок с интервалом 15 секунд, суммарно 2 минуты) с тихим пропуском (`-[SKIP]-`), если на экране нет изменений, и защитой от наложения на активные запросы.
- **Local Audio & Voice Conversion** — офлайн-синтез через `-Silero TTS v4`- (`-CPU`-) с нормализацией чисел (`-num2words`-), динамическим сканированием и переключением `-RVC v2`- моделей (`-.pth`- / `-.index`-), эмоциональной эквализацией через `-ffmpeg`- и опциональной поддержкой облачных движков (`-ElevenLabs`-, `-Fish Audio`-).
- **State Persistence & Browser Control** — потокобезопасное сохранение активного чата, голосового пресета, состояния звука и флагов Telegram/браузера в `-browser_profile/settings.json`-. Автоматическое открытие видимого Chromium при первом запуске (сразу с вкладками DeepSeek и Telegram Web), переключение headless-режима на лету и полное завершение всех фоновых процессов из контекстного меню.

---

## Архитектура

`-`-`-text
.
├── main.py                  # Точка входа, инициализация QApplication
├── config.py                # Пути, системные промпты, параметры TTS/RVC, Telegram и Live-режима
├── core/
│   ├── deepseek_client.py   # Playwright-клиент, парсинг эмоций/команд, скриншоты, сетевые ретраи
│   ├── telegram_web.py      # Автоматизация вкладки Telegram Web K (поиск чатов и отправка сообщений)
│   ├── settings.py          # Потокобезопасное чтение и запись browser_profile/settings.json
│   └── tts.py               # VoiceEngine: Silero TTS, RVC v2, эмоциональные ffmpeg FX, облачные TTS
├── ui/
│   └── overlay.py           # PyQt6-интерфейс, BrainWorker, захват экрана, Live-таймер, контекстное меню
├── assets/
│   ├── sprites/             # PNG-спрайты эмоций (neutral, happy, sad, shy, angry, love, surprised, wink, heart)
│   └── rvc/                 # Локальные голосовые модели RVC v2 (.pth / .index) — не включены в репозиторий
├── models/                  # Кэш весов Silero (v4_ru.pt) — загружается автоматически
└── browser_profile/         # Постоянный профиль Chromium, settings.json, last_chat_url.txt
`-`-`-

---

## Требования

- **ОС:** Linux (протестировано на Ubuntu 24.04 LTS, X11 и Wayland)
- **Python:** `-3.12+`-
- **Системные пакеты:** `-ffmpeg`-, `-gnome-screenshot`- (для Wayland / GNOME)

---

## Установка и запуск

`-`-`-bash

# 1. Клонирование репозитория

git clone https://github.com/ORBITUMS/AURA.git
cd AURA

# 2. Системные зависимости

sudo apt update && sudo apt install -y ffmpeg gnome-screenshot

# 3. Виртуальное окружение и зависимости Python

python3 -m venv .venv
source .venv/bin/activate

pip install --upgrade "pip>=24" "setuptools<=80.6.0"
pip install PyQt6 playwright pygame num2words soundfile infer_rvc_python "transformers<5"
pip install --force-reinstall --no-deps torch torchvision torchaudio --index-url https://download.pytorch.org/whl/cpu
playwright install chromium

# 4. Запуск

python main.py
`-`-`-

> При первом запуске Chromium автоматически откроется в видимом режиме с двумя вкладками — DeepSeek и Telegram Web — для первичной авторизации. После входа снимите галочку **ПКМ → Настройки → Показывать браузер (Chromium)**, чтобы перевести браузер в фоновый режим.

---

## Конфигурация

Основные параметры задаются в `-config.py`-:

| Параметр                             | Описание                                                                                        |
| :----------------------------------- | :---------------------------------------------------------------------------------------------- |
| `-HEADLESS`-                         | Режим браузера по умолчанию (`-True`- — скрытый, `-False`- — видимый); переопределяется из меню |
| `-TTS_BACKEND`-                      | Движок озвучки: `-"silero"`- (локально + RVC), `-"elevenlabs"`- или `-"fish"`-                  |
| `-RVC_PITCH_SHIFT`-                  | Сдвиг тона RVC в полутонах (рекомендуется `-0`-..`-+4`- для женских моделей)                    |
| `-RVC_INDEX_RATE`-                   | Влияние `-.index`--файла (`-0.0`- убирает акцент у нерусскоязычных моделей)                     |
| `-TELEGRAM_WEB_URL`-                 | Адрес веб-клиента Telegram (по умолчанию `-https://web.telegram.org/k/`-)                       |
| `-LIVE_INTERVAL_MS`-                 | Интервал захвата экрана в режиме «Живая» (по умолчанию `-15_000`- мс)                           |
| `-LIVE_MAX_CHECKS`-                  | Максимальное число проверок за один запуск режима «Живая» (по умолчанию `-8`-)                  |
| `-WINDOW_WIDTH`- / `-WINDOW_HEIGHT`- | Базовые габариты оверлея                                                                        |

### Подключение RVC-моделей

Поместите файлы `-.pth`- (и опционально `-.index`-) в `-assets/rvc/`- или во вложенные подпапки (`-assets/rvc/<ModelName>/`-). Все модели автоматически появятся в меню **ПКМ → Настройки → Голос (пресет)**.

---

## Управление

- **ЛКМ + перетаскивание** — перемещение оверлея по экрану (включая перенос между мониторами).
- **Enter** — отправка текстового сообщения.
- **Кнопка глаза** — снимок текущего монитора (оверлей скрывается на время кадра) и отправка вместе с текстом из поля ввода.
- **ПКМ → Настройки** — переключение звука и голосового пресета/RVC, доступ к Telegram (в том числе автономный режим без спроса), открытие Telegram Web, запуск экспериментального режима «Живая», переключение видимости Chromium, сброс памяти (новый чат) и полное завершение процесса.
