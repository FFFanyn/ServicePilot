"""旧导入路径，复用 agents.middleware.tool_call_limit 的模块对象。"""

import sys
from importlib import import_module

sys.modules[__name__] = import_module("agents.middleware.tool_call_limit")
