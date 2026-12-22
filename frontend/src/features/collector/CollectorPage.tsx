import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { Link } from "@tanstack/react-router"
import {
  AlertTriangle,
  CheckCircle2,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  ExternalLink,
  Eye,
  Info,
  Pencil,
  Plus,
  RefreshCw,
  Search,
  X,
} from "lucide-react"
import { useEffect, useRef, useState } from "react"

import {
  type CollectionRunPublic,
  CollectionRunsService,
  type CollectionRunTendersPublic,
  CollectorService,
  type CollectorStatusPublic,
  type OpenTenderCategorySummary,
  type OpenTenderItem,
  type OpenTendersPublic,
  type SearchProfilePublic,
  SearchProfilesService,
} from "@/client"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { Checkbox } from "@/components/ui/checkbox"
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"
import { Skeleton } from "@/components/ui/skeleton"
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table"
import useAuth from "@/hooks/useAuth"
import useCustomToast from "@/hooks/useCustomToast"
import { useI18n } from "@/lib/i18n"
import { buildCollectorBanners } from "./collectorBanners"
import {
  applyLiveCounts,
  getDaysLeftBadge,
  mergeLiveTenders,
} from "./liveTendersHelpers"
import { client } from "@/client/client.gen"
import { OpenNoticesSection } from "./OpenNoticesSection"
import { SearchProfileDialog } from "./SearchProfileDialog"

const ALLOWED_TRIGGER_ROLES = new Set(["administrator", "commercial_manager"])

function formatRelativeTime(isoDate: string, locale: string): string {
  const diffSeconds = Math.round(
    (new Date(isoDate).getTime() - Date.now()) / 1000,
  )
  const rtf = new Intl.RelativeTimeFormat(locale, { numeric: "auto" })
  const abs = Math.abs(diffSeconds)
  if (abs < 60) return rtf.format(diffSeconds, "second")
  const diffMin = Math.round(diffSeconds / 60)
  if (Math.abs(diffMin) < 60) return rtf.format(diffMin, "minute")
  const diffHours = Math.round(diffMin / 60)
  if (Math.abs(diffHours) < 24) return rtf.format(diffHours, "hour")
  const diffDays = Math.round(diffHours / 24)
  return rtf.format(diffDays, "day")
}

function formatDuration(startedAt: string, finishedAt?: string | null): string {
  if (!finishedAt) return "—"
  const ms = Math.max(
    0,
    new Date(finishedAt).getTime() - new Date(startedAt).getTime(),
  )
  const sec = Math.round(ms / 1000)
  if (sec < 60) return `${sec}s`
  const min = Math.floor(sec / 60)
  const rem = sec % 60
  return `${min}m ${rem}s`
}

function formatTunisDeadline(
  isoDate: string | null | undefined,
  locale: string,
): string {
  if (!isoDate) return "—"
  return new Date(isoDate).toLocaleString(locale, {
    timeZone: "Africa/Tunis",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  })
}

function statusBadgeClass(status: string): string {
  switch (status) {
    case "success":
      return "bg-emerald-500/15 text-emerald-700 dark:text-emerald-300 border-emerald-500/30"
    case "partial":
      return "bg-amber-500/15 text-amber-700 dark:text-amber-300 border-amber-500/30"
    case "blocked":
    case "failed":
      return "bg-red-500/15 text-red-700 dark:text-red-300 border-red-500/30"
    default:
      return "bg-blue-500/15 text-blue-700 dark:text-blue-300 border-blue-500/30"
  }
}

