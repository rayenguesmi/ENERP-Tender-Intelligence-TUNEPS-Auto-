import { Target } from "lucide-react"

import { ModulePlaceholder } from "@/components/Common/ModulePlaceholder"
import { useI18n } from "@/lib/i18n"

export function OpportunitiesPage() {
  const { t } = useI18n()

  return (
    <ModulePlaceholder
      title={t.nav.opportunities}
      description="Pipeline commercial ENERP (Nouveau, À examiner, Qualifié, En préparation, Soumis, Gagné, Perdu, Rejeté) avec validation humaine."
      phaseLabel="Phase 5 — Opportunités commerciales"
      icon={Target}
    />
  )
}
