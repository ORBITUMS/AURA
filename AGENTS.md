# AGENTS.md — Техническая карта AURA 5.6 и правила работы для LLM

Этот файл предназначен для ИИ-ассистентов, продолжающих разработку **AURA 5.6** в новом чате. Прочитайте его целиком перед правкой кода — здесь собраны актуальная архитектура, карта версий, протокол тегов, стиль автора и критичные ограничения.

---

## 1. Карта версий (где в проекте прописана версия)

При повышении версии (например, `5.6` → `5.7`) проверяйте все точки ниже:

### Автоматически подхватываются из `config.py` (`APP_VERSION`)
1. `config.py` (строка 5) — **главный источник истины:** `APP_VERSION = "5.6"`.
2. `main.py` — `app.setApplicationVersion(APP_VERSION)`.
3. `ui/setup_wizard.py` — заголовок окна, бейдж `ШАГ 1 ИЗ 5 • AURA {APP_VERSION}`, приветствие и кнопка `Запустить AURA {APP_VERSION} ♡`.
4. `ui/settings_window.py` — заголовок окна, бренд в сайдбаре `AURA {APP_VERSION}`, статус на вкладке «Автообновление».
5. `ui/guide_window.py` — заголовок окна и бренд в сайдбаре `Инструкция {APP_VERSION}`.

### Прописаны вручную (нужно обновлять при смене версии)
| Файл | Где именно | Текущее значение |
| :--- | :--- | :--- |
| `config.py` | строка 5 (`APP_VERSION`) | `"5.6"` |
| `main.py` | строка 11 (`SetCurrentProcessExplicitAppUserModelID`) | `"ApexNightshot.AURA.5.6"` |
| `modules/auto_updater.py` | строки 79 и 115 (`User-Agent`) | `"AURA-Updater/5.6"` |
| `core/module_manager.py` | строка 1 (docstring) | `AURA 5.6` |
| `core/prompts.py` | строка 1 (docstring) | `AURA 5.6` |
| `ui/setup_wizard.py` | строка 1 и docstring `SetupWizard` | `AURA 5.6` |
| `ui/settings_window.py` | строка 1 и docstring `SettingsWindow` | `AURA 5.6` |
| `ui/guide_window.py` | строка 1 (docstring) | `AURA 5.6` |
| `README.md` | заголовок, бейдж `version`, тестовый `print` в командах установки | `5.6` |
| `AGENTS.md` | заголовок и первый абзац | `5.6` |

---

## 2. Тематика, эстетика и стиль автора

