def pytest_file(report):
    rows = []
    for test in report["tests"]:
        values = tuple(test["inputs"].values())
        rows.append(f"    ({values!r}, {test['actual']!r}),")

    cases = "\n".join(rows)
    source = report["source"]
    return (
        "import pytest\n\n"
        "from engine.program import Program\n\n\n"
        "# Повтор результатов сохранённого запуска.\n"
        f"PROGRAM = Program({source!r})\n"
        "CASES = [\n"
        f"{cases}\n"
        "]\n\n\n"
        '@pytest.mark.parametrize("values, recorded", CASES)\n'
        "def test_recorded_result(values, recorded):\n"
        "    actual, _ = PROGRAM.execute(values)\n"
        '    assert actual == recorded, f"Вход {values}: было {recorded}, получено {actual}"\n'
    )
