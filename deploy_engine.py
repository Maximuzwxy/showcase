"""真实部署执行器：由 root 权限的 deploy_worker 调用。

每一步都直接操作服务器：建账号、拉代码、装依赖、起服务、配 nginx、签证书。
所有日志写入 deployments.json，Web 端只读。
"""
import fcntl
import json
import os
import pathlib
import re
import shutil
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
from datetime import datetime

APP_ROOT = pathlib.Path(os.environ.get("SHOWCASE_ROOT", "/var/www/showcase"))
DATA_DIR = pathlib.Path(os.environ.get("DATA_DIR", APP_ROOT / "data"))
APPS_ROOT = pathlib.Path(os.environ.get("SHOWCASE_APPS", "/srv/showcase-apps"))
DOMAIN = os.environ.get("SHOWCASE_DOMAIN", "culiubj.cn")
PYTHON = os.environ.get("SHOWCASE_PYTHON", "/usr/bin/python3")
NGINX_AVAILABLE = pathlib.Path("/etc/nginx/sites-available")
NGINX_ENABLED = pathlib.Path("/etc/nginx/sites-enabled")
SYSTEMD_DIR = pathlib.Path("/etc/systemd/system")
LOCK_FILE = DATA_DIR / ".deployments.lock"
WEB_UID, WEB_GID = 33, 33

STEPS = ["preflight", "clone", "install", "smoke", "nginx", "tls", "switch"]
KEEP_RELEASES = 3


def now():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _lock():
    LOCK_FILE.parent.mkdir(parents=True, exist_ok=True)
    fh = open(LOCK_FILE, "a+")
    fcntl.flock(fh, fcntl.LOCK_EX)
    return fh


def read_deployments():
    fh = _lock()
    try:
        path = DATA_DIR / "deployments.json"
        return json.loads(path.read_text()) if path.exists() else []
    finally:
        fh.close()


def write_deployments(items):
    path = DATA_DIR / "deployments.json"
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(items, ensure_ascii=False, indent=2))
    if os.geteuid() == 0:
        os.chown(tmp, WEB_UID, WEB_GID)
    os.replace(tmp, path)


def update(dep_id, fn):
    items = read_deployments()
    dep = next((d for d in items if d["id"] == dep_id), None)
    if dep:
        fn(dep, items)
        write_deployments(items)
    return dep


def write_projects(items):
    path = DATA_DIR / "projects.json"
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(items, ensure_ascii=False, indent=2))
    if os.geteuid() == 0:
        os.chown(tmp, WEB_UID, WEB_GID)
    os.replace(tmp, path)


def save_state(dep, project):
    """把内存里的部署记录与项目状态落盘，Web 端靠它实时刷新"""
    items = read_deployments()
    for index, item in enumerate(items):
        if item["id"] == dep["id"]:
            items[index] = dep
    write_deployments(items)

    projects = json.loads((DATA_DIR / "projects.json").read_text())
    for index, item in enumerate(projects):
        if item["id"] == project["id"]:
            for key in ("status", "port", "runner", "last_commit", "updated_at"):
                if key in project:
                    projects[index][key] = project[key]
    write_projects(projects)


def log(dep, key=None, level="info", text=None, **params):
    entry = {"time": datetime.now().strftime("%H:%M:%S"), "level": level}
    if key:
        entry["key"] = key
        entry["params"] = params
    else:
        entry["text"] = text or ""
    dep["logs"].append(entry)


def run(cmd, timeout=120, cwd=None, user=None, env=None):
    """执行命令，返回 (ok, stdout+stderr)"""
    if user:
        cmd = ["runuser", "-u", user, "--"] + cmd
    merged = {**os.environ, **(env or {})}
    try:
        result = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True,
                                timeout=timeout, env=merged)
    except subprocess.TimeoutExpired:
        return False, f"timeout after {timeout}s"
    except FileNotFoundError as exc:
        return False, str(exc)
    output = (result.stdout + result.stderr).strip()
    return result.returncode == 0, output[-1500:]


def service_name(slug):
    return f"showcase-app-{slug}"


