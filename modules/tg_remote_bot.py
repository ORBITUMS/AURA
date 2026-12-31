"""[Модуль] Удалённое управление и общение через Telegram-бота (AURA 5.9.1, п. 29):
- Zero-dependency long-polling через Telegram Bot API (urllib).
- Все команды на русском языке через двойной слеш //:
  //хелп, //статус, //скрин, //пауза, //файл <путь>, //выкл <мин|отмена>, //спроси <текст>.
  (Английские алиасы тоже работают для удобства.)
- Команда //хелп мгновенно выводит полный список всех команд AURA и бота БЕЗ участия LLM.
- Учитывает общий режим доступа AURA (access_mode):
  • «Только хозяин» — отвечает только на твой chat_id / user_id.
  • «Все собеседники» — можно писать ей в любой чат или группу, где добавлен бот, и она отвечает прямо туда
    (опасные команды //файл, //скрин и //выкл всегда разрешены только хозяину!)."""

import json
import mimetypes
from pathlib import Path
import threading
import time
from typing import Callable
import urllib.parse
import urllib.request
import uuid

try:
    import psutil
except ImportError:
    psutil = None

from core.module_manager import is_module_enabled
from core.settings import get_access_mode, load_settings

MODULE_META = {
    "id": "tg_remote_bot",
    "title": "Telegram-бот (удалёнка и чаты)",
    "description": "Общение с Аурой и управление ПК из любого чата/группы Telegram: //хелп, //скрин, //статус, //пауза, //файл, //выкл.",
    "category": "extra",
    "default_enabled": False,
    "guide_title": "Telegram-бот (команды // на русском и общение в чатах)",
    "guide_body": (
        "1) Создай бота у @BotFather, вставь токен и свой Telegram ID (от @userinfobot) в Настройки → Telegram-бот.\n"
        "2) Если в Настройки → Общие включён режим «Все собеседники», боту можно писать в любом чате и любой группе — "
        "Аура ответит прямо в этот же чат (команды //файл, //скрин и //выкл всегда доступны только хозяину).\n"
        "3) Команды через // (без участия ИИ):\n"
        "• //хелп — полный список вообще всех команд AURA и бота\n"
        "• //статус — CPU, RAM и заряд батареи ПК\n"
        "• //скрин — скриншот рабочего стола прямо в чат (хозяин)\n"
        "• //пауза — пауза / продолжить музыку\n"
        "• //файл <путь> — прислать файл с ПК (хозяин)\n"
        "• //выкл 30 (или //выкл отмена) — таймер выключения ПК (хозяин)\n"
        "• Любое обычное сообщение (или //спроси <текст>) — передаётся Ауре, и её ответ приходит прямо в этот чат!"
    ),
    "settings": [
        {
            "key": "tg_bot_token",
            "label": "Токен Telegram-бота (от @BotFather)",
            "type": "text",
            "default": "",
        },
        {
            "key": "tg_bot_allowed_chat_id",
            "label": "Твой Telegram User/Chat ID (хозяин)",
            "type": "text",
            "default": "",
            "hint": "Узнать у @userinfobot. Нужен для прав хозяина и защиты команд //файл, //скрин и //выкл.",
        },
    ],
}


def build_all_commands_help_text() -> str:
    """Полный справочник всех команд AURA 5.9.1 и Telegram-бота — работает локально БЕЗ LLM."""
    return (
        "=== ВСЕ КОМАНДЫ AURA 5.9.1 (без ИИ) ===\n\n"
        "1. Команды Telegram-бота (через //):\n"
        "• //хелп — этот полный список всех команд\n"
        "• //статус — загрузка CPU, RAM и заряд батареи ПК\n"
        "• //скрин — скриншот рабочего стола (хозяин)\n"
        "• //пауза — пауза / продолжить музыку\n"
        "• //файл <путь> — прислать файл с ПК в чат (хозяин)\n"
        "• //выкл <мин|отмена> — таймер выключения ПК (хозяин)\n"
        "• //спроси <текст> (или обычное сообщение) — спросить Ауру\n\n"
        "2. Музыка, SoundCloud и YouTube:\n"
        "• включи музыку / включи <трек> в ск / включи <запрос> на ютубе\n"
        "• пауза / продолжи музыку / следующий трек / предыдущий трек / выключи музыку\n"
        "• громкость <0..100> / тише / громче / закрой ютуб\n\n"
        "3. Управление ПК, Workspaces и Загрузки:\n"
        "• яркость <0..100> / переключи звук / заблокируй экран\n"
        "• выключи пк через <мин> / отмени выключение\n"
        "• режим кода / режим игры / режим фокуса\n"
        "• разбери загрузки / разбери загрузки и удали дубли\n"
        "• открой <приложение> / закрой <окно> / убей процесс\n\n"
        "4. Dev Co-Pilot, Код и Документы:\n"
        "• какие порты заняты / подними туннель на порт <номер> / останови туннель\n"
        "• ревью кода из буфера / посмотри git diff / сделай коммит и пуш\n"
        "• найди в проектах <запрос> / следи за логом <путь>\n"
        "• Drag & Drop на Ауру: PDF, DOCX, XLSX, CSV, код и картинки\n\n"
        "5. День, Память, Голос, Экран и HUD:\n"
        "• брифинг / что я делал сегодня / выгрузи итоги дня в обсидиан\n"
        "• список расписания / поставь таймер <время> <название> / загугли <запрос>\n"
        "• проверь календарь / проверь почту\n"
        "• включи голосовой звонок / выключи голосовой звонок\n"
        "• скрин области / ocr области / переведи область / переведи из буфера / переведи <текст>\n"
        "• включи hud / выключи hud / открой настройки / открой инструкцию\n"
        "• запусти пинг-понг / запусти 21 (блэкджек)"
    )


