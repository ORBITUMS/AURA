<div align="center">

# AURA 6.0.0

**Cross-Platform Modular Desktop AI Overlay, Unified CommandExecutor, Native Tool Calling, Vision & Local/VOXRA Voice Pipeline**

![Version](https://img.shields.io/badge/version-6.0.0-111111?style=flat-square)
![Platform](https://img.shields.io/badge/platform-Linux%20%7C%20Windows-111111?style=flat-square)
![Python](https://img.shields.io/badge/python-3.12+-111111?style=flat-square)
![UI](https://img.shields.io/badge/UI-PyQt6-111111?style=flat-square)
![Memory](https://img.shields.io/badge/memory-SQLite%20FTS5%20%2B%20BM25%20%2B%20Semantic-111111?style=flat-square)
![TTS](https://img.shields.io/badge/audio-Silero%20%2B%20RVC%20v2%20%2F%20VOXRA%20%2F%20API-111111?style=flat-square)

</div>

---

## Обзор

**AURA 6.0.0** (*Automated User Runtime Assistant*) — кроссплатформенный (Linux и Windows) модульный десктопный ИИ-агент, аниме-оверлей поверх всех окон и JARVIS-комбайн для работы, разработки и повседневной автоматизации.

В версии **6.0.0** проведена полная архитектурная переработка ядра без потери ни одной функции: введён единый `CommandExecutor` для ПК и Telegram Web, конечный автомат состояний `WorkerStateMachine`, полная изоляция внешних процессов, декомпозиция оверлея, опциональный **Native OpenAI Tool Calling** для API/Local LLM, шинный логгер с мгновенным `flush()` и набор офлайн-автотестов (`tests/`).

---

## Ключевые возможности AURA 6.0.0

- **Три ядра ИИ, Native Tool Calling, раздельная Vision-модель и три режима озвучки**
  - *Ядра LLM:* DeepSeek Web (Patchright/Chromium), Локальная LLM (Ollama / LM Studio) и внешний OpenAI-совместимый API (3 пресета моделей в ПКМ, сохранение `api_history.json`, полноценный Второй мозг в API).
  - *Native OpenAI Tool Calling (опционально):* строгие JSON-схемы инструментов с валидацией аргументов и автоматическим откатом на теговый режим, если сервер/модель не поддерживает `tools`.
  - *Разделение Text + Vision:* текст обрабатывает основная модель, а скриншоты и изображения уходят в отдельную Vision-модель без раздувания истории base64.
  - *Озвучка:* офлайн Silero TTS + RVC v2, автоматический фоновый мост с **VOXRA Studio** (`--headless-api`) или любой OpenAI-совместимый TTS API с параллельным prefetch и мгновенными локальными реакциями (`assets/reactions/`).

- **Единый `CommandExecutor` и защита от галлюцинаций**
  - Все теги (`[SYS_CMD]`, `[TG_*]`, `[FILE_*]`, `[DIR_CREATE]`, `[MEM_*]`, `[OBS_*]`, `[TIMER_*]`, `[NOTE_*]`, `[PLAN_*]`) выполняются через единый `core/command_executor.py` одинаково в основном чате и в Telegram Web.
  - Создание файла (`[FILE_WRITE]`) и его отправка (`[TG_FILE]`) работают в одном ответе; при отсутствии файла на диске AURA никогда не отправляет случайный чужой файл, а возвращает модели честный список реальных файлов в папке.

- **Надёжность, потокобезопасность и изоляция процессов**
  - Весь Playwright изолирован в `core/brain_worker.py` с конечным автоматом `WorkerStateMachine` (`IDLE → BUSY → WAITING_NEXT → TG_CHAT → IDLE`) и гарантированным сбросом статуса и лампочки в `finally`.
  - Временные статусы («Печатает...», «Смотрит экран...») не затирают последнюю постоянную реплику в бабле.
  - Все внешние плееры и утилиты (`ffplay`, `mpv`, `yt-dlp`, `gnome-screenshot`, `spectacle`, `grim`) запускаются в изолированных сессиях с таймаутами.

- **Браузер, Telegram, ПК, Dev Co-Pilot, Память и UI**
  - Браузер и сайты (`modules/browser_agent.py`), Telegram Web + удалённый бот (`//хелп`, `//скрин`, `//скрин2`, `//статус`, `//пауза`, `//файл`, `//выкл`, директива `//и1`), Shell-агент, управление ПК и обоями (`pc_wallpaper`), Workspaces, разбор Загрузок + SHA-256 дубли.
  - Dev Co-Pilot (логи, Git diff/push, GitHub, поиск кода, порты, SSH-туннели, код-ревью), чтение PDF/DOCX/XLSX/CSV, точная мышь (`click_text`, `screen_zoom`, сетка 16×10), 3 ячейки памяти + FTS5/BM25 + семантический поиск + Obsidian, брифинг, хронология дня, Cron, 4 скина, JARVIS HUD, лепестки сакуры и мини-игры.

---

## Быстрый старт и тесты

```bash
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python main.py
```

Тестовый запуск без LLM и браузера: `python main.py --mock`.

Запуск офлайн-автотестов (без LLM и без GUI):

```bash
.venv/bin/python -m unittest discover -s tests -v
```

---

## Структура проекта

- `main.py`, `config.py` — точка входа, единый `APP_VERSION = "6.0.0"`, XWayland/Wayland, single-instance, `faulthandler`.
- `core/` — `tag_parser.py`, `command_executor.py`, `brain_worker.py`, `deepseek_client.py`, `system_control.py`, `logger.py`, `memory.py`, `quick_router.py`, `prompts.py`, `telegram_web.py`, `module_manager.py`, `settings.py`, `tts.py`, `tts_cache.py`, `reaction_sounds.py`, `event_bus.py`, `mock_client.py`.
- `modules/` — независимые подключаемые модули + `modules/custom/` для пользовательских модулей.
- `ui/` — `overlay.py`, `sakura_overlay.py`, `context_menu.py`, `screen_capture.py`, `settings_window.py`, `guide_window.py`, `setup_wizard.py`, `long_text_panel.py`, `soundcloud_widget.py`, `vn_chat_box.py`.
- `tests/` — `test_tags_and_router.py`, `test_command_executor.py`, `test_worker_and_system.py`, `test_api_tools.py`.
- `aura_sync_gui.py` + `sync_map.json` — утилита автосинхронизации скачанных файлов в проект (алиас `pop`).
