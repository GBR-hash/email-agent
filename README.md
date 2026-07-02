# Email Agent - 邮件助手

基于 LangChain + LangGraph 的 AI 邮件管理助手，支持邮件对话、智能回复等。

## 公网地址

🔗 https://101.37.118.247/email/

## 技术栈

| 层级 | 技术 |
|------|------|
| 后端 | Python FastAPI + LangChain + LangGraph |
| 前端 | 纯 HTML + Tailwind CSS (CDN) |
| 数据库 | MySQL (lc-db) |
| AI | DeepSeek API |

## 本地部署

### 环境要求

- Python 3.12+
- MySQL 8.0+

### 1. 克隆项目

```bash
git clone https://github.com/GBR-hash/email-agent.git
cd email-agent
```

### 2. 后端配置

```bash
# 创建虚拟环境
python -m venv venv
source venv/bin/activate

# 安装依赖
uv sync

# 配置环境变量
cp .env.example .env
# 编辑 .env 填入 DeepSeek API Key 和数据库密码
```

### 3. 数据库初始化

```sql
CREATE DATABASE IF NOT EXISTS lc_db CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;
-- 启动后自动建表，或手动执行 models/session.py 中的 init_db()
```

### 4. 启动

```bash
uvicorn email_app.main:app --host 0.0.0.0 --port 8001
```

访问 http://localhost:8001/docs 查看 API 文档。

### 5. 前端

前端为纯静态 HTML，放在 `static/index.html`，可直接用浏览器打开或任意 HTTP 服务器托管。

## 生产部署

```bash
# 服务管理 (systemd)
sudo systemctl start email-app

# Nginx 配置
# /email/     → 前端静态文件
# /email/api/ → proxy_pass :8001 (需关闭代理缓冲以支持 SSE 流式)
```

## 项目结构

```
email_app/
├── main.py                  # FastAPI 入口
├── agent/
│   └── init_agent.py        # Agent 初始化 & SSE 流式生成
├── api/
│   └── v1/
│       ├── chat.py           # 聊天接口
│       └── sessions.py       # 会话管理
├── models/
│   ├── session.py            # 会话数据模型
│   └── schemas.py            # Pydantic 请求/响应模型
└── static/
    └── index.html            # 前端页面
```
