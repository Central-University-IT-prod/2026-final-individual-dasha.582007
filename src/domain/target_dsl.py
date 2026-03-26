from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from typing import Any, Literal

FieldType = Literal["string", "int", "bool", "date", "semver", "enum"]


@dataclass(frozen=True)
class FieldSpec:
    type: FieldType
    coerce: Callable[[Any], Any | None]
    allowed: set[str] | None = None  # для enum


def _coerce_string(v: Any) -> str | None:
    return v if isinstance(v, str) else None


def _coerce_int(v: Any) -> int | None:
    if isinstance(v, bool):  # bool подтип int, режем
        return None
    return v if isinstance(v, int) else None


def _coerce_bool(v: Any) -> bool | None:
    return v if isinstance(v, bool) else None


def _coerce_date(v: Any) -> date | None:
    if isinstance(v, date):
        return v
    if isinstance(v, str):
        try:
            return date.fromisoformat(v)  # YYYY-MM-DD
        except ValueError:
            return None
    return None


def _is_semver(s: str) -> bool:
    parts = s.split(".")
    if len(parts) not in (2, 3):
        return False
    return all(p.isdigit() for p in parts)


def _coerce_semver(v: Any) -> tuple[int, int, int] | None:
    if not isinstance(v, str) or not _is_semver(v):
        return None
    parts = [int(x) for x in v.split(".")]
    if len(parts) == 2:
        parts.append(0)
    return (parts[0], parts[1], parts[2])


def _coerce_enum(allowed: set[str]) -> Callable[[Any], str | None]:
    def _inner(v: Any) -> str | None:
        if not isinstance(v, str):
            return None
        return v if v in allowed else None

    return _inner


# ЕДИНАЯ ТОЧКА РАСШИРЕНИЯ ПОЛЕЙ:
FIELD_REGISTRY: dict[str, FieldSpec] = {
    "country": FieldSpec("string", _coerce_string),
    "platform": FieldSpec("string", _coerce_string),
    "appVersion": FieldSpec("semver", _coerce_semver),
    "age": FieldSpec("int", _coerce_int),
    "subscription": FieldSpec("string", _coerce_string),
    "isActive": FieldSpec("bool", _coerce_bool),
    "role": FieldSpec(
        "enum",
        _coerce_enum({"ADMIN", "EXPERIMENTER", "APPROVER", "VIEWER"}),
        allowed={"ADMIN", "EXPERIMENTER", "APPROVER", "VIEWER"},
    ),
}

# ТОКЕНЫ + ТОКЕНАЙЗЕР

TokenType = Literal[
    "IDENT",
    "STRING",
    "NUMBER",
    "BOOL",
    "DATE",
    "LPAREN",
    "RPAREN",
    "LBRACK",
    "RBRACK",
    "COMMA",
    "OP",
    "AND",
    "OR",
    "NOT",
    "EOF",
]


@dataclass(frozen=True)
class Token:
    type: TokenType
    value: Any
    pos: int  # индекс в исходной строке


class DSLError(ValueError):
    pass


# РЕЕСТР ОПЕРАТОРОВ (расширяемость операторов)
OP_REGISTRY = {
    "==": "EQ",
    "!=": "NE",
    ">": "GT",
    ">=": "GE",
    "<": "LT",
    "<=": "LE",
    "IN": "IN",
    "NOT IN": "NOT_IN",
}

KEYWORDS = {
    "AND": "AND",
    "OR": "OR",
    "TRUE": "BOOL",
    "FALSE": "BOOL",
}


