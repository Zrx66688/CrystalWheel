# -*- coding: utf-8 -*-
"""回归测试：CrystalWheel 的 TrackIR 借用/还原逻辑（不碰真实欧卡2 存档）。"""
import json, os, shutil, sys, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

_runs = Path(tempfile.mkdtemp(prefix='cw_test_local_'))
os.environ['LOCALAPPDATA'] = str(_runs)
os.environ['PW_TRACKIR_LOOK'] = 'on'
os.environ['PW_ETS2_DIR'] = str(_runs / 'ets2')

import server

DI_TOKEN = "di8.'{B53388A0-004A-11F2-8002-444553540000}|{028E045E-0000-0000-0000-504944564944}'"
XINPUT = 'xinput.xinput_gamepad_1'
TR_DEFAULT = {
    'mix trackiron': 'trackir.device.active?0',
    'mix trackiryaw': 'trackir.device.position.yaw?0',
    'mix trackirpitch': 'trackir.device.position.pitch?0',
}
TR_OVERRIDE = {
    'mix trackiron': '1',
    'mix trackiryaw': 'looklranaraw * 0.9',
    'mix trackirpitch': 'lookudanaraw * 0.35',
}


def profile_text(device_token=DI_TOKEN, trackir=None):
    tr = dict(TR_DEFAULT)
    if trackir:
        tr.update(trackir)
    lines = [
        'SiiNunit',
        '{',
        'input_config : _nameless.1.2.3.4 {',
        ' version: 32',
        ' config_lines: 600',
        ' config_lines[0]: "device keyboard `sys.keyboard`"',
        ' config_lines[2]: "device joy `%s`"' % device_token,
        ' config_lines[10]: "input j_steer `joy.x`"',
        ' config_lines[11]: "input j_throttle `joy.y`"',
        ' config_lines[12]: "input j_brake `joy.y`"',
        ' config_lines[14]: "input j_look_ud ``"',
        ' config_lines[15]: "input j_look_lr ``"',
        ' config_lines[16]: "constant c_lr_dz 0.100000"',
        ' config_lines[17]: "constant c_ud_dz 0.100000"',
        ' config_lines[19]: "constant c_steer_func 0.000000"',
        ' config_lines[20]: "constant c_steer_dz 0.000000"',
        ' config_lines[21]: "constant c_throt_dz 0.100000"',
        ' config_lines[22]: "constant c_brake_dz 0.100000"',
        ' config_lines[26]: "constant c_jzthrottle 0.000000"',
        ' config_lines[27]: "constant c_jithrottle 0.000000"',
        ' config_lines[28]: "constant c_jzbrake 0.000000"',
        ' config_lines[29]: "constant c_jibrake 0.000000"',
        ' config_lines[32]: "constant c_jisteer 1.000000"',
        ' config_lines[35]: "constant c_rsteersens 0.400000"',
        ' config_lines[36]: "constant c_asteersens 2.400000"',
        ' config_lines[40]: "constant c_relatsteer 1.000000"',
        ' config_lines[217]: "mix j_steer_c `1`"',
        ' config_lines[284]: "mix trackiron `%s`"' % tr['mix trackiron'],
        ' config_lines[285]: "mix trackiryaw `%s`"' % tr['mix trackiryaw'],
        ' config_lines[286]: "mix trackirpitch `%s`"' % tr['mix trackirpitch'],
        ' config_lines[287]: "mix trackirroll `trackir.device.position.roll?0`"',
        ' config_lines[333]: "mix steering `dsteering - memory(j_steer_c?1, (pow(normalize(abs(sel(c_jisteer, -j_steer?0, j_steer?0)), c_steer_dz), (1.0 + c_steer_func * 0.5)) * sign(sel(c_jisteer, -j_steer?0, j_steer?0)))) - semantical.steering?0`"',
        ' config_lines[350]: "mix dforward `keyboard.uarrow?0 | keyboard.w?0`"',
        ' config_lines[351]: "mix dbackward `keyboard.darrow?0 | keyboard.s?0`"',
        '}',
        '}',
    ]
    return ('\r\n'.join(lines) + '\r\n').encode('utf-8')


def trackir_lines(raw):
    out = {}
    for line in raw.decode('utf-8', 'replace').splitlines():
        for key in TR_DEFAULT:
            if '"mix ' + key.split(' ', 1)[1] + ' ' in line:
                out[key] = line.split('`')[1]
    return out


def fresh_root():
    root = Path(tempfile.mkdtemp(prefix='cw_test_'))
    return root


