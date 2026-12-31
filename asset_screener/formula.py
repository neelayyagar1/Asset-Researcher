"""The formula language criteria are written in.

Every built-in criterion is a one-line formula in this language, and so
is every criterion a reader writes for themselves. There is one engine
and the built-ins run on it, which is the only honest way to promise
that a reader's own criterion is a first-class one: the library is the
proof the language is sufficient.

WHAT A FORMULA IS

An arithmetic expression over line items:

    operating_income / revenue
    market_cap / pos(net_income)
    cagr(revenue, 5)
    avg(roic, 5) - std(roic, 5)

A bare line item means "now": the trailing twelve months for a flow,
the latest balance sheet for a stock. History is reached through
functions - `fy(x, 2)` is x two fiscal years ago, `avg(x, 5)` its
five-year mean, `prev(x)` the same thing one year earlier.

WHAT IT IS NOT

It is not Python and is never executed as Python. The text is parsed to
a syntax tree, every node is checked against a short whitelist, and the
tree is walked by the evaluator below. There is no attribute access, no
subscripting, no strings, no lambdas, no comprehensions and no names
beyond the line items, the criteria and the functions listed here - so
there is nothing to reach the interpreter through. That matters because
the formulas come from a text box.

MISSING VALUES

A missing input makes the result missing, never zero. Division by zero
is missing. A ratio that would be meaningless (a P/E on negative
earnings) is made missing on purpose with `pos()`. The screen then
shows how many companies a criterion could be computed for, and a
missing value is never ranked as a low one.
"""

from __future__ import annotations

import ast
import math
import statistics
from typing import Callable

MAX_LENGTH = 600
MAX_NODES = 250
MAX_WINDOW = 20


class FormulaError(ValueError):
    """A formula that cannot be parsed or names something unknown.

    The message is written for the person who typed the formula."""


# Functions whose first argument is an EXPRESSION evaluated at other
# periods, not a value. They receive the syntax tree.
_PERIOD_FUNCTIONS = frozenset({
    "fy", "prev", "now", "avg", "med", "std", "lo", "hi", "total",
    "cagr", "slope", "chg", "growth", "count",
})
_VALUE_FUNCTIONS = frozenset({
    "pos", "nz", "coalesce", "na", "clip", "abs", "sqrt", "ln",
    "least", "greatest", "b", "if_",
})
FUNCTIONS = _PERIOD_FUNCTIONS | _VALUE_FUNCTIONS

_BINARY = {
    ast.Add: lambda a, b: a + b,
    ast.Sub: lambda a, b: a - b,
    ast.Mult: lambda a, b: a * b,
}
_COMPARE = {
    ast.Lt: lambda a, b: a < b,
    ast.LtE: lambda a, b: a <= b,
    ast.Gt: lambda a, b: a > b,
    ast.GtE: lambda a, b: a >= b,
    ast.Eq: lambda a, b: a == b,
    ast.NotEq: lambda a, b: a != b,
}
_ALLOWED_NODES = (
    ast.Expression, ast.BinOp, ast.UnaryOp, ast.Compare, ast.BoolOp,
    ast.IfExp, ast.Call, ast.Name, ast.Constant, ast.Load,
    ast.Add, ast.Sub, ast.Mult, ast.Div, ast.Pow, ast.USub, ast.UAdd,
    ast.Not, ast.And, ast.Or,
    ast.Lt, ast.LtE, ast.Gt, ast.GtE, ast.Eq, ast.NotEq,
)