def tokenize(src: str) -> list[Token]:
    tokens: list[Token] = []
    i = 0
    n = len(src)

    def peek(k: int = 0) -> str:
        return src[i + k] if i + k < n else ""

    def push(tt: TokenType, val: Any, pos: int):
        tokens.append(Token(tt, val, pos))

    while i < n:
        c = src[i]

        # whitespace
        if c.isspace():
            i += 1
            continue

        # punctuation
        if c == "(":
            push("LPAREN", "(", i)
            i += 1
            continue
        if c == ")":
            push("RPAREN", ")", i)
            i += 1
            continue
        if c == "[":
            push("LBRACK", "[", i)
            i += 1
            continue
        if c == "]":
            push("RBRACK", "]", i)
            i += 1
            continue
        if c == ",":
            push("COMMA", ",", i)
            i += 1
            continue

        # string literal "..."
        if c in ('"', "'"):
            quote = c
            start = i
            i += 1
            buf = []
            while i < n and src[i] != quote:
                if src[i] == "\\" and i + 1 < n:
                    esc = src[i + 1]
                    if esc == "n":
                        buf.append("\n")
                    elif esc == "t":
                        buf.append("\t")
                    else:
                        buf.append(esc)
                    i += 2
                else:
                    buf.append(src[i])
                    i += 1
            if i >= n or src[i] != quote:
                raise DSLError(f"Unclosed string at pos {start}")
            i += 1
            push("STRING", "".join(buf), start)
            continue

        two = src[i : i + 2]
        if two in ("==", "!=", ">=", "<="):
            push("OP", two, i)
            i += 2
            continue

        # one-char operators: > <
        if c in (">", "<"):
            push("OP", c, i)
            i += 1
            continue

        # number (int only)
        if c.isdigit():
            start = i
            while i < n and src[i].isdigit():
                i += 1
            push("NUMBER", int(src[start:i]), start)
            continue

        # identifier / keyword / date / IN / NOT IN
        if c.isalpha() or c == "_":
            start = i
            while i < n and (src[i].isalnum() or src[i] in ("_", ".")):
                i += 1
            word = src[start:i]

            upper = word.upper()

            # date literal as bare YYYY-MM-DD (удобно)
            # распознаём только если выглядит как yyyy-mm-dd
            if (
                len(word) == 10
                and word[4] == "-"
                and word[7] == "-"
                and word[:4].isdigit()
                and word[5:7].isdigit()
                and word[8:10].isdigit()
            ):
                try:
                    d = date.fromisoformat(word)
                except ValueError:
                    raise DSLError(f"Invalid date literal '{word}' at pos {start}")
                push("DATE", d, start)
                continue

            # keywords
            if upper in KEYWORDS:
                kw_type = KEYWORDS[upper]
                if kw_type == "BOOL":
                    push("BOOL", True if upper == "TRUE" else False, start)
                else:
                    push(kw_type, upper, start)  # AND/OR/NOT
                continue

            # handle "IN" and "NOT IN" as OP
            if upper == "IN":
                push("OP", "IN", start)
                continue

            # For "NOT IN": tokenizer needs lookahead ignoring whitespace
            if upper == "NOT":
                j = i
                while j < n and src[j].isspace():
                    j += 1
                # next word?
                k = j
                while k < n and (src[k].isalpha() or src[k] == "_"):
                    k += 1
                next_word = src[j:k].upper()
                if next_word == "IN":
                    # consume the "IN"
                    i = k
                    push("OP", "NOT IN", start)
                    continue
                # else it's обычный NOT (унарный)
                push("NOT", "NOT", start)
                continue

            # plain identifier (field)
            push("IDENT", word, start)
            continue

        raise DSLError(f"Unexpected character '{c}' at pos {i}")

    tokens.append(Token("EOF", None, n))
    return tokens


# AST НОДЫ


@dataclass(frozen=True)
class Node: ...


@dataclass(frozen=True)
class Cmp(Node):
    field: str
    op: str
    value: Any


@dataclass(frozen=True)
class Not(Node):
    expr: Node


@dataclass(frozen=True)
class And(Node):
    left: Node
    right: Node


@dataclass(frozen=True)
class Or(Node):
    left: Node
    right: Node


# ПАРСЕР


class Parser:
    def __init__(self, tokens: list[Token]):
        self.toks = tokens
        self.i = 0

    def cur(self) -> Token:
        return self.toks[self.i]

    def eat(self, t: TokenType | None = None) -> Token:
        tok = self.cur()
        if t is not None and tok.type != t:
            raise DSLError(f"Expected {t}, got {tok.type} at pos {tok.pos}")
        self.i += 1
        return tok

    def match(self, t: TokenType, value: Any = None) -> bool:
        tok = self.cur()
        if tok.type != t:
            return False
        if value is not None and tok.value != value:
            return False
        return True

    # expr := or_expr
    def parse(self) -> Node:
        node = self.parse_or()
        if self.cur().type != "EOF":
            raise DSLError(f"Unexpected token {self.cur().type} at pos {self.cur().pos}")
        return node

    # or_expr := and_expr (OR and_expr)*
    def parse_or(self) -> Node:
        node = self.parse_and()
        while self.match("OR"):
            self.eat("OR")
            rhs = self.parse_and()
            node = Or(node, rhs)
        return node

    # and_expr := unary (AND unary)*
    def parse_and(self) -> Node:
        node = self.parse_unary()
        while self.match("AND"):
            self.eat("AND")
            rhs = self.parse_unary()
            node = And(node, rhs)
        return node

    # unary := NOT unary | primary
    def parse_unary(self) -> Node:
        if self.match("NOT"):
            self.eat("NOT")
            return Not(self.parse_unary())
        return self.parse_primary()

    # primary := '(' expr ')' | comparison
    def parse_primary(self) -> Node:
        if self.match("LPAREN"):
            self.eat("LPAREN")
            node = self.parse_or()
            self.eat("RPAREN")
            return node
        return self.parse_comparison()

    # comparison := IDENT OP literal_or_list
    def parse_comparison(self) -> Node:
        ident = self.eat("IDENT")
        field = ident.value

        if field not in FIELD_REGISTRY:
            raise DSLError(f"Unknown field '{field}' at pos {ident.pos}")

        op_tok = self.eat("OP")
        op = op_tok.value

        if op not in OP_REGISTRY:
            raise DSLError(f"Unknown operator '{op}' at pos {op_tok.pos}")

        value = self.parse_value_or_list()
        return Cmp(field=field, op=op, value=value)

    # value_or_list := literal | '[' literal (',' literal)* ']'
    def parse_value_or_list(self) -> Any:
        if self.match("LBRACK"):
            self.eat("LBRACK")
            items = []
            if not self.match("RBRACK"):
                items.append(self.parse_literal())
                while self.match("COMMA"):
                    self.eat("COMMA")
                    items.append(self.parse_literal())
            self.eat("RBRACK")
            return items
        return self.parse_literal()

    # literal := STRING | NUMBER | BOOL | DATE
    def parse_literal(self) -> Any:
        tok = self.cur()
        if tok.type in ("STRING", "NUMBER", "BOOL", "DATE"):
            self.eat()
            return tok.value
        raise DSLError(f"Expected literal at pos {tok.pos}, got {tok.type}")


