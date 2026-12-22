import { createFileRoute, Outlet, redirect } from "@tanstack/react-router"
import { Globe, LogOut } from "lucide-react"

import { Footer } from "@/components/Common/Footer"
import AppSidebar from "@/components/Sidebar/AppSidebar"
import { Button } from "@/components/ui/button"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"
import {
  SidebarInset,
  SidebarProvider,
  SidebarTrigger,
} from "@/components/ui/sidebar"
import useAuth, { isLoggedIn } from "@/hooks/useAuth"
import { type Locale, useI18n } from "@/lib/i18n"

export const Route = createFileRoute("/_layout")({
  component: Layout,
  beforeLoad: async () => {
    if (!isLoggedIn()) {
      throw redirect({
        to: "/login",
      })
    }
  },
})

function Layout() {
  const { locale, setLocale, t } = useI18n()
  const { logout } = useAuth()

  return (
    <SidebarProvider>
      <AppSidebar />
      <SidebarInset>
        <header className="sticky top-0 z-10 flex h-14 shrink-0 items-center justify-between gap-2 border-b bg-card px-4">
          <div className="flex items-center gap-2">
            <SidebarTrigger className="-ms-1 text-muted-foreground" />
            <span className="hidden font-display text-xs font-semibold tracking-wider text-muted-foreground uppercase sm:inline">
              {t.brandName} &middot; {t.brandSubtitle}
            </span>
          </div>
          <div className="flex items-center gap-2">
            <Globe className="size-4 text-muted-foreground" />
            <Select
              value={locale}
              onValueChange={(value) => setLocale(value as Locale)}
            >
              <SelectTrigger
                className="h-8 w-[105px] text-xs"
                aria-label={t.common.language}
              >
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="fr">Français</SelectItem>
                <SelectItem value="en">English</SelectItem>
                <SelectItem value="ar">العربية</SelectItem>
              </SelectContent>
            </Select>
            <Button
              type="button"
              variant="ghost"
              size="sm"
              className="h-8 gap-1.5 text-xs"
              onClick={logout}
              data-testid="header-logout-button"
            >
              <LogOut className="size-3.5" />
              <span className="hidden sm:inline">{t.common.logout}</span>
            </Button>
          </div>
        </header>
        <main className="flex-1 p-6 md:p-8">
          <div className="mx-auto max-w-7xl">
            <Outlet />
          </div>
        </main>
        <Footer />
      </SidebarInset>
    </SidebarProvider>
  )
}
