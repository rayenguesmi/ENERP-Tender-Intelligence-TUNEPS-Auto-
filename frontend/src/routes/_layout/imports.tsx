import { createFileRoute } from "@tanstack/react-router"

import { ImportPage } from "@/features/imports/ImportPage"

export const Route = createFileRoute("/_layout/imports")({
  component: ImportPage,
})