export function CollectorPage() {
  const { user: currentUser } = useAuth()
  const { t, locale } = useI18n()
  const { showErrorToast, showSuccessToast } = useCustomToast()
  const queryClient = useQueryClient()

  const [selectedRun, setSelectedRun] = useState<CollectionRunPublic | null>(
    null,
  )
  const [runTendersPage, setRunTendersPage] = useState(1)
  const [triggerErrorMessage, setTriggerErrorMessage] = useState<string | null>(
    null,
  )
  const [selectedProfileId, setSelectedProfileId] = useState<string | null>(
    null,
  )
  const [profileDialogOpen, setProfileDialogOpen] = useState(false)
  const [editingProfile, setEditingProfile] =
    useState<SearchProfilePublic | null>(null)
  const [previewResult, setPreviewResult] =
    useState<CollectionRunPublic | null>(null)
  const [resetDialogOpen, setResetDialogOpen] = useState(false)

  // Open tenders by category state
  const [selectedCategory, setSelectedCategory] = useState<string>("all")
  const [searchInput, setSearchInput] = useState("")
  const [searchTerm, setSearchTerm] = useState("")
  const [onlyNew, setOnlyNew] = useState(false)
  const [openPage, setOpenPage] = useState(1)
  const openPageSize = 20

  // Live updates state
  const [liveItems, setLiveItems] = useState<OpenTenderItem[]>([])
  const [highlightedIds, setHighlightedIds] = useState<Set<string>>(new Set())
  const [liveCounts, setLiveCounts] = useState<{
    totalOpen: number
    uncategorizedCount: number
    categories: OpenTenderCategorySummary[]
  } | null>(null)
  const liveCursorRef = useRef<string | null>(null)
  const wasRunningRef = useRef(false)

  // Collapsible sections (closed by default)
  const [profilesOpen, setProfilesOpen] = useState(false)
  const [watermarkOpen, setWatermarkOpen] = useState(false)
  const [historyOpen, setHistoryOpen] = useState(false)

  const runTendersPageSize = 10

  const roleName =
    (currentUser as { role?: { name?: string } } | undefined)?.role?.name ?? ""
  const canTrigger = Boolean(
    currentUser?.is_superuser || ALLOWED_TRIGGER_ROLES.has(roleName),
  )
  const isAdmin = Boolean(
    currentUser?.is_superuser || roleName === "administrator",
  )

  const { data: profiles = [] } = useQuery<SearchProfilePublic[]>({
    queryKey: ["search-profiles"],
    queryFn: async () => {
      const response = await SearchProfilesService.profilesListSearchProfiles()
      return response.data
    },
  })

  const activeProfile =
    profiles.find((p) => p.id === selectedProfileId) ??
    profiles.find((p) => p.is_default) ??
    profiles[0] ??
    null

  const { data: statusData, isLoading: isLoadingStatus } =
    useQuery<CollectorStatusPublic>({
      queryKey: ["collector-status", activeProfile?.id ?? null],
      queryFn: async () => {
        const response = await CollectorService.getCollectorStatus({
          query: {
            search_profile_id: activeProfile?.id ?? undefined,
          },
        })
        return response.data
      },
      refetchInterval: (query) => (query.state.data?.is_running ? 3000 : false),
    })

  const {
    data: openTendersData,
    isLoading: isLoadingOpenTenders,
    isError: isErrorOpenTenders,
  } = useQuery<OpenTendersPublic>({
    queryKey: [
      "collector-open-tenders",
      selectedCategory,
      searchTerm,
      onlyNew,
      openPage,
      openPageSize,
      activeProfile?.id ?? null,
    ],
    queryFn: async () => {
      const response = await CollectorService.listOpenTunepsTenders({
        query: {
          category: selectedCategory !== "all" ? selectedCategory : undefined,
          search: searchTerm || undefined,
          only_new: onlyNew,
          profile_id: activeProfile?.id ?? undefined,
          page: openPage,
          page_size: openPageSize,
        },
      })
      return response.data
    },
  })

  // Sync query data into liveItems / liveCounts
  useEffect(() => {
    if (!openTendersData) return
    setLiveItems(openTendersData.data)
    setLiveCounts({
      totalOpen: openTendersData.total_open,
      uncategorizedCount: openTendersData.uncategorized_count,
      categories: openTendersData.categories,
    })
  }, [openTendersData])

  // Poll /collector/live every 3s while running
  const isRunning = Boolean(statusData?.is_running)
  useEffect(() => {
    if (!isRunning) {
      if (wasRunningRef.current) {
        wasRunningRef.current = false
        queryClient.invalidateQueries({ queryKey: ["collector-open-tenders"] })
        queryClient.invalidateQueries({ queryKey: ["tenders"] })
        queryClient.invalidateQueries({ queryKey: ["dashboard-summary"] })
      }
      return
    }
    wasRunningRef.current = true
    if (!liveCursorRef.current) {
      liveCursorRef.current =
        statusData?.latest_run?.id ?? new Date().toISOString()
    }

    const intervalId = window.setInterval(async () => {
      const since = liveCursorRef.current
      if (!since) return
      try {
        const res = await CollectorService.getCollectorLiveUpdates({
          query: { since },
        })
        const incoming = res.data.items ?? []
        if (res.data.server_time) {
          liveCursorRef.current = res.data.server_time
        }
        if (incoming.length > 0) {
          setLiveItems((prev) => {
            const { items, insertedIds } = mergeLiveTenders(
              prev,
              incoming,
              selectedCategory,
            )
            if (insertedIds.length > 0) {
              setHighlightedIds((old) => {
                const next = new Set(old)
                for (const id of insertedIds) next.add(id)
                return next
              })
              const newlyAdded = incoming.filter((i) =>
                insertedIds.includes(i.id),
              )
              setLiveCounts((prevCounts) =>
                prevCounts
                  ? applyLiveCounts(prevCounts, newlyAdded)
                  : prevCounts,
              )
            }
            return items
          })
        }
      } catch {
        // Ignore transient polling errors
      }
    }, 3000)

    return () => {
      window.clearInterval(intervalId)
    }
  }, [isRunning, selectedCategory, statusData?.latest_run?.id, queryClient])

  const resetWatermarkMutation = useMutation({
    mutationFn: async () => {
      const response = await CollectorService.resetCollectorWatermark({
        query: {
          search_profile_id: activeProfile?.id ?? undefined,
        },
      })
      return response.data
    },
    onSuccess: () => {
      showSuccessToast(t.collector.resetWatermarkSuccess)
      setResetDialogOpen(false)
      queryClient.invalidateQueries({ queryKey: ["collector-status"] })
    },
    onError: (err: unknown) => {
      const detail =
        (err as { body?: { detail?: string } })?.body?.detail ??
        (err instanceof Error ? err.message : t.collector.runFailedFallback)
      showErrorToast(detail)
    },
  })

  const previewMutation = useMutation<CollectionRunPublic>({
    mutationFn: async () => {
      const response = await CollectionRunsService.runsTriggerTunepsCollection({
        query: {
          search_profile_id: activeProfile?.id ?? undefined,
          dry_run: true,
        },
      })
      return response.data
    },
    onSuccess: (res) => {
      setPreviewResult(res)
    },
    onError: (err: unknown) => {
      const detail =
        (err as { body?: { detail?: string } })?.body?.detail ??
        (err instanceof Error ? err.message : t.collector.runFailedFallback)
      showErrorToast(detail)
    },
  })

  const triggerMutation = useMutation<CollectionRunPublic>({
    mutationFn: async () => {
      const response = await CollectionRunsService.runsTriggerTunepsCollection({
        query: {
          search_profile_id: activeProfile?.id ?? undefined,
        },
      })
      return response.data
    },
    onMutate: () => {
      setTriggerErrorMessage(null)
    },
    onSuccess: (createdRun) => {
      liveCursorRef.current = createdRun.id
      queryClient.invalidateQueries({ queryKey: ["collector-status"] })
    },
    onError: (err: unknown) => {
      const detail =
        (err as { body?: { detail?: string } })?.body?.detail ??
        (err instanceof Error ? err.message : t.collector.runFailedFallback)
      setTriggerErrorMessage(detail)
      showErrorToast(detail)
      queryClient.invalidateQueries({ queryKey: ["collector-status"] })
    },
  })

  const triggerConsultationsMutation = useMutation<CollectionRunPublic>({
    mutationFn: async () => {
      const response = await client.post<CollectionRunPublic>({
        security: [{ scheme: "bearer", type: "http" }],
        url: "/api/v1/collection-runs/tuneps-consultations",
        query: {
          search_profile_id: activeProfile?.id ?? undefined,
        },
      })
      return response.data as CollectionRunPublic
    },
    onMutate: () => {
      setTriggerErrorMessage(null)
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["collector-status"] })
    },
    onError: (err: unknown) => {
      const detail =
        (err as { body?: { detail?: string } })?.body?.detail ??
        (err instanceof Error ? err.message : t.collector.runFailedFallback)
      setTriggerErrorMessage(detail)
      showErrorToast(detail)
      queryClient.invalidateQueries({ queryKey: ["collector-status"] })
    },
  })

  const triggerAllMutation = useMutation<CollectionRunPublic>({
    mutationFn: async () => {
      const response = await client.post<CollectionRunPublic>({
        security: [{ scheme: "bearer", type: "http" }],
        url: "/api/v1/collection-runs/tuneps-all",
        query: {
          search_profile_id: activeProfile?.id ?? undefined,
        },
      })
      return response.data as CollectionRunPublic
    },
    onMutate: () => {
      setTriggerErrorMessage(null)
    },
    onSuccess: (createdRun) => {
      liveCursorRef.current = createdRun.id
      queryClient.invalidateQueries({ queryKey: ["collector-status"] })
    },
    onError: (err: unknown) => {
      const detail =
        (err as { body?: { detail?: string } })?.body?.detail ??
        (err instanceof Error ? err.message : t.collector.runFailedFallback)
      setTriggerErrorMessage(detail)
      showErrorToast(detail)
      queryClient.invalidateQueries({ queryKey: ["collector-status"] })
    },
  })

  const {
    data: runTendersData,
    isLoading: isLoadingRunTenders,
    isError: isErrorRunTenders,
  } = useQuery<CollectionRunTendersPublic>({
    queryKey: [
      "collection-run-tenders",
      selectedRun?.id,
      runTendersPage,
      runTendersPageSize,
    ],
    enabled: Boolean(selectedRun?.id),
    queryFn: async () => {
      const response = await CollectionRunsService.runsListCollectionRunTenders(
        {
          path: { run_id: selectedRun!.id },
          query: { page: runTendersPage, page_size: runTendersPageSize },
        },
      )
      return response.data
    },
  })

  const runTendersTotal = runTendersData?.count ?? 0
  const runTendersTotalPages = Math.max(
    1,
    Math.ceil(runTendersTotal / runTendersPageSize),
  )

  const activeRun = statusData?.latest_run ?? triggerMutation.data ?? null
  const banners = buildCollectorBanners({
    statusData,
    activeRun,
    canTrigger,
    roleName,
    triggerErrorMessage,
    messages: t.collector,
  })
  const isDisabled =
    !canTrigger ||
    !statusData?.enabled ||
    isRunning ||
    triggerMutation.isPending

  const openTotalCount = openTendersData?.count ?? 0
  const openTotalPages = Math.max(1, Math.ceil(openTotalCount / openPageSize))

  return (
    <div className="space-y-5">
      {/* Compact top zone */}
      <div className="flex flex-col gap-3 rounded-lg border bg-card p-4">
        <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <h1 className="text-xl font-bold tracking-tight">
              {t.collector.title}
            </h1>
            <p className="text-xs text-muted-foreground">
              {statusData?.last_success_at
                ? `${t.collector.lastSuccessPrefix} ${formatRelativeTime(
                    statusData.last_success_at,
                    locale,
                  )}`
                : t.collector.neverSucceeded}
              {activeRun && (
                <>
                  {" · "}
                  {t.collector.newSinceLastPrefix}{" "}
                  <strong>
                    {Array.isArray(activeRun.details?.new_since_last_run)
                      ? activeRun.details.new_since_last_run.length
                      : activeRun.tenders_created}
                  </strong>
                </>
              )}
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            {profiles.length > 0 && (
              <Select
                value={activeProfile?.id ?? ""}
                onValueChange={(val) => {
                  setSelectedProfileId(val)
                  setPreviewResult(null)
                }}
              >
                <SelectTrigger className="h-9 w-[190px] text-xs">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  {profiles.map((p) => (
                    <SelectItem key={p.id} value={p.id}>
                      {p.name}
                      {p.is_default ? " ★" : ""}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            )}
            <Button type="button" variant="outline" size="sm" asChild>
              <Link to="/tenders" search={{ source_name: "tuneps" }}>
                {t.collector.viewAllTuneps}
              </Link>
            </Button>
            <Button
              type="button"
              size="sm"
              disabled={
                isDisabled ||
                triggerAllMutation.isPending ||
                triggerConsultationsMutation.isPending
              }
              onClick={() => triggerAllMutation.mutate()}
            >
              <RefreshCw
                className={`mr-2 h-4 w-4 ${
                  triggerAllMutation.isPending || isRunning
                    ? "animate-spin"
                    : ""
                }`}
              />
              {triggerAllMutation.isPending || isRunning
                ? t.collector.runningLabel
                : "Tout rechercher"}
            </Button>
            <Button
              type="button"
              size="sm"
              variant="outline"
              disabled={
                isDisabled ||
                triggerAllMutation.isPending ||
                triggerConsultationsMutation.isPending
              }
              onClick={() => triggerMutation.mutate()}
            >
              <RefreshCw
                className={`mr-2 h-4 w-4 ${
                  triggerMutation.isPending || isRunning ? "animate-spin" : ""
                }`}
              />
              {triggerMutation.isPending || isRunning
                ? t.collector.runningLabel
                : t.collector.triggerButton}
            </Button>
          </div>
        </div>

        {/* Live progress indicator */}
        {isRunning && statusData?.progress && (
          <div className="flex flex-wrap items-center gap-3 rounded-md border border-blue-500/30 bg-blue-500/10 px-3 py-2 text-xs text-blue-800 dark:text-blue-200">
            <RefreshCw className="h-3.5 w-3.5 animate-spin" />
            <span className="font-medium">{t.collector.liveProgressLabel}</span>
            <span>
              {t.collector.foundLabel}:{" "}
              <strong>{statusData.progress.tenders_found}</strong>
            </span>
            <span>
              {t.collector.createdLabel}:{" "}
              <strong>{statusData.progress.tenders_created}</strong>
            </span>
            <span>
              {t.collector.updatedLabel}:{" "}
              <strong>{statusData.progress.tenders_updated}</strong>
            </span>
          </div>
        )}
      </div>

      {/* Banners */}
      {!isLoadingStatus && (
        <div className="space-y-2">
          {banners.disabledMessage && (
            <div className="flex items-center gap-2 rounded-md border border-slate-400/40 bg-slate-500/10 px-4 py-2.5 text-sm text-slate-700 dark:text-slate-300">
              <Info className="h-4 w-4 shrink-0" />
              <span>{banners.disabledMessage}</span>
            </div>
          )}
          {banners.blockedMessage && (
            <div className="flex items-center gap-2 rounded-md border border-red-500/40 bg-red-500/10 px-4 py-2.5 text-sm text-red-700 dark:text-red-300">
              <AlertTriangle className="h-4 w-4 shrink-0" />
              <span>{banners.blockedMessage}</span>
            </div>
          )}
          {banners.runErrorMessage && (
            <div
              role="alert"
              className="flex items-center gap-2 rounded-md border border-red-500/40 bg-red-500/10 px-4 py-2.5 text-sm text-red-700 dark:text-red-300"
            >
              <AlertTriangle className="h-4 w-4 shrink-0" />
              <span>{banners.runErrorMessage}</span>
            </div>
          )}
          {banners.insufficientRoleMessage && (
            <div className="flex items-center gap-2 rounded-md border border-amber-500/40 bg-amber-500/10 px-4 py-2.5 text-sm text-amber-800 dark:text-amber-200">
              <Info className="h-4 w-4 shrink-0" />
              <span>{banners.insufficientRoleMessage}</span>
            </div>
          )}
          {activeRun?.status === "partial" &&
            activeRun?.details?.reached_watermark === false && (
              <div className="flex items-center gap-2 rounded-md border border-amber-500/40 bg-amber-500/10 px-4 py-2.5 text-sm text-amber-800 dark:text-amber-200">
                <AlertTriangle className="h-4 w-4 shrink-0" />
                <span>
                  {activeRun.error_message ?? t.collector.incompleteRunWarning}
                </span>
              </div>
            )}
        </div>
      )}

      {/* Main Zone: Open Tenders by Category */}
      <Card>
        <CardHeader className="pb-3">
          <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
            <CardTitle className="text-base">
              {t.collector.openTendersTitle}
            </CardTitle>
            <div className="flex flex-wrap items-center gap-3">
              <div className="flex items-center gap-2">
                <Checkbox
                  id="only-new-filter"
                  checked={onlyNew}
                  onCheckedChange={(v) => {
                    setOnlyNew(Boolean(v))
                    setOpenPage(1)
                  }}
                />
                <Label htmlFor="only-new-filter" className="text-xs">
                  {t.collector.onlyNewFilter}
                </Label>
              </div>
              <form
                onSubmit={(e) => {
                  e.preventDefault()
                  setOpenPage(1)
                  setSearchTerm(searchInput.trim())
                }}
                className="flex items-center gap-1.5"
              >
                <div className="relative">
                  <Search className="text-muted-foreground absolute top-2.5 left-2.5 h-3.5 w-3.5" />
                  <Input
                    value={searchInput}
                    onChange={(e) => setSearchInput(e.target.value)}
                    placeholder={t.collector.searchPlaceholder}
                    className="h-8 w-56 pl-8 text-xs"
                  />
                </div>
                <Button
                  type="submit"
                  variant="secondary"
                  size="sm"
                  className="h-8"
                >
                  <Search className="h-3.5 w-3.5" />
                </Button>
              </form>
            </div>
          </div>

          {/* Category Tabs */}
          <div className="flex flex-wrap gap-1.5 pt-3">
            <Button
              type="button"
              size="sm"
              variant={selectedCategory === "all" ? "default" : "outline"}
              className="h-7 text-xs"
              onClick={() => {
                setSelectedCategory("all")
                setOpenPage(1)
              }}
            >
              {t.collector.allCategoriesTab} ({liveCounts?.totalOpen ?? 0})
            </Button>
            {(liveCounts?.categories ?? []).map((cat) => (
              <Button
                key={cat.id}
                type="button"
                size="sm"
                variant={selectedCategory === cat.code ? "default" : "outline"}
                className="h-7 text-xs"
                onClick={() => {
                  setSelectedCategory(cat.code)
                  setOpenPage(1)
                }}
              >
                {locale === "ar"
                  ? cat.name_ar
                  : locale === "en"
                    ? cat.name_en
                    : cat.name_fr}{" "}
                ({cat.count})
              </Button>
            ))}
            <Button
              type="button"
              size="sm"
              variant={
                selectedCategory === "uncategorized" ? "default" : "outline"
              }
              className="h-7 text-xs"
              onClick={() => {
                setSelectedCategory("uncategorized")
                setOpenPage(1)
              }}
            >
              {t.collector.uncategorizedTab} (
              {liveCounts?.uncategorizedCount ?? 0})
            </Button>
          </div>
        </CardHeader>

        <CardContent className="space-y-4">
          {isLoadingOpenTenders ? (
            <Skeleton className="h-40 w-full" />
          ) : isErrorOpenTenders ? (
            <div className="flex items-center gap-2 rounded-md border border-red-500/40 bg-red-500/10 px-4 py-3 text-sm text-red-700 dark:text-red-300">
              <AlertTriangle className="h-4 w-4 shrink-0" />
              <span>{t.collector.runTendersError}</span>
            </div>
          ) : liveItems.length === 0 ? (
            <p className="py-8 text-center text-sm text-muted-foreground">
              {t.collector.emptyCategoryTenders}
            </p>
          ) : (
            <>
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>{t.collector.colReference}</TableHead>
                    <TableHead>{t.collector.colTitle}</TableHead>
                    <TableHead>{t.collector.colBuyer}</TableHead>
                    <TableHead>{t.collector.colDeadline}</TableHead>
                    <TableHead>{t.collector.colDaysRemaining}</TableHead>
                    <TableHead>{t.collector.colChangeType}</TableHead>
                    <TableHead className="text-right">
                      {t.collector.colActions}
                    </TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {liveItems.map((item) => {
                    const daysBadge = getDaysLeftBadge(item.days_left)
                    const isHighlighted = highlightedIds.has(item.id)
                    return (
                      <TableRow
                        key={item.id}
                        className={
                          isHighlighted
                            ? "bg-emerald-500/10 transition-colors duration-700"
                            : ""
                        }
                      >
                        <TableCell className="font-mono text-xs">
                          {item.reference_number}
                        </TableCell>
                        <TableCell className="max-w-xs space-y-1">
                          <div className="truncate font-medium">
                            {item.title}
                          </div>
                          <div className="flex flex-wrap gap-1">
                            {(item.categories ?? []).map((cat) => (
                              <Badge
                                key={cat.id}
                                variant="secondary"
                                className="text-[10px]"
                              >
                                {locale === "ar"
                                  ? cat.name_ar
                                  : locale === "en"
                                    ? cat.name_en
                                    : cat.name_fr}
                              </Badge>
                            ))}
                          </div>
                        </TableCell>
                        <TableCell className="max-w-[180px] truncate text-xs text-muted-foreground">
                          {item.public_buyer}
                        </TableCell>
                        <TableCell className="text-xs">
                          {formatTunisDeadline(
                            item.submission_deadline,
                            locale,
                          )}
                        </TableCell>
                        <TableCell>
                          <Badge
                            variant="outline"
                            className={`font-mono text-xs ${daysBadge.className}`}
                          >
                            {daysBadge.label}
                          </Badge>
                        </TableCell>
                        <TableCell>
                          <div className="flex flex-wrap gap-1">
                            {item.is_new && (
                              <Badge
                                variant="outline"
                                className="border-emerald-500/40 bg-emerald-500/15 text-emerald-700 dark:text-emerald-300"
                              >
                                {t.collector.badgeNew}
                              </Badge>
                            )}
                            {item.is_modified && (
                              <Badge
                                variant="outline"
                                className="border-blue-500/40 bg-blue-500/15 text-blue-700 dark:text-blue-300"
                              >
                                {t.collector.badgeModified}
                              </Badge>
                            )}
                          </div>
                        </TableCell>
                        <TableCell className="text-right">
                          <div className="flex items-center justify-end gap-1.5">
                            {item.source_url && (
                              <Button
                                type="button"
                                variant="ghost"
                                size="sm"
                                asChild
                              >
                                <a
                                  href={item.source_url}
                                  target="_blank"
                                  rel="noopener noreferrer"
                                >
                                  <ExternalLink className="mr-1 h-3.5 w-3.5" />
                                  {t.collector.openSourceUrl}
                                </a>
                              </Button>
                            )}
                            <Button
                              type="button"
                              variant="outline"
                              size="sm"
                              asChild
                            >
                              <Link
                                to="/tenders/$tenderId"
                                params={{ tenderId: item.id }}
                              >
                                <Eye className="mr-1 h-3.5 w-3.5" />
                                {t.collector.viewTenderSheet}
                              </Link>
                            </Button>
                          </div>
                        </TableCell>
                      </TableRow>
                    )
                  })}
                </TableBody>
              </Table>

              {openTotalPages > 1 && (
                <div className="flex items-center justify-between pt-2 text-xs text-muted-foreground">
                  <span>
                    {openPage} / {openTotalPages} ({openTotalCount})
                  </span>
                  <div className="flex items-center gap-2">
                    <Button
                      type="button"
                      variant="outline"
                      size="sm"
                      disabled={openPage <= 1}
                      onClick={() => setOpenPage((p) => Math.max(1, p - 1))}
                    >
                      <ChevronLeft className="mr-1 h-3.5 w-3.5" />
                      {t.collector.prevPage}
                    </Button>
                    <Button
                      type="button"
                      variant="outline"
                      size="sm"
                      disabled={openPage >= openTotalPages}
                      onClick={() =>
                        setOpenPage((p) => Math.min(openTotalPages, p + 1))
                      }
                    >
                      {t.collector.nextPage}
                      <ChevronRight className="ml-1 h-3.5 w-3.5" />
                    </Button>
                  </div>
                </div>
              )}
            </>
          )}
        </CardContent>
      </Card>

      {/* Open Consultations by Category */}
      <OpenNoticesSection
        noticeType="consultation"
        title="Consultations ouvertes par catégorie"
        description="Consultations TUNEPS non expirées classées par catégorie ENERP"
        activeProfileId={activeProfile?.id ?? null}
        isRunningGlobal={
          isRunning ||
          triggerAllMutation.isPending ||
          triggerMutation.isPending ||
          triggerConsultationsMutation.isPending
        }
        isRunningThisType={
          isRunning &&
          statusData?.latest_run?.details?.notice_type === "consultation"
        }
        canCollect={canTrigger}
        collectorEnabled={Boolean(statusData?.enabled)}
        latestRun={
          statusData?.recent_runs?.find(
            (r) => r.details?.notice_type === "consultation",
          ) ?? null
        }
        onTriggerCollect={() => triggerConsultationsMutation.mutate()}
        isTriggering={triggerConsultationsMutation.isPending}
        formatTunisDateTime={(v) => formatTunisDeadline(v, locale)}
      />

      {/* Collapsible 1: Search Profiles */}
      <Card>
        <CardHeader
          className="cursor-pointer py-3"
          onClick={() => setProfilesOpen((v) => !v)}
        >
          <div className="flex items-center justify-between">
            <CardTitle className="text-sm font-medium">
              {t.collector.collapsibleProfiles}
            </CardTitle>
            <ChevronDown
              className={`h-4 w-4 transition-transform ${
                profilesOpen ? "rotate-180" : ""
              }`}
            />
          </div>
        </CardHeader>
        {profilesOpen && (
          <CardContent className="space-y-3 pt-0">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="text-xs text-muted-foreground">
                {activeProfile
                  ? (activeProfile.keywords_fr ?? []).join(", ") || "—"
                  : "—"}
              </span>
              <div className="flex flex-wrap items-center gap-2">
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  disabled={isDisabled || previewMutation.isPending}
                  onClick={() => previewMutation.mutate()}
                >
                  <Search className="mr-1.5 h-3.5 w-3.5" />
                  {previewMutation.isPending
                    ? t.collector.previewRunning
                    : t.collector.previewButton}
                </Button>
                {canTrigger && activeProfile && (
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    onClick={() => {
                      setEditingProfile(activeProfile)
                      setProfileDialogOpen(true)
                    }}
                  >
                    <Pencil className="mr-1.5 h-3.5 w-3.5" />
                    {t.collector.editProfile}
                  </Button>
                )}
                {canTrigger && (
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    onClick={() => {
                      setEditingProfile(null)
                      setProfileDialogOpen(true)
                    }}
                  >
                    <Plus className="mr-1.5 h-3.5 w-3.5" />
                    {t.collector.newProfile}
                  </Button>
                )}
              </div>
            </div>
            {previewResult && (
              <div className="flex items-center gap-2 rounded-md border border-blue-500/40 bg-blue-500/10 px-3 py-2 text-xs text-blue-800 dark:text-blue-200">
                <Info className="h-3.5 w-3.5 shrink-0" />
                <span>
                  {t.collector.previewResultPrefix}{" "}
                  <strong>{previewResult.tenders_found}</strong>{" "}
                  {t.collector.previewFilteredSuffix}
                </span>
              </div>
            )}
          </CardContent>
        )}
      </Card>

      {/* Collapsible 2: Watermark */}
      <Card>
        <CardHeader
          className="cursor-pointer py-3"
          onClick={() => setWatermarkOpen((v) => !v)}
        >
          <div className="flex items-center justify-between">
            <CardTitle className="text-sm font-medium">
              {t.collector.collapsibleWatermark}
            </CardTitle>
            <ChevronDown
              className={`h-4 w-4 transition-transform ${
                watermarkOpen ? "rotate-180" : ""
              }`}
            />
          </div>
        </CardHeader>
        {watermarkOpen && (
          <CardContent className="flex flex-col gap-2 pt-0 sm:flex-row sm:items-center sm:justify-between">
            <div className="flex items-center gap-2 text-xs text-muted-foreground">
              <CheckCircle2 className="h-4 w-4 text-emerald-600" />
              <span>
                {t.collector.watermarkPrefix}{" "}
                <span className="font-mono">
                  {statusData?.watermark
                    ? new Date(statusData.watermark).toLocaleString(locale)
                    : t.collector.watermarkNone}
                </span>
              </span>
            </div>
            {isAdmin && (
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() => setResetDialogOpen(true)}
              >
                {t.collector.resetWatermarkButton}
              </Button>
            )}
          </CardContent>
        )}
      </Card>

      {/* Collapsible 3: History of last 20 runs */}
      <Card>
        <CardHeader
          className="cursor-pointer py-3"
          onClick={() => setHistoryOpen((v) => !v)}
        >
          <div className="flex items-center justify-between">
            <CardTitle className="text-sm font-medium">
              {t.collector.collapsibleHistory}
            </CardTitle>
            <ChevronDown
              className={`h-4 w-4 transition-transform ${
                historyOpen ? "rotate-180" : ""
              }`}
            />
          </div>
        </CardHeader>
        {historyOpen && (
          <CardContent className="pt-0">
            {(statusData?.recent_runs ?? []).length === 0 ? (
              <p className="text-sm text-muted-foreground">
                {t.collector.noRuns}
              </p>
            ) : (
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>{t.collector.colDate}</TableHead>
                    <TableHead>{t.collector.colStatus}</TableHead>
                    <TableHead>{t.collector.colDuration}</TableHead>
                    <TableHead>{t.collector.colFound}</TableHead>
                    <TableHead>{t.collector.colCreated}</TableHead>
                    <TableHead>{t.collector.colUpdated}</TableHead>
                    <TableHead>{t.collector.colSkipped}</TableHead>
                    <TableHead>{t.collector.colMessage}</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {(statusData?.recent_runs ?? []).map((run) => (
                    <TableRow
                      key={run.id}
                      className={`cursor-pointer transition-colors hover:bg-muted/50 ${
                        selectedRun?.id === run.id ? "bg-muted/70" : ""
                      }`}
                      onClick={() => {
                        setSelectedRun(run)
                        setRunTendersPage(1)
                      }}
                    >
                      <TableCell className="text-xs">
                        {new Date(run.started_at).toLocaleString(locale)}
                      </TableCell>
                      <TableCell>
                        <Badge
                          variant="outline"
                          className={statusBadgeClass(run.status)}
                        >
                          {run.status}
                        </Badge>
                      </TableCell>
                      <TableCell className="font-mono text-xs">
                        {formatDuration(run.started_at, run.finished_at)}
                      </TableCell>
                      <TableCell>{run.tenders_found}</TableCell>
                      <TableCell>{run.tenders_created}</TableCell>
                      <TableCell>{run.tenders_updated}</TableCell>
                      <TableCell>{run.tenders_skipped}</TableCell>
                      <TableCell className="max-w-xs truncate text-xs text-muted-foreground">
                        {run.error_message ??
                          (typeof run.details?.stop_reason === "string"
                            ? run.details.stop_reason
                            : "—")}
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            )}
          </CardContent>
        )}
      </Card>

      {selectedRun && (
        <Card>
          <CardHeader className="flex flex-row items-start justify-between gap-4">
            <div>
              <CardTitle className="text-base">
                {t.collector.runTendersTitle} —{" "}
                {new Date(selectedRun.started_at).toLocaleString(locale)}
              </CardTitle>
              <p className="text-xs text-muted-foreground">
                {t.collector.runTendersSubtitle}
              </p>
            </div>
            <Button
              type="button"
              variant="ghost"
              size="sm"
              onClick={() => setSelectedRun(null)}
              aria-label={t.collector.closePanel}
            >
              <X className="h-4 w-4" />
            </Button>
          </CardHeader>
          <CardContent className="space-y-4">
            {isLoadingRunTenders ? (
              <Skeleton className="h-32 w-full" />
            ) : isErrorRunTenders ? (
              <div className="flex items-center gap-2 rounded-md border border-red-500/40 bg-red-500/10 px-4 py-3 text-sm text-red-700 dark:text-red-300">
                <AlertTriangle className="h-4 w-4 shrink-0" />
                <span>{t.collector.runTendersError}</span>
              </div>
            ) : (runTendersData?.data ?? []).length === 0 ? (
              <p className="text-sm text-muted-foreground">
                {t.collector.runTendersEmpty}
              </p>
            ) : (
              <>
                <Table>
                  <TableHeader>
                    <TableRow>
                      <TableHead>{t.collector.colReference}</TableHead>
                      <TableHead>{t.collector.colTitle}</TableHead>
                      <TableHead>{t.collector.colBuyer}</TableHead>
                      <TableHead>{t.collector.colDeadline}</TableHead>
                      <TableHead>{t.collector.colChangeType}</TableHead>
                      <TableHead className="text-right">
                        {t.collector.colActions}
                      </TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {(runTendersData?.data ?? []).map((item) => (
                      <TableRow key={item.id}>
                        <TableCell className="font-mono text-xs">
                          {item.reference_number}
                        </TableCell>
                        <TableCell className="max-w-xs truncate font-medium">
                          {item.title}
                        </TableCell>
                        <TableCell className="max-w-[200px] truncate text-xs text-muted-foreground">
                          {item.public_buyer}
                        </TableCell>
                        <TableCell className="text-xs">
                          {formatTunisDeadline(
                            item.submission_deadline,
                            locale,
                          )}
                        </TableCell>
                        <TableCell>
                          <Badge
                            variant="outline"
                            className={
                              item.change_type === "created"
                                ? "border-emerald-500/30 bg-emerald-500/15 text-emerald-700 dark:text-emerald-300"
                                : "border-blue-500/30 bg-blue-500/15 text-blue-700 dark:text-blue-300"
                            }
                          >
                            {item.change_type === "created"
                              ? t.collector.badgeNew
                              : t.collector.badgeUpdated}
                          </Badge>
                        </TableCell>
                        <TableCell className="text-right">
                          <Button
                            type="button"
                            variant="outline"
                            size="sm"
                            asChild
                          >
                            <Link
                              to="/tenders/$tenderId"
                              params={{ tenderId: item.id }}
                            >
                              <Eye className="mr-1 h-3.5 w-3.5" />
                              {t.collector.viewTenderSheet}
                            </Link>
                          </Button>
                        </TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>

                {runTendersTotalPages > 1 && (
                  <div className="flex items-center justify-between pt-2 text-xs text-muted-foreground">
                    <span>
                      {runTendersPage} / {runTendersTotalPages} (
                      {runTendersTotal})
                    </span>
                    <div className="flex items-center gap-2">
                      <Button
                        type="button"
                        variant="outline"
                        size="sm"
                        disabled={runTendersPage <= 1}
                        onClick={() =>
                          setRunTendersPage((prev) => Math.max(1, prev - 1))
                        }
                      >
                        <ChevronLeft className="mr-1 h-3.5 w-3.5" />
                        {t.collector.prevPage}
                      </Button>
                      <Button
                        type="button"
                        variant="outline"
                        size="sm"
                        disabled={runTendersPage >= runTendersTotalPages}
                        onClick={() =>
                          setRunTendersPage((prev) =>
                            Math.min(runTendersTotalPages, prev + 1),
                          )
                        }
                      >
                        {t.collector.nextPage}
                        <ChevronRight className="ml-1 h-3.5 w-3.5" />
                      </Button>
                    </div>
                  </div>
                )}
              </>
            )}
          </CardContent>
        </Card>
      )}

      <SearchProfileDialog
        open={profileDialogOpen}
        onOpenChange={setProfileDialogOpen}
        profile={editingProfile}
        onSaved={(saved) => {
          setSelectedProfileId(saved.id)
          setPreviewResult(null)
        }}
      />

      <Dialog open={resetDialogOpen} onOpenChange={setResetDialogOpen}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>{t.collector.resetWatermarkConfirmTitle}</DialogTitle>
            <DialogDescription>
              {t.collector.resetWatermarkConfirmDesc}
            </DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button
              type="button"
              variant="outline"
              onClick={() => setResetDialogOpen(false)}
            >
              {t.collector.profileCancel}
            </Button>
            <Button
              type="button"
              variant="destructive"
              disabled={resetWatermarkMutation.isPending}
              onClick={() => resetWatermarkMutation.mutate()}
            >
              {t.collector.resetWatermarkConfirmAction}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  )
}
