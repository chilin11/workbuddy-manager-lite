#!/usr/bin/env python3
"""WorkBuddy Manager Lite — macOS 顶部状态栏伴侣（只读观测 + 托管动作，不直接碰 refreshToken）。"""
from __future__ import annotations

import datetime
import ipaddress
import json
import os
import pathlib
import socket
import sqlite3
import subprocess
import sys
import threading
import time
import urllib.error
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
GATEWAY_LOG = ROOT / 'upstream' / 'data' / 'server.err.log'
PANEL_LOG = ROOT / 'data' / 'launchd.err.log'
INIT_PWD_FILE = ROOT / 'data' / 'initial-admin-password.txt'
LITE_VENV_PYTHON = ROOT / '.venv' / 'bin' / 'python'

MANAGER_LABEL = 'com.local.workbuddy.manager-lite'
PANEL_PORT = 7864
GATEWAY_BASE = 'http://127.0.0.1:7863'
PANEL_BASE = f'http://127.0.0.1:{PANEL_PORT}'
REFRESH_INTERVAL_SEC = 30
BJ_TZ = ZoneInfo('Asia/Shanghai')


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


def _today_bj_start_ts() -> int:
    now_bj = datetime.datetime.now(BJ_TZ)
    midnight = now_bj.replace(hour=0, minute=0, second=0, microsecond=0)
    return int(midnight.timestamp())


