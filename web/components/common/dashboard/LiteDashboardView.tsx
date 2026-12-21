'use client';

import Link from 'next/link';
import {useMemo} from 'react';
import {
  CalendarCheck,
  ChevronRight,
  Clock,
  KeyRound,
  Plus,
  RefreshCw,
  ScrollText,
  Server,
  TriangleAlert,
  Users,
} from 'lucide-react';
import {accountApi, keyApi, logApi, upstreamApi} from '@/lib/api';
import {useAsyncAll} from '@/lib/use-async-data';
import {useHeartbeat} from '@/lib/use-heartbeat';
import {useLiteMode} from '@/lib/lite-mode';
import {useRealm} from '@/lib/realm-context';
import {useT} from '@/lib/i18n/provider';
import {availabilityOf, mergePoolStatus, needsRelogin} from '@/lib/account-status';
import {checkinResultText} from '@/lib/tasklog-text';
import {fmtDateTimeMarked, fmtLatency, fmtNumber} from '@/lib/format';
import type {Account, ApiKey, CheckinLog, RequestLog, UpstreamStatus} from '@/lib/types';
import {PageHeader} from '@/components/common/layout/PageHeader';
import {StatCard} from '@/components/common/layout/StatCard';
import {EmptyState} from '@/components/common/layout/EmptyState';
import {LoadError} from '@/components/common/states/LoadError';
import {SkeletonBar} from '@/components/common/states/SkeletonBar';
import {
  GatewayStatusBadge,
  ProxyAccessCard,
  resolveGatewayState,
} from '@/components/common/lite/ProxyAccessCard';
import {Badge} from '@/components/ui/badge';
import {Button} from '@/components/ui/button';

const EMPTY_ACCOUNTS: Account[] = [];
const EMPTY_KEYS: ApiKey[] = [];
const EMPTY_CHECKINS: CheckinLog[] = [];
const EMPTY_LOGS: RequestLog[] = [];

