# -*- coding: utf-8 -*-
"""Crystal Wheel 掌舵 · 电脑端原生窗口（PySide6）

不再依赖浏览器：一个独立的深色桌面窗口，展示配对二维码 / 配对码 / 手机连接状态 /
实时手柄输出（转向、油门、刹车、按键）与欧卡2 绑定说明，可最小化到系统托盘。
服务端仍运行在同一进程的后台线程（见 server.py）。
"""
from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
import threading
import time
import traceback
import urllib.request
import webbrowser
from pathlib import Path

try:
    import update_check
except ImportError:  # pragma: no cover
    update_check = None

try:
    import diagnostics
except ImportError:  # pragma: no cover
    diagnostics = None

from PySide6.QtCore import QBuffer, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import (QBrush, QColor, QFont, QIcon, QImage, QKeySequence, QLinearGradient,
                           QPainter, QPainterPath, QPen, QPixmap, QShortcut)
from PySide6.QtWidgets import (QApplication, QCheckBox, QDialog, QFileDialog, QFrame, QGridLayout,
                               QHBoxLayout, QLabel, QLineEdit, QMainWindow, QMenu, QMessageBox,
                               QPushButton, QScrollArea, QSizePolicy, QSystemTrayIcon, QTextEdit,
                               QVBoxLayout, QWidget)

try:
    from PIL import Image as PILImage
except ImportError:  # pragma: no cover
    PILImage = None

APP_TITLE = "Crystal Wheel 掌舵 · 电脑端"


def _pixmap_from_image_file(path: Path):
    """用 PIL 解码为 RGB 后直通 QImage，绕开 Qt 图片插件（部分机器 png 插件异常会白屏）。"""
    if PILImage is None:
        return QPixmap(str(path))
    with PILImage.open(path) as im:
        rgb = im.convert("RGB")
        w, h = rgb.size
        qimg = QImage(rgb.tobytes("raw", "RGB"), w, h, w * 3, QImage.Format.Format_RGB888)
        return QPixmap.fromImage(qimg.copy())

TUTORIAL_HTML = """
<div style="line-height:170%">
<b style="color:#ffa1d6;font-size:14px">快速上手</b><br>
1. 先在电脑上启动 <b>Crystal Wheel</b>，再打开<b>欧卡2</b>（虚拟 Xbox 360 手柄需在游戏启动前就位）。也可直接点右下角「<b>▶ 启动欧卡2</b>」或按 <b>Alt+E</b>，程序会自动识别欧卡2 安装目录、装好仪表遥测插件并启动游戏；识别不到时会弹窗让你手动选择 eurotrucks2.exe 并记住路径。<br>
2. 手机与电脑连同一个 Wi-Fi：安装 <b>CrystalWheel.apk</b> 打开会自动搜到本电脑，输入配对码即可（只需配对一次，以后自动连接、全屏横屏驾驶）；也可用手机扫码浏览器打开（若提示“连接不是私密连接”，点「高级 → 继续前往」）。<b>不想用 Wi-Fi 时，只用一根 USB 数据线也能连</b>：点左侧「USB 数据线」按钮，按提示开手机「USB 网络共享」，或用内置 adb 一键直连。<br>
   <b>搜不到 / 连不上电脑</b>：点「修复局域网」自动放行防火墙；若开着 VPN / 游戏加速器请先关闭（虚拟网卡会导致自动发现返回错误地址）。<b>玩 TruckersMP 联运时</b>建议用 Wi-Fi 或 ADB 直连，避免 USB 网络共享改变默认网关导致掉线。<br>
3. 手柄会自动切换为 Crystal Wheel 虚拟手柄，直接进游戏即可，退出本程序自动还原存档。<br>
4. 若某项功能没反应：在欧卡2「选项 → 控制器 → 按键绑定」里点一下该功能，再操作手机上的对应控件即可录入。<br><br>

<b style="color:#ffa1d6;font-size:14px">界面操作</b><br>
· <b>转向</b>：设置「转向 → 转向方式」可在「方向盘」与「陀螺仪感应转向」间下拉切换；方向盘模式下手指按住绕圈转动，与欧卡2 1:1 同角度（默认 1080°），松手回正；陀螺仪感应转向时倾斜手机转向，界面自动变为左侧刹车贴左屏幕边缘、右侧油门（滑块尺寸不变），并与「陀螺仪控制视野」互斥。<br>
· <b>刹车 / 油门</b>：常规模式在右下两列踏板；陀螺仪感应转向时刹车贴屏幕左侧、油门贴右侧，按住位置即开度，向上滑线性到 100%，松手归零；在设置里用「刹车距左边缘 / 油门距右边缘」滑块，或点「调整踏板位置」回到主界面拖动高亮的踏板分别调节水平位置（正常驾驶不显示调节按钮）。<br>
· <b>换挡</b>：油门上方滑块，上 D / 中 N / 下 R（右 Shift 升档 / 右 Ctrl 降档）；打开软件默认 N 空挡，并与游戏内实际挡位自动同步。<br>
· <b>定速巡航</b>：挡位左侧 － / ＋（Page Down / Page Up，长按连发）。<br>
· <b>视野</b>：刹车与油门上方的触控板，按住往哪拖视线就往哪转（右摇杆绝对视角），松手按设定速度平滑回正；也可在设置里开启「陀螺仪控制视野」，倾斜手机即可调整视野（与触控板叠加），灵敏度可调、随时点「校准」以当前姿态回正。<br>
· <b>仪表盘与按键状态同步</b>：中央显示时速、转速、定速巡航、限速、油量续航；超过限速时时速表半圆周围亮起红色呼吸光晕；双闪、左右转向灯、手刹、爆闪灯、ACC 巡航、大灯与雨刷随游戏内实际状态高亮（大灯区分 关/示宽/近光/远光，雨刷区分 关/间歇/慢/中/快，不同档位显示不同角标与高亮）；欧卡2 不提供车道保持数据。<br>
· <b>自动读取游戏按键</b>：程序首次启动会读取欧卡2 档案 controls.sii 中你实际设置的按键并自动套用到手机端；也可在手机端设置 → 按键映射手动重新同步。<br>
· <b>转向灯</b>：方向盘左侧「左转灯」LB / 右侧「右转灯」RB；陀螺仪感应转向下为左侧刹车上方的「左转灯」与右侧油门上方的「右转灯」；默认手柄 LB / RB，可在手机端设置 → 功能按键里改成任意键盘按键。<br>
· <b>方向盘上方快捷键</b>：与右侧「视野」对称的 2×2 四键，默认大灯 L、车道保持 Num0、喇叭 H（按住）、视角 9。<br>
· <b>中央按键</b>：固定两行，依次为双闪、雨刷、手刹、短亮远光、爆闪灯、ACC 巡航，以及自定义按键；默认最后两格空位可自定义名字与按键。<br>
· <b>按键换位</b>：手机端「设置 → 功能按键 → 右侧按键位置 → 调整按键顺序」进入主界面拖放模式，按住任意按键滑到另一个按键上即可交换位置（方向盘上方四键与中央按键互通）；右上角备选栏提供挂车连接 T、交互 Enter、点火熄火 E、世界地图 M、气喇叭 N、差速锁 V、升降车轴 U、仪表信息 I，也可「＋ 新增」自建备选按键，拖入界面替换任意按键；支持一键恢复默认；小屏设备会自动收起次要按键，配置不丢失。<br><br>

<b style="color:#ffa1d6;font-size:14px">映射表（默认键位）</b><br>
转向 = 左摇杆 X　油门 = RT　刹车 = LT　转向灯 = LB / RB　视野 = 右摇杆<br>
双闪 = F　雨刷 = P　喇叭 = H　手刹 = 空格　视角 = 9　大灯 = L　闪远光 = J　爆闪灯 = O　车道保持 = Num0　ACC = C<br>
挂车连接 = T　交互 = Enter　点火熄火 = E　世界地图 = M　气喇叭 = N　差速锁 = V　升降车轴 = U　仪表信息 = I<br>
换挡 = 右 Shift 升档 / 右 Ctrl 降档　定速巡航 = Page Up / Page Down<br>
以上功能都可在手机端「设置 → 功能按键」改成你游戏里的实际按键；中央两个空位可自定义名字与按键；主界面每个按键（含方向盘上方四键、自定义与备选按键）都能在「调整按键顺序」里拖放换位。<br><br>

<b style="color:#ffa1d6;font-size:14px">设置项说明</b><br>
· 方向盘总角度：左右打满的总度数，按欧卡2 转向设置调整。<br>
· 转向死区 / 转向曲线：死区越小越跟手；曲线 1.00 为线性。<br>
· 可变转向比：30 km/h 以下保持 1.00×（严格 1:1 线性），随车速平滑升到设定上限（默认 1.60×），高速同样转角输出更小、更稳；仪表旁显示当前倍率。<br>
· 踏板曲线：1.00 为线性。<br>
· 视野灵敏度 / 陀螺仪视野：触控板灵敏度越大拖一点转得越多；开启陀螺仪后倾斜手机即可转视野，灵敏度越大同样倾角转得越多，方向相反可勾选水平 / 垂直反转。<br>
· 转向方式（陀螺仪感应转向）：在「转向」分组下拉选择，与「陀螺仪控制视野」互斥；手机往右转方向盘就往右打、往左转就往左打，转向取自与屏幕方向无关的世界水平转角（手机倒置翻转也不反号），经低通滤波与连续软死区处理，静止不抖、回正再转向可细腻微调；开启时锁定屏幕横屏方向，若系统仍翻转则自动回正校准；独立灵敏度（0.05~3.0）可调，点校准立即回正（需安装新版 APK 启用世界水平转角与原生锁屏）；左转灯 / 右转灯位于刹车 / 油门上方；刹车距左边缘 / 油门距右边缘可分别调节水平位置，也可点「调整踏板位置」回到主界面拖动高亮踏板微调（正常驾驶不显示调节按钮）。<br>
· 松手回正速度：松手后 0.5s / 1s / 2s / 3s / 5s 内平滑回到正前方。<br>
· 方向反转：进游戏发现左右或上下相反时勾选。<br><br>

<b style="color:#ffa1d6;font-size:14px">注意事项</b><br>
· 双闪 / 雨刷 / 喇叭 / 手刹 / 视角 / 灯光 / 车道保持 / ACC / 挂车连接 T / 交互 Enter / 换挡 / 定速巡航走欧卡2 键盘快捷键，游戏窗口需保持焦点；键位不同可在手机端设置 → 功能按键里修改。<br>
· 车辆仪表数据来自随附的 <b>scs-telemetry.dll</b>，程序会自动安装到游戏 bin/win_x64/plugins/，首次需重启一次欧卡2。<br>
· 视野操控会临时改写当前存档的视角 / TrackIR 映射，退出程序自动还原；键盘兼容模式下视野不可用。<br>
· <b>版本更新</b>：电脑端启动会自动检查 GitHub，只有作者发布了新的 Release（版本号变大）时才弹窗提醒；同一 Release 内原地替换安装包不会在启动时打扰你，可点右上角「设置 → 检查更新」或托盘「检查更新」查看，并会明确告知手机 APK 是否需要重装。
</div>
"""

