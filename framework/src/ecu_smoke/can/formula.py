"""The language for checksums that are not from AUTOSAR. One line can be enough,

    crc8(0x1D, 0xFF, 0xFF, DataID, DataID >> 8, data)

and other algorithms can be written step by step, much like in C or Python:

    c = 0xFF
    for b in data:
        c ^= b
        for i in range(8):
            c = where(c & 0x80, c << 1 ^ 0x1D, c << 1) & 0xFF
    c ^ 0xFF

meas-viewer has the same language, so an algorithm that was tried there with a recording works here
too. The text is parsed into a tree, of which only the few node types below are accepted, so it can
never do anything else than calculate. All numbers have 64 bits. The number of steps is limited, so
every algorithm comes to an end.
"""

import ast
import operator
from collections.abc import Callable, Mapping
from functools import reduce
from typing import Any

from ecu_smoke.can.crc import Crc
from ecu_smoke.errors import SpecError

MAX_LENGTH = 10_000  # characters, enough for a table with 256 values
MOST_VALUES = 1024  # in one list
MOST_STEPS = 20_000

type Value = int | list[int]


class _End(Exception):
    """Something is wrong with the formula."""


def _whole(number: int) -> int:
    """As a signed number of 64 bits"""
    number &= (1 << 64) - 1
    return number - (1 << 64) if number >> 63 else number


def _flat(values: list[Value]) -> list[int]:
    result = [x for v in values for x in (v if isinstance(v, list) else [v])]
    if len(result) > MOST_VALUES:
        raise _End(f"a list can have {MOST_VALUES} values")
    return result


def _number(value: Value) -> int:
    if isinstance(value, list):
        raise _End("several bytes need a function, such as sum, xor or crc8")
    return value


def _range(*limits: Value) -> list[int]:
    numbers = [_number(x) for x in limits]
    if len(numbers) == 3 and not numbers[2]:
        raise _End("the step of a range cannot be 0")
    found = range(*numbers)
    if found[MOST_VALUES : MOST_VALUES + 1]:
        raise _End(f"a list can have {MOST_VALUES} values")
    return list(found)


def _pick(index: Value, *values: Value) -> int:
    """One of the values. After the last one, it starts with the first one again."""
    found = _flat(list(values))
    if not found:
        raise _End("this list has no values")
    return found[_number(index) % len(found)]


def _left(a: int, count: int) -> int:
    return a << count if 0 <= count < 64 else 0


def _right(a: int, count: int) -> int:
    """Fills with zeros. Otherwise the highest bit of a CRC with 64 bits would be repeated."""
    return (a & (1 << 64) - 1) >> count if 0 <= count < 64 else 0


def _nibbles(*values: Value) -> list[int]:
    return [half for x in _flat(list(values)) for half in (x >> 4 & 15, x & 15)]


def _where(condition: Value, a: Value, b: Value) -> int:
    return _number(a) if _number(condition) else _number(b)


# name -> (smallest and largest number of values, function)
FUNCTIONS: dict[str, tuple[int, int, Callable[..., Value]]] = {
    "sum": (1, MOST_VALUES, lambda *x: sum(_flat(list(x)))),
    "xor": (1, MOST_VALUES, lambda *x: reduce(operator.xor, _flat(list(x)), 0)),
    "nibbles": (1, MOST_VALUES, _nibbles),
    "reversed": (1, MOST_VALUES, lambda *x: _flat(list(x))[::-1]),
    "len": (1, MOST_VALUES, lambda *x: len(_flat(list(x)))),
    "pick": (2, MOST_VALUES, _pick),
    "where": (3, 3, _where),
    "range": (1, 3, _range),
}
# The polynomial, the start value and the final XOR come first. "r": the bits are reflected
CRCS = {f"crc{w}{r}": (w, bool(r)) for w in (8, 16, 32, 64) for r in ("", "r")}
PLACES = {"byte": 1, "bytes": 2}
VALUES = {"data", "frame", "id", "length"}
RESERVED = {*FUNCTIONS, *CRCS, *PLACES, *VALUES}

