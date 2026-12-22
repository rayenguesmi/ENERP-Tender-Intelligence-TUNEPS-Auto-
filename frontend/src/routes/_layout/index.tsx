import { createFileRoute } from "@tanstack/react-router"

import { DashboardPage } from "@/features/dashboard/DashboardPage"

export const Route = createFileRoute("/_layout/")({
  component: DashboardPage,
  head: () => ({
    meta: [
      {
        title: "Tableau de bord - ENERP Tender Intelligence",
      },
    ],
  }),
})
