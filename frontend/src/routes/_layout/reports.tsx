import { createFileRoute } from "@tanstack/react-router"

import { ReportsPage } from "@/features/reports/ReportsPage"

export const Route = createFileRoute("/_layout/reports")({
  component: ReportsPage,
  head: () => ({
    meta: [{ title: "Rapports - ENERP Tender Intelligence" }],
  }),
})
