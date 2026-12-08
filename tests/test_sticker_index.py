"""测试 StickerIndex FAISS 索引管理"""
import tempfile
import json
from pathlib import Path
import pytest
import numpy as np
from PIL import Image
from data.sticker_index import StickerIndex


@pytest.fixture
def temp_index_dir():
    with tempfile.TemporaryDirectory() as tmpdir:
        yield Path(tmpdir)


@pytest.fixture
def sample_images(tmp_path):
    """创建 5 张不同颜色的测试图片"""
    images = []
    for i, color in enumerate([(255, 0, 0), (0, 255, 0), (0, 0, 255),
                                (255, 255, 0), (0, 255, 255)]):
        img = Image.new("RGB", (64, 64), color=color)
        path = tmp_path / f"test_{i}.png"
        img.save(path)
        images.append(path)
    return images


class TestStickerIndex:
    def test_empty_index(self, temp_index_dir):
        idx = StickerIndex(index_dir=temp_index_dir)
        assert idx.size == 0

    def test_build_from_embeddings(self, temp_index_dir, sample_images):
        idx = StickerIndex(index_dir=temp_index_dir, dimension=128)
        fake_embeddings = np.random.randn(5, 128).astype(np.float32)
        idx.build(sample_images, embeddings=fake_embeddings)
        assert idx.size == 5

    def test_search_returns_top_k(self, temp_index_dir, sample_images):
        idx = StickerIndex(index_dir=temp_index_dir, dimension=128)
        fake_embeddings = np.random.randn(5, 128).astype(np.float32)
        idx.build(sample_images, embeddings=fake_embeddings)
        query = np.random.randn(1, 128).astype(np.float32)
        scores, indices = idx.search(query, k=3)
        assert len(indices) == 3
        assert len(scores) == 3
        assert all(0 <= i < 5 for i in indices)

    def test_search_on_empty_index_returns_empty(self, temp_index_dir):
        idx = StickerIndex(index_dir=temp_index_dir, dimension=128)
        scores, indices = idx.search(np.random.randn(1, 128).astype(np.float32), k=3)
        assert len(indices) == 0
        assert len(scores) == 0

    def test_save_and_load(self, temp_index_dir, sample_images):
        idx1 = StickerIndex(index_dir=temp_index_dir, dimension=128)
        fake_embeddings = np.random.randn(5, 128).astype(np.float32)
        idx1.build(sample_images, embeddings=fake_embeddings)
        idx1.save()

        idx2 = StickerIndex(index_dir=temp_index_dir, dimension=128)
        idx2.load()
        assert idx2.size == 5
        # 验证路径一致
        for i in range(5):
            assert idx2.get_path(i) == str(sample_images[i])

    def test_add_single(self, temp_index_dir, sample_images):
        idx = StickerIndex(index_dir=temp_index_dir, dimension=128)
        idx.build(sample_images[:3], embeddings=np.random.randn(3, 128).astype(np.float32))
        assert idx.size == 3
        idx.add(sample_images[3], embedding=np.random.randn(1, 128).astype(np.float32))
        assert idx.size == 4

    def test_build_without_embeddings_raises(self, temp_index_dir, sample_images):
        idx = StickerIndex(index_dir=temp_index_dir, dimension=128)
        with pytest.raises(ValueError):
            idx.build(sample_images, embeddings=None)

    def test_mismatched_paths_and_embeddings_raises(self, temp_index_dir, sample_images):
        idx = StickerIndex(index_dir=temp_index_dir, dimension=128)
        fake_embeddings = np.random.randn(3, 128).astype(np.float32)  # 3 != 5
        with pytest.raises(ValueError):
            idx.build(sample_images, embeddings=fake_embeddings)

    def test_load_relocates_legacy_builtin_paths(self, tmp_path):
        data_dir = tmp_path / "新位置" / "data"
        builtin_dir = data_dir / "builtin_stickers"
        sticker = builtin_dir / "ChineseBQB" / "表情.png"
        sticker.parent.mkdir(parents=True)
        Image.new("RGB", (8, 8)).save(sticker)
        index = StickerIndex(data_dir, dimension=2)
        index.build([sticker], np.array([[1, 0]], dtype=np.float32))
        index.save()
        paths_file = data_dir / "paths.json"
        assert json.loads(paths_file.read_text(encoding="utf-8")) == ["builtin_stickers/ChineseBQB/表情.png"]

        paths_file.write_text(json.dumps([r"E:\旧目录\data\builtin_stickers\ChineseBQB\表情.png"]),
                              encoding="utf-8")
        index.load(builtin_dir=builtin_dir)
        assert index.get_path(0) == str(sticker)
        assert index.search(np.array([1, 0]))[0].tolist() == [1.0]
        sticker.unlink()
        with pytest.raises(FileNotFoundError, match="缺少 1 张"):
            index.load(builtin_dir=builtin_dir)
