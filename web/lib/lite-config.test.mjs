import assert from 'node:assert/strict';
import {
  LITE_PRIMARY_NAV,
  LITE_SETTINGS_TABS,
  formatOriginHost,
  isLiteAllowedPath,
  isLitePrimaryNav,
  isLiteSettingsTab,
  isLoopbackOrigin,
  joinBasePath,
  normalizeLitePath,
  parseLiteEnv,
  resolveProxyAddressPlan,
  selectProxyBaseUrl,
} from './lite-config.ts';

// 1. parseLiteEnv
assert.equal(parseLiteEnv('1'), true);
assert.equal(parseLiteEnv('true'), true);
assert.equal(parseLiteEnv('TRUE'), true);
assert.equal(parseLiteEnv('yes'), true);
assert.equal(parseLiteEnv('on'), true);
assert.equal(parseLiteEnv('0'), false);
assert.equal(parseLiteEnv('false'), false);
assert.equal(parseLiteEnv(''), false);
assert.equal(parseLiteEnv(undefined), false);

// 2. primary nav
assert.deepEqual([...LITE_PRIMARY_NAV], ['/dashboard', '/accounts', '/keys', '/logs']);
assert.equal(isLitePrimaryNav('/dashboard'), true);
assert.equal(isLitePrimaryNav('/accounts'), true);
assert.equal(isLitePrimaryNav('/keys'), true);
assert.equal(isLitePrimaryNav('/logs'), true);
assert.equal(isLitePrimaryNav('/traces'), false);
assert.equal(isLitePrimaryNav('/stats'), false);
assert.equal(isLitePrimaryNav('/models'), false);
assert.equal(isLitePrimaryNav('/security'), false);

// 3. settings tabs
assert.deepEqual([...LITE_SETTINGS_TABS], ['upstream', 'users', 'about']);
assert.equal(isLiteSettingsTab('upstream'), true);
assert.equal(isLiteSettingsTab('users'), true);
assert.equal(isLiteSettingsTab('about'), true);
assert.equal(isLiteSettingsTab('watchdog'), false);
assert.equal(isLiteSettingsTab('backup'), false);
assert.equal(isLiteSettingsTab('proxy'), false);

// 4. allowed paths & basePath stripping
assert.equal(normalizeLitePath('/wb/accounts/', '/wb'), '/accounts');
assert.equal(normalizeLitePath('/accounts/', ''), '/accounts');
assert.equal(isLiteAllowedPath('/dashboard', ''), true);
assert.equal(isLiteAllowedPath('/accounts/', ''), true);
assert.equal(isLiteAllowedPath('/tasks', ''), true);
assert.equal(isLiteAllowedPath('/keys', ''), true);
assert.equal(isLiteAllowedPath('/logs', ''), true);
assert.equal(isLiteAllowedPath('/settings', ''), true);
assert.equal(isLiteAllowedPath('/settings/upstream', ''), true);
assert.equal(isLiteAllowedPath('/settings/users', ''), true);
assert.equal(isLiteAllowedPath('/settings/about', ''), true);
assert.equal(isLiteAllowedPath('/wb/settings/upstream/', '/wb'), true);

// hidden routes
for (const hidden of [
  '/traces',
  '/stats',
  '/security',
  '/models',
  '/red-packets',
  '/playground',
  '/settings/watchdog',
  '/settings/backup',
  '/settings/proxy',
  '/settings/models',
  '/settings/tokens',
  '/settings/system',
  '/settings/changelog',
]) {
  assert.equal(isLiteAllowedPath(hidden, ''), false, `${hidden} should be hidden in lite mode`);
  assert.equal(isLiteAllowedPath(`/wb${hidden}/`, '/wb'), false, `/wb${hidden}/ should be hidden in lite mode`);
}

// 5. LAN proxy address resolution
assert.equal(isLoopbackOrigin('http://127.0.0.1:7864'), true);
assert.equal(isLoopbackOrigin('http://localhost:7864'), true);
assert.equal(isLoopbackOrigin('http://[::1]:7864'), true);
assert.equal(isLoopbackOrigin('http://127.0.1.1:7864'), true);
assert.equal(isLoopbackOrigin('http://0.0.0.0:7864'), true);
assert.equal(isLoopbackOrigin('http://192.168.1.20:7864'), false);
assert.equal(isLoopbackOrigin('http://10.0.0.8:7864'), false);
assert.equal(isLoopbackOrigin('https://wb.example.com'), false);
assert.equal(isLoopbackOrigin(''), true);
assert.equal(isLoopbackOrigin('not-a-url'), false);

assert.equal(joinBasePath('http://192.168.1.20:7864/', ''), 'http://192.168.1.20:7864');
assert.equal(joinBasePath('http://192.168.1.20:7864/', '/wb/'), 'http://192.168.1.20:7864/wb');
assert.equal(joinBasePath('http://192.168.1.20:7864', 'wb'), 'http://192.168.1.20:7864/wb');
assert.equal(formatOriginHost('http://192.168.1.20:7864/wb'), '192.168.1.20:7864');

