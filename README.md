# Classroom Platform

一个开源、可本地运行的课堂项目展示与运行平台 MVP：学生提交文件或 ZIP，教师审核发布，访客在网页中查看作品列表、作者、说明与截图，并触发在线运行。

## 快速开始

环境要求：**Python 3.12（固定 minor 版本，避免依赖冲突）**、uv。仓库通过 `.python-version` 与 `requires-python = ">=3.12,<3.13"` 同时约束解释器版本；依赖统一从清华 PyPI 源获取。

```bash
cd D:/CHR/teach/ClassroomPlatform
uv python install 3.12
UV_INDEX_URL=https://pypi.tuna.tsinghua.edu.cn/simple uv sync
uv run python scripts/seed.py
uv run uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

浏览器打开 `http://127.0.0.1:8000`。

演示账号：

- 教师：`teacher` / `teacher123`
- 学生：`student` / `student123`

种子脚本会导入自带 `examples/demo_project`（可独立运行）。如果同级工作区存在 `../Project/star-defender`，还会把 `lesson1_skeleton.py`、`lesson2_complete.py` 及 `assets/`、`font/` 导入为两个已发布样例项目。

## 已实现能力

| 阶段 | 本仓库实现 |
|---|---|
| 1 MVP | 登录、上传/ZIP 安全校验、对象存储、作品画廊、详情、教师审核、固定 Python+pygame 运行、截图、运行日志 |
| 2 自带环境 | `project.yaml` 清单、环境文件检测、构建任务记录、Dockerfile 建议、构建日志 |
| 3 安全运营 | 运行守卫（禁用网络/敏感路径）、ZIP 穿越与解压炸弹防护、输出截断、限时、审计日志、教师权限 |
| 4 扩展 | API 文档、预览类型插件注册表、保留期清理脚本、生产 Compose/Caddy 参考编排、端到端测试 |

## 目录结构

```
app/
  main.py          FastAPI 入口
  config.py        配置（可用 CP_* 环境变量覆盖）
  db.py            SQLAlchemy 引擎与会话
  models.py        用户/课程/项目/提交/运行/构建/审计模型
  security.py      本地会话与密码哈希
  storage.py       ZIP 安全解压、SHA-256、截图落盘
  manifest.py      project.yaml 与环境文件识别
  runner.py        后台运行/构建 worker
  routers/api.py   JSON API
  routers/web.py   HTML 页面
  templates/       页面模板
  static/          样式
runner/
  sitecustomize.py 子进程自动加载
  guard.py         运行守卫
examples/demo_project/  自带最小 pygame 示例
scripts/seed.py     种子数据
scripts/cleanup.py  保留期清理
tests/test_app.py   端到端测试
storage/            本地对象存储（运行时生成）
data/               SQLite 数据库（运行时生成）
```

## project.yaml 示例

```yaml
mode: platform        # platform=平台固定环境；self=项目自带环境
entry: main.py
preview: pygame       # log | pygame | static
description: 一个简单的 pygame 游戏
resources:
  memory_mb: 256
  timeout_seconds: 10
```

`self` 模式可配合 `requirements.txt`、`pyproject.toml`、`environment.yml`、`Pipfile`、`apt.txt`、`postBuild`、`start` 或 `Dockerfile`。平台会检测这些文件并生成构建建议；生产环境应交给 repo2docker/buildpacks 真正构建镜像。

## API

- `POST /api/login`、`POST /api/logout`、`GET /api/me`
- `POST /api/projects`（multipart：title/description/mode/preview/entry/file）
- `GET /api/projects`、`GET /api/projects/{id}`、`POST /api/projects/{id}/publish`
- `POST /api/projects/{id}/run`、`GET /api/runs/{id}`
- `POST /api/projects/{id}/build`、`GET /api/builds/{id}`
- `GET /api/audit`（教师）
- `GET /docs` 自动 API 文档

## 测试

```bash
uv run pytest -q
```

保留期清理（默认运行记录 30 天、构建记录 90 天）：

```bash
CP_RUN_RETENTION_DAYS=30 CP_BUILD_RETENTION_DAYS=90 uv run python scripts/cleanup.py
```

测试覆盖：健康检查、登录、提交、审核发布、画廊可见性、运行隔离（网络被阻断）、构建记录、审计日志、ZIP 路径穿越拒绝。

## 从 MVP 到生产的差距

当前版本刻意保持零外部依赖、可在 Windows/Linux 本地跑通，因此以下能力是**接缝而非完整实现**：

1. 认证是本地会话，生产应替换为 Keycloak/OIDC，并由 Caddy 统一 TLS。
2. 运行器是进程内守卫，不是真正安全边界；对外开放必须使用容器/gVisor/Firecracker，网络默认关闭。
3. 构建器只生成建议，不实际构建镜像；生产接入 repo2docker + rootless Buildah/Kaniko + 私有 registry。
4. 存储是本地目录；`app/storage.py` 是替换为 S3 兼容对象存储的接缝。
5. 队列是线程池；生产应换成 Redis/RabbitMQ + 独立 worker，并按课程限流。
6. 预览截图优先使用 ZIP 中的 `screenshot.png`/`preview.png`，否则写入占位图；生产应在沙箱内用无头浏览器或 Xvfb 自动抓帧。

`docker-compose.yml` 与 `Caddyfile.example` 给出生产编排参考，但当前环境没有 Docker，未做容器化验证。

## 许可

本项目代码以 MIT License 发布，可作为课程示例自由使用。相关开源组件许可：repo2docker BSD-3-Clause、Sandpack Apache-2.0、LiveCodes MIT、Judge0 GPL-3.0、INGInious AGPL-3.0。引入前请按学校要求核对许可边界。