BINARY: dict[type, Callable[[int, int], int]] = {
    ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
    ast.FloorDiv: lambda a, b: a // b if b else 0, ast.Mod: lambda a, b: a % b if b else 0,
    ast.BitAnd: operator.and_, ast.BitOr: operator.or_, ast.BitXor: operator.xor,
    ast.LShift: _left, ast.RShift: _right,
}  # fmt: skip
UNARY: dict[type, Callable[[int], int]] = {
    ast.Invert: operator.invert, ast.USub: operator.neg, ast.UAdd: operator.pos,
    ast.Not: lambda x: x == 0,
}  # fmt: skip
COMPARE: dict[type, Callable[[int, int], bool]] = {
    ast.Lt: operator.lt, ast.LtE: operator.le, ast.Gt: operator.gt,
    ast.GtE: operator.ge, ast.Eq: operator.eq, ast.NotEq: operator.ne,
}  # fmt: skip


def _is_number(node: ast.AST) -> bool:
    return isinstance(node, ast.Constant) and type(node.value) is int


def _tidy(text: str) -> str:
    """Without empty lines and spaces around it. The indentation of the lines has a meaning."""
    lines = [x.rstrip() for x in text.expandtabs(4).splitlines() if x.strip()]
    margin = min((len(x) - len(x.lstrip()) for x in lines), default=0)
    return "\n".join(x[margin:] for x in lines)


