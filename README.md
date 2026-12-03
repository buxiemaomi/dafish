# 🐳 大肥鱼 · 设定与开源资料库

> 一只住在显卡里、爱吃白饭、实力能打却天天摸鱼的蓝色鲸鱼娘。
> 本仓库收集她的**角色设定**、**经典梗**、**表情包图库**，以及一套可本地运行的 **QQ 陪伴机器人**实现。

---

## 📚 这是什么

「大肥鱼 / 蓝色大肥鱼」是网友对 DeepSeek 模型中蓝色鲸鱼形象的昵称。配合「爱吃白饭、实力能打却自称摸鱼」的人设，她成了一个广为流传的二创角色。

这个仓库是非营利粉丝整理站，收录：

- 📖 **角色百科**：设定、性格、形象谱系、发展时间线与衍生梗（[在线浏览](docs/index.html)）
- 🖼️ **表情包图库**：`assets/` 下 13 张 QQ 表情 + 34 张梗图
- 🤖 **QQ 机器人源码**：基于本地 Ollama + OneBot 的陪伴机器人，含防复读过滤器
- 🛠️ **GitHub 工具扩展**：让机器人能在聊天里查仓库、Issue、PR

> ⚠️ 版权说明：角色形象来自社区二创，主流女仆鲸鱼娘原型为画师 **上善无形** 的 OC「溟月」，女仆装设计 **ZipZipPipe**，Q 版 **这个刀子真甜**。图片版权归各自创作者，本站不代授权、不用于商用。

---

## 🚀 快速开始

### 1. 浏览百科页

直接打开 [`docs/index.html`](docs/index.html)，或启用 GitHub Pages 后访问在线版。

### 2. 本地跑机器人（可选）

需要 [Ollama](https://ollama.com/) + 一个本地模型 + OneBot 协议端（如 Lagrange / NapCat）：

```bash
# 1. 准备环境
pip install requests websocket-client

# 2. 拉一个本地模型
ollama pull qwen3:8b

# 3. 配置（复制后改 WS 地址和 QQ 号）
cp config.example.json config.json

# 4. 启动
python bot.py
```

### 3. 让机器人查询 GitHub

在 `config.json` 里可选填 GitHub Token（只读公开数据**不需要**，填了可提高速率限制）：

```json
{ "github_token": "ghp_xxxxxxxxxxxx" }
```

然后就能在 QQ 里问它「查一下 xx 仓库」「最近有什么 issue」。

---

## 📁 目录结构

```
dafish/
├── README.md              # 本文件
├── docs/
│   └── index.html         # 角色百科页（可部署到 GitHub Pages）
├── assets/
│   ├── stickers/          # QQ 表情包（13 张）
│   └── memes/             # 梗图（34 张）
├── guard.py               # 输出过滤器：禁词 + 去重 + 套路打散
├── persona.py             # 大肥鱼人设 prompt
├── memory.py              # SQLite 持久化记忆
├── tools.py               # 本地工具箱（时间/天气/计算/骰子…）
├── github_tools.py        # GitHub 查询工具（新增）
└── bot.py                 # 桥接主程序
```

---

## 🧠 技术要点：如何治住一只爱复读的鱼

8B 小模型有个顽固毛病——同一句话翻来覆去说。本项目踩坑总结出三层防护：

1. **出口过滤**：任何消息发出前，命中禁词的整句丢弃，全丢则用贴吧味兜底句。
2. **记忆去重**：每句发过的话记进小本本，下次相似度 ≥ 0.82 的整句剔除。
3. **记忆入口过滤**（关键）：模型生成的**原稿**在写进对话历史前就先洗干净，否则它会照着被污染的日记本复读——这正是「显卡爆炸」反复出现的真正病根。

详见 [`guard.py`](guard.py) 和 [`bot.py`](bot.py) 的 `call_ollama()`。

---

## 🤝 贡献

表情包新人设、梗百科补充、机器人新工具——欢迎开 Issue 或 PR。请遵守：非商用、尊重原作者版权、不端着。

---

_摸鱼也要有饭吃。🐟_
