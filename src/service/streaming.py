"""旧导入路径，复用 api.streaming 的模块对象。"""

import sys
from importlib import import_module

sys.modules[__name__] = import_module("api.streaming")
