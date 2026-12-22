import { useQuery, useQueryClient } from "@tanstack/react-query"
import { Link } from "@tanstack/react-router"
import {
  ChevronLeft,
  ChevronRight,
  ExternalLink,
  Loader2,
  Play,
  Search,
} from "lucide-react"
import { useEffect, useRef, useState } from "react"
import {
  type CollectionRunPublic,
  type CollectorLivePublic,
  CollectorService,
  type OpenTenderCategorySummary,
  type OpenTenderItem,
  type OpenTendersPublic,
} from "@/client"
import { client } from "@/client/client.gen"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card"
import { Input } from "@/components/ui/input"
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table"
import { useI18n } from "@/lib/i18n"
import { getDaysLeftBadge, mergeLiveTenders } from "./liveTendersHelpers"

interface OpenNoticesSectionProps {
  noticeType: "tender" | "consultation"
  title: string
  description: string
  activeProfileId: string | null
  isRunningGlobal: boolean
  isRunningThisType: boolean
  canCollect: boolean
  collectorEnabled: boolean
  latestRun: CollectionRunPublic | null
  onTriggerCollect: () => void
  isTriggering: boolean
  formatTunisDateTime: (value?: string | null) => string
}

export function OpenNoticesSection({
  noticeType,
  title,
  description,
  activeProfileId,
  isRunningGlobal,
  isRunningThisType,
  canCollect,
  collectorEnabled,
  latestRun,
  onTriggerCollect,
  isTriggering,
  formatTunisDateTime,
}: OpenNoticesSectionProps) {
  const { t } = useI18n()
  const queryClient = useQueryClient()

  const [selectedCategory, setSelectedCategory] = useState<string>("all")
  const [searchInput, setSearchInput] = useState("")
  const [searchTerm, setSearchTerm] = useState("")
  const [onlyNew, setOnlyNew] = useState(false)
  const [openPage, setOpenPage] = useState(1)
  const openPageSize = 20

  const [liveItems, setLiveItems] = useState<OpenTenderItem[]>([])
  const [highlightedIds, setHighlightedIds] = useState<Set<string>>(new Set())
  const [liveCounts, setLiveCounts] = useState<{
    totalOpen: number
    uncategorizedCount: number
    categories: OpenTenderCategorySummary[]
  } | null>(null)
  const liveCursorRef = useRef<string | null>(null)
  const wasRunningRef = useRef(false)

  const queryKeyPrefix =
    noticeType === "consultation"
      ? "collector-open-consultations"
      : "collector-open-tenders"

  const {
    data: openData,
    isLoading,
    isError,
  } = useQuery<OpenTendersPublic>({
    queryKey: [
      queryKeyPrefix,
      selectedCategory,
      searchTerm,
      onlyNew,
      openPage,
      openPageSize,
      activeProfileId,
    ],
    queryFn: async () => {
      const queryParams = {
        category: selectedCategory !== "all" ? selectedCategory : undefined,
        search: searchTerm || undefined,
        only_new: onlyNew || undefined,
        profile_id: activeProfileId ?? undefined,
        page: openPage,
        page_size: openPageSize,
      }
      const response =
        noticeType === "consultation"
          ? await client.get<OpenTendersPublic>({
              security: [{ scheme: "bearer", type: "http" }],
              url: "/api/v1/collector/consultations/open",
              query: queryParams,
            })
          : await CollectorService.listOpenTunepsTenders({
              query: queryParams,
            })
      return response.data as OpenTendersPublic
    },
  })

  useEffect(() => {
    if (isRunningThisType) {
      if (!wasRunningRef.current) {
        liveCursorRef.current = new Date().toISOString()
        setLiveItems([])
        setLiveCounts(null)
      }
      wasRunningRef.current = true
    } else if (wasRunningRef.current) {
      wasRunningRef.current = false
      queryClient.invalidateQueries({ queryKey: [queryKeyPrefix] })
    }
  }, [isRunningThisType, queryClient, queryKeyPrefix])

  useEffect(() => {
    if (!isRunningThisType) return
    const timer = window.setInterval(async () => {
      const since = liveCursorRef.current ?? new Date().toISOString()
      try {
        const res =
          noticeType === "consultation"
            ? await client.get<CollectorLivePublic>({
                security: [{ scheme: "bearer", type: "http" }],
                url: "/api/v1/collector/consultations/live",
                query: { since },
              })
            : await CollectorService.getCollectorLiveUpdates({
                query: { since },
              })
        const liveData = res.data as CollectorLivePublic
        const incoming = liveData.items ?? []
        if (incoming.length > 0) {
          liveCursorRef.current = liveData.server_time
          setLiveItems(
            (prev) => mergeLiveTenders(prev, incoming, selectedCategory).items,
          )
          setHighlightedIds((prev) => {
            const next = new Set(prev)
            for (const item of incoming) {
              next.add(item.id)
            }
            return next
          })
          window.setTimeout(() => {
            setHighlightedIds((prev) => {
              const next = new Set(prev)
              for (const item of incoming) {
                next.delete(item.id)
              }
              return next
            })
          }, 4000)
          queryClient.invalidateQueries({ queryKey: [queryKeyPrefix] })
        }
      } catch {
        // Non-fatal polling error
      }
    }, 3000)
    return () => window.clearInterval(timer)
  }, [
    isRunningThisType,
    noticeType,
    queryClient,
    queryKeyPrefix,
    selectedCategory,
  ])

  const baseItems = openData?.data ?? []
  const displayedItems = mergeLiveTenders(
    baseItems,
    liveItems,
    selectedCategory,
  ).items
  const totalOpen = liveCounts?.totalOpen ?? openData?.total_open ?? 0
  const uncategorizedCount =
    liveCounts?.uncategorizedCount ?? openData?.uncategorized_count ?? 0
  const categories = liveCounts?.categories ?? openData?.categories ?? []
  const totalFiltered = openData?.count ?? displayedItems.length
  const totalPages = Math.max(1, Math.ceil(totalFiltered / openPageSize))

  return (
    <Card>
      <CardHeader className="pb-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <CardTitle className="flex items-center gap-2 text-lg">
              {title}
              <Badge variant="secondary">{totalOpen}</Badge>
              {isRunningThisType && (
                <Badge variant="default" className="gap-1">
                  <Loader2 className="h-3 w-3 animate-spin" />
                  {t.collector.runningLabel}
                </Badge>
              )}
            </CardTitle>
            <CardDescription>
              {description}
              {latestRun?.finished_at && (
                <span className="ml-2 text-xs">
                  • {t.collector.lastSuccessPrefix}{" "}
                  {formatTunisDateTime(latestRun.finished_at)}
                </span>
              )}
            </CardDescription>
          </div>
          <Button
            size="sm"
            variant="outline"
            disabled={
              !canCollect ||
              !collectorEnabled ||
              isRunningGlobal ||
              isTriggering
            }
            onClick={onTriggerCollect}
            className="gap-1.5"
          >
            {isRunningThisType || isTriggering ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
            ) : (
              <Play className="h-3.5 w-3.5" />
            )}
            {t.collector.triggerButton}
          </Button>
        </div>

        {/* Category tabs */}
        <div className="flex flex-wrap gap-1.5 pt-2">
          <Button
            size="sm"
            variant={selectedCategory === "all" ? "default" : "outline"}
            onClick={() => {
              setSelectedCategory("all")
              setOpenPage(1)
            }}
          >
            {t.collector.allCategoriesTab} ({totalOpen})
          </Button>
          {categories.map((cat) => (
            <Button
              key={cat.code}
              size="sm"
              variant={selectedCategory === cat.code ? "default" : "outline"}
              onClick={() => {
                setSelectedCategory(cat.code)
                setOpenPage(1)
              }}
            >
              {cat.code} ({cat.count})
            </Button>
          ))}
          <Button
            size="sm"
            variant={
              selectedCategory === "uncategorized" ? "default" : "outline"
            }
            onClick={() => {
              setSelectedCategory("uncategorized")
              setOpenPage(1)
            }}
          >
            {t.collector.uncategorizedTab} ({uncategorizedCount})
          </Button>
        </div>

        {/* Search & Only New */}
        <div className="flex flex-wrap items-center gap-2 pt-2">
          <form
            className="flex flex-1 items-center gap-2 min-w-[220px]"
            onSubmit={(e) => {
              e.preventDefault()
              setSearchTerm(searchInput.trim())
              setOpenPage(1)
            }}
          >
            <div className="relative flex-1">
              <Search className="absolute left-2.5 top-2.5 h-4 w-4 text-muted-foreground" />
              <Input
                value={searchInput}
                onChange={(e) => setSearchInput(e.target.value)}
                placeholder={t.collector.searchPlaceholder}
                className="pl-8 h-9"
              />
            </div>
            <Button type="submit" size="sm" variant="secondary">
              Rechercher
            </Button>
          </form>
          <Button
            size="sm"
            variant={onlyNew ? "default" : "outline"}
            onClick={() => {
              setOnlyNew((prev) => !prev)
              setOpenPage(1)
            }}
          >
            Nouveaux uniquement
          </Button>
        </div>
      </CardHeader>

      <CardContent>
        {isLoading ? (
          <div className="flex items-center justify-center py-8 text-muted-foreground gap-2">
            <Loader2 className="h-4 w-4 animate-spin" />
            Chargement...
          </div>
        ) : isError ? (
          <div className="py-8 text-center text-destructive text-sm">
            {t.collector.runFailedFallback}
          </div>
        ) : displayedItems.length === 0 ? (
          <div className="py-8 text-center text-muted-foreground text-sm">
            Aucune annonce ouverte dans cette catégorie
          </div>
        ) : (
          <>
            <div className="rounded-md border overflow-x-auto">
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>Référence</TableHead>
                    <TableHead>Titre</TableHead>
                    <TableHead>Acheteur</TableHead>
                    <TableHead>Date limite</TableHead>
                    <TableHead>Jours restants</TableHead>
                    <TableHead>Catégorie</TableHead>
                    <TableHead className="text-right">Actions</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {displayedItems.map((item) => {
                    const isHighlighted = highlightedIds.has(item.id)
                    const badge = getDaysLeftBadge(item.days_left)
                    return (
                      <TableRow
                        key={item.id}
                        className={
                          isHighlighted
                            ? "bg-emerald-50/70 dark:bg-emerald-950/30 transition-colors"
                            : undefined
                        }
                      >
                        <TableCell className="font-mono text-xs whitespace-nowrap">
                          <div className="flex items-center gap-1.5">
                            <span>{item.reference_number}</span>
                            {item.is_new && (
                              <Badge
                                variant="default"
                                className="text-[10px] px-1.5 py-0"
                              >
                                Nouveau
                              </Badge>
                            )}
                            {item.is_modified && (
                              <Badge
                                variant="secondary"
                                className="text-[10px] px-1.5 py-0"
                              >
                                Modifié
                              </Badge>
                            )}
                          </div>
                        </TableCell>
                        <TableCell className="max-w-[340px]">
                          <div className="line-clamp-2 font-medium text-sm">
                            {item.title}
                          </div>
                        </TableCell>
                        <TableCell className="max-w-[200px] text-xs text-muted-foreground">
                          <div className="line-clamp-2">
                            {item.public_buyer}
                          </div>
                        </TableCell>
                        <TableCell className="text-xs whitespace-nowrap">
                          {formatTunisDateTime(item.submission_deadline)}
                        </TableCell>
                        <TableCell className="whitespace-nowrap">
                          {badge ? (
                            <Badge
                              variant="outline"
                              className={badge.className}
                            >
                              {badge.label}
                            </Badge>
                          ) : (
                            "—"
                          )}
                        </TableCell>
                        <TableCell>
                          <div className="flex flex-wrap gap-1">
                            {(item.categories ?? []).length > 0 ? (
                              (item.categories ?? []).map((cat) => (
                                <Badge
                                  key={cat.id}
                                  variant="outline"
                                  className="text-[11px]"
                                >
                                  {cat.code}
                                </Badge>
                              ))
                            ) : (
                              <span className="text-xs text-muted-foreground">
                                {t.collector.uncategorizedTab}
                              </span>
                            )}
                          </div>
                        </TableCell>
                        <TableCell className="text-right whitespace-nowrap">
                          <div className="flex items-center justify-end gap-1">
                            {item.source_url && (
                              <Button
                                size="icon"
                                variant="ghost"
                                asChild
                                title="TUNEPS"
                              >
                                <a
                                  href={item.source_url}
                                  target="_blank"
                                  rel="noreferrer"
                                >
                                  <ExternalLink className="h-3.5 w-3.5" />
                                </a>
                              </Button>
                            )}
                            <Button size="sm" variant="outline" asChild>
                              <Link
                                to="/tenders/$tenderId"
                                params={{ tenderId: item.id }}
                              >
                                Voir la fiche
                              </Link>
                            </Button>
                          </div>
                        </TableCell>
                      </TableRow>
                    )
                  })}
                </TableBody>
              </Table>
            </div>

            {totalPages > 1 && (
              <div className="flex items-center justify-between pt-3 text-xs text-muted-foreground">
                <span>
                  {openPage} / {totalPages}
                </span>
                <div className="flex items-center gap-1">
                  <Button
                    size="sm"
                    variant="outline"
                    disabled={openPage <= 1}
                    onClick={() => setOpenPage((p) => Math.max(1, p - 1))}
                  >
                    <ChevronLeft className="h-3.5 w-3.5" />
                  </Button>
                  <Button
                    size="sm"
                    variant="outline"
                    disabled={openPage >= totalPages}
                    onClick={() =>
                      setOpenPage((p) => Math.min(totalPages, p + 1))
                    }
                  >
                    <ChevronRight className="h-3.5 w-3.5" />
                  </Button>
                </div>
              </div>
            )}
          </>
        )}
      </CardContent>
    </Card>
  )
}
