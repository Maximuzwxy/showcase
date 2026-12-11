import json
import math
import os
import re
import threading
import time
import uuid
import zipfile
from datetime import datetime
from functools import wraps
from pathlib import Path

from flask import (Flask, Response, abort, flash, g, jsonify, redirect,
                   render_template, request, send_file, send_from_directory,
                   session, url_for)
from werkzeug.security import check_password_hash, generate_password_hash

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = Path(os.environ.get("DATA_DIR", BASE_DIR / "data"))
DATA_KEYS = ("users", "projects", "deployments", "messages", "settings")
LEGACY_DB_PATH = BASE_DIR / "database.json"
UPLOAD_DIR = DATA_DIR / "uploads"
KIT_ZIP = DATA_DIR / "deploy-kit.zip"

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "showcase-dev-secret-change-in-production")
app.config["MAX_CONTENT_LENGTH"] = 4 * 1024 * 1024


@app.route("/static/uploads/<path:filename>")
def uploaded_file(filename):
    # 线上由 nginx 直接 alias 到数据目录，这里是本机开发时的兜底
    return send_from_directory(UPLOAD_DIR, filename)

_db_lock = threading.RLock()
SLUG_RE = re.compile(r"^[a-z0-9-]{3,20}$")
RESERVED_SLUGS = {"www", "api", "admin", "mail", "demo", "daniel", "solar", "social", "static", "login"}

DEPLOY_STEPS = ["preflight", "clone", "install", "smoke", "nginx", "tls", "switch"]

