#!/usr/bin/env python3
"""WorkBuddy Manager Lite — macOS 顶部状态栏伴侣（直观展示邮箱、余额、今日签到与增量 + 局域网反代状态）。"""
from __future__ import annotations

import datetime
import ipaddress
import json
import os
import pathlib
import socket
import sqlite3
import subprocess
import threading
import time
import urllib.request
import webbrowser
from typing import Any
from zoneinfo import ZoneInfo

import rumps
from AppKit import NSApplication, NSApplicationActivationPolicyAccessory

ROOT = pathlib.Path(__file__).resolve().parent.parent
ENV_FILE = ROOT / '.env.lite'
UPSTREAM_CONFIG = ROOT / 'upstream' / 'config.json'
MANAGER_DB = ROOT / 'data' / 'manager.db'
MENUBAR_STATE = ROOT / 'data' / 'menubar_state.json'
GATEWAY_LOG = ROOT / 'upstream' / 'data' / 'server.err.log'
PANEL_LOG = ROOT / 'data' / 'launchd.err.log'
INIT_PWD_FILE = ROOT / 'data' / 'initial-admin-password.txt'
LITE_VENV_PYTHON = ROOT / '.venv' / 'bin' / 'python'

MANAGER_LABEL = 'com.local.workbuddy.manager-lite'
PANEL_PORT = 7864
GATEWAY_BASE = 'http://127.0.0.1:7863'
PANEL_BASE = f'http://127.0.0.1:{PANEL_PORT}'
STATUS_REFRESH_SEC = 30
BALANCE_REFRESH_SEC = 900  # 每 15 分钟自动静默刷新一次实时积分
LOCAL_TZ = ZoneInfo('America/Los_Angeles')
BJ_TZ = ZoneInfo('Asia/Shanghai')


def _local_now() -> datetime.datetime:
    return datetime.datetime.now(LOCAL_TZ)


def _today_str() -> str:
    return _local_now().date().isoformat()


def _now_label() -> str:
    return f'{_local_now():%m-%d %H:%M %Z}'


def _fmt_num(val: Any) -> str:
    if val is None:
        return '—'
    try:
        return f'{float(val):g}'
    except Exception:
        return '—'


