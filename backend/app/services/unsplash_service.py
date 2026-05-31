"""Unsplash图片服务."""

from __future__ import annotations

from typing import List, Optional

import requests

from ..config import get_settings
from .cache_utils import TTLCache

class UnsplashService:
    """Unsplash图片服务类."""

    def __init__(self):
        """初始化服务."""
        settings = get_settings()
        self.access_key = settings.unsplash_access_key
        self.base_url = "https://api.unsplash.com"
        self.session = requests.Session()
        self.search_cache = TTLCache(ttl_seconds=1800, max_items=2048)

    def search_photos(self, query: str, per_page: int = 5) -> List[dict]:
        """搜索图片."""
        if not self.access_key:
            return []

        cache_key = f"{query}|{per_page}"
        cached = self.search_cache.get(cache_key)
        if cached is not None:
            return cached

        try:
            url = f"{self.base_url}/search/photos"
            params = {
                "query": query,
                "per_page": per_page,
                "client_id": self.access_key
            }

            response = self.session.get(url, params=params, timeout=8)
            response.raise_for_status()

            data = response.json()
            results = data.get("results", [])

            # 提取图片URL
            photos = []
            for photo in results:
                photos.append({
                    "id": photo.get("id"),
                    "url": photo.get("urls", {}).get("regular"),
                    "thumb": photo.get("urls", {}).get("thumb"),
                    "description": photo.get("description") or photo.get("alt_description"),
                    "photographer": photo.get("user", {}).get("name")
                })

            self.search_cache.set(cache_key, photos)
            return photos

        except Exception as e:
            print(f"❌ Unsplash搜索失败: {str(e)}")
            return []

    def get_photo_url(self, query: str) -> Optional[str]:
        """获取单张图片URL."""
        photos = self.search_photos(query, per_page=1)
        if photos:
            return photos[0].get("url")
        return None


# 全局服务实例
_unsplash_service = None


def get_unsplash_service() -> UnsplashService:
    """获取Unsplash服务实例(单例模式)"""
    global _unsplash_service
    
    if _unsplash_service is None:
        _unsplash_service = UnsplashService()
    
    return _unsplash_service

