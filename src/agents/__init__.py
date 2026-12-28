from importlib import import_module

__all__ = [
    "get_agent",
    "load_agent",
    "get_all_agent_info",
    "DEFAULT_AGENT",
    "AgentGraph",
    "AgentGraphLike",
]


def __getattr__(name):
    if name in __all__:
        return getattr(import_module("agents.agents"), name)
    raise AttributeError(name)