def _api_call(token: str, method: str, params: dict | None = None, timeout: float = 25.0) -> dict:
    url = f"https://api.telegram.org/bot{token}/{method}"
    data = urllib.parse.urlencode(params or {}).encode("utf-8") if params else None
    req = urllib.request.Request(url, data=data, method="POST" if data else "GET")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8", errors="replace"))


def _api_send_multipart(token: str, method: str, field_name: str, file_path: Path, chat_id: str, caption: str = "") -> bool:
    boundary = f"----AuraBoundary{uuid.uuid4().hex}"
    mime = mimetypes.guess_type(str(file_path))[0] or "application/octet-stream"
    parts: list[bytes] = []

    def _add_field(k: str, v: str) -> None:
        parts.append(
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"{k}\"\r\n\r\n{v}\r\n".encode("utf-8")
        )

    _add_field("chat_id", str(chat_id))
    if caption:
        _add_field("caption", caption[:900])

    file_bytes = file_path.read_bytes()
    parts.append(
        f"--{boundary}\r\nContent-Disposition: form-data; name=\"{field_name}\"; filename=\"{file_path.name}\"\r\n"
        f"Content-Type: {mime}\r\n\r\n".encode("utf-8")
    )
    parts.append(file_bytes)
    parts.append(f"\r\n--{boundary}--\r\n".encode("utf-8"))

    body = b"".join(parts)
    url = f"https://api.telegram.org/bot{token}/{method}"
    req = urllib.request.Request(
        url,
        data=body,
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=30.0) as resp:
            return 200 <= resp.status < 300
    except Exception as e:
        print(f"[TGRemoteBot] Ошибка отправки файла ({method}): {e}")
        return False


