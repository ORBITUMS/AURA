"""[Модуль] Мультишаговый планировщик (Agent Loop) и Песочница инструментов ([SYS_CMD]) — AURA 5.9.1:
- п. 16: Agent Loop — разбивает сложную задачу на 3–5 шагов, хранит прогресс выполнения
         и формирует статус для бабла/лампочки.
- п. 30: Автогенерация и регистрация пользовательских [SYS_CMD] инструментов в modules/custom_tools/:
         AST-аудит безопасности (запрет eval/exec/ctypes/rmtree), проверка через py_compile,
         авто-тест сигнатуры и мгновенная регистрация новой команды без перезапуска AURA."""

import ast
from dataclasses import dataclass, field
import importlib.util
from pathlib import Path
import py_compile
import re
import tempfile
import threading
from typing import Callable

from config import BASE_DIR
from core.module_manager import is_module_enabled

MODULE_META = {
    "id": "agent_planner",
    "title": "Agent Loop и Автогенерация инструментов",
    "description": "Пошаговый планировщик сложных задач (3–5 шагов с прогрессом) и песочница автосоздания новых [SYS_CMD] команд.",
    "category": "extra",
    "default_enabled": True,
    "guide_title": "Agent Loop и Свои [SYS_CMD] инструменты",
    "guide_body": (
        "• Мультишаговый планировщик: для составных задач («проверь git diff, прогони тесты и запиши итоги в заметки») "
        "Аура сама строит план из 3–5 шагов, выполняет их подряд и отчитывается по каждому.\n"
        "• Автогенерация инструментов: попроси «создай инструмент для ...» — Аура напишет Python-инструмент, "
        "проверит его AST-аудитом безопасности и py_compile в песочнице modules/custom_tools/ и сразу зарегистрирует новую команду [SYS_CMD]."
    ),
    "prompt_hint": (
        "Планировщик и инструменты: [PLAN_START: шаг 1 | шаг 2 | шаг 3] — начать план, "
        "[PLAN_DONE: номер | итог] — отметить шаг выполненным, "
        "[TOOL_CREATE: имя_команды | описание | python_код_с_def_run(arg)] — создать и зарегистрировать новый [SYS_CMD] инструмент."
    ),
}

CUSTOM_TOOLS_DIR = BASE_DIR / "modules" / "custom_tools"

# Запрещённые модули и вызовы в песочнице автогенерируемых инструментов
_FORBIDDEN_IMPORTS = {"ctypes", "winreg", "pickle", "marshal", "pty", "resource", "signal"}
_FORBIDDEN_CALLS = {"eval", "exec", "compile", "__import__", "rmtree"}


# ============================================================
# п. 16: Мультишаговый планировщик (Agent Loop)
# ============================================================

@dataclass
class AgentPlan:
    steps: list[str] = field(default_factory=list)
    completed: dict[int, str] = field(default_factory=dict)

    def current_step_index(self) -> int | None:
        for i in range(len(self.steps)):
            if i not in self.completed:
                return i
        return None

    def format_status(self) -> str:
        if not self.steps:
            return ""
        lines = [f"План ({len(self.completed)}/{len(self.steps)}):"]
        for i, st in enumerate(self.steps):
            mark = "✓" if i in self.completed else ("▸" if i == self.current_step_index() else "○")
            tail = f" — {self.completed[i]}" if i in self.completed and self.completed[i] else ""
            lines.append(f"  {mark} {i + 1}. {st}{tail}")
        return "\n".join(lines)


class AgentPlanner:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._plan: AgentPlan | None = None

    def start_plan(self, raw_steps: str) -> tuple[bool, str]:
        steps = [s.strip() for s in re.split(r"[|;\n]+", raw_steps or "") if s.strip()][:6]
        if not steps:
            return False, "Не указаны шаги плана."
        with self._lock:
            self._plan = AgentPlan(steps=steps)
            return True, self._plan.format_status()

    def mark_step_done(self, step_num: int, note: str = "") -> tuple[bool, str, bool]:
        """Возвращает (ok, status_text, all_finished)."""
        with self._lock:
            if self._plan is None:
                return False, "Активного плана нет.", True
            idx = max(0, min(len(self._plan.steps) - 1, int(step_num) - 1))
            self._plan.completed[idx] = (note or "").strip()[:120]
            txt = self._plan.format_status()
            done_all = self._plan.current_step_index() is None
            if done_all:
                self._plan = None
            return True, txt, done_all

    def get_active_status(self) -> str:
        with self._lock:
            return self._plan.format_status() if self._plan else ""

    def clear(self) -> None:
        with self._lock:
            self._plan = None


agent_planner = AgentPlanner()


# ============================================================
# п. 30: Песочница автогенерации и регистрации [SYS_CMD] инструментов
# ============================================================

def audit_tool_source(code: str) -> tuple[bool, str]:
    """AST-аудит безопасности: проверяет синтаксис, наличие def run(arg) и отсутствие опасных вызовов."""
    try:
        tree = ast.parse(code)
    except SyntaxError as e:
        return False, f"Синтаксическая ошибка в коде инструмента: {e}"

    has_run = False
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == "run":
            has_run = True
        elif isinstance(node, ast.Import):
            for alias in node.names:
                root_mod = alias.name.split(".")[0]
                if root_mod in _FORBIDDEN_IMPORTS:
                    return False, f"Запрещённый импорт в песочнице: {root_mod}"
        elif isinstance(node, ast.ImportFrom):
            root_mod = (node.module or "").split(".")[0]
            if root_mod in _FORBIDDEN_IMPORTS:
                return False, f"Запрещённый импорт в песочнице: {root_mod}"
        elif isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name) and node.func.id in _FORBIDDEN_CALLS:
                return False, f"Запрещённый вызов в песочнице: {node.func.id}()"
            if isinstance(node.func, ast.Attribute) and node.func.attr in _FORBIDDEN_CALLS:
                return False, f"Запрещённый метод в песочнице: .{node.func.attr}()"

    if not has_run:
        return False, "Инструмент должен содержать функцию `def run(arg: str) -> tuple[bool, str]:`."
    return True, "OK"


