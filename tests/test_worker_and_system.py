"""Автотесты Волны 3 AURA 6.0: конечный автомат WorkerStateMachine, очистка TTS,
изоляция процессов SystemController. Полностью офлайн (без LLM и без GUI).

Запуск из корня проекта AURA:
  .venv/bin/python -m unittest tests/test_worker_and_system.py -v
"""

from pathlib import Path
import sys
import unittest

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from core import system_control as sc_mod


class TestWorkerStateMachineAndTTSClean(unittest.TestCase):
    def test_state_machine_transitions_and_reset(self) -> None:
        from core.brain_worker import WorkerStateMachine, clean_for_tts

        fsm = WorkerStateMachine()
        self.assertEqual(fsm.state, WorkerStateMachine.IDLE)
        self.assertEqual(fsm.lamp, "idle")

        # IDLE -> BUSY -> WAITING_NEXT -> IDLE
        st, lamp = fsm.transition(WorkerStateMachine.BUSY)
        self.assertEqual((st, lamp), ("BUSY", "red"))

        st, lamp = fsm.transition(WorkerStateMachine.WAITING_NEXT)
        self.assertEqual((st, lamp), ("WAITING_NEXT", "yellow"))

        st, lamp = fsm.reset_to_rest()
        self.assertEqual((st, lamp), ("IDLE", "idle"))

        # Активный режим TG_CHAT: после BUSY возвращается именно в TG_CHAT (розовая лампочка), а не в зелёную
        st, lamp = fsm.set_tg_chat_active(True)
        self.assertEqual((st, lamp), ("TG_CHAT", "tg_chat"))

        st, lamp = fsm.transition(WorkerStateMachine.BUSY)
        self.assertEqual((st, lamp), ("BUSY", "red"))

        st, lamp = fsm.reset_to_rest()
        self.assertEqual((st, lamp), ("TG_CHAT", "tg_chat"))

        # Выход из TG_CHAT возвращает в IDLE
        st, lamp = fsm.set_tg_chat_active(False)
        self.assertEqual((st, lamp), ("IDLE", "idle"))

        # Очистка сердечек и визга перед озвучкой
        self.assertEqual(clean_for_tts("Привет, уииииии!! <3 ♡"), "Привет")

    def test_system_control_process_isolation_kwargs(self) -> None:
        kw = sc_mod._popen_kwargs(hide_window=True, detached=True)
        if sys.platform == "win32":
            self.assertIn("creationflags", kw)
        else:
            self.assertTrue(kw.get("start_new_session"))

        q, cnt = sc_mod.SystemController._clean_sc_query_and_count("фонк 10 треков плейлист")
        self.assertEqual(cnt, 10)
        self.assertEqual(q, "фонк")


if __name__ == "__main__":
    unittest.main()
