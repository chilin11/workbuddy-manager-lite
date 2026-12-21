'use client';

import Link from 'next/link';
import {KeyRound, Laptop, Network, Plus, RefreshCw, Server} from 'lucide-react';
import {formatOriginHost} from '@/lib/lite-config';
import type {HealthStatus} from '@/lib/lite-mode';
import {useProxyAddress, type ProxyAddressController} from '@/lib/use-lite-network';
import {useT} from '@/lib/i18n/provider';
import {Badge} from '@/components/ui/badge';
import {Button} from '@/components/ui/button';
import {CopyButton} from '@/components/ui/copy-button';
import {SkeletonBar} from '@/components/common/states/SkeletonBar';

export type GatewayLiveState = 'checking' | 'online' | 'offline' | 'error';

/**
 * 合并 /api/healthz 与上游状态，精确区分四态：
 * checking / online / offline / error（不把请求失败误报成网关离线）。
 */
export function resolveGatewayState(
  healthStatus: HealthStatus,
  upstreamConnected: boolean | null | undefined,
  upstreamLoading: boolean,
  upstreamFailed: boolean,
): GatewayLiveState {
  if (healthStatus === 'error') return 'error';
  if (healthStatus === 'offline') return 'offline';
  if (upstreamFailed) return 'error';
  if (healthStatus === 'checking' || upstreamLoading) return 'checking';
  if (upstreamConnected === false) return 'offline';
  if (upstreamConnected === true || healthStatus === 'online') return 'online';
  return 'checking';
}

export function buildOpenAiSnippet(baseUrl: string, apiKey = '<YOUR_API_KEY>'): string {
  return JSON.stringify(
    {
      OPENAI_BASE_URL: `${baseUrl}/v1`,
      OPENAI_API_KEY: apiKey,
      responses_endpoint: `${baseUrl}/v1/responses`,
    },
    null,
    2,
  );
}

export function buildAnthropicSnippet(baseUrl: string, apiKey = '<YOUR_API_KEY>'): string {
  return JSON.stringify(
    {
      ANTHROPIC_BASE_URL: baseUrl,
      ANTHROPIC_AUTH_TOKEN: apiKey,
      messages_endpoint: `${baseUrl}/v1/messages`,
    },
    null,
    2,
  );
}

export function GatewayStatusBadge({
  state,
  onRetry,
}: {
  state: GatewayLiveState;
  onRetry?: () => void;
}) {
  const t = useT();
  if (state === 'checking') {
    return (
      <Badge variant="secondary" className="gap-1.5 rounded-full text-muted-foreground">
        <span className="h-2 w-2 rounded-full bg-muted-foreground/50 animate-pulse" />
        {t('lite.gatewayChecking')}
      </Badge>
    );
  }
  if (state === 'online') {
    return (
      <Badge variant="secondary" className="gap-1.5 rounded-full text-emerald-600 dark:text-emerald-400">
        <span className="h-2 w-2 rounded-full bg-emerald-500" />
        {t('lite.gatewayOnline')}
      </Badge>
    );
  }
  if (state === 'offline') {
    return (
      <span className="inline-flex items-center gap-1.5">
        <Badge variant="destructive" className="gap-1.5 rounded-full">
          <span className="h-2 w-2 rounded-full bg-white/90" />
          {t('lite.gatewayOffline')}
        </Badge>
        {onRetry && (
          <Button type="button" variant="ghost" size="sm" className="h-6 rounded-full px-2 text-[11px]" onClick={onRetry}>
            <RefreshCw className="h-3 w-3" />
            {t('state.retry')}
          </Button>
        )}
      </span>
    );
  }
  return (
    <span className="inline-flex items-center gap-1.5">
      <Badge
        variant="secondary"
        className="gap-1.5 rounded-full bg-amber-500/15 text-amber-700 dark:text-amber-300"
      >
        <span className="h-2 w-2 rounded-full bg-amber-500" />
        {t('lite.gatewayError')}
      </Badge>
      {onRetry && (
        <Button type="button" variant="ghost" size="sm" className="h-6 rounded-full px-2 text-[11px]" onClick={onRetry}>
          <RefreshCw className="h-3 w-3" />
          {t('state.retry')}
        </Button>
      )}
    </span>
  );
}

