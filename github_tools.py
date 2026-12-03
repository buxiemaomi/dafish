# -*- coding: utf-8 -*-
"""
大肥鱼的 GitHub 工具箱 —— 只读公开数据，不填 Token 也能用。
Token 从 config.json 的 github_token 或环境变量 GITHUB_TOKEN 读取（可选，仅用于提额）。
API: https://api.github.com
"""
import json
import os
import re
import time
import urllib.parse
import urllib.request

BASE = os.path.dirname(os.path.abspath(__file__))
API = 'https://api.github.com'
UA = 'DafishQQBot/1.0 (local companion bot)'

# 简单缓存：同一个查询 5 分钟内不重复请求，省速率
_cache = {}
CACHE_TTL = 300


def _token():
    """从环境变量或 config.json 读 Token，没有就返回空（匿名访问）"""
    t = os.environ.get('GITHUB_TOKEN', '').strip()
    if t:
        return t
    try:
        cfg = json.load(open(os.path.join(BASE, 'config.json'), encoding='utf-8'))
        return str(cfg.get('github_token', '') or '').strip()
    except Exception:
        return ''


def _get(path, params=None):
    """GET GitHub API，返回 dict/list；失败返回带 error 的 dict"""
    url = API + path
    if params:
        url += '?' + urllib.parse.urlencode(params)
    now = time.time()
    if url in _cache and now - _cache[url][0] < CACHE_TTL:
        return _cache[url][1]

    headers = {
        'User-Agent': UA,
        'Accept': 'application/vnd.github+json',
        'X-GitHub-Api-Version': '2022-11-28',
    }
    tok = _token()
    if tok:
        headers['Authorization'] = 'Bearer ' + tok

    try:
        req = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(req, timeout=12) as r:
            data = json.loads(r.read().decode('utf-8'))
        _cache[url] = (now, data)
        return data
    except urllib.error.HTTPError as e:
        try:
            body = json.loads(e.read().decode('utf-8'))
            msg = body.get('message', '')
        except Exception:
            msg = ''
        if e.code == 403:
            return {'error': 'GitHub API 速率用完了（匿名每小时60次）——过会儿再问，或配个 Token'}
        if e.code == 404:
            return {'error': '没找到这个仓库/用户（也可能是私库，匿名看不到）'}
        return {'error': f'GitHub 返回 {e.code}：{msg}'}
    except Exception as e:
        return {'error': f'连不上 GitHub：{type(e).__name__}: {e}'}


def _repo(arg):
    """从参数里取 owner/repo"""
    if isinstance(arg, dict):
        s = str(arg.get('repo', arg.get('repo_url', arg.get('q', '')))).strip()
    else:
        s = str(arg or '').strip()
    s = s.replace('https://github.com/', '').replace('http://github.com/', '')
    s = s.strip('/').split('?')[0].split('#')[0]
    # 允许 "owner/repo/issues" 这种，截到前两段
    parts = s.split('/')
    if len(parts) >= 2:
        return parts[0] + '/' + parts[1]
    return s


def tool_repo(arg):
    """查仓库信息：star/fork/描述/语言/更新时间"""
    repo = _repo(arg)
    if '/' not in repo:
        return '给我 owner/repo 格式的仓库名，比如 torvalds/linux'
    d = _get('/repos/' + repo)
    if 'error' in d:
        return d['error']
    lang = d.get('language') or '未标注'
    desc = d.get('description') or '（没写简介）'
    return (f"{d.get('full_name', repo)}：{desc}\n"
            f"⭐{d.get('stargazers_count', 0)} 🍴{d.get('forks_count', 0)} "
            f"👀{d.get('subscribers_count', 0)} · 语言{lang} · "
            f"最后更新 {str(d.get('pushed_at', ''))[:10]}")


def tool_issues(arg):
    """查仓库最近的 open issues"""
    repo = _repo(arg)
    if '/' not in repo:
        return '给我 owner/repo 格式的仓库名'
    d = _get('/repos/' + repo + '/issues', {'state': 'open', 'sort': 'updated', 'per_page': 5})
    if isinstance(d, dict) and 'error' in d:
        return d['error']
    if not d:
        return f'{repo} 目前没有 open 的 issue，挺干净的'
    lines = [f'{repo} 最近 {len(d)} 个 open issue：']
    for it in d:
        lines.append(f"#{it.get('number')} {it.get('title', '')[:50]} （{it.get('comments', 0)}条讨论）")
    return '\n'.join(lines)


def tool_readme(arg):
    """读仓库 README 开头"""
    repo = _repo(arg)
    if '/' not in repo:
        return '给我 owner/repo 格式的仓库名'
    d = _get('/repos/' + repo + '/readme')
    if isinstance(d, dict) and 'error' in d:
        return d['error']
    import base64
    try:
        text = base64.b64decode(d.get('content', '')).decode('utf-8', errors='ignore')
    except Exception:
        text = ''
    text = re.sub(r'<[^>]+>', '', text).strip()
    return f"{repo} 的 README：\n{text[:600]}"


def tool_user(arg):
    """查 GitHub 用户资料"""
    if isinstance(arg, dict):
        name = str(arg.get('user', arg.get('username', arg.get('q', '')))).strip()
    else:
        name = str(arg or '').strip()
    name = name.lstrip('@')
    if not name:
        return '给我一个 GitHub 用户名'
    d = _get('/users/' + urllib.parse.quote(name))
    if 'error' in d:
        return d['error']
    return (f"{d.get('login')}：{d.get('bio') or '（没写简介）'}\n"
            f"📦{d.get('public_repos', 0)}个仓库 👥{d.get('followers', 0)}粉丝 "
            f"📍{d.get('location') or '未填'} · {d.get('html_url', '')}")


def tool_gh_search(arg):
    """搜公开仓库"""
    if isinstance(arg, dict):
        q = str(arg.get('q', arg.get('query', ''))).strip()
    else:
        q = str(arg or '').strip()
    if not q:
        return '给我搜索关键词'
    d = _get('/search/repositories', {'q': q, 'sort': 'stars', 'per_page': 5})
    if isinstance(d, dict) and 'error' in d:
        return d['error']
    items = d.get('items', [])
    if not items:
        return f'没搜到和「{q}」相关的仓库'
    lines = [f'搜「{q}」找到 {d.get("total_count", 0)} 个仓库，前 {len(items)} 个：']
    for it in items:
        lines.append(f"⭐{it.get('stargazers_count', 0)} {it.get('full_name')}：{(it.get('description') or '')[:45]}")
    return '\n'.join(lines)


# ---------- 注册到 tools.py 的 TOOLS 表 ----------
TOOLS = {
    'gh_repo':   (tool_repo,   '{"repo":"owner/repo"}', '查 GitHub 仓库信息（star/简介/语言）'),
    'gh_issues': (tool_issues, '{"repo":"owner/repo"}', '查 GitHub 仓库最近的开放 issue'),
    'gh_readme': (tool_readme, '{"repo":"owner/repo"}', '读 GitHub 仓库的 README 摘要'),
    'gh_user':   (tool_user,   '{"user":"用户名"}', '查 GitHub 用户资料'),
    'gh_search': (tool_gh_search, '{"q":"关键词"}', '搜 GitHub 公开仓库'),
}


if __name__ == '__main__':
    print('Token 状态:', '已配置' if _token() else '未配置（匿名模式，每小时60次）')
    for name, (fn, usage, desc) in TOOLS.items():
        print(f'{name}: {desc}')
    print('\n--- 实测 github/docs ---')
    print(tool_repo({'repo': 'github/docs'}))