I18N = {
    "zh": {
        "site.name": "作品集",
        "site.sub": "PORTFOLIO",
        "site.footer": "作品集 · 学生作品集合",
        "site.footer_note": "各项目由学生独立开发与维护",
        "nav.featured": "推荐",
        "nav.all": "全部",
        "nav.login": "开发者登录",
        "nav.logout": "退出",
        "nav.dev": "我的项目",
        "nav.admin": "管理后台",
        "nav.site": "返回前台",
        "nav.lang": "EN",
        "nav.password": "我的",
        "hero.eyebrow": "2026 秋季学期 · 学生作品",
        "hero.title1": "把课堂作业",
        "hero.title2": "变成能访问的产品",
        "hero.lede": "每个项目都是独立部署的应用，有自己的域名、数据库和账号。点开就能用，进去后按提示单独注册。",
        "hero.projects": "在线项目",
        "hero.authors": "学生作者",
        "hero.weekly": "持续更新",
        "section.featured": "编辑推荐",
        "section.featured_note": "由管理员挑选，每周更新",
        "section.all": "全部项目",
        "section.all_note": "{n} 个项目 · 按更新时间排序",
        "home.latest": "最新更新",
        "home.latest_note": "{n} 个作品 · 按最近更新排序",
        "home.all": "全部作品",
        "projects.title": "全部作品",
        "projects.count": "共 {n} 个作品",
        "theme.label": "风格",
        "theme.store": "A",
        "theme.brutal": "B",
        "common.search": "搜索作品",
        "common.visit": "访问 →",
        "common.empty": "暂无项目",
        "common.search_empty": "没有找到匹配的项目",
        "common.back": "← 返回全部项目",
        "common.cancel": "取消",
        "project.by": "作者",
        "project.updated": "更新于",
        "project.repo": "代码仓库",
        "project.features": "功能说明",
        "project.changelog": "版本更新",
        "project.views": "浏览",
        "project.message_action": "给开发者留言",
        "project.message_title": "收到的留言",
        "project.message_name": "称呼（可留空）",
        "project.message_body": "想对开发者说的话…",
        "project.message_send": "发送",
        "project.message_note": "留言仅开发者本人可见",
        "project.message_done": "已发送，只有开发者能看到。",
        "project.message_empty": "还没有留言。",
        "project.message_required": "留言内容不能为空。",
        "project.message_anon": "访客",
        "project.likes": "点赞",
        "project.like_action": "点赞",
        "project.liked": "已赞",
        "project.enter_note": "进入项目后需在该站单独注册，平台账号不通用。",
        "project.soon": "即将上线",
        "project.soon_note": "审核已通过，部署完成后即可访问。",
        "project.preview_note": "该作品当前未公开，仅作者与管理员可见。",
        "pager.prev": "上一页",
        "pager.next": "下一页",
        "auth.title": "登录",
        "auth.subtitle": "开发者与管理员入口",
        "auth.username": "ID",
        "auth.password": "密码",
        "auth.submit": "登录",
        "auth.error": "ID 或密码错误",
        "auth.disabled": "该账号已停用",
        "auth.need_login": "请先登录",
        "account.title": "我的",
        "account.id": "ID",
        "account.nickname": "昵称",
        "account.save": "保存",
        "account.nickname_saved": "昵称已更新。",
        "account.nickname_invalid": "昵称长度需在 1–20 个字符之间。",
        "account.change_password": "修改密码",
        "account.old": "当前密码",
        "account.new": "新密码",
        "account.confirm": "确认新密码",
        "account.submit": "保存新密码",
        "account.saved": "密码已更新，下次登录请使用新密码。",
        "account.wrong": "当前密码不正确。",
        "account.short": "新密码至少 6 位。",
        "account.mismatch": "两次输入的新密码不一致。",
        "dev.title": "我的项目",
        "dev.new": "新建项目",
        "dev.new_hint": "仓库需符合部署规范：根目录有 app.py、requirements.txt 和 /healthz；数据统一用 JSON 文件。",
        "dev.slug": "slug",
        "dev.slug_hint": "小写字母、数字与连字符，3–20 位，将作为子域名",
        "dev.name": "项目名称",
        "dev.summary": "一句话简介",
        "dev.description": "详细介绍",
        "dev.cover": "封面图",
        "dev.cover_hint": "留空使用默认封面，建议 16:10 比例的图片",
        "dev.repo": "GitHub 公开仓库地址",
        "dev.branch": "分支",
        "dev.manual": "手动部署",
        "dev.manual_note": "该项目由管理员手动部署，不接入 GitHub 自动发布。",
        "dev.manual_no_deploy": "手动部署的项目无法从平台重新部署。",
        "dev.create": "提交审核",
        "dev.status": "状态",
        "dev.deploy": "开始部署",
        "dev.redeploy": "更新部署",
        "dev.deploying": "部署中…",
        "dev.deploy_busy": "该项目已有正在进行的部署，请等待完成。",
        "dev.detail": "项目详情",
        "dev.edit": "编辑",
        "dev.edit_title": "编辑项目",
        "dev.edit_hint": "保存后立即生效，重新部署后才会同步到线上站点。",
        "dev.saved": "已保存。",
        "dev.slug_locked": "项目上线后 slug 不可修改。",
        "dev.no_project": "还没有项目，先新建一个吧。",
        "dev.created": "已提交，等待管理员审核。",
        "dev.slug_taken": "该 slug 已被占用。",
        "dev.slug_invalid": "slug 只能是小写字母、数字与连字符，长度 3–20。",
        "dev.need_repo": "请填写 GitHub 仓库地址。",
        "dev.need_title": "请填写项目名称。",
        "dev.deploy_started": "部署任务已开始。",
        "dev.only_approved": "项目审核通过后才能部署。",
        "dev.view_site": "访问站点",
        "dev.never": "尚未部署",
        "dev.cover_bad": "封面只支持 png / jpg / webp / gif。",
        "status.pending": "待审核",
        "status.approved": "已通过",
        "status.online": "已上线",
        "status.failed": "部署失败",
        "status.offline": "已下架",
        "deploy.title": "部署流程",
        "deploy.kit_hint": "项目需符合部署规范。下载部署包，内含规范说明与自检脚本。",
        "deploy.kit_download": "下载部署包",
        "deploy.preflight": "校验仓库与规范",
        "deploy.clone": "拉取代码",
        "deploy.install": "安装依赖",
        "deploy.smoke": "启动冒烟测试",
        "deploy.nginx": "配置 Nginx 与子域名",
        "deploy.tls": "申请 HTTPS 证书",
        "deploy.switch": "切换版本并重启",
        "deploy.waiting": "等待中",
        "deploy.running": "进行中",
        "deploy.done": "已完成",
        "deploy.failed": "失败",
        "deploy.success": "部署成功，站点已上线",
        "deploy.fail_reason": "仓库地址为空，预检失败",
        "deploy.log.preflight": "正在连接 GitHub 校验仓库（最长 60 秒）…",
        "deploy.log.preflight_ok": "发现 app.py 与 requirements.txt",
        "deploy.log.preflight_healthz": "已确认 /healthz 路由与依赖清单",
        "deploy.log.clone": "git clone {url}（分支 {branch}）",
        "deploy.log.clone_ok": "代码已拉取，commit {sha}",
        "deploy.log.install": "创建虚拟环境并安装依赖",
        "deploy.log.install_ok": "依赖安装完成，共 {n} 个包",
        "deploy.log.smoke": "在 127.0.0.1:{port} 启动 gunicorn",
        "deploy.log.smoke_ok": "/healthz 返回 200，耗时 {ms}ms",
        "deploy.log.nginx": "写入 server block：{slug}.culiubj.cn → 127.0.0.1:{port}",
        "deploy.log.nginx_skip": "nginx 配置未变化，跳过重载",
        "deploy.log.tls_skip": "证书仍在有效期内，跳过申请",
        "deploy.log.nginx_ok": "nginx -t 通过，已 reload",
        "deploy.log.tls": "为 {slug}.culiubj.cn 签发证书",
        "deploy.log.tls_ok": "证书签发成功，有效期 90 天",
        "deploy.log.switch": "切换 current 软链并重启服务",
        "deploy.log.switch_ok": "服务已重启，站点上线",
        "deploy.log.done": "部署完成",
        "deploy.detail": "部署详情",
        "deploy.project": "项目",
        "deploy.started": "开始时间",
        "deploy.finished": "结束时间",
        "deploy.duration": "耗时",
        "deploy.log": "日志",
        "deploy.no_logs": "暂无日志",
        "deploy.view": "查看日志",
        "deploy.empty": "还没有任何部署记录",
        "admin.deployments": "部署记录",
        "admin.runner": "运行账号",
        "admin.port": "端口",
        "admin.title": "作品集管理后台",
        "admin.brand": "管理平台",
        "admin.nav_overview": "概览",
        "admin.nav_projects": "项目",
        "admin.nav_accounts": "账号",
        "admin.nav_featured": "推荐位",
        "admin.back": "返回作品集",
        "admin.slot": "位置 {n}",
        "admin.slot_empty": "不推荐",
        "admin.detail": "详情",
        "admin.info": "项目信息",
        "admin.project_deployments": "部署记录",
        "admin.no_deployments": "该项目还没有部署记录",
        "admin.pending": "待审核项目",
        "admin.deploying": "部署中",
        "admin.quick_pending": "待审核",
        "admin.quick_featured": "推荐位",
        "admin.quick_accounts": "账号",
        "admin.quick_go": "查看 →",
        "admin.slots_used": "已用 {n}/6",
        "admin.featured_used": "已用 {n} / 6",
        "admin.search_name": "输入项目名称搜索",
        "admin.pick_title": "选择项目",
        "admin.sort_author": "按作者排序",
        "admin.sort_default": "默认排序",
        "admin.sort_views": "按浏览量",
        "admin.sort_likes": "按点赞",
        "admin.views": "浏览量",
        "admin.likes": "点赞",
        "admin.add": "添加",
        "admin.close": "关闭",
        "admin.remove": "移出",
        "admin.no_candidates": "没有匹配的项目",
        "admin.no_pending": "没有待审核项目",
        "admin.count": "{n} 个",
        "admin.users": "开发者账号",
        "admin.projects": "项目审核",
        "admin.featured": "推荐位",
        "admin.new_user": "新建账号",
        "admin.role": "角色",
        "admin.username": "ID",
        "admin.nickname": "昵称",
        "admin.nickname_hint": "留空则与 ID 相同",
        "admin.password": "初始密码",
        "admin.create": "创建",
        "admin.approve": "通过",
        "admin.offline": "下架",
        "admin.online": "重新上线",
        "admin.rank": "推荐排序",
        "admin.rank_hint": "0 表示不推荐，数字越小越靠前",
        "admin.save": "保存",
        "admin.user_created": "账号已创建。",
        "admin.user_exists": "ID 已存在。",
        "admin.no_users": "暂无账号。",
        "admin.repo": "仓库",
        "admin.slug": "slug",
        "admin.owner": "作者",
        "admin.actions": "操作",
        "admin.project": "项目",
        "admin.updated": "最近更新",
        "admin.actions": "操作",
        "admin.disable": "停用",
        "admin.enable": "启用",
        "admin.reset": "重置密码",
        "admin.reset_hint": "重置后的密码为 1234567，用户登录后可自行修改。",
        "admin.user_disabled": "账号已停用。",
        "admin.user_enabled": "账号已启用。",
        "admin.user_reset": "密码已重置为 1234567。",
        "admin.cannot_self": "不能停用当前登录的账号。",
    },
    "en": {
        "site.name": "PORTFOLIO",
        "site.sub": "SELECTED WORKS",
        "site.footer": "PORTFOLIO · Student works collection",
        "site.footer_note": "Each project is built and maintained by students",
        "nav.featured": "Featured",
        "nav.all": "All",
        "nav.login": "Developer login",
        "nav.logout": "Sign out",
        "nav.dev": "My projects",
        "nav.admin": "Admin",
        "nav.site": "Back to site",
        "nav.lang": "中文",
        "nav.password": "My account",
        "hero.eyebrow": "Fall 2026 · Student work",
        "hero.title1": "Class projects,",
        "hero.title2": "turned into live products",
        "hero.lede": "Every project is a standalone app with its own domain, database and accounts. Open one and register there — accounts are not shared.",
        "hero.projects": "Live projects",
        "hero.authors": "Students",
        "hero.weekly": "Updated weekly",
        "section.featured": "Editor's picks",
        "section.featured_note": "Chosen by the administrator, updated weekly",
        "section.all": "All projects",
        "section.all_note": "{n} projects · newest first",
        "home.latest": "Latest",
        "home.latest_note": "{n} works · newest first",
        "home.all": "All works",
        "projects.title": "All works",
        "projects.count": "{n} works",
        "theme.label": "Style",
        "theme.store": "A",
        "theme.brutal": "B",
        "common.search": "Search works",
        "common.visit": "Visit →",
        "common.empty": "No projects yet",
        "common.search_empty": "No matching projects",
        "common.back": "← Back to all projects",
        "common.cancel": "Cancel",
        "project.by": "By",
        "project.updated": "Updated",
        "project.repo": "Repository",
        "project.features": "What it does",
        "project.changelog": "Release notes",
        "project.views": "Views",
        "project.message_action": "Message the developer",
        "project.message_title": "Messages",
        "project.message_name": "Your name (optional)",
        "project.message_body": "What would you like to say?",
        "project.message_send": "Send",
        "project.message_note": "Only the developer can see this",
        "project.message_done": "Sent. Only the developer can see it.",
        "project.message_empty": "No messages yet.",
        "project.message_required": "Message cannot be empty.",
        "project.message_anon": "Visitor",
        "project.likes": "Likes",
        "project.like_action": "Like",
        "project.liked": "Liked",
        "project.enter_note": "You need to register on the project site itself. The platform account is not shared.",
        "project.soon": "Coming soon",
        "project.soon_note": "Approved. It will be reachable once deployed.",
        "project.preview_note": "This work isn't public yet — only its author and admins can see it.",
        "pager.prev": "Previous",
        "pager.next": "Next",
        "auth.title": "Sign in",
        "auth.subtitle": "For developers and administrators",
        "auth.username": "ID",
        "auth.password": "Password",
        "auth.submit": "Sign in",
        "auth.error": "Wrong ID or password",
        "auth.disabled": "This account is disabled",
        "auth.need_login": "Please sign in first",
        "account.title": "My account",
        "account.id": "ID",
        "account.nickname": "Nickname",
        "account.save": "Save",
        "account.nickname_saved": "Nickname updated.",
        "account.nickname_invalid": "Nickname must be 1–20 characters.",
        "account.change_password": "Change password",
        "account.old": "Current password",
        "account.new": "New password",
        "account.confirm": "Confirm new password",
        "account.submit": "Save new password",
        "account.saved": "Password updated. Use the new one next time.",
        "account.wrong": "Current password is incorrect.",
        "account.short": "New password must be at least 6 characters.",
        "account.mismatch": "The two new passwords do not match.",
        "dev.title": "My projects",
        "dev.new": "New project",
        "dev.new_hint": "The repository must follow the deploy spec: app.py, requirements.txt and /healthz at the root; store data as JSON files.",
        "dev.slug": "slug",
        "dev.slug_hint": "Lowercase letters, digits and dashes, 3–20 chars. Becomes the subdomain.",
        "dev.name": "Title",
        "dev.summary": "One-line summary",
        "dev.description": "Description",
        "dev.cover": "Cover image",
        "dev.cover_hint": "Leave empty for the default cover. 16:10 recommended.",
        "dev.repo": "Public GitHub repository",
        "dev.branch": "Branch",
        "dev.manual": "Manual deploy",
        "dev.manual_note": "This project was deployed manually and is not linked to GitHub.",
        "dev.manual_no_deploy": "Manual projects cannot be redeployed from the platform.",
        "dev.create": "Submit for review",
        "dev.status": "Status",
        "dev.deploy": "Deploy",
        "dev.redeploy": "Redeploy",
        "dev.deploying": "Deploying…",
        "dev.deploy_busy": "A deployment is already running for this project.",
        "dev.detail": "Project detail",
        "dev.edit": "Edit",
        "dev.edit_title": "Edit project",
        "dev.edit_hint": "Changes apply immediately; redeploy to update the live site.",
        "dev.saved": "Saved.",
        "dev.slug_locked": "The slug is locked once the project is live.",
        "dev.no_project": "No projects yet. Create one first.",
        "dev.created": "Submitted. Waiting for review.",
        "dev.slug_taken": "This slug is already taken.",
        "dev.slug_invalid": "Slug must be 3–20 lowercase letters, digits or dashes.",
        "dev.need_repo": "Repository URL is required.",
        "dev.need_title": "Title is required.",
        "dev.deploy_started": "Deployment started.",
        "dev.only_approved": "The project must be approved before deploying.",
        "dev.view_site": "Open site",
        "dev.never": "Never deployed",
        "dev.cover_bad": "Cover must be png / jpg / webp / gif.",
        "status.pending": "Pending review",
        "status.approved": "Approved",
        "status.online": "Online",
        "status.failed": "Failed",
        "status.offline": "Offline",
        "deploy.title": "Deployment",
        "deploy.kit_hint": "The project must follow the deploy spec. The bundle includes the spec and a checker script.",
        "deploy.kit_download": "Download deploy kit",
        "deploy.preflight": "Validate repo and spec",
        "deploy.clone": "Clone repository",
        "deploy.install": "Install dependencies",
        "deploy.smoke": "Smoke test",
        "deploy.nginx": "Configure Nginx and subdomain",
        "deploy.tls": "Issue HTTPS certificate",
        "deploy.switch": "Switch release and restart",
        "deploy.waiting": "Waiting",
        "deploy.running": "Running",
        "deploy.done": "Done",
        "deploy.failed": "Failed",
        "deploy.success": "Deployment finished, site is live",
        "deploy.fail_reason": "Repository URL is empty, preflight failed",
        "deploy.log.preflight": "Connecting to GitHub (up to 60s)…",
        "deploy.log.preflight_ok": "Found app.py and requirements.txt",
        "deploy.log.preflight_healthz": "Verified /healthz route and dependency list",
        "deploy.log.clone": "git clone {url} (branch {branch})",
        "deploy.log.clone_ok": "Repository cloned at commit {sha}",
        "deploy.log.install": "Creating virtualenv and installing dependencies",
        "deploy.log.install_ok": "Dependencies installed ({n} packages)",
        "deploy.log.smoke": "Starting gunicorn on 127.0.0.1:{port}",
        "deploy.log.smoke_ok": "/healthz returned 200 in {ms}ms",
        "deploy.log.nginx": "Writing server block: {slug}.culiubj.cn → 127.0.0.1:{port}",
        "deploy.log.nginx_skip": "nginx config unchanged, skipped reload",
        "deploy.log.tls_skip": "Certificate still valid, skipped issuance",
        "deploy.log.nginx_ok": "nginx -t passed, reloaded",
        "deploy.log.tls": "Requesting certificate for {slug}.culiubj.cn",
        "deploy.log.tls_ok": "Certificate issued, valid for 90 days",
        "deploy.log.switch": "Switching current symlink and restarting service",
        "deploy.log.switch_ok": "Service restarted, site is live",
        "deploy.log.done": "Deployment complete",
        "deploy.detail": "Deployment detail",
        "deploy.project": "Project",
        "deploy.started": "Started",
        "deploy.finished": "Finished",
        "deploy.duration": "Duration",
        "deploy.log": "Log",
        "deploy.no_logs": "No logs yet",
        "deploy.view": "View log",
        "deploy.empty": "No deployments yet",
        "admin.deployments": "Deployments",
        "admin.runner": "Run as",
        "admin.port": "Port",
        "admin.title": "Admin",
        "admin.brand": "Admin",
        "admin.nav_overview": "Overview",
        "admin.nav_projects": "Projects",
        "admin.nav_accounts": "Accounts",
        "admin.nav_featured": "Featured",
        "admin.back": "Back to portfolio",
        "admin.slot": "Slot {n}",
        "admin.slot_empty": "Empty",
        "admin.detail": "Details",
        "admin.info": "Project info",
        "admin.project_deployments": "Deployments",
        "admin.no_deployments": "No deployments for this project yet",
        "admin.pending": "Awaiting review",
        "admin.deploying": "Deploying",
        "admin.quick_pending": "Awaiting review",
        "admin.quick_featured": "Featured slots",
        "admin.quick_accounts": "Accounts",
        "admin.quick_go": "View →",
        "admin.slots_used": "{n}/6 used",
        "admin.featured_used": "{n} / 6 used",
        "admin.search_name": "Type a project name",
        "admin.pick_title": "Choose a project",
        "admin.sort_author": "Sort by author",
        "admin.sort_default": "Default order",
        "admin.sort_views": "By views",
        "admin.sort_likes": "By likes",
        "admin.views": "Views",
        "admin.likes": "Likes",
        "admin.add": "Add",
        "admin.close": "Close",
        "admin.remove": "Remove",
        "admin.no_candidates": "No matching projects",
        "admin.no_pending": "Nothing awaiting review",
        "admin.count": "{n}",
        "admin.users": "Developer accounts",
        "admin.projects": "Project review",
        "admin.featured": "Featured slots",
        "admin.new_user": "New account",
        "admin.role": "Role",
        "admin.username": "ID",
        "admin.nickname": "Nickname",
        "admin.nickname_hint": "Leave empty to match the ID",
        "admin.password": "Initial password",
        "admin.create": "Create",
        "admin.approve": "Approve",
        "admin.offline": "Take offline",
        "admin.online": "Bring online",
        "admin.rank": "Rank",
        "admin.rank_hint": "0 means not featured; lower numbers come first",
        "admin.save": "Save",
        "admin.user_created": "Account created.",
        "admin.user_exists": "That ID already exists.",
        "admin.no_users": "No accounts yet.",
        "admin.repo": "Repository",
        "admin.slug": "slug",
        "admin.owner": "Author",
        "admin.actions": "Actions",
        "admin.project": "Project",
        "admin.updated": "Updated",
        "admin.actions": "Actions",
        "admin.disable": "Disable",
        "admin.enable": "Enable",
        "admin.reset": "Reset password",
        "admin.reset_hint": "Password resets to 1234567; users can change it after signing in.",
        "admin.user_disabled": "Account disabled.",
        "admin.user_enabled": "Account enabled.",
        "admin.user_reset": "Password reset to 1234567.",
        "admin.cannot_self": "You cannot disable the account you are signed in with.",
    },
}