def ensure_user(dep, user):
    ok, _ = run(["id", "-u", user])
    if ok:
        return True
    ok, out = run(["useradd", "-r", "-s", "/usr/sbin/nologin", "-M", user])
    log(dep, "deploy.log.user_ready" if ok else None, level="ok" if ok else "error",
        text=f"运行账号 {user} 已就绪" if ok else f"创建账号失败：{out}", user=user)
    return ok


MIRROR = os.environ.get("GITHUB_MIRROR", "").strip()


def mirrored(url):
    return MIRROR.rstrip("/") + "/" + url if MIRROR else None


def git_ls_remote(repo, branch, attempts=1):
    out = ""
    for index in range(attempts):
        ok, out = run(["git", "ls-remote", "--heads", repo, branch], timeout=60,
                      env={"GIT_TERMINAL_PROMPT": "0"})
        if ok and out:
            return True, out
        if index + 1 < attempts:
            time.sleep(2)
    return False, out


def git_clone(dep, repo, branch, dest, attempts=2):
    """国内服务器访问 GitHub 不稳定，失败会重试，可选走镜像（仍需 commit 一致）"""
    sources = [repo]
    mirror = mirrored(repo)
    if mirror:
        sources.append(mirror)
    out = ""
    for source in sources:
        for index in range(attempts):
            shutil.rmtree(dest, ignore_errors=True)
            if index:
                log(dep, level="info", text=f"拉取重试 {index + 1}/{attempts}…")
            ok, out = run(["git", "clone", "--depth", "1", "--branch", branch,
                           source, str(dest)], timeout=120,
                          env={"GIT_TERMINAL_PROMPT": "0"})
            if ok:
                return True, out
    return False, out


def health(port):
    url = f"http://127.0.0.1:{port}/healthz"
    try:
        with urllib.request.urlopen(url, timeout=3) as resp:
            return resp.status == 200
    except (urllib.error.URLError, TimeoutError, ConnectionError):
        return False


def wait_health(port, seconds=12):
    deadline = time.time() + seconds
    while time.time() < deadline:
        if health(port):
            return True
        time.sleep(0.5)
    return False


def write_nginx(slug, port):
    conf = f"""# managed by showcase
server {{
    listen 80;
    server_name {slug}.{DOMAIN};

    client_max_body_size 20m;

    location / {{
        proxy_pass http://127.0.0.1:{port};
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_read_timeout 300s;
        proxy_buffering off;
    }}
}}
"""
    target = NGINX_AVAILABLE / f"{service_name(slug)}.conf"
    target.write_text(conf)
    link = NGINX_ENABLED / f"{service_name(slug)}.conf"
    if link.exists() or link.is_symlink():
        link.unlink()
    link.symlink_to(target)


def cert_valid(domain, min_days=30):
    """证书存在且剩余有效期超过 min_days 天"""
    cert = pathlib.Path(f"/etc/letsencrypt/live/{domain}/cert.pem")
    if not cert.exists():
        return False
    ok, _ = run(["openssl", "x509", "-in", str(cert), "-noout",
                 "-checkend", str(min_days * 86400)], timeout=15)
    return ok


def write_unit(slug, user, port, release):
    unit = f"""[Unit]
Description=showcase app {slug}
After=network.target

[Service]
Type=simple
User={user}
Group={user}
WorkingDirectory={release}
Environment=DATA_DIR={APPS_ROOT / slug / 'data'}
Environment=PORT={port}
Environment=PYTHONUNBUFFERED=1
ExecStart={APPS_ROOT / slug / 'venv' / 'bin' / 'gunicorn'} --workers 1 --threads 8 --bind 127.0.0.1:{port} --access-logfile - --error-logfile - app:app
Restart=on-failure
RestartSec=3
NoNewPrivileges=true
PrivateTmp=true
ProtectSystem=strict
ProtectHome=true
ReadWritePaths={APPS_ROOT / slug / 'data'}
MemoryMax=512M

[Install]
WantedBy=multi-user.target
"""
    (SYSTEMD_DIR / f"{service_name(slug)}.service").write_text(unit)


def fail(dep, step, message, project):
    log(dep, level="error", text=message)
    dep["status"] = "failed"
    dep["current"] = step
    dep["finished_at"] = now()
    project["status"] = "failed"
    project["updated_at"] = now()
    save_state(dep, project)


