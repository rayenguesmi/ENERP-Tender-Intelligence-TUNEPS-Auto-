import { useQuery } from "@tanstack/react-query"
import { Link } from "@tanstack/react-router"
import {
  AlertTriangle,
  Building2,
  CalendarClock,
  CheckCircle2,
  Clock,
  FileSearch,
  FolderKanban,
  RefreshCw,
  Sparkles,
} from "lucide-react"

import { DashboardService, type DashboardSummary } from "@/client"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card"
import { Skeleton } from "@/components/ui/skeleton"
import useAuth from "@/hooks/useAuth"
import { useI18n } from "@/lib/i18n"

async function fetchDashboardSummary(): Promise<DashboardSummary> {
  const response = await DashboardService.getDashboardSummary()
  return response.data
}

export function DashboardPage() {
  const { user: currentUser } = useAuth()
  const { t, locale } = useI18n()

  const { data, isLoading, isError } = useQuery({
    queryKey: ["dashboard-summary"],
    queryFn: fetchDashboardSummary,
  })

  const kpis = [
    {
      label: t.dashboard.totalTenders,
      value: data?.total_tenders ?? 0,
      icon: FileSearch,
      tone: "text-primary",
    },
    {
      label: t.dashboard.newTenders,
      value: data?.new_tenders ?? 0,
      icon: Sparkles,
      tone: "text-blue-600",
    },
    {
      label: t.dashboard.tendersUnderReview,
      value: data?.tenders_under_review ?? 0,
      icon: AlertTriangle,
      tone: "text-amber-600",
    },
    {
      label: t.dashboard.qualifiedTenders,
      value: data?.qualified_tenders ?? 0,
      icon: CheckCircle2,
      tone: "text-emerald-600",
    },
    {
      label: t.dashboard.upcomingDeadlines,
      value: data?.upcoming_deadlines ?? 0,
      icon: CalendarClock,
      tone: "text-orange-600",
    },
    {
      label: t.dashboard.expiredTenders,
      value: data?.expired_tenders ?? 0,
      icon: Clock,
      tone: "text-muted-foreground",
    },
  ]

  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h1 className="text-2xl font-bold tracking-tight">
            {t.dashboard.title}
          </h1>
          <p className="text-sm text-muted-foreground">
            {t.dashboard.subtitle}
          </p>
        </div>
        <div className="flex items-center gap-2">
          {data && data.demo_tenders_count > 0 && (
            <Badge
              variant="outline"
              className="border-amber-500 text-amber-700"
            >
              {t.common.demoDataBadge} ({data.demo_tenders_count})
            </Badge>
          )}
          <Badge variant="secondary" className="text-xs">
            {currentUser?.full_name || currentUser?.email}
          </Badge>
        </div>
      </div>

      {isError && (
        <Card className="border-destructive/40 bg-destructive/5">
          <CardContent className="py-4 text-sm text-destructive">
            Impossible de charger les indicateurs depuis le serveur.
          </CardContent>
        </Card>
      )}

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-6">
        {kpis.map((kpi) => (
          <Card key={kpi.label}>
            <CardHeader className="flex flex-row items-center justify-between space-y-0 pb-2">
              <CardTitle className="text-xs font-medium text-muted-foreground">
                {kpi.label}
              </CardTitle>
              <kpi.icon className={`size-4 ${kpi.tone}`} />
            </CardHeader>
            <CardContent>
              {isLoading ? (
                <Skeleton className="h-7 w-14" />
              ) : (
                <div className="text-2xl font-bold">{kpi.value}</div>
              )}
            </CardContent>
          </Card>
        ))}
      </div>

      <div className="grid gap-6 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2 text-base">
              <FolderKanban className="size-4 text-primary" />
              {t.dashboard.byCategory}
            </CardTitle>
            <CardDescription>
              Données issues directement de la base PostgreSQL
            </CardDescription>
          </CardHeader>
          <CardContent>
            {isLoading ? (
              <div className="space-y-2">
                <Skeleton className="h-6 w-full" />
                <Skeleton className="h-6 w-full" />
                <Skeleton className="h-6 w-full" />
              </div>
            ) : data && data.by_category.length > 0 ? (
              <div className="space-y-2.5">
                {data.by_category.map((cat) => (
                  <div
                    key={cat.code}
                    className="flex items-center justify-between rounded-md border px-3 py-2 text-sm"
                  >
                    <span className="font-medium">{cat.name_fr}</span>
                    <Badge variant="secondary">
                      {cat.count} {t.dashboard.tendersUnit}
                    </Badge>
                  </div>
                ))}
              </div>
            ) : (
              <p className="text-sm text-muted-foreground">{t.common.noData}</p>
            )}
          </CardContent>
        </Card>

        <div className="flex flex-col gap-6">
          <Card>
            <CardHeader>
              <CardTitle className="flex items-center gap-2 text-base">
                <Building2 className="size-4 text-primary" />
                {t.dashboard.byPublicBuyer}
              </CardTitle>
            </CardHeader>
            <CardContent>
              {isLoading ? (
                <Skeleton className="h-16 w-full" />
              ) : data && data.by_public_buyer.length > 0 ? (
                <div className="space-y-2">
                  {data.by_public_buyer.map((buyer) => (
                    <div
                      key={buyer.public_buyer}
                      className="flex items-center justify-between rounded-md border px-3 py-2 text-sm"
                    >
                      <span className="truncate font-medium">
                        {buyer.public_buyer}
                      </span>
                      <Badge variant="secondary">
                        {buyer.count} {t.dashboard.tendersUnit}
                      </Badge>
                    </div>
                  ))}
                </div>
              ) : (
                <p className="text-sm text-muted-foreground">
                  {t.dashboard.noBuyerData}
                </p>
              )}
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle className="flex items-center gap-2 text-base">
                <RefreshCw className="size-4 text-primary" />
                {t.dashboard.collectionStatus}
              </CardTitle>
            </CardHeader>
            <CardContent className="space-y-3 text-sm">
              {isLoading ? (
                <Skeleton className="h-10 w-full" />
              ) : data?.last_sync_at ? (
                <div className="space-y-1">
                  <div className="flex items-center justify-between">
                    <span className="text-muted-foreground">
                      {t.dashboard.lastSync}
                    </span>
                    <span className="font-medium">
                      {new Date(data.last_sync_at).toLocaleString(locale)}
                    </span>
                  </div>
                  <div className="flex items-center justify-between">
                    <span className="text-muted-foreground">
                      Source / Statut
                    </span>
                    <Badge variant="outline">
                      {data.last_sync_source} &middot; {data.last_sync_status}
                    </Badge>
                  </div>
                </div>
              ) : (
                <p className="text-muted-foreground">
                  {t.dashboard.neverSynced}
                </p>
              )}
              <Button asChild variant="outline" size="sm" className="w-full">
                <Link to="/collector">
                  <RefreshCw className="mr-2 size-3.5" />
                  {t.collector.openCollectorPage}
                </Link>
              </Button>
            </CardContent>
          </Card>
        </div>
      </div>
    </div>
  )
}
