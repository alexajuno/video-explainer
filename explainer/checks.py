"""The cheap checks on a chapter a model wrote: what it says, and what its code may do.

Each check returns a list of problems in plain words, empty when the scene passes. The problems go
back to the model, so they say what to change.
"""

import ast

MIN_LINES, MAX_LINES = 3, 8
MAX_LINE_WORDS = 45
MAX_PROBLEMS = 8  # what one gate sends back, so a broken scene does not fill the prompt
MIN_WORDS, MAX_WORDS = 50, 220  # in a chapter, about 15 to 70 s of speech at 0.3 s a word

# Each group is a list of phrases and the narration needs one of them.
Facts = list[list[str]]


def count_words(line: str) -> int:
    return len(line.split())


def check_content(narration: list[str]) -> list[str]:
    problems = []
    if not MIN_LINES <= len(narration) <= MAX_LINES:
        problems.append(
            f"the narration has {len(narration)} lines; it needs {MIN_LINES} to {MAX_LINES}"
        )
    for number, line in enumerate(narration):
        words = count_words(line)
        if words == 0 or words > MAX_LINE_WORDS:
            problems.append(
                f"line {number} has {words} words; each line needs 1 to {MAX_LINE_WORDS}"
            )
    total = sum(count_words(line) for line in narration)
    if not MIN_WORDS <= total <= MAX_WORDS:
        problems.append(
            f"the narration has {total} words in all; it needs {MIN_WORDS} to {MAX_WORDS}"
        )
    return problems


def check_facts(narration: list[str], required_facts: Facts) -> list[str]:
    """Warnings, not blockers: a strong model gets these right, and the benchmark decides whether
    the check earns a place."""
    spoken = " ".join(narration).lower()
    warnings = []
    for phrases in required_facts:
        if not any(phrase.lower() in spoken for phrase in phrases):
            wanted = " or ".join(f'"{phrase}"' for phrase in phrases)
            warnings.append(f"the narration never says {wanted}")
    return warnings


# This is a filter, not a sandbox. It stops what a model writes by mistake or because the question
# told it to, and it cannot stop code written to get around it: Manim's own modules reach os in
# ways no list of names can follow. What really limits the damage is that the code runs in a
# process of its own with a minimal environment (code_writer.sandbox_env), and a deployment
# that runs model-written code for strangers needs a container with no network on top.
ALLOWED_MODULES = {"manim", "math", "numpy"}
ALLOWED_EXACT = {"explainer.scenes.base"}
BANNED_CALLS = {
    "open", "exec", "eval", "compile", "__import__", "globals", "locals", "getattr", "setattr",
    "delattr", "vars", "input", "breakpoint",
}  # fmt: skip
# Names that mean files, processes or the network, so that `utils.file_ops.os` does not pass.
BANNED_MODULE_NAMES = {
    "os", "sys", "subprocess", "shutil", "socket", "builtins", "importlib", "ctypes", "pathlib",
    "urllib", "http", "requests",
}  # fmt: skip
# Each of these needs LaTeX, which this machine does not have, or loads files.
BANNED_MOBJECTS = {
    "Tex", "MathTex", "SVGMobject", "ImageMobject", "Title", "BulletedList", "DecimalNumber",
    "Integer", "Variable", "BraceLabel", "BarChart", "Matrix", "LabeledDot",
}  # fmt: skip


def is_beat(node: ast.AST) -> ast.expr | None:
    """The argument of `with self.beat(<arg>)`, or None when the node is not one."""
    if not isinstance(node, ast.With):
        return None
    for item in node.items:
        call = item.context_expr
        if (
            isinstance(call, ast.Call)
            and isinstance(call.func, ast.Attribute)
            and call.func.attr == "beat"
            and isinstance(call.func.value, ast.Name)
            and call.func.value.id == "self"
            and len(call.args) == 1
        ):
            return call.args[0]
    return None


def check_imports(tree: ast.Module) -> list[str]:
    problems = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            modules = [("." * node.level) + (node.module or "")]
            if any(alias.name == "*" for alias in node.names):
                problems.append(f"line {node.lineno}: import the names you use, not `*`")
        else:
            continue
        for module in modules:
            if module not in ALLOWED_EXACT and module.split(".")[0] not in ALLOWED_MODULES:
                problems.append(
                    f"line {node.lineno}: `{module}` may not be imported; "
                    "only manim, explainer.scenes.base, math and numpy may"
                )
    return problems


def check_names(tree: ast.Module) -> list[str]:
    problems = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Name):
            name = node.id
        elif isinstance(node, ast.Attribute):
            name = node.attr
        elif isinstance(node, ast.alias):  # from manim import Tex
            name = node.name.split(".")[-1]
        else:
            continue
        if name in BANNED_CALLS:
            why = "may not be used"
        elif name in BANNED_MODULE_NAMES:
            why = "may not be used: the scene touches no files, processes or network"
        elif name in BANNED_MOBJECTS:
            why = "may not be used: there is no LaTeX here, draw with text() and shapes"
        elif name.startswith("__") and name.endswith("__") and not isinstance(node, ast.alias):
            why = "may not be used: names with double underscores are off limits"
        else:
            continue
        problems.append(f"line {node.lineno}: `{name}` {why}")
    return problems


def check_scene_class(tree: ast.Module, lines: int) -> list[str]:
    classes = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.ClassDef) and node.name == "Explainer"
    ]
    if len(classes) != 1:
        return [f"the code needs exactly one class Explainer; it has {len(classes)}"]
    [scene] = classes
    problems = []
    if not any(isinstance(base, ast.Name) and base.id == "NarratedScene" for base in scene.bases):
        problems.append("class Explainer must subclass NarratedScene")
    beats = sorted(
        (node for node in ast.walk(scene) if is_beat(node) is not None), key=lambda n: n.lineno
    )
    found = [is_beat(node) for node in beats]
    if not all(isinstance(arg, ast.Constant) and type(arg.value) is int for arg in found):
        return [*problems, "self.beat needs a whole number written in the code, like self.beat(0)"]
    numbers = [arg.value for arg in found]
    if numbers != list(range(lines)):
        problems.append(
            f"the narration has {lines} lines, so the scene needs `with self.beat(0)` up to "
            f"`with self.beat({lines - 1})` once each and in that order; it has {numbers}"
        )
    return problems


def check_code(code: str, lines: int) -> list[str]:
    try:
        tree = ast.parse(code)
    except SyntaxError as error:
        return [f"line {error.lineno}: syntax error: {error.msg}"]
    problems = [*check_imports(tree), *check_names(tree), *check_scene_class(tree, lines)]
    problems = list(dict.fromkeys(problems))  # the same name used twice is one problem
    if len(problems) > MAX_PROBLEMS:
        problems = [*problems[:MAX_PROBLEMS], f"and {len(problems) - MAX_PROBLEMS} more"]
    return problems