def t(key, **params):
    lang = getattr(g, "lang", "zh")
    text = I18N.get(lang, I18N["zh"]).get(key, key)
    return text.format(**params) if params else text


def localize(key, params, lang):
    text = I18N.get(lang, I18N["zh"]).get(key, key)
    try:
        return text.format(**params)
    except (KeyError, IndexError):
        return text


# ---------- data layer ----------
def _data_path(key):
    return DATA_DIR / f"{key}.json"


def _load_all():
    data = {}
    for key in DATA_KEYS:
        path = _data_path(key)
        if path.exists():
            data[key] = json.loads(path.read_text(encoding="utf-8"))
        else:
            data[key] = {} if key == "settings" else []
    for user in data.get("users", []):
        user.setdefault("nickname", user["username"])
    return data


def _save_all(data):
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    for key in DATA_KEYS:
        path = _data_path(key)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data[key], ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, path)


def read_db():
    with _db_lock:
        return _load_all()


def write_db(data):
    with _db_lock:
        _save_all(data)


def mutate_db(fn):
    with _db_lock:
        data = _load_all()
        result = fn(data)
        _save_all(data)
        return result


def now():
    return datetime.now().strftime("%Y-%m-%d %H:%M")


def seed_db():
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    if _data_path("users").exists():
        return

    if LEGACY_DB_PATH.exists():
        backup = BASE_DIR / "database.legacy.json"
        if not backup.exists():
            LEGACY_DB_PATH.rename(backup)

    admin_id = uuid.uuid4().hex[:8]
    dev_id = uuid.uuid4().hex[:8]

    def manual(slug, title, summary, description, url, port, rank):
        return {"id": uuid.uuid4().hex[:8], "owner_id": dev_id, "slug": slug, "title": title,
                "summary": summary, "description": description, "cover": "",
                "source": "manual", "repo_url": "", "branch": "", "url": url,
                "status": "online", "featured_rank": rank, "port": port, "last_commit": "",
                "created_at": now(), "updated_at": now()}

    data = {
        "users": [
            {"id": admin_id, "username": "admin", "password_hash": generate_password_hash("admin123"),
             "role": "admin", "status": "active", "created_at": now()},
            {"id": dev_id, "username": "student", "password_hash": generate_password_hash("student123"),
             "role": "dev", "status": "active", "created_at": now()},
        ],
        "projects": [
            manual("hanzi", "汉字文化大讲堂",
                   "从甲骨文到简体字，字源讲解、演变时间线与随堂测验。",
                   "汉字文化项目，包含字源讲解、演变时间线和随堂测验。",
                   "https://daniel.culiubj.cn", 5000, 1),
            manual("solar", "太阳系图鉴",
                   "行星、卫星与轨道数据，配一套可玩的随堂测验。",
                   "用 Flask 搭建的太阳系科普站点，收录八大行星与主要卫星的数据。",
                   "https://solar.culiubj.cn", 6660, 2),
            manual("wall", "留言墙",
                   "匿名留言与点赞，班级内部的小黑板。",
                   "轻量留言板，支持匿名留言与点赞。",
                   "https://demo.culiubj.cn", 5001, 0),
        ],
        "deployments": [],
        "settings": {"site_title": "上线"},
    }
    write_db(data)