// Case A: Opened locally (127.0.0.1) + LAN enabled with single IP
{
  const plan = resolveProxyAddressPlan('http://127.0.0.1:7864', '', {
    listen_host: '0.0.0.0',
    port: 7864,
    lan_enabled: true,
    lan_urls: ['http://192.168.1.20:7864'],
  });
  assert.equal(plan.currentBaseUrl, 'http://127.0.0.1:7864');
  assert.equal(plan.isLocalOrigin, true);
  assert.equal(plan.canSwitchLocalLan, true);
  assert.deepEqual(plan.lanBaseUrls, ['http://192.168.1.20:7864']);
  assert.deepEqual(plan.otherLanBaseUrls, []);
  assert.equal(selectProxyBaseUrl(plan, 'local'), 'http://127.0.0.1:7864');
  assert.equal(selectProxyBaseUrl(plan, 'lan'), 'http://192.168.1.20:7864');
}

// Case B: Opened locally + multiple LAN IPs (dedupe, ignore loopback, apply basePath)
{
  const plan = resolveProxyAddressPlan('http://localhost:7864/', '/wb', {
    listen_host: '0.0.0.0',
    port: 7864,
    lan_enabled: true,
    lan_urls: [
      'http://127.0.0.1:7864',
      'http://10.0.0.8:7864/',
      'http://192.168.1.20:7864',
      'http://10.0.0.8:7864',
    ],
  });
  assert.equal(plan.canSwitchLocalLan, true);
  assert.deepEqual(plan.lanBaseUrls, [
    'http://10.0.0.8:7864/wb',
    'http://192.168.1.20:7864/wb',
  ]);
  assert.equal(selectProxyBaseUrl(plan, 'lan'), 'http://10.0.0.8:7864/wb');
  assert.equal(
    selectProxyBaseUrl(plan, 'lan', 'http://192.168.1.20:7864/wb'),
    'http://192.168.1.20:7864/wb',
  );
  // Stale selected URL falls back to first LAN URL
  assert.equal(
    selectProxyBaseUrl(plan, 'lan', 'http://172.16.0.9:7864/wb'),
    'http://10.0.0.8:7864/wb',
  );
}

// Case C: Opened directly via LAN IP + single matching LAN URL -> no redundant switcher
{
  const plan = resolveProxyAddressPlan('http://192.168.1.20:7864', '', {
    listen_host: '0.0.0.0',
    port: 7864,
    lan_enabled: true,
    lan_urls: ['http://192.168.1.20:7864'],
  });
  assert.equal(plan.isLocalOrigin, false);
  assert.equal(plan.canSwitchLocalLan, false);
  assert.deepEqual(plan.otherLanBaseUrls, []);
  assert.equal(selectProxyBaseUrl(plan, 'local'), 'http://192.168.1.20:7864');
  assert.equal(selectProxyBaseUrl(plan, 'lan'), 'http://192.168.1.20:7864');
}

// Case D: Opened via LAN IP + extra NIC IP -> defaults to current origin, allows selecting other NIC
{
  const plan = resolveProxyAddressPlan('http://192.168.1.20:7864', '', {
    listen_host: '0.0.0.0',
    port: 7864,
    lan_enabled: true,
    lan_urls: ['http://10.0.0.8:7864', 'http://192.168.1.20:7864'],
  });
  assert.equal(plan.isLocalOrigin, false);
  assert.equal(plan.canSwitchLocalLan, false);
  assert.deepEqual(plan.otherLanBaseUrls, ['http://10.0.0.8:7864']);
  assert.equal(selectProxyBaseUrl(plan, 'local'), 'http://192.168.1.20:7864');
  assert.equal(selectProxyBaseUrl(plan, 'local', 'http://10.0.0.8:7864'), 'http://10.0.0.8:7864');
}

// Case E: LAN disabled or null network -> local only
{
  const planDisabled = resolveProxyAddressPlan('http://127.0.0.1:7864', '', {
    listen_host: '127.0.0.1',
    port: 7864,
    lan_enabled: false,
    lan_urls: ['http://192.168.1.20:7864'],
  });
  assert.equal(planDisabled.canSwitchLocalLan, false);
  assert.deepEqual(planDisabled.lanBaseUrls, []);
  assert.equal(selectProxyBaseUrl(planDisabled, 'lan'), 'http://127.0.0.1:7864');

  const planNull = resolveProxyAddressPlan('http://127.0.0.1:7864', '', null);
  assert.equal(planNull.canSwitchLocalLan, false);
  assert.equal(selectProxyBaseUrl(planNull, 'local'), 'http://127.0.0.1:7864');
}

console.log('lite-config: all passed');
