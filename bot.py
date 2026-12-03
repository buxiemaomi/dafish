# -*- coding: utf-8 -*-
"""
QQ <-> 本地 Ollama 桥接程序 (OneBot v11)
把 SnowLuma/NapCat 收到的 QQ 消息转给本机 qwen3:8b，再把回复发回 QQ。
支持私聊 + 群聊@机器人，带上下文记忆、智能思考、本地工具和频率限制。
"""
import json
import os
import re
import sys
import time
import urllib.request
import urllib.error
from collections import defaultdict
from datetime import datetime

# 修复 Windows 控制台中文乱码
if sys.platform == 'win32':
    try:
        sys.stdout.reconfigure(encoding='utf-8')
        sys.stderr.reconfigure(encoding='utf-8')
    except Exception:
        pass

import websocket  # websocket-client

# 升级：俏皮人设 + 记忆模块（若导入失败则降级为原逻辑，不影响已跑通的功能）
try:
    import persona as _persona
    import memory as _memory
    _mem = _memory.Memory()
    _ENHANCED = True
except Exception as _e:
    _ENHANCED = False
    print('[warn] 增强模块加载失败，使用基础模式:', _e)

# 升级：本地工具箱（失败则降级为无工具模式）
try:
    import tools as _tools
    _HAS_TOOLS = True
except Exception as _e:
    _HAS_TOOLS = False
    print('[warn] 工具模块加载失败，使用无工具模式:', _e)

# 升级：输出硬过滤器（复读禁词物理拦截；失败则降级为不过滤）
try:
    import guard as _guard
    _HAS_GUARD = True
except Exception as _e:
    _HAS_GUARD = False
    print('[warn] 输出过滤器加载失败:', _e)

# 升级：蓝发大肥鱼表情包（失败则降级为纯文字）
try:
    import sticker as _sticker
    _HAS_STICKER = True
except Exception as _e:
    _HAS_STICKER = False
    print('[warn] 表情模块加载失败，使用纯文字模式:', _e)

BASE = os.path.dirname(os.path.abspath(__file__))
CFG_PATH = os.path.join(BASE, 'config.json')
LOG_PATH = os.path.join(BASE, 'bot.log')
# SnowLuma 的 OneBot 配置目录（按账号分文件 onebot_<uin>.json，含随机 accessToken）
SNOWLUMA_CFG_DIR = os.path.join(os.path.dirname(BASE), 'SnowLuma', 'config')


def read_snowluma_token():
    """从 SnowLuma 的 onebot*.json 自动读取 wsServers 的 accessToken"""
    if not os.path.isdir(SNOWLUMA_CFG_DIR):
        return ''
    import glob
    for cfg_path in sorted(glob.glob(os.path.join(SNOWLUMA_CFG_DIR, 'onebot*.json'))):
        try:
            with open(cfg_path, 'r', encoding='utf-8') as f:
                cfg = json.load(f)
            servers = cfg.get('networks', {}).get('wsServers', [])
            for s in servers:
                token = s.get('accessToken', '')
                if token:
                    return token
        except Exception:
            continue
    return ''


with open(CFG_PATH, 'r', encoding='utf-8') as f:
    CFG = json.load(f)

WS_URL = CFG['ws_url']
# 优先用 config.json 里手填的 token；没填就自动从 SnowLuma 读
ACCESS_TOKEN = str(CFG.get('access_token', '')).strip() or read_snowluma_token()
BOT_QQ = str(CFG.get('bot_qq', '')).strip()
OLLAMA_API = CFG['ollama_api'].rstrip('/')
MODEL = CFG['model']
NO_THINK_PREFIX = CFG.get('no_think_prefix', '')
SMART_THINK = CFG.get('smart_think', True)
THINK_TRIGGER_LEN = int(CFG.get('think_trigger_len', 12))
USE_DB_HISTORY = CFG.get('use_db_history', True)
MAX_HISTORY = int(CFG.get('max_history', 8))
RATE_LIMIT = float(CFG.get('rate_limit_sec', 2))
SYSTEM_PROMPT = CFG.get('system_prompt', '你是一个友好的AI助手。')

histories = defaultdict(list)      # 会话ID -> 消息列表
last_reply = defaultdict(float)    # 会话ID -> 上次回复时间戳

