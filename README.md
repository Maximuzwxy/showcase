# 作品集门户（showcase）

学生成果展示平台的根站，线上地址 <https://culiubj.cn>。

## 它做什么

- 展示学生项目：首页 6 宫格（对应后台推荐位 6 个槽）、最新更新、全部作品、搜索、项目详情、点赞与留言。
- 账号体系：开发者建项目并部署，管理员审核、上下线、配置推荐位、管理账号。
- 部署引擎：从公开 GitHub 仓库拉取学生项目，建独立账号、装依赖、起 systemd 服务、配 nginx 与证书。

## 本地运行

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python app.py
```

打开 <http://127.0.0.1:5000>。首次启动 `data/` 为空时会自动生成种子数据：

- 管理员 `admin` / `admin123`
- 开发者 `student` / `student123`

## 目录

```
app.py              Flask 入口（门户前台、开发者视图、管理台）
deploy_engine.py    学生项目的部署执行器
deploy_worker.py    轮询部署队列的 worker（线上以 root 运行）
templates/          页面模板
static/             app.js、style.css
docs/DEPLOY.md      本门户自身的部署说明（数据隔离、备份、上线）
data/               运行时数据（json + uploads），不入库
```

## 数据与代码隔离

`data/`（含 `data/uploads/`）是唯一的运行时数据目录，已被 `.gitignore` 排除；线上通过 `DATA_DIR` 指向代码目录之外的位置。更新代码不会触碰数据。

## 文档

- [REQUIREMENTS.md](REQUIREMENTS.md)：需求与当前实现的基线
- [docs/DEPLOY.md](docs/DEPLOY.md)：本门户自身的部署说明（数据隔离、备份、上线、回滚）
