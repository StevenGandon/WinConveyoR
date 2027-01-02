"""The binding generator, and the Python wrapper compared with the C header it describes."""
import sys
from ctypes import sizeof
from pathlib import Path
from re import S, findall, sub
from shutil import which
from subprocess import PIPE, run

import pytest

ROOT = Path(__file__).resolve().parents[2]
GENERATOR = ROOT / "tools" / "header_to_py.py"
INCLUDE = ROOT / "lib" / "libwconr" / "include"
HEADER = INCLUDE / "libwconr.h"


def generate(header: Path, language: str = "python"):
    return run([sys.executable, GENERATOR, header, language], capture_output=True, text=True)


def load(source: str) -> dict:
    """the generated module imports its loader from the package of the wrapper"""
    names = {"__name__": "libwconr.libwconr.generated", "__package__": "libwconr.libwconr"}
    exec(compile(source, "generated.py", "exec"), names)
    return names


def registered(source: str) -> set:
    return set(findall(r'register_function\("(\w+)"', source))


@pytest.fixture(scope="module")
def bindings() -> str:
    result = generate(HEADER)
    assert result.returncode == 0, result.stderr
    return result.stdout


def test_every_function_of_the_library_is_declared(bindings):
    header = sub(r"//[^\n]*|/\*.*?\*/", "", HEADER.read_text(), flags=S)
    declared = set(findall(r"(\w+)\([^()]*\);", header))

    assert len(declared) > 25
    assert declared <= registered(bindings)


def test_small_header(tmp_path):
    header = tmp_path / "small.h"
    header.write_text("""
        enum color { RED = 1, BLUE = 2 };
        struct point_s {
            int x;          // position
            unsigned int size;
            char *name;
        };
        /* over two lines */
        int move(struct point_s *point,
                 int distance);
        void reset(void);
    """)
    generated = load(generate(header).stdout)

    assert generated["color"].BLUE.value == 2
    assert [name for name, _ in generated["point_s"]._fields_] == ["x", "size", "name"]
    source = generate(header).stdout
    assert 'register_function("move", c_int, POINTER(point_s), c_int)' in source
    assert 'register_function("reset", None)' in source


@pytest.mark.parametrize("arguments, message", [
    ((), "missing header file path"),
    ((HEADER,), "missing langpack name"),
    (("missing.h", "python"), "file not found"),
    ((HEADER, "cobol"), "langpack not found"),
    ((HEADER, "python", "more"), "too many arguments"),
])
def test_mistakes_are_explained(arguments, message):
    result = run([sys.executable, GENERATOR, *arguments], capture_output=True, text=True)
    assert result.returncode == 1 and message in result.stderr


def test_wrapper_knows_only_functions_of_the_header(bindings):
    wrapper = (ROOT / "lib/wrappers/python/src/libwconr/libwconr/_libwconr.py").read_text()
    assert registered(wrapper) <= registered(bindings)


@pytest.mark.skipif(not which("gcc"), reason="needs gcc")
def test_wrapper_structures_have_the_layout_of_the_library(tmp_path):
    """a difference would make Python read the memory of the library in the wrong place"""
    from libwconr.libwconr import _libwconr as wrapper

    structures = {name: value for name, value in vars(wrapper).items() if name.startswith("wcr_") and hasattr(value, "_fields_")}
    lines = [f'printf("{name} %zu\\n", sizeof(struct {name}));' for name in structures]
    lines += [f'printf("{name}.{field} %zu\\n", offsetof(struct {name}, {field}));'
              for name, value in structures.items() for field, *_ in value._fields_]
    program = tmp_path / "layout"
    source = tmp_path / "layout.c"
    source.write_text("#include <stdio.h>\n#include <stddef.h>\n#include \"libwconr.h\"\n"
                      f"int main(void) {{ {' '.join(lines)} return 0; }}\n")
    run(["gcc", f"-I{INCLUDE}", source, "-o", program], check=True)
    library = dict(line.split() for line in run([program], stdout=PIPE, text=True, check=True).stdout.splitlines())

    assert len(structures) >= 8
    for name, value in structures.items():
        for field, *_ in value._fields_:
            assert getattr(value, field).offset == int(library[f"{name}.{field}"]), f"{name}.{field}"
        assert sizeof(value) == int(library[name]), name
