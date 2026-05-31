"""高德地图服务封装."""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

import requests

from ..config import get_settings
from ..models.schemas import Location, POIInfo, WeatherInfo
from .cache_utils import TTLCache


class AmapService:
    """高德地图服务封装类."""

    def __init__(self):
        self._settings = get_settings()
        self._session = requests.Session()
        self._rest_base_url = "https://restapi.amap.com"

        # 各接口缓存，降低重复调用带来的整体时延
        self.poi_cache = TTLCache(ttl_seconds=600, max_items=1024)
        self.weather_cache = TTLCache(ttl_seconds=900, max_items=256)
        self.route_cache = TTLCache(ttl_seconds=300, max_items=512)
        self.geocode_cache = TTLCache(ttl_seconds=3600, max_items=1024)
        self.poi_detail_cache = TTLCache(ttl_seconds=1800, max_items=1024)
        self.city_code_cache = TTLCache(ttl_seconds=86400, max_items=512)
        self.city_validation_cache = TTLCache(ttl_seconds=86400, max_items=512)

    def _parse_location(self, raw_location: Any) -> Optional[Location]:
        """兼容多种经纬度格式."""
        if isinstance(raw_location, str):
            parts = raw_location.split(",")
            if len(parts) == 2:
                try:
                    return Location(longitude=float(parts[0]), latitude=float(parts[1]))
                except ValueError:
                    return None

        if isinstance(raw_location, dict):
            lon = raw_location.get("longitude")
            if lon is None:
                lon = raw_location.get("lng")
            if lon is None:
                lon = raw_location.get("lon")

            lat = raw_location.get("latitude")
            if lat is None:
                lat = raw_location.get("lat")

            try:
                if lon is not None and lat is not None:
                    return Location(longitude=float(lon), latitude=float(lat))
            except ValueError:
                return None

        return None

    def _extract_poi_candidates(self, payload: Any) -> List[Dict[str, Any]]:
        """从多种返回结构中提取POI列表."""
        if isinstance(payload, list):
            return [item for item in payload if isinstance(item, dict)]

        if not isinstance(payload, dict):
            return []

        if isinstance(payload.get("pois"), list):
            return [item for item in payload["pois"] if isinstance(item, dict)]

        data = payload.get("data")
        if isinstance(data, dict) and isinstance(data.get("pois"), list):
            return [item for item in data["pois"] if isinstance(item, dict)]

        if isinstance(data, list):
            return [item for item in data if isinstance(item, dict)]

        if isinstance(payload.get("results"), list):
            return [item for item in payload["results"] if isinstance(item, dict)]

        if isinstance(payload.get("items"), list):
            return [item for item in payload["items"] if isinstance(item, dict)]

        return []

    def _normalize_text(self, value: Any) -> str:
        """Normalize AMap scalar/list fields into a string for strict models."""
        if value is None:
            return ""
        if isinstance(value, str):
            return value.strip()
        if isinstance(value, (list, tuple, set)):
            parts = [self._normalize_text(item) for item in value]
            return "; ".join(item for item in parts if item)
        if isinstance(value, dict):
            return ""
        return str(value).strip()

    def _normalize_city_input(self, city: str) -> str:
        """统一城市输入，避免空格等无意义字符影响校验."""
        return re.sub(r"\s+", "", city or "").strip(" ,，。;；")

    def _strip_city_suffix(self, value: str) -> str:
        """去掉常见行政区后缀，用于“成都”和“成都市”这类匹配."""
        text = self._normalize_city_input(value)
        suffixes = (
            "特别行政区",
            "自治区",
            "自治州",
            "地区",
            "盟",
            "省",
            "市",
            "州",
            "县",
            "区",
        )
        changed = True
        while changed:
            changed = False
            for suffix in suffixes:
                if text.endswith(suffix) and len(text) > len(suffix):
                    text = text[: -len(suffix)]
                    changed = True
                    break
        return text

    def _city_matches(self, query: str, candidate_name: str) -> bool:
        query_norm = self._normalize_city_input(query)
        candidate_norm = self._normalize_city_input(candidate_name)
        if not query_norm or not candidate_norm:
            return False
        return query_norm == candidate_norm or self._strip_city_suffix(query_norm) == self._strip_city_suffix(candidate_norm)

    def validate_city(self, city: str) -> Dict[str, Any]:
        """使用高德行政区划接口校验城市是否真实可用."""
        query = self._normalize_city_input(city)
        if not query:
            return {
                "valid": False,
                "input_city": city or "",
                "canonical_city": None,
                "adcode": None,
                "level": None,
                "message": "请输入目的地城市",
                "suggestions": [],
            }

        cached = self.city_validation_cache.get(query)
        if cached is not None:
            return cached

        invalid_result = {
            "valid": False,
            "input_city": query,
            "canonical_city": None,
            "adcode": None,
            "level": None,
            "message": "未识别到这个城市，请检查是否有错别字",
            "suggestions": [],
        }

        try:
            response = self._session.get(
                f"{self._rest_base_url}/v3/config/district",
                params={
                    "key": self._settings.amap_api_key,
                    "keywords": query,
                    "subdistrict": 0,
                    "extensions": "base",
                    "output": "json",
                },
                timeout=8,
            )
            response.raise_for_status()
            payload = response.json()

            if str(payload.get("status")) != "1":
                result = {
                    **invalid_result,
                    "message": payload.get("info") or invalid_result["message"],
                }
                self.city_validation_cache.set(query, result)
                return result

            districts = payload.get("districts", [])
            if not isinstance(districts, list) or not districts:
                self.city_validation_cache.set(query, invalid_result)
                return invalid_result

            suggestions = [
                self._normalize_text(item.get("name"))
                for item in districts
                if isinstance(item, dict) and self._normalize_text(item.get("name"))
            ][:5]

            matched = None
            for item in districts:
                if not isinstance(item, dict):
                    continue
                name = self._normalize_text(item.get("name"))
                if self._city_matches(query, name):
                    matched = item
                    break

            if matched is None:
                result = {
                    **invalid_result,
                    "message": "城市名称可能不准确，请从建议城市中选择一个",
                    "suggestions": suggestions,
                }
                self.city_validation_cache.set(query, result)
                return result

            canonical_city = self._normalize_text(matched.get("name"))
            adcode = self._normalize_text(matched.get("adcode"))
            level = self._normalize_text(matched.get("level"))

            result = {
                "valid": bool(canonical_city and adcode),
                "input_city": query,
                "canonical_city": canonical_city or None,
                "adcode": adcode or None,
                "level": level or None,
                "message": f"已识别为{canonical_city}",
                "suggestions": suggestions,
            }
            if adcode:
                self.city_code_cache.set(query, adcode)
                self.city_code_cache.set(canonical_city, adcode)
            self.city_validation_cache.set(query, result)
            return result
        except Exception as e:
            print(f"[WARN] 城市校验失败: city={query}, error={str(e)}")
            result = {
                **invalid_result,
                "message": "城市校验服务暂时不可用，请稍后重试",
            }
            self.city_validation_cache.set(query, result)
            return result

    def _is_hotel_query(self, keywords: str) -> bool:
        """判断是否是住宿类查询，避免酒店搜索被景点兜底污染."""
        return any(token in str(keywords or "") for token in ("酒店", "住宿", "宾馆", "民宿", "客栈", "旅馆", "经济型", "舒适型", "豪华型"))

    def _build_poi_query_plan(self, keywords: str, city: str) -> List[Tuple[str, Optional[str]]]:
        """把抽象偏好词扩展成高德REST更容易命中的查询计划."""
        cleaned = str(keywords or "").strip() or "景点"
        scenic_types = "110000|110100|110200"
        culture_types = "110000|140000"
        hotel_types = "100000"

        if self._is_hotel_query(cleaned):
            variants = [cleaned, "酒店", "宾馆", "住宿服务"]
            poi_types: Optional[str] = hotel_types
        elif any(token in cleaned for token in ("自然", "风光", "山水", "公园", "森林", "湿地", "海滩")):
            variants = [cleaned, "风景名胜", "公园", "森林公园", "湿地公园", "旅游景点", "景区"]
            poi_types = scenic_types
        elif any(token in cleaned for token in ("艺术", "美术", "展览", "文化")):
            variants = [cleaned, "美术馆", "艺术馆", "博物馆", "展览馆", "文化艺术中心", "景点"]
            poi_types = culture_types
        elif any(token in cleaned for token in ("历史", "古迹", "人文", "博物", "纪念")):
            variants = [cleaned, "博物馆", "纪念馆", "历史文化", "风景名胜", "景点"]
            poi_types = culture_types
        elif cleaned in ("景点", "热门景点", "旅游景点"):
            variants = ["旅游景点", "风景名胜", "景区", "公园", "博物馆"]
            poi_types = scenic_types
        else:
            variants = [cleaned, "旅游景点", "风景名胜", "景区"]
            poi_types = scenic_types

        plan: List[Tuple[str, Optional[str]]] = []
        seen = set()
        for item in variants:
            item = str(item or "").strip()
            if not item:
                continue
            key = (item, poi_types)
            if key in seen:
                continue
            seen.add(key)
            plan.append(key)
            if len(plan) >= 5:
                break
        return plan

    def _dedupe_pois(self, pois: List[POIInfo]) -> List[POIInfo]:
        """按POI ID/名称/地址去重，保留原顺序."""
        deduped: List[POIInfo] = []
        seen = set()
        for poi in pois:
            key = poi.id or f"{poi.name}|{poi.address}"
            if key in seen:
                continue
            seen.add(key)
            deduped.append(poi)
        return deduped

    def _fallback_city_pois(self, keywords: str, city: str) -> List[POIInfo]:
        """REST完全为空时的城市景点兜底，避免规划阶段 attractions=0."""
        if self._is_hotel_query(keywords):
            return []

        catalogs: Dict[str, List[Dict[str, Any]]] = {
            "上海": [
                {"name": "世纪公园", "type": "公园广场;公园", "address": "上海市浦东新区锦绣路1001号", "location": (121.550791, 31.218277), "tags": ("自然", "风光", "公园", "景点")},
                {"name": "上海共青森林公园", "type": "风景名胜;公园", "address": "上海市杨浦区军工路2000号", "location": (121.552630, 31.322290), "tags": ("自然", "森林", "公园", "景点")},
                {"name": "上海植物园", "type": "风景名胜;植物园", "address": "上海市徐汇区龙吴路1111号", "location": (121.444680, 31.161133), "tags": ("自然", "植物", "公园", "景点")},
                {"name": "佘山国家森林公园", "type": "风景名胜;森林公园", "address": "上海市松江区外青松公路", "location": (121.190247, 31.097439), "tags": ("自然", "风光", "森林", "景点")},
                {"name": "外滩", "type": "风景名胜;城市观光", "address": "上海市黄浦区中山东一路", "location": (121.490317, 31.237244), "tags": ("热门", "景点", "历史", "城市")},
                {"name": "豫园", "type": "风景名胜;园林", "address": "上海市黄浦区福佑路168号", "location": (121.492014, 31.227542), "tags": ("热门", "景点", "历史", "园林")},
                {"name": "上海博物馆", "type": "科教文化服务;博物馆", "address": "上海市黄浦区人民大道201号", "location": (121.475415, 31.228833), "tags": ("文化", "历史", "博物馆", "景点")},
                {"name": "中华艺术宫", "type": "科教文化服务;美术馆", "address": "上海市浦东新区上南路205号", "location": (121.493430, 31.185550), "tags": ("艺术", "文化", "美术馆", "景点")},
            ]
        }
        catalogs.setdefault(
            "成都",
            [
                {"name": "青城山", "type": "风景名胜;山岳", "address": "成都市都江堰市青城山镇", "location": (103.570901, 30.905389), "tags": ("自然", "风光", "山水", "景点")},
                {"name": "都江堰景区", "type": "风景名胜;水利遗址", "address": "成都市都江堰市公园路", "location": (103.610979, 31.001640), "tags": ("自然", "历史", "景点", "山水")},
                {"name": "浣花溪公园", "type": "公园广场;公园", "address": "成都市青羊区青华路9号", "location": (104.028333, 30.660556), "tags": ("自然", "公园", "风光", "景点")},
                {"name": "成都植物园", "type": "风景名胜;植物园", "address": "成都市金牛区蓉都大道天回路1116号", "location": (104.119911, 30.784392), "tags": ("自然", "植物", "公园", "景点")},
                {"name": "成都大熊猫繁育研究基地", "type": "风景名胜;动物园", "address": "成都市成华区熊猫大道1375号", "location": (104.145548, 30.739111), "tags": ("自然", "热门", "景点")},
                {"name": "武侯祠", "type": "风景名胜;历史遗址", "address": "成都市武侯区武侯祠大街231号", "location": (104.047050, 30.642580), "tags": ("历史", "文化", "景点")},
                {"name": "杜甫草堂", "type": "风景名胜;名人故居", "address": "成都市青羊区青华路37号", "location": (104.028900, 30.659800), "tags": ("历史", "文化", "公园", "景点")},
                {"name": "金沙遗址博物馆", "type": "科教文化服务;博物馆", "address": "成都市青羊区金沙遗址路2号", "location": (104.011260, 30.682350), "tags": ("历史", "文化", "博物馆", "景点")},
            ],
        )

        items = catalogs.get(city, [])
        if not items:
            return []

        query = str(keywords or "")
        if any(token in query for token in ("自然", "风光", "森林", "湿地", "公园")):
            filtered = [item for item in items if any(tag in item["tags"] for tag in ("自然", "风光", "森林", "公园"))]
        elif any(token in query for token in ("艺术", "文化", "历史", "博物")):
            filtered = [item for item in items if any(tag in item["tags"] for tag in ("艺术", "文化", "历史", "博物馆"))]
        else:
            filtered = items

        pois: List[POIInfo] = []
        for idx, item in enumerate(filtered):
            lon, lat = item["location"]
            pois.append(
                POIInfo(
                    id=f"fallback-{city}-{idx}",
                    name=item["name"],
                    type=item["type"],
                    address=item["address"],
                    location=Location(longitude=lon, latitude=lat),
                )
            )
        return pois

    def _search_poi_via_rest(
        self,
        keywords: str,
        city: str,
        citylimit: bool,
        poi_types: Optional[str] = None,
    ) -> List[POIInfo]:
        """使用REST接口搜索POI."""
        try:
            city_code = self._resolve_city_code(city) or city
            params = {
                "key": self._settings.amap_api_key,
                "keywords": keywords,
                "city": city_code,
                "citylimit": "true" if citylimit else "false",
                "offset": 20,
                "page": 1,
                "extensions": "base",
                "output": "json",
            }
            if poi_types:
                params["types"] = poi_types

            response = self._session.get(
                f"{self._rest_base_url}/v3/place/text",
                params=params,
                timeout=5,
            )
            response.raise_for_status()
            payload = response.json()
            if str(payload.get("status", "1")) == "0":
                print(
                    "[WARN] REST POI接口返回失败: "
                    f"city={city}, keywords={keywords}, info={payload.get('info')}, infocode={payload.get('infocode')}"
                )
                return []

            candidates = self._extract_poi_candidates(payload)
            pois: List[POIInfo] = []
            for idx, item in enumerate(candidates):
                location = self._parse_location(item.get("location"))
                if location is None:
                    continue
                name = self._normalize_text(item.get("name"))
                if not name:
                    continue

                address = (
                    self._normalize_text(item.get("address"))
                    or f"{self._normalize_text(item.get('pname'))}{self._normalize_text(item.get('cityname'))}{self._normalize_text(item.get('adname'))}"
                )

                pois.append(
                    POIInfo(
                        id=self._normalize_text(item.get("id")) or f"{city}-{keywords}-{idx}",
                        name=name,
                        type=self._normalize_text(item.get("type")) or "景点",
                        address=address,
                        location=location,
                        tel=self._normalize_text(item.get("tel")) or None,
                    )
                )
            return pois
        except Exception as e:
            print(f"[WARN] REST POI请求异常: city={city}, keywords={keywords}, error={str(e)}")
            return []

    def search_poi(
        self,
        keywords: str,
        city: str,
        citylimit: bool = True,
        allow_mcp_fallback: Optional[bool] = None,
    ) -> List[POIInfo]:
        """搜索POI."""
        cache_key = f"{city}|{keywords}|{citylimit}|rest"
        cached = self.poi_cache.get(cache_key)
        if cached is not None:
            return cached

        pois: List[POIInfo] = []
        for query_keywords, poi_types in self._build_poi_query_plan(keywords, city):
            pois.extend(self._search_poi_via_rest(query_keywords, city, citylimit, poi_types=poi_types))
            pois = self._dedupe_pois(pois)
            if len(pois) >= 12:
                break

        if not pois:
            pois = self._fallback_city_pois(keywords, city)
            if pois:
                print(f"[INFO] REST POI结果为空，使用内置城市景点兜底: city={city}, keywords={keywords}, count={len(pois)}")

        if not pois:
            print(f"[WARN] REST POI结果为空: city={city}, keywords={keywords}")

        self.poi_cache.set(cache_key, pois)
        return pois

    def _extract_weather_candidates(self, payload: Any) -> List[Dict[str, Any]]:
        """从多种返回结构中提取天气数据."""
        if isinstance(payload, list):
            return [item for item in payload if isinstance(item, dict)]

        if not isinstance(payload, dict):
            return []

        if isinstance(payload.get("forecasts"), list) and payload["forecasts"]:
            first_forecast = payload["forecasts"][0]
            if isinstance(first_forecast, dict) and isinstance(first_forecast.get("casts"), list):
                return [item for item in first_forecast["casts"] if isinstance(item, dict)]

        if isinstance(payload.get("casts"), list):
            return [item for item in payload["casts"] if isinstance(item, dict)]

        if isinstance(payload.get("lives"), list):
            return [item for item in payload["lives"] if isinstance(item, dict)]

        data = payload.get("data")
        if isinstance(data, dict):
            if isinstance(data.get("casts"), list):
                return [item for item in data["casts"] if isinstance(item, dict)]
            if isinstance(data.get("lives"), list):
                return [item for item in data["lives"] if isinstance(item, dict)]

        return []

    def _resolve_city_code(self, city: str) -> Optional[str]:
        """将城市名解析为高德adcode，天气接口优先使用adcode更稳定."""
        cached = self.city_code_cache.get(city)
        if cached is not None:
            return cached

        try:
            response = self._session.get(
                f"{self._rest_base_url}/v3/config/district",
                params={
                    "key": self._settings.amap_api_key,
                    "keywords": city,
                    "subdistrict": 0,
                    "extensions": "base",
                    "output": "json",
                },
                timeout=8,
            )
            response.raise_for_status()
            payload = response.json()
            districts = payload.get("districts", [])
            if isinstance(districts, list) and districts:
                adcode = str(districts[0].get("adcode") or "").strip()
                if adcode:
                    self.city_code_cache.set(city, adcode)
                    return adcode
        except Exception as e:
            print(f"[WARN] 城市编码解析失败: city={city}, error={str(e)}")

        return None

    def _get_weather_via_rest(self, city: str) -> List[WeatherInfo]:
        """使用REST接口查询天气."""
        try:
            city_code = self._resolve_city_code(city) or city
            response = self._session.get(
                f"{self._rest_base_url}/v3/weather/weatherInfo",
                params={
                    "key": self._settings.amap_api_key,
                    "city": city_code,
                    "extensions": "all",
                    "output": "json",
                },
                timeout=8,
            )
            response.raise_for_status()
            payload = response.json()
            candidates = self._extract_weather_candidates(payload)
            weather_list: List[WeatherInfo] = []

            for item in candidates:
                report_time = str(item.get("reporttime") or "")
                date = str(item.get("date") or (report_time.split(" ")[0] if report_time else ""))
                day_weather = (
                    item.get("dayweather")
                    or item.get("day_weather")
                    or item.get("weather")
                    or item.get("text")
                    or ""
                )
                night_weather = item.get("nightweather") or item.get("night_weather") or day_weather
                day_temp = item.get("daytemp") or item.get("day_temp") or item.get("temperature") or 0
                night_temp = item.get("nighttemp") or item.get("night_temp") or day_temp
                wind_direction = item.get("daywind") or item.get("winddirection") or item.get("wind_direction") or ""
                wind_power = item.get("daypower") or item.get("windpower") or item.get("wind_power") or ""
                weather_list.append(
                    WeatherInfo(
                        date=date,
                        day_weather=str(day_weather),
                        night_weather=str(night_weather),
                        day_temp=day_temp,
                        night_temp=night_temp,
                        wind_direction=str(wind_direction),
                        wind_power=str(wind_power),
                    )
                )
            return weather_list
        except Exception:
            return []

    def get_weather(self, city: str) -> List[WeatherInfo]:
        """查询天气."""
        cached = self.weather_cache.get(city)
        if cached is not None:
            return cached

        weather_list = self._get_weather_via_rest(city)
        if not weather_list:
            print(f"[WARN] REST天气结果为空: city={city}")

        self.weather_cache.set(city, weather_list)
        return weather_list

    def plan_route(
        self,
        origin_address: str,
        destination_address: str,
        origin_city: Optional[str] = None,
        destination_city: Optional[str] = None,
        route_type: str = "walking",
    ) -> Optional[Dict[str, Any]]:
        """规划路线."""
        cache_key = (
            f"{route_type}|{origin_address}|{destination_address}|"
            f"{origin_city or ''}|{destination_city or ''}"
        )
        cached = self.route_cache.get(cache_key)
        if cached is not None:
            return cached

        try:
            origin = self.geocode(origin_address, origin_city)
            destination = self.geocode(destination_address, destination_city)
            if origin is None or destination is None:
                print(f"[WARN] 路线规划失败，起点或终点无法地理编码: {origin_address} -> {destination_address}")
                return None

            endpoint_map = {
                "walking": "/v3/direction/walking",
                "driving": "/v3/direction/driving",
                "transit": "/v3/direction/transit/integrated",
            }
            normalized_route_type = route_type if route_type in endpoint_map else "walking"
            params: Dict[str, Any] = {
                "key": self._settings.amap_api_key,
                "origin": f"{origin.longitude},{origin.latitude}",
                "destination": f"{destination.longitude},{destination.latitude}",
                "output": "json",
            }
            if normalized_route_type == "transit":
                city_name = origin_city or destination_city or ""
                params["city"] = self._resolve_city_code(city_name) or city_name
                params["cityd"] = self._resolve_city_code(destination_city or city_name) or (destination_city or city_name)

            response = self._session.get(
                f"{self._rest_base_url}{endpoint_map[normalized_route_type]}",
                params=params,
                timeout=8,
            )
            response.raise_for_status()
            payload = response.json()
            if str(payload.get("status", "1")) == "0":
                print(
                    "[WARN] REST路线规划接口返回失败: "
                    f"info={payload.get('info')}, infocode={payload.get('infocode')}"
                )
                return None

            distance: float = 0.0
            duration: int = 0
            description = "路线规划完成"

            if isinstance(payload, dict):
                route = payload.get("route")
                if isinstance(route, dict):
                    paths = route.get("paths") or route.get("transits")
                    if isinstance(paths, list) and paths:
                        first_path = paths[0] if isinstance(paths[0], dict) else {}
                        distance = float(first_path.get("distance") or 0)
                        duration = int(float(first_path.get("duration") or 0))
                    else:
                        distance = float(route.get("distance") or 0)
                        duration = int(float(route.get("duration") or 0))

                if distance == 0 and "distance" in payload:
                    distance = float(payload.get("distance") or 0)
                if duration == 0 and "duration" in payload:
                    duration = int(float(payload.get("duration") or 0))

            result = {
                "distance": distance,
                "duration": duration,
                "route_type": normalized_route_type,
                "description": description,
            }
            self.route_cache.set(cache_key, result)
            return result

        except Exception as e:
            print(f"❌ 路线规划失败: {str(e)}")
            return None

    def geocode(self, address: str, city: Optional[str] = None) -> Optional[Location]:
        """地理编码(地址转坐标)."""
        cache_key = f"{city or ''}|{address}"
        cached = self.geocode_cache.get(cache_key)
        if cached is not None:
            return cached

        try:
            params: Dict[str, Any] = {
                "key": self._settings.amap_api_key,
                "address": address,
                "output": "json",
            }
            if city:
                params["city"] = self._resolve_city_code(city) or city

            response = self._session.get(
                f"{self._rest_base_url}/v3/geocode/geo",
                params=params,
                timeout=8,
            )
            response.raise_for_status()
            payload = response.json()
            if str(payload.get("status", "1")) == "0":
                print(
                    "[WARN] REST地理编码接口返回失败: "
                    f"address={address}, info={payload.get('info')}, infocode={payload.get('infocode')}"
                )
                return None

            location: Optional[Location] = None
            if isinstance(payload, dict):
                geocodes = payload.get("geocodes")
                if isinstance(geocodes, list) and geocodes:
                    first = geocodes[0]
                    if isinstance(first, dict):
                        location = self._parse_location(first.get("location"))
                elif "location" in payload:
                    location = self._parse_location(payload.get("location"))

            if location is not None:
                self.geocode_cache.set(cache_key, location)
            return location

        except Exception as e:
            print(f"❌ 地理编码失败: {str(e)}")
            return None

    def get_poi_detail(self, poi_id: str) -> Dict[str, Any]:
        """获取POI详情."""
        cached = self.poi_detail_cache.get(poi_id)
        if cached is not None:
            return cached

        try:
            response = self._session.get(
                f"{self._rest_base_url}/v3/place/detail",
                params={
                    "key": self._settings.amap_api_key,
                    "id": poi_id,
                    "extensions": "all",
                    "output": "json",
                },
                timeout=8,
            )
            response.raise_for_status()
            payload = response.json()
            if str(payload.get("status", "1")) == "0":
                print(
                    "[WARN] REST POI详情接口返回失败: "
                    f"poi_id={poi_id}, info={payload.get('info')}, infocode={payload.get('infocode')}"
                )
                return {}

            pois = payload.get("pois") if isinstance(payload, dict) else None
            if isinstance(pois, list) and pois:
                detail = pois[0] if isinstance(pois[0], dict) else {}
            else:
                detail = payload if isinstance(payload, dict) else {}

            self.poi_detail_cache.set(poi_id, detail)
            return detail

        except Exception as e:
            print(f"❌ 获取POI详情失败: {str(e)}")
            return {}


# 创建全局服务实例
_amap_service: Optional[AmapService] = None


def get_amap_service() -> AmapService:
    """获取高德地图服务实例(单例模式)."""
    global _amap_service

    if _amap_service is None:
        _amap_service = AmapService()

    return _amap_service
