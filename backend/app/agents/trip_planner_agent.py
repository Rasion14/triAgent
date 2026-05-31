"""旅行规划核心编排."""

from __future__ import annotations

import json
import math
from concurrent.futures import ThreadPoolExecutor, TimeoutError
from datetime import datetime, timedelta
from threading import Event
from typing import Any, Dict, List, Optional

from hello_agents import SimpleAgent

from ..models.schemas import (
    Attraction,
    DayPlan,
    Hotel,
    Location,
    Meal,
    POIInfo,
    TripPlan,
    TripRequest,
    WeatherInfo,
)
from ..services.amap_service import get_amap_service
from ..services.cache_utils import TTLCache
from ..services.llm_service import get_llm

PLANNER_AGENT_PROMPT = """你是行程规划专家。你的任务是根据输入的结构化数据,生成详细且真实可执行的旅行计划。

你必须只返回一个合法JSON对象,不要输出Markdown、代码块、解释文字或注释。

字段必须严格符合后端TripPlan结构:
1. 顶层字段必须包含 city/start_date/end_date/days/weather_info/overall_suggestions/budget
2. days数组长度必须等于 travel_days
3. 每个day必须包含 date/day_index/description/transportation/accommodation/hotel/attractions/meals
4. 每个attraction必须包含 name/address/location/visit_duration/description/category/ticket_price
5. location必须是 {"longitude": 数字, "latitude": 数字}, 不能是字符串
6. meals必须是数组,且至少包含 breakfast/lunch/dinner 三项,不能输出成对象
7. weather_info必须使用 day_weather/night_weather/day_temp/night_temp/wind_direction/wind_power, 不要使用condition字段
8. budget必须只使用 total_attractions/total_hotels/total_meals/total_transportation/total
9. 所有金额和温度必须是数字,不要带单位
"""


class PlanningCancelledError(Exception):
    """Raised when the client cancels an in-flight planning request."""


