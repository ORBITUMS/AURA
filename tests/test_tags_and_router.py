"""Автотесты Волны 1 AURA 6.0: парсер тегов, QuickCommandRouter, browser_agent, pc_control, memory.

Запуск:
  pytest -q
  или без pytest:
  python -m unittest tests/test_tags_and_router.py
"""

from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from core import memory as mem_mod
from core.quick_router import QuickCommandRouter
from core.tag_parser import (
    clean_deepseek_citations,
    extract_sys_commands,
    extract_tg_commands_all,
    extract_tg_files_all,
    extract_tg_screen,
    is_slash_screen_msg,
    parse_all_tags,
    parse_emotion,
)
from modules import browser_agent, pc_control


class _DummySysCtrl:
    def __init__(self) -> None:
        self.volume = 40
        self.sc_player = "auto"
        self.calls: list[str] = []

    def set_volume(self, vol: int) -> None:
        self.volume = vol

    def execute(self, cmd: str) -> tuple[bool, str]:
        self.calls.append(cmd)
        return True, f"OK: {cmd}"


class TestTagParser(unittest.TestCase):
    def test_citations_cleaning_preserves_normal_hyphens(self) -> None:
        text = "Форма Н-1 и правило 20-20-20 работают. -1-2-4"
        cleaned = clean_deepseek_citations(text)
        self.assertIn("Н-1", cleaned)
        self.assertIn("20-20-20", cleaned)
        self.assertNotIn("-1-2-4", cleaned)

    def test_parse_emotion_and_fallback(self) -> None:
        self.assertEqual(parse_emotion("[HAPPY] Привет! [WINK] Как дела?"), ("happy", "Привет! Как дела?"))
        self.assertEqual(parse_emotion("Люблю тебя <3"), ("love", "Люблю тебя <3"))
        self.assertEqual(parse_emotion("Обычный текст"), ("neutral", "Обычный текст"))

    def test_tg_send_multi_and_raw(self) -> None:
        raw = "Пишу! [TG_SEND: Даша | Привет] [TG_SEND_RAW: Даша | Без тега] [TG_SEND: Название чата | мусор]"
        clean, cmds = extract_tg_commands_all(raw)
        self.assertEqual(clean, "Пишу!")
        self.assertEqual(cmds, [("Даша", "Привет", False), ("Даша", "Без тега", True)])

    def test_tg_files_and_screen(self) -> None:
        raw = "[TG_FILE: Даша | a.txt] [TG_FILE: Даша | b.pdf] [TG_SCREEN: Даша] [TG_SCREEN_SAY: ignore]"
        clean, files = extract_tg_files_all(raw)
        self.assertEqual(files, [("Даша", "a.txt"), ("Даша", "b.pdf")])
        clean2, targets, say = extract_tg_screen(clean)
        self.assertEqual(targets, ["Даша"])
        self.assertTrue(say)
        self.assertEqual(clean2, "")

    def test_slash_screen_detection(self) -> None:
        self.assertTrue(is_slash_screen_msg("Пользователь: //скрин"))
        self.assertTrue(is_slash_screen_msg("//скрин2 Даша"))
        self.assertTrue(is_slash_screen_msg("//screen"))
        self.assertFalse(is_slash_screen_msg("Пользователь: сделай скрин"))

    def test_sys_cmd_and_parse_all_tags(self) -> None:
        raw = (
            "[WINK] Готово! "
            "[MEM_ADD: Любит кофе] "
            "[MEM_GLOBAL_ADD: Ник XD450] "
            "[SET_OPT: music_volume | 55] "
            "[TIMER_SET: 5m | Чай] "
            "[NOTE_ADD: Сдать лабу] "
            "[DIR_CREATE: /tmp/demo_aura] "
            "[FILE_WRITE: /tmp/demo_aura/a.txt | привет] "
            "[OBS_ADD: Идеи | Тест] "
            "[PLAN_START: шаг 1 | шаг 2] "
            "[SYS_CMD: music_pause, next]"
        )
        p = parse_all_tags(raw)
        self.assertEqual(p.emotion, "wink")
        self.assertEqual(p.clean_text, "Готово!")
        self.assertEqual(p.mem_adds, ["Любит кофе"])
        self.assertEqual(p.mem_global_adds, ["Ник XD450"])
        self.assertEqual(p.set_opts, [("music_volume", "55")])
        self.assertEqual(p.timers, [("5m", "Чай")])
        self.assertEqual(p.note_adds, ["Сдать лабу"])
        self.assertEqual(p.dir_creates, ["/tmp/demo_aura"])
        self.assertEqual(p.file_writes, [("/tmp/demo_aura/a.txt", "привет")])
        self.assertEqual(p.obs_adds, [("Идеи", "Тест")])
        self.assertEqual(p.plan_starts, ["шаг 1 | шаг 2"])
        self.assertEqual(p.sys_cmds, ["music_pause", "next"])

    def test_skip_and_silent(self) -> None:
        self.assertTrue(parse_all_tags("[SKIP]").is_skip)
        p = parse_all_tags("[SILENT] [SYS_CMD: music_stop]")
        self.assertTrue(p.is_silent)
        self.assertEqual(p.sys_cmds, ["music_stop"])
        self.assertEqual(p.clean_text, "")


