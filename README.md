<div align="center">

# AURA 5.7

**Cross-Platform Modular Desktop AI Overlay, Vision, Automation & Local Voice Pipeline**

![Version](https://img.shields.io/badge/version-5.7-111111?style=flat-square)
![Platform](https://img.shields.io/badge/platform-Linux%20%7C%20Windows-111111?style=flat-square)
![Python](https://img.shields.io/badge/python-3.12+-111111?style=flat-square)
![UI](https://img.shields.io/badge/UI-PyQt6-111111?style=flat-square)
![Automation](https://img.shields.io/badge/engine-Patchright%20%2F%20DeepSeek-111111?style=flat-square)
![TTS](https://img.shields.io/badge/audio-Silero%20%2B%20RVC%20v2-111111?style=flat-square)

</div>

---

## Обзор

**AURA 5.7** — кроссплатформенный (Linux и Windows) модульный аниме-оверлей поверх всех окон. Объединяет веб-автоматизацию DeepSeek (без платных API-ключей), компьютерное зрение, управление мышью по координатной сетке, автоматизацию Telegram Web (текст, голосовые MP3, отправка файлов с ПК, inline-боты и разграничение прав доступа), поиск в Google AI Mode, непрерывное воспроизведение музыки (локальные файлы, YouTube, SoundCloud с очередью до 25 треков), локальные таймеры/заметки и заботу о глазах 20-20-20, глобальный хоткей скрытия, автообновление из GitHub (ZIP), систему самостоятельных пользовательских модулей (`MODULE_META`), долгосрочную память Memory-First, «Второй мозг» и офлайн-озвучку `Silero TTS v4 + RVC v2`.

---

## Ключевые возможности AURA 5.7

- **Мастер первого запуска (`SetupWizard`)** — широкое окно по центру экрана со спрайтом на фоне (плавный кроссфейд по шагам), розовой шкалой прогресса с частицами, выбором имени, прав управления в чатах (**Только хозяин** / **Все собеседники**) и автопроверкой программ на ПК. Оба сценария (пошаговая настройка и «Настроить автоматически») ведут к финальному экрану с выбором показа инструкции.
- **Пять стилей интерфейса, плавное появление букв и плавный выход (`WaifuOverlay` + `PixelDialogueBox`)**:
  - Во всех стилях окно её ответа находится **прямо под спрайтом** с плавным посимвольным появлением текста (клик по окну мгновенно допечатывает фразу), а **чат общения (поле ввода и кнопки)** расположен прямо под окном ответа. По умолчанию включено автоскрытие окна чата (появляется при наведении или клике) и окна ответа (`20 сек`).
  - *Пиксельный розовый VN (`vn_pixel`, по умолчанию)* — пиксельная ступенчатая рамка `#F9B5D0` и плашка `Аура ♡`.
  - *Пиксельный Неко (`neko_pixel`)* — пиксельная рамка с кошачьими ушками над плашкой `Аура ฅ^•ﻌ•^ฅ`.
  - *Пиксельный Монохром / Терминал (`cyber_mono`)* — чёрно-белый пиксельный терминал с плашкой `> Аура_` и мигающим курсором `█`.
  - *Нежная сакура (`sakura_glass`)* — полупрозрачное пастельно-розовое стекло.
  - *Классический тёмный (`classic`)* — строгий тёмный стиль macOS.
  - *Большие ответы (`LongTextPanel`)* — выезжающая боковая панель с пружинной физикой и спрайтом `explain.png`.
  - *Плавное завершение* — прощальная фраза в образе, плавное опускание всех окон, пошаговые логи `[Exit] 1/4..4/4` и гарантированное закрытие процесса.
- **Самостоятельные модули (`MODULE_META`) и кнопка `+`** — каждый встроенный и пользовательский `.py`-модуль хранит название, описание, инструкцию, промпт-подсказки и схему настроек внутри себя. В **Настройки → Модули** можно подключить свой `.py` одной кнопкой — его раздел автоматически появится в **Инструкции** и **Настройках**.
- **Тематика Telegram (3 модуля) и права доступа**:
  - `Telegram Web` — чтение до 30 сообщений, командный режим общения (`[TG_SAY]`), случайные `@gif / @pic / @vid / @sticker / @wiki`. В режиме **Только хозяин** помощница игнорирует системные команды (`//выкл`, `//стоп`, `//статистика`, настройки, память) от других собеседников.
  - `Голосовые в Telegram (MP3)` — синтез речи текущим выбранным голосом (`Silero` / `RVC v2`) в MP3 и отправка в диалог.
  - `Отправка файлов в Telegram` — поиск нужного файла на ПК по примерному описанию (Рабочий стол, Документы, Загрузки, Изображения, память) и отправка в выбранный чат (доступно только хозяину).
- **Дополнительные модули:**
  - `Поиск в Google (AI Mode)` — мгновенный поиск через `udm=50` и открытие сохранённых ссылок/файлов из памяти.
  - `Свадьба ♡` — одноразовая кнопка предложения в ПКМ-меню и настраиваемый романтический режим.
  - `Глобальный хоткей скрытия` — быстрое скрытие/возврат оверлея одной комбинацией (`Alt+A` по умолчанию, меняется в настройках).
  - `Автообновление (GitHub)` — проверка свежих коммитов `ORBITUMS/AURA` (`main`) и установка ZIP-обновления в один клик без затрагивания `browser_profile/`, голосов RVC, музыки, моделей и `modules/custom/`.
  - `Забота о глазах (20-20-20)` — локальные напоминания раз в 20 минут (со спрайтами `sleepy.png` / `idea.png`, без запросов к DeepSeek) с учётом активного окна.
  - `SoundCloud` — очередь до 25 треков с автопереходом, очисткой поискового запроса, командами `следующий/предыдущий трек`, приоритетом HTTP/MP3 потоков и живой регулировкой громкости.
  - `Второй мозг`, `Режим стрима (1 мин)`, `Голосовой ввод (микрофон)`, `Отклик по имени` (с подавлением спама ALSA/JACK на Linux), `Таймеры и заметки`, `Реакция на бездействие`, `Управление мышью по экрану` (`A1..L8`), `Мониторинг ресурсов ПК`.
- **14 эмоций и чистая озвучка** — `neutral`, `happy`, `shy`, `angry`, `love`, `sad`, `surprised`, `wink`, `explain`, `idea`, `neko`, `search`, `sleepy`, `smug`; символы `<3`, сердечки и визг `уиииииииии` отображаются в тексте, но автоматически вырезаются перед TTS.
- **Сброс и отладка** — в **Настройки → Общие** доступна кнопка **«Полный сброс»**, которая очищает настройки, память, заметки и таймеры и открывает стартовое приветственное окно, сохраняя вход в DeepSeek и Telegram.

---

## Архитектура

```text
.
├── main.py                      # Точка входа, иконка окна, SetupWizard -> WaifuOverlay
├── config.py                    # APP_VERSION, пути, константы, 14 VALID_EMOTIONS
├── requirements.txt             # Зависимости Python
├── AGENTS.md                    # Техническая карта проекта, карта версий и гайд для LLM
├── core/
│   ├── module_manager.py        # Реестр модулей, авточтение MODULE_META, автопроверка ПК
│   ├── prompts.py               # Динамические промпты, триггеры, права доступа, 14 эмоций
│   ├── settings.py              # Настройки, права доступа, парсер [SET_OPT]
│   ├── memory.py                # memory.json, memory_old.json, ссылки/пути, Memory-First
│   ├── deepseek_client.py       # Ядро DeepSeek, маршрутизация команд, Второй мозг, логи
│   ├── telegram_web.py          # Telegram Web K: чтение, текст, inline-боты, MP3, файлы
│   ├── system_control.py        # ПК, музыка, YouTube/SoundCloud очередь, Google AI, файлы
│   └── tts.py                   # VoiceEngine: Silero TTS v4, RVC v2, FX, synthesize_to_wav
├── modules/
│   ├── api_llm.py               # [Базовый, заглушка] Своя LLM + свой API голоса
│   ├── wedding.py               # Романтический модуль «Свадьба ♡»
│   ├── tg_voice.py              # Синтез голосовых MP3 для Telegram текущим голосом
│   ├── tg_files.py              # Поиск и отправка файлов с ПК в Telegram
│   ├── global_hotkey.py         # Глобальный хоткей скрытия/показа (WinAPI / pynput)
│   ├── auto_updater.py          # Автообновление проекта из ZIP ветки main на GitHub
│   ├── eye_care.py              # Локальный таймер заботы о глазах 20-20-20
│   ├── second_brain.py          # Сжатие диалога во 2-й вкладке и перенос фактов в память
│   ├── voice_input.py           # Микрофон (STT до 45с) и фоновый отклик по имени
│   ├── timers_notes.py          # Локальные таймеры без LLM и список дел/заметок
│   ├── idle_chat.py             # Реакция на бездействие пользователя
│   ├── soundcloud.py            # Поиск треков SoundCloud
│   ├── screen_control.py        # Сетка A1..L8 и управление мышью (X11 / Wayland / Win)
│   ├── resource_monitor.py      # Мониторинг CPU / RAM / GPU
│   ├── tiktok_pro.py            # [Платный, заглушка] Вести TikTok
│   ├── uno_pro.py               # [Платный, заглушка] UNO
│   └── custom/                  # Пользовательские самостоятельные модули (.py)
├── ui/
│   ├── overlay.py               # Основной PyQt6-оверлей, BrainWorker, 4 темы, плавный выход
│   ├── settings_window.py       # macOS-окно настроек с динамическими вкладками и кнопкой +
│   ├── setup_wizard.py          # Мастер первого запуска с фоновым спрайтом и шкалой частиц
│   ├── guide_window.py          # Пошаговая инструкция с автоподключением модулей
│   ├── long_text_panel.py       # Боковая панель больших ответов с пружинной физикой
│   └── vn_chat_box.py           # Растягиваемый пиксельный VN-чат
├── assets/
│   ├── sprites/                 # 14 эмоций + heart.png
│   ├── rvc/                     # Локальные модели RVC v2 (.pth / .index) — не в репозитории
│   ├── music/                   # Локальные аудиофайлы — не в репозитории
│   └── models/                  # Кэш Silero (v4_ru.pt) — загружается автоматически
└── browser_profile/             # Профиль Chromium, settings.json, memory*.json, notes.json, timers.json
```

---

## Требования

- **ОС:** Linux (X11 / Wayland, протестировано на Ubuntu 24.04 LTS) или Windows 10 / 11
- **Python:** `3.12+`
- **Системные утилиты:**
  - **Общие:** `ffmpeg` (`ffplay` в `PATH`), `mpv` (рекомендуется для YouTube и SoundCloud с живой громкостью)
  - **Только Linux:** `gnome-screenshot` (или `spectacle` / `grim`), `playerctl`, `portaudio19-dev` (для микрофона), `x11-xserver-utils` (`xhost`) или `ydotool` (для кликов мышью на Wayland), `xdotool` (опционально для заголовка активного окна в 20-20-20)

---

## Установка и запуск

### Linux (Ubuntu / Debian)

```bash
git clone https://github.com/ORBITUMS/AURA.git
cd AURA

# Системные пакеты (аудио, скриншоты, микрофон, X11/Wayland клики)
sudo apt update && sudo apt install -y \
  ffmpeg mpv gnome-screenshot playerctl \
  portaudio19-dev python3-dev x11-xserver-utils ydotool xdotool

python3 -m venv .venv
source .venv/bin/activate

pip install --upgrade "pip>=24" "setuptools<=80.6.0"
pip install -r requirements.txt
pip install PyAudio pynput
pip install --force-reinstall --no-deps torch torchvision torchaudio --index-url https://download.pytorch.org/whl/cpu
patchright install chromium

# Разрешить управление мышью в текущей X11-сессии:
xhost +local: || true

python -c "print('[HAPPY] Хи-хи, все зависимости AURA 5.7 установлены — OK! <3')"
python main.py
```

> **Для кликов мышью на Ubuntu Wayland (`ydotool`):** выдайте доступ к `/dev/uinput` один раз и перезайдите в систему:
> ```bash
> sudo usermod -aG input $USER
> echo 'KERNEL=="uinput", GROUP="input", MODE="0660"' | sudo tee /etc/udev/rules.d/99-uinput.rules
> sudo udevadm control --reload-rules && sudo udevadm trigger
> # После перелогина запустить демон: ydotoold &
> ```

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

# Ставим готовый wheel pyworld-prebuilt (чтобы не требовался Microsoft Visual C++ Build Tools!)
pip install pyworld-prebuilt
pip install -r requirements.txt
pip install PyAudio
pip install --force-reinstall --no-deps torch torchvision torchaudio --index-url https://download.pytorch.org/whl/cpu
patchright install chromium

python -c "print('[HAPPY] Хи-хи, все зависимости AURA 5.7 установлены — OK! <3')"

# Запуск (с консолью или в фоне без консоли):
python main.py
# или:
pythonw main.py
```

> **Если `pip install -r requirements.txt` на Windows всё равно падает на сборке `pyworld` (ошибка `Microsoft Visual C++ 14.0 or greater is required`):**
> Установите зависимости без сборки `pyworld` из исходников (используя готовый `pyworld-prebuilt`):
> ```powershell
> pip install pyworld-prebuilt soundfile "transformers<5" av faiss-cpu librosa praat-parselmouth scipy tqdm ffmpeg-python torchcrepe torchfcpe resampy pydub einops local-attention typeguard==4.2.0
> pip install --no-deps infer_rvc_python
> pip install PyQt6 patchright yt-dlp psutil pyautogui SpeechRecognition PyAudio
> ```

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

*(Замените `/home/USER/AURA` на ваш путь к проекту. Для отключения удалите `~/.config/autostart/aura.desktop`.)*

### Windows 10 / 11 (без чёрного окна консоли)

1. Нажмите `Win + R`, введите `shell:startup` и нажмите **Enter**.
2. Создайте файл `start_aura.vbs` (укажите свой путь к папке `AURA`):

```vbscript
Set WshShell = CreateObject("WScript.Shell")
WshShell.CurrentDirectory = "C:\Path\To\AURA"
WshShell.Run """C:\Path\To\AURA\.venv\Scripts\pythonw.exe"" ""C:\Path\To\AURA\main.py""", 0, False
```

---

## Подключение голосов RVC, музыки и своих модулей

- **Голоса RVC:** положите `.pth` (и опционально `.index`) в `assets/rvc/` (открывается из **Настройки → Голос → Открыть папку голосов**). Файл `rmvpe.pt` хранится в корне проекта и скачивается автоматически при первом запуске RVC (добавьте его в `.gitignore`).
- **Локальная музыка:** положите `.mp3`, `.wav`, `.ogg`, `.flac` в `assets/music/`.
- **Свои модули:** создайте `.py`-файл со словарём `MODULE_META` (шаблон доступен в **Инструкция → 4. Свои модули (+)**) и подключите его через **Настройки → Модули → + Подключить модуль (.py)**.

---

## Управление и команды

- **ЛКМ + перетаскивание** — перемещение оверлея (позиция сохраняется автоматически).
- **ПКМ** — **Показать сердечко** (`<3`), **Сделать предложение 💍** (если включён модуль «Свадьба»), **Настройки…**, **Инструкция**, **Выход**.
- **Глобальный хоткей (`Alt+A`)** — мгновенно спрятать или вернуть оверлей и все его окна.
- **Кнопки под полем ввода:** таймер очереди сообщений (слева, при активной очереди), микрофон, глаз (мгновенный скрин), фотоаппарат (скрин с задержкой 1–10 сек).
- **Команды в чате и Telegram:** `//выкл`, `//стоп`, `//статистика`, `//стабильность`, а также естественные запросы («загугли ...», «открой свою память», «отправь Даше конспект по охране труда», «поставь таймер на 5 минут», «включи на саундклауд ambient 15 треков», «сделай звук 20», «отправь голосовое в чат ...»).

---

<div align="center">
<sub>Powered by Apex • Nightshot</sub>
</div>
