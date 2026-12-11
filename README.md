# 作品集门户（showcase）

学生成果展示平台的根站，线上地址 <https://culiubj.cn>。

## 它做什么

- 展示学生项目：首页 6 宫格（对应后台推荐位 6 个槽）、最新更新、全部作品、搜索、项目详情、点赞与留言。
- 账号体系：开发者建项目并部署，管理员审核、上下线、配置推荐位、管理账号。
- 部署引擎：从公开 GitHub 仓库拉取学生项目，建独立账号、装依赖、起 systemd 服务、配 nginx 与证书。
- 学生项目的数据统一用 JSON 文件存放（`DATA_DIR` 下），平台不提供数据库服务。

## 部署的两段检查

- **本地：`deploy-kit/`** —— 项目方按 `DEPLOY-KIT.md` 改造代码，再跑 `check.py` 自检。只检查代码写法是否符合部署规范，不联网、不装依赖，看不到仓库是否公开、依赖能否装上、域名和证书是否正常。
- **线上：`deploy_worker.py` + `deploy_engine.py`** —— 真正执行部署时才暴露环境问题：拉仓库、装依赖、应用启动与 `/healthz`、内存限制、证书签发。

## 目录

```
app.py              Flask 入口（前台、开发者视图、管理台）
deploy_engine.py    学生项目的部署执行器
deploy_worker.py    部署队列 worker（线上以 root 运行）
templates/ static/  页面模板与静态资源
data/               运行时数据（json + uploads），不入库
deploy-kit/         项目方的自查工具（改造规则 + 自检脚本）
```

`data/`（含 `data/uploads/`）是唯一的运行时数据目录，线上通过 `DATA_DIR` 指向代码目录之外，更新代码不会触碰数据。

## 文档

- [REQUIREMENTS.md](REQUIREMENTS.md)：需求与当前实现的基线
- [DEPLOY.md](DEPLOY.md)：门户自身的部署与运维
- [deploy-kit/DEPLOY-KIT.md](deploy-kit/DEPLOY-KIT.md)：学生项目部署规范与改造指引
