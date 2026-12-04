import ast
from operator import add, eq, ge, gt, le, lt, mul, ne, sub

import z3


ARITHMETIC = {ast.Add: add, ast.Sub: sub, ast.Mult: mul}
COMPARISONS = {
    ast.Eq: eq,
    ast.NotEq: ne,
    ast.Lt: lt,
    ast.LtE: le,
    ast.Gt: gt,
    ast.GtE: ge,
}
MAX_SOURCE_LENGTH = 2500
MAX_SOURCE_DEPTH = 24
MAX_BRANCHES = 8
MAX_SAFE_INTEGER = 2**53 - 1
MAX_PRODUCT_BITS = 4096


def number(node, variables):
    if node is None:
        raise ValueError("Функция должна вернуть целое число.")
    if isinstance(node, ast.Constant) and type(node.value) is int:
        return node.value
    if isinstance(node, ast.Name):
        if node.id not in variables:
            raise ValueError(f"На строке {node.lineno} переменная «{node.id}» не задана.")
        return variables[node.id]
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
        value = number(node.operand, variables)
        return -value if isinstance(node.op, ast.USub) else value
    if isinstance(node, ast.BinOp):
        operator = type(node.op)
        if operator in ARITHMETIC:
            left = number(node.left, variables)
            right = number(node.right, variables)
            result = ARITHMETIC[operator](left, right)
            if operator is ast.Mult and type(result) is int and result.bit_length() > MAX_PRODUCT_BITS:
                raise ValueError(f"Слишком большое произведение на строке {node.lineno}.")
            return result
    raise ValueError(f"Недопустимое числовое выражение на строке {node.lineno}.")


def condition(node, variables):
    if isinstance(node, ast.Compare) and len(node.ops) == 1:
        operation = COMPARISONS.get(type(node.ops[0]))
        if operation:
            left = number(node.left, variables)
            right = number(node.comparators[0], variables)
            return operation(left, right)
    raise ValueError(f"Ожидалось сравнение двух чисел на строке {node.lineno}.")


def assign(statement, variables):
    if len(statement.targets) != 1 or not isinstance(statement.targets[0], ast.Name):
        raise ValueError(f"Ожидалось присваивание одной переменной на строке {statement.lineno}.")
    variables[statement.targets[0].id] = number(statement.value, variables)


def check_size(tree):
    stack = [(tree, 1)]
    branches = []
    while stack:
        node, depth = stack.pop()
        if depth > MAX_SOURCE_DEPTH:
            raise ValueError("Слишком глубокая вложенность кода или выражений.")
        if isinstance(node, ast.If):
            branches.append(node)
            if len(branches) > MAX_BRANCHES:
                raise ValueError(f"Допустимо не больше {MAX_BRANCHES} условий if.")
        stack.extend((child, depth + 1) for child in ast.iter_child_nodes(node))
    return sorted(branches, key=lambda node: node.lineno)


def check_block(statements, names):
    # Нулевые значения для проверки выражений и уже заданных имён.
    variables = dict.fromkeys(names, 0)
    returns = False
    for statement in statements:
        if isinstance(statement, ast.Assign):
            assign(statement, variables)
            variables[statement.targets[0].id] = 0
        elif isinstance(statement, ast.Return):
            number(statement.value, variables)
            returns = True
        elif isinstance(statement, ast.If):
            condition(statement.test, variables)
            yes_names, yes_returns = check_block(statement.body, variables)
            no_names, no_returns = check_block(statement.orelse, variables)

            # Имена на путях, которые продолжаются после условия.
            if yes_returns:
                variables = dict.fromkeys(no_names, 0)
            elif no_returns:
                variables = dict.fromkeys(yes_names, 0)
            else:
                variables = dict.fromkeys(yes_names & no_names, 0)
            returns = returns or (yes_returns and no_returns)
        else:
            raise ValueError(f"Недопустимая инструкция на строке {statement.lineno}.")
    return variables.keys(), returns


