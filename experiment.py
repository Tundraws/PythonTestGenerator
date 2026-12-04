from argparse import ArgumentParser
from pathlib import Path
from statistics import median

from engine.generator import DEFAULT_SEED, MODE_NAMES, MODES, generate


SEEDS = (7, 13, 21, 42, 99)


def make_report(source, minimum, maximum):
    lines = [
        "# Контрольные запуски",
        "",
        f"Общий диапазон аргументов {minimum}…{maximum}.",
        "",
        "| Режим | Начальное число | Покрытие | Проверки | Запросы к Z3 |",
        "| --- | ---: | --- | ---: | ---: |",
    ]
    coverage_by_mode = {}
    for mode in MODES:
        numbers = (DEFAULT_SEED,) if mode == "symbolic" else SEEDS
        coverage_by_mode[mode] = []
        for seed in numbers:
            summary = generate(source, minimum, maximum, mode, seed)["summary"]
            label = "-" if mode == "symbolic" else seed
            percent = summary["coverage_percent"]
            coverage = (
                f"{summary['covered']}/{summary['total']} ({percent:g} %)"
                if percent is not None else "Условий нет"
            )
            lines.append(
                f"| {MODE_NAMES[mode]} | {label} | {coverage} | "
                f"{summary['tests']} | {summary['solver_calls']} |"
            )
            if percent is not None:
                coverage_by_mode[mode].append(percent)

    for mode in ("fuzz", "hybrid"):
        values = coverage_by_mode[mode]
        if values:
            lines.append("")
            lines.append(
                f"- {MODE_NAMES[mode]}. Медиана покрытия {median(values):g} %, "
                f"диапазон {min(values):g}-{max(values):g} %."
            )
    return "\n".join(lines)


if __name__ == "__main__":
    parser = ArgumentParser(description="Сравнение режимов для функции из файла")
    parser.add_argument("source", type=Path, help="Файл с одной функцией Python")
    parser.add_argument("--minimum", type=int, default=0)
    parser.add_argument("--maximum", type=int, default=100)
    parser.add_argument("--output", type=Path, help="Файл Markdown для результатов")
    args = parser.parse_args()
    try:
        report = make_report(args.source.read_text(encoding="utf-8-sig"), args.minimum, args.maximum)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    if args.output:
        args.output.write_text(report + "\n", encoding="utf-8")
    else:
        print(report)
