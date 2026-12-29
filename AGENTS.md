# AGENTS.md — Техническая карта AURA 5.8 и правила работы для LLM

Этот файл предназначен для ИИ-ассистентов, продолжающих разработку **AURA** (финал 5.8 / переход к 5.9) в новом чате.

## 1. Единый источник версии
- Версия задаётся в одном месте: `config.py` → `APP_VERSION = "5.8"`.
- `main.py`, `modules/auto_updater.py`, `modules/desktop_shortcut.py`, `ui/setup_wizard.py`, `ui/settings_window.py` и `ui/guide_window.py` импортируют `APP_VERSION` напрямую из `config.py`.

## 2. Ключевая архитектура AURA 5.8
- **Ядро LLM (`core/`):**
  - `deepseek_client.py` (возвращает чистый текст без опечаток для корректной озвучки TTS), `mock_client.py` (`python main.py --mock`).
  - `memory.py` (SQLite FTS5 + BM25 + 3 независимые ячейки + `global_memory.json`), `module_manager.py` (валидация `MODULE_META` без падений, `.py` и папки `modules/custom/`).
  - `prompts.py`, `quick_router.py`, `reaction_sounds.py` (звуки смеха и «ня» из `assets/reactions/`), `system_control.py` (mpv IPC pause без писка, живая громкость), `telegram_web.py` (антибан-печать при серийной отправке, скролл истории, `poll_unread_chats`), `event_bus.py`, `tts.py`, `tts_cache.py`.
- **Модули (`modules/`):**
  - `api_llm.py`, `auto_updater.py`, `desktop_shortcut.py` (ярлык Win/Linux с квадратной иконкой из `neko.png`), `eye_care.py`.
  - `file_manager.py` (`FILE_READ`, `DIR_CREATE`, `FILE_WRITE`, `FILE_REPLACE`, `FILE_MOVE`, `SELF_MOD_REQUEST`).
  - `game_blackjack.py` (2D-стол 21: замедленный полёт карт, пошаговая раздача и раскрытие карт дилера, `PinkComboBox`, розовые кнопки), `game_pingpong.py` (опциональный блюр фона).
  - `global_hotkey.py` (5 хоткеев с индивидуальным вкл/выкл через тумблеры в Настройках).
  - `idle_chat.py`, `letter_swap.py` (опечатки при печати: выкл по умолчанию, базовый шанс 20%, применяется только к тексту в UI — TTS всегда озвучивает чистый текст).
  - `memology.py` (частота + свои мемы), `obsidian_sync.py` (3 режима), `resource_monitor.py` (WinAPI + psutil), `scenarios.py` (мгновенный ответ или задание Ауре), `screen_control.py`, `second_brain.py` (вкл по умолчанию), `soundcloud.py`, `tg_files.py`, `tg_full_history.py`, `tg_voice.py`, `tg_watcher.py`, `timers_notes.py`, `voice_input.py`, `wedding.py`, `window_control.py` (вкл «закрой все окна»), `window_watcher.py` (тихий режим в IDE/играх + ленивый контекст).
- **Интерфейс (`ui/`):**
  - `overlay.py`: 4 скина (`vn_pixel`, `neko_pixel`, `cyber_mono`, `classic`), `_PixelChatShell` (1-в-1 пиксельная рамка с баблом через `draw_themed_box_frame`), встроенный `SoundCloudWidget` (включён по умолчанию, плавно растворяется при выходе), `SakuraPetalsOverlay` (объединённая геометрия всех мониторов + `X11BypassWindowManagerHint` на Linux, спаун строго из бабла, настройки количества/разлёта/ветра), смех при ПКМ → «Показать сердечко», `_kill_leftover_children()` через `psutil` + `os._exit(0)` для чистого освобождения терминала.
  - `vn_chat_box.py`: `draw_themed_box_frame()`, независимый `NameBadgeWidget` (лампочка + имя), плавный 60 FPS аудио-эквалайзер.
  - `setup_wizard.py`: `CollapsibleSubBlock` (без `adjustSize()`, ползунки не прыгают), `PinkComboBox` + `_PixelComboListView` (1-в-1 стиль `vn_pixel` с плавной выпирающей подсветкой), `PinkParticleSlider` (таймер частиц только при активности), `PinkHoverNavButton` (крупная розовая подсветка), `install_global_button_hover(app)` (глобальный hover-эффект кнопок).
  - `settings_window.py` и `guide_window.py`: крупные белые заголовки (`36px`/`38px`), динамические вкладки модулей, история последних 15 фраз.
- **Утилиты:** `install.py` (кроссплатформенный установщик), `aura_sync_gui.py` + `sync_map.json` (локальный переносчик файлов из Загрузок, алиас `pop`).

## 3. Критичные правила
- Всегда проверять все изменённые `.py` файлы через `py_compile` перед выдачей.
- Не присылать bash-скрипт деплоя по умолчанию — пользователь использует `aura_sync_gui.py` (алиас `pop`). Выдавать полные готовые файлы (и обновлённый `sync_map.json`, если добавлены новые файлы).
- Кроссплатформенность Linux (X11/Wayland) + Windows 10/11 (`CREATE_NO_WINDOW`, `_open_file_native`, `app.setQuitOnLastWindowClosed(False)`).
- В PyQt6 для слотов сигнала `destroyed` использовать `functools.partial`, а не `lambda` с default-аргументами (иначе возможен `TypeError` при удалении виджетов).

## 4. Стандарты UI/UX (соблюдать всегда!)
- **Плавные переходы везде:** любые зависимые настройки скрываются и появляются плавно через `CollapsibleSubBlock`, без резкого `.setVisible()` и без дрожания.
- **Никакого «колхоза» из стандартного Qt:** везде использовать `PinkComboBox`, `PinkParticleSlider`, `MacToggleSwitch`, `PinkHoverNavButton` и яркие розовые кнопки.
- **Единый пиксельный стиль оверлея:** диалоговое окно и объединённая панель ввода + SoundCloud рисуются одной функцией `draw_themed_box_frame`.
- **Стабильность спрайта:** `NameBadgeWidget` — отдельный виджет поверх `PixelDialogueBox`; спрайт и бабл лежат в `QVBoxLayout(spacing=0)`.
- **Масштабирование без обрезки текста:** при изменении `sprite_scale` (`0.75..1.5`) пропорционально масштабируются шрифты, кнопки и отступы.
