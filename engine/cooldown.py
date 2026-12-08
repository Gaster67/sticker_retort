"""去重缓存 + 冷却管理 — 防回音壁第二、三道关"""
import time
import imagehash
from PIL import Image


class SentStickerCache:
    """已发送表情包的 pHash 集合，防止程序回应自己的输出。

    防回音壁第二道关：匹配时过滤掉已发送的图。
    """

    def __init__(self):
        self._cache: set[str] = set()

    def add(self, phash: str) -> None:
        """记录一个已发送的表情包哈希"""
        self._cache.add(phash)

    def contains(self, phash: str) -> bool:
        """检查哈希是否已在缓存中"""
        return phash in self._cache

    def clear(self) -> None:
        """清空缓存"""
        self._cache.clear()

    @staticmethod
    def compute_phash(image: Image.Image) -> str:
        """计算图片的感知哈希(pHash)，用于去重"""
        return str(imagehash.phash(image))

    def add_image(self, image: Image.Image) -> str:
        """计算并记录图片的 pHash，返回哈希值"""
        phash = self.compute_phash(image)
        self.add(phash)
        return phash

    def contains_image(self, image: Image.Image) -> bool:
        """检查图片的 pHash 是否已在缓存中"""
        return self.contains(self.compute_phash(image))

    def __len__(self) -> int:
        return len(self._cache)


class CooldownManager:
    """冷却时间管理 — 发送后暂停截屏分析。

    防回音壁第三道关：发送后冷却，等自己的表情包"沉下去"再继续监控。
    """

    def __init__(self, duration: float = 3.0):
        self._duration = duration
        self._start_time: float | None = None

    def start(self) -> None:
        """开始冷却"""
        self._start_time = time.monotonic()

    def set_duration(self, duration: float) -> None:
        """更新当前及后续冷却周期使用的时长。"""
        self._duration = duration

    def is_cooling(self) -> bool:
        """检查是否在冷却中"""
        if self._start_time is None:
            return False
        elapsed = time.monotonic() - self._start_time
        if elapsed >= self._duration:
            self._start_time = None
            return False
        return True

    @property
    def remaining(self) -> float:
        """剩余冷却时间(秒)"""
        if self._start_time is None:
            return 0.0
        return max(0.0, self._duration - (time.monotonic() - self._start_time))
