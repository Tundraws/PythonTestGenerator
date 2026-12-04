from engine import generator


RARE_SOURCE = """def rare_numbers(x, y):
    if x + y == 97:
        if x - y == 21:
            return 1
    return 0
"""
MARK_SOURCE = """def pass_mark(score):
    if score > 60:
        return 1
    return 0
"""
IMPOSSIBLE_SOURCE = """def impossible(x):
    if x > 0:
        if x < 0:
            return 1
    return 0
"""


def test_new_source_uses_the_same_generator():
    source = "def score(x):\n    if x >= 25:\n        return 1\n    return 0"
    report = generator.generate(source, 0, 50, "symbolic")

    assert report["summary"]["covered"] == 2
    for test in report["tests"]:
        assert test["actual"] == int(test["inputs"]["x"] >= 25)


def test_symbolic_finds_both_true_branches():
    report = generator.generate(RARE_SOURCE, 0, 100, "symbolic")
    test = next(test for test in report["tests"] if test["inputs"] == {"x": 59, "y": 38})

    assert test["actual"] == 1
    assert test["branches"] == ["if1.true", "if2.true"]
    assert test["path"] == ["x + y == 97", "x - y == 21"]
    assert report["summary"]["coverage_percent"] == 100


def test_fuzz_repeats_in_the_same_order():
    report = generator.generate(MARK_SOURCE, 0, 100, "fuzz", seed=42)
    repeat = generator.generate(MARK_SOURCE, 0, 100, "fuzz", seed=42)

    assert report["tests"] == repeat["tests"]
    assert report["summary"]["tests"] == 50
    assert len({test["inputs"]["score"] for test in report["tests"]}) == 50


def test_hybrid_runs_symbolic_first_then_fuzz():
    report = generator.generate(RARE_SOURCE, 0, 100, "hybrid")
    sources = [test["source"] for test in report["tests"]]

    assert 0 < sources.count("symbolic") <= 10
    assert "initial" in sources
    assert "fuzz" in sources
    assert sources[:sources.count("symbolic")] == ["symbolic"] * sources.count("symbolic")
    assert report["summary"]["tests"] == 50
    assert report["summary"]["coverage_percent"] == 100


def test_impossible_path_and_limit_have_different_statuses(monkeypatch):
    report = generator.generate(IMPOSSIBLE_SOURCE, -1, 1, "symbolic")

    assert report["paths"][0]["status"] == "unreachable"
    assert report["summary"]["covered"] == 3
    assert report["summary"]["total"] == 4
    assert report["summary"]["solver_calls"] == 3

    monkeypatch.setattr(generator, "SOLVER_LIMIT", 1)
    limited_report = generator.generate(IMPOSSIBLE_SOURCE, -1, 1, "symbolic")
    assert limited_report["paths"][1]["status"] == "limit"
    assert limited_report["summary"]["solver_calls"] == 1


def test_fuzz_stops_on_a_small_domain():
    report = generator.generate(MARK_SOURCE, 59, 60, "fuzz")

    assert report["summary"]["tests"] == 2
    assert report["summary"]["covered"] == 1
