# -*- coding: utf-8 -*-
"""
大肥鱼的本地工具箱 —— 纯离线、免费、不上传任何数据。
调用协议：模型在回复里单独写一行 <<TOOL|工具名|参数JSON>>，
bridge 执行后把结果喂回模型，模型再用鱼口吻说出来。
"""
import ast
import json
import math
import operator
import random
import re
import urllib.parse
import urllib.request
from datetime import datetime

WEEKDAYS = ['星期一', '星期二', '星期三', '星期四', '星期五', '星期六', '星期日']

# ---------- 工具实现 ----------

def tool_time(arg=None):
    n = datetime.now()
    return (f"现在是 {n.year}年{n.month}月{n.day}日 "
            f"{n.hour:02d}:{n.minute:02d}，{WEEKDAYS[n.weekday()]}。")


def tool_countdown(arg):
    target = ''
    if isinstance(arg, dict):
        target = str(arg.get('date', arg.get('target', '')))
    else:
        target = str(arg or '')
    if not target:
        return '没说要数到哪天，我不知道算什么。'
    try:
        nums = re.findall(r'\d+', target)
        if len(nums) < 3:
            return f"日期格式没看懂：{target}，用 YYYY-MM-DD 试试。"
        y, m, d = map(int, nums[:3])
        delta = (datetime(y, m, d).date() - datetime.now().date()).days
        if delta > 0:
            return f"距离 {y}-{m:02d}-{d:02d} 还有 {delta} 天。"
        if delta < 0:
            return f"{y}-{m:02d}-{d:02d} 已经过去 {-delta} 天了。"
        return f"{y}-{m:02d}-{d:02d} 就是今天。"
    except Exception as e:
        return f"算不出来：{e}"


_ALLOWED_BINOPS = {
    ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
    ast.Div: operator.truediv, ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod, ast.Pow: operator.pow,
}
_ALLOWED_UNARY = {ast.UAdd: operator.pos, ast.USub: operator.neg}
_SAFE_NAMES = {
    'pi': math.pi, 'e': math.e,
    'sqrt': math.sqrt, 'abs': abs, 'round': round,
    'sin': math.sin, 'cos': math.cos, 'tan': math.tan,
    'log': math.log, 'min': min, 'max': max,
    'floor': math.floor, 'ceil': math.ceil,
}


def _eval_node(node):
    if isinstance(node, ast.Expression):
        return _eval_node(node.body)
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return node.value
    if isinstance(node, ast.Name) and node.id in _SAFE_NAMES:
        return _SAFE_NAMES[node.id]
    if isinstance(node, ast.BinOp) and type(node.op) in _ALLOWED_BINOPS:
        left, right = _eval_node(node.left), _eval_node(node.right)
        return _ALLOWED_BINOPS[type(node.op)](left, right)
    if isinstance(node, ast.UnaryOp) and type(node.op) in _ALLOWED_UNARY:
        return _ALLOWED_UNARY[type(node.op)](_eval_node(node.operand))
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in _SAFE_NAMES:
        fn = _SAFE_NAMES[node.func.id]
        return fn(*[_eval_node(a) for a in node.args])
    raise ValueError('不支持的表达式')


def tool_calc(arg):
    expr = arg.get('expr') if isinstance(arg, dict) else arg
    expr = str(expr or '').strip()
    if not expr:
        return '没给算式。'
    try:
        val = _eval_node(ast.parse(expr, mode='eval'))
        if isinstance(val, float) and val.is_integer():
            val = int(val)
        return f"{expr} = {val}"
    except Exception as e:
        return f"算不出来：{e}（只能用数字、+-*/%、括号和 sqrt/abs/round 等函数）"


_LENGTH = {'毫米': 0.001, '厘米': 0.01, '米': 1, '公里': 1000, '千米': 1000,
           '英寸': 0.0254, '英尺': 0.3048, '码': 0.9144, '英里': 1609.344,
           'mm': 0.001, 'cm': 0.01, 'm': 1, 'km': 1000, 'in': 0.0254, 'ft': 0.3048, 'mi': 1609.344}
_WEIGHT = {'毫克': 1e-6, '克': 0.001, '千克': 1, '公斤': 1, '吨': 1000, '斤': 0.5, '两': 0.05,
           'mg': 1e-6, 'g': 0.001, 'kg': 1, 't': 1000}
_AREA = {'平方米': 1, '平方公里': 1e6, '平方千米': 1e6, '亩': 666.6667, '公顷': 10000,
         'm2': 1, 'km2': 1e6}
_DATA = {'字节': 1, 'KB': 1024, 'MB': 1024 ** 2, 'GB': 1024 ** 3, 'TB': 1024 ** 4,
         'B': 1, 'kb': 1024, 'mb': 1024 ** 2, 'gb': 1024 ** 3, 'tb': 1024 ** 4}
_TABLES = {'length': _LENGTH, 'weight': _WEIGHT, 'area': _AREA, 'data': _DATA}