def current_user():
    uid = session.get("uid")
    if not uid:
        return None
    data = read_db()
    return next((u for u in data["users"] if u["id"] == uid), None)


def login_required(view):
    @wraps(view)
    def wrapper(*args, **kwargs):
        user = current_user()
        if not user:
            return redirect(url_for("login", next=request.path))
        g.user = user
        return view(*args, **kwargs)
    return wrapper


def role_required(*roles):
    def decorator(view):
        @wraps(view)
        def wrapper(*args, **kwargs):
            user = current_user()
            if not user:
                return redirect(url_for("login", next=request.path))
            if user["role"] not in roles:
                abort(403)
            g.user = user
            return view(*args, **kwargs)
        return wrapper
    return decorator


@app.before_request
def load_lang():
    if session.get("lang") not in ("zh", "en"):
        session["lang"] = "zh"
    g.lang = session["lang"]


def project_url(project):
    return project.get("url") or f"https://{project['slug']}.culiubj.cn"


@app.context_processor
def inject_globals():
    lang = getattr(g, "lang", "zh")
    return {
        "t": t,
        "lang": lang,
        "user": current_user(),
        "deploy_steps": DEPLOY_STEPS,
        "next_lang": "en" if lang == "zh" else "zh",
        "project_url": project_url,
    }


