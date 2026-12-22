import { createFileRoute } from "@tanstack/react-router"

import { TendersPage } from "@/features/tenders/TendersPage"

export interface TendersSearch {
  source_name?: string
}

export const Route = createFileRoute("/_layout/tenders/")({
  validateSearch: (search: Record<string, unknown>): TendersSearch => ({
    source_name:
      typeof search.source_name === "string" && search.source_name.trim()
        ? search.source_name.trim()
        : undefined,
  }),
  component: TendersPage,
  head: () => ({
    meta: [{ title: "Appels d'offres - ENERP Tender Intelligence" }],
  }),
})
