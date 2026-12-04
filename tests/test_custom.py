import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient
import pytest

from app.main import app


client = TestClient(app)
ROOT = Path(__file__).resolve().parents[1]
SOURCE = """def example(x, y):
    total = x + y
    if total > 0:
        return total - 1
    return total + 1
"""


def request_custom(**changes):
    request = {
        "mode": "fuzz", "seed": 42,
        "source": SOURCE, "minimum": -1, "maximum": 1,
    }
    request.update(changes)
    return client.post("/api/runs", json=request)


@pytest.mark.parametrize("mode", ["fuzz", "symbolic", "hybrid"])
def test_custom_run_records_inputs_and_outputs_without_expected_answers(mode):
    response = request_custom(mode=mode)

    assert response.status_code == 200, response.text
    report = response.json()["result"]
    assert report["mode"] == mode
    assert report["source"] == SOURCE
    assert (report["minimum"], report["maximum"]) == (-1, 1)
    assert list(report["tests"][0]["inputs"]) == ["x", "y"]
    assert report["summary"]["covered"] == 2
    for row in report["tests"]:
        x, y = row["inputs"].values()
        total = x + y
        assert -1 <= x <= 1 and -1 <= y <= 1
        assert row["actual"] == (total - 1 if total > 0 else total + 1)
        assert "expected" not in row and "matches" not in row


@pytest.mark.parametrize("source, message", [
    ("def example(x)\n    return x", "синтаксиса"),
    ("import math\ndef example(x):\n    return x", "одной функции"),
    ("async def example(x):\n    return x", "одной функции"),
    ("@print\ndef example(x):\n    return x", "Декораторы"),
    ("def example(x: int):\n    return x", "аннотации"),
    ("def example(x=0):\n    return x", "без значений по умолчанию"),
    ("def example(x, x):\n    return x", "должны различаться"),
    ("def example(a, b, c, d):\n    return a", "трёх аргументов"),
    ("def example(x):\n    return x\n    print(x)", "Недопустимая инструкция"),
    ("def example(x):\n    while x < 0:\n        x = x + 1\n    return x", "Недопустимая инструкция"),
    ("def example(x):\n    return abs(x)", "числовое выражение"),
    ("def example(x):\n    return x.real", "числовое выражение"),
    ("def example(x):\n    return x / 2", "числовое выражение"),
    ("def example(x):\n    return x // 2", "числовое выражение"),
    ("def example(x):\n    return x % 2", "числовое выражение"),
    ("def example(x):\n    return x ** 2", "числовое выражение"),
    ("def example(x):\n    if x < 0:\n        return x", "На каждом пути"),
    ("def example(x):\n    if x < 0:\n        y = x\n    return y", "переменная «y» не задана"),
    ("def example(x):\n    return 9007199254740992", "Ответ функции слишком велик"),
    (SOURCE + "#" * 2500, "2500 символов"),
    ("def example(x):\n    return " + "+" * 30 + "x", "вложенность"),
    ("def example(x):\n" + "    if x < 0:\n        x = -x\n" * 9 + "    return x", "8 условий"),
])
def test_custom_rejects_malformed_or_unsupported_functions(source, message):
    response = request_custom(source=source)

    assert response.status_code == 422
    assert message in response.json()["detail"]


@pytest.mark.parametrize("changes, message", [
    ({"minimum": None}, "обе границы"),
    ({"minimum": 2}, "Нижняя граница"),
    ({"minimum": -1_000_001}, "Границы должны быть целыми"),
    ({"minimum": True}, "Границы должны быть целыми"),
    ({"maximum": 1.5}, "Границы должны быть целыми"),
])
def test_custom_rejects_invalid_bounds(changes, message):
    response = request_custom(**changes)

    assert response.status_code == 422
    assert message in response.json()["detail"]


@pytest.mark.parametrize("mode", ["fuzz", "symbolic", "hybrid"])
def test_custom_integer_arithmetic_matches_python(mode):
    source = """def example(x):
    product = x * x
    if x < 0:
        return product - x
    return product + x
"""

    response = request_custom(source=source, mode=mode, minimum=-6, maximum=6)
    assert response.status_code == 200, response.text
    report = response.json()["result"]
    assert report["summary"]["covered"] == 2
    for row in report["tests"]:
        x = row["inputs"]["x"]
        assert row["actual"] == x * x + abs(x)
        assert row["branches"] == ["if1.true" if x < 0 else "if1.false"]


def test_custom_pytest_reproduces_the_recorded_outputs():
    source = SOURCE + '# """ \'\\n\n'
    response = request_custom(source=source, minimum=-1, maximum=-1)

    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["result"]["summary"]["tests"] == 1
    assert "((-1, -1), -1)" in payload["pytest"]
    assert repr(source) in payload["pytest"]
    env = os.environ.copy()
    env["PYTEST_DISABLE_PLUGIN_AUTOLOAD"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    with TemporaryDirectory(prefix="course-custom-export-") as directory:
        test_file = Path(directory) / "test_recorded.py"
        test_file.write_text(payload["pytest"], encoding="utf-8")
        result = subprocess.run(
            [
                sys.executable, "-B", "-m", "pytest", "-q", "-p", "no:cacheprovider",
                "--rootdir", directory, str(test_file),
            ],
            cwd=ROOT, env=env, encoding="utf-8", capture_output=True, timeout=30,
        )

    assert result.returncode == 0, result.stdout + result.stderr
    assert "1 passed" in result.stdout
