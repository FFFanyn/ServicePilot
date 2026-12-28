"""兼容原有脚本启动命令。"""

import runpy
import sys
from importlib import import_module
from pathlib import Path

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    runpy.run_module("infrastructure.mcp.order_server", run_name="__main__")
else:
    sys.modules[__name__] = import_module("infrastructure.mcp.order_server")