def setup(root, content, name='6C7373'):
    pdir = root / 'ets2' / 'steam_profiles' / name
    pdir.mkdir(parents=True, exist_ok=True)
    p = pdir / 'controls.sii'
    p.write_bytes(content)
    state = server.DATA_DIR / 'ets2_autoswitch.json'
    if state.exists():
        state.unlink()
    os.environ['PW_ETS2_DIR'] = str(root / 'ets2')
    return p


def run_case(content, mode, auto_headtrack=None):
    root = fresh_root()
    p = setup(root, content)
    if mode == 'auto':
        os.environ.pop('PW_TRACKIR_LOOK', None)
    else:
        os.environ['PW_TRACKIR_LOOK'] = mode
    orig = None
    if auto_headtrack is not None:
        orig = server._headtrack_software_running
        server._headtrack_software_running = lambda: auto_headtrack
    try:
        sw = server.Ets2AutoSwitch(DI_TOKEN, 1)
        sw.ensure()
        mid = p.read_bytes()
        sw.restore()
        end = p.read_bytes()
    finally:
        if orig is not None:
            server._headtrack_software_running = orig
        shutil.rmtree(root, ignore_errors=True)
    return mid, end


passed = failed = 0


def check(label, cond, detail=''):
    global passed, failed
    if cond:
        passed += 1
        print('  PASS', label)
    else:
        failed += 1
        print('  FAIL', label, detail)


orig_text = profile_text()

print('[1] 正常存档 + 允许借用：运行期间改写 TrackIR，退出后完整还原')
mid, end = run_case(orig_text, 'on')
check('运行中 TrackIR 被改写', trackir_lines(mid) == TR_OVERRIDE, trackir_lines(mid))
check('退出后文件逐字节还原', end == orig_text)

print('[2] 正常存档 + 保留头部追踪(off)：不改写 TrackIR')
mid, end = run_case(orig_text, 'off')
check('运行中 TrackIR 保持默认', trackir_lines(mid) == TR_DEFAULT, trackir_lines(mid))
check('退出后文件逐字节还原', end == orig_text)

leftover = profile_text(device_token=XINPUT, trackir=TR_OVERRIDE)

print('[3] 旧版遗留：XInput 设备 + TrackIR 改写 + 无状态文件，off 模式立即自愈')
mid, end = run_case(leftover, 'off')
check('运行中即还原为默认绑定', trackir_lines(mid) == TR_DEFAULT, trackir_lines(mid))
check('退出后仍是默认绑定', trackir_lines(end) == TR_DEFAULT, trackir_lines(end))

print('[4] 旧版遗留：XInput 设备 + TrackIR 改写 + 无状态文件，on 模式退出还原为默认（不固化改写）')
mid, end = run_case(leftover, 'on')
check('运行中为改写值', trackir_lines(mid) == TR_OVERRIDE, trackir_lines(mid))
check('退出后还原为默认绑定', trackir_lines(end) == TR_DEFAULT, trackir_lines(end))

print('[5] 旧版状态文件把改写值记成原值(baked)：恢复时也能纠正')
root = fresh_root()
p = setup(root, leftover)
os.environ['PW_TRACKIR_LOOK'] = 'on'
baked = {'token': DI_TOKEN, 'orig': {str(p): DI_TOKEN},
         'profile': {str(p): dict(TR_OVERRIDE)}}
(server.DATA_DIR / 'ets2_autoswitch.json').write_text(json.dumps(baked, ensure_ascii=False), encoding='utf-8')
sw = server.Ets2AutoSwitch(DI_TOKEN, 1)
sw.ensure()
mid = p.read_bytes()
sw.restore()
end = p.read_bytes()
check('退出后 TrackIR 还原为默认', trackir_lines(end) == TR_DEFAULT, trackir_lines(end))
shutil.rmtree(root, ignore_errors=True)

print('[6] auto 模式：检测到头部追踪软件时自动不占用 TrackIR')
mid, end = run_case(orig_text, 'auto', auto_headtrack=True)
check('软件运行时 TrackIR 保持默认', trackir_lines(mid) == TR_DEFAULT, trackir_lines(mid))
check('退出后逐字节还原', end == orig_text)
mid, end = run_case(orig_text, 'auto', auto_headtrack=False)
check('未检测到软件时仍借用 TrackIR', trackir_lines(mid) == TR_OVERRIDE, trackir_lines(mid))
check('退出后逐字节还原', end == orig_text)

print('[7] 真实进程检测函数可调用')
names = server._running_process_names()
check('_running_process_names 返回集合', isinstance(names, set) and len(names) > 0, len(names))
check('当前进程名在列表中', any(n.startswith('python') for n in names), names)

print('\nRESULT passed=%d failed=%d' % (passed, failed))
sys.exit(0 if failed == 0 else 1)