# -*- coding: utf-8 -*-
"""持久化记忆：用 SQLite 记住用户提到的事、偏好、对话摘要。纯本地文件。"""
import json
import os
import sqlite3
import time
from datetime import datetime

BASE = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE, 'memory.db')


class Memory:
    def __init__(self, path=DB_PATH):
        self.path = path
        self._init_db()

    def _init_db(self):
        conn = sqlite3.connect(self.path)
        c = conn.cursor()
        # 用户档案：key-value（名字、称呼、偏好等）
        c.execute('''CREATE TABLE IF NOT EXISTS profile (
            user_id TEXT, key TEXT, value TEXT, updated REAL,
            PRIMARY KEY(user_id, key))''')
        # 记住的事：主人提到的具体事情，带跟进状态
        c.execute('''CREATE TABLE IF NOT EXISTS facts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id TEXT, fact TEXT, category TEXT,
            created REAL, followed REAL DEFAULT 0, times INTEGER DEFAULT 0)''')
        # 对话摘要：每个会话的最近对话（长期保存，不同于 bot.py 的内存上下文）
        c.execute('''CREATE TABLE IF NOT EXISTS dialogs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            session TEXT, role TEXT, content TEXT, ts REAL)''')
        conn.commit()
        conn.close()

    # ---------- 用户档案 ----------
    def set_profile(self, user_id, key, value):
        conn = sqlite3.connect(self.path)
        conn.execute('''INSERT OR REPLACE INTO profile(user_id,key,value,updated)
                        VALUES(?,?,?,?)''', (str(user_id), key, str(value), time.time()))
        conn.commit()
        conn.close()

    def get_profile(self, user_id):
        conn = sqlite3.connect(self.path)
        rows = conn.execute('SELECT key,value FROM profile WHERE user_id=?',
                            (str(user_id),)).fetchall()
        conn.close()
        return {k: v for k, v in rows}

    # ---------- 记住的事 ----------
    def add_fact(self, user_id, fact, category='other'):
        fact = str(fact).strip()
        if not fact:
            return False
        conn = sqlite3.connect(self.path)
        # 简单去重：同用户下相同 fact 不重复存
        exists = conn.execute('SELECT id FROM facts WHERE user_id=? AND fact=?',
                              (str(user_id), fact)).fetchone()
        if exists:
            conn.execute('UPDATE facts SET times=times+1 WHERE id=?', (exists[0],))
        else:
            conn.execute('''INSERT INTO facts(user_id,fact,category,created,times)
                            VALUES(?,?,?,?,1)''',
                         (str(user_id), fact, category, time.time()))
        conn.commit()
        conn.close()
        return True

    def get_pending_facts(self, user_id, max_age_hours=24, limit=5):
        """取出还没跟进过、或太久没跟进的事，供主动关心用"""
        cutoff = time.time() - max_age_hours * 3600
        conn = sqlite3.connect(self.path)
        rows = conn.execute('''SELECT id,fact FROM facts
            WHERE user_id=? AND followed < ? ORDER BY created DESC LIMIT ?''',
                            (str(user_id), cutoff, limit)).fetchall()
        conn.close()
        return rows

    def mark_followed(self, fact_id):
        conn = sqlite3.connect(self.path)
        conn.execute('UPDATE facts SET followed=?, times=times+1 WHERE id=?',
                     (time.time(), fact_id))
        conn.commit()
        conn.close()

    def get_recent_facts(self, user_id, limit=8):
        conn = sqlite3.connect(self.path)
        rows = conn.execute('''SELECT fact FROM facts WHERE user_id=?
            ORDER BY created DESC LIMIT ?''', (str(user_id), limit)).fetchall()
        conn.close()
        return [r[0] for r in rows]

    # ---------- 对话记录 ----------
    def add_dialog(self, session, role, content, max_keep=200):
        conn = sqlite3.connect(self.path)
        conn.execute('INSERT INTO dialogs(session,role,content,ts) VALUES(?,?,?,?)',
                     (session, role, str(content)[:2000], time.time()))
        # 每个会话只留最近 max_keep 条
        cnt = conn.execute('SELECT COUNT(*) FROM dialogs WHERE session=?',
                           (session,)).fetchone()[0]
        if cnt > max_keep:
            conn.execute('''DELETE FROM dialogs WHERE session=? AND id IN (
                SELECT id FROM dialogs WHERE session=? ORDER BY id ASC LIMIT ?)''',
                         (session, session, cnt - max_keep))
        conn.commit()
        conn.close()

    def get_recent_dialog(self, session, limit=10):
        conn = sqlite3.connect(self.path)
        rows = conn.execute('''SELECT role,content FROM dialogs WHERE session=?
            ORDER BY id DESC LIMIT ?''', (session, limit)).fetchall()
        conn.close()
        return [{'role': r[0], 'content': r[1]} for r in reversed(rows)]

    def last_interaction(self, user_id):
        """用户上次说话距今多少秒；没记录返回 None"""
        conn = sqlite3.connect(self.path)
        row = conn.execute('''SELECT MAX(ts) FROM dialogs
            WHERE session LIKE ? AND role='user' ''', (f'%:{user_id}',)).fetchone()
        conn.close()
        if not row or row[0] is None:
            return None
        return time.time() - row[0]

    # ---------- 记忆上下文（注入 system prompt） ----------
    def build_context(self, user_id):
        """拼成给模型看的记忆文本"""
        parts = []
        profile = self.get_profile(user_id)
        if profile:
            parts.append('主人档案：' + '；'.join(f'{k}={v}' for k, v in profile.items()))
        facts = self.get_recent_facts(user_id, limit=8)
        if facts:
            parts.append('你记得主人说过的事（自然提起，别像报清单）：' + '；'.join(facts))
        return '\n'.join(parts)

    def stats(self):
        conn = sqlite3.connect(self.path)
        out = {}
        for table in ('profile', 'facts', 'dialogs'):
            out[table] = conn.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0]
        conn.close()
        return out


if __name__ == '__main__':
    m = Memory()
    print('DB:', DB_PATH)
    print('stats:', m.stats())
