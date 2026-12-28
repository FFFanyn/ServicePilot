"""旧导入路径，复用 rag.indexing.documents 的模块对象。"""

import sys
from importlib import import_module

sys.modules[__name__] = import_module("rag.indexing.documents")
