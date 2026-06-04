"""测试 CLIPEncoder"""
import pytest
import numpy as np
from PIL import Image
from engine.clip_encoder import CLIPEncoder


@pytest.fixture(scope="module")
def encoder():
    """模块级 fixture，只加载一次模型"""
    return CLIPEncoder(model_name="ViT-B/32")


@pytest.fixture
def test_image():
    return Image.new("RGB", (224, 224), color=(255, 0, 0))


class TestCLIPEncoder:
    def test_encode_image_returns_float32_array(self, encoder, test_image):
        vec = encoder.encode_image(test_image)
        assert isinstance(vec, np.ndarray)
        assert vec.dtype == np.float32

    def test_encode_image_shape(self, encoder, test_image):
        vec = encoder.encode_image(test_image)
        assert vec.ndim == 1
        assert vec.shape[0] == 512  # ViT-B/32 = 512 dims

    def test_encode_image_is_normalized(self, encoder, test_image):
        vec = encoder.encode_image(test_image)
        norm = np.linalg.norm(vec)
        assert abs(norm - 1.0) < 0.01  # L2 normalized

    def test_encode_text_returns_float32_array(self, encoder):
        vec = encoder.encode_text("一只猫")
        assert isinstance(vec, np.ndarray)
        assert vec.dtype == np.float32

    def test_encode_text_shape(self, encoder):
        vec = encoder.encode_text("一只猫")
        assert vec.shape[0] == 512

    def test_encode_text_is_normalized(self, encoder):
        vec = encoder.encode_text("一只猫")
        norm = np.linalg.norm(vec)
        assert abs(norm - 1.0) < 0.01

    def test_encode_texts_batch(self, encoder):
        texts = ["不屑", "反击", "嫌弃"]
        vecs = encoder.encode_texts(texts)
        assert vecs.shape == (3, 512)

    def test_similar_images_produce_similar_vectors(self, encoder):
        """同色图片应该产生更相似的向量"""
        red1 = Image.new("RGB", (224, 224), color=(255, 0, 0))
        red2 = Image.new("RGB", (224, 224), color=(250, 5, 0))
        blue = Image.new("RGB", (224, 224), color=(0, 0, 255))
        v_red1 = encoder.encode_image(red1)
        v_red2 = encoder.encode_image(red2)
        v_blue = encoder.encode_image(blue)
        sim_red = float(np.dot(v_red1, v_red2))
        sim_cross = float(np.dot(v_red1, v_blue))
        assert sim_red > sim_cross, f"Expected {sim_red} > {sim_cross}"
