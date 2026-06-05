"""集成测试 — 完整链路验证"""
import pytest
import numpy as np
from PIL import Image, ImageDraw


def make_mock_wechat_screenshot(width=600, height=400):
    """生成模拟微信截图（对方白色气泡+底部输入框）"""
    img = Image.new("RGB", (width, height), color=(240, 240, 240))
    draw = ImageDraw.Draw(img)
    # 对方气泡(左侧白底)
    draw.rounded_rectangle([20, 80, 250, 150], radius=8,
                           fill=(255, 255, 255), outline=(220, 220, 220))
    # 多彩"表情包"内容（彩色像素确保 is_sticker_like 判定为 True）
    for x in range(40, 230):
        for y in range(100, 140):
            draw.point((x, y), fill=((x * 3) % 256, (y * 5) % 256, 128))
    # 底部输入框
    draw.rectangle([0, height - 60, width, height], fill=(255, 255, 255))
    return img


class TestFullPipeline:
    """测试完整管道：截图 → 布局分析 → 匹配 → 弹窗模拟"""

    def test_layout_analyzer_on_mock_screenshot(self):
        """帧差分：两张截图（一张有贴图一张没有）→ 检测到新贴图"""
        from engine.layout_analyzer import LayoutAnalyzer, Side

        # 基准帧：空聊天区域
        old = Image.new("RGB", (600, 400), color=(240, 240, 240))
        draw = ImageDraw.Draw(old)
        draw.rectangle([0, 340, 600, 400], fill=(255, 255, 255))

        # 新帧：在聊天区域左侧画一个色彩丰富的贴图（使用高对比度颜色）
        new = old.copy()
        ndraw = ImageDraw.Draw(new)
        # 画一个色彩丰富的"贴图"区域（在ROI内：x∈[216,312], y∈[32,328]）
        for x in range(230, 295):
            for y in range(80, 195):
                ndraw.point((x, y), fill=((x * 7) % 256, (y * 11) % 256, 200))

        analyzer = LayoutAnalyzer()
        bubbles = analyzer.diff_bubbles(old, new, side_filter=Side.LEFT)

        assert len(bubbles) >= 1, f"帧差分应检测到至少一个新区域, got {len(bubbles)}"
        bubble = bubbles[-1]
        assert bubble.side == Side.LEFT

        bubble_img = analyzer.extract_bubble_image(new, bubble)
        assert bubble_img.size[0] > 0 and bubble_img.size[1] > 0

        assert analyzer.is_sticker_like(bubble_img), "彩色区域应被判定为表情包"

    def test_matcher_with_fake_components(self):
        """匹配引擎：FakeEncoder + FakeIndex → 返回双区结果"""
        from engine.matcher import MatchEngine
        from engine.cooldown import SentStickerCache

        class FakeEncoder:
            dim = 512
            def encode_image(self, img):
                return np.random.randn(512).astype(np.float32)
            def encode_texts(self, texts):
                return np.random.randn(len(texts), 512).astype(np.float32)

        class FakeIndex:
            def __init__(self):
                self.size = 10
                raw = np.random.randn(10, 512).astype(np.float32)
                norms = np.linalg.norm(raw, axis=1, keepdims=True) + 1e-8
                self._vecs = (raw / norms).astype(np.float32)
            def search(self, q, k):
                return (np.random.uniform(0.3, 0.9, k).astype(np.float32),
                        np.random.choice(10, k, replace=False))
            def get_path(self, i):
                return f"/fake/{i}.png"
            def reconstruct(self, i):
                return self._vecs[int(i)]

        engine = MatchEngine(
            encoder=FakeEncoder(), index=FakeIndex(),
            sent_cache=SentStickerCache(), emotions=["不屑", "反击"],
        )
        img = Image.new("RGB", (100, 100), color=(255, 128, 0))
        result = engine.match(img, top_k=3)
        assert not result.is_empty
        assert len(result.all_paths) >= 1

    def test_cooldown_pipeline(self):
        """冷却管道：发送 → 入缓存 → 冷却 → 恢复"""
        import time
        from engine.cooldown import SentStickerCache, CooldownManager

        cache = SentStickerCache()
        cooldown = CooldownManager(duration=0.2)

        img = Image.new("RGB", (64, 64), color=(255, 0, 0))
        cache.add_image(img)
        cooldown.start()

        assert cooldown.is_cooling()
        assert cache.contains_image(img)

        time.sleep(0.25)
        assert not cooldown.is_cooling()

    def test_send_result_logic(self):
        """SendResult 枚举逻辑"""
        from engine.sender import SendResult
        assert SendResult.OK.is_success is True
        assert SendResult.WINDOW_NOT_FOUND.is_success is False
        assert SendResult.CLIPBOARD_FAILED.is_success is False
        assert SendResult.MAX_RETRIES_EXCEEDED.is_success is False
