import { createFileRoute } from "@tanstack/react-router"

import { DocumentsPage } from "@/features/documents/DocumentsPage"

export const Route = createFileRoute("/_layout/documents")({
  component: DocumentsPage,
  head: () => ({
    meta: [{ title: "Documents - ENERP Tender Intelligence" }],
  }),
})
