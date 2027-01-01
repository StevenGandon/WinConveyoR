"""The packager, called the way the author of a package does."""
import sys
import tarfile
from hashlib import sha256
from json import loads
from os.path import abspath, dirname, join
from pathlib import Path
from subprocess import PIPE, STDOUT, run

import pytest

SERVER = Path(abspath(join(dirname(__file__), "..")))
EXAMPLES = SERVER / "examples"

CONFIG = """
wizard:
  version: 1
  metadata: {{ name: {name}, version: "1.0", description: "a test", machine: any, architecture: any, deps: [library] }}
  options: {options}
  install:
    steps: {steps}
  uninstall:
    steps: []
"""
COPY = "[{copy: {from: file, to: '${PREFIX}/file'}}]"

def package(folder: Path, *arguments, status: int = 0) -> str:
    result = run(
        [sys.executable, SERVER / "wcrpackager.py", *arguments], cwd=folder, stdout=PIPE, stderr=STDOUT, text=True
    )
    assert result.returncode == status, result.stdout
    assert "Traceback" not in result.stdout
    return (result.stdout)

def result_of(folder: Path) -> tuple:
    """(description, names in the archive)"""
    infos, = (folder / "temp").glob("infos_*")
    archive = infos.with_name(f"{infos.name.removeprefix('infos_')}.tar.gz")
    description = loads(infos.read_text())
    if ("SHA256" in description):
        assert description["SHA256"] == sha256(archive.read_bytes()).hexdigest()
    with tarfile.open(archive) as tar:
        names = {name.removeprefix("./") for name in tar.getnames()}
        # the files of the package have an archive of their own
        inner, = (name for name in tar.getnames() if name.endswith(".tar.gz"))
        with tarfile.open(fileobj=tar.extractfile(inner)) as files:
            return (description, names | {name.removeprefix("./") for name in files.getnames()})

@pytest.fixture
def assets(tmp_path) -> Path:
    folder = tmp_path / "assets"
    folder.mkdir()
    (folder / "file").write_text("content")
    return (folder)

def config(folder: Path, *, name: str = "tested", options: str = "[]", steps: str = COPY) -> Path:
    path = folder / "config.yaml"
    path.write_text(CONFIG.format(name=name, options=options, steps=steps))
    return (path)

@pytest.mark.parametrize("files, recipe, name", [
    ("wizard_demo/files", "wizard_demo/config.yaml", "wizard_demo"),
    ("integration_demo/files-1.0.0", "integration_demo/config-1.0.0.yaml", "integration_demo"),
    ("integration_demo/files-2.0.0", "integration_demo/config-2.0.0.yaml", "integration_demo"),
    ("service_demo/files", "service_demo/config.yaml", "service_demo")])
def test_examples(tmp_path, files, recipe, name):
    package(tmp_path, EXAMPLES / files, EXAMPLES / recipe)
    description, content = result_of(tmp_path)
    assert description["package"] == name
    assert {path.name for path in (EXAMPLES / files).iterdir()} <= {Path(item).name for item in content}
    assert any(item.upper().endswith(".WIZARD") for item in content)

def test_description_of_the_package(tmp_path, assets):
    package(tmp_path, assets, config(tmp_path))
    description, _ = result_of(tmp_path)
    assert (description["package"], description["version"], description["depends"]) == ("tested", "1.0", ["library"])

def test_same_files_give_the_same_procedure(tmp_path, assets):
    recipe = config(tmp_path)
    for name in ("first", "second"):
        package(tmp_path, "--wizard", recipe, tmp_path / name)
    assert (tmp_path / "first").read_bytes() == (tmp_path / "second").read_bytes()

@pytest.mark.parametrize(
    "changes, message",
    [
        ({"steps": "[{fly: {to: moon}}]"}, "fly"),
        ({"steps": "[{copy: {from: file}}]"}, "to is required"),
        ({"steps": "[copy]"}, "Invalid step"),
        ({"steps": "[{copy: {from: a, to: b}, mkdir: {path: c}}]"}, "indented"),
        ({"options": "[{name: '1 2', prompt: x, type: string, default: ''}]"}, "not a valid variable name"),
        ({"options": "[{name: A, prompt: x, type: colour, default: ''}]"}, "should be one of"),
        ({"options": "[{name: A, type: string, default: ''}, {name: A, type: string, default: ''}]"}, "declared twice"),
        ({"options": "{}x"}, ""),
    ],
    ids=[
        "unknown step",
        "missing field",
        "text step",
        "two steps in one",
        "option name",
        "option type",
        "same option",
        "syntax",
    ],
)
def test_mistakes_are_explained(tmp_path, assets, changes, message):
    assert message in package(tmp_path, assets, config(tmp_path, **changes), status=1)
    assert not list(tmp_path.glob("temp/*.tar.gz"))

def test_wrong_arguments(tmp_path, assets):
    assert "Usage" in package(tmp_path, "--help")
    assert "Usage" in package(tmp_path, "one", status=1)
    assert "not a directory" in package(tmp_path, tmp_path / "missing", config(tmp_path), status=1)
    assert "failed" in package(tmp_path, assets, tmp_path / "missing.yaml", status=1)
    package(tmp_path, "--wizard", config(tmp_path, steps="[{fly: {}}]"), tmp_path / "out", status=1)
    assert not (tmp_path / "out").exists()
