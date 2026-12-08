# StickerRetort — 微信表情包智能回怼 🎯

[![Python](https://img.shields.io/badge/Python-3.11%2B-blue)](https://python.org)
[![License](https://img.shields.io/badge/License-MIT-green)](LICENSE)
[![Windows 测试](https://github.com/Gaster67/sticker_retort/actions/workflows/windows-tests.yml/badge.svg)](https://github.com/Gaster67/sticker_retort/actions/workflows/windows-tests.yml)

Windows 桌面应用。截取微信聊天窗口，识别对方（和自己）发出的表情包，用 **CLIP + FAISS** 向量检索从 6000+ 表情库中匹配回怼候选，一键发送。

> 🧠 AI 理解表情包语义，不是关键词匹配，不是文件名校验。

---

## 特性

- 🔍 **一键检测** — 点击右下角面板按钮，截屏识别当前聊天窗口所有表情包
- 🧠 **CLIP 向量匹配** — ViT-B/32 多模态模型，理解表情包的视觉语义
- 🎯 **双区推荐** — 对抗区（视觉相近 + 情绪重排序）与相似区（同主题变体），每区默认最多 3 个候选
- 🖼️ **双边检测** — 自己发的和对方发的表情包都能识别
- 🪟 **悬浮结果面板** — 右下角弹出无边框置顶窗口，点击即发送，Esc 关闭
- ⚙ **可视化设置** — 冷却时间、匹配阈值、每区候选数、面板超时和自定义表情目录会保存到本机
- 🛡️ **防重复** — 当前截图内去重，过滤本次运行已发送的候选，并在发送后进入冷却
- 📦 **6,140 张 ChineseBQB 预建索引** — 准备原图素材后可直接检索，无需重新编码

---

## 界面示意

```
┌──────────────────────────┐     ┌──────────────────────────────┐
│  😈 StickerRetort    _ ✕ │     │  😈 识别到 2 个表情包         │
│  ┌────────────────────┐  │     │  ┌──────────────────────────┐ │
│  │  🔍 检测表情包      │  │     │  │ 📌 #1     😈对抗  🐱相似 │ │
│  └────────────────────┘  │     │  │ [贴图]    [😏][😤][🫤]   │ │
│     ⚙ 设置    退出       │     │  │           [😼][🙄][😑]   │ │
└──────────────────────────┘     │  ├──────────────────────────┤ │
  迷你控制面板（右下角置顶）        │  │ 📌 #2     😈对抗  🐱相似 │ │
                                  │  │ [贴图]    [😡][🤬][👊]   │ │
                                  │  │           [💢][😠][🖕]   │ │
                                  │  └──────────────────────────┘ │
                                  │  🔄 重新识别      ✕ 关闭     │
                                  └──────────────────────────────┘
                                    回怼候选面板（右下角滑入）
```

---

## 原理

```
微信截图 → 背景色自适应检测 → 连通分量提取 → 尺寸/纹理过滤
                                              ↓
                                    CLIP ViT-B/32 图像编码
                                              ↓
                      ┌───────────────────────┴──────────────────────┐
                      ↓                                              ↓
              相似区 (Similar)                               对抗区 (Aggressive)
         图像向量 → FAISS 检索                          图像向量 → 宽网30候选
              top-3 最相似                          → 情绪文本重排序 → top-3
                      └───────────────────────┬──────────────────────┘
                                              ↓
                                    去重 + 过滤已发送 → 结果面板
```

**对抗区新设计**：不再用固定情绪词盲搜，而是先以输入图片为锚点找视觉相近的候选池（30 个），再用情绪文本（"不屑""反击""嫌弃""碾压""嘲笑""冷漠"）做重排序。每次输入不同，对抗结果不同。

---

## 安装

在 Windows 10 或 11 上安装 Git 和 Python 3.11 或 3.12，然后在 PowerShell 中运行：

```powershell
git clone https://github.com/Gaster67/sticker_retort.git
cd sticker_retort
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

### 准备推荐库

向量索引随项目提供。需要把与索引对应的 ChineseBQB 原图检出到 `data/builtin_stickers/ChineseBQB`，首次下载约 1.1 GB。请在项目根目录运行：

```powershell
$stickerDir = 'data/builtin_stickers/ChineseBQB'
git init $stickerDir
git -C $stickerDir fetch --depth 1 https://github.com/zhaoolee/ChineseBQB.git 708c7dfe0b30715a46a7932b66572d73ae0df220
git -C $stickerDir checkout --detach FETCH_HEAD
```

每条命令成功后再运行下一条。也可以直接启动应用，在「设置 → 自定义表情目录」添加自己的图片目录。应用会在下次检测时将这些图片加入当次运行的索引。

第一次检测到可匹配的表情时，应用在后台加载 CLIP ViT-B/32。模型未缓存时会下载约 605 MB 的权重。

> 如果 HuggingFace 访问受限：
> ```powershell
> $env:HF_ENDPOINT="https://hf-mirror.com"
> ```

### 依赖

| 组件 | 用途 |
|------|------|
| `open_clip_torch` | CLIP 多模态编码 |
| `faiss-cpu` | 高性能向量检索 |
| `PySide6` | 桌面 UI（迷你面板 + 结果弹窗） |
| `Pillow` | 图像处理 |
| `pywin32` | Windows 窗口截图 |
| `numpy` | 数值计算 |

---

## 使用

```powershell
.\.venv\Scripts\python.exe main.py
```

1. 右下角出现 **迷你控制面板**（可拖拽移动）
2. 打开要检测的微信聊天窗口，保持聊天区域可见
3. 点击 **「🔍 检测表情包」** → 按钮变灰显示「⏳ 正在检测中...」
4. 检测完成 → 右下角滑出 **回怼候选面板**
5. 确认微信仍在原聊天中，点击候选表情即可触发发送。发送会替换系统剪贴板中的内容。若窗口切换或剪贴板出错，候选面板会保留错误提示，便于重试
6. 按 `Esc` 或点击「✕ 关闭」→ 面板消失

在「设置」中可以调整冷却时间、最低匹配分数、每区候选数、面板超时和表情目录。保存后，下次检测采用新设置。默认只在内存中处理微信截图。

---

## 项目结构

```
sticker_retort/
├── main.py                  # 入口：组件初始化 + 信号连接 + 事件循环
├── config.py                # 默认参数与用户设置
├── requirements.txt
├── engine/                  # 核心引擎
│   ├── recognizer.py        # 截屏与单帧表情识别
│   ├── layout_analyzer.py   # 连通分量检测 + 贴图/文字判别
│   ├── matcher.py           # 双区检索：相似区 + 对抗区（情绪重排序）
│   ├── clip_encoder.py      # CLIP ViT-B/32 图像/文本编码封装
│   ├── sender.py            # Windows 剪贴板模拟发送
│   ├── cooldown.py          # 感知哈希去重 + 冷却管理
│   └── monitor.py           # [保留] 旧版自动监控循环
├── data/
│   ├── sticker_index.py     # FAISS 索引管理（构建/搜索/保存/加载）
│   ├── index.faiss          # 6140 张预构建向量索引
│   ├── paths.json           # 索引 → 文件路径映射
│   └── build_builtin_index.py  # 索引构建脚本
├── ui/                      # PySide6 界面
│   ├── mini_window.py       # 迷你控制面板（可拖拽、置顶、无边框）
│   ├── multi_sticker_panel.py  # 多贴图回怼候选面板
│   ├── settings_window.py   # 可视化设置对话框
│   ├── floating_panel.py    # [保留] 旧版单贴图面板
│   └── system_tray.py       # [保留] 旧版系统托盘
├── tests/                   # 单元与集成测试
└── data/builtin_stickers/   # 本地表情素材目录，按安装说明准备
```

---

## 开发

```powershell
.\.venv\Scripts\python.exe -m pip install pytest
# 无需模型权重的 Windows 单元与集成测试，同 GitHub Actions
.\.venv\Scripts\python.exe -m pytest tests -q --ignore=tests/test_clip_encoder.py
# 运行真正的 CLIP 编码测试，使用 CPU，首次运行会下载权重
.\.venv\Scripts\python.exe -m pytest tests/test_clip_encoder.py -q
# 可选：把重新生成的索引输出到临时目录
.\.venv\Scripts\python.exe -m data.build_builtin_index --output (Join-Path $env:TEMP 'sticker-retort-index')
```

---

## 技术栈

| 层 | 技术 |
|----|------|
| AI | CLIP ViT-B/32（open_clip_torch） |
| 检索 | FAISS IndexFlatIP（内积 = 余弦相似度） |
| UI | PySide6（Qt for Python） |
| 截图 | pywin32 + Pillow ImageGrab |
| 发送 | Windows 剪贴板 + 模拟粘贴 |
| 平台 | Windows 10/11 |
| 语言 | Python 3.11+ |

---

## TODO

- [ ] 全局快捷键触发检测
- [ ] 全自动模式（检测到新表情包自动发送最佳回怼）
- [ ] 表情包管理面板（索引增删、标签编辑）
- [ ] macOS 支持
- [ ] 自定义情绪关键词

---

## License

MIT © 2026 Gaster67

---

## 致谢

- [ChineseBQB](https://github.com/zhaoolee/ChineseBQB) — 开源中文表情包库
- [OpenCLIP](https://github.com/mlfoundations/open_clip) — 开源 CLIP 实现
- [FAISS](https://github.com/facebookresearch/faiss) — Facebook AI 向量检索库
