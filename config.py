"""运行参数、资源位置和用户设置的默认值。"""
from dataclasses import dataclass
from pathlib import Path

# ---- 路径 ----
BASE_DIR = Path(__file__).parent
DATA_DIR = BASE_DIR / "data"
BUILTIN_DIR = DATA_DIR / "builtin_stickers"
CHINESE_BQB_DIR = BUILTIN_DIR / "ChineseBQB"
INDEX_PATH = DATA_DIR / "index.faiss"
PATHS_JSON = DATA_DIR / "paths.json"

# ---- 通用 ----
COOLDOWN_SECONDS = 3.0          # 发送后冷却(秒)
WECHAT_WINDOW_TITLE = "微信"    # 微信窗口标题关键词
MAX_STICKERS_PER_RECOGNITION = 10  # 单次识别最多处理的贴图数

# ---- 匹配 ----
CLIP_MODEL = "ViT-B/32"         # CLIP 模型标识
MATCH_TOP_K = 3                 # 每区候选数
MATCH_MIN_SCORE = 0.3           # 最低匹配分数阈值

# ---- 悬浮窗 ----
POPUP_TIMEOUT_SEC = 10.0        # 悬浮窗超时关闭(秒)
THUMBNAIL_SIZE = 80             # 缩略图尺寸(像素)

# ---- 情绪关键词(对抗区) ----
RETORT_EMOTIONS = ("不屑", "反击", "嫌弃", "碾压", "嘲笑", "冷漠")

# ---- 库目录(用户可追加) ----
STICKER_DIRS = [BUILTIN_DIR]


@dataclass(frozen=True)
class UserSettings:
    cooldown: float = COOLDOWN_SECONDS
    min_score: float = MATCH_MIN_SCORE
    top_k: int = MATCH_TOP_K
    popup_timeout: float = POPUP_TIMEOUT_SEC
    sticker_dirs: tuple[Path, ...] = ()

    @classmethod
    def load(cls, store):
        store.sync()
        if store.status() != store.Status.NoError:
            raise OSError("无法读取用户设置")
        settings = cls(
            cooldown=store.value("cooldown", COOLDOWN_SECONDS, type=float),
            min_score=store.value("min_score", MATCH_MIN_SCORE, type=float),
            top_k=store.value("top_k", MATCH_TOP_K, type=int),
            popup_timeout=store.value("popup_timeout", POPUP_TIMEOUT_SEC, type=float),
            sticker_dirs=tuple(Path(path) for path in store.value("sticker_dirs", [], type=list)),
        )
        if not (0.5 <= settings.cooldown <= 30 and 0 <= settings.min_score <= 1
                and 1 <= settings.top_k <= 10 and 3 <= settings.popup_timeout <= 60):
            raise ValueError("用户设置中的冷却时间、最低得分、候选数或超时超出范围")
        return settings

    def save(self, store) -> None:
        store.setValue("cooldown", self.cooldown)
        store.setValue("min_score", self.min_score)
        store.setValue("top_k", self.top_k)
        store.setValue("popup_timeout", self.popup_timeout)
        store.setValue("sticker_dirs", [str(path) for path in self.sticker_dirs])
        store.sync()
        if store.status() != store.Status.NoError:
            raise OSError("无法写入用户设置")
