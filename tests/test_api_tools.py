"""Автотесты Волны 4 AURA 6.0: Native OpenAI Tool Calling, валидация JSON-схем,
автоматический фоллбэк без tools и связка с CommandExecutor (100% офлайн, без LLM).

Запуск из корня проекта AURA:
  .venv/bin/python -m unittest tests/test_api_tools.py -v
"""

import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import urllib.error

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from core.tag_parser import parse_all_tags
from modules import api_llm
from modules.api_llm import (
    AURA_OPENAI_TOOLS,
    CustomApiConfig,
    OpenAICompatibleLLMClient,
    tool_calls_to_aura_tags,
    validate_tool_call,
)


class _FakeHTTPResponse:
    def __init__(self, payload: dict):
        self._bytes = json.dumps(payload, ensure_ascii=False).encode("utf-8")

    def read(self) -> bytes:
        return self._bytes

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


class TestNativeToolCalling(unittest.TestCase):
    def test_schemas_well_formed(self) -> None:
        self.assertGreaterEqual(len(AURA_OPENAI_TOOLS), 14)
        names = set()
        for tool in AURA_OPENAI_TOOLS:
            self.assertEqual(tool.get("type"), "function")
            fn = tool["function"]
            self.assertNotIn(fn["name"], names)
            names.add(fn["name"])
            self.assertEqual(fn["parameters"]["type"], "object")

    def test_validate_tool_call_types_and_required(self) -> None:
        ok, args, err = validate_tool_call("tg_read", '{"chat_name": "Даша", "limit": "15"}')
        self.assertTrue(ok, err)
        self.assertEqual(args, {"chat_name": "Даша", "limit": 15})

        ok_bad_req, _a, err_req = validate_tool_call("tg_send", '{"chat_name": "Даша"}')
        self.assertFalse(ok_bad_req)
        self.assertIn("text", err_req)

        ok_bad_enum, _a2, err_enum = validate_tool_call("memory_op", '{"op": "drop_all"}')
        self.assertFalse(ok_bad_enum)
        self.assertIn("недопустимое значение", err_enum)

        ok_bad_int, _a3, err_int = validate_tool_call("tg_read", '{"chat_name": "Даша", "limit": "abc"}')
        self.assertFalse(ok_bad_int)
        self.assertIn("целым числом", err_int)

    def test_tool_calls_to_aura_tags_and_tag_parser_roundtrip(self) -> None:
        calls = [
            {
                "id": "call_1",
                "type": "function",
                "function": {"name": "file_write", "arguments": json.dumps({"path": "/tmp/a.py", "content": "print(1)"})},
            },
            {
                "id": "call_2",
                "type": "function",
                "function": {"name": "tg_file", "arguments": json.dumps({"chat_name": "Даша", "file_query": "/tmp/a.py"})},
            },
            {
                "id": "call_3",
                "type": "function",
                "function": {"name": "sys_cmd", "arguments": json.dumps({"action": "pc_wallpaper", "arg": "космос"})},
            },
            {
                "id": "call_4",
                "type": "function",
                "function": {"name": "tg_screen", "arguments": json.dumps({})},
            },
        ]
        tags, errors = tool_calls_to_aura_tags(calls)
        self.assertEqual(errors, [])
        self.assertEqual(len(tags), 4)

        parsed = parse_all_tags("[HAPPY] Готово! " + " ".join(tags))
        self.assertEqual(parsed.emotion, "happy")
        self.assertEqual(parsed.clean_text, "Готово!")
        self.assertEqual(parsed.file_writes, [("/tmp/a.py", "print(1)")])
        self.assertEqual(parsed.tg_files, [("Даша", "/tmp/a.py")])
        self.assertEqual(parsed.sys_cmds, ["pc_wallpaper | космос"])
        self.assertTrue(parsed.tg_screen_say)

    def test_complete_with_native_tools_and_http_fallback(self) -> None:
        cfg = CustomApiConfig(
            llm_url="https://example.local/v1",
            llm_model="test-model",
            llm_api_key="sk-test",
            llm_native_tools=True,
        )
        sent_bodies: list[dict] = []

        def fake_urlopen_ok(req, timeout=90.0):
            body = json.loads(req.data.decode("utf-8"))
            sent_bodies.append(body)
            return _FakeHTTPResponse(
                {
                    "choices": [
                        {
                            "message": {
                                "content": "[HAPPY] Включаю!",
                                "tool_calls": [
                                    {
                                        "id": "tc_1",
                                        "type": "function",
                                        "function": {
                                            "name": "sys_cmd",
                                            "arguments": json.dumps({"action": "sc_play", "arg": "фонк"}),
                                        },
                                    }
                                ],
                            }
                        }
                    ]
                }
            )

        with tempfile.TemporaryDirectory() as td:
            hist_path = Path(td) / "api_history.json"
            client = OpenAICompatibleLLMClient(mode="api_llm")
            with patch.object(api_llm, "load_custom_api_config", return_value=cfg), patch.object(
                api_llm, "get_slot_file", return_value=hist_path
            ), patch.object(api_llm.urllib.request, "urlopen", side_effect=fake_urlopen_ok):
                reply = client.complete("Включи фонк в ск")

            self.assertIn("tools", sent_bodies[0])
            self.assertEqual(reply, "[HAPPY] Включаю! [SYS_CMD: sc_play | фонк]")

        # Теперь проверяем автоматический откат при HTTP 400 (модель не поддерживает tools)
        attempts: list[dict] = []

        def fake_urlopen_fallback(req, timeout=90.0):
            body = json.loads(req.data.decode("utf-8"))
            attempts.append(body)
            if "tools" in body:
                raise urllib.error.HTTPError(
                    req.full_url,
                    400,
                    "Bad Request",
                    {},
                    io.BytesIO(b'{"error": {"message": "model does not support tools"}}'),
                )
            return _FakeHTTPResponse(
                {"choices": [{"message": {"content": "[WINK] Обычный ответ [SYS_CMD: music_pause]"}}]}
            )

        with tempfile.TemporaryDirectory() as td:
            hist_path = Path(td) / "api_history.json"
            client = OpenAICompatibleLLMClient(mode="local_llm")
            with patch.object(api_llm, "load_custom_api_config", return_value=cfg), patch.object(
                api_llm, "get_slot_file", return_value=hist_path
            ), patch.object(api_llm.urllib.request, "urlopen", side_effect=fake_urlopen_fallback):
                reply = client.complete("Пауза")

            self.assertEqual(len(attempts), 2)
            self.assertIn("tools", attempts[0])
            self.assertNotIn("tools", attempts[1])
            self.assertEqual(reply, "[WINK] Обычный ответ [SYS_CMD: music_pause]")


if __name__ == "__main__":
    unittest.main()