class Formula:
    def __init__(self, text: str) -> None:
        text = _tidy(text)
        if not text:
            raise SpecError("formula: write how the checksum is calculated")
        if len(text) > MAX_LENGTH:
            raise SpecError(f"formula: it can have {MAX_LENGTH} characters")
        self._set: set[str] = set()  # names that the formula gives to values itself
        self._used: dict[str, None] = {}  # in their order
        try:
            *self._steps, last = ast.parse(text).body
            if not isinstance(last, (ast.Expr, ast.Return)) or last.value is None:
                raise _End("the last line must be the result, for example: c ^ 0xFF")
            self._result = last.value
            for step in self._steps:
                self._check_step(step)
            self._check(self._result)
        except _End as error:
            raise SpecError(f"formula: {error}") from error
        except SyntaxError as error:
            raise SpecError(
                f"formula: line {error.lineno}, character {error.offset} cannot be read"
            ) from error
        except (RecursionError, MemoryError, ValueError) as error:
            raise SpecError("formula: it is too complicated") from error

    @property
    def names(self) -> list[str]:
        """What has to come from outside: signals of the message and values of the project."""
        return [x for x in self._used if x not in self._set]

    # ---- Check

    def _check_step(self, node: ast.stmt) -> None:
        match node:
            case ast.Assign(targets=[ast.Name(id=name)], value=value):
                self._check(value)
                self._name(name)
            case ast.AugAssign(target=ast.Name(id=name), op=op, value=value) if type(op) in BINARY:
                self._check(value)
                self._name(name)
            case ast.For(target=ast.Name(id=name), iter=values, body=body, orelse=[]):
                self._name(name)
                self._check(values)
                for x in body:
                    self._check_step(x)
            case ast.If(test=test, body=body, orelse=other):
                self._check(test)
                for x in (*body, *other):
                    self._check_step(x)
            case ast.Expr() | ast.Return():
                raise _End(f"line {node.lineno}: only the last line can be the result")
            case _:
                raise _End(f"line {node.lineno} is not supported. Use `name = …`, for and if")

    def _name(self, name: str) -> None:
        if name in RESERVED:
            raise _End(f"{name} has a meaning already. Choose another name")
        self._set.add(name)

    def _check(self, node: ast.AST) -> None:
        match node:
            case ast.Constant(value=int(value)) if type(value) is int:
                if value >> 64:
                    raise _End("a number can have 64 bits")
            case ast.Constant():
                raise _End("only whole numbers are possible, such as 29 or 0x1D")
            case ast.Name(id=name):
                if name in RESERVED - VALUES:
                    raise _End(f"{name} is a function: write {name}(…)")
                if name not in VALUES:
                    self._used[name] = None
            case ast.UnaryOp(op=op, operand=x) if type(op) in UNARY:
                self._check(x)
            case ast.BinOp(op=ast.Div()):
                raise _End("write // to divide whole numbers")
            case ast.BinOp(left=a, op=op, right=b) if type(op) in BINARY:
                self._check(a)
                self._check(b)
            case ast.Compare(left=a, ops=[op], comparators=[b]) if type(op) in COMPARE:
                self._check(a)
                self._check(b)
            case ast.BoolOp(values=values) | ast.List(elts=values) | ast.Tuple(elts=values):
                for x in values:
                    self._check(x)
            case ast.IfExp(test=test, body=a, orelse=b):
                for x in (test, a, b):
                    self._check(x)
            case ast.Subscript(value=ast.Name(id="data")):
                raise _End(
                    "write frame[1] for byte 1. In data, the checksum is left out, so its numbers "
                    "would be others"
                )
            case ast.Subscript(value=values, slice=ast.Slice(lower=low, upper=high, step=None)):
                for part in (values, low, high):
                    if part:
                        self._check(part)
            case ast.Subscript(value=values, slice=index) if not isinstance(index, ast.Slice):
                self._check(values)
                self._check(index)
            case ast.Call(func=ast.Name(id=name), args=args, keywords=[]):
                self._check_call(name, args)
                for x in args:
                    self._check(x)
            case _:
                raise _End("it has something that is not supported")

    def _check_call(self, name: str, args: list[ast.expr]) -> None:
        if name in CRCS:
            width, _ = CRCS[name]
            if len(args) < 4 or any(isinstance(x, ast.Name) and x.id in VALUES for x in args[:3]):
                raise _End(
                    f"{name} needs the polynomial, the start value, the final XOR and then the "
                    f"bytes, for example {name}(0x1D, 0xFF, 0xFF, data)"
                )
            numbers = [x.value for x in args if isinstance(x, ast.Constant) and _is_number(x)]
            first = [x.value for x in args[:3] if isinstance(x, ast.Constant) and _is_number(x)]
            if any(int(x) >> width for x in first):  # type: ignore[arg-type]
                raise _End(f"the first three numbers of {name} can have {width} bits")
            for x in numbers[len(first) :]:
                if (n := int(x)) > 0xFF:  # type: ignore[arg-type]
                    raise _End(
                        f"0x{n:X} is more than one byte. Write its bytes in the order of the "
                        f"algorithm, for example 0x{n & 0xFF:02X}, 0x{n >> 8 & 0xFF:02X}"
                    )
        elif name in PLACES:
            if len(args) != PLACES[name]:
                raise _End("write byte(3) for one byte, or bytes(1, 7) for byte 1 to 7")
        elif name in FUNCTIONS:
            low, high, _function = FUNCTIONS[name]
            if not low <= len(args) <= high:
                raise _End(f"{name} needs {low} value{'s' if low > 1 else ''}")
        else:
            raise _End(f"there is no function {name}")

    # ---- Calculate

    def __call__(self, data: bytes, frame: bytes, can_id: int, values: Mapping[str, Value]) -> int:
        """`data` are the protected bytes without the checksum, `frame` is the whole message in
        which the checksum is 0. `values` has the `names`. The result has 64 bits."""
        known: dict[str, Value] = {
            "data": list(data), "frame": list(frame), "id": can_id, "length": len(frame),
        }  # fmt: skip
        run = _Run(self._set, values, known)
        try:
            run.steps(self._steps)
            result = run.value(self._result)
            if isinstance(result, list):
                raise _End("the result is several bytes. Use sum, xor or crc8")
        except _End as error:
            raise SpecError(f"formula: {error}") from error
        return result & (1 << 64) - 1