def _notify(title: str, subtitle: str, message: str) -> None:
    script = (
        'on run argv\n'
        'display notification (item 3 of argv) with title (item 1 of argv) subtitle (item 2 of argv)\n'
        'end run'
    )
    try:
        subprocess.Popen(
            ['osascript', '-e', script, title, subtitle, message],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except OSError:
        pass


def _copy_clipboard(text: str) -> bool:
    try:
        subprocess.run(['pbcopy'], input=text.encode('utf-8'), check=True, timeout=3)
        return True
    except Exception:
        return False


def _detect_lan_ip() -> str:
    for iface in ('en0', 'en1', 'en2'):
        try:
            r = subprocess.run(['ipconfig', 'getifaddr', iface], capture_output=True, text=True, timeout=2)
            ip = r.stdout.strip()
            if r.returncode == 0 and ip:
                addr = ipaddress.ip_address(ip)
                if addr.version == 4 and addr.is_private and not addr.is_loopback:
                    return ip
        except Exception:
            continue
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            s.connect(('10.255.255.255', 1))
            ip = s.getsockname()[0]
            addr = ipaddress.ip_address(ip)
            if addr.version == 4 and addr.is_private and not addr.is_loopback:
                return ip
        finally:
            s.close()
    except Exception:
        pass
    return '127.0.0.1'


def _read_gateway_key() -> str:
    try:
        cfg = json.loads(UPSTREAM_CONFIG.read_text(encoding='utf-8'))
        return str(cfg.get('api_key') or '').strip()
    except Exception:
        return ''


def _http_json(url: str, headers: dict[str, str] | None = None, timeout: float = 2.5) -> dict[str, Any] | None:
    req = urllib.request.Request(url, headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            if resp.status == 200:
                data = json.loads(resp.read().decode('utf-8'))
                if isinstance(data, dict):
                    return data
    except Exception:
        return None
    return None


def _load_env_dict() -> dict[str, str]:
    env = os.environ.copy()
    env.setdefault('WB_LITE_MODE', 'true')
    env.setdefault('WB2API_MODE', 'native')
    if ENV_FILE.exists():
        for raw in ENV_FILE.read_text(encoding='utf-8').splitlines():
            line = raw.strip()
            if not line or line.startswith('#') or '=' not in line:
                continue
            k, v = line.split('=', 1)
            k = k.strip()
            v = v.strip().strip('"').strip("'")
            if k:
                env[k] = v
    return env


def _load_menubar_state() -> dict[str, Any]:
    try:
        data = json.loads(MENUBAR_STATE.read_text(encoding='utf-8'))
        if isinstance(data, dict) and isinstance(data.get('accounts'), dict):
            return data
    except Exception:
        pass
    return {'accounts': {}}


def _save_menubar_state(state: dict[str, Any]) -> None:
    try:
        MENUBAR_STATE.parent.mkdir(parents=True, exist_ok=True)
        tmp = MENUBAR_STATE.with_suffix('.json.tmp')
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, 'w', encoding='utf-8') as fh:
            json.dump(state, fh, ensure_ascii=False, indent=2)
        os.replace(tmp, MENUBAR_STATE)
    except Exception:
        pass


def _read_db_snapshot() -> tuple[dict[str, dict[str, Any]], dict[str, str], dict[str, float], int]:
    """只读读取本地 SQLite：今日签到记录、账号自定义备注、积分快照与今日请求数。"""
    checkins: dict[str, dict[str, Any]] = {}
    notes: dict[str, str] = {}
    snap_credits: dict[str, float] = {}
    today_requests = 0
    if not MANAGER_DB.exists():
        return checkins, notes, snap_credits, today_requests
    try:
        con = sqlite3.connect(f'file:{MANAGER_DB}?mode=ro', uri=True, timeout=1.5)
        con.row_factory = sqlite3.Row
        try:
            today_local_start = int(
                _local_now().replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
            )
            rows = con.execute(
                "SELECT uid, ts, success, code, message FROM checkin_logs "
                "WHERE ts >= ? AND uid != '' ORDER BY ts ASC",
                (today_local_start,),
            ).fetchall()
            for r in rows:
                checkins[str(r['uid'])] = {
                    'ts': int(r['ts'] or 0),
                    'success': bool(r['success']),
                    'code': r['code'],
                    'message': str(r['message'] or ''),
                }
            try:
                for r in con.execute("SELECT uid, note FROM account_notes WHERE note != ''").fetchall():
                    notes[str(r['uid'])] = str(r['note']).strip()
            except sqlite3.Error:
                pass
            try:
                row = con.execute(
                    "SELECT value FROM settings WHERE key = 'credits_snapshot'"
                ).fetchone()
                if row and row['value']:
                    parsed = json.loads(row['value'])
                    if isinstance(parsed, dict):
                        for uid, v in parsed.items():
                            if isinstance(v, dict) and v.get('credits') is not None:
                                snap_credits[str(uid)] = float(v['credits'])
                            elif isinstance(v, (int, float)):
                                snap_credits[str(uid)] = float(v)
            except Exception:
                pass
            try:
                day_key = datetime.datetime.now(BJ_TZ).strftime('%Y-%m-%d')
                row = con.execute(
                    'SELECT COALESCE(SUM(requests), 0) AS total FROM usage_daily WHERE day = ?',
                    (day_key,),
                ).fetchone()
                if row and row['total'] is not None:
                    today_requests = int(row['total'])
            except sqlite3.Error:
                pass
        finally:
            con.close()
    except Exception:
        pass
    return checkins, notes, snap_credits, today_requests


_BALANCE_HELPER_CODE = r'''
import asyncio, json
from server.services import credits, tencent, wb2api

async def run():
    accs = wb2api.list_auth_accounts()
    out = []
    for acc in accs:
        uid = str(acc.get('uid') or '')
        fname = acc.get('file') or ''
        nick = str(acc.get('nickname') or '')
        try:
            raw = wb2api.read_account_file(fname)
            auth = raw.get('auth') or {}
            account = raw.get('account') or {}
            payload = {
                'access_token': auth.get('accessToken', ''),
                'refresh_token': auth.get('refreshToken', ''),
                'expires_at': auth.get('expiresAt', 0),
                'domain': auth.get('domain', 'https://www.workbuddy.ai'),
                'realm': auth.get('realm', 'global'),
                'uid': account.get('uid', uid),
                'enterprise_id': account.get('enterpriseId', ''),
                'filename': fname,
            }
            ok, val, msg, _, _, _ = await credits.get_credits(payload, force=True, nickname=nick, record=True)
            if not ok and ('401' in str(msg) or '过期' in str(msg) or 'expired' in str(msg).lower()):
                ref_ok, _, fields = await tencent.safe_refresh_token(fname, None, payload)
                if ref_ok and fields.get('accessToken'):
                    payload['access_token'] = fields['accessToken']
                    ok, val, msg, _, _, _ = await credits.get_credits(payload, force=True, nickname=nick, record=True)
            out.append({'uid': uid, 'nickname': nick, 'ok': bool(ok), 'balance': val, 'error': '' if ok else str(msg)})
        except Exception as exc:
            out.append({'uid': uid, 'nickname': nick, 'ok': False, 'balance': None, 'error': type(exc).__name__})
    print('WB_CREDITS_JSON ' + json.dumps(out, ensure_ascii=False))

asyncio.run(run())
'''


class WorkBuddyLiteMenuBar(rumps.App):
    def __init__(self) -> None:
        super().__init__('WB …', quit_button=None)
        self._lock = threading.Lock()
        self._state: dict[str, Any] = _load_menubar_state()
        self._snapshot: dict[str, Any] = {}
        self._dirty = True
        self._checking_in = False
        self._refreshing_balance = False
        self._restarting = False
        self._refreshing_status = False
        self._lan_ip = _detect_lan_ip()

        self.menu.add(rumps.MenuItem('正在读取状态…'))
        self.menu.add(None)
        self.menu.add(rumps.MenuItem('退出状态栏（后台网关保持运行）', callback=self._on_quit))

        self._trigger_status_refresh()
        self._trigger_balance_refresh()

    @rumps.timer(1)
    def _ui_tick(self, _sender: Any) -> None:
        with self._lock:
            if not self._dirty:
                return
            snap = dict(self._snapshot)
            state = json.loads(json.dumps(self._state))
            checking = self._checking_in
            ref_bal = self._refreshing_balance
            restarting = self._restarting
            self._dirty = False
        self._render(snap, state, checking, ref_bal, restarting)

    @rumps.timer(STATUS_REFRESH_SEC)
    def _periodic_status(self, _sender: Any) -> None:
        self._trigger_status_refresh()

    @rumps.timer(BALANCE_REFRESH_SEC)
    def _periodic_balance(self, _sender: Any) -> None:
        self._trigger_balance_refresh()

    def _trigger_status_refresh(self) -> None:
        with self._lock:
            if self._refreshing_status:
                return
            self._refreshing_status = True
        threading.Thread(target=self._status_worker, daemon=True).start()

    def _status_worker(self) -> None:
        try:
            lan_ip = _detect_lan_ip()
            panel_health = _http_json(f'{PANEL_BASE}/healthz', timeout=2.0)
            panel_ok = panel_health is not None
            gw_key = _read_gateway_key()
            gw_status = (
                _http_json(f'{GATEWAY_BASE}/status', headers={'Authorization': f'Bearer {gw_key}'}, timeout=2.0)
                if gw_key
                else None
            )
            gw_stats = (
                _http_json(f'{GATEWAY_BASE}/v1/stats', headers={'Authorization': f'Bearer {gw_key}'}, timeout=2.0)
                if gw_key
                else None
            )
            checkins, notes, snap_credits, today_reqs = _read_db_snapshot()

            # 合并 manager.db 中的最新签到记录与余额快照
            today = _today_str()
            with self._lock:
                st_accs = self._state.setdefault('accounts', {})
                dirty_save = False
                for uid, chk in checkins.items():
                    rec = st_accs.setdefault(uid, {})
                    rec_ts = int(rec.get('checkin_ts') or 0)
                    if chk['ts'] > rec_ts:
                        rec['checkin_ts'] = chk['ts']
                        rec['checkin_day'] = today
                        rec['checkin_at'] = datetime.datetime.fromtimestamp(chk['ts'], LOCAL_TZ).strftime('%m-%d %H:%M %Z')
                        rec['level'] = 'ok' if chk['success'] else 'fail'
                        rec['result'] = chk['message'] or ('今日已签到' if chk['success'] else '签到失败')
                        dirty_save = True
                for uid, cred in snap_credits.items():
                    rec = st_accs.setdefault(uid, {})
                    if rec.get('balance') is None:
                        rec['balance'] = cred
                        dirty_save = True
                if dirty_save:
                    _save_menubar_state(self._state)

                self._lan_ip = lan_ip
                self._snapshot = {
                    'lan_ip': lan_ip,
                    'panel_ok': panel_ok,
                    'gw_status': gw_status,
                    'gw_stats': gw_stats,
                    'notes': notes,
                    'today_reqs': today_reqs,
                    'updated_at': _local_now().strftime('%H:%M:%S'),
                }
                self._dirty = True
        finally:
            with self._lock:
                self._refreshing_status = False

    def _trigger_balance_refresh(self) -> None:
        with self._lock:
            if self._refreshing_balance or self._checking_in:
                return
            self._refreshing_balance = True
            self._dirty = True
        threading.Thread(target=self._balance_worker, daemon=True).start()

    def _query_live_balances(self) -> list[dict[str, Any]] | None:
        r = subprocess.run(
            [str(LITE_VENV_PYTHON), '-c', _BALANCE_HELPER_CODE],
            cwd=str(ROOT),
            env=_load_env_dict(),
            capture_output=True,
            text=True,
            timeout=120,
        )
        marker = next(
            (line for line in reversed((r.stdout or '').splitlines()) if line.startswith('WB_CREDITS_JSON ')),
            None,
        )
        if not marker:
            return None
        return json.loads(marker.split(' ', 1)[1])

    def _balance_worker(self) -> None:
        try:
            rows = self._query_live_balances()
            if rows is None:
                return
            now_text = _now_label()
            today = _today_str()
            with self._lock:
                st_accs = self._state.setdefault('accounts', {})
                for item in rows:
                    uid = str(item.get('uid') or '')
                    if not uid:
                        continue
                    rec = st_accs.setdefault(uid, {})
                    if item.get('nickname'):
                        rec['note'] = str(item['nickname'])
                    rec['balance_error'] = str(item.get('error') or '')
                    if item.get('ok') and item.get('balance') is not None:
                        new_bal = float(item['balance'])
                        old_bal = rec.get('balance')
                        # 若 wb2api 后台自动签到带来了 +25 增量且今天尚未标记已签，顺带识别出来
                        if (
                            old_bal is not None
                            and new_bal > float(old_bal)
                            and rec.get('checkin_day') != today
                        ):
                            gain = round(new_bal - float(old_bal), 2)
                            rec['checkin_day'] = today
                            rec['checkin_at'] = now_text
                            rec['delta'] = gain
                            rec['level'] = 'ok'
                            rec['result'] = f'自动签到/积分增加 +{_fmt_num(gain)}'
                        rec['balance'] = new_bal
                        rec['balance_at'] = now_text
                _save_menubar_state(self._state)
        except Exception:
            pass
        finally:
            with self._lock:
                self._refreshing_balance = False
                self._dirty = True
            self._trigger_status_refresh()

    def _render(
        self,
        snap: dict[str, Any],
        state: dict[str, Any],
        checking: bool,
        ref_bal: bool,
        restarting: bool,
    ) -> None:
        panel_ok = bool(snap.get('panel_ok'))
        gw_status = snap.get('gw_status')
        gw_stats = snap.get('gw_stats')
        lan_ip = str(snap.get('lan_ip') or self._lan_ip or '127.0.0.1')
        notes: dict[str, str] = snap.get('notes') or {}
        st_accs: dict[str, dict[str, Any]] = state.get('accounts') or {}
        today = _today_str()

        healthy = int(gw_status.get('healthy', 0)) if isinstance(gw_status, dict) else 0
        total = int(gw_status.get('total', 0)) if isinstance(gw_status, dict) else 0
        cooling = int(gw_status.get('cooling', 0)) if isinstance(gw_status, dict) else 0
        disabled = int(gw_status.get('disabled', 0)) if isinstance(gw_status, dict) else 0
        accounts = gw_status.get('accounts') if isinstance(gw_status, dict) else []
        if not isinstance(accounts, list):
            accounts = []

        # 统计今日签到进度
        checked_ok = 0
        for acc in accounts:
            uid = str(acc.get('uid') or '')
            rec = st_accs.get(uid) or {}
            if rec.get('checkin_day') == today and rec.get('level') == 'ok':
                checked_ok += 1

        # 顶部状态栏精简直观标题
        if restarting:
            self.title = 'WB 🔁'
        elif checking:
            self.title = 'WB ⏳'
        elif not panel_ok or gw_status is None:
            self.title = 'WB ❌'
        elif total == 0:
            self.title = 'WB 0号'
        elif healthy == total and checked_ok == total:
            self.title = f'WB ✅ {healthy}/{total}'
        elif healthy == total:
            self.title = f'WB {healthy}/{total}'
        else:
            self.title = f'WB ⚠️ {healthy}/{total}'

        self.menu.clear()

        # 1. 顶部概览
        if panel_ok and gw_status is not None:
            gw_reqs = 0
            if isinstance(gw_stats, dict) and isinstance(gw_stats.get('total'), dict):
                gw_reqs = int(gw_stats['total'].get('requests') or 0)
            today_reqs = max(int(snap.get('today_reqs') or 0), gw_reqs)
            self.menu.add(
                rumps.MenuItem(f'● 网关在线 {healthy}/{total}（冷却 {cooling} · 禁用 {disabled}）')
            )
            self.menu.add(
                rumps.MenuItem(f'局域网: http://{lan_ip}:{PANEL_PORT}  ｜ 请求 {today_reqs}')
            )
        else:
            state_txt = '面板离线' if not panel_ok else '内部网关 wb2api 未就绪'
            self.menu.add(rumps.MenuItem(f'❌ {state_txt}'))
            self.menu.add(rumps.MenuItem(f'局域网: http://{lan_ip}:{PANEL_PORT}'))

        self.menu.add(rumps.MenuItem(f'每日自动签到: 09:00 / 21:00  ｜ 今日已签 {checked_ok}/{total}'))
        self.menu.add(None)

        # 2. 账号明细（完全对齐旧版「序号. 邮箱 ｜ 余额 N ｜ 今日✅ +25」风格 + 二级详情）
        if accounts:
            def _sort_key(a: dict[str, Any]) -> tuple[int, str]:
                uid = str(a.get('uid') or '')
                rec = st_accs.get(uid) or {}
                return (int(rec.get('order') or 999), str(a.get('nickname') or uid))

            for idx, acc in enumerate(sorted(accounts, key=_sort_key), 1):
                uid = str(acc.get('uid') or '')
                rec = st_accs.get(uid) or {}
                label = notes.get(uid) or str(acc.get('nickname') or rec.get('note') or uid[:8])

                bal = rec.get('balance')
                if bal is None and acc.get('credits'):
                    bal = acc.get('credits')
                bal_text = f'余额 {_fmt_num(bal)}'

                if rec.get('checkin_day') == today:
                    mark = {'ok': '✅', 'warn': '⚠️', 'fail': '❌'}.get(rec.get('level'), '')
                    delta = rec.get('delta')
                    gained = f' +{_fmt_num(delta)}' if delta and float(delta) > 0 else ''
                    today_text = f'今日{mark}{gained}'
                else:
                    today_text = '今日未签'

                is_dis = bool(acc.get('disabled') or acc.get('manual_disabled'))
                is_cool = bool(acc.get('cooling'))
                in_flight = int(acc.get('in_flight') or 0)
                extra = ''
                if is_dis:
                    extra = ' ｜ 🚫禁用'
                elif is_cool:
                    extra = ' ｜ ⏳冷却'
                elif in_flight > 0:
                    extra = f' ｜ 在途{in_flight}'

                item = rumps.MenuItem(f'{idx}. {label}  ｜ {bal_text}  ｜ {today_text}{extra}')
                gw_st_txt = '已禁用' if is_dis else ('冷却中' if is_cool else f'正常（在途 {in_flight}）')
                item.add(rumps.MenuItem(f'网关状态: {gw_st_txt}'))
                item.add(
                    rumps.MenuItem(
                        f"今日结果: {rec.get('result') or '—' if rec.get('checkin_day') == today else '尚未签到'}"
                    )
                )
                item.add(rumps.MenuItem(f"上次签到: {rec.get('checkin_at') or '—'}"))
                item.add(rumps.MenuItem(f"余额更新: {rec.get('balance_at') or '—'}"))
                if rec.get('balance_error'):
                    item.add(rumps.MenuItem(f"余额查询失败: {rec['balance_error']}"))
                item.add(None)
                item.add(rumps.MenuItem('🌐 在面板中查看账号', callback=self._on_open_accounts))
                self.menu.add(item)
        else:
            self.menu.add(rumps.MenuItem('（暂无已加载账号）', callback=self._on_open_accounts))

        self.menu.add(None)

        # 3. 常用操作
        self.menu.add(
            rumps.MenuItem(
                '⏳ 正在刷新余额…' if ref_bal else '🔄 刷新余额',
                callback=None if ref_bal else self._on_refresh_balance,
            )
        )
        self.menu.add(
            rumps.MenuItem(
                '⏳ 正在签到…' if checking else '✅ 立即签到',
                callback=None if checking else self._on_checkin_all,
            )
        )
        self.menu.add(rumps.MenuItem(f'🌐 打开管理面板 (127.0.0.1:{PANEL_PORT})', callback=self._on_open_panel))

        lan_menu = rumps.MenuItem('📋 复制局域网接入地址')
        lan_menu.add(rumps.MenuItem(f'OpenAI / DSH: http://{lan_ip}:{PANEL_PORT}/v1', callback=self._on_copy_openai_url))
        lan_menu.add(rumps.MenuItem(f'Anthropic: http://{lan_ip}:{PANEL_PORT}', callback=self._on_copy_anthropic_url))
        lan_menu.add(rumps.MenuItem(f'管理面板: http://{lan_ip}:{PANEL_PORT}', callback=self._on_copy_panel_url))
        self.menu.add(lan_menu)

        self.menu.add(None)

        # 4. 服务与日志
        svc_menu = rumps.MenuItem('⚙️ 服务与日志')
        svc_menu.add(
            rumps.MenuItem(
                '⏳ 正在重启服务…' if restarting else '🔁 重启网关与面板',
                callback=None if restarting else self._on_restart_service,
            )
        )
        svc_menu.add(rumps.MenuItem('📄 查看网关日志 (wb2api)', callback=self._on_open_gw_log))
        svc_menu.add(rumps.MenuItem('📄 查看面板日志 (manager)', callback=self._on_open_panel_log))
        if INIT_PWD_FILE.exists():
            svc_menu.add(rumps.MenuItem('🔑 在 Finder 显示初始密码文件', callback=self._on_reveal_init_pwd))
        self.menu.add(svc_menu)

        self.menu.add(None)
        self.menu.add(rumps.MenuItem('退出状态栏（后台网关保持运行）', callback=self._on_quit))

    def _on_open_panel(self, _sender: Any) -> None:
        webbrowser.open(PANEL_BASE)

    def _on_open_accounts(self, _sender: Any) -> None:
        webbrowser.open(f'{PANEL_BASE}/accounts')

    def _on_copy_openai_url(self, _sender: Any) -> None:
        url = f'http://{self._lan_ip}:{PANEL_PORT}/v1'
        if _copy_clipboard(url):
            _notify('WorkBuddy Lite', '已复制局域网 OpenAI/DSH 地址', url)

    def _on_copy_anthropic_url(self, _sender: Any) -> None:
        url = f'http://{self._lan_ip}:{PANEL_PORT}'
        if _copy_clipboard(url):
            _notify('WorkBuddy Lite', '已复制局域网 Anthropic 地址', url)

    def _on_copy_panel_url(self, _sender: Any) -> None:
        url = f'http://{self._lan_ip}:{PANEL_PORT}'
        if _copy_clipboard(url):
            _notify('WorkBuddy Lite', '已复制局域网面板地址', url)

    def _on_refresh_balance(self, _sender: Any) -> None:
        self._trigger_balance_refresh()

    def _on_checkin_all(self, _sender: Any) -> None:
        with self._lock:
            if self._checking_in:
                return
            self._checking_in = True
            self._dirty = True
        threading.Thread(target=self._checkin_worker, daemon=True).start()

    def _checkin_worker(self) -> None:
        try:
            # 1) 签到前先记录各账号余额基线
            before_rows = self._query_live_balances() or []
            before_map = {
                str(r['uid']): float(r['balance'])
                for r in before_rows
                if r.get('ok') and r.get('balance') is not None
            }

            # 2) 调用新版串行批量签到（跨进程锁 + 5~15s 错峰）
            code = (
                'import asyncio, json; '
                'from server.routers import accounts; '
                "res = asyncio.run(accounts.checkin_all(upstream_id=None, user={'username': 'menubar', 'role': 'admin'})); "
                "print('WB_CHECKIN_JSON ' + json.dumps(res, ensure_ascii=False))"
            )
            r = subprocess.run(
                [str(LITE_VENV_PYTHON), '-c', code],
                cwd=str(ROOT),
                env=_load_env_dict(),
                capture_output=True,
                text=True,
                timeout=300,
            )
            marker = next(
                (line for line in reversed((r.stdout or '').splitlines()) if line.startswith('WB_CHECKIN_JSON ')),
                None,
            )
            if r.returncode != 0 or not marker:
                err_tail = (r.stderr or r.stdout or '未知错误').strip().splitlines()[-1][:120]
                _notify('WorkBuddy Lite', '批量签到失败', err_tail)
                return

            res = json.loads(marker.split(' ', 1)[1])

            # 3) 签到后复查实时余额计算精确增量（+25 等）
            after_rows = self._query_live_balances() or []
            after_map = {str(x['uid']): x for x in after_rows if x.get('uid')}
            now_text = _now_label()
            today = _today_str()
            now_ts = int(time.time())

            with self._lock:
                st_accs = self._state.setdefault('accounts', {})
                by_nick = {str(v.get('note') or ''): uid for uid, v in st_accs.items()}
                for item in res.get('results') or []:
                    nick = str(item.get('nickname') or '')
                    uid = str(item.get('uid') or by_nick.get(nick) or '')
                    if not uid:
                        continue
                    rec = st_accs.setdefault(uid, {})
                    if nick:
                        rec['note'] = nick
                    if item.get('skipped'):
                        continue
                    ok = bool(item.get('ok'))
                    already = bool(item.get('already'))
                    msg = str(item.get('message') or '')
                    rec['checkin_day'] = today
                    rec['checkin_at'] = now_text
                    rec['checkin_ts'] = now_ts
                    rec['level'] = 'ok' if ok else 'fail'
                    after_info = after_map.get(uid)
                    if after_info and after_info.get('ok') and after_info.get('balance') is not None:
                        after_bal = float(after_info['balance'])
                        before_bal = before_map.get(uid, rec.get('balance'))
                        rec['balance'] = after_bal
                        rec['balance_at'] = now_text
                        rec['balance_error'] = ''
                        if before_bal is not None and after_bal > float(before_bal):
                            gain = round(after_bal - float(before_bal), 2)
                            rec['delta'] = gain
                            rec['result'] = f'领取成功 +{_fmt_num(gain)}'
                        elif already:
                            rec['result'] = '今日已领取'
                        else:
                            rec['result'] = msg or ('签到成功' if ok else '签到失败')
                    else:
                        rec['result'] = '今日已领取' if already else (msg or ('签到成功' if ok else '签到失败'))
                _save_menubar_state(self._state)

            msg = (
                f"成功 {res.get('succeeded', 0)} · "
                f"已签 {res.get('already', 0)} · "
                f"失败 {res.get('failed', 0)} · "
                f"跳过 {res.get('skipped', 0)}"
            )
            _notify('WorkBuddy Lite', '批量签到完成', msg)
        except Exception as exc:
            _notify('WorkBuddy Lite', '批量签到异常', str(exc)[:120])
        finally:
            with self._lock:
                self._checking_in = False
                self._dirty = True
            self._trigger_status_refresh()

    def _on_restart_service(self, _sender: Any) -> None:
        with self._lock:
            if self._restarting:
                return
            self._restarting = True
            self._dirty = True
        threading.Thread(target=self._restart_worker, daemon=True).start()

    def _restart_worker(self) -> None:
        try:
            uid = os.getuid()
            r = subprocess.run(
                ['launchctl', 'kickstart', '-k', f'gui/{uid}/{MANAGER_LABEL}'],
                capture_output=True,
                text=True,
                timeout=15,
            )
            time.sleep(2.5)
            if r.returncode == 0:
                _notify('WorkBuddy Lite', '服务已重启', f'监听 http://{self._lan_ip}:{PANEL_PORT}')
            else:
                _notify('WorkBuddy Lite', '重启失败', (r.stderr or 'launchctl error').strip()[:120])
        except Exception as exc:
            _notify('WorkBuddy Lite', '重启异常', str(exc)[:120])
        finally:
            with self._lock:
                self._restarting = False
                self._dirty = True
            self._trigger_status_refresh()

    def _on_open_gw_log(self, _sender: Any) -> None:
        if GATEWAY_LOG.exists():
            subprocess.Popen(['open', '-a', 'Console', str(GATEWAY_LOG)])
        else:
            _notify('WorkBuddy Lite', '日志尚未生成', str(GATEWAY_LOG))

    def _on_open_panel_log(self, _sender: Any) -> None:
        if PANEL_LOG.exists():
            subprocess.Popen(['open', '-a', 'Console', str(PANEL_LOG)])
        else:
            _notify('WorkBuddy Lite', '日志尚未生成', str(PANEL_LOG))

    def _on_reveal_init_pwd(self, _sender: Any) -> None:
        if INIT_PWD_FILE.exists():
            subprocess.Popen(['open', '-R', str(INIT_PWD_FILE)])

    def _on_quit(self, _sender: Any) -> None:
        rumps.quit_application()


def main() -> None:
    app_ns = NSApplication.sharedApplication()
    app_ns.setActivationPolicy_(NSApplicationActivationPolicyAccessory)
    WorkBuddyLiteMenuBar().run()


if __name__ == '__main__':
    main()
