"""旧导入路径，复用 agents.middleware.order_input_guard 的模块对象。"""

import sys
from importlib import import_module

sys.modules[__name__] = import_module("agents.middleware.order_input_guard")
