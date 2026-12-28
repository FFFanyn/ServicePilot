"""旧导入路径，复用 orchestration.task_schema 的模块对象。"""

import sys
from importlib import import_module

sys.modules[__name__] = import_module("orchestration.task_schema")