# ---------- public ----------
@app.route("/")
def index():
    q = request.args.get("q", "").strip()

    data = read_db()
    # 只有已上线（online）的项目对外可见
    visible = [p for p in data["projects"] if p["status"] == "online"]
    visible.sort(key=lambda p: p.get("updated_at", ""), reverse=True)

    owners = {u["id"]: u.get("nickname", u["username"]) for u in data["users"]}

    if q:
        needle = q.lower()
        results = [p for p in visible
                   if needle in p["title"].lower()
                   or needle in p["summary"].lower()
                   or needle in p.get("description", "").lower()
                   or needle in p["slug"].lower()
                   or needle in owners.get(p["owner_id"], "").lower()]
        return render_template("index.html", featured=[], projects=results,
                               owners=owners, q=q, total=len(results))

    # 首页宫格严格按推荐位：featured_rank 1–6 各占一格，没推荐的槽留空
    by_rank = {p["featured_rank"]: p for p in visible if p.get("featured_rank", 0) > 0}
    grid = [by_rank.get(n) for n in range(1, 7)]

    owners = {u["id"]: u.get("nickname", u["username"]) for u in data["users"]}
    return render_template("index.html", featured=grid, projects=visible[:3],
                           owners=owners, q="", total=len(visible))


@app.route("/projects")
def projects_all():
    data = read_db()
    items = [p for p in data["projects"] if p["status"] == "online"]
    items.sort(key=lambda p: p.get("updated_at", ""), reverse=True)
    owners = {u["id"]: u.get("nickname", u["username"]) for u in data["users"]}

    per_page = 10
    pages = max(1, math.ceil(len(items) / per_page))
    page = min(max(1, request.args.get("page", 1, type=int)), pages)
    shown = items[(page - 1) * per_page: page * per_page]

    return render_template("projects.html", projects=shown, owners=owners,
                           total=len(items), page=page, pages=pages)


def _message_page(items, per_page=5):
    pages = max(1, math.ceil(len(items) / per_page))
    page = min(max(1, request.args.get("mp", 1, type=int)), pages)
    return items[(page - 1) * per_page: page * per_page], page, pages, len(items)


@app.route("/p/<slug>")
def project_detail(slug):
    data = read_db()
    project = next((p for p in data["projects"] if p["slug"] == slug), None)
    if not project:
        abort(404)
    me = current_user()
    is_owner = bool(me) and (me["role"] == "admin" or me["id"] == project["owner_id"])
    # 只有已上线的项目对外公开，其他状态只对作者本人和管理员可见
    if project["status"] != "online" and not is_owner:
        abort(404)
    owner = next((u for u in data["users"] if u["id"] == project["owner_id"]), None)

    # 同一会话内只计一次浏览
    viewed = session.get("viewed") or []
    if project["id"] not in viewed:
        def bump(d):
            for p in d["projects"]:
                if p["id"] == project["id"]:
                    p["views"] = int(p.get("views", 0)) + 1
                    return p["views"]
            return project.get("views", 0)
        project["views"] = mutate_db(bump)
        session["viewed"] = (viewed + [project["id"]])[-100:]

    messages, msg_page, msg_pages, msg_total = [], 1, 1, 0
    if is_owner:
        all_messages = [m for m in data["messages"] if m.get("project_id") == project["id"]]
        all_messages.sort(key=lambda m: m.get("created_at", ""), reverse=True)
        messages, msg_page, msg_pages, msg_total = _message_page(all_messages)

    return render_template("project.html", project=project, owner=owner,
                           is_owner=is_owner, messages=messages, msg_page=msg_page,
                           msg_pages=msg_pages, msg_total=msg_total)


@app.post("/p/<slug>/message")
def post_message(slug):
    data = read_db()
    project = next((p for p in data["projects"] if p["slug"] == slug), None)
    if not project or project["status"] != "online":
        abort(404)

    body = request.form.get("body", "").strip()[:500]
    name = request.form.get("name", "").strip()[:30]
    if not body:
        flash(t("project.message_required"), "error")
        return redirect(url_for("project_detail", slug=slug))

    def add(d):
        d["messages"].append({
            "id": uuid.uuid4().hex[:8],
            "project_id": project["id"],
            "name": name,
            "body": body,
            "created_at": now(),
        })

    mutate_db(add)
    flash(t("project.message_done"), "ok")
    return redirect(url_for("project_detail", slug=slug) + "#messages")


@app.route("/api/p/<pid>/like", methods=["POST"])
def like_project(pid):
    def bump(d):
        project = next((p for p in d["projects"] if p["id"] == pid), None)
        if not project or project["status"] != "online":
            return None
        project["likes"] = int(project.get("likes", 0)) + 1
        return project["likes"]

    likes = mutate_db(bump)
    if likes is None:
        return jsonify(ok=False), 404
    return jsonify(ok=True, likes=likes)


@app.route("/lang/<code>")
def set_lang(code):
    if code in ("zh", "en"):
        session["lang"] = code
    target = request.args.get("next", "")
    if not target.startswith("/"):
        target = url_for("index")
    return redirect(target)


