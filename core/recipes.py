import re

NAME_RE = re.compile(r"^[a-zA-Z0-9_-]{1,20}$")
MAX_BODY = 8000
PLACEHOLDER = re.compile(r"\{\{\s*args\s*\}\}|\{\s*args\s*\}")
EXAMPLE = {"name": "review", "title": "按清单审一遍改动", "body": "把当前工作目录里最近改过的文件读一遍，按这几点审：\n1. 有没有明显 bug 或边界情况没处理\n2. 命名与结构是否符合这个项目原有风格\n3. 有没有能删的重复代码\n只列问题，不要直接改。补充要求：{args}"}


def all(cfg):
    if cfg is None:
        return []
    rows = cfg.get("recipes") or []
    out = []
    for it in rows:
        if not isinstance(it, dict):
            continue
        name = str(it.get("name") or "").strip()
        body = str(it.get("body") or "").strip()
        if not name or not body:
            continue
        out.append({"name": name, "title": str(it.get("title") or "").strip(), "body": body})
    return out


def find(cfg, name):
    name = str(name or "").strip()
    for it in all(cfg):
        if it["name"] == name:
            return it
    return None


def save(cfg, rows):
    clean = []
    for it in rows or []:
        if not isinstance(it, dict):
            continue
        name = str(it.get("name") or "").strip()
        body = str(it.get("body") or "").strip()[:MAX_BODY]
        if not NAME_RE.match(name) or not body:
            continue
        clean.append({"name": name, "title": str(it.get("title") or "").strip()[:40], "body": body})
    cfg.set("recipes", clean)
    return clean


def upsert(cfg, name, body, title=""):
    name = str(name or "").strip()
    if not NAME_RE.match(name):
        return None, "名字只能用字母数字下划线短横，1~20 位"
    body = str(body or "").strip()[:MAX_BODY]
    if not body:
        return None, "内容不能为空"
    rows = [it for it in all(cfg) if it["name"] != name]
    rows.append({"name": name, "title": title, "body": body})
    save(cfg, rows)
    return find(cfg, name), ""


def remove(cfg, name):
    name = str(name or "").strip()
    rows = [it for it in all(cfg) if it["name"] != name]
    if len(rows) == len(all(cfg)):
        return False
    save(cfg, rows)
    return True


def render(body, args=""):
    body = str(body or "")
    args = str(args or "").strip()
    if PLACEHOLDER.search(body):
        return PLACEHOLDER.sub(args, body, count=1).strip()
    if args:
        return body.rstrip() + "\n\n补充要求：" + args
    return body


def list_text(cfg):
    rows = all(cfg)
    if not rows:
        return "还没有自定义命令。\n用法：/cmd add 名称 内容…（内容里写 {args} 表示接参数）\n例：/cmd add review 把改动按 bug、风格、重复三点审一遍，只列问题：{args}"
    lines = ["自定义命令 %d 个：" % len(rows)]
    for it in rows:
        lines.append("  /%s　%s" % (it["name"], it["title"] or it["body"].splitlines()[0][:30]))
    lines.append("")
    lines.append("用 /cmd add 名称 内容 新增或覆盖，/cmd show 名称 看全文，/cmd del 名称 删除。")
    return "\n".join(lines)
