"""FAISS 索引管理 — 构建、加载、保存、搜索"""
import json
from pathlib import Path, PureWindowsPath
import numpy as np
import faiss


class StickerIndex:
    """管理表情包库的 FAISS 向量索引。"""

    def __init__(self, index_dir: Path, dimension: int = 512):
        self._index_dir = Path(index_dir).resolve()
        self._index_dir.mkdir(parents=True, exist_ok=True)
        self._dimension = dimension
        self._index: faiss.IndexFlatIP | None = None
        self._image_paths: list[str] = []

    @property
    def size(self) -> int:
        return len(self._image_paths)

    def build(self, image_paths: list[Path], embeddings: np.ndarray | None) -> None:
        if embeddings is None:
            raise ValueError("embeddings is required to build index")
        if len(image_paths) != len(embeddings):
            raise ValueError(
                f"Mismatch: {len(image_paths)} paths vs {len(embeddings)} embeddings"
            )
        index = faiss.IndexFlatIP(self._dimension)
        index.add(embeddings.astype(np.float32))
        self._index = index
        self._image_paths = [str(p) for p in image_paths]

    def search(
        self, query_embedding: np.ndarray, k: int = 3
    ) -> tuple[np.ndarray, np.ndarray]:
        if self._index is None or self.size == 0:
            return np.array([]), np.array([])
        if query_embedding.ndim == 1:
            query_embedding = query_embedding.reshape(1, -1)
        k = min(k, self.size)
        scores, indices = self._index.search(query_embedding.astype(np.float32), k)
        return scores[0], indices[0]

    def add(self, image_path: Path, embedding: np.ndarray) -> None:
        if self._index is None:
            self._index = faiss.IndexFlatIP(self._dimension)
        self._index.add(embedding.reshape(1, self._dimension).astype(np.float32))
        self._image_paths.append(str(image_path))

    def get_path(self, idx: int) -> str:
        return self._image_paths[idx]

    def reconstruct(self, idx: int) -> np.ndarray:
        """返回指定索引的原始向量（IndexFlatIP 支持）。"""
        if self._index is None:
            raise RuntimeError("Index not loaded")
        return self._index.reconstruct(int(idx))

    def save(self) -> None:
        if self._index is None:
            return
        # 使用 Python 读写文件，避免 FAISS 原生文件接口上的中文路径问题。
        (self._index_dir / "index.faiss").write_bytes(faiss.serialize_index(self._index).tobytes())
        paths = []
        for raw_path in self._image_paths:
            path = Path(raw_path).resolve()
            paths.append(path.relative_to(self._index_dir).as_posix()
                         if path.is_relative_to(self._index_dir) else str(path))
        with open(self._index_dir / "paths.json", "w", encoding="utf-8") as f:
            json.dump(paths, f, ensure_ascii=False)

    def load(self, *, builtin_dir: Path | None = None) -> None:
        index_file = self._index_dir / "index.faiss"
        paths_file = self._index_dir / "paths.json"
        index = faiss.deserialize_index(np.frombuffer(index_file.read_bytes(), dtype=np.uint8))
        raw_paths = json.loads(paths_file.read_text(encoding="utf-8"))
        if index.d != self._dimension or index.ntotal != len(raw_paths):
            raise ValueError("FAISS 索引的维度或向量数量与路径表不一致")

        paths = []
        missing = 0
        for raw_path in raw_paths:
            path = self._index_dir / raw_path
            if builtin_dir is not None:
                # 兼容旧版向量索引保存的 Windows 绝对路径。
                parts = PureWindowsPath(raw_path).parts
                if builtin_dir.name in parts:
                    path = builtin_dir.joinpath(*parts[parts.index(builtin_dir.name) + 1:])
                if not path.is_file():
                    missing += 1
            paths.append(str(path))
        if missing:
            raise FileNotFoundError(f"内置表情库缺少 {missing} 张图片，请按 README 重新准备 ChineseBQB 资源")
        self._index = index
        self._image_paths = paths