# ---------- auth ----------
@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        data = read_db()
        user = next((u for u in data["users"] if u["username"] == username), None)
        if not user or not check_password_hash(user["password_hash"], password):
            flash(t("auth.error"), "error")
        elif user["status"] != "active":
            flash(t("auth.disabled"), "error")
        else:
            session["uid"] = user["id"]
            return redirect(url_for("admin_home") if user["role"] == "admin" else url_for("dev_projects"))
    return render_template("login.html")


@app.route("/logout")
def logout():
    session.pop("uid", None)
    return redirect(url_for("index"))


@app.route("/account")
@login_required
def account():
    return render_template("account.html")


@app.post("/account/nickname")
@login_required
def account_nickname():
    nickname = request.form.get("nickname", "").strip()
    if not 1 <= len(nickname) <= 20:
        flash(t("account.nickname_invalid"), "error")
        return redirect(url_for("account"))

    def update(d):
        user = next(x for x in d["users"] if x["id"] == g.user["id"])
        user["nickname"] = nickname

    mutate_db(update)
    flash(t("account.nickname_saved"), "ok")
    return redirect(url_for("account"))


@app.post("/account/password")
@login_required
def change_password():
    old = request.form.get("old_password", "")
    new = request.form.get("new_password", "")
    confirm = request.form.get("confirm_password", "")
    if not check_password_hash(g.user["password_hash"], old):
        flash(t("account.wrong"), "error")
    elif len(new) < 6:
        flash(t("account.short"), "error")
    elif new != confirm:
        flash(t("account.mismatch"), "error")
    else:
        def update(d):
            user = next(x for x in d["users"] if x["id"] == g.user["id"])
            user["password_hash"] = generate_password_hash(new)

        mutate_db(update)
        flash(t("account.saved"), "ok")
    return redirect(url_for("account"))


# ---------- developer ----------
@app.route("/dev")
@role_required("dev", "admin")
def dev_projects():
    if g.user["role"] == "admin":
        return redirect(url_for("admin_home"))
    data = read_db()
    projects = [p for p in data["projects"] if p["owner_id"] == g.user["id"]]
    projects.sort(key=lambda p: p.get("updated_at", ""), reverse=True)
    deployments = {p["id"]: next((d for d in reversed(data["deployments"]) if d["project_id"] == p["id"]), None)
                   for p in projects}
    msg_counts = {}
    for m in data["messages"]:
        msg_counts[m["project_id"]] = msg_counts.get(m["project_id"], 0) + 1
    return render_template("dev_projects.html", projects=projects, deployments=deployments,
                           msg_counts=msg_counts)


@app.route("/dev/projects/new", methods=["GET", "POST"])
@role_required("dev", "admin")
def dev_new_project():
    if g.user["role"] == "admin":
        return redirect(url_for("admin_home"))
    if request.method == "POST":
        title = request.form.get("title", "").strip()
        slug = request.form.get("slug", "").strip().lower()
        summary = request.form.get("summary", "").strip()
        description = request.form.get("description", "").strip()
        repo_url = request.form.get("repo_url", "").strip()
        branch = request.form.get("branch", "main").strip() or "main"
        cover_file = request.files.get("cover")

        if not title:
            flash(t("dev.need_title"), "error")
        elif not SLUG_RE.match(slug) or slug in RESERVED_SLUGS:
            flash(t("dev.slug_invalid"), "error")
        elif not repo_url:
            flash(t("dev.need_repo"), "error")
        elif any(p["slug"] == slug for p in read_db()["projects"]):
            flash(t("dev.slug_taken"), "error")
        else:
            cover = save_cover(cover_file)
            if cover_file and cover_file.filename and not cover:
                flash(t("dev.cover_bad"), "error")
                return render_template("dev_new_project.html")

            def create(data):
                data["projects"].append({
                    "id": uuid.uuid4().hex[:8], "owner_id": g.user["id"], "slug": slug,
                    "title": title, "summary": summary, "description": description,
                    "cover": cover or "", "source": "github", "repo_url": repo_url,
                    "branch": branch, "url": "",
                    "status": "pending", "featured_rank": 0, "port": 0, "last_commit": "",
                    "created_at": now(), "updated_at": now(),
                })
            mutate_db(create)
            flash(t("dev.created"), "ok")
            return redirect(url_for("dev_projects"))
    return render_template("dev_new_project.html")


@app.get("/dev/deploy-kit.zip")
@role_required("dev", "admin")
def deploy_kit_download():
    if not KIT_ZIP.exists():
        build_deploy_kit()
    return send_file(KIT_ZIP, as_attachment=True, download_name="deploy-kit.zip")


@app.route("/dev/projects/<pid>")
@role_required("dev", "admin")
def dev_project(pid):
    data = read_db()
    project = next((p for p in data["projects"] if p["id"] == pid), None)
    if not project or (g.user["role"] != "admin" and project["owner_id"] != g.user["id"]):
        abort(404)
    deployments = [d for d in data["deployments"] if d["project_id"] == pid]
    deployments.sort(key=lambda d: d["created_at"], reverse=True)
    for d in deployments:
        d["logs_text"] = logs_text(d)
    active = any(d["status"] in ("queued", "running") for d in deployments)
    all_messages = [m for m in data["messages"] if m.get("project_id") == pid]
    all_messages.sort(key=lambda m: m.get("created_at", ""), reverse=True)
    messages, msg_page, msg_pages, msg_total = _message_page(all_messages)
    return render_template("dev_project.html", project=project, deployments=deployments,
                           active=active, messages=messages, msg_page=msg_page,
                           msg_pages=msg_pages, msg_total=msg_total)


@app.route("/dev/projects/<pid>/edit", methods=["GET", "POST"])
@role_required("dev", "admin")
def dev_edit_project(pid):
    data = read_db()
    project = next((p for p in data["projects"] if p["id"] == pid), None)
    if not project or (g.user["role"] != "admin" and project["owner_id"] != g.user["id"]):
        abort(404)

    slug_locked = project["status"] != "pending"

    if request.method == "POST":
        title = request.form.get("title", "").strip()
        summary = request.form.get("summary", "").strip()
        description = request.form.get("description", "").strip()
        repo_url = request.form.get("repo_url", "").strip()
        branch = request.form.get("branch", "main").strip() or "main"
        slug = project["slug"] if slug_locked else request.form.get("slug", "").strip().lower()
        cover_file = request.files.get("cover")

        if not title:
            flash(t("dev.need_title"), "error")
        elif not slug_locked and (not SLUG_RE.match(slug) or slug in RESERVED_SLUGS):
            flash(t("dev.slug_invalid"), "error")
        elif not slug_locked and any(p["slug"] == slug and p["id"] != pid for p in data["projects"]):
            flash(t("dev.slug_taken"), "error")
        else:
            cover = save_cover(cover_file)
            if cover_file and cover_file.filename and not cover:
                flash(t("dev.cover_bad"), "error")
            else:
                def update(d):
                    p = next(x for x in d["projects"] if x["id"] == pid)
                    p.update({
                        "title": title, "slug": slug, "summary": summary,
                        "description": description, "repo_url": repo_url,
                        "branch": branch, "updated_at": now(),
                    })
                    if cover:
                        p["cover"] = cover

                mutate_db(update)
                flash(t("dev.saved"), "ok")
                return redirect(url_for("dev_project", pid=pid))

    return render_template("dev_edit_project.html", project=project, slug_locked=slug_locked)


