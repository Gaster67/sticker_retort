"""全局配置，所有可调参数集中管理"""
from pathlib import Path

# ---- 路径 ----
BASE_DIR = Path(__file__).parent
DATA_DIR = BASE_DIR / "data"
BUILTIN_DIR = DATA_DIR / "builtin_stickers"
INDEX_PATH = DATA_DIR / "index.faiss"
PATHS_JSON = DATA_DIR / "paths.json"

# ---- 监控 ----
MONITOR_INTERVAL_MS = 500       # 截屏间隔(毫秒)
COOLDOWN_SECONDS = 3.0          # 发送后冷却(秒)
WECHAT_WINDOW_TITLE = "微信"    # 微信窗口标题关键词

# ---- 匹配 ----
CLIP_MODEL = "ViT-B/32"         # CLIP 模型标识
MATCH_TOP_K = 3                 # 每区候选数
MATCH_MIN_SCORE = 0.3           # 最低匹配分数阈值

# ---- 悬浮窗 ----
POPUP_TIMEOUT_SEC = 10.0        # 悬浮窗超时关闭(秒)
THUMBNAIL_SIZE = 80             # 缩略图尺寸(像素)

# ---- 情绪关键词(对抗区) ----
RETORT_EMOTIONS = ["不屑", "反击", "嫌弃", "碾压", "嘲笑", "冷漠"]

# ---- 默认模式 ----
DEFAULT_MODE = "manual"         # "manual"(弹窗候选) | "auto"(全自动)

# ---- 库目录(用户可追加) ----
STICKER_DIRS = [str(BUILTIN_DIR)]
