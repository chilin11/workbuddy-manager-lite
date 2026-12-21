'use client';

import {createContext, useCallback, useContext, useEffect, useMemo, useState} from 'react';
import {healthApi, type HealthzResponse} from '@/lib/api';
import {parseLiteEnv} from '@/lib/lite-config';
import type {Realm} from '@/lib/realm-context';

export type HealthStatus = 'checking' | 'online' | 'offline' | 'error';

export interface LiteModeCtx {
  /** 是否处于精简「签到 + 反代」模式。首屏取静态 env，后端 /api/healthz 返回后以其为准。 */
  liteMode: boolean;
  /** 后端推荐的默认版本（Lite 模式默认 global）。 */
  defaultRealm: Realm;
  /** 面板/API 健康状态：区分 checking / online / offline / error，不把请求失败误报为离线。 */
  healthStatus: HealthStatus;
  /** 最近一次 /api/healthz 原始响应（成功时有值）。 */
  healthData: HealthzResponse | null;
  /** 手动重新检测 /api/healthz。 */
  recheckHealth: () => Promise<void>;
}

const STATIC_LITE_DEFAULT = parseLiteEnv(process.env.NEXT_PUBLIC_LITE_MODE);

const Ctx = createContext<LiteModeCtx | null>(null);

export function LiteModeProvider({children}: {children: React.ReactNode}) {
  const [liteMode, setLiteMode] = useState<boolean>(STATIC_LITE_DEFAULT);
  const [defaultRealm, setDefaultRealm] = useState<Realm>(STATIC_LITE_DEFAULT ? 'global' : 'cn');
  const [healthStatus, setHealthStatus] = useState<HealthStatus>('checking');
  const [healthData, setHealthData] = useState<HealthzResponse | null>(null);

  const fetchHealth = useCallback(async () => {
    setHealthStatus((prev) => (prev === 'online' ? prev : 'checking'));
    try {
      const res = await healthApi.healthz();
      setHealthData(res);
      setHealthStatus(res?.ok === false ? 'offline' : 'online');
      if (typeof res?.lite_mode === 'boolean') {
        setLiteMode(res.lite_mode);
      }
      if (res?.default_realm === 'global' || res?.default_realm === 'cn') {
        setDefaultRealm(res.default_realm);
      } else if (typeof res?.lite_mode === 'boolean') {
        setDefaultRealm(res.lite_mode ? 'global' : 'cn');
      }
    } catch {
      // 接口请求失败保留静态预判，且单独标为 error 而非 offline
      setHealthStatus('error');
    }
  }, []);

  useEffect(() => {
    void fetchHealth();
  }, [fetchHealth]);

  const value = useMemo<LiteModeCtx>(
    () => ({
      liteMode,
      defaultRealm,
      healthStatus,
      healthData,
      recheckHealth: fetchHealth,
    }),
    [liteMode, defaultRealm, healthStatus, healthData, fetchHealth],
  );

  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useLiteMode(): LiteModeCtx {
  const ctx = useContext(Ctx);
  if (!ctx) {
    return {
      liteMode: STATIC_LITE_DEFAULT,
      defaultRealm: STATIC_LITE_DEFAULT ? 'global' : 'cn',
      healthStatus: 'checking',
      healthData: null,
      recheckHealth: async () => {},
    };
  }
  return ctx;
}
