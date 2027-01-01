from ..common import get_resource
from ..wizard import InstructionLoader, WizardArgument
from .config import ConfigError, YAMLConfigReader

_TYPEDEFS = "assets/wizard/typedef_x64.xml"
_INSTRUCTIONS = "assets/wizard/instructions_v0.xml"

class CompileError(Exception):
    pass

def _init_typedef():
    loader: InstructionLoader = InstructionLoader()

    loader.load(get_resource(_TYPEDEFS))
    for typedef, (size, is_str) in loader.data_types.items():
        WizardArgument._ARGS[typedef] = size
        if (is_str and typedef not in WizardArgument._STR_ARGS):
            WizardArgument._STR_ARGS.append(typedef)

def _init_ops(version: int):
    loader: InstructionLoader = InstructionLoader()

    loader.load(get_resource(_INSTRUCTIONS))
    if (version not in loader.instructions_set):
        raise CompileError(f"no instruction set for version '{version}'.")
    YAMLConfigReader._OP_KEYS.update(loader.instructions_set[version])

def read_config(config_path: str) -> tuple:
    """Parses a package configuration. Returns (config, messages); config is None if there are errors."""
    config: YAMLConfigReader = YAMLConfigReader(config_path)
    messages = []

    config.parse()
    while (config.has_message()):
        messages.append(config.pop_message())
    if (any(isinstance(message, ConfigError) for message in messages)):
        return (None, messages)

    _init_typedef()
    _init_ops(config.version)
    return (config, messages)

def compile_procedure(config_path: str, output_path: str) -> list:
    """Compiles the procedure of a configuration alone (.WIZARD), without any package."""
    config, messages = read_config(config_path)

    if (config is None):
        raise CompileError('\n'.join(map(str, messages)))
    config.to_wizard().write(output_path)
    return (messages)
