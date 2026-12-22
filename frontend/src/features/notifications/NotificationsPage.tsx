import { Bell } from "lucide-react"

import { ModulePlaceholder } from "@/components/Common/ModulePlaceholder"
import { useI18n } from "@/lib/i18n"

export function NotificationsPage() {
  const { t } = useI18n()

  return (
    <ModulePlaceholder
      title={t.nav.notifications}
      description="Alertes Email et Telegram Bot API : nouveaux appels d'offres pertinents, échéances proches, amendements et prolongations."
      phaseLabel="Phase 6 — Automatisation & Alertes"
      icon={Bell}
    />
  )
}
