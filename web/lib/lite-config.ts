/**
 * Lite 模式（「国际版签到 + 反代」精简视图）的纯函数配置与路径判定。
 *
 * 保持零运行时依赖，便于 Node 直接 import 单测（与 section-nav.ts / settings-tabs.ts 一致）。
 */

export const LITE_PRIMARY_NAV = [
  '/dashboard',
  '/accounts',
  '/keys',
  '/logs',
] as const;

export const LITE_SETTINGS_TABS = [
  'upstream',
  'users',
  'about',
] as const;

export type LiteSettingsTab = (typeof LITE_SETTINGS_TABS)[number];

/** Lite 模式下允许访问的站内路径（不带 basePath）。 */
export const LITE_ALLOWED_PATHS = [
  '/dashboard',
  '/accounts',
  '/tasks',
  '/keys',
  '/logs',
  '/settings',
  '/settings/upstream',
  '/settings/users',
  '/settings/about',
] as const;

/** 解析环境变量形式的布尔开关（如 NEXT_PUBLIC_LITE_MODE=1 / true）。 */
export function parseLiteEnv(raw: string | undefined | null): boolean {
  if (!raw) return false;
  const v = raw.trim().toLowerCase();
  return v === '1' || v === 'true' || v === 'yes' || v === 'on';
}

/** 剥掉部署前缀与尾斜杠，返回以 `/` 开头的规范路径。 */
export function normalizeLitePath(
  pathname: string | null | undefined,
  basePath: string,
): string {
  const raw = (pathname || '').replace(/\/+$/, '');
  const prefix = (basePath || '').replace(/\/+$/, '');
  const stripped = prefix && raw.startsWith(prefix) ? raw.slice(prefix.length) : raw;
  return stripped || '/';
}

export function isLitePrimaryNav(href: string): boolean {
  return (LITE_PRIMARY_NAV as readonly string[]).includes(href);
}

export function isLiteSettingsTab(tab: string): tab is LiteSettingsTab {
  return (LITE_SETTINGS_TABS as readonly string[]).includes(tab);
}

export function isLiteAllowedPath(
  pathname: string | null | undefined,
  basePath: string,
): boolean {
  const path = normalizeLitePath(pathname, basePath);
  if (path === '/') return true;
  return (LITE_ALLOWED_PATHS as readonly string[]).includes(path);
}

/** 后端 `GET /api/lite/network` 返回的局域网监听与接入信息。 */
export interface LiteNetworkInfo {
  listen_host: string;
  port: number;
  lan_enabled: boolean;
  lan_urls: string[];
}

export type ProxyAddressMode = 'local' | 'lan';

export interface ProxyAddressPlan {
  /** 当前浏览器访问的规范化基址（含 basePath，无尾斜杠）。 */
  currentBaseUrl: string;
  /** 当前是否通过本机回环地址访问（127.0.0.1 / localhost / ::1）。 */
  isLocalOrigin: boolean;
  /** 服务端开启局域网监听时检测到的有效局域网基址列表（已去重并拼上 basePath）。 */
  lanBaseUrls: string[];
  /** 是否应展示「本机 / 局域网」切换（仅当从本机访问且存在可用局域网地址时）。 */
  canSwitchLocalLan: boolean;
  /** 当用户已通过局域网 IP 访问时，服务端可能存在的其它网卡局域网地址（不含当前地址）。 */
  otherLanBaseUrls: string[];
}

/** 拼接 origin 与部署前缀（去尾斜杠，保持根路径与子路径一致）。 */
export function joinBasePath(origin: string | null | undefined, basePath: string): string {
  const cleanOrigin = (origin || '').trim().replace(/\/+$/, '');
  if (!cleanOrigin) return '';
  const rawPrefix = (basePath || '').trim().replace(/\/+$/, '');
  const cleanPrefix = rawPrefix && !rawPrefix.startsWith('/') ? `/${rawPrefix}` : rawPrefix;
  return `${cleanOrigin}${cleanPrefix}`;
}

/** 判断给定 origin 是否为本机回环地址（127.x / localhost / ::1 / 0.0.0.0）。 */
export function isLoopbackOrigin(origin: string | null | undefined): boolean {
  const raw = (origin || '').trim();
  if (!raw) return true;
  try {
    const host = new URL(raw).hostname.toLowerCase().replace(/^\[|\]$/g, '');
    return (
      host === 'localhost' ||
      host === '::1' ||
      host === '0.0.0.0' ||
      host === '127.0.0.1' ||
      host.startsWith('127.')
    );
  } catch {
    return false;
  }
}

/** 提取适合展示在多网卡切换按钮上的简短 host:port 标签。 */
export function formatOriginHost(url: string): string {
  try {
    return new URL(url).host || url;
  } catch {
    return url;
  }
}

/**
 * 结合当前页面 origin、部署 basePath 与 `/api/lite/network` 响应，
 * 计算反代接入卡片的本机/局域网展示策略。
 */
export function resolveProxyAddressPlan(
  currentOrigin: string | null | undefined,
  basePath: string,
  network: LiteNetworkInfo | null | undefined,
): ProxyAddressPlan {
  const effectiveOrigin = (currentOrigin || '').trim() || 'http://127.0.0.1:7864';
  const currentBaseUrl = joinBasePath(effectiveOrigin, basePath);
  const isLocalOrigin = isLoopbackOrigin(effectiveOrigin);

  const lanBaseUrls: string[] = [];
  if (network?.lan_enabled && Array.isArray(network.lan_urls)) {
    const seen = new Set<string>();
    for (const raw of network.lan_urls) {
      if (typeof raw !== 'string') continue;
      const joined = joinBasePath(raw, basePath);
      if (!joined || isLoopbackOrigin(joined) || seen.has(joined)) continue;
      seen.add(joined);
      lanBaseUrls.push(joined);
    }
  }

  const canSwitchLocalLan = isLocalOrigin && lanBaseUrls.length > 0;
  const otherLanBaseUrls = !isLocalOrigin
    ? lanBaseUrls.filter((u) => u !== currentBaseUrl)
    : [];

  return {
    currentBaseUrl,
    isLocalOrigin,
    lanBaseUrls,
    canSwitchLocalLan,
    otherLanBaseUrls,
  };
}

/** 根据当前地址计划与用户选择，返回最终生效的反代 Base URL（含 basePath）。 */
export function selectProxyBaseUrl(
  plan: ProxyAddressPlan,
  mode: ProxyAddressMode,
  selectedLanUrl?: string | null,
): string {
  if (plan.canSwitchLocalLan) {
    if (mode === 'lan') {
      if (selectedLanUrl && plan.lanBaseUrls.includes(selectedLanUrl)) {
        return selectedLanUrl;
      }
      return plan.lanBaseUrls[0];
    }
    return plan.currentBaseUrl;
  }

  if (!plan.isLocalOrigin && selectedLanUrl) {
    if (selectedLanUrl === plan.currentBaseUrl || plan.otherLanBaseUrls.includes(selectedLanUrl)) {
      return selectedLanUrl;
    }
  }

  return plan.currentBaseUrl;
}
