from __future__ import annotations

import re
from dataclasses import dataclass


_REGISTER = re.compile(r"^[sv](\d+)$", re.IGNORECASE)
_ADDRESS = re.compile(r"^(?:0x)?[0-9a-fA-F]{4,16}:\s*")
_ENCODING = re.compile(r"^(?:0x)?[0-9a-fA-F]{8,16}$")
_SUPPORTED = {
    "v_mov_b32",
    "s_mov_b32",
    "v_add_f32",
    "v_sub_f32",
    "v_mul_f32",
    "v_min_f32",
    "v_max_f32",
    "v_fma_f32",
    "v_add_u32",
    "v_sub_u32",
    "v_mul_lo_u32",
    "v_and_b32",
    "v_or_b32",
    "v_xor_b32",
    "v_lshlrev_b32",
    "v_lshrrev_b32",
    "v_cvt_f32_u32",
    "v_cvt_u32_f32",
}
_IGNORED = {"s_endpgm", "s_nop", "v_nop"}
_ARITY = {
    "v_mov_b32": 2,
    "s_mov_b32": 2,
    "v_add_f32": 3,
    "v_sub_f32": 3,
    "v_mul_f32": 3,
    "v_min_f32": 3,
    "v_max_f32": 3,
    "v_fma_f32": 4,
    "v_add_u32": 3,
    "v_sub_u32": 3,
    "v_mul_lo_u32": 3,
    "v_and_b32": 3,
    "v_or_b32": 3,
    "v_xor_b32": 3,
    "v_lshlrev_b32": 3,
    "v_lshrrev_b32": 3,
    "v_cvt_f32_u32": 2,
    "v_cvt_u32_f32": 2,
}


class TranslationError(ValueError):
    """Raised when an assembly line cannot be translated safely."""


@dataclass(frozen=True)
class TranslationResult:
    source: str
    stage: str
    instruction_count: int


def _strip_comment(line: str) -> str:
    # AMD disassembly comments normally begin with ';' or '//'.
    line = line.split(";", 1)[0]
    return line.split("//", 1)[0].strip()


def _operands(text: str, line_number: int) -> list[str]:
    result = [part.strip() for part in text.split(",")]
    if not result or any(not part for part in result):
        raise TranslationError(f"line {line_number}: malformed operand list")
    return result


def _register(
    value: str, line_number: int, *, destination: bool = False, prefix: str | None = None
) -> str:
    match = _REGISTER.fullmatch(value.lower())
    if not match:
        role = "destination" if destination else "register"
        raise TranslationError(f"line {line_number}: expected {role} register, got {value!r}")
    if prefix and value[0].lower() != prefix:
        role = "destination" if destination else "source"
        raise TranslationError(
            f"line {line_number}: expected {prefix} register for {role}, got {value!r}"
        )
    return f"{value[0].lower()}{int(match.group(1))}"


def _literal(value: str, line_number: int, kind: str) -> str:
    if kind == "float":
        try:
            if value.lower().startswith("0x"):
                bits = int(value, 16)
                if bits > 0xFFFFFFFF:
                    raise ValueError
                return f"uintBitsToFloat(0x{bits:08x}u)"
            number = float(value)
            if not (float("-inf") < number < float("inf")):
                raise ValueError
            formatted = f"{number:.9g}"
            if "." not in formatted and "e" not in formatted.lower():
                formatted += ".0"
            return formatted
        except ValueError:
            raise TranslationError(f"line {line_number}: invalid f32 literal {value!r}") from None
    try:
        number = int(value, 0)
        if not -(1 << 31) <= number <= 0xFFFFFFFF:
            raise ValueError
        return f"0x{number & 0xFFFFFFFF:08x}u"
    except ValueError:
        raise TranslationError(f"line {line_number}: invalid u32 literal {value!r}") from None


def _source(value: str, line_number: int, kind: str) -> str:
    if _REGISTER.fullmatch(value.lower()):
        reg = _register(value, line_number)
        return f"uintBitsToFloat({reg})" if kind == "float" else reg
    return _literal(value, line_number, kind)


