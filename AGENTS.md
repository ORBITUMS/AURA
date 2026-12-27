# AGENTS.md — Техническая карта AURA 5.0 для LLM

Этот файл предназначен для ИИ-ассистентов, редактирующих кодовую базу **AURA 5.0**. Перед изменением файлов сверьтесь со структурой, контрактами тегов и ограничениями ниже.

## 1. Общая архитектура и потоки

- **UI-поток (`PyQt6`):** `main.py` → `ui/setup_wizard.py` (если `setup_completed=False`) → `ui/overlay.py` (`WaifuOverlay`) + `ui/long_text_panel.py` (`LongTextPanel`).
- **Фоновый рабочий поток (`QThread`):** `BrainWorker` внутри `ui/overlay.py`. Все вызовы браузера (`Patchright`/`Playwright`), `DeepSeekClient`, `TelegramWebClient`, `SystemController` и `SecondBrainManager` выполняются строго внутри `BrainWorker` через `queue.Queue`.
- **Потокобезопасные хранилища:** `browser_profile/settings.json`, `memory.json`, `memory_old.json`, `notes.json`, `timers.json` — чтение/запись атомарно через `.tmp` под `threading.Lock()`.
- **Голос:** `VoiceEngine` (`core/tts.py`) синтезирует и воспроизводит аудио в собственных daemon-потоках (`producer`/`player`). `VoiceInputController` (`modules/voice_input.py`) слушает микрофон в daemon-потоках и шлёт результаты в `WaifuOverlay` через Qt-сигналы (`_stt_result_sig`, `_wake_only_sig`).

## 2. Карта файлов (где что править)

| Файл | Ответственность |
| :--- | :--- |
| `main.py` | Точка входа, `QT_QPA_PLATFORM=xcb` только на Linux, запуск `SetupWizard` при первом старте, `SIGINT`. |
| `config.py` | Все пути (`BASE_DIR`, `MEMORY_FILE`, `MEMORY_OLD_FILE`, `NOTES_FILE`, `TIMERS_FILE`), дефолтные константы, `VALID_EMOTIONS` (включая `"explain"`). |
| `core/module_manager.py` | Реестр `MODULES` (`base` взаимоисключающие: `deepseek_web`/`api_llm`; `extra`: 9 модулей; `paid`: `uno_pro`), автодетект программ ПК (`detect_pc_capabilities`), имя помощницы (`get_assistant_name`). |
| `core/settings.py` | `load_settings`, `update_settings`, белый список `AGENT_SETTING_SPECS` и парсер `apply_agent_setting(key, value)` для `[SET_OPT]`. |
| `core/memory.py` | CRUD по `memory.json`, `merge_facts` (для Второго мозга), `archive_and_reset_memory` (архив в `memory_old.json`), `restore_last_archive`. |
| `core/prompts.py` | `build_persona_prompt`, `build_available_commands_text`, `build_context_hints` (триггеры по словам), `build_tg_chat_prompt`, `build_second_brain_prompt`, локальные реплики `TIMER_DONE_PHRASES` и `IDLE_PHRASES`. |
| `core/deepseek_client.py` | Сессия DeepSeek (Chromium), парсеры всех тегов, многошаговая цепочка (до 4 шагов), `reply_in_tg_chat`, `comment_screen`, `ping_notes`, `maybe_run_second_brain`. |
| `core/telegram_web.py` | Автоматизация Telegram Web K: поиск по `.peer-title`, чтение DOM (лимит 30), отправка, `send_inline_query` (`@gif`, `@pic`, `@vid`, `@sticker`, `@wiki`). |
| `core/system_control.py` | Локальная музыка (`ffplay`), YouTube (`browser` / `ffplay` / `mpv`), SoundCloud (`sc_play`), VS Code, кроссплатформенная пауза (`SIGSTOP`/`NtSuspendProcess`) и медиа-клавиши. |
| `core/tts.py` | `Silero TTS v4`, `RVC v2` (`infer_rvc_python`, поиск `rmvpe.pt` в `BASE_DIR`), `ffmpeg`-фильтры эмоций. |
| `modules/timers_notes.py` | Парсинг длительности, `add_timer`, `poll_due_timers` (без LLM), CRUD заметок (`notes.json`). |
| `modules/idle_chat.py` | `IdleChatTracker`: таймер бездействия (по умолчанию 10 мин, макс. 2 реплики за AFK). |
| `modules/resource_monitor.py` | `ResourceMonitor`: CPU/RAM процесса + дочерних процессов (`psutil` / `/proc/self/status`) и GPU (`nvidia-smi` / Linux `drm` sysfs). |
| `modules/soundcloud.py` | Поиск треков и потоков SoundCloud через `yt-dlp scsearch1:`. |
| `modules/screen_control.py` | `ScreenController`: отрисовка сетки `A1..L8` через `PyQt6.QPainter`, клики/ввод через `pyautogui`. |
| `modules/voice_input.py` | `VoiceInputController`: разовое распознавание (`listen_once`) и фоновый `start_wake_word` по текущему имени. |
| `modules/second_brain.py` | `SecondBrainManager`: буфер диалога, открытие 2-й вкладки DeepSeek раз в 50/75/100 ответов, парсинг `===SUMMARY===` / `===NEW_FACTS===`. |
| `modules/api_llm.py` | Заглушка альтернативного базового модуля (своя LLM + свой Voice API). |
| `modules/uno_pro.py` | Заглушка платного модуля `UNO`. |
| `ui/overlay.py` | Основное окно `WaifuOverlay`, `BrainWorker`, таймеры модулей, контекстное меню настроек. |
| `ui/setup_wizard.py` | Диалог первого запуска и перенастройки (имя, ПК-инструменты, модули, титры `Apex • Nightshot`). |
| `ui/long_text_panel.py` | Боковое окно (слева/справа) для ответов с `[EXPLAIN]` или длиной `>= LONG_TEXT_THRESHOLD`. |