def tool_convert(arg):
    if not isinstance(arg, dict):
        return '用法：{"value":100,"from":"公里","to":"米"}'
    try:
        value = float(arg.get('value', 0))
    except Exception:
        return '数值没看懂。'
    src = str(arg.get('from', arg.get('src', ''))).strip()
    dst = str(arg.get('to', arg.get('dst', ''))).strip()
    for _kind, table in _TABLES.items():
        if src in table and dst in table:
            result = value * table[src] / table[dst]
            if abs(result) >= 1000 or (result != 0 and abs(result) < 0.001):
                result = round(result, 6)
            else:
                result = round(result, 4)
            return f"{value} {src} = {result} {dst}"
    temps = {'c': '摄氏度', 'celsius': '摄氏度', '℃': '摄氏度',
             'f': '华氏度', 'fahrenheit': '华氏度', '℉': '华氏度'}
    s, d = src.lower(), dst.lower()
    if s in temps and d in temps:
        if s in ('c', 'celsius', '℃') and d in ('f', 'fahrenheit', '℉'):
            return f"{value} 摄氏度 = {round(value * 9 / 5 + 32, 2)} 华氏度"
        if s in ('f', 'fahrenheit', '℉') and d in ('c', 'celsius', '℃'):
            return f"{value} 华氏度 = {round((value - 32) * 5 / 9, 2)} 摄氏度"
    return f"这两个单位我换不了：{src} → {dst}（支持长度/重量/面积/数据/温度）"


def tool_roll(arg):
    spec = arg.get('spec', arg.get('dice', '1d6')) if isinstance(arg, dict) else str(arg or '1d6')
    spec = str(spec).strip().lower()
    m = re.fullmatch(r'(\d{1,3})\s*d\s*(\d{1,4})([+-]\d{1,4})?', spec)
    if not m:
        return f"骰子格式没看懂：{spec}，比如 2d6 或 1d20+3。"
    n, sides, mod = int(m.group(1)), int(m.group(2)), int(m.group(3) or 0)
    if n < 1 or n > 50 or sides < 2 or sides > 1000:
        return '骰子数量或面数超出范围（最多 50 个、每个最多 1000 面）。'
    rolls = [random.randint(1, sides) for _ in range(n)]
    total = sum(rolls) + mod
    detail = ', '.join(map(str, rolls))
    mod_str = f" {mod:+d}" if mod else ''
    return f"掷 {n}d{sides}{mod_str}：{detail} → 合计 {total}"


def tool_choose(arg):
    if isinstance(arg, dict):
        items = arg.get('items', arg.get('options', []))
    else:
        items = arg
    if isinstance(items, str):
        items = [x.strip() for x in re.split(r'[,，、;；\n]', items) if x.strip()]
    if not isinstance(items, (list, tuple)) or not items:
        return '没给选项。'
    pick = random.choice(list(items))
    return f"我替你选了：{pick}（共 {len(items)} 个选项）"


def tool_flip(arg=None):
    return random.choice(['正面', '反面']) + '！'


def tool_random(arg=None):
    lo, hi = 1, 100
    if isinstance(arg, dict):
        try:
            lo = int(arg.get('min', 1))
            hi = int(arg.get('max', 100))
        except Exception:
            pass
    if lo > hi:
        lo, hi = hi, lo
    return f"随机数：{random.randint(lo, hi)}（范围 {lo}-{hi}）"


# ---------- 天气（免费公开服务，只传城市名） ----------

_WEATHER_CODES = {
    0: '晴', 1: '晴间多云', 2: '多云', 3: '阴',
    45: '有雾', 48: '冻雾',
    51: '小毛毛雨', 53: '毛毛雨', 55: '大毛毛雨',
    56: '冻毛毛雨', 57: '强冻毛毛雨',
    61: '小雨', 63: '中雨', 65: '大雨',
    66: '冻雨', 67: '强冻雨',
    71: '小雪', 73: '中雪', 75: '大雪', 77: '雪粒',
    80: '阵雨', 81: '中阵雨', 82: '强阵雨',
    85: '阵雪', 86: '强阵雪',
    95: '雷阵雨', 96: '雷阵雨伴冰雹', 99: '强雷阵雨伴冰雹',
}


