from importlib import import_module

__all__ = ["initialize_database", "initialize_store"]


def __getattr__(name):
    if name == "settings":
        return import_module("core.settings").settings
    if name in __all__:
        return getattr(import_module("memory.short_term"), name)
    raise AttributeError(name)