# 需要动脑的问题线索：命中就开启 qwen3 思考模式，否则用快速模式秒回
THINK_HINTS = (
    '为什么', '怎么', '如何', '算', '多少', '几个', '对比', '区别', '分析',
    '如果', '假如', '推荐', '建议', '解释', '意思', '真的', '是否',
    '?', '？', '数学', '计算', '换算', '几号', '几点', '什么时候',
)


def need_think(text):
    """简单寒暄秒回，复杂/正经问题才让模型动脑"""
    if not SMART_THINK:
        return False
    t = str(text or '').strip()
    if len(t) < 4:
        return False
    return any(h in t for h in THINK_HINTS) or len(t) >= THINK_TRIGGER_LEN


def _ollama_chat(system_prompt, history, user_content, fast=False):
    """统一的一次 Ollama 调用；fast=True 时加 /no_think 前缀加速"""
    prompt = str(user_content)
    if fast and NO_THINK_PREFIX and not prompt.startswith(NO_THINK_PREFIX.strip()):
        prompt = NO_THINK_PREFIX + prompt
    msgs = [{'role': 'system', 'content': system_prompt}]
    msgs += list(history)
    msgs.append({'role': 'user', 'content': prompt})
    payload = json.dumps({
        'model': MODEL,
        'messages': msgs,
        'stream': False,
    }).encode('utf-8')
    req = urllib.request.Request(
        OLLAMA_API + '/api/chat', data=payload,
        headers={'Content-Type': 'application/json'}, method='POST')
    with urllib.request.urlopen(req, timeout=180) as resp:
        data = json.loads(resp.read().decode('utf-8'))
    content = (data.get('message') or {}).get('content', '').strip()
    # 去掉模型偶尔残留的思考标签
    content = re.sub(r'<think>.*?</think>', '', content, flags=re.S).strip()
    return content


def log(msg):
    line = f'[{datetime.now().strftime("%H:%M:%S")}] {msg}'
    print(line, flush=True)
    try:
        with open(LOG_PATH, 'a', encoding='utf-8') as f:
            f.write(line + '\n')
    except Exception:
        pass


def strip_cq(text):
    """去掉 CQ 码，提取纯文本"""
    text = re.sub(r'\[CQ:at,[^\]]*\]', '', text)
    text = re.sub(r'\[CQ:[^\]]*\]', '', text)
    return text.strip()


def extract_text(message):
    """兼容 CQ 码字符串 / OneBot 段数组两种消息格式"""
    if isinstance(message, str):
        return strip_cq(message)
    parts = []
    for seg in message if isinstance(message, list) else []:
        if not isinstance(seg, dict):
            continue
        t = seg.get('type')
        data = seg.get('data', {}) or {}
        if t == 'text':
            parts.append(data.get('text', ''))
        # at / image / face 等段忽略
    return strip_cq(''.join(parts))


def _extract_and_remember(user_id, user_text, answer):
    """后台从对话里提取值得长期记住的事（不阻塞主回复）"""
    if not _ENHANCED or not user_id:
        return
    import threading

    def worker():
        try:
            prompt = _persona.PROMPTS['extract_fact'].format(
                user_msg=user_text[:200], bot_msg=answer[:200])
            p = (NO_THINK_PREFIX + prompt) if NO_THINK_PREFIX else prompt
            payload = json.dumps({
                'model': MODEL,
                'messages': [{'role': 'user', 'content': p}],
                'stream': False,
            }).encode('utf-8')
            req = urllib.request.Request(
                OLLAMA_API + '/api/chat', data=payload,
                headers={'Content-Type': 'application/json'}, method='POST')
            with urllib.request.urlopen(req, timeout=90) as resp:
                raw = json.loads(resp.read().decode('utf-8'))
            content = (raw.get('message') or {}).get('content', '').strip()
            # 容错解析 JSON
            m = re.search(r'\{.*?\}', content, re.S)
            if not m:
                return
            info = json.loads(m.group(0))
            if info.get('has_fact') and info.get('fact'):
                _mem.add_fact(user_id, info['fact'], info.get('category', 'other'))
                log(f'🧠 记住了: {info["fact"][:30]}')
        except Exception:
            pass  # 提取失败不影响主流程

    threading.Thread(target=worker, daemon=True).start()