def execute(dep, project):
    slug = project["slug"]
    user = project.get("runner") or "app_" + slug.replace("-", "_")
    port = int(project.get("port") or 5200)
    repo = project["repo_url"]
    branch = project.get("branch") or "main"
    base = APPS_ROOT / slug

    def step(name, index):
        dep["current"] = name
        dep["progress"] = int(index / len(STEPS) * 100)
        save_state(dep, project)

    def emit(key=None, level="info", text=None, **params):
        log(dep, key, level=level, text=text, **params)
        save_state(dep, project)

    # 1. 预检
    step("preflight", 0)
    if not re.fullmatch(r"[a-z][a-z0-9-]{2,26}", slug):
        fail(dep, "preflight", f"slug 不合法：{slug}（只允许小写字母、数字、连字符，3-27 位）", project)
        return
    emit("deploy.log.preflight")
    ok, out = git_ls_remote(repo, branch)
    if not ok or not out:
        fail(dep, "preflight", f"无法连接 GitHub（超时 60 秒），请稍后重试：{repo}", project)
        return
    sha = out.split()[0][:8]
    emit("deploy.log.preflight_ok", level="ok")

    # 2. 拉取
    step("clone", 1)
    (base / "releases").mkdir(parents=True, exist_ok=True)
    (base / "data").mkdir(parents=True, exist_ok=True)
    release = base / "releases" / datetime.now().strftime("%Y%m%d%H%M%S")
    ok, out = git_clone(dep, repo, branch, release)
    if not ok:
        fail(dep, "clone", f"拉取失败：{out}", project)
        return
    ok, head = run(["git", "-C", str(release), "rev-parse", "HEAD"], timeout=30)
    if ok and not head.startswith(sha):
        fail(dep, "clone", f"拉取的 commit ({head[:8]}) 与预检 ({sha}) 不一致，已中止", project)
        return
    run(["chown", "-R", f"{user}:{user}", str(release)])
    emit("deploy.log.clone_ok", level="ok", sha=sha)

    # 3. 依赖
    step("install", 2)
    if not ensure_user(dep, user):
        fail(dep, "install", "创建运行账号失败", project)
        return
    venv = base / "venv"
    if not (venv / "bin" / "python").exists():
        ok, out = run([PYTHON, "-m", "venv", str(venv)], timeout=180)
        if not ok:
            fail(dep, "install", f"创建虚拟环境失败：{out}", project)
            return
    run(["chown", "-R", f"{user}:{user}", str(venv)])
    req = release / "requirements.txt"
    if req.exists():
        ok, out = run([str(venv / "bin" / "pip"), "install", "-q", "-r", str(req)],
                      timeout=420, user=user, cwd="/tmp")
        if not ok:
            fail(dep, "install", f"依赖安装失败：{out}", project)
            return
    ok, out = run([str(venv / "bin" / "pip"), "install", "-q", "gunicorn"],
                  timeout=300, user=user, cwd="/tmp")
    if not ok:
        fail(dep, "install", f"安装 gunicorn 失败：{out}", project)
        return
    emit("deploy.log.install_ok", level="ok", n=1)

    # 数据目录权限
    data_dir = base / "data"
    run(["chown", "-R", f"{user}:{user}", str(data_dir)])
    os.chmod(data_dir, 0o750)

    # 4. 冒烟测试：临时起一个实例，验证 /healthz
    step("smoke", 3)
    # pid / 日志放到 /tmp，运行账号对项目目录没有写权限
    pidfile = pathlib.Path(f"/tmp/showcase-smoke-{slug}.pid")
    errlog = pathlib.Path(f"/tmp/showcase-smoke-{slug}.log")
    for path in (pidfile, errlog):
        path.unlink(missing_ok=True)
    # 冒烟用临时数据目录：应用启动时写数据不会落到线上 DATA_DIR
    smoke_data = pathlib.Path(tempfile.mkdtemp(prefix=f"showcase-smoke-{slug}-"))
    run(["chown", "-R", f"{user}:{user}", str(smoke_data)])
    os.chmod(smoke_data, 0o750)
    ok, out = run([str(venv / "bin" / "gunicorn"), "--chdir", str(release),
                   "--bind", f"127.0.0.1:{port}", "--daemon",
                   "--pid", str(pidfile), "--error-logfile", str(errlog),
                   "--capture-output", "app:app"], timeout=60, user=user, cwd="/tmp",
                  env={"DATA_DIR": str(smoke_data), "PORT": str(port)})
    healthy = ok and wait_health(port)
    if pidfile.exists():
        try:
            os.kill(int(pidfile.read_text().strip()), 15)
        except (ValueError, ProcessLookupError):
            pass
        pidfile.unlink(missing_ok=True)
    shutil.rmtree(smoke_data, ignore_errors=True)
    if not healthy:
        detail = errlog.read_text()[-800:] if errlog.exists() else out
        errlog.unlink(missing_ok=True)
        fail(dep, "smoke", f"健康检查失败（127.0.0.1:{port}/healthz）：{detail}", project)
        return
    errlog.unlink(missing_ok=True)
    emit("deploy.log.smoke_ok", level="ok", ms=800)

    # 5. nginx：配置已存在则跳过（certbot 会在其中追加 443 配置）
    step("nginx", 4)
    conf_path = NGINX_AVAILABLE / f"{service_name(slug)}.conf"
    existing = conf_path.read_text() if conf_path.exists() else ""
    if "managed by showcase" in existing:
        emit("deploy.log.nginx_skip", level="ok")
    else:
        write_nginx(slug, port)
        ok, out = run(["nginx", "-t"], timeout=30)
        if not ok:
            fail(dep, "nginx", f"nginx 配置检查失败：{out}", project)
            return
        ok, out = run(["systemctl", "reload", "nginx"], timeout=30)
        if not ok:
            fail(dep, "nginx", f"nginx 重载失败：{out}", project)
            return
        emit("deploy.log.nginx_ok", level="ok")

    # 6. 证书：已签发且仍有效则跳过
    step("tls", 5)
    domain = f"{slug}.{DOMAIN}"
    conf_text = conf_path.read_text() if conf_path.exists() else ""
    if cert_valid(domain) and "listen 443" in conf_text:
        emit("deploy.log.tls_skip", level="ok")
    else:
        ok, out = run(["certbot", "--nginx", "-d", domain,
                       "--non-interactive", "--agree-tos", "--register-unsafely-without-email",
                       "--redirect", "--keep-until-expiring"], timeout=180)
        if not ok:
            fail(dep, "tls", f"证书签发失败：{out}", project)
            return
        emit("deploy.log.tls_ok", level="ok")

    # 7. 切换
    step("switch", 6)
    current = base / "current"
    previous = current.resolve() if current.is_symlink() else None
    tmp_link = base / "current.new"
    if tmp_link.exists() or tmp_link.is_symlink():
        tmp_link.unlink()
    tmp_link.symlink_to(release)
    os.replace(tmp_link, current)
    write_unit(slug, user, port, current)
    run(["systemctl", "daemon-reload"], timeout=30)
    ok, out = run(["systemctl", "enable", service_name(slug)], timeout=30)
    run(["systemctl", "restart", service_name(slug)], timeout=60)
    if not wait_health(port, 15):
        if previous:
            tmp = base / "current.rollback"
            if tmp.exists() or tmp.is_symlink():
                tmp.unlink()
            tmp.symlink_to(previous)
            os.replace(tmp, current)
            run(["systemctl", "restart", service_name(slug)], timeout=60)
            fail(dep, "switch", f"启动后健康检查失败，已回滚到上一版本 {previous.name}", project)
        else:
            run(["systemctl", "stop", service_name(slug)], timeout=30)
            fail(dep, "switch", "启动后健康检查失败，未保留站点", project)
        return
    emit("deploy.log.switch_ok", level="ok")

    # 清理旧版本
    releases = sorted((base / "releases").iterdir(), key=lambda p: p.name)
    for old in releases[:-KEEP_RELEASES]:
        shutil.rmtree(old, ignore_errors=True)

    dep["status"] = "success"
    dep["progress"] = 100
    dep["finished_at"] = now()
    log(dep, "deploy.log.done", level="ok")
    project["status"] = "online"
    project["port"] = port
    project["runner"] = user
    project["last_commit"] = sha
    project["updated_at"] = now()
    save_state(dep, project)