def parse(text: str) -> ast.Expression:
    """Parse and validate. Raises FormulaError with a readable reason."""
    if not isinstance(text, str) or not text.strip():
        raise FormulaError("The formula is empty.")
    if len(text) > MAX_LENGTH:
        raise FormulaError(
            f"The formula is {len(text)} characters; the limit is {MAX_LENGTH}."
        )
    try:
        tree = ast.parse(text.strip(), mode="eval")
    except SyntaxError as problem:
        raise FormulaError(
            f"The formula does not parse: {problem.msg}."
        ) from None
    count = 0
    for node in ast.walk(tree):
        count += 1
        if count > MAX_NODES:
            raise FormulaError("The formula is too long to evaluate.")
        if not isinstance(node, _ALLOWED_NODES):
            raise FormulaError(
                f"{type(node).__name__} is not part of the formula "
                f"language. Formulas are arithmetic over line items and "
                f"the listed functions."
            )
        if isinstance(node, ast.Constant):
            if isinstance(node.value, bool) or not isinstance(
                node.value, (int, float)
            ):
                raise FormulaError(
                    "Only numbers can be written in a formula."
                )
        if isinstance(node, ast.Call):
            if not isinstance(node.func, ast.Name):
                raise FormulaError("Only the listed functions can be called.")
            if node.func.id not in FUNCTIONS:
                raise FormulaError(
                    f"'{node.func.id}' is not a function. The functions "
                    f"are: {', '.join(sorted(FUNCTIONS))}."
                )
            if node.keywords:
                raise FormulaError(
                    "Functions take their arguments by position."
                )
    return tree


def names_in(tree: ast.AST) -> set[str]:
    """Every line item or criterion a formula reads."""
    called = {
        node.func.id for node in ast.walk(tree)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
    }
    return {
        node.id for node in ast.walk(tree)
        if isinstance(node, ast.Name) and node.id not in called
    } | {
        node.id for node in ast.walk(tree)
        if isinstance(node, ast.Name) and node.id in called
        and node.id not in FUNCTIONS
    }


def _finite(value):
    if value is None:
        return None
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        try:
            return value if math.isfinite(value) else None
        except OverflowError:
            # An integer too large to be a float. Python's integers have
            # no ceiling, so a formula can build one; it is not a figure.
            return None
    return None


