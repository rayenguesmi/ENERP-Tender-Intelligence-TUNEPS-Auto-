import { useQuery } from "@tanstack/react-query"
import { Link, useNavigate, useSearch } from "@tanstack/react-router"
import {
  ArrowDownUp,
  ChevronLeft,
  ChevronRight,
  Eye,
  FileSearch,
  FileText,
  RotateCcw,
  Search,
} from "lucide-react"
import { useState } from "react"

import {
  type SortOrder,
  type TenderSortField,
  type TenderStatus,
  TendersService,
} from "@/client"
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
import { CreateTenderDialog } from "./CreateTenderDialog"
import {
  canManageCommercialTenders,
  formatBudget,
  formatDateOnly,
  getStatusMeta,
  SORT_FIELD_OPTIONS,
  TENDER_STATUS_OPTIONS,
} from "./constants"

export function TendersPage() {
  const { user: currentUser } = useAuth()
  const canCreate = canManageCommercialTenders(currentUser)
  const searchParams = useSearch({ strict: false }) as { source_name?: string }
  const sourceName =
    typeof searchParams.source_name === "string" &&
    searchParams.source_name.trim()
      ? searchParams.source_name.trim()
      : undefined
  const navigate = useNavigate()

  const [searchInput, setSearchInput] = useState("")
  const [searchTerm, setSearchTerm] = useState("")
  const [categoryId, setCategoryId] = useState("all")
  const [statusFilter, setStatusFilter] = useState("all")
  const [pubDateFrom, setPubDateFrom] = useState("")
  const [pubDateTo, setPubDateTo] = useState("")
  const [deadlineFrom, setDeadlineFrom] = useState("")
  const [deadlineTo, setDeadlineTo] = useState("")
  const [sortBy, setSortBy] = useState<TenderSortField>("created_at")
  const [sortOrder, setSortOrder] = useState<SortOrder>("desc")
  const [page, setPage] = useState(1)
  const [pageSize, setPageSize] = useState(10)

  const { data: categories = [] } = useQuery({
    queryKey: ["tender-categories"],
    queryFn: async () => (await TendersService.listTenderCategories()).data,
  })

  const { data, isLoading, isError, refetch } = useQuery({
    queryKey: [
      "tenders",
      searchTerm,
      categoryId,
      statusFilter,
      sourceName,
      pubDateFrom,
      pubDateTo,
      deadlineFrom,
      deadlineTo,
      sortBy,
      sortOrder,
      page,
      pageSize,
    ],
    queryFn: async () =>
      (
        await TendersService.listTenders({
          query: {
            search: searchTerm || undefined,
            category_id: categoryId !== "all" ? categoryId : undefined,
            status:
              statusFilter !== "all"
                ? (statusFilter as TenderStatus)
                : undefined,
            source_name: sourceName || undefined,
            pub_date_from: pubDateFrom
              ? new Date(`${pubDateFrom}T00:00:00Z`).toISOString()
              : undefined,
            pub_date_to: pubDateTo
              ? new Date(`${pubDateTo}T23:59:59Z`).toISOString()
              : undefined,
            deadline_from: deadlineFrom
              ? new Date(`${deadlineFrom}T00:00:00Z`).toISOString()
              : undefined,
            deadline_to: deadlineTo
              ? new Date(`${deadlineTo}T23:59:59Z`).toISOString()
              : undefined,
            sort_by: sortBy,
            sort_order: sortOrder,
            page,
            page_size: pageSize,
          },
        })
      ).data,
  })

  const totalCount = data?.count ?? 0
  const totalPages = Math.max(1, Math.ceil(totalCount / pageSize))
  const tenders = data?.data ?? []

  const handleSearchSubmit = (e: React.FormEvent) => {
    e.preventDefault()
    setPage(1)
    setSearchTerm(searchInput.trim())
  }

  const handleResetFilters = () => {
    setSearchInput("")
    setSearchTerm("")
    setCategoryId("all")
    setStatusFilter("all")
    setPubDateFrom("")
    setPubDateTo("")
    setDeadlineFrom("")
    setDeadlineTo("")
    setSortBy("created_at")
    setSortOrder("desc")
    setPage(1)
    if (sourceName) {
      navigate({ to: "/tenders", search: {} })
    }
  }

  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h1 className="text-2xl font-bold tracking-tight">
            Appels d&apos;offres
          </h1>
          <p className="text-sm text-muted-foreground">
            Consultez, filtrez et gérez les appels d&apos;offres publics suivis
            par ENERP.
          </p>
        </div>
        {canCreate && <CreateTenderDialog categories={categories} />}
      </div>

      <Card>
        <CardHeader className="pb-4">
          <CardTitle className="text-base">Recherche et filtres</CardTitle>
          <CardDescription>
            Filtrez par mot-clé (titre, référence, acheteur), catégorie, statut
            ou dates.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          <form
            onSubmit={handleSearchSubmit}
            className="flex flex-col gap-3 lg:flex-row"
          >
            <div className="relative flex-1">
              <Search className="text-muted-foreground absolute top-2.5 left-3 size-4" />
              <Input
                value={searchInput}
                onChange={(e) => setSearchInput(e.target.value)}
                placeholder="Rechercher par titre, référence ou acheteur public..."
                className="pl-9"
              />
            </div>
            <div className="flex flex-wrap gap-2">
              <Button type="submit" variant="secondary">
                Rechercher
              </Button>
              <Button
                type="button"
                variant="outline"
                onClick={handleResetFilters}
              >
                <RotateCcw className="mr-2 size-4" />
                Réinitialiser
              </Button>
            </div>
          </form>

          <div className="flex flex-wrap items-center gap-2">
            {sourceName && (
              <Badge variant="secondary" className="gap-1.5">
                <span>Source : {sourceName}</span>
                <button
                  type="button"
                  className="ml-1 rounded-full hover:underline"
                  onClick={() => {
                    setPage(1)
                    navigate({ to: "/tenders", search: {} })
                  }}
                >
                  ×
                </button>
              </Badge>
            )}
          </div>

          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <div className="space-y-1">
              <label
                htmlFor="filter-category"
                className="text-xs font-medium text-muted-foreground"
              >
                Catégorie ENERP
              </label>
              <Select
                value={categoryId}
                onValueChange={(val) => {
                  setCategoryId(val)
                  setPage(1)
                }}
              >
                <SelectTrigger id="filter-category">
                  <SelectValue placeholder="Toutes les catégories" />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="all">Toutes les catégories</SelectItem>
                  {categories.map((cat) => (
                    <SelectItem key={cat.id} value={cat.id}>
                      {cat.name_fr}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>

            <div className="space-y-1">
              <label
                htmlFor="filter-status"
                className="text-xs font-medium text-muted-foreground"
              >
                Statut
              </label>
              <Select
                value={statusFilter}
                onValueChange={(val) => {
                  setStatusFilter(val)
                  setPage(1)
                }}
              >
                <SelectTrigger id="filter-status">
                  <SelectValue placeholder="Tous les statuts" />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="all">Tous les statuts</SelectItem>
                  {TENDER_STATUS_OPTIONS.map((opt) => (
                    <SelectItem key={opt.value} value={opt.value}>
                      {opt.label}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>

            <div className="space-y-1">
              <label
                htmlFor="filter-sort-by"
                className="text-xs font-medium text-muted-foreground"
              >
                Trier par
              </label>
              <Select
                value={sortBy}
                onValueChange={(val) => {
                  setSortBy(val as TenderSortField)
                  setPage(1)
                }}
              >
                <SelectTrigger id="filter-sort-by">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  {SORT_FIELD_OPTIONS.map((opt) => (
                    <SelectItem key={opt.value} value={opt.value}>
                      {opt.label}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>

            <div className="space-y-1">
              <label
                htmlFor="filter-sort-order"
                className="text-xs font-medium text-muted-foreground"
              >
                Ordre de tri
              </label>
              <Button
                id="filter-sort-order"
                type="button"
                variant="outline"
                className="w-full justify-between"
                onClick={() => {
                  setSortOrder((prev) => (prev === "desc" ? "asc" : "desc"))
                  setPage(1)
                }}
              >
                <span>
                  {sortOrder === "desc" ? "Décroissant" : "Croissant"}
                </span>
                <ArrowDownUp className="size-4 text-muted-foreground" />
              </Button>
            </div>
          </div>

          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <div className="space-y-1">
              <label
                htmlFor="filter-pub-from"
                className="text-xs font-medium text-muted-foreground"
              >
                Publication du
              </label>
              <Input
                id="filter-pub-from"
                type="date"
                value={pubDateFrom}
                onChange={(e) => {
                  setPubDateFrom(e.target.value)
                  setPage(1)
                }}
              />
            </div>
            <div className="space-y-1">
              <label
                htmlFor="filter-pub-to"
                className="text-xs font-medium text-muted-foreground"
              >
                Publication au
              </label>
              <Input
                id="filter-pub-to"
                type="date"
                value={pubDateTo}
                onChange={(e) => {
                  setPubDateTo(e.target.value)
                  setPage(1)
                }}
              />
            </div>
            <div className="space-y-1">
              <label
                htmlFor="filter-deadline-from"
                className="text-xs font-medium text-muted-foreground"
              >
                Échéance du
              </label>
              <Input
                id="filter-deadline-from"
                type="date"
                value={deadlineFrom}
                onChange={(e) => {
                  setDeadlineFrom(e.target.value)
                  setPage(1)
                }}
              />
            </div>
            <div className="space-y-1">
              <label
                htmlFor="filter-deadline-to"
                className="text-xs font-medium text-muted-foreground"
              >
                Échéance au
              </label>
              <Input
                id="filter-deadline-to"
                type="date"
                value={deadlineTo}
                onChange={(e) => {
                  setDeadlineTo(e.target.value)
                  setPage(1)
                }}
              />
            </div>
          </div>
        </CardContent>
      </Card>

      <Card>
        <CardContent className="p-0">
          {isLoading ? (
            <div className="space-y-3 p-6">
              <Skeleton className="h-10 w-full" />
              <Skeleton className="h-10 w-full" />
              <Skeleton className="h-10 w-full" />
            </div>
          ) : isError ? (
            <div className="flex flex-col items-center justify-center gap-3 py-12 text-center">
              <p className="text-sm text-destructive">
                Erreur lors du chargement des appels d&apos;offres.
              </p>
              <Button variant="outline" onClick={() => refetch()}>
                Réessayer
              </Button>
            </div>
          ) : tenders.length === 0 ? (
            <div className="flex flex-col items-center justify-center gap-2 py-14 text-center">
              <div className="mb-2 rounded-full bg-muted p-4">
                <FileSearch className="size-8 text-muted-foreground" />
              </div>
              <h3 className="text-base font-semibold">
                Aucun appel d&apos;offres trouvé
              </h3>
              <p className="max-w-md text-sm text-muted-foreground">
                Aucun appel d&apos;offres ne correspond aux critères actuels ou
                aucune donnée n&apos;a encore été enregistrée.
              </p>
            </div>
          ) : (
            <>
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>Référence</TableHead>
                    <TableHead>Titre</TableHead>
                    <TableHead>Acheteur public</TableHead>
                    <TableHead>Catégorie</TableHead>
                    <TableHead>Échéance</TableHead>
                    <TableHead>Budget estimé</TableHead>
                    <TableHead>Statut</TableHead>
                    <TableHead>Docs</TableHead>
                    <TableHead className="text-right">Actions</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {tenders.map((tender) => {
                    const statusMeta = getStatusMeta(tender.status)
                    return (
                      <TableRow key={tender.id}>
                        <TableCell className="font-mono text-xs font-medium">
                          {tender.reference_number}
                        </TableCell>
                        <TableCell className="max-w-xs">
                          <div className="flex flex-col gap-1">
                            <Link
                              to="/tenders/$tenderId"
                              params={{ tenderId: tender.id }}
                              className="line-clamp-2 font-medium hover:text-primary hover:underline"
                            >
                              {tender.title}
                            </Link>
                            {tender.is_demo && (
                              <Badge
                                variant="outline"
                                className="w-fit border-amber-500/40 bg-amber-500/10 text-[10px] text-amber-700"
                              >
                                MOCK DATA
                              </Badge>
                            )}
                          </div>
                        </TableCell>
                        <TableCell className="text-sm">
                          {tender.public_buyer}
                        </TableCell>
                        <TableCell className="text-xs text-muted-foreground">
                          {tender.category?.name_fr ?? "Non classifié"}
                        </TableCell>
                        <TableCell className="text-xs">
                          {formatDateOnly(tender.submission_deadline)}
                        </TableCell>
                        <TableCell className="text-xs">
                          {formatBudget(
                            tender.estimated_budget,
                            tender.currency,
                          )}
                        </TableCell>
                        <TableCell>
                          <Badge
                            variant="outline"
                            className={statusMeta.badgeClass}
                          >
                            {statusMeta.label}
                          </Badge>
                        </TableCell>
                        <TableCell>
                          <span className="inline-flex items-center gap-1 text-xs text-muted-foreground">
                            <FileText className="size-3.5" />
                            {tender.documents_count ?? 0}
                          </span>
                        </TableCell>
                        <TableCell className="text-right">
                          <Button variant="ghost" size="sm" asChild>
                            <Link
                              to="/tenders/$tenderId"
                              params={{ tenderId: tender.id }}
                            >
                              <Eye className="mr-1.5 size-4" />
                              Détails
                            </Link>
                          </Button>
                        </TableCell>
                      </TableRow>
                    )
                  })}
                </TableBody>
              </Table>

              <div className="flex flex-col items-center justify-between gap-4 border-t bg-muted/20 px-4 py-3 sm:flex-row">
                <div className="text-xs text-muted-foreground">
                  Total : <span className="font-medium">{totalCount}</span>{" "}
                  appel(s) d&apos;offres &middot; Page {page} sur {totalPages}
                </div>
                <div className="flex items-center gap-3">
                  <Select
                    value={`${pageSize}`}
                    onValueChange={(val) => {
                      setPageSize(Number(val))
                      setPage(1)
                    }}
                  >
                    <SelectTrigger className="h-8 w-[84px] text-xs">
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      {[10, 20, 50].map((size) => (
                        <SelectItem key={size} value={`${size}`}>
                          {size} / p.
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                  <div className="flex items-center gap-1">
                    <Button
                      variant="outline"
                      size="sm"
                      disabled={page <= 1}
                      onClick={() => setPage((p) => Math.max(1, p - 1))}
                    >
                      <ChevronLeft className="size-4" />
                      Précédent
                    </Button>
                    <Button
                      variant="outline"
                      size="sm"
                      disabled={page >= totalPages}
                      onClick={() =>
                        setPage((p) => Math.min(totalPages, p + 1))
                      }
                    >
                      Suivant
                      <ChevronRight className="size-4" />
                    </Button>
                  </div>
                </div>
              </div>
            </>
          )}
        </CardContent>
      </Card>
    </div>
  )
}