- **Концепция проекта:** кроссплатформенный (Ubuntu 24.04 Linux + Windows 10/11) локальный аниме-оверлей поверх всех окон с живым, нежным и игривым характером (с пасхалками вроде `..выкл` и модулем «Свадьба ♡»), но на серьёзной модульной инженерной базе. Без платных LLM API — работает через постоянную сессию DeepSeek Web (Patchright/Playwright) и локальный TTS/RVC.
- **Визуальный стиль UI:**
  - Окна настроек, мастера и инструкций — строгий тёмный **macOS-стиль** (карточки `#2C2C2E`, фон `#1C1C1E`, анимированные зелёные тумблеры `MacToggleSwitch`, акцент `#0A84FF` / розовый `#FF6FA8`, боковой сайдбар), **строго без разноцветных «светофорных» точек сверху**.
  - Мастер первого запуска (`SetupWizard`) — широкое окно по центру экрана (`920×620`), спрайт персонажа на правом фоне с плавным кроссфейдом по шагам (`neko` → `happy` → `smug` → `search` → `love`), кастомные розовые радиокнопки, розовая шкала прогресса с частицами снизу. Главная кнопка — **«Начать настройку →»**, второстепенная серая снизу — **«Настроить автоматически»** (тоже ведёт на финальный шаг с выбором показа инструкции).
  - Сам оверлей открывается по центру экрана при первом запуске. **Во всех стилях** единая компоновка сверху вниз: **спрайт → окно её ответа (`PixelDialogueBox` с плавным появлением букв / typewriter) → окно чата (строка ввода + кнопки)**. Автоскрытие окна ответа (`20 сек`) и автоскрытие окна чата (появляется при наведении/клике) **включены по умолчанию**.
  - Поддерживается **5 стилей интерфейса** (по умолчанию **`vn_pixel`**; все ретро-стили выполнены в чёткой пиксельной ступенчатой рамке на `QPainter`):
    1. `vn_pixel` — **Пиксельный розовый VN** (по умолчанию): тёмно-сливовый фон, ступенчатая розовая рамка `#F9B5D0`, плашка `Аура ♡`.
    2. `neko_pixel` — **Пиксельный Неко (Котик)**: тёплая ягодно-персиковая пиксельная рамка, пиксельные кошачьи ушки над плашкой `Аура ฅ^•ﻌ•^ฅ`.
    3. `cyber_mono` — **Пиксельный Монохром / Терминал**: чёрно-белая ступенчатая пиксельная рамка, плашка `> Аура_`, мигающий курсор `█`.
    4. `sakura_glass` — **Нежная сакура**: полупрозрачное пастельно-розовое стекло.
    5. `classic` — **Классический тёмный (macOS)**: тёмная полупрозрачная карточка.
  - Внимание к тактильным мелочам: плавное опускание всех окон и прощальная реплика при выходе, пружинная физика бокового окна, значок таймера очереди сообщений слева от поля ввода, иконка фотоаппарата с обратным отсчётом, фильтрация `<3`/сердечек/`уиииииииии` перед озвучкой (в тексте остаются, вслух не читаются).
- **Стиль кода и документации:**
  - Самостоятельные модули: каждый файл в `modules/*.py` и `modules/custom/*.py` хранит свой словарь `MODULE_META` (название, описание, инструкция, настройки, `prompt_hint`), который `core/module_manager.py` читает через `ast.literal_eval` без исполнения файла.
  - Потокобезопасные атомарные JSON-файлы (`.tmp` + `replace()` под `Lock`) вместо тяжёлых БД.
  - Минимум лишних зависимостей: иконки и пиксельные рамки рисуются программно на `PyQt6.QPainter`.
  - `README.md` — строгий, структурированный, без воды, с конкретными командами под Linux и Windows.
  - Быстрая итеративная разработка: правки вносятся аккуратно, без переписывания того, что уже хорошо работает.
- **Формат общения с пользователем в чате:**
  - **Отдавать изменённые файлы готовыми файлами на скачивание**, а не полотнами кода в чате (длинный код вешает браузер). Если правка в 1 строку — можно просто указать файл и номер строки.
  - Перед выдачей обязательно проверять все `.py` файлы через `py_compile`.
  - Отвечать прямо и конкретно: кратко расписать, что починено/добавлено и в какую папку положить каждый файл.

---

## 3. Потоки и общая архитектура

- **UI-поток (`PyQt6`):** `main.py` → `ui/setup_wizard.py` (если `setup_completed=False`) → `ui/overlay.py` (`WaifuOverlay`) + `ui/long_text_panel.py` (`LongTextPanel`) + `ui/vn_chat_box.py` (`PixelDialogueBox`) + `ui/settings_window.py` (`SettingsWindow`) + `ui/guide_window.py` (`GuideWindow`).
- **Фоновый рабочий поток (`QThread`):** `BrainWorker` внутри `ui/overlay.py`. Все вызовы браузера (`Patchright`/`Playwright`), `DeepSeekClient`, `TelegramWebClient`, `SystemController` и `SecondBrainManager` идут строго внутри `BrainWorker` через `queue.Queue` (новые сообщения от пользователя встают в очередь с индикатором `queue_badge`).
- **Голос (TTS/RVC и STT):**
  - `VoiceEngine` (`core/tts.py`) — локальный `Silero TTS v4` + `RVC v2` + `ffmpeg`-фильтры эмоций. Перед озвучкой в `BrainWorker._speak()` текст чистится через `_clean_for_tts()` (убираются `<3`, сердечки и визг `уиииииииии`). Экспорт в файл для Telegram — через `synthesize_to_wav()` под `self._synth_lock`.
  - `VoiceInputController` (`modules/voice_input.py`) — диктовка по кнопке микрофона (до 45 сек, настраиваемая пауза) и фоновый wake-word в daemon-потоках с подавлением C-спама ALSA/JACK на Linux (`libasound.so.2`) и удержанием потока микрофона открытым внутри сессии.
