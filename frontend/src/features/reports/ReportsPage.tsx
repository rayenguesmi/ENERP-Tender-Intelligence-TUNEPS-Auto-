import { BarChart3 } from "lucide-react"

import { ModulePlaceholder } from "@/components/Common/ModulePlaceholder"
import { useI18n } from "@/lib/i18n"

export function ReportsPage() {
  const { t } = useI18n()

  return (
    <ModulePlaceholder
      title={t.nav.reports}
      description="Synthèses décisionnelles, taux de conversion du pipeline commercial et journaux de collecte TUNEPS."
      phaseLabel="Phase 5 — Rapports"
      icon={BarChart3}
    />
  )
}
