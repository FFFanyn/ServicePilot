"""兼容原评测命令。"""

import runpy
import sys
from importlib import import_module
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
if __name__ == "__main__":
    runpy.run_module("evaluation.benchmarks.evaluate_semantic_cache", run_name="__main__")
else:
    sys.modules[__name__] = import_module("evaluation.benchmarks.evaluate_semantic_cache")