export function ProxyAddressSwitcher({
  address,
  compact = false,
}: {
  address: ProxyAddressController;
  compact?: boolean;
}) {
  const t = useT();
  const {plan, mode, setMode, setSelectedLanUrl, activeBaseUrl, activeLanUrl} = address;

  // 本机访问且服务端已开启局域网监听并检测到私有 IPv4：提供「本机 / 局域网」切换与快捷复制
  if (plan.canSwitchLocalLan && activeLanUrl) {
    return (
      <div
        className={
          'flex flex-wrap items-center justify-between gap-2 rounded-2xl bg-background/60 ' +
          (compact ? 'px-2.5 py-2' : 'px-3 py-2')
        }
      >
        <div className="flex flex-wrap items-center gap-2">
          <div
            role="group"
            aria-label={t('lite.addressScope')}
            className="inline-flex items-center rounded-full bg-muted p-0.5 text-[11px]"
          >
            <button
              type="button"
              onClick={() => setMode('local')}
              aria-pressed={mode === 'local'}
              className={
                'inline-flex items-center gap-1 rounded-full px-2.5 py-1 font-medium transition-colors ' +
                (mode === 'local'
                  ? 'bg-background text-foreground shadow-xs'
                  : 'text-muted-foreground hover:text-foreground')
              }
            >
              <Laptop className="h-3 w-3" />
              {t('lite.addressLocal')}
            </button>
            <button
              type="button"
              onClick={() => setMode('lan')}
              aria-pressed={mode === 'lan'}
              className={
                'inline-flex items-center gap-1 rounded-full px-2.5 py-1 font-medium transition-colors ' +
                (mode === 'lan'
                  ? 'bg-background text-foreground shadow-xs'
                  : 'text-muted-foreground hover:text-foreground')
              }
            >
              <Network className="h-3 w-3" />
              {t('lite.addressLan')}
            </button>
          </div>

          {mode === 'lan' && plan.lanBaseUrls.length > 1 && (
            <div className="flex flex-wrap items-center gap-1">
              {plan.lanBaseUrls.map((url) => {
                const selected = url === activeBaseUrl;
                return (
                  <button
                    key={url}
                    type="button"
                    onClick={() => setSelectedLanUrl(url)}
                    aria-pressed={selected}
                    className={
                      'rounded-full px-2 py-0.5 font-mono text-[11px] transition-colors ' +
                      (selected
                        ? 'bg-foreground text-background'
                        : 'bg-muted text-muted-foreground hover:text-foreground')
                    }
                  >
                    {formatOriginHost(url)}
                  </button>
                );
              })}
            </div>
          )}
        </div>

        {mode === 'local' ? (
          <div className="flex min-w-0 items-center gap-1.5 text-[11px]">
            <span className="shrink-0 text-muted-foreground">{t('lite.addressLanLabel')}</span>
            <code
              className="max-w-[220px] truncate font-mono text-foreground"
              title={activeLanUrl}
            >
              {activeLanUrl}
            </code>
            <CopyButton
              value={activeLanUrl}
              title={t('lite.copyLanUrl')}
              className="h-6 w-6 shrink-0"
            />
          </div>
        ) : (
          <span className="text-[11px] text-emerald-600 dark:text-emerald-400">
            {t('lite.lanActiveHint')}
          </span>
        )}
      </div>
    );
  }

  // 已通过局域网 IP 访问，且宿主机存在多个私有网卡地址时，才提供轻量网卡切换（单网卡不冗余展示）
  if (!plan.isLocalOrigin && plan.otherLanBaseUrls.length > 0) {
    const candidates = [plan.currentBaseUrl, ...plan.otherLanBaseUrls];
    return (
      <div
        className={
          'flex flex-wrap items-center justify-between gap-2 rounded-2xl bg-background/60 ' +
          (compact ? 'px-2.5 py-2' : 'px-3 py-2')
        }
      >
        <span className="inline-flex items-center gap-1.5 text-[11px] text-muted-foreground">
          <Network className="h-3.5 w-3.5" />
          {t('lite.otherLanAddresses')}
        </span>
        <div className="flex flex-wrap items-center gap-1">
          {candidates.map((url) => {
            const selected = url === activeBaseUrl;
            return (
              <button
                key={url}
                type="button"
                onClick={() => setSelectedLanUrl(url)}
                aria-pressed={selected}
                className={
                  'rounded-full px-2 py-0.5 font-mono text-[11px] transition-colors ' +
                  (selected
                    ? 'bg-foreground text-background'
                    : 'bg-muted text-muted-foreground hover:text-foreground')
                }
              >
                {formatOriginHost(url)}
              </button>
            );
          })}
        </div>
      </div>
    );
  }

  return null;
}

