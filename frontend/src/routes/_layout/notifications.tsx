import { createFileRoute } from "@tanstack/react-router"

import { NotificationsPage } from "@/features/notifications/NotificationsPage"

export const Route = createFileRoute("/_layout/notifications")({
  component: NotificationsPage,
  head: () => ({
    meta: [{ title: "Notifications - ENERP Tender Intelligence" }],
  }),
})
