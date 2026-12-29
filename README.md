# 四叶草课程助手（Clover Course Helper）

一个基于 **tkinter + Playwright** 的桌面小工具，用来在浏览器里自动播放在线课程视频：自动打开下一节、注入倍速、防暂停、按心跳读取进度、播完刷新同步学时，全部跑完自动停止。

最初是为了把重复的挂课操作交给程序，纯自用。代码约 600 行，单文件，无网络服务端。

> ⚠️ **请先读免责声明**：这类自动化会绕过平台对「有效学习行为」的检测，使用与公开分发都可能违反平台用户协议。请自行评估风险。

---

## 功能

| 模块 | 说明 |
|---|---|
| 界面 | 750×700 固定窗口，倍速下拉、进度条、滚动日志、三个功能按钮 |
| 倍速 | 0.5 / 1.0 / 1.5 / 2.0，切换后立即作用于当前视频（默认 1.0） |
| 自动续播 | 注入 JS 监听 `pause` / `waiting`，被暂停自动拉回播放 |
| 长视频适配 | 首次读到 `duration` 后按「时长 × 1.3」设定该节最大等待时长，10 分钟到 2 小时的课都能跑完 |
| 卡顿重试 | 连续 15 次（约 15 秒）`currentTime` 不动，强制 `play()` 续播 |
| 学时同步 | 每节播完自动 `reload` 课程页，触发平台学时上报 |
| 自动翻页 | 当前页没有【开始学习】按钮时点【下一页】，全部刷完弹窗提示并停止 |
| 登录态保留 | `launch_persistent_context` 复用 `browser_data/single_account`，登录一次后续免登录 |
| 重启助手 | 一键关浏览器 + 清空 `browser_data`，用于换账号或登录失效 |

登录、验证码仍然**人工完成**，程序不碰账号密码。

---

## 目录结构

```
.
├── auto.py              # 全部逻辑（界面 + 刷课流程）
├── requirements.txt
├── build.bat            # 一键打包成单文件 exe
├── .gitignore
├── LICENSE
└── browser_data/        # 运行时自动生成，存放 Chromium 登录态（勿提交！）
    └── single_account/
```

---

## 快速开始

```bash
pip install -r requirements.txt
playwright install chromium

python auto.py
```

操作流程：

1. 点【启动全自动刷课】
2. 程序拉起 Chromium 并跳到课程页
3. **手动**输入账号密码、验证码登录
4. 把页面切到【未完成课程】列表
5. 回到程序窗口，弹窗里点【确定】
6. 之后全自动：逐节播放 → 同步学时 → 翻页 → 全部完成后弹窗停止

中途想停，点【重启助手】。

---

## 配置

改 `auto.py` 顶部的常量即可：

```python
MY_COURSE_URL   = '...'      # 课程列表页地址
USER_DATA_DIR   = './browser_data/single_account'   # 登录态目录
DEFAULT_PLAYBACK_RATE = 1.0   # 默认倍速
MAX_LOG_LINES   = 500         # 日志保留行数
GLOBAL_MAX_WAIT = 10800       # 单节硬上限 3 小时（秒）
TIMEOUT_BUFFER  = 1.3         # 视频时长倍数
STUCK_THRESHOLD = 15          # 卡顿判定次数
```

页面元素是靠文本定位的（`text=开始学习`、`text=下一页`），换平台的话改这三处：

- `MY_COURSE_URL`
- `study_one_lesson()` 里的 `text=开始学习`
- `run_single_account()` 里的 `text=开始学习` / `text=下一页`

---

## 打包成 exe

```bat
build.bat
```

等价于：

```bat
pip install -r requirements.txt
playwright install chromium
pyinstaller -F -w -n 四叶草课程助手 auto.py
```

产物在 `dist/`。**`browser_data` 不会被打进 exe**，它跟着 exe 放在同目录下按需生成，所以拷给别人时是干净的全新登录态。

---

## 已知问题

- `study_one_lesson()` 里 `with page.context.expect_page(...) as page_info:` 是**在 with 块内**取 `page_info.value` 的。按 Playwright 同步 API 的语义，值要在 with 退出后才可用；块内取会抛异常并被 `except` 吞成「视频页打开失败」。建议改成先注册 `expect_page`、把点击放进 with 块、块外再取 `.value`。
- 全部依赖文本选择器，平台改版就要跟着改文案。
- 2 倍速有明显风控风险，平台侧可能直接判学时无效。

---

## 免责声明

- 本项目仅供**个人学习与自动化技术研究**使用，不提供任何形式的代刷服务。
- 使用者应自行确认其行为符合所在平台/单位的用户协议与规章制度；因使用本工具造成的学时无效、账号处罚、纪律处理等后果，由使用者自行承担。
- 请勿将本工具用于他人账号、商业牟利或任何违反法律法规的场景。
- 项目不收集、不上传任何用户数据；`browser_data` 中的登录态只保存在本地。

---

## License

MIT，见 [LICENSE](LICENSE)。
