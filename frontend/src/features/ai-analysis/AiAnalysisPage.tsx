import { Sparkles } from "lucide-react"

import { ModulePlaceholder } from "@/components/Common/ModulePlaceholder"
import { useI18n } from "@/lib/i18n"

export function AiAnalysisPage() {
  const { t } = useI18n()

  return (
    <ModulePlaceholder
      title={t.nav.aiAnalysis}
      description="Classification métier ENERP, score de pertinence explicable (0–100) avec justification et validation humaine obligatoire."
      phaseLabel="Phase 4 — Analyse IA"
      icon={Sparkles}
    />
  )
}
