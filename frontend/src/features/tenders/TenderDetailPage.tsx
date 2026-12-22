import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { Link, useNavigate, useParams } from "@tanstack/react-router"
import {
  ArrowLeft,
  Building2,
  CalendarClock,
  Download,
  ExternalLink,
  FileText,
  History,
  MapPin,
  Trash2,
  Upload,
} from "lucide-react"
import { useRef, useState } from "react"

import { TendersService } from "@/client"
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
import {
  Dialog,
  DialogClose,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog"
import { Input } from "@/components/ui/input"
import { LoadingButton } from "@/components/ui/loading-button"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"
import { Skeleton } from "@/components/ui/skeleton"
import useAuth from "@/hooks/useAuth"
import useCustomToast from "@/hooks/useCustomToast"
import { handleError } from "@/utils"
import {
  canEditTechnicalInfo,
  canManageCommercialTenders,
  DOCUMENT_TYPE_OPTIONS,
  formatBudget,
  formatDateTime,
  formatFileSize,
  getDocumentTypeLabel,
  getStatusMeta,
} from "./constants"
import { EditTenderDialog } from "./EditTenderDialog"

export function TenderDetailPage() {
  const { tenderId } = useParams({ from: "/_layout/tenders/$tenderId" })
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const { user: currentUser } = useAuth()
  const { showSuccessToast, showErrorToast } = useCustomToast()

  const canManage = canManageCommercialTenders(currentUser)
  const canUpdateTechnical = canEditTechnicalInfo(currentUser)

  const [deleteDialogOpen, setDeleteDialogOpen] = useState(false)
  const [selectedDocType, setSelectedDocType] = useState("cahier_charges")
  const [selectedFile, setSelectedFile] = useState<File | null>(null)
  const fileInputRef = useRef<HTMLInputElement | null>(null)

  const { data: categories = [] } = useQuery({
    queryKey: ["tender-categories"],
    queryFn: async () => (await TendersService.listTenderCategories()).data,
  })

  const {
    data: tender,
    isLoading,
    isError,
    refetch,
  } = useQuery({
    queryKey: ["tender", tenderId],
    queryFn: async () =>
      (await TendersService.readTender({ path: { tender_id: tenderId } })).data,
  })

  const deleteMutation = useMutation({
    mutationFn: () =>
      TendersService.deleteTender({ path: { tender_id: tenderId } }),
    onSuccess: () => {
      showSuccessToast("Appel d'offres supprimé")
      setDeleteDialogOpen(false)
      queryClient.invalidateQueries({ queryKey: ["tenders"] })
      queryClient.invalidateQueries({ queryKey: ["dashboard-summary"] })
      navigate({ to: "/tenders" })
    },
    onError: handleError.bind(showErrorToast),
  })

  const uploadDocMutation = useMutation({
    mutationFn: async () => {
      if (!selectedFile) throw new Error("Aucun fichier sélectionné")
      return TendersService.uploadTenderDocument({
        path: { tender_id: tenderId },
        body: {
          file: selectedFile,
          document_type: selectedDocType,
        },
      })
    },
    onSuccess: () => {
      showSuccessToast("Document PDF téléversé avec succès")
      setSelectedFile(null)
      if (fileInputRef.current) {
        fileInputRef.current.value = ""
      }
      queryClient.invalidateQueries({ queryKey: ["tender", tenderId] })
      queryClient.invalidateQueries({ queryKey: ["tenders"] })
    },
    onError: handleError.bind(showErrorToast),
  })

  const deleteDocMutation = useMutation({
    mutationFn: (documentId: string) =>
      TendersService.deleteTenderDocument({
        path: { tender_id: tenderId, document_id: documentId },
      }),
    onSuccess: () => {
      showSuccessToast("Document supprimé")
      queryClient.invalidateQueries({ queryKey: ["tender", tenderId] })
      queryClient.invalidateQueries({ queryKey: ["tenders"] })
    },
    onError: handleError.bind(showErrorToast),
  })

  const handleDownloadDocument = async (
    documentId: string,
    fileName: string,
  ) => {
    try {
      const response = await client.get<Blob>({
        url: `/api/v1/tenders/${tenderId}/documents/${documentId}/download`,
        responseType: "blob",
        security: [{ scheme: "bearer", type: "http" }],
      })
      const blob = new Blob([response.data as BlobPart], {
        type: "application/pdf",
      })
      const url = URL.createObjectURL(blob)
      const a = document.createElement("a")
      a.href = url
      a.download = fileName
      document.body.appendChild(a)
      a.click()
      a.remove()
      URL.revokeObjectURL(url)
    } catch (err) {
      handleError.call(showErrorToast, err as Error)
    }
  }

  const handleFileChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0] ?? null
    if (!file) {
      setSelectedFile(null)
      return
    }
    if (!file.name.toLowerCase().endsWith(".pdf")) {
      showErrorToast("Seuls les fichiers PDF (.pdf) sont autorisés.")
      e.target.value = ""
      setSelectedFile(null)
      return
    }
    if (file.size > 20 * 1024 * 1024) {
      showErrorToast("La taille du PDF ne doit pas dépasser 20 Mo.")
      e.target.value = ""
      setSelectedFile(null)
      return
    }
    setSelectedFile(file)
  }

  if (isLoading) {
    return (
      <div className="space-y-4">
        <Skeleton className="h-8 w-48" />
        <Skeleton className="h-40 w-full" />
        <Skeleton className="h-60 w-full" />
      </div>
    )
  }

  if (isError || !tender) {
    return (
      <Card>
        <CardContent className="flex flex-col items-center gap-3 py-12 text-center">
          <p className="text-sm text-destructive">
            Impossible de charger cet appel d&apos;offres.
          </p>
          <div className="flex gap-2">
            <Button variant="outline" onClick={() => refetch()}>
              Réessayer
            </Button>
            <Button asChild>
              <Link to="/tenders">Retour à la liste</Link>
            </Button>
          </div>
        </CardContent>
      </Card>
    )
  }

  const statusMeta = getStatusMeta(tender.status)
  const documents = tender.documents ?? []
  const history = tender.history ?? []

  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="space-y-1">
          <Button variant="ghost" size="sm" className="-ml-2" asChild>
            <Link to="/tenders">
              <ArrowLeft className="mr-1.5 size-4" />
              Retour aux appels d&apos;offres
            </Link>
          </Button>
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="text-2xl font-bold tracking-tight">
              {tender.title}
            </h1>
            <Badge variant="outline" className={statusMeta.badgeClass}>
              {statusMeta.label}
            </Badge>
            {tender.is_demo && (
              <Badge
                variant="outline"
                className="border-amber-500/40 bg-amber-500/10 text-amber-700"
              >
                MOCK DATA
              </Badge>
            )}
          </div>
          <p className="font-mono text-xs text-muted-foreground">
            Référence : {tender.reference_number}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {canManage ? (
            <EditTenderDialog
              tender={tender}
              categories={categories}
              mode="full"
            />
          ) : canUpdateTechnical ? (
            <EditTenderDialog
              tender={tender}
              categories={categories}
              mode="technical"
            />
          ) : null}

          {canManage && (
            <Dialog open={deleteDialogOpen} onOpenChange={setDeleteDialogOpen}>
              <DialogTrigger asChild>
                <Button variant="destructive" size="sm">
                  <Trash2 className="mr-2 size-4" />
                  Supprimer
                </Button>
              </DialogTrigger>
              <DialogContent>
                <DialogHeader>
                  <DialogTitle>
                    Supprimer l&apos;appel d&apos;offres ?
                  </DialogTitle>
                  <DialogDescription>
                    Cette action supprimera définitivement cet appel
                    d&apos;offres, ses documents associés et son historique.
                  </DialogDescription>
                </DialogHeader>
                <DialogFooter>
                  <DialogClose asChild>
                    <Button variant="outline">Annuler</Button>
                  </DialogClose>
                  <LoadingButton
                    variant="destructive"
                    loading={deleteMutation.isPending}
                    onClick={() => deleteMutation.mutate()}
                  >
                    Confirmer la suppression
                  </LoadingButton>
                </DialogFooter>
              </DialogContent>
            </Dialog>
          )}
        </div>
      </div>

      <div className="grid gap-6 lg:grid-cols-3">
        <Card className="lg:col-span-2">
          <CardHeader>
            <CardTitle className="text-base">Informations générales</CardTitle>
          </CardHeader>
          <CardContent className="space-y-4 text-sm">
            <div className="grid gap-4 sm:grid-cols-2">
              <div>
                <p className="text-xs text-muted-foreground">Catégorie ENERP</p>
                <p className="font-medium">
                  {tender.category?.name_fr ?? "Non classifié"}
                </p>
              </div>
              <div>
                <p className="text-xs text-muted-foreground">Budget estimé</p>
                <p className="font-medium">
                  {formatBudget(tender.estimated_budget, tender.currency)}
                </p>
              </div>
              <div>
                <p className="text-xs text-muted-foreground">Source</p>
                <p className="font-medium">{tender.source_name}</p>
              </div>
              <div>
                <p className="text-xs text-muted-foreground">
                  Référence source
                </p>
                <p className="font-mono text-xs">
                  {tender.source_reference || "—"}
                </p>
              </div>
              <div>
                <p className="text-xs text-muted-foreground">
                  Dernière vérification
                </p>
                <p className="font-medium">
                  {tender.last_collected_at
                    ? new Date(tender.last_collected_at).toLocaleString("fr-FR")
                    : "—"}
                </p>
              </div>
            </div>

            {tender.source_url && (
              <div>
                <p className="text-xs text-muted-foreground">
                  Lien d&apos;origine
                </p>
                <a
                  href={tender.source_url}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="inline-flex items-center gap-1 text-primary hover:underline"
                >
                  {tender.source_url}
                  <ExternalLink className="size-3.5" />
                </a>
              </div>
            )}

            <div>
              <p className="text-xs text-muted-foreground">Description</p>
              <p className="whitespace-pre-wrap leading-relaxed">
                {tender.description || "Aucune description renseignée."}
              </p>
            </div>

            <div>
              <p className="text-xs text-muted-foreground">Notes techniques</p>
              <p className="whitespace-pre-wrap rounded-md border bg-muted/30 p-3 text-sm">
                {tender.technical_notes ||
                  "Aucune note technique pour le moment."}
              </p>
            </div>

            <div className="grid gap-2 border-t pt-3 text-xs text-muted-foreground sm:grid-cols-2">
              <span>Créé le : {formatDateTime(tender.created_at)}</span>
              <span>Mis à jour le : {formatDateTime(tender.updated_at)}</span>
            </div>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle className="text-base">Acheteur et échéances</CardTitle>
          </CardHeader>
          <CardContent className="space-y-4 text-sm">
            <div className="flex items-start gap-2.5">
              <Building2 className="mt-0.5 size-4 text-primary" />
              <div>
                <p className="text-xs text-muted-foreground">Acheteur public</p>
                <p className="font-medium">{tender.public_buyer}</p>
              </div>
            </div>
            <div className="flex items-start gap-2.5">
              <MapPin className="mt-0.5 size-4 text-primary" />
              <div>
                <p className="text-xs text-muted-foreground">Localisation</p>
                <p className="font-medium">
                  {tender.location || "Non précisée"}
                </p>
              </div>
            </div>
            <div className="flex items-start gap-2.5">
              <CalendarClock className="mt-0.5 size-4 text-primary" />
              <div className="space-y-2">
                <div>
                  <p className="text-xs text-muted-foreground">
                    Date de publication
                  </p>
                  <p className="font-medium">
                    {formatDateTime(tender.publication_date)}
                  </p>
                </div>
                <div>
                  <p className="text-xs text-muted-foreground">
                    Date limite de soumission
                  </p>
                  <p className="font-semibold">
                    {formatDateTime(tender.submission_deadline)}
                  </p>
                </div>
              </div>
            </div>
          </CardContent>
        </Card>
      </div>

      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2 text-base">
            <FileText className="size-4 text-primary" />
            Documents associés ({documents.length})
          </CardTitle>
          <CardDescription>
            Fichiers PDF stockés de manière sécurisée (aucune analyse IA
            automatique en Phase 2).
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          {canUpdateTechnical && (
            <div className="flex flex-col gap-3 rounded-lg border bg-muted/20 p-4 sm:flex-row sm:items-end">
              <div className="flex-1 space-y-1">
                <label
                  htmlFor="tender-pdf-upload"
                  className="text-xs font-medium text-muted-foreground"
                >
                  Fichier PDF (max. 20 Mo)
                </label>
                <Input
                  id="tender-pdf-upload"
                  ref={fileInputRef}
                  type="file"
                  accept="application/pdf,.pdf"
                  onChange={handleFileChange}
                />
              </div>
              <div className="w-full space-y-1 sm:w-56">
                <label
                  htmlFor="tender-doc-type"
                  className="text-xs font-medium text-muted-foreground"
                >
                  Type de document
                </label>
                <Select
                  value={selectedDocType}
                  onValueChange={setSelectedDocType}
                >
                  <SelectTrigger id="tender-doc-type">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    {DOCUMENT_TYPE_OPTIONS.map((opt) => (
                      <SelectItem key={opt.value} value={opt.value}>
                        {opt.label}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>
              <LoadingButton
                type="button"
                disabled={!selectedFile}
                loading={uploadDocMutation.isPending}
                onClick={() => uploadDocMutation.mutate()}
              >
                <Upload className="mr-2 size-4" />
                Téléverser PDF
              </LoadingButton>
            </div>
          )}

          {documents.length === 0 ? (
            <p className="text-sm text-muted-foreground">
              Aucun document PDF n&apos;est encore attaché à cet appel
              d&apos;offres.
            </p>
          ) : (
            <div className="divide-y rounded-md border">
              {documents.map((doc) => (
                <div
                  key={doc.id}
                  className="flex flex-col justify-between gap-3 p-3 sm:flex-row sm:items-center"
                >
                  <div className="space-y-0.5">
                    <div className="flex items-center gap-2">
                      <span className="font-medium text-sm">
                        {doc.file_name}
                      </span>
                      <Badge variant="secondary" className="text-xs">
                        {getDocumentTypeLabel(doc.document_type)}
                      </Badge>
                    </div>
                    <p className="text-xs text-muted-foreground">
                      {formatFileSize(doc.file_size)} &middot; Ajouté le{" "}
                      {formatDateTime(doc.created_at)}
                    </p>
                  </div>
                  <div className="flex items-center gap-2">
                    <Button
                      variant="outline"
                      size="sm"
                      onClick={() =>
                        handleDownloadDocument(doc.id, doc.file_name)
                      }
                    >
                      <Download className="mr-1.5 size-4" />
                      Télécharger
                    </Button>
                    {canManage && (
                      <Button
                        variant="ghost"
                        size="sm"
                        className="text-destructive hover:text-destructive"
                        disabled={deleteDocMutation.isPending}
                        onClick={() => deleteDocMutation.mutate(doc.id)}
                      >
                        <Trash2 className="size-4" />
                      </Button>
                    )}
                  </div>
                </div>
              ))}
            </div>
          )}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2 text-base">
            <History className="size-4 text-primary" />
            Historique immuable des modifications ({history.length})
          </CardTitle>
        </CardHeader>
        <CardContent>
          {history.length === 0 ? (
            <p className="text-sm text-muted-foreground">
              Aucune modification enregistrée.
            </p>
          ) : (
            <div className="space-y-3">
              {history.map((entry) => (
                <div
                  key={entry.id}
                  className="rounded-md border bg-muted/20 p-3 text-sm"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="font-medium">{entry.summary}</span>
                    <span className="text-xs text-muted-foreground">
                      {formatDateTime(entry.detected_at)} &middot;{" "}
                      {entry.changed_by_email || "Système"}
                    </span>
                  </div>
                  {(entry.old_value !== null || entry.new_value !== null) && (
                    <div className="mt-2 grid gap-2 text-xs sm:grid-cols-2">
                      <div className="rounded bg-background p-2">
                        <span className="font-medium text-muted-foreground">
                          Avant :{" "}
                        </span>
                        <span className="break-words">
                          {entry.old_value ?? "—"}
                        </span>
                      </div>
                      <div className="rounded bg-background p-2">
                        <span className="font-medium text-muted-foreground">
                          Après :{" "}
                        </span>
                        <span className="break-words">
                          {entry.new_value ?? "—"}
                        </span>
                      </div>
                    </div>
                  )}
                </div>
              ))}
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  )
}
