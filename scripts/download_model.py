"""下载 CLIP ViT-B/32 模型（支持 HuggingFace 镜像）

用法:
    python scripts/download_model.py              # 自动检测镜像
    python scripts/download_model.py --mirror     # 强制使用 hf-mirror.com
    python scripts/download_model.py --direct     # 直连 HuggingFace
"""
import os
import sys
import argparse
from pathlib import Path

# 确保项目根目录在 path
sys.path.insert(0, str(Path(__file__).parent.parent))

MIRROR_URL = "https://hf-mirror.com"


def test_connection():
    """测试能否连接到 HuggingFace"""
    import urllib.request
    try:
        urllib.request.urlopen("https://huggingface.co", timeout=5)
        return True
    except Exception:
        return False


def main():
    parser = argparse.ArgumentParser(description="下载 CLIP ViT-B/32 模型")
    parser.add_argument("--mirror", action="store_true", help="强制使用 hf-mirror.com")
    parser.add_argument("--direct", action="store_true", help="强制直连 HuggingFace")
    args = parser.parse_args()

    if args.mirror:
        use_mirror = True
    elif args.direct:
        use_mirror = False
    else:
        # 自动检测
        can_connect = test_connection()
        use_mirror = not can_connect
        if use_mirror:
            print("⚠️  无法连接 HuggingFace，自动切换到镜像...")
        else:
            print("✅ 可直连 HuggingFace")

    if use_mirror:
        os.environ["HF_ENDPOINT"] = MIRROR_URL
        print(f"📡 使用镜像: {MIRROR_URL}")

    print("📦 正在加载 CLIP ViT-B/32 模型（首次需下载约 605 MB）...")
    print("   请耐心等待，下载进度在下方显示...\n")

    from engine.clip_encoder import CLIPEncoder
    import numpy as np
    from PIL import Image

    # 触发模型下载
    encoder = CLIPEncoder(model_name="ViT-B/32")

    # 快速验证
    img = Image.new("RGB", (224, 224), color=(255, 0, 0))
    vec = encoder.encode_image(img)
    text_vec = encoder.encode_text("测试文本")

    assert vec.shape == (512,), f"图像向量维度错误: {vec.shape}"
    assert text_vec.shape == (512,), f"文本向量维度错误: {text_vec.shape}"
    assert abs(np.linalg.norm(vec) - 1.0) < 0.01, "向量未归一化"

    print(f"\n✅ CLIP 模型加载成功！")
    print(f"   图像向量维度: {vec.shape}")
    print(f"   文本向量维度: {text_vec.shape}")
    print(f"   向量已 L2 归一化")


if __name__ == "__main__":
    main()
