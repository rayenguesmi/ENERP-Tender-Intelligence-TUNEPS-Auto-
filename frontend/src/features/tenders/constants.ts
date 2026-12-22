import type {
  RoleName,
  TenderSortField,
  TenderStatus,
  UserPublic,
} from "@/client"

export const TENDER_STATUS_OPTIONS: Array<{
  value: TenderStatus
  label: string
  badgeClass: string
}> = [
  {
    value: "new",
    label: "Nouveau",
    badgeClass: "border-blue-500/30 bg-blue-500/10 text-blue-700",
  },
  {
    value: "under_review",
    label: "En examen",
    badgeClass: "border-amber-500/30 bg-amber-500/10 text-amber-700",
  },
  {
    value: "qualified",
    label: "Qualifié",
    badgeClass: "border-emerald-500/30 bg-emerald-500/10 text-emerald-700",
  },
  {
    value: "active",
    label: "Actif",
    badgeClass: "border-green-500/30 bg-green-500/10 text-green-700",
  },
  {
    value: "amended",
    label: "Amendé",
    badgeClass: "border-purple-500/30 bg-purple-500/10 text-purple-700",
  },
  {
    value: "closed",
    label: "Clôturé",
    badgeClass: "border-slate-400/40 bg-slate-500/10 text-slate-700",
  },
  {
    value: "cancelled",
    label: "Annulé",
    badgeClass: "border-red-500/30 bg-red-500/10 text-red-700",
  },
  {
    value: "expired",
    label: "Expiré",
    badgeClass: "border-zinc-400/40 bg-zinc-500/10 text-zinc-600",
  },
]

export const SORT_FIELD_OPTIONS: Array<{
  value: TenderSortField
  label: string
}> = [
  { value: "created_at", label: "Date de création" },
  { value: "publication_date", label: "Date de publication" },
  { value: "submission_deadline", label: "Date limite de soumission" },
  { value: "title", label: "Titre" },
  { value: "reference_number", label: "Référence" },
  { value: "public_buyer", label: "Acheteur public" },
  { value: "estimated_budget", label: "Budget estimé" },
  { value: "status", label: "Statut" },
]

export const DOCUMENT_TYPE_OPTIONS = [
  { value: "cahier_charges", label: "Cahier des charges" },
  { value: "avis", label: "Avis d'appel d'offres" },
  { value: "annexe_technique", label: "Annexe technique" },
  { value: "bordereau_prix", label: "Bordereau des prix" },
  { value: "other", label: "Autre document" },
]

export function getStatusMeta(status: TenderStatus) {
  return (
    TENDER_STATUS_OPTIONS.find((item) => item.value === status) ?? {
      value: status,
      label: status,
      badgeClass: "border-border bg-muted text-foreground",
    }
  )
}

export function getDocumentTypeLabel(docType: string): string {
  return (
    DOCUMENT_TYPE_OPTIONS.find((item) => item.value === docType)?.label ??
    docType
  )
}

export function getEffectiveRoleName(
  user: UserPublic | null | undefined,
): RoleName {
  if (!user) return "read_only"
  if (user.is_superuser) return "administrator"
  return user.role?.name ?? "read_only"
}

export function canManageCommercialTenders(
  user: UserPublic | null | undefined,
): boolean {
  const role = getEffectiveRoleName(user)
  return role === "administrator" || role === "commercial_manager"
}

export function canEditTechnicalInfo(
  user: UserPublic | null | undefined,
): boolean {
  const role = getEffectiveRoleName(user)
  return (
    role === "administrator" ||
    role === "commercial_manager" ||
    role === "technical_manager"
  )
}

export function formatDateTime(value: string | null | undefined): string {
  if (!value) return "—"
  return new Date(value).toLocaleString("fr-FR", {
    dateStyle: "medium",
    timeStyle: "short",
  })
}

export function formatDateOnly(value: string | null | undefined): string {
  if (!value) return "—"
  return new Date(value).toLocaleDateString("fr-FR", {
    dateStyle: "medium",
  })
}

export function formatBudget(
  amount: string | number | null | undefined,
  currency = "TND",
): string {
  if (amount === null || amount === undefined || amount === "") {
    return "Non publié"
  }
  const num = Number(amount)
  if (Number.isNaN(num)) return `${amount} ${currency}`
  return `${num.toLocaleString("fr-FR", { maximumFractionDigits: 3 })} ${currency}`
}

export function formatFileSize(bytes: number | null | undefined): string {
  if (!bytes) return "—"
  if (bytes < 1024) return `${bytes} o`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} Ko`
  return `${(bytes / (1024 * 1024)).toFixed(2)} Mo`
}

export function toDatetimeLocalInput(value: string | null | undefined): string {
  if (!value) return ""
  const d = new Date(value)
  if (Number.isNaN(d.getTime())) return ""
  const offset = d.getTimezoneOffset() * 60000
  return new Date(d.getTime() - offset).toISOString().slice(0, 16)
}
