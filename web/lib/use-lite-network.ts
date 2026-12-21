'use client';

import {useCallback, useEffect, useMemo, useState} from 'react';
import {liteApi} from '@/lib/api';
import {useAuth} from '@/lib/auth-context';
import {BASE_PATH} from '@/lib/base-path';
import {
  resolveProxyAddressPlan,
  selectProxyBaseUrl,
  type LiteNetworkInfo,
  type ProxyAddressMode,
  type ProxyAddressPlan,
} from '@/lib/lite-config';

let cachedNetwork: LiteNetworkInfo | null = null;
let inflightNetwork: Promise<LiteNetworkInfo | null> | null = null;

async function fetchLiteNetwork(force = false): Promise<LiteNetworkInfo | null> {
  if (!force && cachedNetwork !== null) return cachedNetwork;
  if (!force && inflightNetwork) return inflightNetwork;

  const task = liteApi
    .network()
    .then((data) => {
      cachedNetwork = data;
      return data;
    })
    .catch(() => {
      // 非管理员 403、未登录 401 或旧版后端 404 时静默降级，不缓存瞬时失败
      return cachedNetwork;
    })
    .finally(() => {
      if (inflightNetwork === task) inflightNetwork = null;
    });

  inflightNetwork = task;
  return task;
}

/** 读取管理员鉴权接口 `GET /api/lite/network`（仅管理员会话时请求，带模块级去重缓存）。 */
export function useLiteNetwork(enabled = true) {
  const {isAdmin} = useAuth();
  const [network, setNetwork] = useState<LiteNetworkInfo | null>(() => cachedNetwork ?? null);

  useEffect(() => {
    if (!enabled || !isAdmin) {
      setNetwork(null);
      return;
    }
    let alive = true;
    void fetchLiteNetwork(false).then((data) => {
      if (alive) setNetwork(data);
    });
    return () => {
      alive = false;
    };
  }, [enabled, isAdmin]);

  const refreshNetwork = useCallback(async () => {
    if (!enabled || !isAdmin) return;
    const data = await fetchLiteNetwork(true);
    setNetwork(data);
  }, [enabled, isAdmin]);

  return {network, refreshNetwork};
}

export interface ProxyAddressController {
  plan: ProxyAddressPlan;
  mode: ProxyAddressMode;
  setMode: (mode: ProxyAddressMode) => void;
  selectedLanUrl: string | null;
  setSelectedLanUrl: (url: string) => void;
  /** 当前生效的反代 Base URL（含 BASE_PATH，无尾斜杠）。 */
  activeBaseUrl: string;
  /** 首选/当前选中的局域网 Base URL（无局域网地址时为 null）。 */
  activeLanUrl: string | null;
  /** 当前展示的是否为局域网/非回环地址。 */
  isShowingLan: boolean;
  network: LiteNetworkInfo | null;
  refreshNetwork: () => Promise<void>;
}

/** 管理反代接入卡片及密钥示例的「本机 / 局域网」地址状态。 */
export function useProxyAddress(enabled = true): ProxyAddressController {
  const {network, refreshNetwork} = useLiteNetwork(enabled);
  const [currentOrigin, setCurrentOrigin] = useState<string>('http://127.0.0.1:7864');
  const [mode, setMode] = useState<ProxyAddressMode>('local');
  const [selectedLanUrl, setSelectedLanUrl] = useState<string | null>(null);

  useEffect(() => {
    if (typeof window !== 'undefined' && window.location.origin) {
      setCurrentOrigin(window.location.origin);
    }
  }, []);

  const plan = useMemo(
    () => resolveProxyAddressPlan(currentOrigin, BASE_PATH, network),
    [currentOrigin, network],
  );

  // 网卡列表变化时，若当前选中的局域网地址已失效则回退到首个有效项
  useEffect(() => {
    if (!selectedLanUrl) return;
    const valid = plan.canSwitchLocalLan
      ? plan.lanBaseUrls.includes(selectedLanUrl)
      : selectedLanUrl === plan.currentBaseUrl || plan.otherLanBaseUrls.includes(selectedLanUrl);
    if (!valid) setSelectedLanUrl(null);
  }, [plan, selectedLanUrl]);

  const activeBaseUrl = useMemo(
    () => selectProxyBaseUrl(plan, mode, selectedLanUrl),
    [plan, mode, selectedLanUrl],
  );

  const activeLanUrl = useMemo(() => {
    if (plan.canSwitchLocalLan) {
      if (selectedLanUrl && plan.lanBaseUrls.includes(selectedLanUrl)) return selectedLanUrl;
      return plan.lanBaseUrls[0] ?? null;
    }
    if (!plan.isLocalOrigin) return activeBaseUrl;
    return null;
  }, [plan, selectedLanUrl, activeBaseUrl]);

  const isShowingLan = !plan.isLocalOrigin || (plan.canSwitchLocalLan && mode === 'lan');

  return {
    plan,
    mode,
    setMode,
    selectedLanUrl,
    setSelectedLanUrl,
    activeBaseUrl,
    activeLanUrl,
    isShowingLan,
    network,
    refreshNetwork,
  };
}
