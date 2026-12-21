'use client';

import Link from 'next/link';
import {usePathname} from 'next/navigation';
import {Compass, ArrowLeft, Users} from 'lucide-react';
import {BASE_PATH} from '@/lib/base-path';
import {isLiteAllowedPath} from '@/lib/lite-config';
import {useLiteMode} from '@/lib/lite-mode';
import {useT} from '@/lib/i18n/provider';
import {EmptyState} from '@/components/common/layout/EmptyState';
import {Button} from '@/components/ui/button';

/**
 * Lite 模式路由守卫：保留旧路由以兼容书签，直接访问被隐藏的外围页面时
 * 给出温和清晰的提示与返回主路径入口，不报 404 或白屏。
 */
export function LiteRouteGuard({children}: {children: React.ReactNode}) {
  const {liteMode} = useLiteMode();
  const pathname = usePathname();
  const t = useT();

  if (!liteMode || isLiteAllowedPath(pathname, BASE_PATH)) {
    return <>{children}</>;
  }

  return (
    <section
      data-slot="lite-route-fallback"
      className="flex flex-1 items-center justify-center py-12"
    >
      <div className="w-full max-w-md rounded-[20px] bg-muted p-6">
        <EmptyState
          icon={Compass}
          title={t('lite.hiddenRouteTitle')}
          description={t('lite.hiddenRouteDesc')}
          className="flex flex-col items-center justify-center py-6 text-center"
        >
          <div className="mt-5 flex flex-wrap items-center justify-center gap-2">
            <Button asChild size="sm" className="rounded-full">
              <Link href="/dashboard">
                <ArrowLeft className="h-3.5 w-3.5" />
                {t('lite.backToDashboard')}
              </Link>
            </Button>
            <Button asChild size="sm" variant="outline" className="rounded-full">
              <Link href="/accounts">
                <Users className="h-3.5 w-3.5" />
                {t('lite.goToAccounts')}
              </Link>
            </Button>
          </div>
        </EmptyState>
      </div>
    </section>
  );
}