- **Прочие фоновые потоки:** `GlobalHotkeyController` (WinAPI на Windows / `pynput` на Linux), проверка/скачивание ZIP-обновлений в `SettingsWindow`, локальные QTimer-ы (таймеры, 20-20-20, бездействие, наблюдение, стрим, пинг заметок).
- **Хранилища (`browser_profile/`):** `settings.json`, `memory.json`, `memory_old.json`, `notes.json`, `timers.json`, `last_chat_url.txt`.

---

## 4. Карта файлов проекта (где что править)

| Файл | Ответственность |
| :--- | :--- |
| `main.py` | Точка входа, `QT_QPA_PLATFORM=xcb` (Linux), `SetCurrentProcessExplicitAppUserModelID("ApexNightshot.AURA.5.6")` (Windows), `app.setQuitOnLastWindowClosed(False)`, круглая иконка, `SetupWizard` при первом старте, `SIGINT`. |
| `config.py` | `APP_VERSION = "5.6"`, пути (`BASE_DIR`, `USER_MODULES_DIR`, `browser_profile/*`), `CREDITS_COMPANIES = ("Apex", "Nightshot")`, `ACCESS_MODE_DEFAULT`, `WEDDING_DEFAULT_PET_NAME`, `GOOGLE_AI_SEARCH_URL`, `VALID_EMOTIONS` (14 эмоций). |
| `core/module_manager.py` | Реестр `MODULES` + авточтение `MODULE_META` из `modules/*.py` (`_merge_builtin_module_metas`) и `modules/custom/*.py` (`reload_custom_modules`). Тематика `TELEGRAM_MODULE_IDS = ("telegram", "tg_voice", "tg_files")`. Автосборка инструкций (`get_enabled_module_guides`), промптов кастомных модулей (`get_custom_module_prompts`), автодетект ПК (`detect_pc_capabilities`). |
| `core/settings.py` | `load_settings`, `update_settings`, права доступа (`get_access_mode`, `is_owner_only_mode`, `get_owner_aliases`), белый список `AGENT_SETTING_SPECS` и парсер `apply_agent_setting(key, value)` для `[SET_OPT]`. |
| `core/memory.py` | CRUD `memory.json`, `merge_facts` (Второй мозг), архивация `archive_and_reset_memory` → `memory_old.json`, `restore_last_archive`, поиск сохранённых ссылок (`find_saved_links`) и путей к файлам (`find_saved_paths`), **Memory-First** (`search_relevant_facts` по границам слов без ложных срабатываний на `//` и `..`). |
| `core/prompts.py` | Динамический `build_persona_prompt` (с блоком «Свадьба», кастомными модулями и описанием всех 14 эмоций), `build_available_commands_text`, точечные триггеры `build_context_hints`, `build_tg_chat_prompt` (с правами доступа `owner_only`/`everyone`), `build_second_brain_prompt`, локальные реплики. |
| `core/deepseek_client.py` | Сессия DeepSeek (Chromium), `_JS_READ_CLEAN_MARKDOWN`, очистка сносок и дублей эмоций, `textarea.fill()`, `[SILENT]`, многошаговые цепочки (до 5 шагов), `TG_FILE` / `TG_FILE_FIND`, `reply_in_tg_chat` с жёсткой фильтрацией прав чужих собеседников, `maybe_run_second_brain`, структурированные логи `[User]` / `[Cmd]` / `[Reply]`. |
| `core/telegram_web.py` | Telegram Web K: поиск по `.peer-title`, чтение DOM (лимит 30) с определением хозяина (`_is_owner_sender`), отправка текста, `send_inline_query` (`@gif/@pic/@vid/@sticker/@wiki`), `send_audio_file` (MP3), `send_file` (любой файл до 50 МБ через Drag & Drop / скрепку с проверкой доставки по `data-mid`). |
| `core/system_control.py` | Локальная музыка (`ffplay`), YouTube и SoundCloud через пайп `yt-dlp -o -` → `mpv`/`ffplay`, очередь SoundCloud до 25 треков (автоочистка запроса, автоплей следующего трека, `music_next`/`music_prev`, приоритет HTTP/MP3 от белого шума и защита от 3 быстрых сбоев), живая громкость (`mpv` IPC + `pactl`), Google AI Mode (`google_search`), `open_url`, `open_file`, VS Code. |
| `core/tts.py` | `VoiceEngine`: `Silero TTS v4`, `RVC v2` (`rmvpe.pt` в корне), `ffmpeg`-фильтры эмоций, `synthesize_to_wav()`. |
| `modules/wedding.py` | Модуль «Свадьба ♡»: одноразовая кнопка предложения в ПКМ, статус `wedding_married`, ласковое обращение `wedding_pet_name`, промпт-блок `build_wedding_prompt_block()`. |
| `modules/tg_voice.py` | Синтез MP3 текущим голосом `VoiceEngine.synthesize_to_wav()` + `ffmpeg` для Telegram. |
| `modules/tg_files.py` | Поиск файлов на ПК по примерному описанию (`search_files_on_pc`, `format_candidates_for_llm`) для отправки в Telegram. |
| `modules/global_hotkey.py` | `GlobalHotkeyController`: глобальный хоткей скрытия/показа оверлея (по умолчанию `Alt+A`, WinAPI на Windows / `pynput` на Linux). |
| `modules/auto_updater.py` | Проверка последнего коммита `ORBITUMS/AURA` (`main`) и обновление проекта из ZIP с защитой личных папок (`browser_profile/`, `assets/rvc/`, `assets/music/`, `assets/models/`, `modules/custom/`, `.venv/`, `rmvpe.pt`). |
| `modules/eye_care.py` | `EyeCareTracker`: локальный таймер 20-20-20 (работа → 20 сек отдыха → завершение) со спрайтами `sleepy`/`idea` и определением активного окна. |
| `modules/timers_notes.py` | Парсинг времени, локальные таймеры без LLM (`poll_due_timers`), заметки (`notes.json`). |
| `modules/idle_chat.py` | `IdleChatTracker`: случайная реплика при бездействии (по умолчанию 10 мин, макс. 2 за AFK). |
| `modules/resource_monitor.py` | `ResourceMonitor`: CPU/RAM дерева процессов (`psutil` / `/proc/self/status`) и GPU (`nvidia-smi` / Linux `drm` sysfs). |
| `modules/soundcloud.py` | Поиск треков SoundCloud (фильтрация `api.soundcloud.com`, резервный HTML-поиск). |
| `modules/screen_control.py` | Координатная сетка `A1..L8`, клики/ввод: `ydotool` на Wayland, `pyautogui` + авто `xhost +local:` на X11/Windows. |
| `modules/voice_input.py` | `VoiceInputController`: диктовка до 45 сек, фоновый `start_wake_word` с удержанием микрофона, подавление спама ALSA/JACK и диагностика ошибок микрофона. |
| `modules/second_brain.py` | `SecondBrainManager`: 2-я вкладка DeepSeek раз в 50/75/100 ответов, парсинг `===SUMMARY===` / `===NEW_FACTS===`, перенос фактов в `memory.json`. |
| `modules/api_llm.py` | Заглушка базового модуля (своя LLM + свой Voice API). |
| `modules/tiktok_pro.py` | Заглушка платного модуля «Вести TikTok». |
| `modules/uno_pro.py` | Заглушка платного модуля `UNO`. |
| `ui/overlay.py` | `WaifuOverlay` и `BrainWorker`, `_clean_for_tts()`, 4 стиля (`vn_pixel` / `classic` / `sakura_glass` / `cyber_mono`), очередь запросов (`queue_badge`), хоткей, 20-20-20, панель ошибок, `_factory_reset()`, плавный выход с прощанием, пошаговыми логами `[Exit] 1/4..4/4` и страховочным таймером `3.5s`. |
| `ui/settings_window.py` | Отдельное macOS-окно настроек: постоянные разделы + плавно появляющиеся вкладки для включённых модулей (включая авто-вкладки из `settings_schema` кастомных модулей), отдельная карточка «Telegram (отдельная тематика)», кнопка `+ Подключить модуль (.py)`, карточка «Сброс и отладка» («Полный сброс»). |
| `ui/setup_wizard.py` | Широкое стартовое окно (`920×620`, по центру экрана): фоновый спрайт с кроссфейдом, розовые радиокнопки, розовая шкала с частицами, главная кнопка «Начать настройку →» и серая «Настроить автоматически» внизу (обе ведут на финальный экран с тумблером инструкции). |
| `ui/guide_window.py` | Окно инструкции (`900×660`, сайдбар `285px` без горизонтального скролла): 4 базовых раздела (включая «4. Свои модули (+)») + автоподключение тем всех включённых модулей. |
| `ui/long_text_panel.py` | Боковое окно больших ответов: пружинное следование с гистерезисом у стенок, уход вниз при закрытии, широкий ползунок `12px`. |
| `ui/vn_chat_box.py` | Универсальное окно ответа прямо под персонажем (`PixelDialogueBox`): 3 пиксельных стиля (`vn_pixel`, `neko_pixel`, `cyber_mono`) + `sakura_glass` и `classic`, плавное появление букв (typewriter), отрисовка на `QPainter`. |

