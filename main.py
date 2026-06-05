"""StickerRetort — 微信表情包手动回怼程序入口。

右下角迷你面板 → 点击"检测表情包" → 弹出回怼候选。
"""
import sys
import signal
from pathlib import Path

from PySide6.QtWidgets import QApplication

import config
from engine.clip_encoder import CLIPEncoder
from engine.cooldown import SentStickerCache, CooldownManager
from engine.layout_analyzer import LayoutAnalyzer
from engine.matcher import MatchEngine
from engine.recognizer import StickerRecognizer
from engine.sender import SendController
from data.sticker_index import StickerIndex
from ui.mini_window import MiniWindow
from ui.multi_sticker_panel import MultiStickerPanel
from ui.settings_window import SettingsWindow


def build_index(encoder, index):
    """首次运行构建 FAISS 索引。"""
    sticker_paths = []
    for sticker_dir in config.STICKER_DIRS:
        d = Path(sticker_dir)
        if d.exists():
            for ext in ("*.png", "*.jpg", "*.jpeg", "*.gif", "*.webp"):
                sticker_paths.extend(d.rglob(ext))

    if not sticker_paths:
        print("未找到表情包文件，跳过索引构建")
        return

    print(f"正在为 {len(sticker_paths)} 张表情包建立索引...")
    from PIL import Image
    import numpy as np

    embeddings = []
    valid_paths = []
    for p in sticker_paths:
        try:
            img = Image.open(p).convert("RGB")
            emb = encoder.encode_image(img)
            embeddings.append(emb)
            valid_paths.append(p)
        except Exception as e:
            print(f"  跳过 {p.name}: {e}")

    if valid_paths:
        embeddings = np.stack(embeddings)
        index.build(valid_paths, embeddings)
        index.save()
        print(f"索引建立完成：{index.size} 张表情包")


def main():
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)

    # ── 初始化组件 ────────────────────────────────────────────────
    sent_cache = SentStickerCache()
    cooldown = CooldownManager(duration=config.COOLDOWN_SECONDS)

    print("加载 CLIP 模型...")
    encoder = CLIPEncoder(model_name=config.CLIP_MODEL)

    index = StickerIndex(index_dir=config.DATA_DIR, dimension=encoder.dim)
    try:
        index.load()
        print(f"索引已加载：{index.size} 张表情包")
    except FileNotFoundError:
        print("索引未找到，正在构建...")
        build_index(encoder, index)

    layout_analyzer = LayoutAnalyzer()
    matcher = MatchEngine(
        encoder=encoder, index=index, sent_cache=sent_cache,
        emotions=config.RETORT_EMOTIONS,
    )
    sender = SendController(window_title=config.WECHAT_WINDOW_TITLE)

    # 识别器（基准帧差分）
    recognizer = StickerRecognizer(layout_analyzer, sender)

    # 结果面板
    panel = MultiStickerPanel(timeout=config.POPUP_TIMEOUT_SEC)

    # 迷你控制面板
    mini = MiniWindow()

    # ── 核心逻辑：识别 → 匹配 → 展示 ────────────────────────────

    def on_recognize():
        mini.set_detecting(True)
        QApplication.processEvents()  # 立即刷新按钮状态

        print("[识别] 截屏分析中...")
        sticker_images = recognizer.recognize()

        if not sticker_images:
            mini.set_detecting(False)
            print("[识别] 未检测到贴图")
            return

        print(f"[识别] 检测到 {len(sticker_images)} 个贴图，开始匹配...")
        groups = []
        for i, img in enumerate(sticker_images):
            result = matcher.match(img)
            if not result.is_empty:
                groups.append((img, result))
                print(f"  #{i+1} 匹配到 {len(result.all_paths)} 个候选")

        mini.set_detecting(False)

        if not groups:
            print("[识别] 所有贴图均无匹配结果")
            return

        print(f"[识别] 弹出 {len(groups)} 组结果")
        panel.show_with_results(groups)

    def on_send(path: str):
        sender.send_image(Path(path))
        sent_cache.add(path)
        cooldown.start()
        print(f"[发送] {Path(path).name}")

    # ── 信号连接 ──────────────────────────────────────────────────

    mini.detect_clicked.connect(on_recognize)
    mini.quit_clicked.connect(app.quit)
    mini.settings_clicked.connect(lambda: SettingsWindow().exec())

    panel.sticker_clicked.connect(on_send)
    panel.dismissed.connect(lambda: None)
    panel.re_recognize.connect(on_recognize)

    # ── 退出处理 ──────────────────────────────────────────────────

    def _shutdown():
        app.quit()

    signal.signal(signal.SIGINT, lambda *a: _shutdown())
    signal.signal(signal.SIGTERM, lambda *a: _shutdown())

    mini.show()
    print("StickerRetort 已就绪 — 点击右下角面板「检测表情包」")

    sys.exit(app.exec())


if __name__ == "__main__":
    main()
