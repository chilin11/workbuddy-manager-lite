'use client';

import {memo, useEffect} from 'react';
import Link from 'next/link';
import {useRouter} from 'next/navigation';
import {Settings} from 'lucide-react';
import {ManagementBar} from '@/components/common/layout/ManagementBar';
import {CommandPalette} from '@/components/common/layout/CommandPalette';
import {WhatsNewDialog} from '@/components/common/layout/WhatsNewDialog';
import {LanguageToggle} from '@/components/common/layout/LanguageToggle';
import {RealmToggle} from '@/components/common/layout/RealmToggle';
import {LiteRouteGuard} from '@/components/common/layout/LiteRouteGuard';
import {RealmProvider} from '@/lib/realm-context';
import {useAuth} from '@/lib/auth-context';
import {useLiteMode} from '@/lib/lite-mode';
import {useT} from '@/lib/i18n/provider';

const MemoizedManagementBar = memo(ManagementBar);

export default function MainLayout({
  children,
}: {
  children: React.ReactNode
}) {
  const {me, loading} = useAuth();
  const {liteMode} = useLiteMode();
  const t = useT();
  const router = useRouter();

  // 仅在确认未登录时跳转；不阻塞内容渲染，避免每次切页闪一下
  useEffect(() => {
    if (!loading && !me) router.replace('/login');
  }, [loading, me, router]);

  return (
    <RealmProvider>
      <div className="min-h-screen flex flex-col">
        <MemoizedManagementBar />
        <div className="flex flex-1 flex-col">
          <div className="@container/main flex flex-1 flex-col gap-2">
            <div className="flex min-h-0 flex-1 flex-col px-4 pt-12 py-8 sm:px-6 md:px-8 lg:px-12">
              <div className="mx-auto flex min-h-0 w-full max-w-7xl flex-1 flex-col gap-4 pb-24 md:gap-6">
                {/*
                  版本切换固定在右上角：底栏是照 LDC 原样保留的，控件不往那里加。
                  移动端只显示图标（compact），避免窄屏被它占掉一行。

                  命令面板（⌘K）挂在同一行，且放在最左：它是**入口**，语言与版本是
                  **状态**，入口排在状态前面才符合扫读顺序。放在布局里而不是某一页里，
                  是因为它必须在每一页都能按得出来（快捷键监听也挂在它自己身上）。
                */}
                <div className="flex flex-wrap items-center justify-end gap-2">
                  <CommandPalette />
                  <LanguageToggle />
                  {liteMode ? (
                    <Link
                      href="/settings/upstream"
                      title={t('nav.settings')}
                      aria-label={t('nav.settings')}
                      className="inline-flex h-6 items-center gap-1.5 rounded-full border border-border/60 bg-muted/60 px-2.5 text-[11px] font-medium text-muted-foreground transition-colors hover:bg-muted hover:text-foreground"
                    >
                      <Settings className="h-3 w-3 shrink-0" />
                      <span className="hidden sm:inline">{t('nav.settings')}</span>
                    </Link>
                  ) : (
                    <RealmToggle />
                  )}
                </div>
                <LiteRouteGuard>{children}</LiteRouteGuard>
              </div>
            </div>
          </div>
        </div>
      </div>
      {/* 升级后的「本次更新」公告：每个版本只弹一次（按 localStorage 记录的版本号）。 */}
      <WhatsNewDialog />
    </RealmProvider>
  );
}
