"""支持 `python -m netops_agent` 直接运行 CLI。"""
from .cli import main

raise SystemExit(main())