class _Run:
    def __init__(self, own: set[str], values: Mapping[str, Value], known: dict[str, Value]) -> None:
        self.own = own
        self.values = values
        self.known = known
        self.count = 0

    def _step(self, count: int = 1) -> None:
        self.count += count
        if self.count > MOST_STEPS:
            raise _End(f"it needs more than {MOST_STEPS} steps")

    def steps(self, steps: list[ast.stmt]) -> None:
        for node in steps:
            self._step()
            match node:
                case ast.Assign(targets=[ast.Name(id=name)], value=value):
                    self.known[name] = self.value(value)
                case ast.AugAssign(target=ast.Name(id=name), op=op, value=value):
                    before = _number(self._find(name))
                    self.known[name] = _whole(BINARY[type(op)](before, self.number(value)))
                case ast.For(target=ast.Name(id=name), iter=values, body=body):
                    found = self.value(values)
                    if not isinstance(found, list):
                        raise _End("for needs several values, such as data or range(8)")
                    for x in found:
                        self.known[name] = x
                        self.steps(body)
                case ast.If(test=test, body=body, orelse=other):
                    self.steps(body if self.number(test) else other)

    def _find(self, name: str) -> Value:
        if name in self.known:
            return self.known[name]
        if name in self.own:
            raise _End(f"{name} is used before it has a value")
        if name not in self.values:
            raise _End(f"{name} has no value")
        return self.values[name]

    def number(self, node: ast.AST) -> int:
        return _number(self.value(node))

    def value(self, node: ast.AST) -> Value:
        self._step()
        match node:
            case ast.Constant(value=int(x)):
                return _whole(x)
            case ast.Name(id=name):
                return self._find(name)
            case ast.UnaryOp(op=op, operand=x):
                return _whole(UNARY[type(op)](self.number(x)))
            case ast.BinOp(left=a, op=op, right=b):
                return _whole(BINARY[type(op)](self.number(a), self.number(b)))
            case ast.Compare(left=a, ops=[op], comparators=[b]):
                return int(COMPARE[type(op)](self.number(a), self.number(b)))
            case ast.BoolOp(op=op, values=values):
                found = [self.number(x) != 0 for x in values]
                return int(all(found) if isinstance(op, ast.And) else any(found))
            case ast.IfExp(test=test, body=a, orelse=b):
                return self.number(a if self.number(test) else b)
            case ast.List(elts=values) | ast.Tuple(elts=values):
                return _flat([self.value(x) for x in values])
            case ast.Subscript(value=values, slice=index):
                return self._part(values, index)
            case ast.Call(func=ast.Name(id=name), args=args):
                return self._call(name, [self.value(x) for x in args])
        raise AssertionError(node)  # refused by _check

    def _part(self, values: ast.AST, index: ast.AST) -> Value:
        found = self.value(values)
        if not isinstance(found, list):
            raise _End("[ ] needs several numbers, such as frame or a list")
        if isinstance(index, ast.Slice):
            low = self.number(index.lower) if index.lower else 0
            return found[low : self.number(index.upper) if index.upper else None]
        at = self.number(index)
        if _is_number(index) and at >= len(found):
            raise _End(f"[{at}] is not in the list, which ends at {len(found) - 1}")
        return _pick(at, found)

    def _call(self, name: str, args: list[Any]) -> Value:
        self._step(sum(len(x) for x in args if isinstance(x, list)))
        if name in PLACES:
            first, last = _number(args[0]), _number(args[-1])
            frame = _flat([self.known["frame"]])
            if last < first:
                raise _End(f"bytes({first}, {last}): the first byte comes first")
            if first < 0 or last >= len(frame):
                wrong = first if first < 0 else last
                raise _End(f"there is no byte {wrong}: the message has {len(frame)} bytes")
            return frame[first] if name == "byte" else frame[first : last + 1]
        if name in CRCS:
            width, reflected = CRCS[name]
            polynomial, start, final = (_number(x) & (1 << width) - 1 for x in args[:3])
            content = bytes(x & 0xFF for x in _flat(args[3:]))
            return _whole(Crc(width, polynomial, start, final, reflected)(content))
        result = FUNCTIONS[name][2](*args)
        return result if isinstance(result, list) else _whole(result)