class MultiAgentTripPlanner:
    """旅行规划编排器.

    优化点:
    1. 景点/天气/酒店并发获取
    2. 仅保留一次LLM生成,减少中间多轮推理
    3. 增加请求级缓存
    """

    def __init__(self):
        print("🔄 初始化旅行规划系统...")

        self.llm = get_llm()
        self.map_service = get_amap_service()
        self.planner_agent = SimpleAgent(
            name="行程规划专家",
            llm=self.llm,
            system_prompt=PLANNER_AGENT_PROMPT,
        )
        self._executor = ThreadPoolExecutor(max_workers=4, thread_name_prefix="trip-planner")
        self._plan_cache = TTLCache(ttl_seconds=300, max_items=128)

        print("✅ 旅行规划系统初始化完成")

    def _check_cancelled(self, cancel_event: Optional[Event]) -> None:
        if cancel_event is not None and cancel_event.is_set():
            raise PlanningCancelledError("旅行计划生成已取消")

    def _future_result_or_cancel(self, future: Any, cancel_event: Optional[Event]) -> Any:
        while True:
            self._check_cancelled(cancel_event)
            try:
                return future.result(timeout=0.25)
            except TimeoutError:
                continue

    def plan_trip(self, request: TripRequest, cancel_event: Optional[Event] = None) -> TripPlan:
        """生成旅行计划."""
        cache_key = self._build_request_cache_key(request)
        cached = self._plan_cache.get(cache_key)
        if cached is not None:
            return cached

        try:
            self._check_cancelled(cancel_event)
            print(f"\n{'=' * 60}")
            print("🚀 开始生成旅行计划...")
            print(f"目的地: {request.city}")
            print(f"日期: {request.start_date} 至 {request.end_date}")
            print(f"天数: {request.travel_days}")
            print(f"{'=' * 60}\n")

            # 并行获取上下文数据
            future_attractions = self._executor.submit(self._search_attractions, request)
            future_weather = self._executor.submit(self.map_service.get_weather, request.city)
            future_hotels = self._executor.submit(self._search_hotels, request)
            futures = [future_attractions, future_weather, future_hotels]

            attractions = self._future_result_or_cancel(future_attractions, cancel_event) or []
            weather_info = self._future_result_or_cancel(future_weather, cancel_event) or []
            hotels = self._future_result_or_cancel(future_hotels, cancel_event) or []
            print(f"📊 数据准备完成: attractions={len(attractions)}, hotels={len(hotels)}, weather_info={len(weather_info)}")

            self._check_cancelled(cancel_event)
            planner_query = self._build_planner_query(request, attractions, weather_info, hotels)
            # print(planner_query)  # 调试输出完整输入
            planner_response = self.planner_agent.run(planner_query)
            # print(f"LLM响应:\n{planner_response}\n")  # 调试输出完整响应

            self._check_cancelled(cancel_event)
            trip_plan = self._parse_response(planner_response, request, attractions, weather_info, hotels)
            self._plan_cache.set(cache_key, trip_plan)

            print("✅ 旅行计划生成完成\n")
            return trip_plan

        except PlanningCancelledError:
            for future in locals().get("futures", []):
                future.cancel()
            print("🛑 旅行计划生成已取消\n")
            raise
        except Exception as e:
            print(f"❌ 生成旅行计划失败: {str(e)}")
            return self._create_fallback_plan(request)

    def _search_attractions(self, request: TripRequest) -> List[POIInfo]:
        """根据偏好搜索景点."""
        search_keywords = [item for item in request.preferences if item]
        if not search_keywords:
            search_keywords.append("热门景点")
        for fallback_keyword in ("热门景点", "景点"):
            if fallback_keyword not in search_keywords:
                search_keywords.append(fallback_keyword)

        pois: List[POIInfo] = []
        for keyword in search_keywords:
            pois.extend(
                self.map_service.search_poi(
                    keywords=keyword,
                    city=request.city,
                    citylimit=True,
                    allow_mcp_fallback=False,
                )
            )
            pois = self._dedupe_pois(pois)
            if len(pois) >= 16:
                break

        return pois[:16]

    def _search_hotels(self, request: TripRequest) -> List[POIInfo]:
        """搜索酒店候选."""
        hotel_keywords = request.accommodation if request.accommodation else "酒店"
        query = f"{hotel_keywords} 酒店"
        hotels = self.map_service.search_poi(keywords=query, city=request.city, citylimit=True)
        if not hotels:
            hotels = self.map_service.search_poi(keywords="酒店", city=request.city, citylimit=True)
        return hotels[:8]

    def _build_request_cache_key(self, request: TripRequest) -> str:
        """构建请求缓存键."""
        payload = {
            "city": request.city,
            "start_date": request.start_date,
            "end_date": request.end_date,
            "travel_days": request.travel_days,
            "transportation": request.transportation,
            "accommodation": request.accommodation,
            "preferences": request.preferences,
            "free_text_input": request.free_text_input,
        }
        return json.dumps(payload, ensure_ascii=False, sort_keys=True)

    def _model_to_dict(self, model: Any) -> Dict[str, Any]:
        """兼容Pydantic v1/v2."""
        if hasattr(model, "model_dump"):
            return model.model_dump()
        if hasattr(model, "dict"):
            return model.dict()
        return dict(model)

    def _dedupe_pois(self, pois: List[POIInfo]) -> List[POIInfo]:
        """按POI ID/名称/地址去重，保留搜索优先级."""
        deduped: List[POIInfo] = []
        seen = set()
        for poi in pois:
            key = poi.id or f"{poi.name}|{poi.address}"
            if key in seen:
                continue
            seen.add(key)
            deduped.append(poi)
        return deduped

    def _build_planner_query(
        self,
        request: TripRequest,
        attractions: List[POIInfo],
        weather_info: List[WeatherInfo],
        hotels: List[POIInfo],
    ) -> str:
        """构建给规划LLM的结构化输入."""
        context = {
            "trip_request": {
                "city": request.city,
                "start_date": request.start_date,
                "end_date": request.end_date,
                "travel_days": request.travel_days,
                "transportation": request.transportation,
                "accommodation": request.accommodation,
                "preferences": request.preferences,
                "free_text_input": request.free_text_input or "",
            },
            "attractions": [self._model_to_dict(item) for item in attractions[:12]],
            "hotels": [self._model_to_dict(item) for item in hotels[:6]],
            "weather_info": [self._model_to_dict(item) for item in weather_info[: max(request.travel_days, 3)]],
        }

        return (
            "请基于以下结构化数据生成完整旅行计划(JSON):\n\n"
            f"{json.dumps(context, ensure_ascii=False, indent=2)}\n\n"
            "输出要求:\n"
            "1. 只输出JSON对象\n"
            "2. days长度必须等于travel_days\n"
            "3. 每天2-3个景点,并包含早中晚三餐\n"
            "4. 优先使用输入中的景点和酒店\n"
            "5. weather_info尽量与输入天气一致\n"
            "6. budget必须包含total_attractions、total_hotels、total_meals、total_transportation、total\n"
            "7. meals必须是数组,不要输出成{breakfast/lunch/dinner}对象\n"
            "8. 不要输出Markdown代码块或JSON之外的说明文字\n"
        )

    def _parse_response(
        self,
        response: str,
        request: TripRequest,
        attractions: List[POIInfo],
        weather_info: List[WeatherInfo],
        hotels: List[POIInfo],
    ) -> TripPlan:
        """解析规划LLM输出."""
        try:
            json_str = self._extract_json_block(response)
            data = json.loads(json_str)
            normalized = self._normalize_plan_data(data, request, attractions, weather_info, hotels)
            trip_plan = TripPlan(**normalized)

            # 必要字段兜底，避免上游漏填导致前端体验断裂
            if not trip_plan.weather_info and weather_info:
                trip_plan.weather_info = weather_info[: request.travel_days]
            if not trip_plan.city:
                trip_plan.city = request.city

            return trip_plan
        except Exception as e:
            print(f"⚠️  解析LLM响应失败: {str(e)}")
            return self._create_fallback_plan(request, attractions=attractions, hotels=hotels, weather=weather_info)

    def _extract_json_block(self, response: str) -> str:
        """从文本中提取JSON片段."""
        if "```json" in response:
            json_start = response.find("```json") + 7
            json_end = response.find("```", json_start)
            return response[json_start:json_end].strip()
        if "```" in response:
            json_start = response.find("```") + 3
            json_end = response.find("```", json_start)
            return response[json_start:json_end].strip()
        if "{" in response and "}" in response:
            json_start = response.find("{")
            json_end = response.rfind("}") + 1
            return response[json_start:json_end].strip()
        raise ValueError("响应中未找到JSON数据")

    def _safe_int(self, value: Any, default: int) -> int:
        """安全转换整数."""
        try:
            if value is None:
                return default
            if isinstance(value, str):
                digits = "".join(ch for ch in value if ch.isdigit() or ch == "-")
                if not digits:
                    return default
                return int(digits)
            return int(value)
        except Exception:
            return default

    def _normalize_location(self, location: Any, fallback: Optional[Location], idx: int, sub_idx: int) -> Dict[str, float]:
        """将位置归一化为 location 对象."""
        if isinstance(location, str) and "," in location:
            parts = location.split(",")
            if len(parts) == 2:
                try:
                    return {"longitude": float(parts[0]), "latitude": float(parts[1])}
                except Exception:
                    pass

        if isinstance(location, dict):
            lon = location.get("longitude", location.get("lng", location.get("lon")))
            lat = location.get("latitude", location.get("lat"))
            try:
                if lon is not None and lat is not None:
                    return {"longitude": float(lon), "latitude": float(lat)}
            except Exception:
                pass

        if fallback is not None:
            return {"longitude": float(fallback.longitude), "latitude": float(fallback.latitude)}

        return {"longitude": 116.4 + idx * 0.01 + sub_idx * 0.005, "latitude": 39.9 + idx * 0.01 + sub_idx * 0.005}

    def _extract_location_pair(self, value: Any) -> Optional[Dict[str, float]]:
        """Extract a plain longitude/latitude pair from models or dictionaries."""
        if value is None:
            return None
        if isinstance(value, Location):
            return {"longitude": float(value.longitude), "latitude": float(value.latitude)}
        if isinstance(value, dict):
            if "location" in value:
                return self._extract_location_pair(value.get("location"))
            lon = value.get("longitude", value.get("lng", value.get("lon")))
            lat = value.get("latitude", value.get("lat"))
            try:
                if lon is not None and lat is not None:
                    return {"longitude": float(lon), "latitude": float(lat)}
            except Exception:
                return None
        if hasattr(value, "location"):
            return self._extract_location_pair(getattr(value, "location"))
        return None

    def _distance_km(self, first: Dict[str, float], second: Dict[str, float]) -> float:
        """Approximate distance in kilometers using the haversine formula."""
        radius = 6371.0
        lat1 = math.radians(first["latitude"])
        lat2 = math.radians(second["latitude"])
        dlat = lat2 - lat1
        dlon = math.radians(second["longitude"] - first["longitude"])
        a = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
        return radius * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))

    def _hotel_distance_text(self, hotel_location: Any, day_attractions: List[Any]) -> str:
        """Create a user-facing distance summary between the hotel and current day attractions."""
        hotel_pair = self._extract_location_pair(hotel_location)
        attraction_pairs = [self._extract_location_pair(item) for item in day_attractions]
        attraction_pairs = [item for item in attraction_pairs if item is not None]

        if not hotel_pair or not attraction_pairs:
            return "距当日主要景点约2-5公里"

        nearest = min(self._distance_km(hotel_pair, item) for item in attraction_pairs)
        if nearest < 1:
            return f"距当日景点约{int(nearest * 1000)}米"
        return f"距当日景点约{nearest:.1f}公里"

    def _estimate_hotel_cost(self, accommodation: str, day_index: int) -> int:
        """Estimate nightly hotel cost from accommodation preference."""
        preference = str(accommodation or "")
        if any(token in preference for token in ("豪华", "高端", "五星")):
            base = 760
        elif any(token in preference for token in ("舒适", "中档", "四星")):
            base = 420
        elif any(token in preference for token in ("民宿", "客栈")):
            base = 280
        else:
            base = 220
        return base + (day_index % 3) * 30

    def _hotel_price_range(self, accommodation: str, estimated_cost: int) -> str:
        """Build a nightly price range for hotel display."""
        cost = estimated_cost or self._estimate_hotel_cost(accommodation, 0)
        low = max(120, cost - 60)
        high = cost + 80
        return f"¥{low}-{high}/晚"

    def _hotel_rating(self, day_index: int) -> str:
        """Fallback rating when upstream POI search does not provide one."""
        return f"{4.5 + (day_index % 3) * 0.1:.1f}"

    def _normalize_meal_type(self, raw_type: Any) -> str:
        """兼容中英文餐饮类型."""
        value = str(raw_type or "").strip().lower()
        mapping = {
            "早餐": "breakfast",
            "早饭": "breakfast",
            "breakfast": "breakfast",
            "午餐": "lunch",
            "午饭": "lunch",
            "lunch": "lunch",
            "晚餐": "dinner",
            "晚饭": "dinner",
            "dinner": "dinner",
            "小吃": "snack",
            "snack": "snack",
        }
        return mapping.get(value, value)

    def _is_generic_meal_text(self, value: Any) -> bool:
        """判断模型是否只给了占位式餐饮文本."""
        text = str(value or "").strip().lower()
        if not text:
            return True
        generic_tokens = ("推荐", "breakfast", "lunch", "dinner", "早餐", "午餐", "晚餐")
        return len(text) <= 12 and any(token in text for token in generic_tokens)

    def _default_meal(self, city: str, meal_type: str, day_index: int, description: str = "") -> Dict[str, Any]:
        """生成具体可展示的本地餐饮推荐."""
        catalogs: Dict[str, Dict[str, List[Dict[str, Any]]]] = {
            "上海": {
                "breakfast": [
                    {"name": "生煎包配小馄饨", "description": "适合早晨快速体验上海点心", "estimated_cost": 28},
                    {"name": "粢饭团配咸豆浆", "description": "老上海常见早餐组合", "estimated_cost": 22},
                    {"name": "葱油饼配豆腐花", "description": "香脆热乎,适合步行出发前用餐", "estimated_cost": 20},
                ],
                "lunch": [
                    {"name": "本帮红烧肉套餐", "description": "搭配时蔬和米饭,口味浓油赤酱", "estimated_cost": 75},
                    {"name": "蟹粉小笼与鲜肉小馄饨", "description": "适合安排在老城厢或豫园周边", "estimated_cost": 70},
                    {"name": "葱油拌面配排骨年糕", "description": "经典上海面点组合", "estimated_cost": 55},
                ],
                "dinner": [
                    {"name": "本帮菜晚餐", "description": "推荐油爆虾、响油鳝糊、腌笃鲜", "estimated_cost": 120},
                    {"name": "外滩周边上海菜", "description": "适合夜景行程后用餐", "estimated_cost": 140},
                    {"name": "云南南路小吃街", "description": "可尝试鲜肉月饼、小绍兴白斩鸡", "estimated_cost": 90},
                ],
            },
            "广州": {
                "breakfast": [
                    {"name": "广式早茶", "description": "推荐虾饺、烧卖、凤爪和艇仔粥", "estimated_cost": 55},
                    {"name": "肠粉配生滚粥", "description": "清淡又有广州特色", "estimated_cost": 32},
                    {"name": "云吞面配萝卜糕", "description": "适合老城区早晨出发前用餐", "estimated_cost": 35},
                ],
                "lunch": [
                    {"name": "烧鹅饭", "description": "搭配例汤和青菜,效率高", "estimated_cost": 58},
                    {"name": "老字号粤菜午餐", "description": "推荐白切鸡、啫啫煲和蒸鱼", "estimated_cost": 95},
                    {"name": "西关小吃组合", "description": "牛杂、云吞面、双皮奶可组合体验", "estimated_cost": 65},
                ],
                "dinner": [
                    {"name": "粤菜海鲜晚餐", "description": "推荐白灼虾、清蒸鱼和蒜蓉青菜", "estimated_cost": 130},
                    {"name": "珠江边茶餐厅", "description": "适合夜游前后用餐", "estimated_cost": 85},
                    {"name": "老城区煲仔饭", "description": "推荐腊味煲仔饭和例汤", "estimated_cost": 60},
                ],
            },
        }
        fallback = {
            "breakfast": {"name": f"{city}特色早餐", "description": "选择当地口碑早餐店,以粥粉面点为主", "estimated_cost": 30},
            "lunch": {"name": f"{city}本地风味午餐", "description": "安排在景点附近的本地菜馆,减少绕路", "estimated_cost": 70},
            "dinner": {"name": f"{city}特色晚餐", "description": "选择商圈或住宿附近的当地餐厅", "estimated_cost": 100},
            "snack": {"name": f"{city}地方小吃", "description": "适合穿插在下午或夜间行程", "estimated_cost": 35},
        }
        city_catalog = catalogs.get(city, {})
        options = city_catalog.get(meal_type, [])
        if options:
            base = dict(options[day_index % len(options)])
        else:
            base = dict(fallback.get(meal_type, fallback["lunch"]))
        if description and not self._is_generic_meal_text(description):
            base["description"] = description
        base["type"] = meal_type
        return base

    def _normalize_meals(self, raw_meals: Any, city: str, day_index: int) -> List[Dict[str, Any]]:
        """兼容模型输出的 meals(list/dict/str)."""
        def _build_meal(meal_type: str, raw_value: Any) -> Dict[str, Any]:
            if isinstance(raw_value, dict):
                name = raw_value.get("name") or ""
                description = raw_value.get("description") or ""
                estimated_cost = self._safe_int(raw_value.get("estimated_cost"), 0)
            elif isinstance(raw_value, str):
                name = ""
                description = raw_value
                estimated_cost = 0
            else:
                name = ""
                description = ""
                estimated_cost = 0
            if self._is_generic_meal_text(name):
                default_meal = self._default_meal(city, meal_type, day_index, description)
                if estimated_cost:
                    default_meal["estimated_cost"] = estimated_cost
                return default_meal
            return {
                "type": meal_type,
                "name": name,
                "description": description,
                "estimated_cost": estimated_cost,
            }

        if isinstance(raw_meals, list):
            normalized: List[Dict[str, Any]] = []
            for item in raw_meals:
                if not isinstance(item, dict):
                    continue
                meal_type = self._normalize_meal_type(item.get("type"))
                if meal_type not in ("breakfast", "lunch", "dinner", "snack"):
                    continue
                name = item.get("name") or ""
                description = item.get("description") or ""
                estimated_cost = self._safe_int(item.get("estimated_cost"), 0)
                if self._is_generic_meal_text(name):
                    normalized.append(self._default_meal(city, meal_type, day_index, description))
                    if estimated_cost:
                        normalized[-1]["estimated_cost"] = estimated_cost
                    continue
                normalized.append(
                    {
                        "type": meal_type,
                        "name": name,
                        "description": description,
                        "estimated_cost": estimated_cost,
                    }
                )

            existing = {m["type"] for m in normalized}
            for meal_type in ("breakfast", "lunch", "dinner"):
                if meal_type not in existing:
                    normalized.append(_build_meal(meal_type, None))
            return normalized

        if isinstance(raw_meals, dict):
            return [
                _build_meal("breakfast", raw_meals.get("breakfast") or raw_meals.get("早餐")),
                _build_meal("lunch", raw_meals.get("lunch") or raw_meals.get("午餐")),
                _build_meal("dinner", raw_meals.get("dinner") or raw_meals.get("晚餐")),
            ]

        return [
            _build_meal("breakfast", None),
            _build_meal("lunch", None),
            _build_meal("dinner", None),
        ]

    def _normalize_plan_data(
        self,
        data: Dict[str, Any],
        request: TripRequest,
        attractions: List[POIInfo],
        weather_info: List[WeatherInfo],
        hotels: List[POIInfo],
    ) -> Dict[str, Any]:
        """将LLM输出修复为 TripPlan 可校验结构."""
        normalized: Dict[str, Any] = {
            "city": data.get("city") or request.city,
            "start_date": data.get("start_date") or request.start_date,
            "end_date": data.get("end_date") or request.end_date,
            "overall_suggestions": data.get("overall_suggestions") or f"{request.city}行程建议: 合理安排节奏并留意天气变化。",
        }

        attraction_lookup = {item.name: item for item in attractions}

        raw_days = data.get("days")
        if not isinstance(raw_days, list):
            raw_days = []

        base_date = datetime.strptime(request.start_date, "%Y-%m-%d")
        days: List[Dict[str, Any]] = []

        for idx in range(request.travel_days):
            raw_day = raw_days[idx] if idx < len(raw_days) and isinstance(raw_days[idx], dict) else {}
            day_attractions_raw = raw_day.get("attractions")
            if not isinstance(day_attractions_raw, list):
                day_attractions_raw = []

            day_attractions: List[Dict[str, Any]] = []
            for sub_idx, raw_attr in enumerate(day_attractions_raw[:3]):
                if not isinstance(raw_attr, dict):
                    continue
                name = str(raw_attr.get("name") or "").strip()
                if not name:
                    continue

                matched = attraction_lookup.get(name)
                fallback_location = matched.location if matched else None
                day_attractions.append(
                    {
                        "name": name,
                        "address": raw_attr.get("address") or (matched.address if matched else f"{request.city}市"),
                        "location": self._normalize_location(raw_attr.get("location"), fallback_location, idx, sub_idx),
                        "visit_duration": self._safe_int(raw_attr.get("visit_duration"), 120),
                        "description": raw_attr.get("description") or f"{name} 推荐游览",
                        "category": raw_attr.get("category") or (matched.type if matched else "景点"),
                        "ticket_price": self._safe_int(raw_attr.get("ticket_price"), 0),
                    }
                )

            # LLM返回缺失景点时，用真实检索数据兜底
            if len(day_attractions) < 2:
                for fill_idx in range(2 - len(day_attractions)):
                    if attractions:
                        pick = attractions[(idx * 2 + fill_idx) % len(attractions)]
                        day_attractions.append(
                            {
                                "name": pick.name,
                                "address": pick.address or f"{request.city}市",
                                "location": {"longitude": pick.location.longitude, "latitude": pick.location.latitude},
                                "visit_duration": 120,
                                "description": f"{pick.name} 推荐游览",
                                "category": pick.type or "景点",
                                "ticket_price": 0,
                            }
                        )

            day_hotel: Optional[Dict[str, Any]] = None
            raw_hotel = raw_day.get("hotel")
            if isinstance(raw_hotel, dict) and raw_hotel.get("name"):
                base_hotel = hotels[idx % len(hotels)] if hotels else None
                hotel_location = self._normalize_location(raw_hotel.get("location"), base_hotel.location if base_hotel else None, idx, 0)
                estimated_cost = self._safe_int(raw_hotel.get("estimated_cost"), 0) or self._estimate_hotel_cost(request.accommodation, idx)
                day_hotel = {
                    "name": raw_hotel.get("name"),
                    "address": raw_hotel.get("address") or (base_hotel.address if base_hotel else ""),
                    "location": hotel_location,
                    "price_range": raw_hotel.get("price_range") or self._hotel_price_range(request.accommodation, estimated_cost),
                    "rating": str(raw_hotel.get("rating") or self._hotel_rating(idx)),
                    "distance": raw_hotel.get("distance") or self._hotel_distance_text(hotel_location, day_attractions),
                    "type": raw_hotel.get("type") or request.accommodation,
                    "estimated_cost": estimated_cost,
                }
            elif hotels:
                pick = hotels[idx % len(hotels)]
                hotel_location = {"longitude": pick.location.longitude, "latitude": pick.location.latitude}
                estimated_cost = self._estimate_hotel_cost(request.accommodation, idx)
                day_hotel = {
                    "name": pick.name,
                    "address": pick.address,
                    "location": hotel_location,
                    "price_range": self._hotel_price_range(request.accommodation, estimated_cost),
                    "rating": self._hotel_rating(idx),
                    "distance": self._hotel_distance_text(hotel_location, day_attractions),
                    "type": request.accommodation,
                    "estimated_cost": estimated_cost,
                }

            date_str = raw_day.get("date") or (base_date + timedelta(days=idx)).strftime("%Y-%m-%d")
            days.append(
                {
                    "date": date_str,
                    "day_index": idx,
                    "description": raw_day.get("description") or f"第{idx + 1}天行程",
                    "transportation": raw_day.get("transportation") or request.transportation,
                    "accommodation": raw_day.get("accommodation") or request.accommodation,
                    "hotel": day_hotel,
                    "attractions": day_attractions,
                    "meals": self._normalize_meals(raw_day.get("meals"), request.city, idx),
                }
            )

        normalized["days"] = days

        raw_weather = data.get("weather_info")
        weather_list: List[Dict[str, Any]] = []
        if isinstance(raw_weather, list):
            for idx, item in enumerate(raw_weather[: request.travel_days]):
                if not isinstance(item, dict):
                    continue
                weather_list.append(
                    {
                        "date": item.get("date") or (base_date + timedelta(days=idx)).strftime("%Y-%m-%d"),
                        "day_weather": item.get("day_weather") or item.get("dayweather") or item.get("condition") or item.get("weather") or "",
                        "night_weather": item.get("night_weather") or item.get("nightweather") or item.get("condition") or item.get("weather") or "",
                        "day_temp": item.get("day_temp") or item.get("daytemp") or 0,
                        "night_temp": item.get("night_temp") or item.get("nighttemp") or 0,
                        "wind_direction": item.get("wind_direction") or item.get("winddirection") or "",
                        "wind_power": item.get("wind_power") or item.get("windpower") or "",
                    }
                )

        if not weather_list and weather_info:
            weather_list = [self._model_to_dict(item) for item in weather_info[: request.travel_days]]

        normalized["weather_info"] = weather_list
        normalized["budget"] = self._normalize_budget(data.get("budget"), days, request)

        return normalized

    def _normalize_budget(self, raw_budget: Any, days: List[Dict[str, Any]], request: TripRequest) -> Dict[str, int]:
        """将模型输出的各种预算字段归一化为前端需要的Budget结构."""
        source = raw_budget if isinstance(raw_budget, dict) else {}

        total_attractions = self._safe_int(
            source.get("total_attractions", source.get("tickets", source.get("ticket", source.get("attractions")))),
            0,
        )
        total_hotels = self._safe_int(
            source.get("total_hotels", source.get("accommodation", source.get("hotels", source.get("hotel")))),
            0,
        )
        total_meals = self._safe_int(
            source.get("total_meals", source.get("food", source.get("meals", source.get("meal")))),
            0,
        )
        total_transportation = self._safe_int(
            source.get("total_transportation", source.get("transportation", source.get("traffic"))),
            0,
        )

        if total_attractions == 0:
            total_attractions = sum(
                self._safe_int(attr.get("ticket_price"), 0)
                for day in days
                for attr in day.get("attractions", [])
                if isinstance(attr, dict)
            )

        if total_hotels == 0:
            total_hotels = sum(
                self._safe_int((day.get("hotel") or {}).get("estimated_cost"), 0)
                for day in days
                if isinstance(day.get("hotel"), dict)
            )

        if total_meals == 0:
            total_meals = sum(
                self._safe_int(meal.get("estimated_cost"), 0)
                for day in days
                for meal in day.get("meals", [])
                if isinstance(meal, dict)
            )

        if total_transportation == 0:
            per_day_transport = 80 if request.transportation in ("混合", "公共交通") else 120
            total_transportation = per_day_transport * request.travel_days

        fallback_total = total_attractions + total_hotels + total_meals + total_transportation
        total = self._safe_int(source.get("total"), fallback_total) or fallback_total

        return {
            "total_attractions": total_attractions,
            "total_hotels": total_hotels,
            "total_meals": total_meals,
            "total_transportation": total_transportation,
            "total": total,
        }

    def _create_fallback_plan(
        self,
        request: TripRequest,
        attractions: Optional[List[POIInfo]] = None,
        hotels: Optional[List[POIInfo]] = None,
        weather: Optional[List[WeatherInfo]] = None,
    ) -> TripPlan:
        """创建兜底计划,保证接口稳定返回."""
        attractions = attractions or []
        hotels = hotels or []
        weather = weather or []

        start_date = datetime.strptime(request.start_date, "%Y-%m-%d")
        days: List[DayPlan] = []

        for i in range(request.travel_days):
            current_date = start_date + timedelta(days=i)

            # 每天选2个景点; 如果真实景点不足则用默认占位
            day_attractions: List[Attraction] = []
            for j in range(2):
                if attractions:
                    pick = attractions[(i * 2 + j) % len(attractions)]
                    day_attractions.append(
                        Attraction(
                            name=pick.name,
                            address=pick.address or f"{request.city}市",
                            location=pick.location,
                            visit_duration=120,
                            description=f"{pick.name} 推荐游览",
                            category=pick.type or "景点",
                        )
                    )
                else:
                    day_attractions.append(
                        Attraction(
                            name=f"{request.city}景点{j + 1}",
                            address=f"{request.city}市",
                            location=Location(longitude=116.4 + i * 0.01 + j * 0.005, latitude=39.9 + i * 0.01 + j * 0.005),
                            visit_duration=120,
                            description=f"这是{request.city}的推荐景点",
                            category="景点",
                        )
                    )

            day_hotel: Optional[Hotel] = None
            if hotels:
                hotel_pick = hotels[i % len(hotels)]
                hotel_location = {"longitude": hotel_pick.location.longitude, "latitude": hotel_pick.location.latitude}
                estimated_cost = self._estimate_hotel_cost(request.accommodation, i)
                day_hotel = Hotel(
                    name=hotel_pick.name,
                    address=hotel_pick.address,
                    location=hotel_pick.location,
                    price_range=self._hotel_price_range(request.accommodation, estimated_cost),
                    rating=self._hotel_rating(i),
                    distance=self._hotel_distance_text(hotel_location, day_attractions),
                    type=request.accommodation,
                    estimated_cost=estimated_cost,
                )

            days.append(
                DayPlan(
                    date=current_date.strftime("%Y-%m-%d"),
                    day_index=i,
                    description=f"第{i + 1}天行程",
                    transportation=request.transportation,
                    accommodation=request.accommodation,
                    hotel=day_hotel,
                    attractions=day_attractions,
                    meals=[Meal(**meal) for meal in self._normalize_meals(None, request.city, i)],
                )
            )

        weather_slice = weather[: request.travel_days] if weather else []

        total_hotels = sum(day.hotel.estimated_cost for day in days if day.hotel) or 220 * request.travel_days
        total_meals = 150 * request.travel_days
        total_transportation = (80 if request.transportation in ("混合", "公共交通") else 120) * request.travel_days
        total_attractions = sum(attr.ticket_price for day in days for attr in day.attractions)

        return TripPlan(
            city=request.city,
            start_date=request.start_date,
            end_date=request.end_date,
            days=days,
            weather_info=weather_slice,
            overall_suggestions=(
                f"这是为您生成的{request.city}{request.travel_days}日行程,建议提前确认景点开放时间,"
                "并根据天气灵活调整出行节奏。"
            ),
            budget={
                "total_attractions": total_attractions,
                "total_hotels": total_hotels,
                "total_meals": total_meals,
                "total_transportation": total_transportation,
                "total": total_attractions + total_hotels + total_meals + total_transportation,
            },
        )


# 全局实例
_multi_agent_planner: Optional[MultiAgentTripPlanner] = None


def get_trip_planner_agent() -> MultiAgentTripPlanner:
    """获取旅行规划系统实例(单例模式)."""
    global _multi_agent_planner
    if _multi_agent_planner is None:
        _multi_agent_planner = MultiAgentTripPlanner()
    return _multi_agent_planner