def _translate_instruction(opcode: str, args: list[str], line_number: int) -> tuple[str, set[str]]:
    if opcode not in _SUPPORTED:
        raise TranslationError(f"line {line_number}: unsupported instruction {opcode!r}")
    expected = _ARITY[opcode]
    if len(args) != expected:
        raise TranslationError(
            f"line {line_number}: {opcode} expects {expected} operands, got {len(args)}"
        )

    register_class = opcode[0]
    dst = _register(args[0], line_number, destination=True, prefix=register_class)
    used = {dst}

    def src(index: int, kind: str) -> str:
        register_prefix = "s" if opcode.startswith("s_") else None
        if opcode == "v_mov_b32" and _REGISTER.fullmatch(args[index].lower()):
            value = _register(args[index], line_number)
        elif opcode == "v_mov_b32":
            literal = args[index]
            if re.fullmatch(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?", literal) and (
                "." in literal or "e" in literal.lower()
            ):
                value = _literal(literal, line_number, "float")
                value = f"floatBitsToUint({value})"
            else:
                value = _literal(literal, line_number, "uint")
        else:
            value = _source(args[index], line_number, kind)
        match = _REGISTER.fullmatch(args[index].lower())
        if match:
            used.add(_register(args[index], line_number, prefix=register_prefix))
        return value

    if opcode in {"v_mov_b32", "s_mov_b32"}:
        kind = "uint"
        value = src(1, kind)
        expr = value
    elif opcode in {"v_add_f32", "v_sub_f32", "v_mul_f32", "v_min_f32", "v_max_f32"}:
        left, right = src(1, "float"), src(2, "float")
        if opcode == "v_min_f32":
            value = f"min({left}, {right})"
        elif opcode == "v_max_f32":
            value = f"max({left}, {right})"
        else:
            operator = {"v_add_f32": "+", "v_sub_f32": "-", "v_mul_f32": "*"}[opcode]
            value = f"({left} {operator} {right})"
        expr = f"floatBitsToUint({value})"
    elif opcode == "v_fma_f32":
        expr = f"floatBitsToUint(fma({src(1, 'float')}, {src(2, 'float')}, {src(3, 'float')}))"
    elif opcode in {"v_add_u32", "v_sub_u32", "v_mul_lo_u32"}:
        left, right = src(1, "uint"), src(2, "uint")
        if opcode.endswith("add_u32"):
            expr = f"({left} + {right})"
        elif opcode.endswith("sub_u32"):
            expr = f"({left} - {right})"
        else:
            expr = f"({left} * {right})"
    elif opcode in {"v_and_b32", "v_or_b32", "v_xor_b32"}:
        left, right = src(1, "uint"), src(2, "uint")
        operator = {"v_and_b32": "&", "v_or_b32": "|", "v_xor_b32": "^"}[opcode]
        expr = f"({left} {operator} {right})"
    elif opcode in {"v_lshlrev_b32", "v_lshrrev_b32"}:
        shift, value = src(1, "uint"), src(2, "uint")
        operator = "<<" if opcode == "v_lshlrev_b32" else ">>"
        expr = f"({value} {operator} ({shift} & 31u))"
    elif opcode == "v_cvt_f32_u32":
        expr = f"floatBitsToUint(float({src(1, 'uint')}))"
    else:
        expr = f"uint(float({src(1, 'float')}))"

    return f"{dst} = {expr};", used


def translate(assembly: str, stage: str = "compute") -> TranslationResult:
    """Translate a documented, deliberately small RDNA2 ALU subset to GLSL 450.

    This emits a standalone shader scaffold. VGPR/SGPR inputs are initialized to
    zero because AMD ABI/resource and stage-I/O metadata are not encoded in
    ordinary disassembly text.
    """
    stage = stage.lower()
    if stage not in {"compute", "vertex", "fragment"}:
        raise TranslationError(f"unsupported shader stage {stage!r}")

    translated: list[str] = []
    registers: set[str] = set()
    count = 0
    for line_number, raw in enumerate(assembly.splitlines(), 1):
        line = _strip_comment(raw)
        if not line:
            continue
        line = _ADDRESS.sub("", line)
        if not line or line.endswith(":") or line.startswith("."):
            continue
        fields = line.split()
        while fields and _ENCODING.fullmatch(fields[0]):
            fields.pop(0)
        if not fields:
            continue
        opcode = fields.pop(0).lower()
        if opcode.endswith(("_e32", "_e64")):
            opcode = opcode.rsplit("_", 1)[0]
        if opcode in _IGNORED:
            continue
        if opcode not in _SUPPORTED:
            raise TranslationError(f"line {line_number}: unsupported instruction {opcode!r}")
        if not fields:
            raise TranslationError(f"line {line_number}: missing operands for {opcode}")
        statement, touched = _translate_instruction(
            opcode, _operands(" ".join(fields), line_number), line_number
        )
        translated.append(statement)
        registers.update(touched)
        count += 1

    if not count:
        raise TranslationError("no supported instructions found")

    lines = [
        "#version 450",
        "// Prototype output: all SGPR/VGPR inputs are initialized to zero.",
        "// Restore the original shader ABI, resources, and stage I/O before use.",
        "",
    ]
    if stage == "compute":
        lines += ["layout(local_size_x = 1, local_size_y = 1, local_size_z = 1) in;", ""]
    lines.append("void main() {")
    for register in sorted(registers, key=lambda item: (item[0], int(item[1:]))):
        lines.append(f"    uint {register} = 0u;")
    lines.extend(f"    {statement}" for statement in translated)
    if stage == "vertex":
        lines.append("    gl_Position = vec4(0.0, 0.0, 0.0, 1.0);")
    elif stage == "fragment":
        lines.append("    // The fragment output interface is not present in plain ISA disassembly.")
    lines.append("}")
    return TranslationResult("\n".join(lines) + "\n", stage, count)