---

## 5. Протокол тегов модели

Все команды ставятся в конце ответа и вырезаются перед показом (`_RE_CLEAN_TAGS`):

- **Эмоция (строго одна в начале; дубли в середине вырезаются):** `[NEUTRAL]`, `[HAPPY]`, `[SHY]`, `[ANGRY]`, `[LOVE]`, `[SAD]`, `[SURPRISED]`, `[WINK]`, `[EXPLAIN]`, `[IDEA]`, `[NEKO]`, `[SEARCH]`, `[SLEEPY]`, `[SMUG]`.
- **Тихое выполнение:** `[SILENT]` + команда (ничего не выводит и не озвучивает пользователю).
- **Память:** `[MEM_ADD: факт]`, `[MEM_EDIT: # | текст]`, `[MEM_DEL: #]`.
- **Настройки:** `[SET_OPT: ключ | значение]` (`core/settings.py:AGENT_SETTING_SPECS` + `module_<id>`).
- **Таймеры и заметки:** `[TIMER_SET: время | название]`, `[NOTE_ADD: дело]`, `[NOTE_DONE: #]`, `[NOTE_DEL: #]`, `[NOTE_LIST]`.
- **Telegram:** `[TG_READ: ИмяЧата | кол-во]`, `[TG_SEND: ИмяЧата | текст]`, `[TG_CHAT_START: ИмяЧата | мин]`, `[TG_SAY: текст]`, `[TG_VOICE: ИмяЧата | текст]`, `[TG_VOICE_SAY: текст]`, `[TG_FILE_FIND: запрос]`, `[TG_FILE: ИмяЧата | путь_или_описание]`, `[TG_INLINE: @gif/@pic/@vid/@sticker/@wiki запрос]`, `[SKIP]`.
- **Системные (`[SYS_CMD: ...]`):** `google_search | запрос`, `open_url | URL`, `open_file | путь_или_имя`, `look_screen`, `screen_grid`, `mouse_click | E4`, `mouse_double | E4`, `mouse_right | E4`, `type_text | текст`, `key_press | ctrl+c`, `yt_play | запрос`, `sc_play | запрос` (или `sc_play | жанр | 15`), `music_play/pause/next/prev/stop`, `open_vscode`, `tg_chat_stop`, `app_exit`, `next` / `next | задача`.

