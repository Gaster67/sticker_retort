# StickerRetort — 微信表情包自动回怼

Windows 桌面应用，自动检测微信聊天窗口中的对方表情包，用 AI 匹配回怼表情。

## 特性

- 🖥️ **截屏识别** — 监控微信窗口，检测对方新表情包（仅左侧/对方，忽略自己发的）
- 🧠 **CLIP + FAISS** — AI 语义理解 + 向量检索，毫秒级匹配
- 🎯 **双区推荐** — 对抗区（情绪反击）+ 相似区（同主题变体），各 3 个候选
- 🪟 **悬浮窗候选** — 右下角弹出无边框置顶窗口，点击即发送
- ⚡ **一键全自动** — 切换到全自动模式，匹配最佳直接发送，无感回怼
- 🛡️ **三重防回音壁** — 空间过滤(仅左侧) + 哈希去重(已发不重复) + 冷却窗口(3秒)

## 安装

```bash
pip install -r requirements.txt
```

首次运行会自动下载 CLIP ViT-B/32 模型 (~350MB)。

> **注意：** 如果 HuggingFace 无法访问，请设置镜像：
> ```bash
> export HF_ENDPOINT=https://hf-mirror.com
> ```

## 使用

```bash
cd E:\工作\项目\sticker_retort
python main.py
```

1. 系统托盘出现绿色"怼"字图标
2. 打开微信聊天窗口
3. 对方发表情包 → 右下角弹出候选
4. 点击发送 或 Esc 关闭

### 托盘菜单

- **启动/停止监控** — 暂停截屏分析
- **切换模式** — 弹窗候选 ⇄ 全自动
- **设置** — 调整截屏间隔、冷却时间、匹配阈值等
- **退出** — 关闭程序

## 项目结构

```
sticker_retort/
├── main.py              # 入口
├── config.py            # 全局配置
├── ui/                  # PySide6 UI
│   ├── system_tray.py
│   ├── floating_panel.py
│   └── settings_window.py
├── engine/              # 核心引擎
│   ├── monitor.py       # 监控状态机
│   ├── layout_analyzer.py  # 气泡识别
│   ├── matcher.py       # 双区匹配
│   ├── sender.py        # 模拟发送
│   ├── clip_encoder.py  # CLIP 编码
│   └── cooldown.py      # 去重+冷却
├── data/                # 数据管理
│   ├── sticker_index.py     # FAISS 索引
│   ├── build_builtin_index.py  # 索引构建
│   ├── crawler.py        # 可选爬虫
│   └── builtin_stickers/ # 表情包目录
└── tests/               # 测试
```

## 开发

```bash
# 运行测试（跳过 CLIP 测试）
pytest tests/ -v --ignore=tests/test_clip_encoder.py

# 构建索引
python -m data.build_builtin_index

# 爬虫扩充表情库（需先配置源 URL）
python -m data.crawler --count 200 --output ./data/builtin_stickers
```

## 架构

```
UI 层 (PySide6) → 业务层 (监控/匹配/发送) → AI 层 (CLIP+FAISS) → 平台层 (win32)
```

## 技术栈

Python 3.11+ · PySide6 · open_clip_torch · FAISS · Pillow · pywin32 · pyautogui · imagehash
