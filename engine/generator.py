from random import Random
from time import perf_counter

import z3

from engine.program import Program


MODE_NAMES = {
    "fuzz": "Фаззинг",
    "symbolic": "Символьное исполнение",
    "hybrid": "Совместный режим",
}
MODES = tuple(MODE_NAMES)
TEST_LIMIT = 50
SOLVER_LIMIT = 30
SOLVER_TIMEOUT_MS = 100
HYBRID_SYMBOLIC_LIMIT = 10
FUZZ_ATTEMPT_LIMIT = 500
DEFAULT_SEED = 42
MAX_BOUND = 1_000_000


class Run:
    def __init__(self, program, minimum, maximum):
        self.program = program
        self.minimum = minimum
        self.maximum = maximum
        self.tests = []
        self.seen = set()
        self.covered = set()

    def add_test(self, values, source, path=None):
        if values in self.seen or len(self.tests) >= TEST_LIMIT:
            return

        actual, branches = self.program.execute(values)
        self.seen.add(values)
        self.covered.update(branches)
        self.tests.append({
            "inputs": dict(zip(self.program.parameter_names, values, strict=True)),
            "source": source,
            "actual": actual,
            "branches": branches,
            "path": path or [],
        })


def fuzz(run, seed):
    rng = Random(seed)
    start_values = dict.fromkeys((run.minimum, (run.minimum + run.maximum) // 2, run.maximum))
    initial_inputs = [(value,) * len(run.program.parameter_names) for value in start_values]
    corpus = sorted(run.seen.union(initial_inputs))
    for values in initial_inputs:
        run.add_test(values, "initial")

    for _ in range(FUZZ_ATTEMPT_LIMIT):
        if len(run.tests) >= TEST_LIMIT:
            break
        if corpus and rng.randrange(2) == 0:
            candidate = list(rng.choice(corpus))
            index = rng.randrange(len(candidate))
            candidate[index] = rng.randint(run.minimum, run.maximum)
        else:
            candidate = [
                rng.randint(run.minimum, run.maximum)
                for name in run.program.parameter_names
            ]

        values = tuple(candidate)
        before = len(run.covered)
        run.add_test(values, "fuzz")
        if len(run.covered) > before and values not in corpus:
            corpus.append(values)


def symbolic(run, test_limit):
    context = z3.Context()
    solver = z3.Solver(ctx=context)
    solver.set(timeout=SOLVER_TIMEOUT_MS)
    variables = {}
    for name in run.program.parameter_names:
        variable = z3.Int(name, ctx=context)
        variables[name] = variable
        solver.add(variable >= run.minimum, variable <= run.maximum)

    paths = []
    calls = 0
    for path in run.program.symbolic_paths(variables):
        labels = [label for label, _ in path]
        result = {"conditions": labels}
        paths.append(result)

        if calls >= SOLVER_LIMIT or len(run.tests) >= test_limit:
            result["status"] = "limit"
            break

        solver.push()
        solver.add(*(check for _, check in path))
        answer = solver.check()
        calls += 1
        if answer == z3.sat:
            model = solver.model()
            values = tuple(
                model.eval(variable, model_completion=True).as_long()
                for variable in variables.values()
            )
            run.add_test(values, "symbolic", labels)
            result["status"] = "reachable"
        elif answer == z3.unsat:
            result["status"] = "unreachable"
        else:
            result["status"] = "unfinished"
        solver.pop()

    return paths, calls


def generate(source, minimum, maximum, mode, seed=DEFAULT_SEED):
    if mode not in MODES:
        raise ValueError("Неизвестный режим запуска.")
    if source is None or not source.strip():
        raise ValueError("Введите текст функции.")
    if minimum is None or maximum is None:
        raise ValueError("Укажите обе границы диапазона.")
    if minimum > maximum:
        raise ValueError("Нижняя граница не должна быть больше верхней.")
    if not -MAX_BOUND <= minimum <= maximum <= MAX_BOUND:
        raise ValueError("Границы должны быть целыми числами между -1 000 000 и 1 000 000.")

    program = Program(source)
    started = perf_counter()
    run = Run(program, minimum, maximum)
    paths, calls = [], 0
    if mode == "symbolic":
        paths, calls = symbolic(run, TEST_LIMIT)
    elif mode == "hybrid":
        paths, calls = symbolic(run, HYBRID_SYMBOLIC_LIMIT)
        fuzz(run, seed)
    else:
        fuzz(run, seed)

    total = 2 * len(run.program.branches)
    covered = len(run.covered)
    return {
        "function": program.function.name,
        "source": source,
        "minimum": minimum,
        "maximum": maximum,
        "mode": mode,
        "seed": seed,
        "tests": run.tests,
        "branches": run.program.branches,
        "paths": paths,
        "summary": {
            "tests": len(run.tests),
            "covered": covered,
            "total": total,
            "coverage_percent": round(100 * covered / total, 2) if total else None,
            "solver_calls": calls,
            "duration_ms": round((perf_counter() - started) * 1000, 3),
        },
    }
