# -*- coding: utf-8 -*-
"""pytest 共享夹具"""
import os
import sys
from pathlib import Path
import pytest

# Fix: torch DLL loading fails on Windows when modules are loaded from
# paths containing non-ASCII characters. Add torch lib to DLL search path.
# Also handle OpenMP duplicate lib conflict (libomp.dll vs libiomp5md.dll).
if sys.platform == "win32":
    os.environ.setdefault("KMP_DUPLICATE_LIB_OK", "TRUE")
    try:
        import torch
        _torch_lib = Path(torch.__file__).parent / "lib"
        if _torch_lib.exists():
            os.add_dll_directory(str(_torch_lib))
    except Exception:
        pass

# 确保项目根目录在 sys.path
PROJECT_ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(PROJECT_ROOT))


@pytest.fixture
def sample_image():
    """生成一张简单测试用图片 (100x100 RGB, 纯色+文字区域)"""
    from PIL import Image
    img = Image.new("RGB", (100, 100), color=(255, 255, 255))
    return img


@pytest.fixture
def config():
    """返回默认配置对象"""
    import config as cfg
    return cfg
