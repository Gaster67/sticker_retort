"""首次运行或手动触发的索引构建脚本
用法: python -m data.build_builtin_index
"""
import sys
from pathlib import Path
import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).parent.parent))

import config
from engine.clip_encoder import CLIPEncoder
from data.sticker_index import StickerIndex


def collect_stickers(dirs: list) -> list[Path]:
    """收集所有表情包文件路径"""
    paths = []
    for d in dirs:
        directory = Path(d)
        if not directory.exists():
            print(f"目录不存在，跳过: {d}")
            continue
        for ext in ("*.png", "*.jpg", "*.jpeg", "*.gif", "*.webp", "*.bmp"):
            paths.extend(directory.rglob(ext))
            paths.extend(directory.rglob(ext.upper()))
    return sorted(set(paths))


def build_index(sticker_dirs=None):
    if sticker_dirs is None:
        sticker_dirs = config.STICKER_DIRS

    paths = collect_stickers(sticker_dirs)
    if not paths:
        print("❌ 未找到任何表情包文件！")
        return

    print(f"找到 {len(paths)} 张图片，加载 CLIP 模型...")
    encoder = CLIPEncoder(model_name=config.CLIP_MODEL)
    index = StickerIndex(index_dir=config.DATA_DIR, dimension=encoder.dim)

    embeddings = []
    valid_paths = []
    failed = 0

    for i, p in enumerate(paths):
        try:
            img = Image.open(p).convert("RGB")
            emb = encoder.encode_image(img)
            embeddings.append(emb)
            valid_paths.append(p)
        except Exception as e:
            failed += 1
            print(f"  跳过 {p.name}: {e}")
        if (i + 1) % 100 == 0:
            print(f"  进度: {i + 1}/{len(paths)}")

    if not valid_paths:
        print("❌ 所有图片处理失败！")
        return

    embeddings = np.stack(embeddings)
    print(f"构建索引: {len(valid_paths)} 张 ({failed} 张跳过)")
    index.build(valid_paths, embeddings)
    index.save()
    print(f"✅ 索引已保存到 {config.INDEX_PATH}")


if __name__ == "__main__":
    build_index()