class DynamicToolRegistry:
    """Хранит, проверяет и выполняет динамические [SYS_CMD] инструменты из modules/custom_tools/."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._tools: dict[str, tuple[str, Callable[[str], tuple[bool, str]]]] = {}
        self.reload_all()

    def reload_all(self) -> int:
        if not CUSTOM_TOOLS_DIR.is_dir():
            return 0
        loaded = 0
        for py_file in sorted(CUSTOM_TOOLS_DIR.glob("*.py")):
            if py_file.name.startswith("_"):
                continue
            ok, _msg = self._load_file(py_file)
            if ok:
                loaded += 1
        return loaded

    def _load_file(self, py_file: Path) -> tuple[bool, str]:
        try:
            code = py_file.read_text(encoding="utf-8")
            ok_a, err_a = audit_tool_source(code)
            if not ok_a:
                return False, err_a
            spec = importlib.util.spec_from_file_location(f"aura_tool_{py_file.stem}", str(py_file))
            if spec is None or spec.loader is None:
                return False, "Не удалось создать spec модуля."
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            run_fn = getattr(mod, "run", None)
            if not callable(run_fn):
                return False, "В инструменте нет вызываемой функции run(arg)."
            cmd_name = str(getattr(mod, "TOOL_NAME", py_file.stem)).strip().lower()
            desc = str(getattr(mod, "TOOL_DESC", "")).strip()
            with self._lock:
                self._tools[cmd_name] = (desc, run_fn)
            return True, cmd_name
        except Exception as e:
            return False, f"Ошибка загрузки инструмента {py_file.name}: {e}"

    def register_generated_tool(self, raw_name: str, description: str, code: str) -> tuple[bool, str]:
        """Проверяет код в песочнице, сохраняет в modules/custom_tools/<name>.py и сразу регистрирует."""
        if not is_module_enabled("agent_planner"):
            return False, "Модуль «Agent Loop и Автогенерация инструментов» выключен."

        cmd_name = re.sub(r"[^a-z0-9_]", "_", (raw_name or "").strip().lower()).strip("_")
        if not cmd_name or len(cmd_name) < 2:
            return False, "Некорректное имя инструмента (используй латиницу, например calc_vat)."

        clean_code = (code or "").strip()
        # Снимаем возможные markdown-ограждения ```python ... ```
        clean_code = re.sub(r"^```(?:python)?\s*|\s*```$", "", clean_code, flags=re.IGNORECASE).strip()

        header = f'TOOL_NAME = {cmd_name!r}\nTOOL_DESC = {description.strip()!r}\n\n'
        full_code = clean_code if "TOOL_NAME" in clean_code else (header + clean_code + "\n")

        ok_a, err_a = audit_tool_source(full_code)
        if not ok_a:
            return False, err_a

        # Проверка через py_compile во временном файле
        with tempfile.NamedTemporaryFile("w", suffix=".py", encoding="utf-8", delete=False) as tf:
            tf.write(full_code)
            tmp_path = Path(tf.name)
        try:
            py_compile.compile(str(tmp_path), doraise=True)
        except py_compile.PyCompileError as e:
            tmp_path.unlink(missing_ok=True)
            return False, f"Ошибка компиляции инструмента: {e}"
        tmp_path.unlink(missing_ok=True)

        CUSTOM_TOOLS_DIR.mkdir(parents=True, exist_ok=True)
        target = CUSTOM_TOOLS_DIR / f"{cmd_name}.py"
        target.write_text(full_code, encoding="utf-8")

        ok_l, msg_l = self._load_file(target)
        if not ok_l:
            return False, msg_l
        print(f"[ToolRegistry] Зарегистрирован новый инструмент [SYS_CMD: {cmd_name}] -> {target}")
        return True, f"Инструмент `{cmd_name}` проверен в песочнице и готов к работе через [SYS_CMD: {cmd_name} | аргумент]!"

    def has_tool(self, action: str) -> bool:
        with self._lock:
            return (action or "").strip().lower() in self._tools

    def execute_tool(self, action: str, arg: str = "") -> tuple[bool, str]:
        with self._lock:
            item = self._tools.get((action or "").strip().lower())
        if not item:
            return False, f"Динамический инструмент «{action}» не найден."
        _desc, fn = item
        try:
            res = fn(arg)
            if isinstance(res, tuple) and len(res) == 2:
                return bool(res[0]), str(res[1])
            return True, str(res)
        except Exception as e:
            return False, f"Ошибка выполнения инструмента «{action}»: {e}"

    def list_tools_hint(self) -> str:
        with self._lock:
            if not self._tools:
                return ""
            return ", ".join(f"[SYS_CMD: {k} | arg] ({d})" if d else f"[SYS_CMD: {k} | arg]" for k, (d, _fn) in self._tools.items())


tool_registry = DynamicToolRegistry()
