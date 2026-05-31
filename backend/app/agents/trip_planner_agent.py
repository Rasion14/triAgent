"""旅行规划核心编排."""

from __future__ import annotations

import json
import math
from concurrent.futures import ThreadPoolExecutor, TimeoutError
from datetime import datetime, timedelta
from threading import Event
from typing import Any, Dict, List, Optional, TypedDict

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
9. meals.name 必须是具体的当地特色菜品或菜品组合,禁止输出“早餐推荐”“午餐推荐”“晚餐推荐”“当地美食”等占位文本
10. 所有金额和温度必须是数字,不要带单位
"""


LOCAL_MEAL_CATALOGS: Dict[str, Dict[str, List[Dict[str, Any]]]] = {
    "上海": {
        "breakfast": [
            {"name": "生煎包配小馄饨", "description": "适合早晨快速体验上海点心", "estimated_cost": 28},
            {"name": "粢饭团配咸豆浆", "description": "老上海常见早餐组合", "estimated_cost": 22},
            {"name": "葱油饼配豆腐花", "description": "香脆热乎,适合步行出发前用餐", "estimated_cost": 20},
            {"name": "鲜肉月饼配咖啡", "description": "适合人民广场或南京路周边的轻松早餐", "estimated_cost": 32},
        ],
        "lunch": [
            {"name": "本帮红烧肉套餐", "description": "搭配时蔬和米饭,口味浓油赤酱", "estimated_cost": 75},
            {"name": "蟹粉小笼与鲜肉小馄饨", "description": "适合安排在老城厢或豫园周边", "estimated_cost": 70},
            {"name": "葱油拌面配排骨年糕", "description": "经典上海面点组合", "estimated_cost": 55},
            {"name": "响油鳝糊配草头圈子", "description": "更适合想体验本帮菜的午餐", "estimated_cost": 95},
        ],
        "dinner": [
            {"name": "油爆虾配腌笃鲜", "description": "本帮菜晚餐,适合商圈或外滩行程后安排", "estimated_cost": 120},
            {"name": "响油鳝糊配红烧鮰鱼", "description": "适合外滩或南京路行程后安排", "estimated_cost": 140},
            {"name": "云南南路小吃组合", "description": "可尝试小绍兴白斩鸡、鲜肉月饼和炸猪排", "estimated_cost": 90},
            {"name": "上海蟹粉面配酒酿圆子", "description": "适合秋冬或想体验精致海派风味时安排", "estimated_cost": 110},
        ],
    },
    "成都": {
        "breakfast": [
            {"name": "红油抄手配蛋烘糕", "description": "微辣开胃,适合宽窄巷子或人民公园周边", "estimated_cost": 28},
            {"name": "肥肠粉配军屯锅盔", "description": "成都街头常见早餐组合,饱腹感强", "estimated_cost": 30},
            {"name": "甜水面配豆花", "description": "甜辣复合口味,适合慢节奏出发", "estimated_cost": 26},
            {"name": "钟水饺配赖汤圆", "description": "小份组合适合早晨多尝几样成都小吃", "estimated_cost": 32},
        ],
        "lunch": [
            {"name": "担担面配钟水饺", "description": "午间效率高,也能吃到成都代表小吃", "estimated_cost": 38},
            {"name": "回锅肉套餐", "description": "川菜经典下饭组合,适合景点间午餐", "estimated_cost": 58},
            {"name": "成都冒菜拼盘", "description": "可按辣度调整,适合多人分食", "estimated_cost": 65},
            {"name": "夫妻肺片配甜水面", "description": "冷菜和面食组合,适合想尝本地味型", "estimated_cost": 55},
        ],
        "dinner": [
            {"name": "成都火锅", "description": "推荐鸳鸯锅,搭配毛肚、黄喉和酥肉", "estimated_cost": 130},
            {"name": "串串香配冒脑花", "description": "适合夜间商圈行程后体验热闹氛围", "estimated_cost": 95},
            {"name": "麻婆豆腐配水煮鱼", "description": "川菜经典组合,适合想吃正餐的人", "estimated_cost": 110},
            {"name": "钵钵鸡配冰粉", "description": "辣味后用冰粉收尾,适合夏季晚上", "estimated_cost": 85},
        ],
    },
    "广州": {
        "breakfast": [
            {"name": "广式早茶", "description": "推荐虾饺、烧卖、凤爪和艇仔粥", "estimated_cost": 55},
            {"name": "肠粉配生滚粥", "description": "清淡又有广州特色", "estimated_cost": 32},
            {"name": "云吞面配萝卜糕", "description": "适合老城区早晨出发前用餐", "estimated_cost": 35},
            {"name": "及第粥配咸煎饼", "description": "老广早餐组合,适合越秀荔湾一带", "estimated_cost": 30},
        ],
        "lunch": [
            {"name": "烧鹅饭", "description": "搭配例汤和青菜,效率高", "estimated_cost": 58},
            {"name": "白切鸡配啫啫煲", "description": "适合想体验老字号粤菜的午餐", "estimated_cost": 95},
            {"name": "西关小吃组合", "description": "牛杂、云吞面、双皮奶可组合体验", "estimated_cost": 65},
            {"name": "煲仔饭配老火靓汤", "description": "适合下午继续步行游览前补充体力", "estimated_cost": 70},
        ],
        "dinner": [
            {"name": "白灼虾配清蒸鱼", "description": "搭配蒜蓉青菜,适合珠江夜游前后", "estimated_cost": 130},
            {"name": "干炒牛河配菠萝油", "description": "茶餐厅经典组合,适合轻松晚间用餐", "estimated_cost": 85},
            {"name": "老城区煲仔饭", "description": "推荐腊味煲仔饭和例汤", "estimated_cost": 60},
            {"name": "潮汕牛肉火锅", "description": "适合多人晚餐,口味清爽且有仪式感", "estimated_cost": 125},
        ],
    },
    "北京": {
        "breakfast": [
            {"name": "豆浆油条配糖火烧", "description": "更稳妥的北京早餐组合", "estimated_cost": 22},
            {"name": "炒肝配包子", "description": "适合前门或鼓楼周边早餐", "estimated_cost": 30},
            {"name": "门钉肉饼配小米粥", "description": "饱腹感强,适合一早进景区", "estimated_cost": 32},
        ],
        "lunch": [
            {"name": "炸酱面配爆肚", "description": "老北京风味午餐,适合胡同游后安排", "estimated_cost": 58},
            {"name": "卤煮火烧", "description": "口味厚重,适合想尝地道小吃的人", "estimated_cost": 45},
            {"name": "京酱肉丝配乾隆白菜", "description": "搭配麻豆腐,适合想体验老北京风味的人", "estimated_cost": 85},
        ],
        "dinner": [
            {"name": "北京烤鸭", "description": "适合安排为当日晚餐重点体验", "estimated_cost": 160},
            {"name": "铜锅涮肉", "description": "推荐手切羊肉、烧饼和麻酱小料", "estimated_cost": 130},
            {"name": "芥末墩配京味烧羊肉", "description": "适合故宫或景山行程后延续京味主题", "estimated_cost": 150},
        ],
    },
    "西安": {
        "breakfast": [
            {"name": "肉夹馍配胡辣汤", "description": "西安经典早餐,适合城墙或钟楼周边", "estimated_cost": 25},
            {"name": "油茶麻花配甑糕", "description": "甜咸搭配,适合慢慢开始一天行程", "estimated_cost": 22},
            {"name": "镜糕配豆浆", "description": "轻量小吃组合,适合早晨边走边吃", "estimated_cost": 18},
        ],
        "lunch": [
            {"name": "羊肉泡馍", "description": "适合午间正餐,饱腹且有仪式感", "estimated_cost": 48},
            {"name": "biangbiang面", "description": "面食代表,适合碑林或小寨周边", "estimated_cost": 35},
            {"name": "岐山臊子面配凉皮", "description": "酸辣开胃,适合游览间隙快速用餐", "estimated_cost": 32},
        ],
        "dinner": [
            {"name": "葫芦鸡配温拌腰丝", "description": "关中传统名菜组合,适合正式晚餐", "estimated_cost": 95},
            {"name": "回民街小吃组合", "description": "推荐烤肉、粉蒸肉、酸梅汤和柿子饼", "estimated_cost": 75},
            {"name": "水盆羊肉", "description": "汤味浓郁,适合秋冬或晚间收尾", "estimated_cost": 70},
        ],
    },
    "杭州": {
        "breakfast": [
            {"name": "片儿川", "description": "杭州特色面,适合西湖周边早晨", "estimated_cost": 28},
            {"name": "葱包桧配豆浆", "description": "小吃感强,适合轻松出发", "estimated_cost": 20},
            {"name": "杭州小笼配粥", "description": "口味清爽,适合早晨不想吃太重", "estimated_cost": 26},
        ],
        "lunch": [
            {"name": "龙井虾仁配莼菜汤", "description": "西湖风味午餐,清淡精致", "estimated_cost": 110},
            {"name": "西湖醋鱼套餐", "description": "适合湖滨或南山路行程后安排", "estimated_cost": 95},
            {"name": "虾爆鳝面", "description": "杭州面食代表,午餐效率高", "estimated_cost": 45},
        ],
        "dinner": [
            {"name": "东坡肉配宋嫂鱼羹", "description": "杭州经典名菜组合", "estimated_cost": 120},
            {"name": "叫花鸡配干炸响铃", "description": "适合多人分享,地方辨识度强", "estimated_cost": 115},
            {"name": "油焖春笋配酒酿圆子", "description": "杭帮菜代表组合,口味清爽", "estimated_cost": 105},
        ],
    },
    "南京": {
        "breakfast": [
            {"name": "鸭血粉丝汤配小笼包", "description": "南京高识别度早餐组合", "estimated_cost": 32},
            {"name": "皮肚面", "description": "适合早晨补充体力,汤头鲜香", "estimated_cost": 28},
            {"name": "牛肉锅贴配赤豆元宵", "description": "咸甜搭配,适合老门东周边", "estimated_cost": 30},
        ],
        "lunch": [
            {"name": "盐水鸭套餐", "description": "南京代表菜,适合午间正餐", "estimated_cost": 65},
            {"name": "鸭血粉丝汤配鸭油烧饼", "description": "轻便又有地方特色", "estimated_cost": 35},
            {"name": "美龄粥配金陵小吃", "description": "适合中山陵或夫子庙行程间安排", "estimated_cost": 45},
        ],
        "dinner": [
            {"name": "炖生敲配清炖狮子头", "description": "金陵菜代表组合,适合正式晚餐", "estimated_cost": 120},
            {"name": "夫子庙小吃组合", "description": "可尝鸭血粉丝、糖芋苗和桂花糕", "estimated_cost": 70},
            {"name": "桂花糖芋苗配鸭油烧饼", "description": "适合老门东夜游前后安排", "estimated_cost": 95},
        ],
    },
    "重庆": {
        "breakfast": [
            {"name": "重庆小面", "description": "麻辣开胃,适合早晨快速出发", "estimated_cost": 16},
            {"name": "酸辣粉配油茶", "description": "街头风味明显,适合轻量早餐", "estimated_cost": 22},
            {"name": "抄手配糍粑块", "description": "辣味与糯香搭配,适合慢早餐", "estimated_cost": 26},
        ],
        "lunch": [
            {"name": "毛血旺套餐", "description": "重庆江湖菜代表,适合午间正餐", "estimated_cost": 75},
            {"name": "豌杂面配凉虾", "description": "面食加甜品,适合景点间午餐", "estimated_cost": 35},
            {"name": "泉水鸡", "description": "适合南山或山城步道行程后安排", "estimated_cost": 85},
        ],
        "dinner": [
            {"name": "重庆火锅", "description": "推荐毛肚、鸭肠、黄喉和酥肉", "estimated_cost": 130},
            {"name": "辣子鸡配邮亭鲫鱼", "description": "江湖菜代表组合,辣味更足", "estimated_cost": 110},
            {"name": "万州烤鱼", "description": "适合夜间多人分享", "estimated_cost": 120},
        ],
    },
    "武汉": {
        "breakfast": [
            {"name": "热干面配蛋酒", "description": "武汉过早代表组合", "estimated_cost": 18},
            {"name": "三鲜豆皮配糊米酒", "description": "口感丰富,适合早晨补充能量", "estimated_cost": 22},
            {"name": "面窝配豆浆", "description": "轻便小吃组合,适合赶早行程", "estimated_cost": 16},
        ],
        "lunch": [
            {"name": "武昌鱼套餐", "description": "湖北代表菜,适合午间正餐", "estimated_cost": 80},
            {"name": "排骨藕汤配藕夹", "description": "汤菜组合,适合稍作休整", "estimated_cost": 65},
            {"name": "牛肉粉配汽水包", "description": "本地感强,用餐效率高", "estimated_cost": 35},
        ],
        "dinner": [
            {"name": "莲藕排骨汤配沔阳三蒸", "description": "湖北菜代表组合,适合正式晚餐", "estimated_cost": 105},
            {"name": "江汉路小吃组合", "description": "可尝豆皮、烤鱼和糯米鸡", "estimated_cost": 85},
            {"name": "油焖小龙虾", "description": "适合夏季夜间行程", "estimated_cost": 120},
        ],
    },
    "长沙": {
        "breakfast": [
            {"name": "长沙米粉", "description": "推荐肉丝粉或牛肉粉,适合清晨出发", "estimated_cost": 18},
            {"name": "糖油粑粑配豆浆", "description": "甜糯小吃组合,适合轻量早餐", "estimated_cost": 16},
            {"name": "葱油粑粑配绿豆沙", "description": "街头感强,适合老城区早晨", "estimated_cost": 18},
        ],
        "lunch": [
            {"name": "小炒黄牛肉套餐", "description": "湘菜代表,下饭且效率高", "estimated_cost": 68},
            {"name": "剁椒鱼头", "description": "适合多人午餐分享", "estimated_cost": 95},
            {"name": "臭豆腐配糖油粑粑", "description": "适合坡子街或太平街周边", "estimated_cost": 38},
        ],
        "dinner": [
            {"name": "口味虾配臭豆腐", "description": "适合夜间热闹商圈行程", "estimated_cost": 120},
            {"name": "辣椒炒肉配腊味合蒸", "description": "湘菜经典组合,适合正式晚餐", "estimated_cost": 100},
            {"name": "茶颜悦色配夜宵小吃", "description": "适合轻松收尾的城市夜游", "estimated_cost": 70},
        ],
    },
    "厦门": {
        "breakfast": [
            {"name": "沙茶面", "description": "厦门代表早餐,汤底浓郁", "estimated_cost": 28},
            {"name": "花生汤配油条", "description": "甜润温和,适合早晨轻松出发", "estimated_cost": 20},
            {"name": "面线糊配海蛎煎", "description": "海味明显,适合老城区早餐", "estimated_cost": 32},
        ],
        "lunch": [
            {"name": "海蛎煎配土笋冻", "description": "厦门小吃组合,适合午间尝鲜", "estimated_cost": 45},
            {"name": "姜母鸭套餐", "description": "香气浓,适合正式午餐", "estimated_cost": 85},
            {"name": "同安封肉配咸饭", "description": "闽南家常风味,饱腹感强", "estimated_cost": 60},
        ],
        "dinner": [
            {"name": "白灼虾配炒花蛤", "description": "闽南海鲜组合,适合海边行程后安排", "estimated_cost": 135},
            {"name": "姜母鸭配烧肉粽", "description": "适合夜间海风较凉时安排", "estimated_cost": 95},
            {"name": "八市小吃组合", "description": "可尝沙茶面、五香卷和烧肉粽", "estimated_cost": 75},
        ],
    },
    "青岛": {
        "breakfast": [
            {"name": "青岛锅贴配甜沫", "description": "北方口味早餐,适合栈桥周边", "estimated_cost": 26},
            {"name": "鲅鱼水饺小份", "description": "海味明显,适合想早点尝鲜", "estimated_cost": 35},
            {"name": "海菜凉粉配豆浆", "description": "清爽轻量,适合夏季早晨", "estimated_cost": 22},
        ],
        "lunch": [
            {"name": "鲅鱼水饺", "description": "青岛代表海鲜主食", "estimated_cost": 58},
            {"name": "辣炒蛤蜊配海鲜面", "description": "适合海边景点后安排", "estimated_cost": 70},
            {"name": "排骨米饭", "description": "本地家常午餐,效率高", "estimated_cost": 45},
        ],
        "dinner": [
            {"name": "辣炒蛤蜊配海肠捞饭", "description": "适合啤酒屋或台东商圈安排", "estimated_cost": 135},
            {"name": "烤鱿鱼配海鲜烧烤", "description": "适合夜间海边或台东商圈", "estimated_cost": 110},
            {"name": "崂山菇炖鸡配海捕大鱼", "description": "青岛家常海味组合,适合正式晚餐", "estimated_cost": 120},
        ],
    },
    "昆明": {
        "breakfast": [
            {"name": "小锅米线", "description": "昆明早餐代表,汤底鲜香", "estimated_cost": 18},
            {"name": "烧饵块配豆浆", "description": "云南特色主食,适合清晨出发", "estimated_cost": 16},
            {"name": "破酥包配稀豆粉", "description": "地方感强,口味温和", "estimated_cost": 20},
        ],
        "lunch": [
            {"name": "过桥米线", "description": "云南代表餐食,适合午间慢用", "estimated_cost": 45},
            {"name": "汽锅鸡套餐", "description": "汤鲜清润,适合景点间休整", "estimated_cost": 80},
            {"name": "野生菌米线", "description": "菌香明显,适合季节合适时安排", "estimated_cost": 55},
        ],
        "dinner": [
            {"name": "汽锅鸡配宜良烤鸭", "description": "云南菜代表组合,适合正式晚餐", "estimated_cost": 105},
            {"name": "菌菇火锅", "description": "适合多人晚餐,注意选择正规餐厅", "estimated_cost": 130},
            {"name": "傣味手抓饭", "description": "酸辣清爽,适合夜间轻松用餐", "estimated_cost": 95},
        ],
    },
    "大理": {
        "breakfast": [
            {"name": "喜洲粑粑配乳扇", "description": "白族特色早餐,适合古城或喜洲周边", "estimated_cost": 26},
            {"name": "饵丝配稀豆粉", "description": "云南主食组合,适合早晨出发", "estimated_cost": 22},
            {"name": "破酥粑粑配热茶", "description": "轻便耐饱,适合环洱海前用餐", "estimated_cost": 20},
        ],
        "lunch": [
            {"name": "酸辣鱼", "description": "洱海周边常见风味,适合午餐", "estimated_cost": 75},
            {"name": "白族三道茶配砂锅鱼", "description": "地方体验感强,适合慢午餐", "estimated_cost": 85},
            {"name": "乳扇拼盘配饵块", "description": "轻量地方小吃组合", "estimated_cost": 48},
        ],
        "dinner": [
            {"name": "砂锅鱼配木瓜鸡", "description": "白族风味组合,适合正式晚餐", "estimated_cost": 105},
            {"name": "洱海鱼火锅", "description": "适合夜间多人分享", "estimated_cost": 120},
            {"name": "菌菇煲配乳扇", "description": "适合步行游览后安排", "estimated_cost": 95},
        ],
    },
    "丽江": {
        "breakfast": [
            {"name": "鸡豆凉粉配纳西米糕", "description": "纳西风味早餐,适合古城周边", "estimated_cost": 24},
            {"name": "丽江粑粑配酥油茶", "description": "高原感明显,适合早晨补充体力", "estimated_cost": 28},
            {"name": "米线配牦牛酸奶", "description": "轻便组合,适合出发去雪山前", "estimated_cost": 30},
        ],
        "lunch": [
            {"name": "纳西烤鱼套餐", "description": "适合午间正餐,地方风味明显", "estimated_cost": 75},
            {"name": "腊排骨小锅", "description": "热乎耐饱,适合景点间补充体力", "estimated_cost": 80},
            {"name": "鸡豆凉粉配米灌肠", "description": "古城小吃组合,适合轻午餐", "estimated_cost": 45},
        ],
        "dinner": [
            {"name": "腊排骨火锅", "description": "丽江代表晚餐,适合多人分享", "estimated_cost": 120},
            {"name": "黑山羊火锅", "description": "适合夜间或气温较低时安排", "estimated_cost": 135},
            {"name": "纳西烤肉配米灌肠", "description": "搭配水性杨花,适合古城夜游后安排", "estimated_cost": 105},
        ],
    },
    "三亚": {
        "breakfast": [
            {"name": "抱罗粉", "description": "海南特色粉汤,适合清晨出发", "estimated_cost": 20},
            {"name": "海南粉配清补凉", "description": "清爽组合,适合热带天气", "estimated_cost": 28},
            {"name": "椰香糕点配椰奶", "description": "轻甜早餐,适合海边慢节奏", "estimated_cost": 30},
        ],
        "lunch": [
            {"name": "海南鸡饭", "description": "午餐效率高,地方辨识度强", "estimated_cost": 55},
            {"name": "椰子饭配文昌鸡", "description": "海南代表组合,适合正式午餐", "estimated_cost": 85},
            {"name": "陵水酸粉配清补凉", "description": "酸甜清爽,适合炎热天气", "estimated_cost": 35},
        ],
        "dinner": [
            {"name": "清蒸石斑配白灼虾", "description": "搭配炒芒果螺,适合海鲜加工店安排", "estimated_cost": 160},
            {"name": "椰子鸡火锅", "description": "清甜不重口,适合家庭或多人晚餐", "estimated_cost": 120},
            {"name": "东山羊配加积鸭", "description": "搭配四角豆,适合正式晚餐", "estimated_cost": 130},
        ],
    },
}


class PlanningCancelledError(Exception):
    """Raised when the client cancels an in-flight planning request."""


class PlannerState(TypedDict, total=False):
    """LangGraph工作流状态."""

    request: TripRequest
    cancel_event: Optional[Event]
    attractions: List[POIInfo]
    weather_info: List[WeatherInfo]
    hotels: List[POIInfo]
    planner_query: str
    planner_response: str
    trip_plan: TripPlan


class LangGraphTripPlanner:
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
        self.planner_agent_name = "LangGraph行程规划工作流"
        self.planner_graph = self._build_graph()
        self._executor = ThreadPoolExecutor(max_workers=4, thread_name_prefix="trip-planner")
        self._plan_cache = TTLCache(ttl_seconds=300, max_items=128)

        print("✅ 旅行规划系统初始化完成")

    def _build_graph(self) -> Any:
        """构建LangGraph规划工作流."""
        try:
            from langgraph.graph import END, START, StateGraph
        except ImportError as exc:
            raise RuntimeError(
                "缺少LangGraph依赖,请在backend conda环境中安装: "
                "pip install langgraph langchain langchain-openai"
            ) from exc

        workflow = StateGraph(PlannerState)
        workflow.add_node("prepare_context", self._prepare_context_node)
        workflow.add_node("generate_plan", self._generate_plan_node)
        workflow.add_node("parse_plan", self._parse_plan_node)
        workflow.add_edge(START, "prepare_context")
        workflow.add_edge("prepare_context", "generate_plan")
        workflow.add_edge("generate_plan", "parse_plan")
        workflow.add_edge("parse_plan", END)
        return workflow.compile()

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

    def _prepare_context_node(self, state: PlannerState) -> Dict[str, Any]:
        """并发准备景点、天气、酒店上下文."""
        request = state["request"]
        cancel_event = state.get("cancel_event")
        self._check_cancelled(cancel_event)

        future_attractions = self._executor.submit(self._search_attractions, request)
        future_weather = self._executor.submit(self.map_service.get_weather, request.city)
        future_hotels = self._executor.submit(self._search_hotels, request)
        futures = [future_attractions, future_weather, future_hotels]

        try:
            attractions = self._future_result_or_cancel(future_attractions, cancel_event) or []
            weather_info = self._future_result_or_cancel(future_weather, cancel_event) or []
            hotels = self._future_result_or_cancel(future_hotels, cancel_event) or []
        except Exception:
            for future in futures:
                future.cancel()
            raise

        print(f"📊 数据准备完成: attractions={len(attractions)}, hotels={len(hotels)}, weather_info={len(weather_info)}")
        return {
            "attractions": attractions,
            "weather_info": weather_info,
            "hotels": hotels,
        }

    def _generate_plan_node(self, state: PlannerState) -> Dict[str, Any]:
        """调用LangChain LLM生成规划JSON."""
        request = state["request"]
        cancel_event = state.get("cancel_event")
        attractions = state.get("attractions", [])
        weather_info = state.get("weather_info", [])
        hotels = state.get("hotels", [])

        self._check_cancelled(cancel_event)
        planner_query = self._build_planner_query(request, attractions, weather_info, hotels)
        planner_response = self._run_planner_llm(planner_query)
        self._check_cancelled(cancel_event)

        return {
            "planner_query": planner_query,
            "planner_response": planner_response,
        }

    def _parse_plan_node(self, state: PlannerState) -> Dict[str, Any]:
        """解析并归一化LLM输出为TripPlan."""
        request = state["request"]
        cancel_event = state.get("cancel_event")
        self._check_cancelled(cancel_event)

        trip_plan = self._parse_response(
            state.get("planner_response", ""),
            request,
            state.get("attractions", []),
            state.get("weather_info", []),
            state.get("hotels", []),
        )
        return {"trip_plan": trip_plan}

    def _run_planner_llm(self, planner_query: str) -> str:
        """通过LangChain ChatModel执行规划提示词."""
        try:
            from langchain_core.messages import HumanMessage, SystemMessage
        except ImportError as exc:
            raise RuntimeError(
                "缺少LangChain核心依赖,请在backend conda环境中安装: "
                "pip install langchain langchain-openai langgraph"
            ) from exc

        response = self.llm.invoke(
            [
                SystemMessage(content=PLANNER_AGENT_PROMPT),
                HumanMessage(content=planner_query),
            ]
        )
        content = getattr(response, "content", response)
        if isinstance(content, list):
            parts: List[str] = []
            for item in content:
                if isinstance(item, dict):
                    text = item.get("text") or item.get("content") or ""
                    if text:
                        parts.append(str(text))
                elif item is not None:
                    parts.append(str(item))
            return "\n".join(parts).strip()
        return str(content or "").strip()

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

            state = self.planner_graph.invoke(
                {
                    "request": request,
                    "cancel_event": cancel_event,
                }
            )
            trip_plan = state.get("trip_plan")
            if not isinstance(trip_plan, TripPlan):
                raise ValueError("LangGraph工作流未生成有效TripPlan")
            self._plan_cache.set(cache_key, trip_plan)

            print("✅ 旅行计划生成完成\n")
            return trip_plan

        except PlanningCancelledError:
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
            "local_meal_examples": self._meal_examples_for_prompt(request.city),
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
            "8. 每餐name必须是当地具体菜品或菜品组合,优先参考local_meal_examples,避免每天重复\n"
            "9. 不要输出Markdown代码块或JSON之外的说明文字\n"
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
        if text in {"早餐", "午餐", "晚餐", "早饭", "午饭", "晚饭", "breakfast", "lunch", "dinner"}:
            return True
        if any(token in text for token in ("breakfast", "lunch", "dinner")):
            return True
        generic_phrases = (
            "推荐",
            "当地美食",
            "本地美食",
            "特色美食",
            "本地风味",
            "地方风味",
            "附近餐厅",
            "餐厅推荐",
        )
        if len(text) <= 12 and any(token in text for token in generic_phrases):
            return True
        meal_words = ("早餐", "午餐", "晚餐", "早饭", "午饭", "晚饭")
        vague_modifiers = ("特色", "当地", "本地", "地方")
        return len(text) <= 8 and text.endswith(meal_words) and any(token in text for token in vague_modifiers)

    def _normalize_city_key(self, city: str) -> str:
        """将城市输入压缩成便于匹配美食目录的名称."""
        text = str(city or "").strip().replace(" ", "")
        suffixes = ("特别行政区", "自治区", "自治州", "地区", "省", "市", "州", "县", "区")
        changed = True
        while changed:
            changed = False
            for suffix in suffixes:
                if text.endswith(suffix) and len(text) > len(suffix):
                    text = text[: -len(suffix)]
                    changed = True
                    break
        return text

    def _fallback_meal_catalog(self, city: str) -> Dict[str, List[Dict[str, Any]]]:
        """未知城市时仍输出具体菜品名,避免退回占位餐饮."""
        city_name = self._normalize_city_key(city) or "当地"
        fallback = {
            "breakfast": [
                {"name": f"{city_name}招牌汤粉配现烤酥饼", "description": "优先选择本地老店的粉面或饼类早餐", "estimated_cost": 28},
                {"name": f"{city_name}早点拼盘", "description": "搭配当地常见点心、粥品或豆浆", "estimated_cost": 30},
                {"name": f"{city_name}手工面点配热饮", "description": "适合早晨轻量出发", "estimated_cost": 26},
            ],
            "lunch": [
                {"name": f"{city_name}招牌小炒套餐", "description": "选择景点附近本地菜馆,以地方家常菜为主", "estimated_cost": 68},
                {"name": f"{city_name}特色粉面套餐", "description": "适合午间快速用餐,减少绕路", "estimated_cost": 45},
                {"name": f"{city_name}地方蒸炖菜组合", "description": "口味更稳,适合多人共享", "estimated_cost": 75},
            ],
            "dinner": [
                {"name": f"{city_name}招牌热菜双拼", "description": "安排在商圈或住宿附近,选择当地招牌菜", "estimated_cost": 105},
                {"name": f"{city_name}风味火锅或砂锅", "description": "适合晚间慢用,也方便多人分享", "estimated_cost": 115},
                {"name": f"{city_name}夜市小吃组合", "description": "适合夜游后少量多样地体验城市风味", "estimated_cost": 85},
            ],
            "snack": [
                {"name": f"{city_name}街头小吃拼盘", "description": "适合下午或夜间穿插体验", "estimated_cost": 35},
            ],
        }
        return fallback

    def _get_city_meal_catalog(self, city: str) -> Dict[str, List[Dict[str, Any]]]:
        """获取城市特色餐饮目录,兼容“成都市”等输入."""
        city_key = self._normalize_city_key(city)
        if city_key in LOCAL_MEAL_CATALOGS:
            return LOCAL_MEAL_CATALOGS[city_key]
        for catalog_city, catalog in LOCAL_MEAL_CATALOGS.items():
            if city_key and (city_key in catalog_city or catalog_city in city_key):
                return catalog
        return self._fallback_meal_catalog(city)

    def _meal_examples_for_prompt(self, city: str) -> Dict[str, List[str]]:
        """给LLM提供当前城市的具体餐饮示例."""
        catalog = self._get_city_meal_catalog(city)
        return {
            meal_type: [item["name"] for item in catalog.get(meal_type, [])[:4]]
            for meal_type in ("breakfast", "lunch", "dinner")
        }

    def _default_meal(self, city: str, meal_type: str, day_index: int, description: str = "") -> Dict[str, Any]:
        """生成具体可展示的本地餐饮推荐."""
        city_catalog = self._get_city_meal_catalog(city)
        options = city_catalog.get(meal_type, [])
        if options:
            base = dict(options[day_index % len(options)])
        else:
            fallback = self._fallback_meal_catalog(city)
            base = dict(fallback.get(meal_type, fallback["lunch"])[day_index % len(fallback.get(meal_type, fallback["lunch"]))])
        if description and not self._is_generic_meal_text(description):
            base["description"] = description
        base["type"] = meal_type
        return base

    def _deduped_default_meal(
        self,
        city: str,
        meal_type: str,
        day_index: int,
        description: str,
        used_names: set,
    ) -> Dict[str, Any]:
        """从本地目录中选择一个尚未在本次计划里使用过的餐食."""
        catalog = self._get_city_meal_catalog(city)
        options = catalog.get(meal_type, [])
        attempts = max(len(options), 1) + 2
        for offset in range(attempts):
            meal = self._default_meal(city, meal_type, day_index + offset, description)
            if meal.get("name") not in used_names:
                return meal
        return self._default_meal(city, meal_type, day_index, description)

    def _finalize_meals(
        self,
        meals: List[Dict[str, Any]],
        city: str,
        day_index: int,
        used_names: Optional[set] = None,
    ) -> List[Dict[str, Any]]:
        """保证早中晚三餐具体、排序稳定且整份计划内尽量不重复."""
        used_names = used_names if used_names is not None else set()
        by_type: Dict[str, Dict[str, Any]] = {}
        snacks: List[Dict[str, Any]] = []

        for meal in meals:
            meal_type = self._normalize_meal_type(meal.get("type"))
            if meal_type in ("breakfast", "lunch", "dinner"):
                by_type.setdefault(meal_type, meal)
            elif meal_type == "snack":
                snacks.append(meal)

        finalized: List[Dict[str, Any]] = []
        local_names: set = set()
        for offset, meal_type in enumerate(("breakfast", "lunch", "dinner")):
            meal = dict(by_type.get(meal_type) or self._default_meal(city, meal_type, day_index + offset))
            name = str(meal.get("name") or "").strip()
            description = str(meal.get("description") or "")
            estimated_cost = self._safe_int(meal.get("estimated_cost"), 0)
            default_meal = self._default_meal(city, meal_type, day_index + offset)

            if self._is_generic_meal_text(name) or name in local_names or name in used_names:
                meal = self._deduped_default_meal(city, meal_type, day_index + offset, description, used_names | local_names)
                name = str(meal.get("name") or "").strip()
                estimated_cost = self._safe_int(meal.get("estimated_cost"), default_meal["estimated_cost"])
            else:
                meal["type"] = meal_type
                meal["name"] = name
                if not description or self._is_generic_meal_text(description):
                    meal["description"] = default_meal.get("description", "")
                if not estimated_cost:
                    meal["estimated_cost"] = default_meal.get("estimated_cost", 0)

            local_names.add(name)
            used_names.add(name)
            finalized.append(meal)

        for snack in snacks:
            name = str(snack.get("name") or "").strip()
            if self._is_generic_meal_text(name) or name in local_names or name in used_names:
                snack = self._deduped_default_meal(city, "snack", day_index, str(snack.get("description") or ""), used_names | local_names)
                name = str(snack.get("name") or "").strip()
            local_names.add(name)
            used_names.add(name)
            finalized.append(snack)

        return finalized

    def _normalize_meals(
        self,
        raw_meals: Any,
        city: str,
        day_index: int,
        used_names: Optional[set] = None,
    ) -> List[Dict[str, Any]]:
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
            return self._finalize_meals(normalized, city, day_index, used_names)

        if isinstance(raw_meals, dict):
            return self._finalize_meals([
                _build_meal("breakfast", raw_meals.get("breakfast") or raw_meals.get("早餐")),
                _build_meal("lunch", raw_meals.get("lunch") or raw_meals.get("午餐")),
                _build_meal("dinner", raw_meals.get("dinner") or raw_meals.get("晚餐")),
            ], city, day_index, used_names)

        return self._finalize_meals([
            _build_meal("breakfast", None),
            _build_meal("lunch", None),
            _build_meal("dinner", None),
        ], city, day_index, used_names)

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
        used_meal_names: set = set()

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
                    "meals": self._normalize_meals(raw_day.get("meals"), request.city, idx, used_meal_names),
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
        used_meal_names: set = set()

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
                    meals=[Meal(**meal) for meal in self._normalize_meals(None, request.city, i, used_meal_names)],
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
_trip_planner: Optional[LangGraphTripPlanner] = None


def get_trip_planner_agent() -> LangGraphTripPlanner:
    """获取旅行规划系统实例(单例模式)."""
    global _trip_planner
    if _trip_planner is None:
        _trip_planner = LangGraphTripPlanner()
    return _trip_planner
