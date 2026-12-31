# AGENTS.md — Техническая карта AURA 6.0.0

Этот файл предназначен для ИИ-ассистентов, продолжающих разработку **AURA** в новом чате.

---

## 0. Жёсткие правила безопасности для ИИ-ассистента (ОБЯЗАТЕЛЬНО!)

1. **НИКОГДА не удаляй существующие функции, модули, настройки, скины или команды** ради «упрощения» или «чистоты кода». Любой рефакторинг обязан сохранять 100% рабочей функциональности.
2. **НИКОГДА не пиши правки «вслепую» по памяти.** Если файла нет в текущем контексте или есть хоть малейшее сомнение в сигнатурах, импортах или логике — **сначала попроси пользователя прислать этот файл**, и только потом редактируй его.
3. **Присылай готовые полные файлы**, а не обрывки diff-ов (пользователь раскладывает файлы утилитой `aura_sync_gui.py` / алиас `pop`). При добавлении нового файла обязательно присылай обновлённый `sync_map.json`.
4. **Обязательная проверка синтаксиса и тестов** перед каждым релизом:
   - `.venv/bin/python -W error::SyntaxWarning -m py_compile <файлы.py>`
   - `.venv/bin/python -m unittest discover -s tests -v` (все тесты 100% офлайн, без LLM).
5. **Обновление `UPDATE_NOTES.md`:** при каждом релизе перезаписывать с нуля (только изменения последнего обновления).
6. **Язык общения и кода комментариев:** русский, стиль — прагматичный, конкретный, без воды.

---

## 1. Архитектура AURA 6.0.0

- **Единый источник версии:** `config.py` → `APP_VERSION = "6.0.0"`.
- **Точка входа (`main.py`):** Wayland→`xcb`, single-instance (`QLocalServer`), `faulthandler` (`browser_profile/aura_crash.log`), `sys.excepthook` / `threading.excepthook`, автообновление ярлыка, фоновый старт VOXRA.
- **Ядро (`core/`):**
  - `tag_parser.py`: единый парсер всех тегов (`parse_all_tags` → `ParsedReply`, очистка сносок DeepSeek, распознавание `//скрин` / `//скрин2`).
  - `command_executor.py`: единый `CommandExecutor` + `ExecutionContext(source, chat_name, from_owner, allow_commands, allow_dangerous)` для основного чата и Telegram Web; файловые мутации (`[FILE_WRITE]`, `[DIR_CREATE]`) выполняются до `[TG_FILE]`; `resolve_tg_file_honest` никогда не подставляет чужой файл вместо отсутствующего.
  - `brain_worker.py`: выделенный поток `BrainWorker` (весь Playwright строго здесь) + конечный автомат `WorkerStateMachine` (`IDLE → BUSY → WAITING_NEXT → TG_CHAT → IDLE`) с гарантированным сбросом в `finally` и сигналами `temp_status_changed` (временные статусы не затирают постоянную реплику).
  - `deepseek_client.py`: DeepSeek Web + Ollama/LM Studio + OpenAI API (раздельная Vision-модель, 3 пресета моделей по ПКМ, `api_history.json`, Второй мозг в API), маршрутизация через `CommandExecutor`.
  - `system_control.py`: все внешние плееры/CLI (`ffplay`, `mpv`, `yt-dlp`, `playerctl`, `pactl`, `xdg-open`, приложения) изолированы (`start_new_session=True` / `CREATE_NO_WINDOW`, `stdin=DEVNULL`, таймауты, `os.killpg`).
  - `logger.py`: шинный логгер с принудительным `flush()` после каждой записи, ротацией 2 МБ и хелперами `log_info`, `log_warn`, `log_error`, `log_tg`, `log_cmd`, `log_quick`.
  - `memory.py`: SQLite FTS5 + BM25 + 3 ячейки + `global_memory.json` + совместимые алиасы `load_memory` / `load_global_memory`.
  - `quick_router.py`, `prompts.py`, `telegram_web.py`, `module_manager.py`, `settings.py`, `tts.py`, `tts_cache.py`, `reaction_sounds.py`, `event_bus.py`, `mock_client.py`.