export function ProxyAccessCard({
  gatewayState,
  activeKeyCount,
  keysLoading = false,
  keysFailed = false,
  listenAddress,
  onRetry,
  hideKeysLink = false,
}: {
  gatewayState: GatewayLiveState;
  activeKeyCount: number | null;
  keysLoading?: boolean;
  keysFailed?: boolean;
  listenAddress?: string;
  onRetry?: () => void;
  hideKeysLink?: boolean;
}) {
  const t = useT();
  const address = useProxyAddress(true);
  const {activeBaseUrl, isShowingLan, refreshNetwork} = address;

  const handleRetry = onRetry
    ? () => {
        void refreshNetwork();
        onRetry();
      }
    : undefined;

  const routes = [
    {
      id: 'base',
      label: 'Base URL',
      url: activeBaseUrl,
      hint: isShowingLan ? t('lite.routeBaseLanHint') : t('lite.routeBaseHint'),
    },
    {id: 'openai', label: 'OpenAI Chat', url: `${activeBaseUrl}/v1`, hint: 'POST /v1/chat/completions'},
    {id: 'responses', label: 'OpenAI Responses', url: `${activeBaseUrl}/v1/responses`, hint: 'POST /v1/responses'},
    {id: 'anthropic', label: 'Anthropic Messages', url: `${activeBaseUrl}/v1/messages`, hint: 'POST /v1/messages'},
  ];

  const openaiSnippet = buildOpenAiSnippet(activeBaseUrl);
  const anthropicSnippet = buildAnthropicSnippet(activeBaseUrl);

  return (
    <section className="rounded-[20px] bg-muted p-4 space-y-3.5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <Server className="h-4 w-4 text-muted-foreground" />
          <span className="text-sm font-medium">{t('lite.proxyTitle')}</span>
          <GatewayStatusBadge state={gatewayState} onRetry={handleRetry} />
        </div>
        <div className="flex flex-wrap items-center gap-1.5">
          <CopyButton
            value={openaiSnippet}
            variant="outline"
            size="sm"
            showLabel
            label={t('lite.copyOpenAiConfig')}
            className="h-7 rounded-full text-[11px]"
          />
          <CopyButton
            value={anthropicSnippet}
            variant="outline"
            size="sm"
            showLabel
            label={t('lite.copyAnthropicConfig')}
            className="h-7 rounded-full text-[11px]"
          />
          {!hideKeysLink && (
            <Button asChild variant="outline" size="sm" className="h-7 rounded-full text-[11px]">
              <Link href="/keys">
                <KeyRound className="h-3 w-3" />
                {t('lite.openKeys')}
              </Link>
            </Button>
          )}
        </div>
      </div>

      <ProxyAddressSwitcher address={address} />

      {listenAddress && (
        <div className="flex items-center justify-between gap-2 rounded-2xl bg-background/60 px-3 py-2 text-xs">
          <span className="text-muted-foreground">{t('lite.listenAddress')}</span>
          <code className="font-mono text-foreground">{listenAddress}</code>
        </div>
      )}

      <div className="grid grid-cols-1 gap-2 md:grid-cols-2">
        {routes.map((r) => (
          <div
            key={r.id}
            className="flex items-center justify-between gap-2 rounded-2xl bg-background/60 px-3 py-2"
          >
            <div className="min-w-0 flex-1">
              <div className="flex items-center gap-1.5">
                <span className="text-[11px] font-medium text-foreground">{r.label}</span>
                <span className="truncate text-[10px] text-muted-foreground">{r.hint}</span>
              </div>
              <code className="mt-0.5 block truncate font-mono text-xs text-muted-foreground" title={r.url}>
                {r.url}
              </code>
            </div>
            <CopyButton value={r.url} title={t('common.copy')} className="h-7 w-7" />
          </div>
        ))}
      </div>

      {/* API Key 状态提示：未创建时明确引导，不留白 */}
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-2xl bg-background/60 px-3 py-2.5 text-xs">
        <div className="flex min-w-0 items-center gap-2">
          <KeyRound className="h-3.5 w-3.5 shrink-0 text-muted-foreground" />
          <span className="text-muted-foreground">{t('lite.apiKeyStatus')}</span>
          {keysLoading ? (
            <SkeletonBar className="h-4 w-20" />
          ) : keysFailed ? (
            <span className="text-amber-600 dark:text-amber-400">{t('lite.keysLoadError')}</span>
          ) : activeKeyCount != null && activeKeyCount > 0 ? (
            <Badge variant="secondary" className="rounded-full text-emerald-600 dark:text-emerald-400">
              {t('lite.keysActiveCount', {n: activeKeyCount})}
            </Badge>
          ) : (
            <span className="text-amber-600 dark:text-amber-400">{t('lite.noApiKeyGuide')}</span>
          )}
        </div>
        {!keysLoading && !keysFailed && activeKeyCount === 0 && !hideKeysLink && (
          <Button asChild size="sm" className="h-7 rounded-full text-[11px]">
            <Link href="/keys">
              <Plus className="h-3 w-3" />
              {t('lite.createApiKey')}
            </Link>
          </Button>
        )}
      </div>
    </section>
  );
}