class Program:
    def __init__(self, source, *, custom=True):
        # Совместимость с выгруженными ранее файлами pytest.
        if len(source) > MAX_SOURCE_LENGTH:
            raise ValueError(f"Длина кода не должна превышать {MAX_SOURCE_LENGTH} символов.")
        try:
            tree = ast.parse(source)
        except SyntaxError as error:
            raise ValueError(f"Ошибка синтаксиса на строке {error.lineno or 1}.") from None
        except (UnicodeError, RecursionError):
            raise ValueError("Не удалось разобрать код функции.") from None
        if len(tree.body) != 1 or not isinstance(tree.body[0], ast.FunctionDef):
            raise ValueError("Ожидалось определение одной функции.")

        self.function = tree.body[0]
        args = self.function.args
        if args.defaults or args.posonlyargs or args.kwonlyargs or args.vararg or args.kwarg:
            raise ValueError("В учебной функции нужны простые аргументы без значений по умолчанию.")
        self.parameter_names = [arg.arg for arg in args.args]
        if self.function.decorator_list or getattr(self.function, "type_params", []):
            raise ValueError("Декораторы и параметры типа не поддерживаются.")
        if self.function.returns or any(arg.annotation for arg in args.args):
            raise ValueError("Уберите аннотации типов из определения функции.")
        if not 1 <= len(self.parameter_names) <= 3:
            raise ValueError("Укажите от одного до трёх аргументов.")
        if len(set(self.parameter_names)) != len(self.parameter_names):
            raise ValueError("Имена аргументов должны различаться.")
        branches = check_size(tree)
        _, returns = check_block(self.function.body, self.parameter_names)
        if not returns:
            raise ValueError("На каждом пути нужен return с целым числом.")

        self.branch_names = {node: f"if{index}" for index, node in enumerate(branches, start=1)}
        self.branches = [
            {"id": name, "line": node.lineno, "condition": ast.unparse(node.test)}
            for node, name in self.branch_names.items()
        ]

    def execute(self, inputs):
        variables = dict(zip(self.parameter_names, inputs, strict=True))
        visited = []
        result = self._execute_block(self.function.body, variables, visited)
        if result is None:
            raise ValueError("Функция должна вернуть целое число.")
        if abs(result) > MAX_SAFE_INTEGER:
            raise ValueError("Ответ функции слишком велик для точного отображения.")
        return result, visited

    def _execute_block(self, statements, variables, visited):
        for statement in statements:
            if isinstance(statement, ast.Assign):
                assign(statement, variables)
            elif isinstance(statement, ast.Return):
                return number(statement.value, variables)
            elif isinstance(statement, ast.If):
                name = self.branch_names[statement]
                if condition(statement.test, variables):
                    visited.append(f"{name}.true")
                    branch = statement.body
                else:
                    visited.append(f"{name}.false")
                    branch = statement.orelse
                result = self._execute_block(branch, variables, visited)
                if result is not None:
                    return result
            else:
                raise ValueError(f"Недопустимая инструкция на строке {statement.lineno}.")
        return None

    def symbolic_paths(self, variables):
        yield from self._walk(self.function.body, variables.copy(), [])

    def _walk(self, statements, variables, path):
        for index, statement in enumerate(statements):
            if isinstance(statement, ast.Assign):
                assign(statement, variables)
            elif isinstance(statement, ast.Return):
                yield path
                return
            elif isinstance(statement, ast.If):
                check = condition(statement.test, variables)
                label = ast.unparse(statement.test)
                tail = statements[index + 1:]
                opposite = not check if type(check) is bool else z3.Not(check)
                yield from self._walk(statement.body + tail, variables.copy(), path + [(label, check)])
                yield from self._walk(statement.orelse + tail, variables.copy(), path + [(f"не ({label})", opposite)])
                return
        yield path
