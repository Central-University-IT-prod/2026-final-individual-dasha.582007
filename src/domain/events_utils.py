import re
from typing import Any

ISO_DT_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?(Z|[+-]\d{2}:\d{2})$")

ALLOWED_TYPES = {"STRING", "INT", "FLOAT", "BOOL", "DATETIME"}


def validate_fields_spec(required_fields: Any, props: dict[str, Any] | None) -> bool:
    if not required_fields:
        return True

    if not isinstance(required_fields, list):
        return False

    props = props or {}

    for rf in required_fields:
        if not isinstance(rf, dict):
            return False

        name = rf.get("name")
        ftype = rf.get("type")

        if not isinstance(name, str) or not name:
            return False

        if not isinstance(ftype, str) or ftype not in ALLOWED_TYPES:
            return False

        if name not in props:
            return False

        value = props[name]
        if value is None:
            return False

        if ftype == "STRING":
            if not isinstance(value, str):
                return False

        elif ftype == "INT":
            if not (isinstance(value, int) and not isinstance(value, bool)):
                return False

        elif ftype == "FLOAT":
            if not (isinstance(value, (int, float)) and not isinstance(value, bool)):
                return False

        elif ftype == "BOOL":
            if not isinstance(value, bool):
                return False

        elif ftype == "DATETIME":
            if not (isinstance(value, str) and ISO_DT_RE.match(value)):
                return False

    return True
