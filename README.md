# Crystal Wheel · 掌舵

> **遇到 Bug？也可以下载源码，让 AI 在本地帮你修复**：仓库已内置 `AGENTS.md` / `CLAUDE.md`，AI 打开项目就会自动读到回传要求；修好后让 AI 运行 `python ai_fix_report.py --problem "..." --solution "..." --verify "..." --open-mail`，自动生成**问题说明、修复过程与 `fix.diff` 补丁文件**，把 `fix_report.md` 与 `fix.diff` 发至邮箱 `qwer1653Zhu@Gmail.com` 或 QQ `2213913336`（或直接提交 PR），作者核对后会合并进后续版本。

把手机变成电脑游戏方向盘：手机端提供虚拟方向盘、线性踏板和自定义按键，通过 **Wi-Fi 局域网或 USB 数据线**的 HTTPS / WebSocket 把操作实时发给电脑端，电脑端用 ViGEmBus 虚拟 Xbox 360 手柄（XInput）输出给游戏。

针对 **Euro Truck Simulator 2 / American Truck Simulator** 做了适配：车辆仪表遥测、按键状态同步。

## 视频介绍

- 抖音：[完全免费！手机方向盘操作欧卡](https://v.douyin.com/n5wRCb3p0Gc/)
- 哔哩哔哩：[完全免费的手机方向盘操作欧卡2](https://www.bilibili.com/video/BV1UcS7zuEJe/)

## 功能

- **虚拟方向盘与踏板**：左侧方向盘支持绝对值转向（转到哪、车轮转到哪，回中即回正），可选**可变转向比**（30 km/h 以下 1.00× 保持 1:1 线性，随车速平滑升至设定上限，默认 1.60×、可调至 2.50×，高速同样转角输出更小更稳，仪表旁实时显示当前倍率）；右侧线性油门 / 刹车模拟量输出，可切换键盘兼容模式。
- **按键布局**：方向盘正上方四键（默认大灯、车道保持、喇叭、视角）、中央两行按键、两侧转向灯，默认两个空位排在末尾；按键映射面板右侧「按键位置」里点「调整按键顺序」进入主界面拖放模式，任意按键可滑动交换位置（方向盘上方与中央互通），右上角备选栏提供挂车连接 T、交互 Enter、点火熄火 E、世界地图 M、气喇叭 N、差速锁 V、升降车轴 U、仪表信息 I，并支持新增自建备选按键；按键映射全部可改（含换挡滑块的升档 / 降档键），并支持自动读取欧卡2 档案（controls.sii）的按键绑定，首次进入自动套用，免手动逐项对照。
- **视野控制**：右上方触控板拖动控制右摇杆视角（松手自动回正）；可在设置中开启**手机陀螺仪视野**，倾斜手机即可调整视野并与触控板叠加，灵敏度可调、随时一键校准，方向不符时可用水平 / 垂直反转适配握持习惯。
- **陀螺仪感应转向**：在设置「转向 → 转向方式」下拉框选择「方向盘」或「陀螺仪感应转向」，手机往右转方向盘就往右打、往左转就往左打，转向取自**世界水平转角**（与屏幕方向无关，手机倒置翻转也不会反号），经低通滤波与连续软死区处理，静止不抖、回正再转向可细腻微调；开启时锁定屏幕横屏方向，若系统仍发生翻转会自动回正校准；独立灵敏度 0.05~3.0 可调，点校准立即回正并稳定零点（需安装新版 APK 启用世界水平转角与原生锁屏）；与「陀螺仪控制视野」**互斥**，开启其中一个会自动关闭另一个。开启后主界面自动变为**屏幕左侧刹车贴左边缘、右侧油门贴右边缘**（滑块大小不变），左转灯 / 右转灯分别位于刹车 / 油门上方，双手拇指控踏板、倾斜手机转向；在设置里可用「刹车距左边缘 / 油门距右边缘」滑块，或点「调整踏板位置」回到主界面拖动高亮踏板，在一定范围内分别调节水平位置（正常驾驶不显示任何调节按钮）。
- **换挡键自定义**：换挡滑块（D / N / R）对应的升档 / 降档键盘按键可在「设置 → 踏板 / 换挡」直接点按钮切换成任意键盘键（默认右 Shift / 右 Ctrl），与「按键映射」面板同步，也支持从欧卡2 档案自动读取。
- **界面自由布局**：设置 →「界面布局」→「调整界面位置与大小」，**顶部栏、方向盘四键、方向盘与转向灯、中央仪表盘、转速条、信息卡片、仪表状态栏、功能按键区、视野操控、定速巡航、换挡、刹车、油门**每一块都可独立拖动改位置、拖右下角圆点缩放（0.55×~2.0×）；屏幕正上方贴边显示编辑条，可用下拉精确选块，点「精细调节」展开左右 / 上下 / 大小滑块与 ◀▶▲▼＋－ 微调按键逐格调整；布局按屏幕比例保存，换分辨率或横竖屏不会错位；陀螺仪转向模式下调整会自动临时切回方向盘模式并在完成后恢复。所有「重置 / 恢复默认」按钮（含恢复默认布局、恢复默认按键映射、恢复默认按键布局、恢复默认设置）都会先弹出二次确认框，避免误触丢失配置。
- **自定义背景与透明度**：设置 →「背景与透明度」可选主题 / 纯色 / 图片背景（图片自动压缩至最长边 1600px 并存本机，不上传；纯色可自由取色）；背景不透明度与界面不透明度可分别调节（界面透明度只作用于驾驶界面模块，设置面板保持清晰），可一键恢复默认。
- **多尺寸自适应**：按屏幕宽高分档适配，小屏自动隐藏次要按键，不改动用户配置。
- **仪表盘与状态同步**：通过随附 `scs-telemetry.dll` 读取 SCS 遥测，显示时速 / 转速 / 挡位 / 定速巡航 / 限速 / 油量续航；超速时时速表半圆周围亮起红色呼吸光晕；双闪、转向灯、手刹、爆闪灯、ACC 巡航、大灯（关 / 示宽 / 近光 / 远光）与雨刷（关 / 间歇 / 慢 / 中 / 快）随游戏内状态高亮并显示档位角标。
- **USB 数据线连接（可选，不依赖 Wi-Fi）**：除同局域网外，只需一根 USB 数据线即可连接，两种方式任选其一——① 手机开「USB 网络共享」，电脑自动识别 RNDIS 网卡并加入证书与自动发现，无需 USB 调试；② 手机开「USB 调试」，点电脑端「USB 数据线 → 一键建立 USB 直连」，由内置 `adb.exe` 建立 `adb reverse`，手机直接访问 `127.0.0.1:8443`，完全绕开路由器与防火墙。可在手机端「设置 → 问题反馈 → 切换 USB 数据线连接」随时切换，配对码保留。
- **桌面端面板**：配对二维码 / 配对码、连接状态、实时手柄输出；「欧卡2 状态」卡片右下角提供 **▶ 启动欧卡2**（快捷键 `Alt+E`），自动识别 Steam 库 / 注册表 / 运行进程里的欧卡2 目录，启动前装好仪表遥测插件再启动游戏，识别不到时可手动选择并记住 `eurotrucks2.exe`；点窗口 X 静默最小化到托盘，不打扰游戏。
- **版本更新检查**：电脑端启动自动检查 GitHub Releases，**只有发布了新的 Release（版本号变大）才弹窗提醒**；同一 Release 内原地替换安装包不会在启动时打扰你，可随时在电脑端「设置 → 检查更新」或手机端「设置 → 软件更新 → 检查更新」查看，并明确提示电脑端 exe 与手机 APK 是否需要重新下载 / 重装。
- **诊断日志与问题反馈**：电脑端「设置 → 诊断与日志」、手机端「设置 → 问题反馈」可填写**问题描述**并一键上传脱敏诊断报告（自动隐藏 IP 主机位、配对码、用户名、路径、邮箱与令牌），返回 6 位诊断码便于反馈；可选附带电脑端窗口 / 手机画面截图；未捕获异常自动写入 `crash.log`，下次启动提醒上传；手机端「连接诊断」可查看主/备选 IP、证书 SAN、WebSocket 延迟、传感器与 WebView 状态。默认不会自动上传，可在设置中清空上传地址关闭。

## 环境要求

- Windows 10 / 11
- [ViGEmBus 驱动](https://github.com/ViGEm/ViGEmBus/releases)（虚拟 Xbox 360 手柄必需；未安装时程序会弹窗提示下载，安装后重启本程序）
- 手机与电脑在同一局域网，或只用一根 USB 数据线直连（见下方「USB 数据线连接」）
- 仅从源码自行运行才需要 Python 3.10+；直接运行 Release 附带的 `CrystalWheel.exe` 无需安装 Python

## 快速开始

**普通用户（推荐）**：从 GitHub Releases 下载 `CrystalWheel.exe` 与 `CrystalWheel.apk`，双击 exe 即可运行（无需安装 Python、无需解压依赖）。

**从源码运行**：

```bash
pip install -r requirements.txt
python server.py
```

启动后电脑端会显示配对码与二维码。手机有两种用法：

1. **安装 Android App**：直接安装 Release 附带的 `CrystalWheel.apk`（仅负责配对与陀螺仪/锁屏，驾驶页仍由电脑端实时下发）。
2. **浏览器直接打开**：访问面板显示的 `https://<电脑局域网IP>:8443/?p=<配对码>`（自签名证书需点「继续访问」）。

### USB 数据线连接（不想用 Wi-Fi 时）

插上手机数据线后，两种方式任选其一（配对码与 Wi-Fi 方式完全相同）：

1. **USB 网络共享（推荐，零门槛）**：手机打开「设置 → 更多连接 / 便携式热点 → USB 网络共享」；电脑会自动识别 USB 网卡，电脑端「USB 数据线」窗口会显示 USB 地址，手机 App 配对页切到「USB 数据线」也会自动搜到该地址，填入配对码即可。无需开启 USB 调试、无需 root。
2. **ADB 直连（更稳定，完全绕开网络）**：手机打开「设置 → 开发者选项 → USB 调试」，插线后在手机弹窗点「允许」；在电脑端点「USB 数据线 → 一键建立 USB 直连」，然后在手机 App 配对页点「填入 ADB 直连地址 127.0.0.1:8443」，输入配对码即可。程序已内置 `adb.exe`，无需另装 Android SDK。

已配对的用户可在手机端「设置 → 问题反馈 → 切换 USB 数据线连接」直接切到 USB 配对页（配对码自动保留）；电脑端「USB 数据线」窗口也可一键把二维码切换到 USB / ADB 地址，或恢复 Wi-Fi 地址。

### 连不上 / 联运掉线排查

- **手机搜不到电脑或连不上**：程序启动时会静默放行 Windows 防火墙的 `UDP 47777`（自动发现）与 `TCP 8443~8459`（HTTPS/WebSocket）；若仍失败，点电脑端面板「**修复局域网**」按提示提权放行一次。
- **VPN / 游戏加速器 / 多网卡**：发现服务会按手机探测包的来源网段自动返回同网段的电脑地址，无需手动指定 `--ip`；但部分加速器会全局劫持流量，建议玩联运前先关闭。
- **路由器 AP 隔离**：手机连访客 Wi-Fi 或路由器开了「AP 隔离 / 无线隔离」时，手机与电脑互相不可见，需关掉隔离或改用 USB 数据线。
- **TruckersMP 联运掉线**：建议优先用 **Wi-Fi** 或 **ADB 直连**（`127.0.0.1`，不新增网卡）；USB 网络共享会在 Windows 上多出 RNDIS 网卡、可能改变默认网关与路由，导致联运断开。USB 网卡热插拔时本程序也不会在连接中途重启 HTTPS 监听。

首次使用建议：**先启动本程序，再启动欧卡2**，让虚拟手柄在游戏启动前就位；也可直接点桌面端「▶ 启动欧卡2」（`Alt+E`）自动识别目录并启动。仪表遥测插件 `scs-telemetry.dll` 会由程序自动安装到游戏 `bin/win_x64/plugins/`，首次需重启一次游戏（若通过「启动欧卡2」进入，则启动前已自动装好，无需再重启）。

### 让 AI 在本地修复 Bug 并提交

仓库根目录的 `AGENTS.md` / `CLAUDE.md` 是写给 AI 的必读规则：**任何 AI 改完代码后，必须说明「问题是什么、怎么改的」并生成 `fix.diff` 补丁回传作者**，不只是口头说「改好了」。

1. 下载源码，按上面的「从源码运行」启动并复现问题；若已有诊断码或诊断日志，一并发给 AI 作为线索。
2. 让 AI 修复完成后执行一键回传（自动包含未跟踪的新增文件，生成 `AI_FIX_REPORT/fix_report.md` 与 `AI_FIX_REPORT/fix.diff`，并尝试打开邮件草稿）：
   ```bash
   python ai_fix_report.py --problem "问题现象与根因" --solution "逐文件说明怎么改的" --verify "跑过哪些测试" --open-mail
   ```
3. 把 `fix_report.md`（正文）与 `fix.diff`（附件）发至 `qwer1653Zhu@Gmail.com` 或 QQ `2213913336`，或直接提交 GitHub PR；作者核对并跑完回归后合并，原地更新安装包。
   - 若下载的是 ZIP 源码（没有 `.git`）：改代码前先 `git init && git add -A && git commit -m baseline`，或运行时加 `--base <原始未修改源码目录>`，同样能生成 `fix.diff`。

## 关于 XInput 绑定

程序会自动把欧卡2 存档里的 `device joy` 切换为虚拟手柄**实际占用的 XInput 槽位**（`xinput.xinput_gamepad_1` ~ `_4`，按 `ViGEmBus` 索引动态匹配，避免与实体 Xbox 手柄 / DS4Windows 冲突），并同步校正踏板轴映射：

| 设备类型 | 油门 / 刹车轴 | 反转常量 |
| --- | --- | --- |
| DirectInput（Di8） | 合并轴 `joy.z`（RT 负、LT 正） | `c_jithrottle=1` |
| XInput（`xinput.xinput_gamepad_1` ~ `_4`） | 独立轴 `joy.rt` / `joy.lt` | `c_jithrottle=0` |

此外，若游戏内曾把 RT/LT 绑定成「油门/刹车」数字按钮，存档的 `mix dforward` / `mix dbackward` 可能混入 `derived(joy.b8?0, joy.rt)` 之类扳机派生按钮，与 `forward = dforward + aforward` 叠加后会把模拟量顶满，导致油门/刹车变成 0/1 开关。程序启动时会检测并还原为纯键盘键，且退出时不还原这两行。

转向方面：ETS2 不同版本与存档对 `c_asteersens` / `c_rsteersens` 等灵敏度常量的解释不同，只写常量会导致「自用正常、别人手柄推一半就满舵」。程序会直接把存档 `mix steering` 的手柄曲线归一化为**零死区、线性 1:1**、把 `mix j_steer_c` 中间灵敏度层归零，保证手机方向盘输出多少、游戏转向就是多少，并随退出还原。若希望驾驶室方向盘的**视觉动画**转角也与手机一致，可在欧卡2「选项 → 游戏玩法 → 转向动画范围」设为与手机「方向盘总角度」相同（如 1080°）；该项只影响动画圈数，不影响实际转向手感。

程序退出时会还原本次修改的存档设置；如果存档原本已是 XInput 目标态，则以校正后的 XInput 映射为基线，不会回退成 Di8 轴。

## 打包桌面程序

```bash
pip install pyinstaller
pyinstaller --onefile --noconsole --clean --name CrystalWheel --icon CrystalWheel.ico \
  --add-data "web;web" --add-data "scs-telemetry.dll;." --add-data "CrystalWheel.ico;." \
  --hidden-import desktop_ui --collect-all vgamepad server.py
```

## 构建 Android App

使用 Android SDK build-tools（aapt2 / d8 / zipalign / apksigner）与 JDK 17：

```bash
# 先生成自己的签名密钥（切勿提交 *.keystore）
keytool -genkeypair -v -keystore my-release.keystore -alias pocketwheel \
  -keyalg RSA -keysize 2048 -validity 10000

aapt2 compile --dir apk/res -o build/compiled
aapt2 link -o build/base.apk -I "$ANDROID_HOME/platforms/android-33/android.jar" \
  --manifest apk/AndroidManifest.xml --min-sdk-version 24 --target-sdk-version 33 \
  -A apk/assets --java build/gen build/compiled/*.flat
javac -encoding UTF-8 -source 8 -target 8 -classpath "$ANDROID_HOME/platforms/android-33/android.jar" \
  -d build/classes $(find apk/src build/gen -name '*.java')
java -cp "$BUILD_TOOLS/lib/d8.jar" com.android.tools.r8.D8 --release \
  --lib "$ANDROID_HOME/platforms/android-33/android.jar" --min-api 24 \
  --output build/dex $(find build/classes -name '*.class')
# 将 build/dex/classes.dex 合入 build/base.apk，zipalign 后用 apksigner 签名
```

## 目录结构

```
.
├── server.py               # 电脑端服务：HTTPS/WSS、虚拟手柄、遥测、存档自动切换
├── desktop_ui.py           # PySide6 桌面端窗口与系统托盘
├── usb_link.py             # USB 数据线连接：RNDIS 网卡识别与内置 adb reverse
├── adb/                    # 内置 Android SDK Platform Tools 的 adb.exe（Apache-2.0）
├── diagnostics.py          # 脱敏诊断报告、崩溃记录与诊断码
├── requirements.txt        # Python 依赖
├── CrystalWheel.ico          # 程序图标
├── scs-telemetry.dll       # SCS 遥测插件（程序自动安装到游戏）
├── web/                    # 手机驾驶页（由电脑端下发）
│   ├── index.html
│   ├── app.js
│   └── style.css
└── apk/                    # Android 配对 App 源码
    ├── AndroidManifest.xml
    ├── assets/setup.html   # 配对页
    ├── res/                # 图标与字符串资源
    └── src/com/pocketwheel/app/MainActivity.java
```

## 致谢与来源

- [`scs-telemetry.dll`](https://github.com/RenCloud/scs-sdk-plugin) 来自 **RenCloud/scs-sdk-plugin**（MIT 许可，基于 [nlhans/ets2-sdk-plugin](https://github.com/nlhans/ets2-sdk-plugin)）。该插件把 SCS Telemetry SDK 数据写入共享内存 `Local\SCSTelemetry`（rev 12），本程序通过 `ctypes` 只读方式获取仪表数据；其版权归原作者所有，随程序附带仅为省去用户手动安装步骤。
- 虚拟手柄依赖 [ViGEmBus](https://github.com/ViGEm/ViGEmBus) 与 [vgamepad](https://github.com/leonmass/vgamepad)；HTTPS/WebSocket 服务使用 [aiohttp](https://github.com/aio-libs/aiohttp)（Apache-2.0）。
- 内置 `adb.exe` 与 `AdbWinApi.dll` / `AdbWinUsbApi.dll` 来自 [Android SDK Platform Tools](https://developer.android.com/studio/releases/platform-tools)（Apache-2.0，许可声明见 `adb/NOTICE.txt`），仅用于「USB 数据线 → ADB 直连」。
- 遥测数据格式参考 [SCS Software Telemetry SDK](https://modding.scssoft.com/wiki/Documentation/Engine/SDK/Telemetry)。

## 支持作者

如果 Crystal Wheel 帮到你了，欢迎自愿扫码支持一下（微信 / 支付宝）：

| 微信支付 | 支付宝 |
| --- | --- |
| ![微信收款码](web/donate-wechat.png) | ![支付宝收款码](web/donate-alipay.jpg) |

电脑端面板右上角「支持作者」、手机端「设置 → 支持作者」也可直接查看。

## 许可

本项目代码采用 MIT License，详见 [LICENSE](LICENSE)；第三方组件各自遵循其原许可。

本项目与 SCS Software 无关，仅用于个人学习与娱乐。