---

## 6. Критичные правила разработки (не ломать!)

1. **Кроссплатформенность (Linux + Windows):**
   - В `subprocess` на Windows всегда передавать `creationflags=subprocess.CREATE_NO_WINDOW`.
   - Открытие файлов/папок — только через `_open_file_native()` (`os.startfile` / `xdg-open`).
   - `QT_QPA_PLATFORM=xcb` ставить только при `sys.platform.startswith("linux")`.
2. **Стабильность PyQt6-оверлея и выхода:**
   - В `main.py` обязательно `app.setQuitOnLastWindowClosed(False)` — иначе закрытие любого диалога закроет `Qt.Tool`-оверлей.
   - В не-VN темах (`classic`, `sakura_glass`, `cyber_mono`) баббл живёт в фиксированном `_bubble_slot` — не вызывать `adjustSize()`/`move()` при смене текста (иначе окно дёргается на Windows).
   - В теме `vn_pixel` верхний `_bubble_slot` и `bot_scroll` полностью скрыты (включая `_fade_in_bubble`).
   - На Windows не вешать `QGraphicsOpacityEffect` на `QScrollArea` поверх `WA_TranslucentBackground`.
   - При выходе (`_on_quit`) обязательно вызывать `self.worker.cancel_current()` и держать daemon-таймер страховки `os._exit(0)`, иначе зависший запрос DeepSeek/Chromium не даст процессу закрыться.
