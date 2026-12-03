# -*- coding: utf-8 -*-
"""
输出硬过滤器 guard.py v2 —— prompt 之外的物理防线。
两层防护：
  1) 禁词黑名单：显卡温度/助手/便宜货/显卡爆炸等复读梗，命中整句丢弃
  2) 说过的话去重：每句发出去的短句记入 speak_log.json，下次生成时
     与历史高度相似的短句直接剔除——防止兜底句/好句子自己变成新复读源
"""
import difflib
import json
import os
import random
import re

BASE = os.path.dirname(os.path.abspath(__file__))
LOG_PATH = os.path.join(BASE, 'speak_log.json')
MSG_PATH = os.path.join(BASE, 'speak_msgs.json')  # 消息级记录（套路打散用）
MAX_LOG = 300

# 命中任一模式 → 整句丢弃
BANNED = [
    re.compile(r'助手'),
    re.compile(r'显卡.{0,15}温度'),
    re.compile(r'温度.{0,15}显卡'),
    re.compile(r'显卡.{0,15}\d+\s*度'),
    # 显卡 + 硬件灾难动词：气到显卡爆炸/显卡烧了/冒烟/满载…整句丢弃
    re.compile(r'显卡.{0,15}(爆炸|炸|爆|烧|烫|冒烟|冒火|崩|烤焦|发烫|风扇|满载|占用率)'),
    re.compile(r'(气到|气炸|弄炸|烧了|烤焦).{0,10}显卡'),
    re.compile(r'温度'),
    re.compile(r'[0-9一二三四五六七八九十]+\s*度'),
    re.compile(r'便宜货'),
]

# 按中文标点切句（含逗号，保留标点）
_SENT = re.compile(r'[^，,。！？!?~～\n]+[，,。！？!?~～\n]?')

# 大兜底句池：随机抽 + 用过的自动避开，避免兜底句自己成复读源
FALLBACKS = [
    '笑死，这问题也太水了吧',
    '（吐泡泡）溜了溜了，本鱼去水群了',
    '就这？菜就多练 233',
    '（歪头）说点新鲜的呗',
    '蚌埠住了，你这问题给的',
    '（扒拉一口白饭）先让我把饭吃完',
    '典中典，又是这种问题',
    '（拍鳍）我赌五毛你也不知道答案',
    '麻了，本鱼懒得理你',
    '（缩成一团）让我静静',
    '2333，你是来搞笑的吧',
    '（翘呆毛）本鱼大人今天心情不错',
    '绝了，这都能问出来',
    '（翻了个身）不想说话，只想摸鱼',
    '666，给你满分不怕你骄傲',
    '（戳手指）你猜啊，你猜猜看',
]


def _load_log():
    try:
        data = json.load(open(LOG_PATH, encoding='utf-8'))
        return data[-MAX_LOG:] if isinstance(data, list) else []
    except Exception:
        return []


_seen = _load_log()

try:
    _msgs = json.load(open(MSG_PATH, encoding='utf-8'))[-MAX_LOG:]
except Exception:
    _msgs = []


def _save_log():
    try:
        json.dump(_seen[-MAX_LOG:], open(LOG_PATH, 'w', encoding='utf-8'), ensure_ascii=False)
        json.dump(_msgs[-MAX_LOG:], open(MSG_PATH, 'w', encoding='utf-8'), ensure_ascii=False)
    except Exception:
        pass


def _norm(s):
    """归一化：去括号动作/标点/emoji，只留文字数字，用于相似度比较"""
    s = re.sub(r'[（(][^）)]*[）)]', '', s)       # 去括号动作
    s = re.sub(r'[^\w\u4e00-\u9fff]', '', s)     # 去标点/emoji/空格
    return s.lower()


def _is_duplicate(sent):
    """短句是否与'说过的话'高度相似（>=7字才判，避免误杀常用语）"""
    n = _norm(sent)
    if len(n) < 7:
        return False
    for prev in reversed(_seen[-100:]):
        p = _norm(prev)
        if len(p) < 7:
            continue
        if n in p or p in n:
            return True
        if difflib.SequenceMatcher(None, n, p).ratio() >= 0.82:
            return True
    return False


def is_banned(text):
    """文本是否含禁词"""
    return bool(text) and any(p.search(str(text)) for p in BANNED)


def _fresh_fallback():
    """抽一条没说过的兜底句"""
    fresh = [f for f in FALLBACKS if not _is_duplicate(f)]
    return random.choice(fresh or FALLBACKS)


# 高频套路检测：这些开头/动作最近用太多次就强制换
_OPENERS = {
    '你知道吗': ['跟你说个事', '诶我跟你说', '说个冷知识', '考你个问题'],
    '我可是': ['老实说', '讲真', '反正吧', '不瞒你说'],
    '说真的': ['老实说', '讲真', '不瞒你说', '咳'],
    '有一说一': ['讲真', '老实说', '不瞒你说'],
    '讲道理': ['老实说', '讲真', '反正吧'],
}
_ACTIONS = ['甩尾巴', '吐泡泡', '晃了晃鲸尾', '翻了个身', '托腮眯眼']


def _overused(token):
    """某个套路词在最近 4 条'消息'里出现 >= 2 次 → 视为用滥了"""
    recent = _msgs[-4:]
    return sum(1 for m in recent if token in m) >= 2


def _break_habit(text):
    """打散被用滥的开头/动作套路：把用滥的词换个说法"""
    out = text
    # 开头套路：每个词只处理一次
    for token, alternatives in _OPENERS.items():
        if token in out and _overused(token):
            out = out.replace(token, random.choice(alternatives), 1)
    # 动作套路：用滥的动作括号换成没用滥的
    for act in _ACTIONS:
        if _overused(act):
            out = re.sub(r'（[^）]*' + re.escape(act) + r'[^）]*）',
                         lambda m: random.choice(['（歪头）', '（拍鳍）', '（翘呆毛）', '（撑着下巴）', '（眯眼笑）']),
                         out, count=1)
    return out


def sanitize(text, fallback=True, record=True):
    """
    清洗文本：
      1) 含禁词的整句丢弃
      2) 与历史'说过的话'高度相似的整句丢弃
      3) 全被丢弃 → 换一条没说过的兜底句
      4) 打散用滥的开头/动作套路
      5) 记录本次输出，供下次去重
    """
    if not text:
        return text
    sents = [s for s in _SENT.findall(str(text)) if s.strip()]
    kept = []
    for s in sents:
        if is_banned(s) or _is_duplicate(s):
            continue
        kept.append(s)
    if not kept:
        out = _fresh_fallback() if fallback else ''
    else:
        out = ''.join(kept).strip()
        if fallback and len(_norm(out)) < 4:
            out = _fresh_fallback()
    if out:
        out = _break_habit(out)
    if record and out:
        for s in _SENT.findall(out):
            if len(_norm(s)) >= 4:
                _seen.append(s)
        _msgs.append(out)
        _save_log()
    return out


def stats():
    return {'seen': len(_seen), 'fallbacks': len(FALLBACKS)}


if __name__ == '__main__':
    tests = [
        '（晃饭碗）不过显卡温度都快到40度了，别叫我助手，真当我是便宜货啊？',
        '要不咱用烤鱼的香气当Wi-Fi密码？我可是会炸毛的！',
        '今天累不累啊，笨蛋主人？别熬太晚，不然我这条鱼可是要生气的',
        '笑死，这问题也太水了吧',
    ]
    for t in tests:
        print('原文:', t)
        print('清洗:', sanitize(t))
        print()
    print('统计:', stats())
