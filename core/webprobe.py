import json
import re
import socket
from urllib.parse import urljoin, urlparse

import requests

from .providers import UA, short_err, timeouts

API_RE = re.compile(r"[\"'\`]((?:https?://[^\"'\`\s]+)?/?(?:api|v1|chat|ask|completion)[^\"'\`\s]{0,120})[\"'\`]", re.I)
JS_RE = re.compile(r"<script[^>]+src=[\"']([^\"']+)[\"']", re.I)


def dns_check(host):
    try:
        infos = socket.getaddrinfo(host, 443)
        ips = sorted(set(i[4][0] for i in infos))
        return {"ok": True, "ips": ips[:6], "note": "解析成功"}
    except Exception as e:
        return {"ok": False, "ips": [], "note": "%s: %s" % (type(e).__name__, e)}


def probe_site(url, cfg, follow_js=True, max_js=6):
    out = {"url": url, "ok": False, "status": 0, "title": "", "candidates": [], "js": [], "notes": [], "dns": None}
    full = url if "://" in url else "https://" + url
    parsed = urlparse(full)
    host = parsed.hostname or ""
    if host:
        out["dns"] = dns_check(host)
        if not out["dns"]["ok"]:
            out["notes"].append("域名不解析：" + out["dns"]["note"])
            return out
    s = requests.Session()
    s.headers.update({"User-Agent": UA, "Accept": "text/html,*/*"})
    proxy = (cfg.get("proxy") or "").strip()
    if proxy:
        if "://" not in proxy:
            proxy = "http://" + proxy
        s.proxies = {"http": proxy, "https": proxy}
    try:
        r = s.get(full, timeout=timeouts(cfg))
    except Exception as e:
        out["notes"].append("取首页失败：" + short_err(e))
        return out
    out["status"] = r.status_code
    html = r.text or ""
    m = re.search(r"<title[^>]*>(.*?)</title>", html, re.I | re.S)
    if m:
        out["title"] = re.sub(r"\s+", " ", m.group(1)).strip()[:120]
    out["ok"] = r.status_code == 200
    seen = set()
    for c in API_RE.findall(html):
        c = c.strip()
        if len(c) < 4 or c in seen:
            continue
        seen.add(c)
        out["candidates"].append(c)
        if len(out["candidates"]) >= 40:
            break
    scripts = [urljoin(r.url, x) for x in JS_RE.findall(html)]
    out["js"] = scripts[:10]
    if follow_js:
        for js in scripts[:max_js]:
            try:
                rr = s.get(js, timeout=timeouts(cfg))
            except Exception:
                continue
            if rr.status_code != 200:
                continue
            for c in API_RE.findall(rr.text or ""):
                c = c.strip()
                if len(c) < 4 or c in seen:
                    continue
                seen.add(c)
                out["candidates"].append(c)
                if len(out["candidates"]) >= 80:
                    break
            if len(out["candidates"]) >= 80:
                break
    return out


def render_probe(res):
    lines = ["站点探测：%s" % res.get("url")]
    if res.get("dns"):
        d = res["dns"]
        lines.append("DNS：%s %s" % ("OK" if d["ok"] else "失败", ", ".join(d["ips"]) if d["ips"] else d["note"]))
    lines.append("HTTP：%s  标题：%s" % (res.get("status"), res.get("title") or "-"))
    for n in res.get("notes") or []:
        lines.append("说明：" + n)
    cands = res.get("candidates") or []
    if cands:
        lines.append("候选端点 %d 个：" % len(cands))
        for c in cands[:30]:
            lines.append("  " + c)
    else:
        lines.append("没从首页/JS 找到明显 API：按教程用 F12 → Network 抓一次真实请求")
    if res.get("js"):
        lines.append("脚本：" + ", ".join(res["js"][:6]))
    return "\n".join(lines)


def detect_limits(url, cfg, api_key=""):
    out = {"ok": False, "notes": []}
    s = requests.Session()
    s.headers.update({"User-Agent": UA})
    headers = {}
    if api_key:
        headers["Authorization"] = "Bearer " + api_key
    try:
        r = s.options(url, headers=headers, timeout=timeouts(cfg))
        out["options"] = r.status_code
        for k in ("x-ratelimit-limit", "x-ratelimit-remaining", "retry-after"):
            if r.headers.get(k):
                out["notes"].append("%s: %s" % (k, r.headers.get(k)))
    except Exception as e:
        out["notes"].append("OPTIONS 探测失败：" + short_err(e))
    return out


def save_spec(spec, path):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(spec, f, ensure_ascii=False, indent=2)