export function LiteDashboardView() {
  const t = useT();
  const {realm, label: realmName} = useRealm();
  const {healthStatus, recheckHealth} = useLiteMode();

  const {values, errors, isInitialLoading, isInitialFailed, isRefreshing, reload} = useAsyncAll(
    {
      accounts: () => accountApi.list(),
      upstream: () => upstreamApi.status(),
      keys: () => keyApi.list(),
      checkins: () => accountApi.checkinLogs(6, 0, undefined, 7, realm),
      logs: () => logApi.list({page: 1, size: 6, days: 7, realm}),
    },
    [realm],
  );

  useHeartbeat(() => {
    void reload();
  }, 30000);

  const rawAccounts: Account[] = values.accounts?.accounts ?? EMPTY_ACCOUNTS;
  const upstream: UpstreamStatus | null = values.upstream ?? null;
  const keys: ApiKey[] = values.keys ?? EMPTY_KEYS;
  const recentCheckins: CheckinLog[] = values.checkins?.items ?? EMPTY_CHECKINS;
  const recentLogs: RequestLog[] = values.logs?.items ?? EMPTY_LOGS;

  const accountsFailed = 'accounts' in errors;
  const upstreamFailed = 'upstream' in errors;
  const keysFailed = 'keys' in errors;
  const checkinsFailed = 'checkins' in errors;
  const logsFailed = 'logs' in errors;
  const partialFailed = Object.keys(errors).length > 0;

  const gatewayState = resolveGatewayState(
    healthStatus,
    upstream?.connected,
    isInitialLoading && !upstream,
    upstreamFailed,
  );

  const scopedAccounts = useMemo(() => {
    const merged = mergePoolStatus(rawAccounts, upstream);
    return merged.filter((a) => (a.realm ?? 'cn') === realm);
  }, [rawAccounts, upstream, realm]);

  const checkinStats = useMemo(() => {
    let done = 0;
    let pending = 0;
    let relogin = 0;
    let latestTs = 0;

    for (const a of scopedAccounts) {
      const tier = availabilityOf(a);
      if (needsRelogin(a) || tier === 'needsRelogin' || tier === 'expired' || tier === 'disabled') {
        relogin += 1;
        continue;
      }
      if (a.disabled_by_panel === true || a.checkin_supported === false) {
        continue;
      }
      if (a.checkin_today != null) {
        done += 1;
        if (a.checkin_today > latestTs) latestTs = a.checkin_today;
      } else {
        pending += 1;
      }
    }
    const checkable = done + pending;
    const rate = checkable > 0 ? Math.round((done / checkable) * 100) : null;
    return {done, pending, relogin, checkable, rate, latestTs};
  }, [scopedAccounts]);

  const activeKeyCount = useMemo(() => {
    if (keysFailed) return null;
    const now = Date.now();
    return keys.filter((k) => {
      if (k.packet_id || !k.enabled) return false;
      if (k.expires_at && k.expires_at * 1000 < now) return false;
      return true;
    }).length;
  }, [keys, keysFailed]);

  const retryAll = () => {
    void recheckHealth();
    void reload();
  };

  const header = (
    <PageHeader
      title={t('lite.dashboardTitle')}
      description={t('lite.dashboardDesc', {realm: realmName})}
      actions={
        <div className="flex flex-wrap items-center gap-2">
          <GatewayStatusBadge state={gatewayState} onRetry={retryAll} />
          <Button
            type="button"
            variant="outline"
            size="sm"
            className="rounded-full"
            onClick={retryAll}
          >
            <RefreshCw className={isRefreshing ? 'animate-spin' : ''} />
            {t('common.refresh')}
          </Button>
        </div>
      }
    />
  );

  if (isInitialFailed || isInitialLoading) {
    return (
      <div className="flex flex-col gap-4 md:gap-6">
        {header}
        {isInitialFailed ? <LoadError variant="page" onRetry={retryAll} /> : <LiteDashboardSkeleton />}
      </div>
    );
  }

  return (
    <div className="flex flex-col gap-4 md:gap-6" aria-busy={isRefreshing}>
      {header}

      {partialFailed && (
        <LoadError
          message={accountsFailed ? t('dashboard.accountsLoadFailed') : t('state.partialFailed')}
          onRetry={retryAll}
        />
      )}

      {/* 第一层：一句话健康状态（4 张核心状态卡片） */}
      <section className="grid grid-cols-2 gap-3 lg:grid-cols-4 md:gap-4">
        <StatCard
          label={t('lite.statGateway')}
          value={
            gatewayState === 'online'
              ? t('lite.gatewayOnline')
              : gatewayState === 'offline'
                ? t('lite.gatewayOffline')
                : gatewayState === 'error'
                  ? t('lite.gatewayErrorShort')
                  : t('lite.gatewayChecking')
          }
          hint={
            gatewayState === 'online'
              ? t('lite.statGatewayOkHint')
              : gatewayState === 'offline'
                ? t('lite.statGatewayOfflineHint')
                : t('lite.statGatewayRetryHint')
          }
          icon={Server}
          tone={
            gatewayState === 'online'
              ? 'success'
              : gatewayState === 'offline'
                ? 'danger'
                : gatewayState === 'error'
                  ? 'warning'
                  : 'neutral'
          }
          delay={0}
        />
        <StatCard
          label={t('lite.statAccounts')}
          value={accountsFailed ? '—' : fmtNumber(scopedAccounts.length)}
          hint={
            accountsFailed
              ? undefined
              : scopedAccounts.length === 0
                ? t('lite.statAccountsEmptyHint')
                : t('lite.statAccountsHint', {realm: realmName})
          }
          icon={Users}
          tone="neutral"
          delay={0.04}
        />
        <StatCard
          label={t('lite.statCheckinProgress')}
          value={
            accountsFailed
              ? '—'
              : checkinStats.checkable === 0 && scopedAccounts.length === 0
                ? '—'
                : `${checkinStats.done} / ${checkinStats.checkable}`
          }
          hint={
            accountsFailed
              ? undefined
              : scopedAccounts.length === 0
                ? t('lite.statNoAccountsYet')
                : checkinStats.relogin > 0
                  ? t('lite.statReloginNeeded', {n: checkinStats.relogin})
                  : checkinStats.pending === 0
                    ? t('lite.statAllCheckedIn')
                    : t('lite.statPendingCheckin', {n: checkinStats.pending})
          }
          icon={CalendarCheck}
          tone={
            accountsFailed || scopedAccounts.length === 0
              ? 'neutral'
              : checkinStats.relogin > 0
                ? 'warning'
                : checkinStats.pending === 0
                  ? 'success'
                  : 'info'
          }
          hintTone={checkinStats.relogin > 0 ? 'warning' : undefined}
          delay={0.08}
        />
        <StatCard
          label={t('lite.statApiKeys')}
          value={keysFailed || activeKeyCount === null ? '—' : fmtNumber(activeKeyCount)}
          hint={
            keysFailed
              ? t('lite.keysLoadError')
              : activeKeyCount && activeKeyCount > 0
                ? t('lite.statKeysReady')
                : t('lite.statKeysEmpty')
          }
          icon={KeyRound}
          tone={
            keysFailed
              ? 'warning'
              : activeKeyCount && activeKeyCount > 0
                ? 'success'
                : 'warning'
          }
          delay={0.12}
        />
      </section>

      {/* 第二层：今日签到概览（点击进入 /accounts 并带筛选条件） */}
      <section className="rounded-[20px] bg-muted p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2 text-sm font-medium">
            <CalendarCheck className="h-4 w-4 text-muted-foreground" />
            {t('lite.checkinOverviewTitle')}
          </div>
          <Button asChild variant="ghost" size="sm" className="h-7 rounded-full text-xs">
            <Link href="/accounts">
              {t('lite.manageAccounts')}
              <ChevronRight className="h-3.5 w-3.5" />
            </Link>
          </Button>
        </div>

        {!accountsFailed && scopedAccounts.length === 0 ? (
          <EmptyState
            icon={Users}
            title={t('lite.emptyAccountsTitle')}
            description={t('lite.emptyAccountsDesc')}
            className="flex flex-col items-center justify-center rounded-2xl bg-background/60 py-8 text-center"
          >
            <Button asChild size="sm" className="mt-4 rounded-full">
              <Link href="/accounts">
                <Plus className="h-3.5 w-3.5" />
                {t('accounts.addAccount')}
              </Link>
            </Button>
          </EmptyState>
        ) : (
          <div className="grid grid-cols-2 gap-2.5 lg:grid-cols-4">
            <Link
              href="/accounts?checkin=done"
              className="group rounded-2xl bg-background/60 p-3 transition-colors hover:bg-background"
            >
              <div className="flex items-center justify-between text-[11px] text-muted-foreground">
                <span>{t('lite.checkinDone')}</span>
                <ChevronRight className="h-3.5 w-3.5 opacity-40 transition-transform group-hover:translate-x-0.5 group-hover:opacity-100" />
              </div>
              <div className="mt-1.5 text-2xl font-semibold tabular-nums text-emerald-600 dark:text-emerald-400">
                {accountsFailed ? '—' : fmtNumber(checkinStats.done)}
              </div>
              <div className="mt-1 text-[11px] text-muted-foreground">{t('lite.clickToView')}</div>
            </Link>

            <Link
              href="/accounts?checkin=pending"
              className="group rounded-2xl bg-background/60 p-3 transition-colors hover:bg-background"
            >
              <div className="flex items-center justify-between text-[11px] text-muted-foreground">
                <span>{t('lite.checkinPending')}</span>
                <ChevronRight className="h-3.5 w-3.5 opacity-40 transition-transform group-hover:translate-x-0.5 group-hover:opacity-100" />
              </div>
              <div className="mt-1.5 text-2xl font-semibold tabular-nums text-blue-600 dark:text-blue-400">
                {accountsFailed ? '—' : fmtNumber(checkinStats.pending)}
              </div>
              <div className="mt-1 text-[11px] text-muted-foreground">{t('lite.clickToCheckin')}</div>
            </Link>

            <Link
              href="/accounts?checkin=relogin"
              className="group rounded-2xl bg-background/60 p-3 transition-colors hover:bg-background"
            >
              <div className="flex items-center justify-between text-[11px] text-muted-foreground">
                <span>{t('lite.checkinNeedsRelogin')}</span>
                <ChevronRight className="h-3.5 w-3.5 opacity-40 transition-transform group-hover:translate-x-0.5 group-hover:opacity-100" />
              </div>
              <div
                className={
                  'mt-1.5 text-2xl font-semibold tabular-nums ' +
                  (checkinStats.relogin > 0
                    ? 'text-amber-600 dark:text-amber-400'
                    : 'text-foreground')
                }
              >
                {accountsFailed ? '—' : fmtNumber(checkinStats.relogin)}
              </div>
              <div className="mt-1 text-[11px] text-muted-foreground">
                {checkinStats.relogin > 0 ? t('lite.clickToRelogin') : t('lite.noReloginNeeded')}
              </div>
            </Link>

            <Link
              href="/tasks"
              className="group rounded-2xl bg-background/60 p-3 transition-colors hover:bg-background"
            >
              <div className="flex items-center justify-between text-[11px] text-muted-foreground">
                <span>{t('lite.checkinRateOrLast')}</span>
                <Clock className="h-3.5 w-3.5 opacity-50" />
              </div>
              <div className="mt-1.5 text-2xl font-semibold tabular-nums text-foreground">
                {accountsFailed || checkinStats.rate === null ? '—' : `${checkinStats.rate}%`}
              </div>
              <div className="mt-1 truncate text-[11px] text-muted-foreground">
                {checkinStats.latestTs > 0
                  ? t('lite.lastCheckinAt', {at: fmtDateTimeMarked(checkinStats.latestTs)})
                  : t('lite.autoCheckinScheduleLink')}
              </div>
            </Link>
          </div>
        )}
      </section>

      {/* 第三层：反代接入信息 */}
      <ProxyAccessCard
        gatewayState={gatewayState}
        activeKeyCount={activeKeyCount}
        keysFailed={keysFailed}
        onRetry={retryAll}
      />

      {/* 第四层：最近活动（最近签到结果 + 最近反代调用结果） */}
      <section className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <div className="rounded-[20px] bg-muted p-4 space-y-3">
          <div className="flex items-center justify-between gap-2">
            <div className="flex items-center gap-2 text-sm font-medium">
              <CalendarCheck className="h-4 w-4 text-muted-foreground" />
              {t('lite.recentCheckins')}
            </div>
            <Button asChild variant="ghost" size="sm" className="h-7 rounded-full text-xs">
              <Link href="/logs?tab=checkin">
                {t('lite.viewAll')}
                <ChevronRight className="h-3.5 w-3.5" />
              </Link>
            </Button>
          </div>

          {checkinsFailed ? (
            <LoadError message={t('tasks.checkinLoadFailed')} onRetry={reload} />
          ) : recentCheckins.length === 0 ? (
            <div className="rounded-2xl bg-background/60 px-4 py-8 text-center text-xs text-muted-foreground">
              {t('tasks.checkinEmpty')}
            </div>
          ) : (
            <div className="space-y-1.5">
              {recentCheckins.map((item) => (
                <div
                  key={item.id}
                  className="flex items-center justify-between gap-3 rounded-2xl bg-background/60 px-3 py-2 text-xs"
                >
                  <div className="min-w-0 flex-1">
                    <div className="truncate font-medium text-foreground">
                      {item.nickname || item.uid || '—'}
                    </div>
                    <div className="truncate text-[11px] text-muted-foreground tabular-nums">
                      {fmtDateTimeMarked(item.ts)}
                    </div>
                  </div>
                  <div className="min-w-0 max-w-[50%] text-right">
                    <Badge
                      variant={item.success ? 'secondary' : 'destructive'}
                      className={
                        'max-w-full truncate rounded-full text-[11px] ' +
                        (item.success ? 'text-emerald-600 dark:text-emerald-400' : '')
                      }
                      title={item.message}
                    >
                      {checkinResultText(item)}
                    </Badge>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>

        <div className="rounded-[20px] bg-muted p-4 space-y-3">
          <div className="flex items-center justify-between gap-2">
            <div className="flex items-center gap-2 text-sm font-medium">
              <ScrollText className="h-4 w-4 text-muted-foreground" />
              {t('lite.recentProxyCalls')}
            </div>
            <Button asChild variant="ghost" size="sm" className="h-7 rounded-full text-xs">
              <Link href="/logs?tab=proxy">
                {t('lite.viewAll')}
                <ChevronRight className="h-3.5 w-3.5" />
              </Link>
            </Button>
          </div>

          {logsFailed ? (
            <LoadError message={t('state.partialFailed')} onRetry={reload} />
          ) : recentLogs.length === 0 ? (
            <div className="rounded-2xl bg-background/60 px-4 py-8 text-center text-xs text-muted-foreground">
              {t('logs.emptyTitle')}
            </div>
          ) : (
            <div className="space-y-1.5">
              {recentLogs.map((l) => {
                const ok = l.status >= 200 && l.status < 300;
                return (
                  <div
                    key={l.id}
                    className="flex items-center justify-between gap-3 rounded-2xl bg-background/60 px-3 py-2 text-xs"
                  >
                    <div className="min-w-0 flex-1">
                      <div className="flex items-center gap-1.5">
                        <span className="truncate font-medium text-foreground">
                          {l.model || '—'}
                        </span>
                        {l.key_name && (
                          <span className="truncate text-[11px] text-muted-foreground">
                            · {l.key_name}
                          </span>
                        )}
                      </div>
                      <div className="flex items-center gap-2 text-[11px] text-muted-foreground">
                        <span className="tabular-nums">{fmtDateTimeMarked(l.ts)}</span>
                        <span className="tabular-nums">{fmtLatency(l.latency_ms)}</span>
                        {!ok && l.error && (
                          <span className="inline-flex min-w-0 items-center gap-1 truncate text-amber-600 dark:text-amber-400" title={l.error}>
                            <TriangleAlert className="h-3 w-3 shrink-0" />
                            <span className="truncate">{l.error}</span>
                          </span>
                        )}
                      </div>
                    </div>
                    <Badge
                      variant={ok ? 'secondary' : l.status >= 400 && l.status < 500 ? 'secondary' : 'destructive'}
                      className={
                        'shrink-0 rounded-full tabular-nums ' +
                        (ok
                          ? 'text-emerald-600 dark:text-emerald-400'
                          : l.status >= 400 && l.status < 500
                            ? 'bg-amber-500/15 text-amber-600 dark:text-amber-400'
                            : '')
                      }
                    >
                      {l.status || 'ERR'}
                    </Badge>
                  </div>
                );
              })}
            </div>
          )}
        </div>
      </section>
    </div>
  );
}

function LiteDashboardSkeleton() {
  return (
    <>
      <section className="grid grid-cols-2 gap-3 lg:grid-cols-4 md:gap-4">
        {Array.from({length: 4}, (_, i) => (
          <div key={i} className="min-h-[88px] rounded-[20px] bg-muted px-3.5 py-3 sm:min-h-[96px] sm:px-4">
            <div className="flex items-start justify-between gap-2">
              <SkeletonBar className="h-2.5 w-16" />
              <SkeletonBar className="h-6 w-6 rounded-full" />
            </div>
            <SkeletonBar className="mt-3 h-6 w-20" />
            <SkeletonBar className="mt-2 h-2.5 w-24" />
          </div>
        ))}
      </section>
      <section className="rounded-[20px] bg-muted p-4 space-y-3">
        <SkeletonBar className="h-4 w-28" />
        <div className="grid grid-cols-2 gap-2.5 lg:grid-cols-4">
          {Array.from({length: 4}, (_, i) => (
            <SkeletonBar key={i} className="h-20 w-full rounded-2xl" />
          ))}
        </div>
      </section>
      <section className="rounded-[20px] bg-muted p-4 space-y-3">
        <SkeletonBar className="h-4 w-32" />
        <div className="grid grid-cols-1 gap-2 md:grid-cols-2">
          {Array.from({length: 4}, (_, i) => (
            <SkeletonBar key={i} className="h-14 w-full rounded-2xl" />
          ))}
        </div>
      </section>
    </>
  );
}
