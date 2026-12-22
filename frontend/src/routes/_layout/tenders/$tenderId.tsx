import { createFileRoute } from "@tanstack/react-router"

import { TenderDetailPage } from "@/features/tenders/TenderDetailPage"

export const Route = createFileRoute("/_layout/tenders/$tenderId")({
  component: TenderDetailPage,
  head: () => ({
    meta: [{ title: "Détail appel d'offres - ENERP Tender Intelligence" }],
  }),
})