## 3. Протокол тегов модели

Все команды ставятся в конце ответа модели и вырезаются перед показом пользователю (`_RE_CLEAN_TAGS`):

- **Эмоция (в начале ответа):** `[NEUTRAL]`, `[HAPPY]`, `[SHY]`, `[ANGRY]`, `[LOVE]`, `[SAD]`, `[SURPRISED]`, `[WINK]`, `[EXPLAIN]`.
- **Память:** `[MEM_ADD: факт]`, `[MEM_EDIT: # | текст]`, `[MEM_DEL: #]`.
- **Настройки:** `[SET_OPT: ключ | значение]` (ключи в `core/settings.py:AGENT_SETTING_SPECS` + `module_<id>`).
- **Таймеры и заметки:** `[TIMER_SET: время | название]`, `[NOTE_ADD: дело]`, `[NOTE_DONE: #]`, `[NOTE_DEL: #]`, `[NOTE_LIST]`.
- **Telegram:** `[TG_READ: Чат | кол-во]`, `[TG_SEND: Чат | текст]`, `[TG_CHAT_START: Чат | мин]`, `[TG_SAY: текст]` (основной способ ответа в режиме общения), `[TG_INLINE: @gif/@pic/@vid/@sticker/@wiki запрос]`, `[SKIP]`.
- **Системные (`[SYS_CMD: ...]`):** `look_screen`, `screen_grid`, `mouse_click | E4`, `mouse_double | E4`, `mouse_right | E4`, `type_text | текст`, `key_press | ctrl+c`, `yt_play | запрос`, `sc_play | запрос`, `music_play/pause/next/prev/stop`, `open_vscode`, `tg_chat_stop`, `app_exit`, `next` / `next | задача`.

## 4. Критичные правила разработки (не ломать!)

1. **Кроссплатформенность (Linux + Windows):**
   - Все вызовы `subprocess` на Windows обязаны передавать `creationflags=subprocess.CREATE_NO_WINDOW`.
   - Никаких `xdg-open` без проверки ОС — использовать `_open_file_native()` / `os.startfile`.
   - `QT_QPA_PLATFORM=xcb` ставить только при `sys.platform.startswith("linux")`.
2. **Стабильность прозрачного окна на Windows (`ui/overlay.py`):**
   - Верхний баббл живёт в фиксированном по высоте `_bubble_slot` (`_BUBBLE_SLOT_HEIGHT`) и прижат к низу — **не вызывать `adjustSize()` / `move()` при смене текста**, иначе окно дёргается.
   - На Windows не вешать `QGraphicsOpacityEffect` на `QScrollArea` поверх `WA_TranslucentBackground` (вызывает моргание DWM).
   - Спрайты масштабируются один раз при загрузке в `self._scaled_sprites`.
3. **Добавление нового модуля:**
   1. Создать файл в `modules/<id>.py`.
   2. Зарегистрировать `ModuleSpec` в `core/module_manager.py:MODULES`.
   3. Добавить описание команд и триггеры в `core/prompts.py` под условием `if is_module_enabled("<id>")`.
   4. Подключить исполнение в `core/deepseek_client.py` и UI/таймеры в `ui/overlay.py`.