@app.route("/deployments/<did>")
@role_required("dev", "admin")
def deployment_detail(did):
    data = read_db()
    dep = next((d for d in data["deployments"] if d["id"] == did), None)
    if not dep:
        abort(404)
    project = next((p for p in data["projects"] if p["id"] == dep["project_id"]), None)
    if not project or (g.user["role"] != "admin" and project["owner_id"] != g.user["id"]):
        abort(404)

    states = {}
    current = dep.get("current", "")
    current_index = DEPLOY_STEPS.index(current) if current in DEPLOY_STEPS else -1
    commit = next((e.get("params", {}).get("sha", "") for e in dep.get("logs", [])
                   if e.get("key") == "deploy.log.clone_ok"), "")
    for index, key in enumerate(DEPLOY_STEPS):
        if dep["status"] == "success":
            states[key] = "done"
        elif dep["status"] == "failed":
            if key == current:
                states[key] = "failed"
            elif index < current_index:
                states[key] = "done"
            else:
                states[key] = ""
        elif dep["status"] == "running":
            states[key] = "running" if key == current else ("done" if index < current_index else "")
        else:
            states[key] = ""

    return render_template("deployment.html", dep=dep, project=project, commit=commit,
                           logs=logs_text(dep), steps=DEPLOY_STEPS, states=states)


@app.route("/dev/projects/<pid>/deploy", methods=["POST"])
@role_required("dev", "admin")
def deploy(pid):
    data = read_db()
    project = next((p for p in data["projects"] if p["id"] == pid), None)
    if not project or (g.user["role"] != "admin" and project["owner_id"] != g.user["id"]):
        abort(404)
    if not project.get("repo_url"):
        flash(t("dev.manual_no_deploy"), "error")
        return redirect(url_for("dev_project", pid=pid))
    if project["status"] not in ("approved", "online", "failed", "offline"):
        flash(t("dev.only_approved"), "error")
        return redirect(url_for("dev_project", pid=pid))
    if any(d["project_id"] == pid and d["status"] in ("queued", "running")
           for d in data["deployments"]):
        flash(t("dev.deploy_busy"), "error")
        return redirect(url_for("dev_project", pid=pid))

    dep_id = uuid.uuid4().hex[:8]

    def create(d):
        proj = next((p for p in d["projects"] if p["id"] == pid), None)
        used = [p.get("port") for p in d["projects"] if p.get("port") and p.get("port") >= 5200]
        port = proj.get("port") or (max(used) + 1 if used else 5200)
        proj["port"] = port
        proj["runner"] = proj.get("runner") or "app_" + proj["slug"].replace("-", "_")
        d["deployments"].append({
            "id": dep_id, "project_id": pid, "status": "queued", "progress": 0,
            "current": "", "logs": [], "created_at": now(), "finished_at": "",
        })

    mutate_db(create)
    flash(t("dev.deploy_started"), "ok")
    return redirect(url_for("dev_project", pid=pid, d=dep_id))


@app.route("/api/deployments/<did>")
@role_required("dev", "admin")
def deploy_api(did):
    data = read_db()
    dep = next((d for d in data["deployments"] if d["id"] == did), None)
    if not dep:
        abort(404)
    project = next((p for p in data["projects"] if p["id"] == dep["project_id"]), None)
    if not project or (g.user["role"] != "admin" and project["owner_id"] != g.user["id"]):
        abort(404)
    lang = g.lang

    current = dep.get("current", "")
    current_index = DEPLOY_STEPS.index(current) if current in DEPLOY_STEPS else -1
    steps = []
    for i, key in enumerate(DEPLOY_STEPS):
        if dep["status"] == "success" or i < current_index:
            state = "done"
        elif dep["status"] == "failed" and i == current_index:
            state = "failed"
        elif i == current_index:
            state = "running"
        else:
            state = "waiting"
        steps.append({"key": key, "label": localize(f"deploy.{key}", {}, lang), "state": state})
    state_key = {"success": "deploy.success", "failed": "deploy.failed"}.get(
        dep["status"], "deploy.running")
    active = dep["status"] in ("queued", "running")
    if active:
        badge_text, badge_class = localize("deploy.running", {}, lang), "info"
    elif dep["status"] == "success":
        badge_text, badge_class = localize("status.online", {}, lang), "ok"
    else:
        badge_text, badge_class = localize("status.failed", {}, lang), "danger"
    return jsonify({
        "status": dep["status"],
        "active": active,
        "badge": {"text": badge_text, "class": badge_class},
        "url": project_url(project),
        "deploy_label": localize("dev.deploying" if active else (
            "dev.redeploy" if project.get("last_commit") else "dev.deploy"), {}, lang),
        "state_label": localize(state_key, {}, lang),
        "progress": dep["progress"],
        "current": current,
        "steps": steps,
        "logs": [{"time": e["time"], "level": e["level"],
                  "text": e["text"] if "text" in e
                  else localize(e["key"], e.get("params", {}), lang)}
                 for e in dep.get("logs", [])],
    })


# ---------- admin ----------
def _admin_context():
    data = read_db()
    users = sorted(data["users"], key=lambda u: u["created_at"])
    # 待审核排最前，其次失败、已通过、已上线、已下架
    status_order = {"pending": 0, "failed": 1, "approved": 2, "online": 3, "offline": 4}
    all_projects = sorted(data["projects"], key=lambda p: p.get("updated_at", ""), reverse=True)
    all_projects.sort(key=lambda p: status_order.get(p["status"], 9))
    owners = {u["id"]: u.get("nickname", u["username"]) for u in users}

    status_filter = request.args.get("status", "")
    if status_filter not in status_order:
        status_filter = ""
    filtered = [p for p in all_projects if p["status"] == status_filter] if status_filter else all_projects

    sort = request.args.get("sort", "")
    if sort not in ("author", "views", "likes"):
        sort = ""
    if sort == "author":
        filtered = sorted(filtered, key=lambda p: owners.get(p["owner_id"], "").lower())
    elif sort == "views":
        filtered = sorted(filtered, key=lambda p: p.get("views", 0), reverse=True)
    elif sort == "likes":
        filtered = sorted(filtered, key=lambda p: p.get("likes", 0), reverse=True)
    else:
        filtered = sorted(filtered, key=lambda p: p.get("updated_at", ""), reverse=True)

    per_page = 10
    pages = max(1, math.ceil(len(filtered) / per_page))
    page = min(max(1, request.args.get("page", 1, type=int)), pages)
    page_projects = filtered[(page - 1) * per_page: page * per_page]

    featured = sorted([p for p in all_projects if p.get("featured_rank", 0) > 0],
                      key=lambda p: p["featured_rank"])
    featured_ids = {p["id"] for p in featured}
    candidates = [p for p in data["projects"]
                  if p["status"] == "online" and p["id"] not in featured_ids]
    candidates.sort(key=lambda p: p["title"])

    return {"users": users, "projects": page_projects, "all_projects": all_projects,
            "owners": owners, "project_total": len(all_projects),
            "slots_used": len(featured),
            "candidates": candidates, "sort": sort,
            "project_page": page, "project_pages": pages, "status_filter": status_filter}


