import { FileText } from "lucide-react"

import { ModulePlaceholder } from "@/components/Common/ModulePlaceholder"
import { useI18n } from "@/lib/i18n"

export function DocumentsPage() {
  const { t } = useI18n()

  return (
    <ModulePlaceholder
      title={t.nav.documents}
      description="Extraction PDF via Docling, OCR conditionnel pour documents scannés et traçabilité par nom de fichier et numéro de page."
      phaseLabel="Phase 4 — Traitement documentaire"
      icon={FileText}
    />
  )
}
