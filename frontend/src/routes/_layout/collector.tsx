import { createFileRoute } from "@tanstack/react-router"

import { CollectorPage } from "@/features/collector/CollectorPage"

export const Route = createFileRoute("/_layout/collector")({
  component: CollectorPage,
})
