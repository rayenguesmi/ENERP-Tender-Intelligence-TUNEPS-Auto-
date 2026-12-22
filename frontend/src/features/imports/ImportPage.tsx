import { useMutation, useQueryClient } from "@tanstack/react-query"
import { Download, FileSpreadsheet, Upload } from "lucide-react"
import { useState } from "react"

import {
  type ImportRowOutcome,
  ImportsService,
  type TenderImportResponse,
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
import { Label } from "@/components/ui/label"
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

const ALLOWED_ROLES = new Set(["administrator", "commercial_manager"])

function outcomeBadgeClass(outcome: ImportRowOutcome): string {
  switch (outcome) {
    case "created":
      return "bg-emerald-500/15 text-emerald-700 dark:text-emerald-300 border-emerald-500/30"
    case "updated":
      return "bg-blue-500/15 text-blue-700 dark:text-blue-300 border-blue-500/30"
    case "skipped":
      return "bg-slate-500/15 text-slate-700 dark:text-slate-300 border-slate-500/30"
    case "needs_review":
      return "bg-amber-500/15 text-amber-700 dark:text-amber-300 border-amber-500/30"
    case "error":
      return "bg-red-500/15 text-red-700 dark:text-red-300 border-red-500/30"
  }
}

export function ImportPage() {
  const { user: currentUser } = useAuth()
  const { t } = useI18n()
  const { showErrorToast, showSuccessToast } = useCustomToast()
  const queryClient = useQueryClient()

  const [selectedFile, setSelectedFile] = useState<File | null>(null)
  const [result, setResult] = useState<TenderImportResponse | null>(null)

  const roleName =
    (currentUser as { role?: { name?: string } } | undefined)?.role?.name ?? ""
  const canImport = Boolean(
    currentUser?.is_superuser || ALLOWED_ROLES.has(roleName),
  )

  const importMutation = useMutation({
    mutationFn: async ({ file, dryRun }: { file: File; dryRun: boolean }) => {
      const response = await ImportsService.importTendersFile({
        body: { file, dry_run: dryRun },
      })
      return response.data
    },
    onSuccess: (data) => {
      setResult(data)
      if (!data.dry_run) {
        showSuccessToast(t.imports.confirmedBanner)
        queryClient.invalidateQueries({ queryKey: ["tenders"] })
        queryClient.invalidateQueries({ queryKey: ["dashboard-summary"] })
      }
    },
    onError: (err: unknown) => {
      const detail =
        (err as { body?: { detail?: string } })?.body?.detail ??
        (err instanceof Error ? err.message : "Erreur lors de l'import")
      showErrorToast(detail)
    },
  })

  const handleDownloadTemplate = async (format: "xlsx" | "csv") => {
    try {
      const token = localStorage.getItem("access_token") ?? ""
      const baseUrl = import.meta.env.VITE_API_URL ?? ""
      const res = await fetch(
        `${baseUrl}/api/v1/imports/template?format=${format}`,
        {
          headers: { Authorization: `Bearer ${token}` },
        },
      )
      if (!res.ok) {
        throw new Error(`HTTP ${res.status}`)
      }
      const blob = await res.blob()
      const url = URL.createObjectURL(blob)
      const link = document.createElement("a")
      link.href = url
      link.download = `enerp-import-modele.${format}`
      document.body.appendChild(link)
      link.click()
      link.remove()
      URL.revokeObjectURL(url)
    } catch {
      showErrorToast("Impossible de télécharger le modèle.")
    }
  }

  const outcomeLabel = (outcome: ImportRowOutcome): string => {
    switch (outcome) {
      case "created":
        return t.imports.outcomeCreated
      case "updated":
        return t.imports.outcomeUpdated
      case "skipped":
        return t.imports.outcomeSkipped
      case "needs_review":
        return t.imports.outcomeNeedsReview
      case "error":
        return t.imports.outcomeError
    }
  }

  if (!canImport) {
    return (
      <div className="space-y-4">
        <h1 className="text-2xl font-bold tracking-tight">{t.imports.title}</h1>
        <Card>
          <CardContent className="pt-6 text-sm text-muted-foreground">
            {t.imports.forbiddenMessage}
          </CardContent>
        </Card>
      </div>
    )
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h1 className="text-2xl font-bold tracking-tight">
            {t.imports.title}
          </h1>
          <p className="text-sm text-muted-foreground">{t.imports.subtitle}</p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Button
            type="button"
            variant="outline"
            size="sm"
            onClick={() => handleDownloadTemplate("xlsx")}
          >
            <Download className="mr-2 h-4 w-4" />
            {t.imports.downloadXlsxTemplate}
          </Button>
          <Button
            type="button"
            variant="outline"
            size="sm"
            onClick={() => handleDownloadTemplate("csv")}
          >
            <FileSpreadsheet className="mr-2 h-4 w-4" />
            {t.imports.downloadCsvTemplate}
          </Button>
        </div>
      </div>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">
            {t.imports.selectFileLabel}
          </CardTitle>
          <CardDescription>{t.imports.selectFileHint}</CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="flex flex-col gap-3 sm:flex-row sm:items-end">
            <div className="flex-1 space-y-2">
              <Label htmlFor="import-file-input">
                {t.imports.selectFileLabel}
              </Label>
              <Input
                id="import-file-input"
                type="file"
                accept=".csv,.xlsx"
                onChange={(e) => {
                  const file = e.target.files?.[0] ?? null
                  setSelectedFile(file)
                  setResult(null)
                }}
              />
            </div>
            <div className="flex gap-2">
              <Button
                type="button"
                variant="secondary"
                disabled={!selectedFile || importMutation.isPending}
                onClick={() => {
                  if (!selectedFile) {
                    showErrorToast(t.imports.noFileSelected)
                    return
                  }
                  importMutation.mutate({ file: selectedFile, dryRun: true })
                }}
              >
                {importMutation.isPending && importMutation.variables?.dryRun
                  ? t.imports.previewing
                  : t.imports.previewButton}
              </Button>
              <Button
                type="button"
                disabled={!selectedFile || importMutation.isPending}
                onClick={() => {
                  if (!selectedFile) {
                    showErrorToast(t.imports.noFileSelected)
                    return
                  }
                  importMutation.mutate({ file: selectedFile, dryRun: false })
                }}
              >
                <Upload className="mr-2 h-4 w-4" />
                {importMutation.isPending && !importMutation.variables?.dryRun
                  ? t.imports.importing
                  : t.imports.confirmButton}
              </Button>
            </div>
          </div>
        </CardContent>
      </Card>

      {result && (
        <div className="space-y-4">
          <div
            className={`rounded-md border px-4 py-3 text-sm ${
              result.dry_run
                ? "border-amber-500/40 bg-amber-500/10 text-amber-800 dark:text-amber-200"
                : "border-emerald-500/40 bg-emerald-500/10 text-emerald-800 dark:text-emerald-200"
            }`}
          >
            {result.dry_run
              ? t.imports.dryRunBanner
              : t.imports.confirmedBanner}
          </div>

          <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6">
            <Card>
              <CardContent className="pt-4">
                <div className="text-xs text-muted-foreground">
                  {t.imports.summaryTotal}
                </div>
                <div className="text-2xl font-bold">{result.total_rows}</div>
              </CardContent>
            </Card>
            <Card>
              <CardContent className="pt-4">
                <div className="text-xs text-muted-foreground">
                  {t.imports.summaryCreated}
                </div>
                <div className="text-2xl font-bold text-emerald-600">
                  {result.created_count}
                </div>
              </CardContent>
            </Card>
            <Card>
              <CardContent className="pt-4">
                <div className="text-xs text-muted-foreground">
                  {t.imports.summaryUpdated}
                </div>
                <div className="text-2xl font-bold text-blue-600">
                  {result.updated_count}
                </div>
              </CardContent>
            </Card>
            <Card>
              <CardContent className="pt-4">
                <div className="text-xs text-muted-foreground">
                  {t.imports.summarySkipped}
                </div>
                <div className="text-2xl font-bold">{result.skipped_count}</div>
              </CardContent>
            </Card>
            <Card>
              <CardContent className="pt-4">
                <div className="text-xs text-muted-foreground">
                  {t.imports.summaryNeedsReview}
                </div>
                <div className="text-2xl font-bold text-amber-600">
                  {result.needs_review_count}
                </div>
              </CardContent>
            </Card>
            <Card>
              <CardContent className="pt-4">
                <div className="text-xs text-muted-foreground">
                  {t.imports.summaryError}
                </div>
                <div className="text-2xl font-bold text-red-600">
                  {result.error_count}
                </div>
              </CardContent>
            </Card>
          </div>

          <Card>
            <CardContent className="pt-4">
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead className="w-20">{t.imports.colRow}</TableHead>
                    <TableHead>{t.imports.colRef}</TableHead>
                    <TableHead>{t.imports.colTitle}</TableHead>
                    <TableHead className="w-36">
                      {t.imports.colOutcome}
                    </TableHead>
                    <TableHead>{t.imports.colDetails}</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {(result.rows ?? []).map((row) => (
                    <TableRow
                      key={`${row.row_number}-${row.reference_number ?? ""}`}
                    >
                      <TableCell className="font-mono text-xs">
                        {row.row_number}
                      </TableCell>
                      <TableCell className="font-mono text-xs">
                        {row.reference_number ?? "—"}
                      </TableCell>
                      <TableCell className="max-w-xs truncate">
                        {row.title ?? "—"}
                      </TableCell>
                      <TableCell>
                        <Badge
                          variant="outline"
                          className={outcomeBadgeClass(row.outcome)}
                        >
                          {outcomeLabel(row.outcome)}
                        </Badge>
                      </TableCell>
                      <TableCell className="text-xs text-muted-foreground">
                        {row.message ??
                          ((row.changed_fields ?? []).length > 0
                            ? (row.changed_fields ?? []).join(", ")
                            : "—")}
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </CardContent>
          </Card>
        </div>
      )}
    </div>
  )
}
