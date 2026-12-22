import { createFileRoute } from "@tanstack/react-router"

import { AiAnalysisPage } from "@/features/ai-analysis/AiAnalysisPage"

export const Route = createFileRoute("/_layout/ai-analysis")({
  component: AiAnalysisPage,
  head: () => ({
    meta: [{ title: "Analyse IA - ENERP Tender Intelligence" }],
  }),
})