def call_ollama(user_text, session_id, user_id=''):
    """调用本地 Ollama：智能思考 + 工具调用 + 长期记忆 + 重启不失忆"""
    # 增强：人设 + 长期记忆 + 工具说明
    if _ENHANCED:
        ctx = _mem.build_context(user_id) if user_id else ''
        system_prompt = _persona.build_system_prompt(ctx)
    else:
        system_prompt = SYSTEM_PROMPT
    if _HAS_TOOLS:
        system_prompt += '\n\n' + _tools.prompt_text()

    # 重启后从 SQLite 恢复该会话的历史，避免"失忆"
    if _ENHANCED and USE_DB_HISTORY and not histories[session_id]:
        try:
            restored = _mem.get_recent_dialog(session_id, limit=MAX_HISTORY * 2)
            histories[session_id] = restored
            if restored:
                log(f'💾 已从数据库恢复 {len(restored)} 条历史: {session_id}')
        except Exception as e:
            log(f'⚠️ 历史恢复失败: {e}')

    history = histories[session_id][-MAX_HISTORY:]
    fast = not need_think(user_text)
    log(f'🧠 {"快速模式" if fast else "深度思考模式"}: {user_text[:30]}')
    answer = _ollama_chat(system_prompt, history, user_text, fast=fast)
    if not answer:
        answer = '（模型没有返回内容）'

    # 工具调用：执行后把结果喂回模型，让它用鱼口吻说出来
    if _HAS_TOOLS:
        calls = _tools.parse_calls(answer)
        if calls:
            results = []
            for name, arg in calls:
                log(f'🔧 调用工具: {name} {arg}')
                results.append(f'{name}: {_tools.call(name, arg)}')
            tool_note = (
                '主人刚才问：' + user_text + '\n' +
                '工具查到的结果：' + '；'.join(results) + '\n' +
                '请用大肥鱼的口吻，把结果自然地说给主人听。'
                '时间和数字必须和工具结果完全一致，不许改写、四舍五入或自行换算。'
                '别提"工具"两个字，别输出标记，简洁自然。'
            )
            try:
                second = _ollama_chat(system_prompt, history, tool_note, fast=True)
                if second:
                    answer = second
            except Exception as e:
                log(f'⚠️ 工具结果整理失败: {e}')
                answer = '；'.join(results)

    # 【关键】记忆入口过滤：先把禁词洗掉，再写进内存历史和数据库。
    # 否则原始禁词原稿会进记忆，下一轮模型照着复读，形成"回声室"。
    if _HAS_GUARD:
        before = answer
        answer = _guard.sanitize(answer)
        if answer != before:
            log(f'🛡️ 记忆入口已净化: {before[:40]} → {answer[:40]}')

    # 记录上下文（不把工具标记存进历史）
    clean_user = user_text
    clean_answer = answer
    if _HAS_TOOLS and _tools.parse_calls(answer):
        clean_answer = '（已通过工具查询后回答）'
    histories[session_id].append({'role': 'user', 'content': clean_user})
    histories[session_id].append({'role': 'assistant', 'content': clean_answer})
    if len(histories[session_id]) > MAX_HISTORY * 2:
        histories[session_id] = histories[session_id][-(MAX_HISTORY * 2):]

    # 增强：持久化对话 + 后台提取事实
    if _ENHANCED:
        _mem.add_dialog(session_id, 'user', clean_user)
        _mem.add_dialog(session_id, 'assistant', clean_answer)
        _extract_and_remember(user_id, user_text, answer)  # 已净化，别从禁词里提取事实
    return answer


def send_action(ws, action, params, echo=None):
    pkg = {'action': action, 'params': params}
    if echo:
        pkg['echo'] = echo
    ws.send(json.dumps(pkg, ensure_ascii=False))


def reply(ws, event, text, user_text=''):
    """根据事件类型回复私聊或群聊；命中关键词时附带大肥鱼表情包"""
    # 硬过滤：复读禁词（显卡温度/助手/便宜货）命中即抹除，prompt 之外的最后防线
    if _HAS_GUARD and _guard.is_banned(text):
        old = text
        text = _guard.sanitize(text)
        log(f'🛡️ 已拦截复读禁词: {old[:40]} → {text[:40]}')
    message = text
    if _HAS_STICKER:
        try:
            _txt, segs = _sticker.attach(user_text, text)
            # 只有匹配到表情才组装成消息段数组，否则保持纯文本
            if segs:
                parts = [{'type': 'text', 'data': {'text': text}}] + segs
                message = parts
                log(f'🎴 附带表情: {len(segs)} 张')
        except Exception as e:
            log(f'⚠️ 表情附加失败: {e}')
    if event.get('message_type') == 'private':
        uid = event.get('user_id')
        send_action(ws, 'send_private_msg', {'user_id': uid, 'message': message})
    elif event.get('message_type') == 'group':
        gid = event.get('group_id')
        send_action(ws, 'send_group_msg', {'group_id': gid, 'message': message})