# 欧卡2 面板按键 → (中文名, 触发方式提示)
# 左/右转向灯走虚拟手柄 LB / RB；其余走欧卡2 默认键盘快捷键（需游戏窗口保持焦点）
ACTION_PILLS = [
    ("lb", "左转灯", "LB"),
    ("rb", "右转灯", "RB"),
    ("hazard", "双闪", "F"),
    ("wipers", "雨刷", "P"),
    ("horn", "喇叭", "H"),
    ("parking", "手刹", "Space"),
    ("camera", "视角", "9"),
]

QSS = """
*{font-family:"Microsoft YaHei UI","Microsoft YaHei","Segoe UI",sans-serif;color:#f8eef4}
QMainWindow,QWidget#root{background:#0a0709}
QFrame#card{background:#140c11;border:1px solid #3a2232;border-radius:16px}
QLabel#brand{color:#f8eef4}
QLabel#cardTitle{font-size:14px;font-weight:700;letter-spacing:1px;color:#f8eef4}
QLabel#dim{color:#a58c98;font-size:12px}
QLabel#tiny{color:#8a7580;font-size:11px}
QLabel#badge{border-radius:14px;padding:6px 14px;font-size:12px;font-weight:600;background:#140d12;border:1px solid #3a2232;color:#ae97a2}
QLabel#badge[state="on"]{background:rgba(255,161,214,.12);border:1px solid rgba(255,161,214,.55);color:#ffa1d6}
QLabel#urlBox{background:#0f090c;border:1px solid #33202a;border-radius:10px;padding:7px 10px;color:#ffb8d9;font-family:Consolas,"Cascadia Mono","Microsoft YaHei UI",monospace;font-size:11.5px}
QLabel#pairCode{color:#ffa1d6;font-family:Consolas,"Cascadia Mono",monospace;font-size:31px;font-weight:800;letter-spacing:7px}
QPushButton{background:#1c1219;border:1px solid #452a39;border-radius:9px;padding:6px 14px;font-size:12px;color:#dccbd4}
QPushButton:hover{background:#24161e;border-color:#ffa1d6;color:#f8eef4}
QPushButton:pressed{background:#1a1016}
QPushButton#quitBtn{background:transparent;border:1px solid #4a2f3e;color:#bfa9b4}
QPushButton#quitBtn:hover{border-color:#ff6f7d;color:#ff9aa6;background:rgba(255,111,125,.08)}
QPushButton#copyIconBtn{background:#181016;border:1px solid #452a39;border-radius:9px;padding:0}
QPushButton#copyIconBtn:hover{background:#2a1822;border-color:#ffa1d6}
QPushButton#copyIconBtn:pressed{background:#1a1016}
QPushButton#launchBtn{background:rgba(255,161,214,.14);border:1px solid rgba(255,161,214,.55);color:#ffd3e8;font-weight:700}
QPushButton#launchBtn:hover{background:rgba(255,161,214,.24);border-color:#ffa1d6;color:#fff}
QPushButton#launchBtn:pressed{background:rgba(255,161,214,.10)}
QLabel#pill{background:#120b0f;border:1px solid #3a2232;border-radius:9px;padding:7px 10px;color:#ae97a2;font-size:12px;font-weight:600}
QLabel#pill[on="true"]{background:rgba(255,161,214,.16);border:1px solid rgba(255,161,214,.65);color:#ffa1d6}
QLabel#val{font-family:Consolas,"Cascadia Mono","Microsoft YaHei UI",monospace;font-size:13px;font-weight:700;color:#f5e8ef}
QLabel#guide{color:#bfa9b4;font-size:12px;line-height:158%}
QLabel#ets2Badge{font-size:11px;font-weight:700;padding:3px 9px;border-radius:10px;border:1px solid #3d2432;color:#ae97a2;background:rgba(14,9,12,.6)}
QLabel#ets2Badge[state="on"]{color:#ffa1d6;border-color:rgba(255,161,214,.45);background:rgba(255,161,214,.10)}
QLabel#ets2Badge[state="warn"]{color:#ffb454;border-color:rgba(255,180,84,.45);background:rgba(255,180,84,.08)}
QFrame#bcBanner{background:rgba(255,180,84,.07);border:1px solid rgba(255,180,84,.45);border-radius:12px}
QLabel#bcText{color:#ffcf9a;font-size:12px;line-height:150%}
QToolTip{background:#1a1117;color:#f8eef4;border:1px solid #4a2f3e;padding:4px 6px}
"""


