"""测试 StickerIndex FAISS 索引管理"""
import tempfile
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