class TestQuickRouterAndModules(unittest.TestCase):
    def test_quick_router_core_commands(self) -> None:
        sys_ctrl = _DummySysCtrl()
        router = QuickCommandRouter(sys_ctrl)

        res_help = router.route("//хелп")
        self.assertTrue(res_help.handled)
        self.assertEqual(res_help.emotion, "explain")

        res_scr = router.route("//скрин Даша")
        self.assertTrue(res_scr.handled)
        self.assertEqual(res_scr.ui_action, "quick_tg_screen:Даша")

        res_scr2 = router.route("//скрин2")
        self.assertTrue(res_scr2.handled)
        self.assertEqual(res_scr2.ui_action, "quick_tg_screen2:")

        res_vol = router.route("громкость 75")
        self.assertTrue(res_vol.handled)
        self.assertEqual(sys_ctrl.volume, 75)

        res_pause = router.route("пауза")
        self.assertTrue(res_pause.handled)
        self.assertIn("music_pause", sys_ctrl.calls)

        res_chat = router.route("привет, как твои дела сегодня?")
        self.assertFalse(res_chat.handled)

    def test_browser_resolve_url(self) -> None:
        self.assertEqual(browser_agent._resolve_url("ютуб"), "https://www.youtube.com")
        self.assertEqual(browser_agent._resolve_url("example.com/docs"), "https://example.com/docs")
        self.assertIn("google.com/search", browser_agent._resolve_url("что такое кванты"))

    def test_pc_control_wallpaper_dispatch(self) -> None:
        self.assertEqual(pc_control._category_for_ext(".py"), "Код")
        self.assertEqual(pc_control._category_for_ext(".pdf"), "Документы")
        with patch.object(pc_control, "is_module_enabled", return_value=True), patch.object(
            pc_control, "set_desktop_wallpaper", return_value=(True, "OK wp")
        ) as mock_wp:
            ok, msg = pc_control.execute_pc_command("pc_wallpaper", "космос")
            self.assertTrue(ok)
            self.assertEqual(msg, "OK wp")
            mock_wp.assert_called_once_with("космос")

    def test_memory_aliases_and_fts_isolated(self) -> None:
        self.assertIs(mem_mod.load_memory, mem_mod.load_facts)
        self.assertIs(mem_mod.load_global_memory, mem_mod.load_global_facts)

        with tempfile.TemporaryDirectory() as td:
            tmp_dir = Path(td)
            with patch.object(mem_mod, "get_slot_file", side_effect=lambda name, slot=None: tmp_dir / name), patch.object(
                mem_mod, "GLOBAL_MEMORY_FILE", tmp_dir / "global_memory.json"
            ):
                mem_mod.ensure_memory_file()
                self.assertTrue(mem_mod.add_fact("Мой проект называется WastedWagon на Godot"))
                hits = mem_mod.search_relevant_facts("расскажи про WastedWagon")
                self.assertTrue(any("WastedWagon" in txt for _i, txt in hits))


if __name__ == "__main__":
    unittest.main()
