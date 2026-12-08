"""CLIP 模型封装 — 图像和文本编码，用于表情包检索"""
import numpy as np
from PIL import Image


class CLIPEncoder:
    """CLIP ViT-B/32 编码器，将图像和文本映射到同一向量空间。

    L2 归一化输出，与 FAISS IndexFlatIP(内积) 配合使用等价于余弦相似度。

    **Windows 注意事项**：当项目路径包含非 ASCII 字符时，torch DLL 加载会失败。
    本模块将 torch/open_clip 的导入延迟到 __init__ 中，避免模块级导入触发此错误。
    """

    def __init__(self, model_name: str = "ViT-B/32", pretrained: str | None = None):
        if pretrained is None:
            pretrained = "laion2b_s34b_b79k"
        # 内置模型的权重和分词器使用同一个 OpenCLIP 配置名。
        if ":" not in model_name:
            model_name = model_name.replace("/", "-")
        self._model_name = model_name
        self._model, _, self._preprocess = self._load_model(model_name, pretrained)
        self._tokenizer = self._load_tokenizer(model_name)
        self._model.eval()

    @staticmethod
    def _load_model(model_name: str, pretrained: str):
        """延迟加载 open_clip 模型（避免模块级导入触发 Windows DLL 问题）"""
        import torch  # must be before open_clip on Windows
        import open_clip
        return open_clip.create_model_and_transforms(model_name, pretrained=pretrained)

    @staticmethod
    def _load_tokenizer(model_name: str):
        """延迟加载 tokenizer"""
        import open_clip
        return open_clip.get_tokenizer(model_name)

    @property
    def dim(self) -> int:
        """embedding 维度"""
        return self._model.visual.output_dim

    def _preprocess_image(self, image: Image.Image):
        """预处理图像为模型输入格式"""
        return self._preprocess(image).unsqueeze(0)

    def encode_image(self, image: Image.Image) -> np.ndarray:
        """编码单张图片，返回 (dim,) float32 L2 归一化向量"""
        import torch
        with torch.no_grad():
            img_tensor = self._preprocess_image(image)
            features = self._model.encode_image(img_tensor)
            features = features / features.norm(dim=-1, keepdim=True)
            return features.squeeze(0).numpy().astype(np.float32)

    def encode_text(self, text: str) -> np.ndarray:
        """编码单个文本，返回 (dim,) float32 L2 归一化向量"""
        return self.encode_texts([text])[0]

    def encode_texts(self, texts: list[str]) -> np.ndarray:
        """批量编码文本，返回 (N, dim) float32"""
        import torch
        with torch.no_grad():
            tokens = self._tokenizer(texts)
            features = self._model.encode_text(tokens)
            features = features / features.norm(dim=-1, keepdim=True)
            return features.numpy().astype(np.float32)
