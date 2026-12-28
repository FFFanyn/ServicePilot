"""旧导入路径，复用 rag.reranking.rerank 的模块对象。"""

import sys
from importlib import import_module

sys.modules[__name__] = import_module("rag.reranking.rerank")
