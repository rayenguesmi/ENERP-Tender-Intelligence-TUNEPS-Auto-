import { createFileRoute } from "@tanstack/react-router"

import { OpportunitiesPage } from "@/features/opportunities/OpportunitiesPage"

export const Route = createFileRoute("/_layout/opportunities")({
  component: OpportunitiesPage,
  head: () => ({
    meta: [{ title: "Opportunités - ENERP Tender Intelligence" }],
  }),
})