def _app_icon() -> QIcon:
    cands = []
    base = getattr(sys, "_MEIPASS", None)
    if base:
        cands.append(os.path.join(base, "CrystalWheel.ico"))
        cands.append(os.path.join(base, "PocketWheel.ico"))
    here = os.path.dirname(os.path.abspath(__file__))
    cands += [os.path.join(here, "CrystalWheel.ico"), os.path.join(here, "PocketWheel.ico"),
              os.path.join(here, "app.ico")]
    for p in cands:
        if os.path.isfile(p):
            ic = QIcon(p)
            if not ic.isNull():
                return ic
    # 兜底：现画一个图标（深色圆角底 + 浅粉三辐方向盘 + 12 点标记）
    pm = QPixmap(128, 128)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    bg = QLinearGradient(0, 4, 0, 124)
    bg.setColorAt(0.0, QColor("#26151f"))
    bg.setColorAt(1.0, QColor("#0b0609"))
    p.setPen(QPen(QColor("#5a3449"), 1.8))
    p.setBrush(QBrush(bg))
    p.drawRoundedRect(QRectF(4, 4, 120, 120), 28, 28)
    grad = QLinearGradient(20, 12, 108, 116)
    grad.setColorAt(0.0, QColor("#ffe4f3"))
    grad.setColorAt(0.42, QColor("#ffa1d6"))
    grad.setColorAt(1.0, QColor("#d96fae"))
    pen = QPen(QBrush(grad), 11)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawEllipse(QRectF(26, 26, 76, 76))
    p.setPen(QPen(QBrush(grad), 10, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    p.drawLine(64, 64, 30, 64)
    p.drawLine(64, 64, 98, 64)
    p.drawLine(64, 64, 64, 98)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#fff4fb"))
    p.drawRoundedRect(QRectF(58.6, 20, 10.8, 12), 5.4, 5.4)
    p.setBrush(QBrush(grad))
    p.drawEllipse(QRectF(49.5, 49.5, 29, 29))
    p.setBrush(QColor("#170b12"))
    p.drawEllipse(QRectF(56.4, 56.4, 15.2, 15.2))
    p.setBrush(QColor("#ffc4e4"))
    p.drawEllipse(QRectF(61.3, 61.3, 5.4, 5.4))
    p.end()
    return QIcon(pm)


def _glyph_icon(kind: str) -> QIcon:
    """小图标：copy = 两张叠放的纸（复制）；check = 对勾（已复制）。"""
    pm = QPixmap(36, 36)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    col = QColor("#ffa1d6") if kind == "check" else QColor("#d0b8c4")
    pen = QPen(col, 2.4)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)
    if kind == "check":
        p.drawLine(8, 19, 15, 26)
        p.drawLine(15, 26, 28, 11)
    else:
        # 后一张（露出上边和右边）
        p.drawRoundedRect(13, 7, 15, 19, 3, 3)
        # 前一张（用按钮底色盖住重叠部分）
        p.setBrush(QColor("#181016"))
        p.drawRoundedRect(8, 12, 15, 19, 3, 3)
    p.end()
    pm.setDevicePixelRatio(2.0)
    return QIcon(pm)


class MeterBar(QWidget):
    """转向（中心零点）或踏板（左侧起填充）进度条。"""

    def __init__(self, kind: str = "steer", color: str = "#ffa1d6") -> None:
        super().__init__()
        self.kind = kind
        self.color = QColor(color)
        self.value = 0.0
        self.setFixedHeight(16)
        self.setMinimumWidth(180)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def set_value(self, v: float) -> None:
        v = max(-1.0, min(1.0, float(v)))
        if abs(v - self.value) > 0.0008:
            self.value = v
            self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(0.5, 2.5, -0.5, -2.5)
        path = QPainterPath()
        path.addRoundedRect(r, 6, 6)
        p.fillPath(path, QColor("#10090d"))
        p.setPen(QPen(QColor("#2e1b25"), 1))
        p.drawPath(path)
        p.setClipPath(path)

        if self.kind == "steer":
            cx = r.center().x()
            v = self.value
            w = (r.width() / 2.0) * abs(v)
            if w > 0.6:
                rr = QRectF(cx if v >= 0 else cx - w, r.top(), w, r.height())
                col = QColor("#ffa1d6") if v >= 0 else QColor("#c3b1ff")
                p.fillRect(rr, col)
            p.setPen(QPen(QColor(255, 255, 255, 70), 1))
            p.drawLine(int(cx), int(r.top()), int(cx), int(r.bottom()))
        else:
            v = max(0.0, self.value)
            w = r.width() * v
            if w > 0.6:
                rr = QRectF(r.left(), r.top(), w, r.height())
                g = QLinearGradient(rr.topLeft(), rr.topRight())
                g.setColorAt(0.0, self.color.darker(160))
                g.setColorAt(1.0, self.color)
                p.fillRect(rr, QBrush(g))
            p.setPen(QPen(QColor(255, 255, 255, 45), 1))
            p.drawLine(int(r.center().x()), int(r.top()), int(r.center().x()), int(r.bottom()))
        p.end()


def _card() -> tuple[QFrame, QVBoxLayout]:
    f = QFrame()
    f.setObjectName("card")
    lay = QVBoxLayout(f)
    lay.setContentsMargins(20, 18, 20, 18)
    lay.setSpacing(10)
    return f, lay


def find_ets2_exe(srv=None, saved_exe: str = "") -> Path | None:
    """自动识别欧卡2 主程序：用户指定 → Steam 库/运行中进程/环境变量 → 常见安装目录与卸载表。"""
    cands: list[Path] = []

    def add(p) -> None:
        try:
            q = Path(p)
            if q.is_file() and str(q).lower() not in {str(x).lower() for x in cands}:
                cands.append(q)
        except Exception:
            pass

    if saved_exe:
        add(saved_exe)

    roots: list[Path] = []
    if srv is not None:
        try:
            roots += list(getattr(srv, "_ets2_game_dirs")() or [])
        except Exception:
            pass
    # Steam 常见安装位置兜底（未走 Steam 注册表或库在其它盘时）
    for drive in ("C", "D", "E", "F"):
        for sub in ("Program Files (x86)\\Steam", "Program Files\\Steam", "Steam", "SteamLibrary"):
            roots.append(Path(f"{drive}:\\") / sub / "steamapps" / "common" / "Euro Truck Simulator 2")
        roots.append(Path(f"{drive}:\\Games\\Euro Truck Simulator 2"))
    # 非 Steam 安装的卸载表 InstallLocation
    try:
        import winreg
        for hive, key in (
            (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
            (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall"),
            (winreg.HKEY_CURRENT_USER, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
        ):
            with winreg.OpenKey(hive, key) as k:
                for i in range(winreg.QueryInfoKey(k)[0]):
                    try:
                        sub = winreg.EnumKey(k, i)
                        if "euro truck" not in sub.lower():
                            continue
                        with winreg.OpenKey(k, sub) as sk:
                            loc, _ = winreg.QueryValueEx(sk, "InstallLocation")
                        if loc:
                            roots.append(Path(loc))
                    except OSError:
                        continue
    except Exception:
        pass

    for root in roots:
        r = str(root).lower()
        if "american truck" in r or "amtrucks" in r:
            continue  # 只要欧卡2，不误启动美卡
        for rel in ("bin/win_x64/eurotrucks2.exe", "bin/win_x86/eurotrucks2.exe", "eurotrucks2.exe"):
            add(root / rel)
    return cands[0] if cands else None


def deploy_telemetry_to_exe(srv, exe: Path) -> None:
    """启动前把 scs-telemetry.dll 放进该欧卡2 目录，避免新启动的游戏还要再重启一次。"""
    try:
        srv.deploy_telemetry_plugin()
        src = getattr(srv, "_bundled_telemetry_dll", lambda: None)()
        src = Path(src) if src else None
        dll = getattr(srv, "TELEMETRY_DLL", "scs-telemetry.dll")
        win64 = None
        if exe.parent.name.lower() == "win_x64":
            win64 = exe.parent
        elif (exe.parent.parent / "bin" / "win_x64").is_dir():
            win64 = exe.parent.parent / "bin" / "win_x64"
        elif (exe.parent.parent.parent / "bin" / "win_x64").is_dir():
            win64 = exe.parent.parent.parent / "bin" / "win_x64"
        if win64 is None or src is None or not src.is_file():
            return
        dst = win64 / "plugins" / dll
        if dst.is_file() and dst.read_bytes() == src.read_bytes():
            return
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(src.read_bytes())
        srv.log("遥测插件已部署到启动目录: %s" % dst)
    except Exception as exc:
        try:
            srv.log("启动前部署遥测插件失败: %r" % (exc,))
        except Exception:
            pass


class MainWindow(QMainWindow):
    def __init__(self, hub, srv, stop_cb) -> None:
        super().__init__()
        self.hub = hub
        self.srv = srv
        self._stop_cb = stop_cb
        self._quitting = False
        self._qr_url = ""
        self._pill_state: dict[str, bool] = {}
        self._badge_state = ""
        self._notice = ""
        self._bc_resolved: bool | None = None
        self.tray: QSystemTrayIcon | None = None
        self._ui_settings = self._load_ui_settings()

        self.setWindowTitle(APP_TITLE)
        scr = QApplication.primaryScreen().availableGeometry()
        w = min(1060, max(980, scr.width() - 48))
        h = min(720, max(670, scr.height() - 48))
        self.resize(w, h)
        self.setMinimumSize(980, 670)
        self.setWindowIcon(_app_icon())
        self.setStyleSheet(QSS)

        root = QWidget()
        root.setObjectName("root")
        self.setCentralWidget(root)
        outer = QVBoxLayout(root)
        outer.setContentsMargins(22, 16, 22, 20)
        outer.setSpacing(14)

        outer.addLayout(self._build_header())
        body = QHBoxLayout()
        body.setSpacing(16)
        body.addWidget(self._build_left_card(), 0)
        right = QVBoxLayout()
        right.setSpacing(16)
        right.addWidget(self._build_telemetry_card(), 3)
        right.addWidget(self._build_guide_card(), 0)
        body.addLayout(right, 1)
        outer.addLayout(body, 1)

        self._build_tray()

        self._timer = QTimer(self)
        self._timer.timeout.connect(self._refresh)
        self._timer.start(40)
        self._refresh()

        # 启动时自动检查更新（仅当作者发布了新 Release 才弹窗提醒）
        if not os.environ.get("PW_UI_DEMO") and not os.environ.get("PW_UI_SHOT"):
            QTimer.singleShot(1200, self._startup_check_async)

    # ---------------- 顶部 ----------------
    def _build_header(self) -> QHBoxLayout:
        bar = QHBoxLayout()
        bar.setSpacing(10)
        ic = QLabel()
        ic.setPixmap(_app_icon().pixmap(26, 26))
        ic.setFixedSize(26, 26)
        ic.setScaledContents(True)
        bar.addWidget(ic)
        brand = QLabel(
            '<span style="font-size:21px;font-weight:800;letter-spacing:2px;color:#f8eef4">'
            'CRYSTAL <b style="color:#ffa1d6">WHEEL</b></span>'
            '<span style="font-size:13px;color:#a58c98;letter-spacing:3px">　掌 舵 · 电脑端</span>')
        brand.setObjectName("brand")
        brand.setTextFormat(Qt.TextFormat.RichText)
        bar.addWidget(brand)
        bar.addStretch(1)

        self.badge = QLabel("● 等待手机连接")
        self.badge.setObjectName("badge")
        bar.addWidget(self.badge)

        btn_settings = QPushButton("设置")
        btn_settings.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_settings.clicked.connect(self._show_settings)
        bar.addWidget(btn_settings)

        btn_donate = QPushButton("支持作者")
        btn_donate.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_donate.clicked.connect(self._show_donate)
        bar.addWidget(btn_donate)

        btn_quit = QPushButton("退出程序")
        btn_quit.setObjectName("quitBtn")
        btn_quit.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_quit.clicked.connect(self._do_quit)
        bar.addWidget(btn_quit)
        return bar

    # ---------------- 左：配对 ----------------
    def _build_left_card(self) -> QFrame:
        card, lay = _card()
        card.setFixedWidth(338)

        title = QLabel("手机连接")
        title.setObjectName("cardTitle")
        lay.addWidget(title)

        self.qr = QLabel()
        self.qr.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.qr.setFixedSize(212, 212)
        self.qr.setWordWrap(True)
        self.qr.setStyleSheet("background:#ffffff;border-radius:16px;padding:8px;color:#2a1620;font-size:12px;")
        wrap = QHBoxLayout()
        wrap.addStretch(1)
        wrap.addWidget(self.qr)
        wrap.addStretch(1)
        lay.addLayout(wrap)

        self.lbl_url = QLabel("-")
        self.lbl_url.setObjectName("urlBox")
        self.lbl_url.setWordWrap(True)
        self.lbl_url.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.lbl_url.setFixedHeight(48)
        lay.addWidget(self.lbl_url)

        row_copy = QHBoxLayout()
        row_copy.setSpacing(8)
        self.btn_copy = QPushButton("复制手机地址")
        self.btn_copy.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_copy.clicked.connect(self._copy_url)
        row_copy.addWidget(self.btn_copy)
        self.btn_usb = QPushButton("USB 数据线")
        self.btn_usb.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_usb.setToolTip("不用 Wi-Fi，插一根数据线连接手机（USB 网络共享 / ADB 直连）")
        self.btn_usb.clicked.connect(self._show_usb_dialog)
        row_copy.addWidget(self.btn_usb)
        self.btn_fix_net = QPushButton("修复局域网")
        self.btn_fix_net.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_fix_net.setToolTip("放行防火墙 UDP 47777 / TCP 8443-8459，解决手机搜不到或连不上电脑")
        self.btn_fix_net.clicked.connect(self._fix_lan)
        row_copy.addWidget(self.btn_fix_net)
        lay.addLayout(row_copy)

        self.lbl_link = QLabel("当前：Wi-Fi 局域网")
        self.lbl_link.setObjectName("tiny")
        self.lbl_link.setStyleSheet("color:#a58c98;font-size:11px")
        lay.addWidget(self.lbl_link)

        # 配对码
        pairBox = QFrame()
        pairBox.setStyleSheet("QFrame{background:#0f090c;border:1px solid #33202a;border-radius:12px}")
        pb = QVBoxLayout(pairBox)
        pb.setContentsMargins(14, 10, 14, 12)
        pb.setSpacing(2)
        cap = QLabel("配 对 码")
        cap.setObjectName("tiny")
        pb.addWidget(cap)
        self.lbl_pair = QLabel("------")
        self.lbl_pair.setObjectName("pairCode")
        self.lbl_pair.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        pair_row = QHBoxLayout()
        pair_row.setSpacing(8)
        pair_row.addWidget(self.lbl_pair)
        pair_row.addStretch(1)
        self.lbl_copy_tip = QLabel("")
        self.lbl_copy_tip.setStyleSheet("color:#ffa1d6;font-size:11px")
        pair_row.addWidget(self.lbl_copy_tip, 0, Qt.AlignmentFlag.AlignVCenter)
        self.btn_copy_pair = QPushButton()
        self.btn_copy_pair.setObjectName("copyIconBtn")
        self.btn_copy_pair.setFixedSize(36, 36)
        self.btn_copy_pair.setIconSize(QSize(18, 18))
        self.btn_copy_pair.setIcon(_glyph_icon("copy"))
        self.btn_copy_pair.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_copy_pair.setToolTip("复制配对码")
        self.btn_copy_pair.setAccessibleName("复制配对码")
        self.btn_copy_pair.clicked.connect(self._copy_pair)
        pair_row.addWidget(self.btn_copy_pair, 0, Qt.AlignmentFlag.AlignVCenter)
        pb.addLayout(pair_row)
        lay.addWidget(pairBox)
        lay.addStretch(1)
        return card

    # ---------------- 右：遥测 ----------------
    def _build_telemetry_card(self) -> QFrame:
        card, lay = _card()
        head = QHBoxLayout()
        title = QLabel("实时手柄输出")
        title.setObjectName("cardTitle")
        head.addWidget(title)
        head.addStretch(1)
        self.lbl_phone = QLabel("手机：未连接")
        self.lbl_phone.setObjectName("dim")
        head.addWidget(self.lbl_phone)
        lay.addLayout(head)

        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(12)
        self.bar_steer = MeterBar("steer")
        self.bar_thr = MeterBar("pedal", "#ffa1d6")
        self.bar_brk = MeterBar("pedal", "#ff6f7d")
        rows = [
            ("转向", self.bar_steer, "lbl_lx"),
            ("油门", self.bar_thr, "lbl_thr"),
            ("刹车", self.bar_brk, "lbl_brk"),
        ]
        self._val_labels: dict[str, QLabel] = {}
        for i, (name, bar, attr) in enumerate(rows):
            lab = QLabel(name)
            lab.setFixedWidth(34)
            lab.setStyleSheet("color:#bfa9b4;font-size:12.5px;font-weight:600")
            grid.addWidget(lab, i, 0)
            grid.addWidget(bar, i, 1)
            val = QLabel("0%")
            val.setObjectName("val")
            val.setFixedWidth(108)
            val.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            grid.addWidget(val, i, 2)
            self._val_labels[attr] = val
        grid.setColumnStretch(1, 1)
        lay.addLayout(grid)

        # 按键
        self.lbl_btn_head = QLabel("欧卡面板按键　（按下时高亮）")
        self.lbl_btn_head.setObjectName("tiny")
        lay.addSpacing(4)
        lay.addWidget(self.lbl_btn_head)
        row = QHBoxLayout()
        row.setSpacing(7)
        self._pills: dict[str, QLabel] = {}
        for key, name, hint in ACTION_PILLS:
            pill = QLabel(f'{name} <span style="color:#8a7580;font-size:10px">{hint}</span>')
            pill.setObjectName("pill")
            pill.setTextFormat(Qt.TextFormat.RichText)
            pill.setAlignment(Qt.AlignmentFlag.AlignCenter)
            pill.setToolTip(f"{name}（快捷键 {hint}，游戏窗口需保持焦点）" if key not in ("lb", "rb") else f"{name}（手柄 {hint}）")
            self._pills[key] = pill
            self._pill_state[key] = False
            row.addWidget(pill)
        row.addStretch(1)
        lay.addLayout(row)
        lay.addStretch(1)
        return card

    # ---------------- 右：欧卡2 状态 + 教程 ----------------
    def _build_guide_card(self) -> QFrame:
        card, lay = _card()
        head = QHBoxLayout()
        title = QLabel("欧卡2 状态")
        title.setObjectName("cardTitle")
        head.addWidget(title)
        head.addStretch(1)
        self._ets2_state = ""
        self.lbl_ets2 = QLabel("● 准备自动切换手柄")
        self.lbl_ets2.setObjectName("ets2Badge")
        head.addWidget(self.lbl_ets2, 0, Qt.AlignmentFlag.AlignVCenter)
        lay.addLayout(head)

        # BeyondCab 冲突防护提示（仅旧版 BeyondCab 触发兼容模式时显示）
        self.banner = QFrame()
        self.banner.setObjectName("bcBanner")
        bl = QVBoxLayout(self.banner)
        bl.setContentsMargins(12, 10, 12, 10)
        bl.setSpacing(8)
        self.lbl_banner = QLabel("")
        self.lbl_banner.setObjectName("bcText")
        self.lbl_banner.setWordWrap(True)
        bl.addWidget(self.lbl_banner)
        brow = QHBoxLayout()
        self.btn_bc_update = QPushButton("打开 BeyondCab 升级页")
        self.btn_bc_update.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_bc_update.clicked.connect(self._open_beyondcab)
        brow.addWidget(self.btn_bc_update)
        brow.addStretch(1)
        bl.addLayout(brow)
        self.banner.hide()
        lay.addWidget(self.banner)

        row = QHBoxLayout()
        btn_tut = QPushButton("使用教程")
        btn_tut.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_tut.clicked.connect(self._show_tutorial)
        row.addWidget(btn_tut)
        row.addStretch(1)
        self.btn_launch = QPushButton("▶ 启动欧卡2")
        self.btn_launch.setObjectName("launchBtn")
        self.btn_launch.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_launch.setToolTip("自动识别欧卡2 安装目录并启动游戏（Alt+E）；识别不到时可手动选择 eurotrucks2.exe")
        self.btn_launch.clicked.connect(self._launch_ets2)
        row.addWidget(self.btn_launch)
        lay.addLayout(row)
        lay.addStretch(1)
        QShortcut(QKeySequence("Alt+E"), self, activated=self._launch_ets2)
        return card

    # ---------------- 一键启动欧卡2 ----------------
    def _launch_ets2(self) -> None:
        """启动成功完全静默；仅在真正失败时弹窗说明原因与解决方案。"""
        def fail(reason: str) -> None:
            self.srv.log("启动欧卡2失败: " + reason)
            QMessageBox.warning(
                self, "启动欧卡2失败",
                "原因：%s\n\n解决方案：\n"
                "1. 确认已安装欧卡2，且 eurotrucks2.exe 路径有效（通常在 Steam 库目录的 bin\\win_x64 下）；\n"
                "2. 若提示权限不足或拒绝访问，右键以管理员身份运行 CrystalWheel.exe，并检查杀毒软件是否拦截；\n"
                "3. 若游戏启动后立刻退出，先手动双击 eurotrucks2.exe，确认 DirectX / VC++ 运行库齐全；\n"
                "4. 也可直接在 Steam 库中启动欧卡2，本程序会自动识别并切换虚拟手柄。"
                % reason[:240],
            )

        try:
            if getattr(self.srv, "_ets2_running", lambda: False)():
                self.srv.log("欧卡2 已在运行，跳过重复启动")
                return
            exe = find_ets2_exe(self.srv, self._ui_settings.get("ets2_exe", ""))
            if exe is None:
                chosen, _ = QFileDialog.getOpenFileName(
                    self, "选择欧卡2 程序（eurotrucks2.exe）", "",
                    "欧卡2 程序 (eurotrucks2.exe);;所有程序 (*.exe)")
                if not chosen:
                    return
                exe = Path(chosen)
                if exe.name.lower() != "eurotrucks2.exe":
                    QMessageBox.warning(
                        self, "启动欧卡2失败",
                        "原因：选择的文件不是欧卡2 主程序 eurotrucks2.exe。\n\n"
                        "解决方案：请在游戏安装目录的 bin\\win_x64 下选择 eurotrucks2.exe，"
                        "或直接在 Steam 库中启动欧卡2。")
                    return
                self._ui_settings["ets2_exe"] = str(exe)
                self._save_ui_settings()
            deploy_telemetry_to_exe(self.srv, exe)
            proc = subprocess.Popen([str(exe)], cwd=str(exe.parent), close_fds=True)
            # 短暂观察是否秒退；正常启动全程静默
            for _ in range(6):
                time.sleep(0.1)
                QApplication.processEvents()
                if proc.poll() is not None:
                    break
            rc = proc.poll()
            if rc is not None and rc != 0:
                fail("游戏进程启动后立即退出（退出码 %s），可能是缺少运行库、文件损坏或被安全软件拦截。" % rc)
                return
            self.srv.log("已启动欧卡2: " + str(exe))
        except Exception as exc:
            fail("%r" % (exc,))

    def _show_tutorial(self) -> None:
        dlg = QDialog(self)
        dlg.setWindowTitle("Crystal Wheel 使用教程")
        dlg.setStyleSheet(
            "QDialog{background:#0a0709}"
            "QScrollArea{background:transparent;border:none}"
            "QScrollArea>QWidget>QWidget{background:transparent}"
            "QLabel#guide{color:#cfbcc6;font-size:12.5px}")
        dlg.resize(600, 560)
        lay = QVBoxLayout(dlg)
        lay.setContentsMargins(18, 16, 18, 14)
        lab = QLabel(TUTORIAL_HTML)
        lab.setObjectName("guide")
        lab.setTextFormat(Qt.TextFormat.RichText)
        lab.setWordWrap(True)
        lab.setAlignment(Qt.AlignmentFlag.AlignTop)
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setFrameShape(QFrame.Shape.NoFrame)
        sc.setWidget(lab)
        lay.addWidget(sc, 1)
        row = QHBoxLayout()
        row.addStretch(1)
        btn_close = QPushButton("关闭")
        btn_close.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_close.clicked.connect(dlg.accept)
        row.addWidget(btn_close)
        lay.addLayout(row)
        dlg.exec()

    def _panel_api(self, path: str, body: dict | None = None) -> dict:
        """调用本机调试面板 API（用于 USB 数据线状态与一键直连）。"""
        port = getattr(self.hub, "panel_port", 0)
        if not port:
            return {}
        data = json.dumps(body).encode("utf-8") if body is not None else None
        req = urllib.request.Request(
            "http://127.0.0.1:%d%s" % (port, path),
            data=data,
            method="POST" if body is not None else "GET",
            headers={"Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(req, timeout=8) as r:
                return json.loads(r.read().decode("utf-8"))
        except Exception as exc:
            self.srv.log("面板 API %s 失败: %r" % (path, exc))
            return {}

    def _fix_lan(self) -> None:
        """一键放行 Windows 防火墙入站端口，并给出网络类别/VPN 排查提示。"""
        res = self._panel_api("/api/net/fix", {"elevate": True}) or {}
        ok = bool(res.get("ok"))
        msg = str(res.get("msg") or "")
        hint = str(res.get("hint") or "")
        text = msg or ("未完成防火墙设置，请确认 UAC 弹窗点了「是」")
        if hint:
            text += "\n" + hint
        text += ("\n\n若仍搜不到电脑，请依次检查：\n"
                 "· 关闭 VPN / 游戏加速器后重试（虚拟网卡会让手机连到错误地址）\n"
                 "· Windows「网络和 Internet」把当前 Wi-Fi 设为「专用网络」\n"
                 "· 路由器未开启「AP 隔离 / 无线隔离」\n"
                 "· 玩 TruckersMP 联运时建议用 Wi-Fi 或 ADB 直连，避免 USB 网络共享改变默认网关")
        (QMessageBox.information if ok else QMessageBox.warning)(
            self, "局域网连接修复", text)

    def _show_usb_dialog(self) -> None:
        """USB 数据线连接向导：USB 网络共享（零门槛）与内置 adb 直连（进阶）。"""
        dlg = QDialog(self)
        dlg.setWindowTitle("USB 数据线连接 · Crystal Wheel")
        dlg.setStyleSheet("QDialog{background:#0a0709}QLabel{color:#dccbd4}")
        dlg.resize(540, 560)
        lay = QVBoxLayout(dlg)
        lay.setContentsMargins(18, 16, 18, 14)
        lay.setSpacing(10)

        head = QLabel("只用一根 USB 数据线即可连接，不依赖 Wi-Fi / 路由器 / 防火墙。两种方式任选其一：")
        head.setWordWrap(True)
        head.setStyleSheet("color:#f8eef4;font-size:13px;font-weight:600")
        lay.addWidget(head)

        # 方式一：USB 网络共享
        box1 = QFrame()
        box1.setStyleSheet("QFrame{background:#140c11;border:1px solid #3a2232;border-radius:12px}")
        b1 = QVBoxLayout(box1)
        b1.setContentsMargins(14, 12, 14, 12)
        b1.setSpacing(6)
        t1 = QLabel("① USB 网络共享（推荐 · 不用开启 USB 调试）")
        t1.setStyleSheet("color:#ffa1d6;font-size:13px;font-weight:700")
        b1.addWidget(t1)
        s1 = QLabel("手机：设置 → 更多连接 / 便携式热点 → 打开「USB 网络共享」\n"
                    "电脑：Windows 自动识别 USB 网卡，地址会自动出现在下方，手机 App 也会自动搜到。")
        s1.setWordWrap(True)
        s1.setStyleSheet("color:#bfa9b4;font-size:12px")
        b1.addWidget(s1)
        lbl_usb_ip = QLabel("检测中…")
        lbl_usb_ip.setWordWrap(True)
        lbl_usb_ip.setStyleSheet("color:#ffb547;font-size:12px")
        b1.addWidget(lbl_usb_ip)
        r1 = QHBoxLayout()
        b_refresh = QPushButton("刷新检测")
        b_use_usb = QPushButton("用 USB 地址显示二维码")
        for b in (b_refresh, b_use_usb):
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            r1.addWidget(b)
        r1.addStretch(1)
        b1.addLayout(r1)
        lay.addWidget(box1)

        # 方式二：ADB 直连
        box2 = QFrame()
        box2.setStyleSheet("QFrame{background:#140c11;border:1px solid #3a2232;border-radius:12px}")
        b2 = QVBoxLayout(box2)
        b2.setContentsMargins(14, 12, 14, 12)
        b2.setSpacing(6)
        t2 = QLabel("② ADB 数据线直连（更稳定 · 完全绕开网络）")
        t2.setStyleSheet("color:#ffa1d6;font-size:13px;font-weight:700")
        b2.addWidget(t2)
        s2 = QLabel("手机：设置 → 开发者选项 → 打开「USB 调试」，插线后在手机弹窗点「允许」。\n"
                    "电脑：点击下方按钮一键建立 adb reverse，手机填 127.0.0.1:8443（配对码不变）。")
        s2.setWordWrap(True)
        s2.setStyleSheet("color:#bfa9b4;font-size:12px")
        b2.addWidget(s2)
        lbl_adb = QLabel("检测中…")
        lbl_adb.setWordWrap(True)
        lbl_adb.setStyleSheet("color:#ffb547;font-size:12px")
        b2.addWidget(lbl_adb)
        r2 = QHBoxLayout()
        b_adb = QPushButton("一键建立 USB 直连")
        b_wifi = QPushButton("恢复 Wi-Fi 地址")
        for b in (b_adb, b_wifi):
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            r2.addWidget(b)
        r2.addStretch(1)
        b2.addLayout(r2)
        lay.addWidget(box2)

        lbl_cur = QLabel("当前二维码地址：-")
        lbl_cur.setWordWrap(True)
        lbl_cur.setStyleSheet("color:#a58c98;font-size:11.5px")
        lay.addWidget(lbl_cur)

        def refresh() -> dict:
            st = self._panel_api("/api/usb/status")
            ips = list(st.get("usb_ips") or [])
            if ips:
                lbl_usb_ip.setText("已检测到 USB 网卡：" + "、".join(ips))
                lbl_usb_ip.setStyleSheet("color:#ffa1d6;font-size:12px")
            else:
                lbl_usb_ip.setText("暂未检测到 USB 网卡：请插好数据线，并在手机上打开「USB 网络共享」")
                lbl_usb_ip.setStyleSheet("color:#ffb547;font-size:12px")
            adb_ok = bool(st.get("adb_available"))
            devs = list(st.get("devices") or [])
            auth = [d for d in devs if d.get("state") == "device"]
            unauth = [d for d in devs if d.get("state") == "unauthorized"]
            if not adb_ok:
                msg = "内置 adb 不可用"
            elif auth:
                msg = "已识别 %d 台手机（%s）" % (len(auth), auth[0].get("serial", ""))
            elif unauth:
                msg = "手机已插入但未授权：请在手机弹窗点「允许 USB 调试」"
            else:
                msg = "内置 adb 就绪，等待插入已开启「USB 调试」的手机"
            if st.get("reverse_ok"):
                msg += " · USB 直连已建立"
            lbl_adb.setText(msg)
            lbl_adb.setStyleSheet("color:%s;font-size:12px" % ("#ffa1d6" if st.get("reverse_ok") else "#ffb547"))
            lbl_cur.setText("当前二维码地址：" + (self.hub.url or "-"))
            return st

        def use_usb() -> None:
            st = refresh()
            if not (st.get("usb_ips") or []):
                QMessageBox.information(dlg, "USB 网络共享",
                                        "还没检测到 USB 网卡。\n请先用数据线连接手机，并在手机上打开「USB 网络共享」，再点刷新检测。")
                return
            self._panel_api("/api/usb/link", {"link": "usb"})
            refresh()

        def do_adb() -> None:
            res = self._panel_api("/api/usb/reverse", {})
            if res.get("ok"):
                self._panel_api("/api/usb/link", {"link": "adb"})
                refresh()
                QMessageBox.information(dlg, "USB 直连已建立",
                                        "电脑端已把端口映射到手机 127.0.0.1。\n"
                                        "打开手机 Crystal Wheel App，在「USB 数据线」里选「ADB 直连」填入 127.0.0.1:%d，"
                                        "输入配对码 %s 即可；左侧二维码也已同步更新。" %
                                        (getattr(self.hub, "https_port", 8443), getattr(self.hub, "pair", "")))
            else:
                QMessageBox.warning(dlg, "USB 直连失败",
                                    str(res.get("msg") or "未能建立 adb reverse，请确认手机已开启 USB 调试并点允许。"))
                refresh()

        def use_wifi() -> None:
            self._panel_api("/api/usb/link", {"link": "wifi"})
            refresh()

        b_refresh.clicked.connect(refresh)
        b_use_usb.clicked.connect(use_usb)
        b_adb.clicked.connect(do_adb)
        b_wifi.clicked.connect(use_wifi)
        refresh()

        row = QHBoxLayout()
        row.addStretch(1)
        btn_close = QPushButton("关闭")
        btn_close.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_close.clicked.connect(dlg.accept)
        row.addWidget(btn_close)
        lay.addLayout(row)
        dlg.exec()

    def _show_donate(self) -> None:
        dlg = QDialog(self)
        dlg.setWindowTitle("支持作者 · Crystal Wheel")
        dlg.setStyleSheet("QDialog{background:#0a0709}QLabel{color:#dccbd4}")
        dlg.resize(620, 500)
        lay = QVBoxLayout(dlg)
        lay.setContentsMargins(18, 16, 18, 14)
        tip = QLabel("如果 Crystal Wheel 帮到你了，欢迎扫码支持一下（微信 / 支付宝，自愿打赏）")
        tip.setWordWrap(True)
        tip.setStyleSheet("color:#f8eef4;font-size:13px;margin-bottom:6px")
        lay.addWidget(tip)
        root = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
        row = QHBoxLayout()
        row.setSpacing(16)
        for label, fname in (("微信支付", "web/donate-wechat.png"), ("支付宝", "web/donate-alipay.jpg")):
            cell = QVBoxLayout()
            cell.setAlignment(Qt.AlignmentFlag.AlignCenter)
            cap = QLabel(label)
            cap.setAlignment(Qt.AlignmentFlag.AlignCenter)
            cap.setStyleSheet("color:#ffa1d6;font-size:13px;font-weight:700")
            cell.addWidget(cap)
            img = QLabel()
            p = root / fname
            if p.is_file():
                pix = _pixmap_from_image_file(p)
                img.setPixmap(pix.scaledToWidth(240, Qt.TransformationMode.SmoothTransformation))
            else:
                img.setText(f"缺少图片：{fname}")
            img.setAlignment(Qt.AlignmentFlag.AlignCenter)
            cell.addWidget(img)
            row.addLayout(cell)
        lay.addLayout(row, 1)
        foot = QHBoxLayout()
        foot.addStretch(1)
        btn_close = QPushButton("关闭")
        btn_close.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_close.clicked.connect(dlg.accept)
        foot.addWidget(btn_close)
        lay.addLayout(foot)
        dlg.exec()

    # ---------------- 更新检查 ----------------
    def _ui_settings_path(self) -> Path:
        base = getattr(self.srv, "DATA_DIR", None)
        if not base:
            base = Path(os.environ.get("LOCALAPPDATA") or str(Path.home())) / "Crystal Wheel"
        return Path(base) / "settings.json"

    def _load_ui_settings(self) -> dict:
        p = self._ui_settings_path()
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
        except Exception:
            pass
        return {"auto_check_update": True, "dismissed_update_tag": ""}

    def _save_ui_settings(self) -> None:
        p = self._ui_settings_path()
        try:
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(json.dumps(self._ui_settings, ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception as exc:
            self.srv.log("保存桌面设置失败: %r" % (exc,))

    @staticmethod
    def _local_tag() -> str:
        if update_check is not None:
            return str(update_check.baseline().get("tag") or "v2.1.1")
        return "v2.1.1"

    def _startup_check_async(self) -> None:
        if update_check is None or self._quitting:
            return
        if not self._ui_settings.get("auto_check_update", True):
            return

        def work() -> None:
            try:
                res = update_check.startup_check()
            except Exception:
                res = None
            if res and not self._quitting:
                QTimer.singleShot(0, lambda: self._prompt_startup_update(res))

        threading.Thread(target=work, name="pw-update-check", daemon=True).start()

    def _prompt_startup_update(self, res: dict) -> None:
        if self._quitting or not res.get("startup_prompt"):
            return
        tag = str(res.get("remote_tag") or "")
        if tag and tag == self._ui_settings.get("dismissed_update_tag"):
            return
        mb = QMessageBox(self)
        mb.setWindowTitle("Crystal Wheel 新版本提醒")
        mb.setIcon(QMessageBox.Icon.Information)
        mb.setText("发现新版本 %s（当前 %s）" % (tag, res.get("local_tag") or self._local_tag()))
        mb.setInformativeText((res.get("detail") or "") + "\n\n是否现在打开下载页？")
        b_open = mb.addButton("打开下载页", QMessageBox.ButtonRole.AcceptRole)
        mb.addButton("稍后提醒", QMessageBox.ButtonRole.RejectRole)
        b_never = mb.addButton("不再提示此版本", QMessageBox.ButtonRole.ResetRole)
        mb.exec()
        if mb.clickedButton() is b_open:
            self._open_update_page(res.get("release_url"))
        elif mb.clickedButton() is b_never:
            self._ui_settings["dismissed_update_tag"] = tag
            self._save_ui_settings()

    def _open_update_page(self, url: str = "") -> None:
        target = url or (update_check.RELEASE_URL if update_check else
                         "https://github.com/Zrx66688/CrystalWheel/releases/latest")
        try:
            webbrowser.open(target)
        except Exception:
            pass

    def _show_settings(self, prefill_note: str = "") -> None:
        dlg = QDialog(self)
        dlg.setWindowTitle("设置 · Crystal Wheel")
        dlg.setStyleSheet("QDialog{background:#0a0709}QLabel{color:#dccbd4}"
                          "QCheckBox{color:#dccbd4;font-size:12.5px}"
                          "QPushButton#checkUpdBtn{background:rgba(255,161,214,.14);"
                          "border:1px solid rgba(255,161,214,.6);color:#ffa1d6}")
        dlg.resize(520, 560)
        lay = QVBoxLayout(dlg)
        lay.setContentsMargins(20, 18, 20, 16)
        lay.setSpacing(12)

        title = QLabel("软件更新设置")
        title.setStyleSheet("color:#ffa1d6;font-size:15px;font-weight:700")
        lay.addWidget(title)
        ver = QLabel("当前版本：%s" % self._local_tag())
        ver.setStyleSheet("color:#a58c98;font-size:12px")
        lay.addWidget(ver)

        cb = QCheckBox("启动时自动检查新版本（仅发布新 Release 时提醒）")
        cb.setChecked(bool(self._ui_settings.get("auto_check_update", True)))
        cb.toggled.connect(lambda on: (
            self._ui_settings.__setitem__("auto_check_update", bool(on)),
            self._save_ui_settings()))
        lay.addWidget(cb)

        tip = QLabel("同一 Release 内原地更新安装包时不会在启动时弹窗；\n"
                     "可随时点「检查更新」查看电脑端与手机 APK 是否需要重装。")
        tip.setWordWrap(True)
        tip.setStyleSheet("color:#8a7580;font-size:11.5px")
        lay.addWidget(tip)

        status = QLabel("")
        status.setWordWrap(True)
        status.setStyleSheet("color:#ffa1d6;font-size:12px")
        lay.addWidget(status)

        row = QHBoxLayout()
        row.addStretch(1)
        btn_check = QPushButton("检查更新")
        btn_check.setObjectName("checkUpdBtn")
        btn_check.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_dl = QPushButton("打开下载页")
        btn_dl.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_close = QPushButton("关闭")
        btn_close.setCursor(Qt.CursorShape.PointingHandCursor)

        def do_check() -> None:
            if update_check is None:
                status.setText("当前程序缺少更新检查模块")
                return
            btn_check.setEnabled(False)
            status.setText("正在检查更新…")

            def work() -> None:
                try:
                    res = update_check.check()
                except Exception as exc:
                    res = {"ok": False, "title": "暂时无法检查更新",
                           "detail": "检查更新失败：%s" % (exc,), "apk_hint": ""}
                if not self._quitting:
                    QTimer.singleShot(0, lambda: finish(res))

            def finish(res: dict) -> None:
                btn_check.setEnabled(True)
                status.setText(res.get("title") or "")
                self._show_update_dialog(res)

            threading.Thread(target=work, name="pw-update-manual", daemon=True).start()

        btn_check.clicked.connect(do_check)
        btn_dl.clicked.connect(lambda: self._open_update_page())
        btn_close.clicked.connect(dlg.accept)
        row.addWidget(btn_check)
        row.addWidget(btn_dl)
        row.addWidget(btn_close)
        lay.addLayout(row)

        # ---------------- 诊断日志与问题反馈 ----------------
        sep = QFrame()
        sep.setFrameShape(QFrame.Shape.HLine)
        sep.setStyleSheet("color:#3a2232;background:#3a2232")
        lay.addWidget(sep)

        diag_title = QLabel("诊断与日志（问题反馈）")
        diag_title.setStyleSheet("color:#ffa1d6;font-size:15px;font-weight:700")
        lay.addWidget(diag_title)
        diag_tip = QLabel("出错时请填写你发现的问题，再点「上传诊断日志」。"
                          "日志仅在点击后收集，IP 只保留网段，配对码 / 用户名 / 路径 / 令牌会自动隐藏。")
        diag_tip.setWordWrap(True)
        diag_tip.setStyleSheet("color:#8a7580;font-size:11.5px")
        lay.addWidget(diag_tip)

        diag_note = QTextEdit()
        diag_note.setPlaceholderText("描述你发现了什么错误，例如：有时进不去软件、设置页下滑不动、方向盘一卡一卡…")
        diag_note.setFixedHeight(84)
        diag_note.setStyleSheet("QTextEdit{background:#120b10;border:1px solid #452a39;"
                                "border-radius:9px;color:#f8eef4;font-size:12px;padding:6px}")
        if prefill_note:
            diag_note.setPlainText(prefill_note[:diagnostics.MAX_NOTE_LEN if diagnostics else 1000])
        lay.addWidget(diag_note)

        diag_status = QLabel("")
        diag_status.setWordWrap(True)
        diag_status.setStyleSheet("color:#ffa1d6;font-size:12px")
        lay.addWidget(diag_status)

        def _build_diag() -> dict:
            if diagnostics is None:
                return {}
            return diagnostics.build_report(
                data_dir=self.srv.DATA_DIR, log_file=self.srv.LOG_FILE, hub=self.hub,
                recent_events=list(self.srv.DIAG_EVENTS),
                user_note=diag_note.toPlainText().strip()[:diagnostics.MAX_NOTE_LEN],
            )

        def _save_upload_url() -> str:
            if diagnostics is None:
                return ""
            url = diag_url.text().strip()
            try:
                return diagnostics.set_upload_url(self.srv.DATA_DIR, url)
            except ValueError as exc:
                diag_status.setText(str(exc))
                return ""

        def _do_upload() -> None:
            if diagnostics is None:
                diag_status.setText("当前程序缺少诊断模块")
                return
            url = _save_upload_url()
            if diag_status.text().startswith("上传地址必须"):
                return
            btn_upload.setEnabled(False)
            diag_status.setText("正在脱敏收集并上传…")
            report = _build_diag()
            report["mobile"] = getattr(self.hub, "diag_mobile", None) or {}
            if diag_shot.isChecked():
                report["screenshot_base64"] = _capture_shot()

            def work() -> None:
                try:
                    res = diagnostics.upload_report(report, self.srv.DATA_DIR, url)
                except Exception as exc:
                    res = {"ok": False, "detail": "上传失败：%s" % (exc,)}
                if not self._quitting:
                    QTimer.singleShot(0, lambda: finish(res))

            def finish(res: dict) -> None:
                btn_upload.setEnabled(True)
                code = report.get("diag_code") or ""
                diag_status.setText((res.get("detail") or "") +
                                    ("\n诊断码：" + code if code else ""))
                if res.get("ok"):
                    diagnostics.clear_pending_crash(self.srv.DATA_DIR)
                    QMessageBox.information(dlg, "诊断日志",
                                            "诊断报告已上传成功。\n诊断码：%s\n可在接收端看板按此码查看。" % code)

            threading.Thread(target=work, name="pw-diag-upload", daemon=True).start()

        def _do_copy() -> None:
            if diagnostics is None:
                return
            report = _build_diag()
            report["mobile"] = getattr(self.hub, "diag_mobile", None) or {}
            QApplication.clipboard().setText(diagnostics.format_report(report))
            diag_status.setText("诊断摘要已复制到剪贴板，可直接粘贴到聊天或 Issue。")

        def _do_export() -> None:
            if diagnostics is None:
                return
            report = _build_diag()
            report["mobile"] = getattr(self.hub, "diag_mobile", None) or {}
            txt_path, _ = diagnostics.save_report(report, self.srv.DATA_DIR)
            diag_status.setText("诊断报告已保存：\n" + str(txt_path))

        def _do_issue() -> None:
            if diagnostics is None:
                return
            _do_copy()
            webbrowser.open(diagnostics.ISSUE_URL)

        url_row = QHBoxLayout()
        url_row.addWidget(QLabel("上传地址（可选）"))
        diag_url = QLineEdit()
        diag_url.setPlaceholderText("https://… 留空则只生成报告并复制，不联网发送")
        try:
            diag_url.setText(diagnostics.load_upload_url(self.srv.DATA_DIR) if diagnostics else "")
        except Exception:
            pass
        diag_url.setStyleSheet("QLineEdit{background:#120b10;border:1px solid #452a39;border-radius:9px;"
                               "color:#f8eef4;font-size:11.5px;padding:5px}")
        url_row.addWidget(diag_url, 1)
        lay.addLayout(url_row)

        diag_shot = QCheckBox("附带电脑端窗口截图（仅点击上传时截取）")
        diag_shot.setChecked(False)
        diag_shot.setStyleSheet("QCheckBox{color:#a58c98;font-size:11.5px}")
        lay.addWidget(diag_shot)

        def _capture_shot() -> str:
            import base64
            try:
                pix = self.grab()
                if pix.isNull():
                    return ""
                buf = QBuffer()
                buf.open(QBuffer.OpenModeFlag.WriteOnly)
                pix.save(buf, "PNG")
                data = bytes(buf.data())
                buf.close()
                return "data:image/png;base64," + base64.b64encode(data).decode("ascii")
            except Exception:
                return ""

        diag_row = QHBoxLayout()
        btn_upload = QPushButton("上传诊断日志")
        btn_upload.setObjectName("checkUpdBtn")
        btn_upload.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_copy = QPushButton("复制诊断摘要")
        btn_copy.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_export = QPushButton("导出诊断包")
        btn_export.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_issue = QPushButton("去 GitHub 反馈")
        btn_issue.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_upload.clicked.connect(_do_upload)
        btn_copy.clicked.connect(_do_copy)
        btn_export.clicked.connect(_do_export)
        btn_issue.clicked.connect(_do_issue)
        for b in (btn_upload, btn_copy, btn_export, btn_issue):
            diag_row.addWidget(b)
        lay.addLayout(diag_row)

        dlg.exec()

    def _manual_check(self) -> None:
        if update_check is None:
            QMessageBox.information(self, "检查更新", "当前程序缺少更新检查模块。")
            return
        dlg = QMessageBox(self)
        dlg.setWindowTitle("检查更新")
        dlg.setIcon(QMessageBox.Icon.Information)
        dlg.setText("正在检查更新…")
        dlg.setStandardButtons(QMessageBox.StandardButton.NoButton)
        dlg.show()
        QApplication.processEvents()

        def work() -> None:
            try:
                res = update_check.check()
            except Exception as exc:
                res = {"ok": False, "title": "暂时无法检查更新",
                       "detail": "检查更新失败：%s" % (exc,), "apk_hint": ""}
            if not self._quitting:
                QTimer.singleShot(0, lambda: (dlg.accept(), self._show_update_dialog(res)))

        threading.Thread(target=work, name="pw-update-tray", daemon=True).start()

    def _show_update_dialog(self, res: dict) -> None:
        text = (res.get("title") or "检查更新") + "\n\n" + (res.get("detail") or "")
        apk_hint = res.get("apk_hint") or ""
        if apk_hint:
            text += "\n\n" + apk_hint
        mb = QMessageBox(self)
        mb.setWindowTitle("Crystal Wheel 检查更新")
        mb.setIcon(QMessageBox.Icon.Information if res.get("ok") else QMessageBox.Icon.Warning)
        mb.setText(text)
        mb.setStandardButtons(QMessageBox.StandardButton.Close)
        b_open = mb.addButton("打开下载页", QMessageBox.ButtonRole.ActionRole)
        mb.exec()
        if mb.clickedButton() is b_open:
            self._open_update_page(res.get("release_url"))

    # ---------------- 托盘 ----------------
    def _build_tray(self) -> None:
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return
        self.tray = QSystemTrayIcon(_app_icon(), self)
        self.tray.setToolTip(APP_TITLE)
        menu = QMenu()
        menu.setStyleSheet("QMenu{background:#140c11;color:#f8eef4;border:1px solid #3a2232;padding:6px}"
                           "QMenu::item{padding:6px 22px;border-radius:6px}"
                           "QMenu::item:selected{background:#38212f}")
        act_show = menu.addAction("显示主窗口")
        act_show.triggered.connect(self._show_normal)
        act_update = menu.addAction("检查更新")
        act_update.triggered.connect(self._manual_check)
        menu.addSeparator()
        act_quit = menu.addAction("退出程序")
        act_quit.triggered.connect(self._do_quit)
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(self._tray_activated)
        self.tray.show()

    def _tray_activated(self, reason) -> None:
        if reason in (QSystemTrayIcon.ActivationReason.Trigger, QSystemTrayIcon.ActivationReason.DoubleClick):
            self._show_normal()

    def _show_normal(self) -> None:
        self.showNormal()
        self.raise_()
        self.activateWindow()

    # ---------------- 逻辑 ----------------
    def _copy_pair(self) -> None:
        code = str(getattr(self.hub, "pair", "") or "").strip()
        if not code:
            return
        QApplication.clipboard().setText(code)
        btn = self.btn_copy_pair
        btn.setIcon(_glyph_icon("check"))
        btn.setToolTip("已复制配对码")
        self.lbl_copy_tip.setText("已复制")

        def _restore() -> None:
            try:
                btn.setIcon(_glyph_icon("copy"))
                btn.setToolTip("复制配对码")
                self.lbl_copy_tip.setText("")
            except RuntimeError:
                pass
        QTimer.singleShot(1200, _restore)

    def _open_beyondcab(self) -> None:
        try:
            webbrowser.open("https://github.com/Ku3rb1s/BeyondCab/releases/latest")
        except Exception:
            pass

    def _copy_url(self) -> None:
        url = self.hub.url if getattr(self.hub, "https_port", 0) else ""
        if not url:
            return
        QApplication.clipboard().setText(url)
        self.btn_copy.setText("已复制 ✓")
        QTimer.singleShot(1200, lambda: self.btn_copy.setText("复制手机地址"))

    def _set_badge(self, state: str, text: str) -> None:
        if state == self._badge_state and self.badge.text() == text:
            return
        self._badge_state = state
        self.badge.setText(text)
        self.badge.setProperty("state", state)
        self.badge.style().unpolish(self.badge)
        self.badge.style().polish(self.badge)

    def _set_pill(self, key: str, on: bool) -> None:
        if self._pill_state.get(key) == on:
            return
        self._pill_state[key] = on
        pill = self._pills[key]
        pill.setProperty("on", "true" if on else "false")
        pill.style().unpolish(pill)
        pill.style().polish(pill)

    def _refresh(self) -> None:
        hub = self.hub
        # 二维码 / 地址（等服务器确定端口与局域网 IP 后再生成）
        if hub.https_port and hub.ip and hub.ip != "127.0.0.1":
            url = hub.url
            if self.lbl_url.text() != url:
                self.lbl_url.setText(url)
            if url != self._qr_url:
                # 只有真正把像素画到 QLabel 上后才记录 _qr_url，失败时下一次刷新会重试
                try:
                    img = self.srv.qr_image(url)
                    w, h = img.size
                    raw = img.tobytes("raw", "RGB")
                    qimg = QImage(raw, w, h, w * 3, QImage.Format.Format_RGB888)
                    pm = QPixmap.fromImage(qimg.copy())
                    if pm.isNull():
                        raise RuntimeError("QPixmap.fromImage returned null")
                    pm = pm.scaled(196, 196, Qt.AspectRatioMode.KeepAspectRatio,
                                   Qt.TransformationMode.FastTransformation)
                    if pm.isNull():
                        raise RuntimeError("QPixmap.scaled returned null")
                    self.qr.setPixmap(pm)
                    self._qr_url = url
                except Exception as exc:
                    self.srv.log("二维码生成失败: %r" % (exc,))
                    self.qr.setText("二维码暂不可用\n请点「复制手机地址」")
            if self.lbl_pair.text() != hub.pair:
                self.lbl_pair.setText(hub.pair)

        link = getattr(hub, "usb_link", "wifi")
        link_text = {"wifi": "当前：Wi-Fi 局域网",
                     "usb": "当前：USB 网络共享",
                     "adb": "当前：USB 直连（ADB）"}.get(link, "当前：Wi-Fi 局域网")
        if self.lbl_link.text() != link_text:
            self.lbl_link.setText(link_text)

        msg = getattr(hub, "ets2_msg", "") or ""
        if msg:
            if "已自动切换" in msg:
                short, state = "● 手柄已自动切换", "on"
            elif "兼容模式" in msg:
                short, state = "● 兼容模式 · 键盘驾驶", "warn"
            elif "重启游戏" in msg:
                short, state = "● 重启游戏后生效", "warn"
            elif "重启本程序" in msg:
                short, state = "● 重启本程序后恢复", "warn"
            elif "未找到" in msg:
                short, state = "● 等待游戏存档", "warn"
            else:
                short, state = "● 请手动选择手柄", "warn"
            if short != self.lbl_ets2.text() or state != self._ets2_state:
                self._ets2_state = state
                self.lbl_ets2.setText(short)
                self.lbl_ets2.setToolTip(msg)
                self.lbl_ets2.setProperty("state", state)
                self.lbl_ets2.style().unpolish(self.lbl_ets2)
                self.lbl_ets2.style().polish(self.lbl_ets2)

        notice = getattr(hub, "notice", "") or ""
        if notice:
            resolved = bool(getattr(hub, "beyondcab_resolved", False))
            if notice != self._notice:
                self._notice = notice
                self.lbl_banner.setText(notice)
            if resolved != self._bc_resolved:
                self._bc_resolved = resolved
                self.btn_bc_update.setVisible(not resolved)
            if not self.banner.isVisible():
                self.banner.show()
        elif self.banner.isVisible():
            self.banner.hide()

        conn = bool(hub.connected)
        if conn:
            self._set_badge("on", "● 手机已连接" + (f" · {hub.phone_addr}" if hub.phone_addr else ""))
            self.lbl_phone.setText("手机：" + (hub.phone_addr or "已连接"))
            self.lbl_phone.setStyleSheet("color:#ffa1d6;font-size:12px")
        else:
            self._set_badge("off", "● 等待手机连接")
            self.lbl_phone.setText("手机：未连接")
            self.lbl_phone.setStyleSheet("color:#a58c98;font-size:12px")

        pad = hub.pad
        lx = float(getattr(pad, "lx", 0.0) or 0.0)
        thr = float(getattr(pad, "thr", 0.0) or 0.0)
        brk = float(getattr(pad, "brk", 0.0) or 0.0)
        self.bar_steer.set_value(lx)
        self.bar_thr.set_value(thr)
        self.bar_brk.set_value(brk)
        self._val_labels["lbl_lx"].setText(f"{lx * 100:+.0f}%")
        self._val_labels["lbl_thr"].setText(f"{thr * 100:.0f}%")
        self._val_labels["lbl_brk"].setText(f"{brk * 100:.0f}%")

        try:
            pressed = set(pad.pressed)
        except Exception:
            pressed = set()
        try:
            keys_down = set(getattr(pad, "keys", ()) or ())
        except Exception:
            keys_down = set()
        active = pressed | keys_down
        km = getattr(pad, "keymap", {}) or {}
        for key, name, hint in ACTION_PILLS:
            if key in ("lb", "rb"):
                cur = km.get(key) or ("PAD_LB" if key == "lb" else "PAD_RB")
                cur_hint = {"PAD_LB": "LB", "PAD_RB": "RB"}.get(cur)
                if cur_hint is None:
                    cur_hint = cur[3:] if cur.startswith("Key") else (cur[5:] if cur.startswith("Digit") else cur)
                txt = f'{name} <span style="color:#8a7580;font-size:10px">{cur_hint}</span>'
                pill = self._pills.get(key)
                if pill is not None and pill.text() != txt:
                    pill.setText(txt)
                    pill.setToolTip(f"{name}（当前按键 {cur_hint}，可在手机端设置 → 功能按键里改键）")
            self._set_pill(key, key in active)
        gear = str(getattr(hub, "gear", "N") or "N")
        head_txt = f"欧卡面板按键　（按下时高亮）　· 当前挡位 {gear}"
        if self.lbl_btn_head.text() != head_txt:
            self.lbl_btn_head.setText(head_txt)

    # ---------------- 退出 ----------------
    def _do_quit(self) -> None:
        if self._quitting:
            return
        self._quitting = True
        try:
            self._timer.stop()
        except Exception:
            pass
        try:
            self._stop_cb()
        except Exception:
            pass
        if self.tray is not None:
            self.tray.hide()
        QApplication.quit()

    def closeEvent(self, event) -> None:  # noqa: N802
        if self._quitting or self.tray is None:
            self._do_quit()
            event.accept()
            return
        # 点 X 静默最小化到托盘：不弹气泡通知，双击托盘图标可重新打开窗口
        event.ignore()
        self.hide()


def _install_crash_hooks(srv) -> None:
    """未捕获异常自动落盘到 crash.log，并留下 crash.pending 供下次启动提示。"""
    if diagnostics is None:
        return

    def _hook(exc_type, exc, tb):
        try:
            diagnostics.log_crash(srv.DATA_DIR, exc, "UI 主线程", srv.FATAL_MSG or "")
        except Exception:
            pass
        sys.__excepthook__(exc_type, exc, tb)

    def _thread_hook(arg):
        try:
            diagnostics.log_crash(srv.DATA_DIR, arg.exc_value,
                                  "后台线程:" + (arg.thread.name if arg.thread else "?"), "")
        except Exception:
            pass
        threading.__excepthook__(arg)

    sys.excepthook = _hook
    threading.excepthook = _thread_hook


def run(args, srv) -> int:
    """启动原生窗口 + 后台 asyncio 服务线程。args 为 server.py 的命令行参数。"""
    _install_crash_hooks(srv)
    app = QApplication.instance() or QApplication(sys.argv[:1])
    app.setQuitOnLastWindowClosed(False)
    app.setApplicationName("Crystal Wheel")
    app.setStyle("Fusion")
    app.setFont(QFont("Microsoft YaHei UI", 10))

    srv.UI_MODE = True
    try:
        srv.cleanup_stale_instances()
    except Exception:
        pass
    while True:
        try:
            hub = srv.Hub()
            break
        except SystemExit:
            # ViGEmBus 驱动瞬断等初始化错误：弹窗提供「重试启动」，无需反复双击或重启电脑
            msg = (srv.FATAL_MSG or ("初始化失败，请查看日志：\n" + str(srv.LOG_FILE)))
            msg += "\n\n点击「重试启动」会重新检测并恢复 ViGEmBus 驱动，通常无需重启电脑。"
            box = QMessageBox(QMessageBox.Icon.Critical, APP_TITLE, msg,
                              QMessageBox.StandardButton.Retry | QMessageBox.StandardButton.Cancel, None)
            box.button(QMessageBox.StandardButton.Retry).setText("重试启动")
            box.button(QMessageBox.StandardButton.Cancel).setText("退出")
            if box.exec() == QMessageBox.StandardButton.Retry:
                srv.FATAL_MSG = ""
                continue
            return 1
    if os.environ.get("PW_UI_DEMO"):
        # 仅用于离线截图自检
        hub.ip = "192.168.31.94"
        hub.pair = "AF5C24"
        hub.https_port = 8443
        hub.connected = True
        hub.last_seen = time.monotonic() + 60
        hub.phone_addr = "192.168.31.88"
        hub.pad.lx = 0.38
        hub.pad.thr = 0.74
        hub.pad.brk = 0.0
        hub.pad.pressed = {"lb"}
        hub.pad.keys = {"horn"}
        hub.gear = "D"

    holder = {"loop": None, "done": False, "error": None}

    def server_thread() -> None:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        holder["loop"] = loop
        try:
            code = loop.run_until_complete(srv.run_async(args, hub))
            if code not in (0, None) and not holder["error"]:
                holder["error"] = srv.FATAL_MSG or "服务启动失败"
        except SystemExit:
            holder["error"] = srv.FATAL_MSG or "服务启动失败"
        except Exception as exc:  # noqa: BLE001
            holder["error"] = "服务异常：" + str(exc)
            srv.log("server thread error: " + traceback.format_exc())
            if diagnostics is not None:
                diagnostics.log_crash(srv.DATA_DIR, exc, "服务线程", srv.FATAL_MSG or "")
        finally:
            try:
                loop.close()
            except Exception:
                pass
            holder["done"] = True

    def stop_server() -> None:
        loop = holder.get("loop")
        ev = getattr(hub, "stop_event", None)
        if loop is not None and ev is not None:
            try:
                loop.call_soon_threadsafe(ev.set)
            except Exception:
                pass
        t.join(timeout=4.0)

    t = threading.Thread(target=server_thread, name="pw-server", daemon=True)
    win = MainWindow(hub, srv, stop_server)
    win.show()
    t.start()

    # 服务线程异常退出时提示（不影响正常使用）
    def check_dead() -> None:
        if holder["done"] and holder["error"] and not win._quitting:
            QMessageBox.critical(win, "Crystal Wheel", str(holder["error"]))
            win._do_quit()

    guard = QTimer()
    guard.timeout.connect(check_dead)
    guard.start(250)

    # 上次异常退出提示：让用户一键带着崩溃摘要上传诊断日志
    if diagnostics is not None and not os.environ.get("PW_UI_SHOT") and not os.environ.get("PW_UI_DEMO"):
        def _prompt_last_crash() -> None:
            try:
                summary = diagnostics.pending_crash(srv.DATA_DIR)
            except Exception:
                summary = ""
            if not summary:
                return
            box = QMessageBox(QMessageBox.Icon.Warning, APP_TITLE,
                              "检测到上次运行时发生异常：\n\n" + summary[:300] +
                              "\n\n是否上传诊断日志帮助定位问题？",
                              QMessageBox.StandardButton.NoButton, win)
            b_up = box.addButton("上传诊断日志", QMessageBox.ButtonRole.AcceptRole)
            box.addButton("暂不上传", QMessageBox.ButtonRole.RejectRole)
            box.exec()
            if box.clickedButton() is b_up:
                win._show_settings(prefill_note="上次异常退出：" + summary[:300])
            else:
                diagnostics.clear_pending_crash(srv.DATA_DIR)

        QTimer.singleShot(900, _prompt_last_crash)

    shot = os.environ.get("PW_UI_SHOT")
    if shot:
        def _grab() -> None:
            try:
                win._refresh()
                win.grab().save(shot)
                srv.log("UI screenshot saved: " + shot)
            except Exception as exc:
                srv.log("UI screenshot failed: %r" % (exc,))
            win._do_quit()
        QTimer.singleShot(1300, _grab)
        guard.stop()  # 截图自检时不弹窗

    rc = app.exec()
    stop_server()
    return rc if isinstance(rc, int) else 0
