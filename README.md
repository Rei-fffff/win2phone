# Win2Phone

把安卓手机变成 Windows 的**第二块显示器**。

不是投屏镜像：Windows 里会真的多出一块屏，窗口可以拖过去，鼠标能从你指定的那条边穿过去，
手机端看到的就是那块屏的完整桌面（有自己的任务栏和壁纸）。

![Windows 10/11](https://img.shields.io/badge/Windows-10%20%2F%2011-0078D6?logo=windows&logoColor=white)
![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)
![Android 8.0+](https://img.shields.io/badge/Android-8.0%2B-3DDC84?logo=android&logoColor=white)
![MIT](https://img.shields.io/badge/License-MIT-2ea44f)

<img src="docs/second-screen.jpg" width="300" alt="手机上的 Windows 第二块屏">

*手机（1080×2400）显示的就是 Windows 里那块虚拟屏：独立壁纸、独立任务栏、右上角「断开」。
画面里的白色箭头是 PC 端合成进视频帧的鼠标光标。*

## 目录

- [它和投屏软件不是一回事](#它和投屏软件不是一回事)
- [功能](#功能)
- [截图](#截图)
- [依赖](#依赖)
- [快速开始](#快速开始)
- [目录结构](#目录结构)
- [操作](#操作)
- [常见问题](#常见问题)
- [已知限制](#已知限制)
- [参与](#参与)
- [许可](#许可)

## 它和投屏软件不是一回事

| 对比项 | scrcpy 之类的投屏 | Win2Phone |
|---|---|---|
| 方向 | 手机 → 电脑 | 电脑 → 手机 |
| 电脑里发生什么 | 没有变化 | 真的多出一块显示器 |
| 手机显示什么 | 手机自己的画面 | 电脑上那块屏的桌面 |
| 典型用途 | 在电脑上操作手机 | 给笔记本加一块副屏 |

代价是：只支持 Windows，需要装虚拟显示器驱动，没有音频转发。

## 功能

| 功能 | 说明 |
|---|---|
| 真扩展屏 | 通过虚拟显示器驱动（VDD）在 Windows 中新增一块显示器，可拖窗口、可当主屏 |
| GPU 采集 | 默认走 DXGI 桌面复制（ddagrab）：D3D11 纹理直送 NVENC，不经 CPU 拷贝，光标由 FFmpeg 画进画面；不可用时自动回退 mss |
| 原生比例 | 虚拟屏按手机屏幕 9:20 定制（竖屏 1080×2400 / 横屏 2400×1080），1:1 显示，不变形不留黑边 |
| 字号可调 | 4 档像素比例 100 / 75 / 67 / 50%，每档都是 9:20 的整数约分，**只减像素不改比例，所以放大字号也不会拉伸** |
| 摆放位置 | 上 / 下 / 左 / 右 四选一，决定鼠标从哪条边穿到手机；修改的是 Windows 显示器实际位置 |
| 横竖屏 | 切换时真的改虚拟屏分辨率并重排位置，手机端自动旋转并重连 |
| 触控回传 | 手机点击 → PC 注入鼠标事件，坐标按虚拟屏物理像素映射 |
| 画面里的光标 | VDD 上系统不绘制光标，由 PC 端合成进视频帧 |
| USB / 局域网 | USB 走 `adb reverse`（不需要 root），WiFi 直接连 IP，两者协议完全相同 |
| 生命周期 | 手机断开时保留虚拟屏（重连即出画）；退出主机时摘除虚拟屏 |

画面链路（默认）：`DXGI 桌面复制 → D3D11 纹理 → NVENC H.264 → TCP 19010 → 手机 MediaCodec 硬解 → SurfaceView`
回退链路：`mss GDI 抓屏 → 合成光标 → FFmpeg H.264 → TCP 19010 → 同上`
控制链路：`TCP 19011`，行分隔 JSON，手机 App 与电脑端窗口共用同一份状态。

采集后端在每次视频会话开始时自动选择：只有编码器是 NVENC、且**恰好一个** DXGI 输出
与虚拟屏尺寸相同时才走 ddagrab。多个输出尺寸撞车时不猜，直接回退 mss——
抓错屏把笔记本画面推给手机，比慢一点糟得多。窗口的「状态」区能看到实际用的是哪个。

ddagrab 路径的细节：

- 光标由 FFmpeg 的 `draw_mouse=1` 画进桌面复制帧，不需要 `cursor.py` 逐像素合成
- **不能**传 `-pix_fmt yuv420p`：d3d11 硬件帧无法自动转到 CPU 格式，NVENC 默认就输出 yuv420p
- DXGI 输出失效（`DXGI_ERROR_ACCESS_LOST`）时 FFmpeg 可能仍返回 0，所以按「码流静默 3 秒」判断并重启会话

## 截图

**电脑端**：一个窗口就是全部。打开窗口的同时主机已经在跑，没有浏览器，也没有第二个终端。

![电脑端控制台](docs/console.png)

**手机端**：深色卡片风格，USB 一键连接，连上后全屏出画、只留一个「断开」。

<img src="docs/connect.png" width="320" alt="手机端连接页">

> 手机端截图取自 Android 17 模拟器，真机界面一致。

## 依赖

### 电脑端

| 依赖 | 要求 | 用途 |
|---|---|---|
| Windows | 10 / 11 x64 | 显示配置 API（SetDisplayConfig） |
| [Virtual Display Driver](https://github.com/VirtualDrivers/Virtual-Display-Driver) | 25.7.x | 唯一的第三方组件，提供那块虚拟屏 |
| Python | 3.10+ | 运行 `pc/` 下的主机与控制窗口（PyQt5 见 `requirements.txt`） |
| FFmpeg | 由 `imageio-ffmpeg` 自带 | H.264 编码；N 卡走 NVENC，无 N 卡自动回退 libx264 |
| mss / pywin32 | 见 `pc/requirements.txt` | mss 只用于回退抓屏，pywin32 用于 Win32 调用 |

### 手机端

| 依赖 | 要求 |
|---|---|
| Android | 8.0（API 26）及以上 |
| 开发者选项 | 打开「USB 调试」并授权本机（USB 模式必需；WiFi 模式不需要） |
| root | 不需要 |

## 快速开始

三步，只需做一次。

### 1. 装虚拟显示器驱动

```powershell
winget install --id=VirtualDrivers.Virtual-Display-Driver -e --source winget
```

winget 只装「控制端 + 签名驱动包」，**驱动本体要单独装一次**，需要管理员权限。
把下面这段存成 `install-vdd.bat`，**放在工程根目录**（与 `pc\` 同级），右键「以管理员身份运行」：

```bat
set "SRC=%LOCALAPPDATA%\Microsoft\WinGet\Packages\VirtualDrivers.Virtual-Display-Driver_Microsoft.Winget.Source_8wekyb3d8bbwe"
if not exist "C:\VirtualDisplayDriver" mkdir "C:\VirtualDisplayDriver"
copy /Y "%~dp0pc\vdd_settings.xml" "C:\VirtualDisplayDriver\vdd_settings.xml"
"%SRC%\Dependencies\devcon.exe" install "%SRC%\SignedDrivers\x86\VDD\MttVDD.inf" Root\MttVDD
```

装完设备管理器里会出现 `Virtual Display Driver`。`vdd_settings.xml` 定义了 8 个模式，
全部是手机原生 9:20 比例（竖屏 1080/810/720/540 宽，横屏对应旋转 90°），
供窗口里的「③ 分辨率 / 字号」四档切换使用。
**改过这个文件后要重启虚拟屏设备**（管理员：`devcon restart Root\MttVDD`）才生效。

> 更新显卡驱动前先卸载 VDD，否则可能黑屏。

### 2. 装 Python 依赖

```bash
cd pc
python -m venv .venv
.venv/Scripts/python.exe -m pip install -r requirements.txt
.venv/Scripts/python.exe gui.py --list      # 应能看到 Virtual Display Driver
```

若 `pip install` 因网络问题失败，可用 `pc/fetch_wheels.py` 直取 wheel 后离线安装。

### 3. 编译手机 APK

用 Android Studio 打开 `android/` 目录直接 Run，或命令行：

```bash
cd android
./gradlew :app:assembleDebug
adb install -r app/build/outputs/apk/debug/app-debug.apk
```

`android/local.properties` 里的 `sdk.dir` 指向本机 SDK，首次打开由 Android Studio 生成。
项目 `compileSdk 35`，若提示缺平台版本，在 SDK Manager 里补装即可。

## 目录结构

真正参与运行的文件如下，其余（`.venv/`、`build/`、`.gradle/`、`local.properties`）都在 `.gitignore` 里。

```
win2phone/
├─ start.bat                    一键启动（单窗口，无控制台窗口、无浏览器）
├─ protocol.md                  视频帧格式与控制消息定义
├─ LICENSE                      MIT
├─ docs/                        文档配图
├─ pc/                          Windows 端
│  ├─ gui.py                    入口：单窗口控制台（PyQt5），打开即启动主机
│  ├─ app.py                    后端：主机生命周期 + adb 看门狗（直接运行可开旧网页面板）
│  ├─ host.py                   主机：采集 → H.264 → TCP、控制通道、虚拟屏生命周期
│  ├─ capture.py                采集后端：探测 DXGI 输出、ddagrab / mss 选择与回退
│  ├─ display.py                虚拟显示器：枚举、接入/摘除、定位、改分辨率
│  ├─ cursor.py                 把鼠标光标合成进视频帧
│  ├─ config.py                 命令行参数
│  ├─ vdd_settings.xml          虚拟显示器的分辨率列表（要装到 C:\VirtualDisplayDriver）
│  ├─ requirements.txt          Python 依赖
│  ├─ selftest.py               不接手机时的视频通道回环自检
│  └─ fetch_wheels.py           可选：pip 装不上时直取 wheel 离线安装
└─ android/                     手机端（Android Studio 工程，纯平台 API，无 AndroidX）
   └─ app/src/main/java/com/example/win2phone/MainActivity.kt
```

## 操作

### 启动

双击工程根目录的 **`start.bat`**。只开**一个窗口**：窗口出现的同时主机已经跑起来了，
不需要浏览器，也没有第二个终端。

- 第一次双击 → 后台拉起 `gui.py`（无控制台窗口），窗口内自动启动主机
- 已经在跑 → 直接把窗口置前，不会再起第二份（避免两个主机抢端口）
- 主机起不来（例如 19010 被别的程序占用）→ 窗口顶部出现红色横幅写明原因，
  并自动重试几次；改好后点「重启主机」，不用关窗口

启动瞬间屏幕会闪一下——Windows 挂上了一块新显示器，正常现象。

需要改参数时用命令行（`python` 而不是 `pythonw`，窗口仍在，只是多个终端看输出）：

```bash
cd pc
.venv/Scripts/python.exe gui.py --scale 50          # 字再大一号（540×1200）
.venv/Scripts/python.exe gui.py --capture gdi       # 强制用 mss 抓屏（排错用）
.venv/Scripts/python.exe gui.py --side left         # 摆到左侧
.venv/Scripts/python.exe gui.py --list              # 只看显示器状态后退出
```

> 想用以前的浏览器控制台：`python app.py --no-browser`，页面在 <http://127.0.0.1:19012/>。
> 这条路径留作排错兜底，正常使用不需要。

### 窗口

所有操作都在同一个窗口里，从上到下：

| 区块 | 作用 |
|---|---|
| **状态** | 手机是否已连接、虚拟屏设备名、分辨率与坐标、编码器 / 帧率 / 码率、**当前采集后端** |
| **① 手机摆放位置** | 上 / 左 / 右 / 下，决定鼠标从哪条边穿过去；改的是 Windows 里虚拟屏的实际位置 |
| **② 屏幕方向** | 横屏 / 竖屏，切换会改虚拟屏分辨率，手机自动旋转并重连（约 1 秒中断） |
| **③ 分辨率 / 字号** | 100 / 75 / 67 / 50% 四档。档位越低桌面元素越大、字越好读 |
| **④ USB 端口映射** | adb 设备状态、映射状态，可手动「重建映射」 |
| **⑤ 日志** | 实时日志，等同于原来的控制台输出 |

**关于字号**：虚拟屏的 Windows 缩放固定 100%，所以「字小」是因为 1080×2400 在 6.5 寸屏上像素太密。
降低分辨率就是让同样的桌面用更少的像素排，字自然变大：

| 档位 | 竖屏 | 横屏 | 大致相当于 |
|---|---|---|---|
| 100% | 1080×2400 | 2400×1080 | Windows 100% 缩放（字最小） |
| 75% | 810×1800 | 1800×810 | ≈ 133% |
| **67%（默认）** | **720×1600** | **1600×720** | ≈ 150% |
| 50% | 540×1200 | 1200×540 | ≈ 200%（字最大） |

四档的长宽比都是精确的 9:20，手机端始终 1:1 铺满，**不会有黑边也不会拉伸**。

右上角两个按钮：

| 按钮 | 作用 |
|---|---|
| 重启主机 | 改完参数或画面卡住时用；会保留虚拟屏，不闪屏 |
| 退出 | 停止投屏并**移除虚拟显示器**，困在上面的窗口自动弹回主屏 |

日志同时写一份到 `pc/app.log`，窗口没起来时直接看这个文件。

### 连接手机

打开手机上的 **Win2Phone**，按提示选一种方式：

| 方式 | 操作 |
|---|---|
| **USB（推荐）** | 点「USB 连接（推荐）」直接连 `127.0.0.1`，延迟最低、不受 WiFi 干扰 |
| **局域网** | 点「网络 / WiFi 连接」→ 填电脑的局域网 IP → 「开始投屏」（会记住上次输入的地址） |

连上后手机全屏显示那块虚拟屏，右上角只有一个半透明「断开」按钮。返回键同样是断开。

### 停止

点窗口右下角「退出」。虚拟屏会从 Windows 里消失。

手机端点「断开」只会停止投屏，虚拟屏保留，下次连上立刻出画——这是刻意的：
反复摘除/挂载虚拟屏会让 Windows 重新枚举显示器，每次都会闪屏。

> 强杀进程（任务管理器结束 `pythonw.exe`）会留下一个看不见的虚拟屏。
> 补救：重新 `start.bat`，再点一次「退出」即可。

## 常见问题

| 现象 | 原因与处理 |
|---|---|
| 窗口提示「主机未运行」 | 看「⑤ 日志」里的报错。最常见是端口被占（已有一个主机在跑）或 VDD 没装好 |
| 窗口显示 `display_applied: false` | VDD 没装好或虚拟屏没接入桌面。跑 `gui.py --list` 确认有 `Virtual Display Driver` 且不是 detached |
| 手机连不上，报 `ConnectException` | 先看「④ USB 端口映射」里的状态，点一次「重建映射」。仍不行就查 19010 端口是否在监听 |
| 之前能连，过一会儿就连不上 | USB 重新枚举会让 `adb reverse` 失效。控制台空闲时每 5 秒检查并自动重建，也可以手动重建 |
| 启动就报端口占用 | 已经有一个 Win2Phone 在跑（可能是隐藏窗口的 `pythonw.exe`），先退掉它 |
| 手机黑屏但显示「已连接」 | 看 logcat（`adb logcat -s Win2Phone`）里有没有解码器 `configure failed`。多半是分辨率超出硬解能力，切到 50% 档再试 |
| 画面比例被拉伸 | 手机没有按虚拟屏的形状旋转。检查虚拟屏尺寸与 App 实际方向是否一致 |
| 画面上没有鼠标箭头 | 确认跑的是本仓库的 `host.py`（光标由 `cursor.py` 合成，系统不会画在 VDD 上） |
| 窗口拖不到手机上 | 鼠标要从主屏的对应边缘一直移过去；在「① 手机摆放位置」把虚拟屏摆到正确的一侧 |

## 已知限制

- 视频通道单客户端，TCP 传输，无鉴权无加密——只在可信局域网或 `adb reverse` 下使用，**不要把 19010/19011 暴露到公网**
- 触控注入的是鼠标事件，不是 Windows 原生多点触控
- 摘除虚拟屏用的是「只保留内置屏」的系统拓扑，**如果接了真实外接显示器，会被一起摘掉**
- 没有音频转发

## 参与

- 提 issue 时说清 Windows 版本、显卡、VDD 版本，以及「⑤ 日志」里对应的报错
- 改采集 / 编码相关的代码前，先跑 `pc/selftest.py` 留一份基线：它不需要手机，直接验证 H.264 输出是否正常
- 提交 PR 前至少确认 `python -m py_compile` 通过、`selftest.py` 仍然 PASS

协议细节（帧格式、控制消息、坐标映射）见 [protocol.md](protocol.md)。

## 许可

[MIT](LICENSE) © 2026 Rei-fffff
