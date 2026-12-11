# 部署适配包 · v1

这个包用来把一个**已经在本地跑通**的 Flask 项目，改造成可以部署到「上线」平台的形态。包里只有两个文件：

- `check.py`：本地自检脚本，不联网、不装依赖
- `DEPLOY-KIT.md`：本文件，给 AI 读的改造规则

使用方法：

1. 把 `check.py` 复制到项目根目录
2. 把本文件放进项目根目录（或直接把下面这段提示词发给 AI）
3. 对 AI 说：

> 读 DEPLOY-KIT.md，按里面的规则改造这个项目。只做部署适配，不要改业务逻辑和页面样式。改完运行 `python check.py`，直到 ✗ 项清零。

4. 自己再跑一次 `python check.py`，确认没有 ✗ 再提交到 GitHub

---

## 给 AI 的任务说明

你的任务是**部署适配**，不是重构。严格遵守：

- 不改业务逻辑、路由含义、页面结构和样式
- 不升级依赖主版本，不更换框架
- 不删除任何现有功能
- 不重写前端，除非某条规则明确要求

## 硬性规则（不满足会部署失败）

### 1. 入口固定为根目录 `app.py`，变量名必须是 `app`

```python
app = Flask(__name__)
```

线上启动命令固定：`gunicorn app:app`。文件不能叫 `main.py`、`server.py`，变量不能叫 `application`。

### 2. 不能在模块顶层启动服务器

`app.run(...)` 放在 `if __name__ == "__main__":` 里可以；放在模块顶层会导致 gunicorn 导入时卡住：

```diff
+ if __name__ == "__main__":
+     app.run(host="127.0.0.1", port=5000, debug=True)
```

### 3. 必须提供 `/healthz`

```python
@app.get("/healthz")
def healthz():
    return "ok", 200
```

部署时会起一个临时实例，**12 秒内** `/healthz` 必须返回 200，否则部署失败。里面不要查数据库、不要调外部接口。

### 4. 必须有 `requirements.txt`

线上会执行 `pip install -r requirements.txt`，缺了它应用依赖装不上。`gunicorn` 不用写，平台自己装。

## 建议规则（能部署，但有风险）

### 5. 依赖锁定版本

```
flask==3.0.3
```

不锁也能装，但过一段时间重装可能装到不兼容的新版本。

### 6. 数据只能写 `DATA_DIR`

```python
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = Path(os.environ.get("DATA_DIR", BASE_DIR / "data"))
DATA_DIR.mkdir(parents=True, exist_ok=True)

DB_PATH = DATA_DIR / "database.json"
```

线上以 `ProtectSystem=strict` 运行，**代码目录是只读的**，也只有 `DATA_DIR` 可写。写 `open("database.json")` 这类相对路径会直接报权限错误；就算本地能写，部署后代码目录也会被整体替换。

### 7. `.gitignore` 忽略数据与虚拟环境

项目里还没有 `.gitignore` 就新建一个：

```
__pycache__/
*.pyc
.venv/
venv/
data/
.DS_Store
```

### 8. 目录结构

```
app.py
requirements.txt
templates/
static/
```

已经有自己的文件组织就保留，只要 `app.py` 在根目录、`render_template()` 用到的页面在 `templates/`。没有静态文件的项目不需要 `static/`。

### 9. 初始数据只能作种子，不能覆盖线上数据

代码目录每次部署都会被整体替换，只有 `DATA_DIR` 会保留。因此：

- 仓库里**不得提交** `*.db`、`*.sqlite`、`data/*.json` 等运行时数据
- 需要预置题库、词表这类初始内容时，放进 `seeds/` 目录，随代码更新
- 播种必须在 `DATA_DIR` 里**没有数据时**才执行，已有数据一律不动

```python
import json
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = Path(os.environ.get("DATA_DIR", BASE_DIR / "data"))
DATA_DIR.mkdir(parents=True, exist_ok=True)
DB_PATH = DATA_DIR / "database.json"
SEED_PATH = BASE_DIR / "seeds" / "questions.json"

def seed_if_empty():
    if DB_PATH.exists():
        return                      # 线上已有数据，绝不覆盖
    seed = json.loads(SEED_PATH.read_text(encoding="utf-8")) if SEED_PATH.exists() else []
    DB_PATH.write_text(json.dumps({"questions": seed}, ensure_ascii=False), encoding="utf-8")
```

需要给线上补充题库时，用“按 id 合并”而不是整份替换：

```python
def merge_seed():
    db = json.loads(DB_PATH.read_text(encoding="utf-8")) if DB_PATH.exists() else {"questions": []}
    known = {q["id"] for q in db["questions"]}
    seed = json.loads(SEED_PATH.read_text(encoding="utf-8"))
    db["questions"] += [q for q in seed if q["id"] not in known]
    DB_PATH.write_text(json.dumps(db, ensure_ascii=False), encoding="utf-8")
```

禁止的写法：

```python
shutil.copy("database.json", DATA_DIR / "database.json")   # 每次启动都覆盖线上数据
DB_PATH.write_text(SEED_PATH.read_text())                  # 无条件重写
```

### 10. 资源限制

线上是单进程 gunicorn（1 worker、8 threads），内存上限 512M，没有外网访问其他自建服务的通道。以下写法会跑不起来或很快被杀：

- 依赖常驻后台线程 / 定时任务进程
- 需要连本机其他服务（数据库、Redis 等）
- 一次性加载超大文件到内存

## 平台的实际部署流程

这是 `check.py` 的判断依据，也是排查部署失败时的对照：

1. 预检：slug 合法（小写字母、数字、连字符，3-27 位），仓库公开且分支存在
2. 拉取：`git clone --depth 1 --branch <branch>`（不支持 submodule、Git LFS 大文件）
3. 依赖：`pip install -r requirements.txt`，再装 gunicorn；超时 420 秒
4. 冒烟：`gunicorn app:app` 起临时实例，12 秒内 `/healthz` 返回 200
5. nginx：生成 `<slug>.<域名>` 的站点配置
6. 证书：certbot 自动签发
7. 切换：替换 `current` 软链并重启服务，启动后再次健康检查，失败自动回滚

## 禁止事项

- 不要引入 Docker、Procfile、任何部署脚本（如 `deploy.sh`），平台不执行它们
- 不要修改端口配置，端口由平台分配
- 不要添加 `.env`、密钥、数据库文件到仓库
- 不要为了让检查通过而伪造 `/healthz`（比如返回写死的内容但不经过路由）

## 完成标准

```
$ python check.py
部署前自检：/path/to/project

✓ 硬性 1  根目录存在 app.py
...
✗ 硬性 3  提供 /healthz 健康检查
        未找到 /healthz 路由：部署会因健康检查超时（12 秒）失败

⚠ 建议 1  requirements.txt 依赖锁定版本
        未锁定版本，换时间重装可能装到不兼容的新版本：flask
```

- `✗` 必须清零，否则部署一定失败
- `⚠` 不阻断提交，但建议处理

## 改动清单（让 AI 最后输出）

完成后请列出：

1. 改了哪些文件
2. 每条规则对应的改动位置
3. `python check.py` 的最终输出
