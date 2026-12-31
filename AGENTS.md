# AGENTS.md — Техническая карта AURA 5.9.1 и правила работы для LLM

Этот файл предназначен для ИИ-ассистентов, продолжающих разработку **AURA 5.9.1** в новом чате.

## 1. Единый источник версии и запуск
- Версия задаётся в одном месте: `config.py` → `APP_VERSION = "5.9.1"`.
- `main.py` при запуске под Linux Wayland автоматически выставляет `QT_QPA_PLATFORM=xcb` до создания `QApplication`, регистрирует приложение для Dock/Taskbar (`desktopFileName="aura"`, `AppUserModelID`), защищает от двойного запуска (`QLocalServer`), обновляет ярлык на Рабочем столе и при выбранном режиме `voxra` поднимает VOXRA API в фоне.

## 2. Ключевая архитектура AURA 5.9.1
- **Ядро (`core/`):**
  - `deepseek_client.py`: работа с DeepSeek Web, Локальной LLM (Ollama/LM Studio) и внешним OpenAI-совместимым API; разделение на текстовую и отдельную Vision-модель; полноценный **«Второй мозг»** и **3 ячейки памяти** (сохранение в `api_history.json`) в API-режиме; мульти-отправка файлов `[TG_FILE]` × N; маршрутизация `screen_zoom`, `click_text`, `pc_wallpaper` и всех JARVIS-модулей.
  - `prompts.py`: системные промпты, точечные микро-подсказки и директива высшего приоритета **`//и1`** (`build_secret_instruction_block()` — полный реестр всех возможностей и команд AURA 5.9.1).
  - `quick_router.py`: Zero-Latency роутер без LLM — `//хелп` (полный список команд), смена обоев (`поставь обои ...`), музыка/СК, ПК/Workspaces/Загрузки, порты/туннели, брифинг/хронология, Hands-Free, скрин/OCR/перевод области, HUD, игры, таймеры.
  - `telegram_web.py`: личка и группы/супергруппы/форумы (автовход в ветку, обнаружение `@`-упоминаний), антибан-печать при серийной отправке, мульти-отправка файлов, тихий ТГ (`JS_MUTE_TELEGRAM_ONLY`).
  - `memory.py` (SQLite FTS5 + BM25 + 3 слота + `global_memory.json`), `module_manager.py`, `reaction_sounds.py`, `system_control.py`, `tts.py`, `tts_cache.py`, `event_bus.py`, `logger.py`, `mock_client.py`.
- **Модули (`modules/`):**
  - **Ядро API и голос:** `api_llm.py` (`api_history.json` по слотам, `complete_stateless`, понятная ошибка при отсутствии Vision, конвейер TTS API с prefetch), `voxra_bridge.py` (`--headless-api` в фоне, автоподхват `active_voice_id`, лог в `browser_profile/voxra_bg.log`), `whisper_handsfree.py` (`faster-whisper`, Hands-Free звонок, авто-тишина при созвонах), `voice_input.py`.
  - **Система и ПК:** `pc_control.py` (яркость, аудиовыход, Wi-Fi/BT, питание, Workspaces, разбор Загрузок + SHA-256 дубли, **смена обоев рабочего стола `pc_wallpaper`**), `shell_agent.py`, `anomaly_monitor.py`, `clipboard_sense.py`, `file_manager.py` (AST-защита, TTL 75с + фильтр ≤ 3 слов), `window_control.py`, `window_watcher.py`, `global_hotkey.py`, `resource_monitor.py`, `desktop_shortcut.py`, `auto_updater.py`.
  - **Зрение и точность мыши:** `screen_control.py` (сетка 16×10 `A1..P10` + 9 подзон `.1..9` + шкала `0..1000` + микро-зум `screen_zoom` `Z:A1..Z:H6` + OCR-клик по тексту `click_text` + красный маркер клика), `screen_ocr_tools.py` (область / OCR / перевод), `web_summarizer.py`.
  - **Dev Co-Pilot и Документы:** `dev_copilot.py` (Log Watcher, git diff/push, GitHub, поиск по коду, занятые порты, SSH-туннели Pinggy/localhost.run, код-ревью), `doc_reader.py` (PDF, DOCX, XLSX, CSV).
  - **Интеллект и коммуникации:** `proactive_brain.py` (брифинги, хронология дня, Cron), `semantic_memory.py`, `agent_planner.py` (Agent Loop + песочница `[TOOL_CREATE]`), `second_brain.py`, `obsidian_sync.py`, `comm_hub.py` (календарь `.ics`, IMAP, стили ТГ), `tg_remote_bot.py` (русские команды `//хелп`, `//статус`, `//скрин`, `//пауза`, `//файл`, `//выкл`, работа в группах), `tg_watcher.py` (опция автоответа без спроса), `tg_files.py`, `tg_full_history.py`, `tg_voice.py`, `timers_notes.py`, `scenarios.py`.
  - **Атмосфера и игры:** `jarvis_hud.py`, `soundcloud.py`, `wedding.py`, `eye_care.py`, `idle_chat.py`, `memology.py`, `letter_swap.py`, `game_pingpong.py`, `game_blackjack.py`.
- **Интерфейс (`ui/`):**
  - `overlay.py`: 4 скина, центр при первом запуске, переезд панели ввода выше `JARVIS HUD` у нижнего края, тумблер кнопок скриншота («глазик» + «фотоаппарат»), Drag & Drop файлов с бейджем, `SakuraPetalsOverlay` на все мониторы, чистый выход.
  - `settings_window.py`: ширина `0.70` экрана (макс `1320px`), светящиеся заголовки тематик, 6 категорий модулей + плавный поиск по `#хештегам` (пользовательские модули оставлены отдельно без тематик), тумблер автоответа ТГ и тумблер кнопок скриншота.
  - `setup_wizard.py`: плавные `CollapsibleSubBlock` для Local/API LLM, VOXRA, TTS API, тумблер подписи тегом ТГ и тумблер SoundCloud со ссылкой профиля.
  - `guide_window.py`: светящиеся секции, шаг настройки SoundCloud, `//хелп`, `//и1`, JARVIS 5.9.1.
  - `soundcloud_widget.py` (чистые кастомные иконки управления треком + громкость), `vn_chat_box.py`, `long_text_panel.py`.

## 3. Критичные правила разработки
- Всегда проверять все изменённые `.py` файлы через `python -W error::SyntaxWarning -m py_compile` перед выдачей.
- Не присылать bash-скрипт деплоя по умолчанию — пользователь использует `aura_sync_gui.py` (алиас `pop`). Выдавать полные готовые файлы (и обновлённый `sync_map.json`, если добавлены новые файлы).
- Кроссплатформенность Linux (X11/Wayland) + Windows 10/11 (`CREATE_NO_WINDOW`, `_open_file_native`, `app.setQuitOnLastWindowClosed(False)`).
- В PyQt6 для слотов сигнала `destroyed` использовать `functools.partial`, а не `lambda` с default-аргументами.
- Все зависимые/скрываемые блоки настроек — только через `CollapsibleSubBlock` (без `adjustSize()`); контролы — только кастомные (`PinkComboBox`, `PinkParticleSlider`, `MacToggleSwitch`, `PinkHoverNavButton`).
