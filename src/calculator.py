"""Deterministic expression evaluator shared by all five methods."""

import ast
import operator


FUNCTIONS = {
    "abs": abs, "min": min, "max": max, "round": round,
    "choose": lambda predicate, yes, no: yes if predicate else no,
}
ARITHMETIC = {
    ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
    ast.Div: operator.truediv, ast.FloorDiv: operator.floordiv,
}
COMPARISON = {
    ast.Eq: operator.eq, ast.NotEq: operator.ne, ast.Lt: operator.lt,
    ast.LtE: operator.le, ast.Gt: operator.gt, ast.GtE: operator.ge,
}


def parse(expression):
    tree = ast.parse(expression, mode="eval").body
    if sum(1 for _ in ast.walk(tree)) > 100:
        raise ValueError("Expression exceeds the allowed complexity.")
    return tree


def dependencies(expression):
    return {node.id for node in ast.walk(parse(expression))
            if isinstance(node, ast.Name) and node.id not in FUNCTIONS}


def evaluate(expression, values):
    def visit(node):
        if isinstance(node, ast.Constant) and type(node.value) in (str, int, float, bool):
            return node.value
        if isinstance(node, ast.Name):
            return values[node.id]
        if isinstance(node, ast.BinOp) and type(node.op) in ARITHMETIC:
            return ARITHMETIC[type(node.op)](visit(node.left), visit(node.right))
        if isinstance(node, ast.Compare) and len(node.ops) == 1 and type(node.ops[0]) in COMPARISON:
            return COMPARISON[type(node.ops[0])](visit(node.left), visit(node.comparators[0]))
        if isinstance(node, ast.BoolOp):
            terms = (visit(value) for value in node.values)
            return all(terms) if isinstance(node.op, ast.And) else any(terms)
        if isinstance(node, ast.UnaryOp):
            if isinstance(node.op, ast.Not):
                return not visit(node.operand)
            if isinstance(node.op, ast.USub):
                return -visit(node.operand)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and not node.keywords:
            func = FUNCTIONS.get(node.func.id)
            if func:
                return func(*(visit(arg) for arg in node.args))
        raise ValueError(f"Unsupported expression element: {type(node).__name__}")

    return visit(parse(expression))


def atom(text):
    if not isinstance(text, str):
        return text
    try:
        return int(text)
    except ValueError:
        try:
            return float(text)
        except ValueError:
            return text


def display(value):
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)
