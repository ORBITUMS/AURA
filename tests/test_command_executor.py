"""Автотесты Волны 2 AURA 6.0: единый CommandExecutor для desktop и Telegram Web.

Запуск из корня проекта AURA:
  .venv/bin/python -m unittest tests/test_command_executor.py -v
"""

from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from core import command_executor as ce
from core.command_executor import CommandExecutor, ExecutionContext, resolve_tg_file_honest


class _FakeSys:
    sc_player = "auto"

    def __init__(self) -> None:
        self.calls: list[str] = []

    def execute(self, cmd: str) -> tuple[bool, str]:
        self.calls.append(cmd)
        return True, f"Выполнено: {cmd}"


class _FakeTG:
    def __init__(self) -> None:
        self._reply_target_mid = 0
        self.sent_current: list[str] = []
        self.sent_messages: list[tuple[str, str, str | None]] = []
        self.sent_files: list[tuple[Path, str | None, str | None]] = []

    def send_to_current_chat(self, text: str, human_typing: bool = False, reply_to_mid: int = 0) -> tuple[bool, str]:
        self.sent_current.append(text)
        return True, "OK"

    def send_message(self, chat_name: str, text: str, return_to: str | None = None, human_typing: bool = False) -> tuple[bool, str]:
        self.sent_messages.append((chat_name, text, return_to))
        return True, f"Отправлено в «{chat_name}»."

    def send_file(self, path: Path, chat_name: str | None = None, return_to: str | None = None) -> tuple[bool, str]:
        self.sent_files.append((Path(path), chat_name, return_to))
        return True, f"Отправлен файл «{Path(path).name}»."

    def send_inline_query(self, cmd: str) -> tuple[bool, str]:
        return True, f"Inline {cmd}"


class _FakeHost:
    def __init__(self, screen_path: Path | None = None) -> None:
        self._sys = _FakeSys()
        self._tg = _FakeTG()
        self._sc_web = None
        self._context = None
        self._screen_ctrl = None
        self._voice_synth_cb = None
        self._interim_cb = None
        self._setting_changed_cb = None
        self._aborted = False
        self._cancel_current = False
        self.tg_enabled = True
        self.memory_enabled = True
        self.pending_chat_start = None
        self.pending_stop_tg = False
        self.pending_shutdown = False
        self.pending_restart = None
        self.pending_ui_action = None
        self._screen_path = screen_path
        self.lamps: list[str] = []

    def _capture_screen(self, hide_self: bool = True, silent: bool = False) -> Path | None:
        return self._screen_path

    def _ensure_browser_for_tg(self) -> bool:
        return True

    def _format_tg_text(self, text: str) -> str:
        return text.strip()

    def _emit_lamp(self, state: str) -> None:
        self.lamps.append(state)

    def _sync_local_setting(self, key: str, value) -> None:
        pass

    def stop_tg_chat_mode(self) -> None:
        pass