def _admin_page(tab):
    return render_template("admin.html", tab=tab, **_admin_context())


@app.route("/admin")
@role_required("admin")
def admin_home():
    return redirect(url_for("admin_projects"))


@app.route("/admin/projects")
@role_required("admin")
def admin_projects():
    return _admin_page("projects")


@app.route("/admin/accounts")
@role_required("admin")
def admin_accounts():
    return _admin_page("accounts")


@app.route("/admin/featured")
@role_required("admin")
def admin_featured_page():
    return _admin_page("featured")


@app.route("/admin/projects/<pid>")
@role_required("admin")
def admin_project_detail(pid):
    data = read_db()
    project = next((p for p in data["projects"] if p["id"] == pid), None)
    if not project:
        abort(404)
    owner = next((u for u in data["users"] if u["id"] == project["owner_id"]), None)
    deployments = [d for d in data["deployments"] if d["project_id"] == pid]
    deployments.sort(key=lambda d: d["created_at"], reverse=True)
    return render_template("admin_project.html", project=project, owner=owner,
                           deployments=deployments)


@app.route("/admin/users", methods=["POST"])
@role_required("admin")
def admin_create_user():
    username = request.form.get("username", "").strip()
    password = request.form.get("password", "").strip()
    nickname = request.form.get("nickname", "").strip() or username
    role = request.form.get("role", "dev")
    if username and password:
        def create(d):
            if any(u["username"] == username for u in d["users"]):
                return False
            d["users"].append({
                "id": uuid.uuid4().hex[:8], "username": username,
                "nickname": nickname,
                "password_hash": generate_password_hash(password),
                "role": role if role in ("dev", "admin") else "dev",
                "status": "active", "created_at": now(),
            })
            return True
        ok = mutate_db(create)
        flash(t("admin.user_created") if ok else t("admin.user_exists"), "ok" if ok else "error")
    return redirect(url_for("admin_accounts"))


@app.post("/admin/users/<uid>/<action>")
@role_required("admin")
def admin_user_action(uid, action):
    if action not in ("disable", "enable", "reset"):
        abort(404)
    if action == "disable" and uid == g.user["id"]:
        flash(t("admin.cannot_self"), "error")
        return redirect(url_for("admin_accounts"))

    def update(d):
        user = next((u for u in d["users"] if u["id"] == uid), None)
        if not user:
            return False
        if action == "disable":
            user["status"] = "disabled"
        elif action == "enable":
            user["status"] = "active"
        else:
            user["password_hash"] = generate_password_hash("1234567")
        return True

    if not mutate_db(update):
        abort(404)
    flash(t({"disable": "admin.user_disabled", "enable": "admin.user_enabled",
             "reset": "admin.user_reset"}[action]), "ok")
    return redirect(url_for("admin_accounts"))


@app.route("/admin/projects/<pid>/<action>", methods=["POST"])
@role_required("admin")
def admin_project_action(pid, action):
    mapping = {"approve": "approved", "offline": "offline", "online": "online"}

    def update(d):
        project = next((p for p in d["projects"] if p["id"] == pid), None)
        if project and action in mapping:
            project["status"] = mapping[action]
            project["updated_at"] = now()

    mutate_db(update)
    return redirect(url_for("admin_projects"))


@app.route("/admin/featured/fill/<int:slot>", methods=["POST"])
@role_required("admin")
def admin_featured_fill(slot):
    if slot < 1 or slot > 6:
        abort(404)
    pid = request.form.get("pid", "")

    def update(d):
        target = next((p for p in d["projects"] if p["id"] == pid), None)
        if not target or target["status"] != "online":
            return
        for project in d["projects"]:
            if project is target or project.get("featured_rank") == slot:
                project["featured_rank"] = 0
        target["featured_rank"] = slot

    mutate_db(update)
    return redirect(url_for("admin_featured_page"))


@app.route("/admin/featured/clear/<int:slot>", methods=["POST"])
@role_required("admin")
def admin_featured_clear(slot):
    def update(d):
        for project in d["projects"]:
            if project.get("featured_rank") == slot:
                project["featured_rank"] = 0

    mutate_db(update)
    return redirect(url_for("admin_featured_page"))


# ---------- helpers ----------
def build_deploy_kit():
    """把部署规范与适配包打包到数据目录，供新建项目页下载"""
    kit = BASE_DIR / "deploy-kit"
    entries = [(kit / "DEPLOY-KIT.md", "DEPLOY-KIT.md"),
               (kit / "check.py", "check.py")]
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(KIT_ZIP, "w", zipfile.ZIP_DEFLATED) as archive:
        for path, arcname in entries:
            if path.is_file():
                archive.write(path, arcname)
    return KIT_ZIP


def save_cover(file_storage):
    if not file_storage or not file_storage.filename:
        return None
    ext = file_storage.filename.rsplit(".", 1)[-1].lower() if "." in file_storage.filename else ""
    if ext not in ("png", "jpg", "jpeg", "webp", "gif"):
        return None
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    name = f"{uuid.uuid4().hex}.{ext}"
    file_storage.save(UPLOAD_DIR / name)
    return f"uploads/{name}"


def append_log(dep, key, level="info", **params):
    dep["logs"].append({"time": datetime.now().strftime("%H:%M:%S"),
                        "level": level, "key": key, "params": params})


def logs_text(dep):
    """把存储的日志条目按当前语言渲染成文本"""
    return [{"time": entry["time"], "level": entry["level"],
             "text": entry["text"] if "text" in entry
             else localize(entry["key"], entry.get("params", {}), g.lang)}
            for entry in dep.get("logs", [])]


def run_deployment(dep_id, project_id):
    raise NotImplementedError("部署由 deploy_worker 执行")


@app.template_filter("status_class")
def status_class(status):
    return {"online": "ok", "approved": "info", "pending": "warn",
            "failed": "danger", "offline": "muted"}.get(status, "muted")


@app.errorhandler(404)
def not_found(_):
    return render_template("404.html"), 404


seed_db()
build_deploy_kit()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)), debug=True, use_reloader=False)
