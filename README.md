# HelloAgents 智能旅行助手

这是一个基于 HelloAgents、FastAPI、Vue 3 和高德地图服务构建的智能旅行规划项目。用户在首页输入目的城市、日期、交通方式、住宿偏好和旅行偏好后，系统会自动获取景点、天气、酒店等上下文数据，并生成可展示、可编辑、可导出的多日旅行计划。

## 功能特性

- AI 行程生成：使用现有的agent开发框架生成结构化旅行计划。
- 城市校验：提交前调用高德行政区划接口校验城市名，避免错别字城市继续进入规划流程。
- 可取消生成：生成过程中可点击“取消生成”，前端会中断当前请求并允许用户立即修改城市后重新提交。
- 地图与 POI：后端优先使用高德 REST 接口获取 POI、天气、路线和地理编码，MCP 只作为必要兜底。
- 数据兜底：景点、酒店、餐饮、预算等字段会在后端做归一化和补全，减少前端空数据。
- 动态前端：首页和结果页使用轮换旅行背景图、玻璃质感表单、预算进度、酒店与餐饮卡片、精选景点视觉区。
- 导出能力：结果页支持导出图片和 PDF。

## 技术栈

后端：

- Python 3.10+
- FastAPI
- HelloAgents
- 高德地图 REST API 与 amap-mcp-server
- Pydantic / pydantic-settings

前端：

- Vue 3
- TypeScript
- Vite
- Ant Design Vue
- Axios
- 高德地图 JavaScript API

## 项目结构

```text
helloagents-trip-planner/
├── backend/
│   ├── app/
│   │   ├── agents/              # 旅行规划 Agent 编排
│   │   ├── api/                 # FastAPI 应用与路由
│   │   ├── models/              # Pydantic 数据模型
│   │   └── services/            # 高德、LLM、缓存等服务
│   ├── requirements.txt
│   └── run.py
├── frontend/
│   ├── src/
│   │   ├── assets/backgrounds/  # 本地动态背景图
│   │   ├── components/          # 公共组件
│   │   ├── services/            # API 客户端
│   │   ├── types/               # TypeScript 类型
│   │   └── views/               # 首页与结果页
│   ├── package.json
│   └── vite.config.ts
└── README.md
```

## 环境变量



后端在 `backend/.env` 中配置：

```env
AMAP_API_KEY=你的高德Web服务API Key
LLM_API_KEY=你的LLM API Key
LLM_BASE_URL=https://api.openai.com/v1
LLM_MODEL_ID=gpt-4o-mini

# 可选：用于景点图片搜索
UNSPLASH_ACCESS_KEY=
UNSPLASH_SECRET_KEY=

# 默认关闭 POI 的 MCP 兜底，减少频繁连接/断开
AMAP_POI_ENABLE_MCP_FALLBACK=false
```

前端在 `frontend/.env` 中配置：

```env
VITE_API_BASE_URL=http://localhost:8000
VITE_AMAP_WEB_JS_KEY=你的高德Web端JS API Key

# 如果高德 JS API Key 开启了安全密钥校验，则需要配置
VITE_AMAP_SECURITY_CODE=
```

## 启动项目

安装并启动后端：

```bash
cd backend
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
python run.py
```

也可以直接使用：

```bash
uvicorn app.api.main:app --reload --host 0.0.0.0 --port 8000
```

安装并启动前端：

```bash
cd frontend
npm install
npm run dev
```

访问：

```text
http://localhost:5173
```

## 主要接口

- `POST /api/trip/plan`：生成旅行计划，支持客户端断开后取消后续流程。
- `GET /api/map/city/validate?city=成都`：校验城市是否可用。
- `GET /api/map/poi`：搜索 POI。
- `GET /api/map/weather`：查询天气。
- `POST /api/map/route`：规划路线。
- `GET /api/poi/photo`：获取景点图片。

后端文档地址：

```text
http://localhost:8000/docs
```

## 验证命令

后端：

```bash
python -m compileall backend\app
```

前端：

```bash
cd frontend
npx vue-tsc --noEmit
npx vite build
```