class TestCommandExecutor(unittest.TestCase):
    def test_file_write_then_tg_file_in_tg_web(self) -> None:
        """Главная регрессия 5.x -> 6.0: создание файла и немедленная отправка в tg_web одном ответе."""
        with tempfile.TemporaryDirectory() as td:
            target = Path(td) / "calc_demo.py"
            host = _FakeHost()
            ex = CommandExecutor(host)
            raw = (
                f"[HAPPY] [FILE_WRITE: {target} | print(2 + 2)] "
                f"[TG_FILE: Даша | {target.name}] "
                "[TG_SAY: Готово, создала и скинула!]"
            )
            ctx = ExecutionContext(source="tg_web", chat_name="Даша", from_owner=True, allow_commands=True, allow_dangerous=True)
            with patch.object(ce, "is_module_enabled", return_value=True), patch.object(ce, "remember_file_path"):
                res = ex.execute(raw, ctx)

            self.assertTrue(target.is_file())
            self.assertEqual(target.read_text(encoding="utf-8"), "print(2 + 2)")
            self.assertEqual(len(host._tg.sent_files), 1)
            self.assertEqual(host._tg.sent_files[0][0].name, "calc_demo.py")
            self.assertEqual(host._tg.sent_current, ["Готово, создала и скинула!"])
            self.assertEqual(res.followup_kind, "")

    def test_honest_missing_file_never_sends_random_file(self) -> None:
        """Анти-галлюцинация: несуществующий файл НЕ подменяется чужим файлом другого имени."""
        with tempfile.TemporaryDirectory() as td:
            fake_other = Path(td) / "completely_different.py"
            fake_other.write_text("x = 1", encoding="utf-8")
            missing = Path(td) / "nonexistent_calc.py"

            with patch.object(ce, "search_files_on_pc", return_value=[(fake_other, 4)]):
                best, cands, hint = resolve_tg_file_honest(str(missing))

            self.assertIsNone(best)
            self.assertEqual(cands, [])
            self.assertIn("не найден", hint)
            self.assertIn("completely_different.py", hint)

    def test_stranger_blocked_in_owner_only_and_dangerous_blocked_in_everyone(self) -> None:
        host = _FakeHost()
        ex = CommandExecutor(host)

        # Режим owner_only: чужой не может выполнить даже безопасные SYS_CMD
        ctx_owner_only = ExecutionContext(
            source="tg_web", chat_name="Группа", from_owner=False, allow_commands=False, allow_dangerous=False
        )
        res1 = ex.execute("[SMUG] [SYS_CMD: app_exit] [TG_SAY: Хи-хи, не выключу!]", ctx_owner_only)
        self.assertFalse(host.pending_shutdown)
        self.assertEqual(host._tg.sent_current, ["Хи-хи, не выключу!"])

        # Режим everyone: чужой всё равно не может выполнить опасные команды (shell_run / app_exit)
        ctx_everyone = ExecutionContext(
            source="tg_web", chat_name="Группа", from_owner=False, allow_commands=True, allow_dangerous=False
        )
        ex.execute("[SYS_CMD: app_exit] [SYS_CMD: shell_run | rm -rf /tmp/x] [TG_SAY: Неа]", ctx_everyone)
        self.assertFalse(host.pending_shutdown)
        self.assertEqual(host._sys.calls, [])

    def test_tg_screen_works_in_desktop_and_tg_web(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            scr = Path(td) / "screen.jpg"
            scr.write_bytes(b"fakejpg")
            host = _FakeHost(screen_path=scr)
            ex = CommandExecutor(host)

            with patch.object(ce, "is_module_enabled", return_value=True):
                res_d = ex.execute("[WINK] Держи! [TG_SCREEN: Даша]", ExecutionContext(source="desktop"))
                self.assertIn("отправила в ТГ → Даша", res_d.reply_text)
                self.assertEqual(len(host._tg.sent_files), 1)

                res_t = ex.execute("[WINK] [TG_SCREEN_SAY]", ExecutionContext(source="tg_web", chat_name="Даша"))
                self.assertEqual(len(host._tg.sent_files), 2)
                self.assertIn("[Скриншот экрана]", res_t.reply_text)

    def test_tg_web_no_double_reply_when_fetching_and_redundant_next_canceled(self) -> None:
        host = _FakeHost()
        ex = CommandExecutor(host)
        ctx = ExecutionContext(source="tg_web", chat_name="Даша", steps_left=3)

        # Если ответ уже отправлен в чат и нет обещания «сейчас проверю» — лишний [SYS_CMD: next] отменяется
        res = ex.execute("[HAPPY] [TG_SAY: Всё отлично!] [SYS_CMD: next]", ctx)
        self.assertEqual(res.followup_kind, "")
        self.assertEqual(host._tg.sent_current, ["Всё отлично!"])

        # Если пообещала «сейчас проверю» — включается авто-next
        res2 = ex.execute("[IDEA] [TG_SAY: Секунду, сейчас проверю!]", ctx)
        self.assertEqual(res2.followup_kind, "tg_followup")
        self.assertEqual(res2.followup_steps_left, 2)

    def test_desktop_silent_and_skip(self) -> None:
        host = _FakeHost()
        ex = CommandExecutor(host)
        res_skip = ex.execute("[SKIP]", ExecutionContext(source="tg_web", chat_name="Даша"))
        self.assertTrue(res_skip.is_skip)

        res_silent = ex.execute("[SILENT] [SYS_CMD: music_pause]", ExecutionContext(source="desktop"))
        self.assertTrue(res_silent.is_silent)
        self.assertEqual(res_silent.reply_text, "")
        self.assertIn("music_pause", host._sys.calls)


if __name__ == "__main__":
    unittest.main()