def handle_event(ws, event):
    if event.get('post_type') != 'message':
        return
    msg_type = event.get('message_type')
    if msg_type not in ('private', 'group'):
        return

    user_id = str(event.get('user_id', ''))
    if BOT_QQ and user_id == BOT_QQ:
        return  # 忽略自己发的消息，避免死循环

    text = extract_text(event.get('message', ''))
    if not text:
        return

    # 群聊必须 @机器人 才回复
    if msg_type == 'group':
        msg = event.get('message', '')
        mentioned = False
        if isinstance(msg, list):
            for seg in msg:
                if isinstance(seg, dict) and seg.get('type') == 'at' \
                        and str((seg.get('data') or {}).get('qq', '')) == BOT_QQ:
                    mentioned = True
        elif BOT_QQ and f'[CQ:at,qq={BOT_QQ}]' in msg:
            mentioned = True
        if not mentioned:
            return

    session_id = f'{msg_type}:{event.get("group_id") if msg_type == "group" else user_id}'

    now = time.time()
    if now - last_reply[session_id] < RATE_LIMIT:
        log(f'⏭ 频率限制，跳过: {session_id}')
        return
    last_reply[session_id] = now

    who = event.get('sender', {}).get('nickname', user_id)
    log(f'📨 {session_id} {who}: {text[:60]}')
    try:
        answer = call_ollama(text, session_id, user_id=user_id)
        reply(ws, event, answer, user_text=text)
        log(f'✅ 已回复 {session_id}: {answer[:60]}')
    except Exception as e:
        log(f'❌ 处理失败: {type(e).__name__}: {e}')
        reply(ws, event, '抱歉，我这边出了点问题，请稍后再试～')


def main():
    log('=' * 50)
    log(f'QQ 桥接程序启动 | WS={WS_URL} | 模型={MODEL}')
    log(f'🔑 accessToken: {"已自动读取 (" + ACCESS_TOKEN[:8] + "...)" if ACCESS_TOKEN else "未设置"}')
    log(f'🧠 智能思考={"开" if SMART_THINK else "关"} | 🔧 工具={len(_tools.TOOLS) if _HAS_TOOLS else 0}个 | 🎴 表情={len(_sticker.STICKERS) if _HAS_STICKER else 0}张 | 💾 数据库历史={"开" if USE_DB_HISTORY else "关"}')
    if not BOT_QQ:
        log('⚠️  config.json 里 bot_qq 还没填，群聊@识别会失效（私聊不受影响）')
    log('=' * 50)

    # 启动主动陪伴引擎（独立线程 + 独立 WS 连接）
    if _ENHANCED:
        try:
            import companion
            import threading
            threading.Thread(target=companion.loop, daemon=True).start()
            log('🐟 主动陪伴引擎已随进程启动')
        except Exception as e:
            log(f'⚠️ 陪伴引擎启动失败: {e}')

    # WebSocket 握手头：带 Bearer token 鉴权
    header = []
    if ACCESS_TOKEN:
        header.append(f'Authorization: Bearer {ACCESS_TOKEN}')

    while True:
        try:
            # 本地 WS 必须绕过环境代理（工作台可能注入坏代理导致 502）
            _proxy_keys = ['http_proxy', 'https_proxy', 'HTTP_PROXY', 'HTTPS_PROXY',
                           'all_proxy', 'ALL_PROXY']
            _saved_proxy = {k: os.environ.pop(k, None) for k in _proxy_keys}
            try:
                ws = websocket.create_connection(WS_URL, timeout=30, header=header)
            finally:
                for _k, _v in _saved_proxy.items():
                    if _v is not None:
                        os.environ[_k] = _v
            log(f'🔗 已连接 OneBot: {WS_URL}')
            while True:
                raw = ws.recv()
                if not raw:
                    continue
                try:
                    pkg = json.loads(raw)
                except Exception:
                    continue
                # 处理心跳 / 事件
                if pkg.get('post_type') == 'meta_event':
                    continue
                if pkg.get('retcode') is not None and 'echo' in pkg:
                    continue
                handle_event(ws, pkg)
        except Exception as e:
            log(f'🔌 连接断开: {type(e).__name__}: {e}；3 秒后重连...')
            time.sleep(3)


if __name__ == '__main__':
    main()