def tool_weather(arg):
    city = arg.get('city', arg.get('place', '')) if isinstance(arg, dict) else str(arg or '')
    city = str(city).strip()
    if not city:
        return '告诉我城市名，我才能查天气。'
    try:
        geo_url = ('https://geocoding-api.open-meteo.com/v1/search?name='
                   + urllib.parse.quote(city) + '&count=1&language=zh&format=json')
        req = urllib.request.Request(geo_url, headers={'User-Agent': 'Mozilla/5.0'})
        with urllib.request.urlopen(req, timeout=12) as resp:
            geo = json.loads(resp.read().decode('utf-8'))
        results = geo.get('results') or []
        if not results:
            return f'没找到「{city}」这个地方，换个城市名试试。'
        place = results[0]
        lat, lon = place['latitude'], place['longitude']
        name = place.get('name', city)
        w_url = (f'https://api.open-meteo.com/v1/forecast?latitude={lat}&longitude={lon}'
                 '&current=temperature_2m,relative_humidity_2m,weather_code,wind_speed_10m&timezone=auto')
        req2 = urllib.request.Request(w_url, headers={'User-Agent': 'Mozilla/5.0'})
        with urllib.request.urlopen(req2, timeout=12) as resp:
            data = json.loads(resp.read().decode('utf-8'))
        cur = data.get('current') or {}
        desc = _WEATHER_CODES.get(cur.get('weather_code'), '天气多变')
        return (f"{name}现在{desc}，气温 {cur.get('temperature_2m')}°C，"
                f"湿度 {cur.get('relative_humidity_2m')}%，"
                f"风速 {cur.get('wind_speed_10m')} km/h。")
    except Exception as e:
        return f'天气没查到：{type(e).__name__}: {e}'


# ---------- 注册表 ----------

TOOLS = {
    'time':      (tool_time,      '{}', '当前日期、时间和星期'),
    'weather':   (tool_weather,   '{"city":"北京"}', '查城市实时天气（免费公开服务，需联网）'),
    'countdown': (tool_countdown, '{"date":"YYYY-MM-DD"}', '距离某个日期还有几天/过去几天'),
    'calc':      (tool_calc,      '{"expr":"算式"}', '数学计算，如 (23+45)*2、sqrt(16)'),
    'convert':   (tool_convert,   '{"value":100,"from":"公里","to":"米"}', '单位换算（长度/重量/面积/数据/温度）'),
    'roll':      (tool_roll,      '{"spec":"2d6"}', '掷骰子，如 1d6、2d6、1d20+3'),
    'choose':    (tool_choose,    '{"items":["选项A","选项B"]}', '从多个选项里随机选一个'),
    'flip':      (tool_flip,      '{}', '抛硬币，正面或反面'),
    'random':    (tool_random,    '{"min":1,"max":100}', '生成指定范围的随机整数'),
}

# GitHub 只读工具（可选 Token，无 Token 也能查公开数据）
try:
    import github_tools
    TOOLS.update(github_tools.TOOLS)
except Exception as _e:
    print('[tools] GitHub 工具未加载:', _e)

CALL_RE = re.compile(r'<<TOOL\s*\|\s*([a-zA-Z_]+)\s*\|\s*(\{.*?\})\s*>>', re.S)


def prompt_text():
    lines = [
        '【你的本地小工具】',
        '你可以用下面的工具查信息、算数、随机决定。需要时在回复里单独写一行标记（不要加在句子中间），系统会替你执行并把结果告诉你，然后你再用自己的话回答主人。',
        '标记格式：<<TOOL|工具名|参数JSON>>',
        '可用工具：',
    ]
    for name, (_fn, usage, desc) in TOOLS.items():
        lines.append(f'- {name}：{desc}　参数：{usage}')
    lines += [
        '规则：一次最多调用 2 个工具；不要编造工具结果；没必要时别调用，正常聊天就行；',
        '调用标记输出后，本轮不要写其它内容，等系统把结果给你再回答。',
    ]
    return '\n'.join(lines)


def parse_calls(text, max_calls=2):
    out = []
    for m in CALL_RE.finditer(str(text or '')):
        name = m.group(1).strip().lower()
        if name not in TOOLS:
            continue
        try:
            import json
            arg = json.loads(m.group(2))
        except Exception:
            arg = {}
        out.append((name, arg))
        if len(out) >= max_calls:
            break
    return out


def call(name, arg=None):
    entry = TOOLS.get(str(name).strip().lower())
    if not entry:
        return f'没有这个工具：{name}'
    fn = entry[0]
    try:
        result = fn(arg) if arg is not None else fn()
    except Exception as e:
        result = f'工具出错了：{type(e).__name__}: {e}'
    return str(result).strip()


if __name__ == '__main__':
    tests = [
        ('time', None),
        ('countdown', {'date': '2026-12-25'}),
        ('calc', {'expr': '(23+45)*2'}),
        ('calc', {'expr': 'sqrt(16)+pi'}),
        ('convert', {'value': 100, 'from': '公里', 'to': '米'}),
        ('convert', {'value': 100, 'from': 'C', 'to': 'F'}),
        ('roll', {'spec': '2d6+3'}),
        ('choose', {'items': ['吃火锅', '吃烤肉', '吃鱼']}),
        ('flip', None),
        ('random', {'min': 1, 'max': 10}),
    ]
    for n, a in tests:
        print(f'{n:10} -> {call(n, a)}')
    print('parse:', parse_calls('<<TOOL|calc|{"expr":"1+1"}>>'))
