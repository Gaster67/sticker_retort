"""FAISS 索引管理 — 构建、加载、保存、搜索"""
import json
from pathlib import Path
import numpy as np
import faiss


class StickerIndex:
    """管理表情包库的 FAISS 向量索引。"""

    def __init__(self, index_dir: Path, dimension: int = 512):
        self._index_dir = Path(index_dir)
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
        self._image_paths = [str(p) for p in image_paths]
        self._index = faiss.IndexFlatIP(self._dimension)
        self._index.add(embeddings.astype(np.float32))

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
        self._image_paths.append(str(image_path))
        if embedding.ndim == 1:
            embedding = embedding.reshape(1, -1)
        self._index.add(embedding.astype(np.float32))

    def get_path(self, idx: int) -> str:
        return self._image_paths[idx]

    def save(self) -> None:
        if self._index is None:
            return
        faiss.write_index(self._index, str(self._index_dir / "index.faiss"))
        with open(self._index_dir / "paths.json", "w", encoding="utf-8") as f:
            json.dump(self._image_paths, f, ensure_ascii=False)

    def load(self) -> None:
        index_file = self._index_dir / "index.faiss"
        paths_file = self._index_dir / "paths.json"
        if not index_file.exists() or not paths_file.exists():
            raise FileNotFoundError("Index file or paths file not found")
        self._index = faiss.read_index(str(index_file))
        with open(paths_file, "r", encoding="utf-8") as f:
            self._image_paths = json.load(f)
