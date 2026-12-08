"""收集、编码表情图片，或手动构建索引。
用法: python -m data.build_builtin_index
"""
import argparse
from pathlib import Path
import numpy as np
from PIL import Image

import config
from engine.clip_encoder import CLIPEncoder
from data.sticker_index import StickerIndex


def collect_stickers(dirs) -> list[Path]:
    """收集所有表情包文件路径"""
    paths = []
    for d in dirs:
        directory = Path(d)
        if not directory.is_dir():
            raise FileNotFoundError(f"表情目录不存在：{directory.name}")
        paths.extend(path.resolve() for path in directory.rglob("*")
                     if path.suffix.lower() in {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp"}
                     and path.is_file())
    return sorted(set(paths))


def encode_stickers(encoder, paths):
    """逐张编码，解码失败时指出需要修复的图片。"""
    for path in paths:
        try:
            with Image.open(path) as source:
                image = source.convert("RGB")
        except OSError as error:
            raise ValueError(f"无法打开表情图片：{path.name}") from error
        yield encoder.encode_image(image)


def build_index(sticker_dirs=None, output_dir=config.DATA_DIR):
    paths = collect_stickers(config.STICKER_DIRS if sticker_dirs is None else sticker_dirs)
    if not paths:
        raise ValueError("未找到任何表情图片")

    print(f"找到 {len(paths)} 张图片，正在加载 CLIP 模型并建立索引")
    encoder = CLIPEncoder(model_name=config.CLIP_MODEL)
    index = StickerIndex(index_dir=output_dir, dimension=encoder.dim)
    index.build(paths, np.stack(list(encode_stickers(encoder, paths))))
    index.save()
    print(f"索引已保存到 {output_dir}，共 {index.size} 张图片")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="构建表情索引")
    parser.add_argument("--output", type=Path, default=config.DATA_DIR, help="索引输出目录")
    build_index(output_dir=parser.parse_args().output)
