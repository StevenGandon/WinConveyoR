class ConfigKey:
    def __init__(self, content_type = str, /, required = True, default = None, choices = ()):
        self.required = required
        self.choices = choices
        self.default = default

        self.type = content_type

class ConfigSchema:
    def __init__(self, content):
        self.content = content

class ConfigSchemaBank:
    def __init__(self, **kwargs):
        self.schemas = {**kwargs}
