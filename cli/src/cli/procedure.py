import sys
from importlib import import_module
from importlib.machinery import ModuleSpec
from importlib.util import module_from_spec
from os.path import abspath, expanduser, isdir, isfile, join
from shutil import rmtree
from tempfile import mkdtemp

from ..packaging import get_resource, is_frozen

# F30: user procedure replacing the one of a package (wcr install <pkg> --procedure=<file>).
# A .yaml/.yml uses the wcrpackager syntax (options:/install:/uninstall:, metadata optional)
# and is compiled into a .WIZARD; any other file must be an already compiled .WIZARD.

YAML_EXTENSIONS = (".yaml", ".yml")
COMPILED_NAME = "procedure.WIZARD"

# sources of the packager: shipped inside the executable, or in the repository
PACKAGER_BUNDLED = "packager"
PACKAGER_REPOSITORY = join("hosting", "mirror-server", "src")
PACKAGER_MODULE = "wcr_packager"


def _load_compiler():
    """The packager is a package named `src`, like this CLI: load it under another name."""
    root = get_resource(PACKAGER_BUNDLED if is_frozen() else PACKAGER_REPOSITORY)

    if (PACKAGER_MODULE not in sys.modules):
        if (not isdir(root)):
            raise RuntimeError(f"packager sources not found in {root}")
        spec = ModuleSpec(PACKAGER_MODULE, None, is_package=True)
        spec.submodule_search_locations = [root]
        sys.modules[PACKAGER_MODULE] = module_from_spec(spec)
    return (import_module(f"{PACKAGER_MODULE}.builder"))


class Procedure:
    """Resolves --procedure into a .WIZARD path; use as a context manager
    so the compiled file is removed afterwards."""

    def __init__(self, path: str):
        self.source = abspath(expanduser(path))
        self.path = None
        self.error = None
        self._tmp_dir = None

    def __enter__(self):
        if (not isfile(self.source)):
            self.error = f"procedure '{self.source}' not found."
        elif (self.source.lower().endswith(YAML_EXTENSIONS)):
            self._compile()
        else:
            self.path = self.source
        return (self)

    def __exit__(self, *exc):
        if (self._tmp_dir):
            rmtree(self._tmp_dir, ignore_errors=True)
        return (False)

    def _compile(self):
        self._tmp_dir = mkdtemp(prefix="wcr-procedure-")
        output = join(self._tmp_dir, COMPILED_NAME)

        try:
            _load_compiler().compile_procedure(self.source, output)
        except Exception as e:
            self.error = f"cannot compile '{self.source}':\n{e}"
            return
        self.path = output