- **Модули (`modules/`):**
  - `api_llm.py`: OpenAI-совместимый API / Ollama / LM Studio, отдельная Vision-модель, опциональный **Native OpenAI Tool Calling (`tools`)** с валидацией JSON-схем (`AURA_OPENAI_TOOLS`, `validate_tool_call`) и автоматическим откатом на текстовый режим при неподдержке `tools`, конвейер TTS API.
  - Все остальные модули 5.9.1 сохранены в полном объёме (`browser_agent.py`, `pc_control.py`, `dev_copilot.py`, `voxra_bridge.py`, `tg_remote_bot.py`, `jarvis_hud.py`, `proactive_brain.py`, `semantic_memory.py`, `agent_planner.py`, `screen_control.py`, `screen_ocr_tools.py`, `web_summarizer.py`, `whisper_handsfree.py`, `comm_hub.py`, `clipboard_sense.py`, `anomaly_monitor.py`, `doc_reader.py`, `file_manager.py`, `shell_agent.py`, `soundcloud.py`, `obsidian_sync.py`, `second_brain.py`, `timers_notes.py`, `window_control.py`, `window_watcher.py`, `global_hotkey.py`, `eye_care.py`, `idle_chat.py`, `auto_updater.py`, `desktop_shortcut.py`, `game_pingpong.py`, `game_blackjack.py`, `wedding.py`, `memology.py`, `letter_swap.py`, `scenarios.py`, `tg_files.py`, `tg_full_history.py`, `tg_voice.py`, `tg_watcher.py`, `resource_monitor.py`).
- **UI (`ui/`):**
  - `overlay.py` (декомпозированный `WaifuOverlay`), `sakura_overlay.py`, `context_menu.py`, `screen_capture.py`, `settings_window.py`, `guide_window.py`, `setup_wizard.py`, `long_text_panel.py`, `soundcloud_widget.py`, `vn_chat_box.py`.
- **Автотесты (`tests/`):**
  - `test_tags_and_router.py`, `test_command_executor.py`, `test_worker_and_system.py`, `test_api_tools.py` — 23 офлайн-теста без LLM и без GUI.

---

## 2. Золотые правила потоков и архитектуры v6.0

1. Весь PyQt6 UI — **строго** в главном потоке; из фоновых потоков — только `pyqtSignal`.
2. Весь Playwright (`DeepSeek Web`, `TelegramWebClient`, `SoundCloudWebClient`) — **строго** в потоке `BrainWorker` через очередь команд.
3. Любые новые команды/теги добавляются в `core/tag_parser.py` и `core/command_executor.py` — тогда они автоматически работают и в основном чате, и в Telegram Web.
4. Перед отправкой изменений всегда прогонять `py_compile -W error::SyntaxWarning` и `unittest discover -s tests -v`.

---

## 3. Техдолг / Бэклог на будущее (v6.0.x)

### Очистка шумовых предупреждений в офлайн-тестах (`tests/`)

1. **`ResourceWarning` (`unclosed file` / `unclosed socket` от `pygame.mixer` / SDL при импорте `VoiceEngine` в `test_worker_and_system.py`):**
   - **Причина:** импорт `core.brain_worker` тянет за собой `core.tts` → `import pygame`, а при тестировании `WorkerStateMachine` и `clean_for_tts` движок `pygame` вообще не нужен.
   - **Как сделать чисто:**
     - **Вариант А (лучший — архитектурный):** перенести `WorkerStateMachine` и `clean_for_tts` в отдельный лёгкий модуль (или сделать ленивый импорт `VoiceEngine` внутри `BrainWorker.__init__`), чтобы импорт автомата состояний вообще не трогал `pygame` и X11/SDL.
     - **Вариант Б (точечно в тесте):** в `tests/test_worker_and_system.py` замокать `core.tts` через `unittest.mock.patch.dict(sys.modules, {"pygame": MagicMock()})` до импорта `core.brain_worker`, а если `pygame` всё же инициализировался — вызывать `pygame.quit()` в `tearDownModule()`.

2. **`DeprecationWarning` от `pygame/pkgdata.py` (`pkg_resources is deprecated` в `pygame 2.6.1`) и баннер `Hello from the pygame community`:**
   - **Как сделать чисто:**
     - В `pyproject.toml` (если тесты запускаются через `pytest`) добавить секцию `filterwarnings`:
       ```toml
       [tool.pytest.ini_options]
       filterwarnings = [
           "ignore:pkg_resources is deprecated as an API:DeprecationWarning:pygame.*",
       ]
       ```
     - В `core/tts.py` перед `import pygame` выставить `os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")` (убирает баннер `Hello from the pygame community` из консоли и тестов).
     - В долгосрочной перспективе заменить зависимость `pygame` на `pygame-ce` (активно поддерживаемый форк, где `pkg_resources` уже заменён на `importlib.resources`) или на `sounddevice` / `ffplay` без SDL.

