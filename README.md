# 知识检索与向量服务

沈阳城市建设学院 AI 技术中台 - 知识检索与向量服务子模块。

## 开发环境

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
docker compose up -d postgres valkey
alembic upgrade head
uvicorn kb_service.main:app --reload
```

## 运行测试

```bash
pytest
```
