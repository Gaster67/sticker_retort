"""StickerRetort — 微信表情包自动回怼程序入口"""
import sys
import signal
from pathlib import Path
from PySide6.QtWidgets import QApplication

import config
from engine.clip_encoder import CLIPEncoder
from engine.cooldown import SentStickerCache, CooldownManager
from engine.layout_analyzer import LayoutAnalyzer
from engine.matcher import MatchEngine
from engine.sender import SendController
from engine.monitor import MonitorLoop
from data.sticker_index import StickerIndex
from ui.system_tray import SystemTray
from ui.floating_panel import FloatingPanel


def build_index(encoder, index):
    """首次运行构建 FAISS 索引"""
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

    # ---- Init components ----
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
        emotions=config.RETORT_EMOTIONS
    )
    sender = SendController(window_title=config.WECHAT_WINDOW_TITLE)

    floating_panel = FloatingPanel(timeout=config.POPUP_TIMEOUT_SEC)

    monitor = MonitorLoop(
        layout_analyzer=layout_analyzer, matcher=matcher, sender=sender,
        cooldown=cooldown, sent_cache=sent_cache,
        interval=config.MONITOR_INTERVAL_MS / 1000.0,
        mode=config.DEFAULT_MODE,
    )

    # ---- Wire signals ----
    def on_match_ready(result, query_img):
        floating_panel.show_with_result(result)

    monitor._on_match_ready = on_match_ready

    floating_panel.sticker_clicked.connect(
        lambda p: (monitor.on_user_click(p), floating_panel.hide())
    )
    floating_panel.dismissed.connect(monitor.on_user_dismiss)
    floating_panel.mode_toggled.connect(lambda m: setattr(monitor, 'mode', m))

    # ---- System tray ----
    tray = SystemTray(app, default_mode=config.DEFAULT_MODE)

    def on_toggle_monitor(active):
        if active:
            monitor.start()
        else:
            monitor.stop()
        tray.set_monitoring_status(active)

    tray.toggle_monitor.connect(on_toggle_monitor)
    tray.toggle_mode.connect(lambda m: setattr(monitor, 'mode', m))
    tray.quit_app.connect(lambda: _shutdown())

    def _shutdown():
        monitor.stop()
        app.quit()

    signal.signal(signal.SIGINT, lambda *a: _shutdown())
    signal.signal(signal.SIGTERM, lambda *a: _shutdown())

    # Default: start monitoring
    monitor.start()
    tray.set_monitoring_status(True)
    tray.show_message("StickerRetort", "表情包回怼已就绪 🐱")

    sys.exit(app.exec())


if __name__ == "__main__":
    main()