def _read_db_snapshot() -> tuple[dict[str, dict[str, Any]], dict[str, str], int]:
    """只读查询本地 SQLite：今日签到状态、账号备注与今日请求数。"""
    checkins: dict[str, dict[str, Any]] = {}
    notes: dict[str, str] = {}
    today_requests = 0
    if not MANAGER_DB.exists():
        return checkins, notes, today_requests
    try:
        con = sqlite3.connect(f'file:{MANAGER_DB}?mode=ro', uri=True, timeout=1.5)
        con.row_factory = sqlite3.Row
        try:
            ts_from = _today_bj_start_ts()
            rows = con.execute(
                "SELECT uid, ts, success, code, message FROM checkin_logs "
                "WHERE ts >= ? AND uid != '' ORDER BY ts ASC",
                (ts_from,),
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
    return checkins, notes, today_requests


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


def _fmt_credits(val: Any) -> str:
    if val is None:
        return ''
    try:
        num = float(val)
        if num <= 0:
            return ''
        return f' · {num:g}分'
    except Exception:
        return ''


class WorkBuddyLiteMenuBar(rumps.App):
    def __init__(self) -> None:
        super().__init__('WB …', quit_button=None)
        self._lock = threading.Lock()
        self._snapshot: dict[str, Any] = {}
        self._dirty = True
        self._checking_in = False
        self._restarting = False
        self._refreshing = False
        self._lan_ip = _detect_lan_ip()

        self._build_initial_menu()
        self._trigger_refresh()

    def _build_initial_menu(self) -> None:
        self.menu.clear()
        self.menu.add(rumps.MenuItem('正在读取网关状态…'))
        self.menu.add(None)
        self.menu.add(rumps.MenuItem('退出状态栏（后台网关保持运行）', callback=self._on_quit))

    @rumps.timer(1)
    def _ui_tick(self, _sender: Any) -> None:
        with self._lock:
            if not self._dirty:
                return
            snap = dict(self._snapshot)
            checking = self._checking_in
            restarting = self._restarting
            self._dirty = False
        self._render(snap, checking, restarting)

    @rumps.timer(REFRESH_INTERVAL_SEC)
    def _periodic_refresh(self, _sender: Any) -> None:
        self._trigger_refresh()

    def _trigger_refresh(self) -> None:
        with self._lock:
            if self._refreshing:
                return
            self._refreshing = True
        threading.Thread(target=self._refresh_worker, daemon=True).start()

    def _refresh_worker(self) -> None:
        try:
            lan_ip = _detect_lan_ip()
            panel_health = _http_json(f'{PANEL_BASE}/healthz', timeout=2.0)
            panel_ok = panel_health is not None
            upstream_ok = bool(panel_health.get('upstream_ok')) if panel_health else False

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
            checkins, notes, today_reqs = _read_db_snapshot()

            snap = {
                'lan_ip': lan_ip,
                'panel_ok': panel_ok,
                'upstream_ok': upstream_ok,
                'gw_status': gw_status,
                'gw_stats': gw_stats,
                'checkins': checkins,
                'notes': notes,
                'today_reqs': today_reqs,
                'updated_at': datetime.datetime.now().strftime('%H:%M:%S'),
            }
            with self._lock:
                self._lan_ip = lan_ip
                self._snapshot = snap
                self._dirty = True
        finally:
            with self._lock:
                self._refreshing = False

    def _render(self, snap: dict[str, Any], checking: bool, restarting: bool) -> None:
        panel_ok = bool(snap.get('panel_ok'))
        gw_status = snap.get('gw_status')
        gw_stats = snap.get('gw_stats')
        lan_ip = str(snap.get('lan_ip') or self._lan_ip or '127.0.0.1')
        checkins: dict[str, dict[str, Any]] = snap.get('checkins') or {}
        notes: dict[str, str] = snap.get('notes') or {}
        updated_at = str(snap.get('updated_at') or '—')

        healthy = int(gw_status.get('healthy', 0)) if isinstance(gw_status, dict) else 0
        total = int(gw_status.get('total', 0)) if isinstance(gw_status, dict) else 0
        cooling = int(gw_status.get('cooling', 0)) if isinstance(gw_status, dict) else 0
        disabled = int(gw_status.get('disabled', 0)) if isinstance(gw_status, dict) else 0
        accounts = gw_status.get('accounts') if isinstance(gw_status, dict) else []
        if not isinstance(accounts, list):
            accounts = []

        # 顶部状态栏精简标题
        if restarting:
            self.title = 'WB 重启中…'
        elif checking:
            self.title = 'WB 签到中…'
        elif not panel_ok or gw_status is None:
            self.title = 'WB 离线'
        elif total == 0:
            self.title = 'WB 0号'
        elif healthy == total:
            self.title = f'WB {healthy}/{total}'
        elif healthy > 0:
            self.title = f'WB {healthy}/{total}!'
        else:
            self.title = f'WB 0/{total}!'

        self.menu.clear()

        # 1. 状态总览
        if panel_ok and gw_status is not None:
            gw_reqs = 0
            if isinstance(gw_stats, dict) and isinstance(gw_stats.get('total'), dict):
                gw_reqs = int(gw_stats['total'].get('requests') or 0)
            today_reqs = max(int(snap.get('today_reqs') or 0), gw_reqs)
            self.menu.add(
                rumps.MenuItem(f'● 在线 · 健康 {healthy}/{total} · 冷却 {cooling} · 禁用 {disabled}')
            )
            self.menu.add(
                rumps.MenuItem(f'局域网: http://{lan_ip}:{PANEL_PORT}  (请求 {today_reqs})')
            )
        else:
            state_txt = '面板离线' if not panel_ok else '内部网关 wb2api 未就绪'
            self.menu.add(rumps.MenuItem(f'⚠️ {state_txt}（上次检测 {updated_at}）'))
            self.menu.add(rumps.MenuItem(f'局域网地址: http://{lan_ip}:{PANEL_PORT}'))

        self.menu.add(rumps.MenuItem(f'自动签到: 09:00 / 21:00 (更新 {updated_at})'))
        self.menu.add(None)

        # 2. 账号明细
        if accounts:
            sorted_accs = sorted(accounts, key=lambda x: str(x.get('nickname') or x.get('uid') or ''))
            for acc in sorted_accs:
                uid = str(acc.get('uid') or '')
                label = notes.get(uid) or str(acc.get('nickname') or uid[:8] or '未命名')
                is_dis = bool(acc.get('disabled') or acc.get('manual_disabled'))
                is_cool = bool(acc.get('cooling'))
                in_flight = int(acc.get('in_flight') or 0)
                chk = checkins.get(uid)

                if is_dis:
                    icon, state_str = '🚫', '已禁用'
                elif is_cool:
                    icon, state_str = '⏳', '冷却中'
                elif chk and chk.get('success'):
                    icon, state_str = '✅', '正常 · 今日已签'
                elif chk and not chk.get('success'):
                    icon, state_str = '⚠️', '正常 · 签到异常'
                else:
                    icon, state_str = '●', '正常'

                flight_str = f' · 在途 {in_flight}' if in_flight > 0 else ''
                cred_str = _fmt_credits(acc.get('credits'))
                item = rumps.MenuItem(
                    f'{icon} {label} · {state_str}{cred_str}{flight_str}',
                    callback=self._on_open_accounts,
                )
                self.menu.add(item)
        else:
            self.menu.add(rumps.MenuItem('（暂无已加载账号）', callback=self._on_open_accounts))

        self.menu.add(None)

        # 3. 高频操作
        self.menu.add(rumps.MenuItem(f'🌐 打开管理面板 (127.0.0.1:{PANEL_PORT})', callback=self._on_open_panel))
        self.menu.add(
            rumps.MenuItem(f'📋 复制局域网 OpenAI 地址 (/v1)', callback=self._on_copy_openai_url)
        )
        self.menu.add(
            rumps.MenuItem('📋 复制局域网 Anthropic 地址', callback=self._on_copy_anthropic_url)
        )

        checkin_title = '⏳ 正在执行批量签到…' if checking else '✅ 立即全部签到'
        self.menu.add(rumps.MenuItem(checkin_title, callback=None if checking else self._on_checkin_all))
        self.menu.add(rumps.MenuItem('🔄 立即刷新状态', callback=self._on_refresh_now))

        self.menu.add(None)

        # 4. 服务与日志子菜单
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
            _notify('WorkBuddy Lite', '已复制局域网 OpenAI 反代地址', url)

    def _on_copy_anthropic_url(self, _sender: Any) -> None:
        url = f'http://{self._lan_ip}:{PANEL_PORT}'
        if _copy_clipboard(url):
            _notify('WorkBuddy Lite', '已复制局域网 Anthropic 反代地址', url)

    def _on_refresh_now(self, _sender: Any) -> None:
        self._trigger_refresh()

    def _on_checkin_all(self, _sender: Any) -> None:
        with self._lock:
            if self._checking_in:
                return
            self._checking_in = True
            self._dirty = True
        threading.Thread(target=self._checkin_worker, daemon=True).start()

    def _checkin_worker(self) -> None:
        try:
            code = (
                'import asyncio, json; '
                'from server.routers import accounts; '
                "res = asyncio.run(accounts.checkin_all(upstream_id=None, user={'username': 'menubar', 'role': 'admin'})); "
                "print(json.dumps({'ok': res.get('ok'), 'succeeded': res.get('succeeded', 0), "
                "'already': res.get('already', 0), 'failed': res.get('failed', 0), "
                "'skipped': res.get('skipped', 0), 'total': res.get('total', 0)}, ensure_ascii=False))"
            )
            r = subprocess.run(
                [str(LITE_VENV_PYTHON), '-c', code],
                cwd=str(ROOT),
                env=_load_env_dict(),
                capture_output=True,
                text=True,
                timeout=300,
            )
            if r.returncode == 0 and r.stdout.strip():
                last_line = r.stdout.strip().splitlines()[-1]
                summary = json.loads(last_line)
                msg = (
                    f"成功 {summary.get('succeeded', 0)} · "
                    f"已签 {summary.get('already', 0)} · "
                    f"失败 {summary.get('failed', 0)} · "
                    f"跳过 {summary.get('skipped', 0)}"
                )
                _notify('WorkBuddy Lite', '批量签到完成', msg)
            else:
                err_tail = (r.stderr or r.stdout or '未知错误').strip().splitlines()[-1][:120]
                _notify('WorkBuddy Lite', '批量签到失败', err_tail)
        except Exception as exc:
            _notify('WorkBuddy Lite', '批量签到异常', str(exc)[:120])
        finally:
            with self._lock:
                self._checking_in = False
                self._dirty = True
            self._trigger_refresh()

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
            self._trigger_refresh()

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