class Scope:
    """Evaluates formulas for ONE company.

    `lookup(name, mode, offset)` supplies a raw line item:
      mode "now", offset j   the current value j years back
      mode "fy",  offset k   the fiscal year k years back
      mode "year", offset j  as "now", with every flow read from the
                             last fiscal year instead of the trailing
                             twelve months
    `basis(name)` says how a line item's current value was built: "TTM",
    "FY" or "MRQ". It is what lets a formula notice that it has set one
    line's trailing twelve months against another line's last fiscal
    year, and read both from the year instead.
    `scalars` are values that exist only now: the price, a momentum
    reading, an uploaded column. `definitions` are named formulas -
    derived line items and criteria - that other formulas may read.
    """

    def __init__(
        self,
        lookup: Callable[[str, str, int], float | None],
        raw_names: frozenset[str] | set[str],
        scalars: dict[str, float | None],
        definitions: dict[str, ast.Expression],
        basis: Callable[[str], str | None] | None = None,
        same_company: Callable[[int, int], bool] | None = None,
    ) -> None:
        # Whether two fiscal years, counted back from the last, describe
        # one company (fundamentals.Fundamentals.same_company).
        self._same_company = same_company
        self._lookup = lookup
        self._raw = raw_names
        self._scalars = scalars
        self._definitions = definitions
        self._basis = basis
        self._memo: dict[tuple[str, str, int], float | None] = {}
        # The line items each remembered definition read as "now".
        self._memo_reads: dict[tuple[str, str, int], frozenset[str]] = {}
        self._reads: set[str] = set()
        self._stack: list[str] = []
        # Whether the last formula evaluated was read from the fiscal year.
        self.from_year = False

    # ------------------------------------------------------------ names

    def value(self, name: str, mode: str = "now", offset: int = 0):
        """A named value at a period. Raises FormulaError if unknown."""
        inside_itself = bool(self._stack) and self._stack[-1] == name
        if name in self._definitions and not inside_itself:
            key = (name, mode, offset)
            if key in self._memo:
                self._reads |= self._memo_reads[key]
                return self._memo[key]
            if name in self._stack:
                chain = " -> ".join(self._stack + [name])
                raise FormulaError(f"Circular definition: {chain}.")
            self._stack.append(name)
            outer, self._reads = self._reads, set()
            try:
                result = _finite(
                    self._eval(self._definitions[name].body, mode, offset)
                )
            finally:
                self._stack.pop()
                mine, self._reads = self._reads, outer
            if isinstance(result, bool):
                result = 1.0 if result else 0.0
            self._memo[key] = result
            self._memo_reads[key] = frozenset(mine)
            self._reads |= mine
            return result
        # A definition that names itself means the raw line item under
        # it: `gross_profit: coalesce(gross_profit, revenue - cogs)`.
        if name in self._raw:
            found = _finite(self._lookup(name, mode, offset))
            if mode == "now" and found is not None:
                self._reads.add(name)
            return found
        if name in self._scalars:
            if mode in ("now", "year") and offset == 0:
                return _finite(self._scalars[name])
            return None
        raise FormulaError(
            f"'{name}' is not a line item, a criterion or a function."
        )

    def evaluate(self, tree: ast.Expression) -> float | None:
        """A whole formula, now. Booleans come back as 1.0 or 0.0.

        Some lines are filed once a year. Interest paid is, for most
        companies, and so is the dividend declared. A formula that read
        one of those beside a line that is filed every quarter would
        divide last year's figure by the twelve months to last quarter.
        Where that would happen the whole formula is read from the last
        fiscal year instead, so both sides describe the same period.
        """
        outer, self._reads = self._reads, set()
        self.from_year = False
        try:
            result = _finite(self._eval(tree.body, "now", 0))
            if self._mixed(self._reads):
                result = _finite(self._eval(tree.body, "year", 0))
                self.from_year = True
        finally:
            self._reads = outer
        if isinstance(result, bool):
            return 1.0 if result else 0.0
        return None if result is None else float(result)

    def at_year(self, tree: ast.Expression, years_back: int) -> float | None:
        """A whole formula as it read at a fiscal year end, `years_back`
        years before the last one. For a ratio's own history: the same
        arithmetic on each year's figures."""
        outer, self._reads = self._reads, set()
        try:
            result = _finite(self._eval(tree.body, "fy", years_back))
        finally:
            self._reads = outer
        if isinstance(result, bool):
            return 1.0 if result else 0.0
        return None if result is None else float(result)

    def _test(self, node: ast.AST, mode: str, offset: int):
        """A condition. What it reads decides which branch is taken and
        is not part of the figure, so it has no say in which period the
        figure is read from: debt is checked against the interest on
        it, and that check being a year old is no reason to read
        earnings a year old as well."""
        outer, self._reads = self._reads, set()
        try:
            return self._eval(node, mode, offset)
        finally:
            self._reads = outer

    def _mixed(self, names: set[str]) -> bool:
        if self._basis is None:
            return False
        bases = {self._basis(name) for name in names}
        return "TTM" in bases and "FY" in bases

    # ------------------------------------------------------- evaluation

    def _eval(self, node: ast.AST, mode: str, offset: int):
        if isinstance(node, ast.Constant):
            # As a float, always. A whole number of any length is legal
            # Python and overflows the first time it meets a float.
            try:
                return _finite(float(node.value))
            except OverflowError:
                return None
        if isinstance(node, ast.Name):
            return self.value(node.id, mode, offset)
        if isinstance(node, ast.UnaryOp):
            operand = self._eval(node.operand, mode, offset)
            if operand is None:
                return None
            if isinstance(node.op, ast.USub):
                return -operand
            if isinstance(node.op, ast.Not):
                return not operand
            return +operand
        if isinstance(node, ast.BinOp):
            left = self._eval(node.left, mode, offset)
            right = self._eval(node.right, mode, offset)
            if left is None or right is None:
                return None
            if isinstance(node.op, ast.Div):
                return None if right == 0 else left / right
            if isinstance(node.op, ast.Pow):
                # In floating point, always. Integer exponentiation is
                # exact and unbounded: `10 ** 10 ** 10` typed into the
                # formula box would occupy the server until it ran out of
                # memory. A float overflows instead, in constant time.
                try:
                    result = float(left) ** float(right)
                except (OverflowError, ZeroDivisionError, ValueError):
                    return None
                return None if isinstance(result, complex) else _finite(result)
            return _finite(_BINARY[type(node.op)](left, right))
        if isinstance(node, ast.Compare):
            left = self._eval(node.left, mode, offset)
            for op, right_node in zip(node.ops, node.comparators):
                right = self._eval(right_node, mode, offset)
                if left is None or right is None:
                    return None
                if not _COMPARE[type(op)](left, right):
                    return False
                left = right
            return True
        if isinstance(node, ast.BoolOp):
            values = [self._eval(v, mode, offset) for v in node.values]
            # Three-valued, so an unknown input cannot be read as a pass.
            if isinstance(node.op, ast.And):
                if any(v is not None and not v for v in values):
                    return False
                return None if any(v is None for v in values) else True
            if any(v for v in values if v is not None):
                return True
            return None if any(v is None for v in values) else False
        if isinstance(node, ast.IfExp):
            test = self._test(node.test, mode, offset)
            if test is None:
                return None
            return self._eval(node.body if test else node.orelse, mode, offset)
        if isinstance(node, ast.Call):
            return self._call(node, mode, offset)
        raise FormulaError(f"{type(node).__name__} cannot be evaluated.")

    def _window(self, node: ast.Call, position: int, default: int | None = None) -> int:
        if len(node.args) <= position:
            if default is None:
                raise FormulaError(
                    f"{node.func.id}() needs a number of years."
                )
            return default
        arg = node.args[position]
        if not isinstance(arg, ast.Constant) or not isinstance(arg.value, int) \
                or isinstance(arg.value, bool):
            raise FormulaError(
                f"The number of years in {node.func.id}() must be a whole "
                f"number written out, such as {node.func.id}(revenue, 5)."
            )
        if not 0 <= arg.value <= MAX_WINDOW:
            raise FormulaError(
                f"{node.func.id}() can look back at most {MAX_WINDOW} years."
            )
        return arg.value

    def _history(self, expr: ast.AST, offset: int, years: int) -> list | None:
        """`years` fiscal-year values, newest first, or None if any is
        missing. A five-year average over three years of data is a
        different statistic and is not offered under the same name."""
        values = [self._eval(expr, "fy", offset + i) for i in range(years)]
        if any(v is None for v in values):
            return None
        return [float(v) for v in values]

    def _call(self, node: ast.Call, mode: str, offset: int):
        name = node.func.id
        args = node.args
        if name in _PERIOD_FUNCTIONS:
            if not args:
                raise FormulaError(f"{name}() needs something to measure.")
            expr = args[0]
            if name == "fy":
                return self._eval(expr, "fy", offset + self._window(node, 1, 0))
            if name == "now":
                return self._eval(expr, "year" if mode == "year" else "now", offset)
            if name == "prev":
                return self._eval(expr, mode, offset + self._window(node, 1, 1))
            if name == "chg":
                back = self._window(node, 1, 1)
                current = self._eval(expr, mode, offset)
                before = self._eval(expr, mode, offset + back)
                if current is None or before is None:
                    return None
                return current - before
            if name == "growth":
                back = self._window(node, 1, 1)
                current = self._eval(expr, mode, offset)
                before = self._eval(expr, mode, offset + back)
                if current is None or before is None or before <= 0:
                    return None
                return current / before - 1
            if name == "cagr":
                years = self._window(node, 1)
                if years < 1:
                    raise FormulaError("cagr() needs at least one year.")
                if self._same_company and not self._same_company(offset, offset + years):
                    return None
                last = self._eval(expr, "fy", offset)
                first = self._eval(expr, "fy", offset + years)
                # A compound rate between a negative and a positive value
                # is not a number anybody means.
                if last is None or first is None or last <= 0 or first <= 0:
                    return None
                return (last / first) ** (1 / years) - 1
            years = self._window(node, 1)
            if years < 1:
                raise FormulaError(f"{name}() needs at least one year.")
            history = self._history(expr, offset, years)
            if name == "count":
                values = [self._eval(expr, "fy", offset + i) for i in range(years)]
                return float(sum(1 for v in values if v))
            if history is None:
                return None
            if name == "avg":
                return sum(history) / len(history)
            if name == "med":
                return statistics.median(history)
            if name == "total":
                return sum(history)
            if name == "lo":
                return min(history)
            if name == "hi":
                return max(history)
            if name == "std":
                return statistics.pstdev(history) if len(history) > 1 else None
            if name == "slope":
                # Least-squares change per year, oldest to newest.
                if len(history) < 3:
                    return None
                ys = list(reversed(history))
                n = len(ys)
                mean_x = (n - 1) / 2
                mean_y = sum(ys) / n
                denominator = sum((i - mean_x) ** 2 for i in range(n))
                return sum(
                    (i - mean_x) * (y - mean_y) for i, y in enumerate(ys)
                ) / denominator
        # Value functions.
        if name == "na":
            return None
        if name == "coalesce":
            for arg in args:
                value = self._eval(arg, mode, offset)
                if value is not None:
                    return value
            return None
        if name == "if_":
            if len(args) != 3:
                raise FormulaError("if_() takes a test and two outcomes.")
            test = self._test(args[0], mode, offset)
            if test is None:
                return None
            return self._eval(args[1] if test else args[2], mode, offset)
        values = [self._eval(arg, mode, offset) for arg in args]
        if name == "nz":
            self._arity(name, values, 1)
            return 0.0 if values[0] is None else values[0]
        if name == "b":
            # An unknown test is unknown, not failed. It used to count as
            # 0, which scored a missing comparison as a point lost.
            self._arity(name, values, 1)
            if values[0] is None:
                return None
            return 1.0 if values[0] else 0.0
        if any(v is None for v in values):
            return None
        if name == "pos":
            self._arity(name, values, 1)
            return values[0] if values[0] > 0 else None
        if name == "abs":
            self._arity(name, values, 1)
            return abs(values[0])
        if name == "sqrt":
            self._arity(name, values, 1)
            return math.sqrt(values[0]) if values[0] >= 0 else None
        if name == "ln":
            self._arity(name, values, 1)
            return math.log(values[0]) if values[0] > 0 else None
        if name == "clip":
            self._arity(name, values, 3)
            return max(values[1], min(values[2], values[0]))
        if name == "least":
            if not values:
                raise FormulaError("least() needs at least one value.")
            return min(values)
        if name == "greatest":
            if not values:
                raise FormulaError("greatest() needs at least one value.")
            return max(values)
        raise FormulaError(f"'{name}' is not a function.")

    @staticmethod
    def _arity(name: str, values: list, wanted: int) -> None:
        if len(values) != wanted:
            plural = "value" if wanted == 1 else "values"
            raise FormulaError(f"{name}() takes {wanted} {plural}.")