class TelegramRemoteBot:
    """Фоновый long-polling бот для удалённого управления ПК и общения с Аурой в любых чатах/группах."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._stop_ev = threading.Event()
        self._thread: threading.Thread | None = None
        self._offset = 0
        self._token = ""
        self._pending_reply_chats: list[str] = []
        self._capture_screen_cb: Callable[[], Path | None] | None = None
        self._ask_aura_cb: Callable[[str], None] | None = None
        self._sys_cmd_cb: Callable[[str], None] | None = None

    def configure_callbacks(
        self,
        capture_screen_cb: Callable[[], Path | None] | None = None,
        ask_aura_cb: Callable[[str], None] | None = None,
        sys_cmd_cb: Callable[[str], None] | None = None,
    ) -> None:
        self._capture_screen_cb = capture_screen_cb
        self._ask_aura_cb = ask_aura_cb
        self._sys_cmd_cb = sys_cmd_cb

    def start(self) -> bool:
        if not is_module_enabled("tg_remote_bot"):
            return False
        s = load_settings()
        token = str(s.get("tg_bot_token") or "").strip()
        allowed_id = str(s.get("tg_bot_allowed_chat_id") or "").strip()
        if not token:
            return False
        if get_access_mode() == "owner_only" and not allowed_id:
            return False

        with self._lock:
            self._token = token
            if self._thread and self._thread.is_alive():
                return True
            self._stop_ev.clear()
            self._thread = threading.Thread(target=self._poll_loop, args=(token, allowed_id), daemon=True)
            self._thread.start()
        print("[TGRemoteBot] Telegram-бот запущен.")
        return True

    def stop(self) -> None:
        self._stop_ev.set()

    def forward_aura_reply_if_waiting(self, reply_text: str) -> None:
        """Если какой-то чат Telegram ждёт ответ Ауры — отправляет её ответ прямо туда!"""
        with self._lock:
            if not self._pending_reply_chats or not self._token:
                return
            chat_id = self._pending_reply_chats.pop(0)
            token = self._token
        clean = (reply_text or "").strip()
        if clean:
            threading.Thread(target=self._send_text, args=(token, chat_id, clean), daemon=True).start()

    def _send_text(self, token: str, chat_id: str, text: str) -> None:
        try:
            _api_call(token, "sendMessage", {"chat_id": chat_id, "text": text[:3900]}, timeout=10.0)
        except Exception as e:
            print(f"[TGRemoteBot] sendMessage ошибка: {e}")

    def _handle_command(self, token: str, chat_id: str, sender_name: str, is_owner: bool, text: str) -> None:
        raw = (text or "").strip()
        if not raw:
            return
        parts = raw.split(None, 1)
        head = parts[0].lower().split("@", 1)[0]
        arg = parts[1].strip() if len(parts) > 1 else ""

        cmd = ""
        if head.startswith("//"):
            cmd = head[2:]
        elif head.startswith("/"):
            cmd = head[1:]

        if cmd in ("хелп", "помощь", "команды", "старт", "start", "help"):
            self._send_text(token, chat_id, build_all_commands_help_text())
            return

        if cmd in ("статус", "status"):
            if psutil is None:
                self._send_text(token, chat_id, "psutil не установлен.")
                return
            cpu = psutil.cpu_percent(interval=0.2)
            ram = psutil.virtual_memory()
            bat = psutil.sensors_battery()
            bat_s = f"\nБатарея: {bat.percent:.0f}% ({'зарядка' if bat.power_plugged else 'от батареи'})" if bat else ""
            self._send_text(
                token,
                chat_id,
                f"ПК активен:\nCPU: {cpu:.0f}%\nRAM: {ram.percent:.0f}% ({ram.used // (1024**2)} / {ram.total // (1024**2)} МБ){bat_s}",
            )
            return

        if cmd in ("скрин", "скриншот", "screen", "скрин2", "скриншот2", "screen2"):
            if not is_owner:
                self._send_text(token, chat_id, "Скриншот рабочего стола доступен только хозяину ♡")
                return
            if not self._capture_screen_cb:
                self._send_text(token, chat_id, "Захват экрана недоступен.")
                return
            with_aura = cmd.endswith("2")
            self._send_text(token, chat_id, "Делаю скриншот вместе со мной…" if with_aura else "Делаю скриншот…")
            try:
                path = self._capture_screen_cb(not with_aura)
            except TypeError:
                path = self._capture_screen_cb()
            if path and path.is_file():
                _api_send_multipart(token, "sendPhoto", "photo", path, chat_id, caption="Экран ПК")
            else:
                self._send_text(token, chat_id, "Не удалось сделать скриншот.")
            return

        if cmd in ("пауза", "pause"):
            if self._sys_cmd_cb:
                self._sys_cmd_cb("music_pause")
            self._send_text(token, chat_id, "Переключила паузу музыки/медиа.")
            return

        if cmd in ("файл", "file"):
            if not is_owner:
                self._send_text(token, chat_id, "Отправка файлов с ПК доступна только хозяину.")
                return
            if not arg:
                self._send_text(token, chat_id, "Укажи путь к файлу: //файл /путь/к/файлу")
                return
            p = Path(arg).expanduser()
            if not p.is_file():
                self._send_text(token, chat_id, f"Файл не найден: {p}")
                return
            if p.stat().st_size > 45 * 1024 * 1024:
                self._send_text(token, chat_id, "Файл больше 45 МБ (лимит Bot API).")
                return
            if not _api_send_multipart(token, "sendDocument", "document", p, chat_id, caption=p.name):
                self._send_text(token, chat_id, "Не удалось отправить файл.")
            return

        if cmd in ("выкл", "выключение", "shutdown"):
            if not is_owner:
                self._send_text(token, chat_id, "Выключение ПК доступно только хозяину.")
                return
            from modules.pc_control import power_action

            act = "cancel" if arg.lower() in ("отмена", "отмени", "cancel") else f"shutdown_{arg if arg.isdigit() else '10'}"
            _ok, msg = power_action(act)
            self._send_text(token, chat_id, msg)
            return

        # Обычное сообщение или //спроси — передаём Ауре и возвращаем её ответ прямо в этот же чат!
        prompt_text = arg if cmd in ("спроси", "ask") else raw
        if not prompt_text:
            return
        if self._ask_aura_cb:
            with self._lock:
                self._pending_reply_chats.append(chat_id)
                if len(self._pending_reply_chats) > 10:
                    self._pending_reply_chats = self._pending_reply_chats[-10:]
            prefix = "" if is_owner else f"[Сообщение в Telegram от {sender_name}]: "
            self._ask_aura_cb(f"{prefix}{prompt_text}")

    def _poll_loop(self, token: str, allowed_owner_id: str) -> None:
        while not self._stop_ev.is_set() and is_module_enabled("tg_remote_bot"):
            try:
                res = _api_call(
                    token,
                    "getUpdates",
                    {"timeout": 18, "offset": self._offset, "allowed_updates": '["message"]'},
                    timeout=25.0,
                )
                everyone_ok = (get_access_mode() == "everyone")
                for upd in res.get("result") or []:
                    self._offset = max(self._offset, int(upd.get("update_id", 0)) + 1)
                    msg = upd.get("message") or {}
                    cid = str((msg.get("chat") or {}).get("id", ""))
                    uid = str((msg.get("from") or {}).get("id", ""))
                    sender_name = str((msg.get("from") or {}).get("first_name") or "Собеседник")
                    is_owner = bool(allowed_owner_id and (cid == allowed_owner_id or uid == allowed_owner_id))
                    if not is_owner and not everyone_ok:
                        continue
                    txt = str(msg.get("text") or "").strip()
                    if txt:
                        self._handle_command(token, cid, sender_name, is_owner, txt)
            except Exception:
                time.sleep(4.0)


tg_remote_bot = TelegramRemoteBot()