3. **DeepSeek, память и безопасность:**
   - В `_human_type` всегда использовать `textarea.fill()` (не `press_sequentially`), чтобы `\n` не отправлял время отдельным сообщением.
   - Сброс чата (`reset_memory(archive_facts=False)`) стирает **только** чат DeepSeek; `memory.json` архивируется в `memory_old.json` только по отдельной кнопке; «Полный сброс» удаляет все JSON/URL, но **никогда** не трогает профиль Chromium (`browser_profile/`).
   - В `search_relevant_facts()` запрещено матчить подстроки внутри слов и подмешивать инструкции `//`/`..` без явного `//`, `..` или слова «команд» в запросе.
   - При прикреплённом скриншоте (`has_image=True`) не слать триггер `look_screen`.
   - Чужим собеседникам в Telegram жёстко запрещены системные команды из `_STRANGER_BLOCKED_ACTIONS` (включая `app_exit`, `open_file`, управление мышью и отправку файлов с ПК).
4. **Добавление нового самостоятельного модуля:**
   1. Создать `modules/<id>.py` со словарём `MODULE_META` (`id`, `title`, `description`, `category`, `default_enabled`, `guide_title`, `guide_body`, опционально `prompt_hint` и `settings`).
   2. `core/module_manager.py` подхватит его автоматически (для фоллбэка можно продублировать `ModuleSpec` в `MODULES`).
   3. Если модуль добавляет теги для LLM — прописать команды/триггеры в `core/prompts.py` и обработчик в `core/deepseek_client.py`.
   4. Если нужны кастомные виджеты настроек — добавить вкладку в `ui/settings_window.py` (простые настройки из `MODULE_META["settings"]` для кастомных модулей рисуются автоматически).