# What the formula box shows a reader. One line each, in the order a
# person would reach for them.
FUNCTION_HELP = (
    ("fy(x, n)", "x in the fiscal year n years back; fy(x) is the last full year"),
    ("prev(x, n)", "x one period earlier (n periods if given)"),
    ("growth(x, n)", "x over its value n years earlier, minus one"),
    ("chg(x, n)", "x minus its value n years earlier"),
    ("cagr(x, n)", "compound annual growth of x over n fiscal years"),
    ("avg(x, n)", "mean of x over the last n fiscal years"),
    ("med(x, n)", "median of x over the last n fiscal years"),
    ("std(x, n)", "standard deviation of x over the last n fiscal years"),
    ("lo(x, n) / hi(x, n)", "smallest and largest x in the last n fiscal years"),
    ("total(x, n)", "sum of x over the last n fiscal years"),
    ("slope(x, n)", "average change in x per year over n fiscal years"),
    ("count(x, n)", "in how many of the last n fiscal years x was true"),
    ("pos(x)", "x if it is above zero, otherwise missing"),
    ("nz(x)", "x, or zero if it is missing"),
    ("coalesce(a, b, ...)", "the first of these that is not missing"),
    ("clip(x, lo, hi)", "x held between two bounds"),
    ("least(...) / greatest(...)", "the smallest and largest of several values"),
    ("b(test)", "1 if the test holds, 0 if it fails or cannot be told"),
    ("if_(test, a, b)", "a if the test holds, b if not"),
    ("abs(x), sqrt(x), ln(x)", "the usual"),
)
