"""pytest 共享夹具"""
import sys
from pathlib import Path
import pytest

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