def parse_rule_string(rule: str) -> Node:
    tokens = tokenize(rule)
    return Parser(tokens).parse()


# ВАЛИДАЦИЯ типов и сравнение (семантика DSL)
# правило: missing/None -> False

CmpOp = Literal["==", "!=", ">", ">=", "<", "<=", "IN", "NOT IN"]


def _coerce_rule_value(field: str, raw: Any) -> Any | None:
    spec = FIELD_REGISTRY[field]
    # IN/NOT IN: list
    if isinstance(raw, list):
        coerced = []
        for x in raw:
            c = spec.coerce(x)
            if c is None:
                return None
            coerced.append(c)
        return coerced
    return spec.coerce(raw)


def _compare(field: str, left_raw: Any, op: CmpOp, right_raw: Any) -> bool:
    # missing / None -> False
    spec = FIELD_REGISTRY[field]
    left = spec.coerce(left_raw)
    if left is None:
        return False

    right = _coerce_rule_value(field, right_raw)
    if right is None:
        return False

    if op in ("IN", "NOT IN"):
        if not isinstance(right, list):
            return False
        return (left in right) if op == "IN" else (left not in right)

    # простые сравнения
    if op == "==":
        return left == right
    if op == "!=":
        return left != right
    if op == ">":
        return left > right
    if op == ">=":
        return left >= right
    if op == "<":
        return left < right
    if op == "<=":
        return left <= right
    return False


def eval_ast(node: Node, attrs: dict[str, Any]) -> bool:
    if isinstance(node, Cmp):
        left = attrs.get(node.field)
        return _compare(node.field, left, node.op, node.value)

    if isinstance(node, Not):
        return not eval_ast(node.expr, attrs)

    if isinstance(node, And):
        return eval_ast(node.left, attrs) and eval_ast(node.right, attrs)

    if isinstance(node, Or):
        return eval_ast(node.left, attrs) or eval_ast(node.right, attrs)

    raise DSLError(f"Unknown AST node: {type(node)}")


def validate_target(target_rule, user):
    attrs = {
        "country": user.country,
        "platform": user.platform,
        "age": user.age,
        "subscription": user.subscription,
    }
    ast = parse_rule_string(target_rule)
    return eval_ast(ast, attrs)


# проверка семантики
def validate_rule_semantics(node: Node) -> None:
    if isinstance(node, Cmp):
        field = node.field
        op = node.op
        raw = node.value

        if op in ("IN", "NOT IN"):
            if not isinstance(raw, list):
                raise DSLError(f"{field}: operator '{op}' expects a list")
            coerced = _coerce_rule_value(field, raw)
            if coerced is None:
                raise DSLError(
                    f"{field}: list contains invalid value(s) for type '{FIELD_REGISTRY[field].type}'"
                )
            return

        if isinstance(raw, list):
            raise DSLError(f"{field}: operator '{op}' does not accept a list")

        coerced = _coerce_rule_value(field, raw)
        if coerced is None:
            raise DSLError(
                f"{field}: value '{raw}' is invalid for type '{FIELD_REGISTRY[field].type}'"
            )
        return

    if isinstance(node, Not):
        validate_rule_semantics(node.expr)
        return

    if isinstance(node, And):
        validate_rule_semantics(node.left)
        validate_rule_semantics(node.right)
        return

    if isinstance(node, Or):
        validate_rule_semantics(node.left)
        validate_rule_semantics(node.right)
        return

    raise DSLError(f"Unknown AST node: {type(node)}")
