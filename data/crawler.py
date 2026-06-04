"""可选表情包爬虫 — 从公开表情包网站批量抓取
用法: python -m data.crawler --count 500 --output ./data/builtin_stickers
"""
import argparse
from pathlib import Path
from io import BytesIO
from concurrent.futures import ThreadPoolExecutor, as_completed
import requests
from PIL import Image
import imagehash


class StickerCrawler:
    MIN_WIDTH = 100
    MIN_HEIGHT = 100
    MAX_FILE_SIZE = 5 * 1024 * 1024  # 5MB

    def __init__(self, output_dir: Path, max_workers: int = 4):
        self._output_dir = Path(output_dir)
        self._output_dir.mkdir(parents=True, exist_ok=True)
        self._max_workers = max_workers
        self._seen_hashes: set[str] = set()
        self._downloaded = 0
        self._skipped = 0

    def crawl_urls(self, image_urls: list[str]) -> int:
        """批量下载图片 URL 列表，去重+质量过滤"""
        with ThreadPoolExecutor(max_workers=self._max_workers) as executor:
            futures = {executor.submit(self._download_one, url): url for url in image_urls}
            for future in as_completed(futures):
                try:
                    future.result()
                except Exception:
                    self._skipped += 1
        return self._downloaded

    def _download_one(self, url: str) -> bool:
        try:
            resp = requests.get(url, timeout=10, headers={
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"
            })
            resp.raise_for_status()
            if len(resp.content) > self.MAX_FILE_SIZE:
                self._skipped += 1
                return False

            img = Image.open(BytesIO(resp.content))
            if img.width < self.MIN_WIDTH or img.height < self.MIN_HEIGHT:
                self._skipped += 1
                return False

            phash = str(imagehash.phash(img))
            if phash in self._seen_hashes:
                self._skipped += 1
                return False

            self._seen_hashes.add(phash)
            img = img.convert("RGB")
            img.save(self._output_dir / f"{phash}.png", format="PNG")
            self._downloaded += 1
            return True
        except Exception:
            self._skipped += 1
            return False

    @property
    def stats(self) -> dict:
        return {"downloaded": self._downloaded, "skipped": self._skipped}


def main():
    parser = argparse.ArgumentParser(description="表情包爬虫工具")
    parser.add_argument("--count", type=int, default=100)
    parser.add_argument("--output", type=str, default="./data/builtin_stickers")
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()

    output_dir = Path(args.output)
    crawler = StickerCrawler(output_dir, max_workers=args.workers)
    print(f"目标: {args.count} 张 → {output_dir}")
    print("请在代码中配置实际的表情包源 URL 列表后调用 crawler.crawl_urls(urls)")
    print(f"状态: {crawler.stats}")


if __name__ == "__main__":
    main()
