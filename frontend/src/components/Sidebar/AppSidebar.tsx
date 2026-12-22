import {
  FileSearch,
  Globe,
  LayoutDashboard,
  RefreshCw,
  Settings,
  Shield,
  Upload,
} from "lucide-react"

import { SidebarAppearance } from "@/components/Common/Appearance"
import { Logo } from "@/components/Common/Logo"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"
import {
  Sidebar,
  SidebarContent,
  SidebarFooter,
  SidebarHeader,
  SidebarMenu,
  SidebarMenuItem,
} from "@/components/ui/sidebar"
import useAuth from "@/hooks/useAuth"
import { type Locale, useI18n } from "@/lib/i18n"
import { type Item, Main } from "./Main"
import { User } from "./User"

export function AppSidebar() {
  const { user: currentUser } = useAuth()
  const { locale, setLocale, t, dir } = useI18n()

  const baseItems: Item[] = [
    { icon: LayoutDashboard, title: t.nav.dashboard, path: "/" },
    { icon: FileSearch, title: t.nav.tenders, path: "/tenders" },
    { icon: Upload, title: t.nav.imports, path: "/imports" },
    { icon: RefreshCw, title: t.nav.tunepsCollect, path: "/collector" },
    { icon: Settings, title: t.nav.settings, path: "/settings" },
  ]

  const isAdmin =
    currentUser?.is_superuser ||
    (currentUser as { role?: { name?: string } } | undefined)?.role?.name ===
      "administrator"

  const items = isAdmin
    ? [...baseItems, { icon: Shield, title: t.nav.admin, path: "/admin" }]
    : baseItems

  return (
    <Sidebar collapsible="icon" side={dir === "rtl" ? "right" : "left"}>
      <SidebarHeader className="border-b border-sidebar-border px-4 py-4 group-data-[collapsible=icon]:items-center group-data-[collapsible=icon]:px-2">
        <Logo variant="responsive" tone="sidebar" />
      </SidebarHeader>
      <SidebarContent className="py-2">
        <Main items={items} />
      </SidebarContent>
      <SidebarFooter className="border-t border-sidebar-border pt-2">
        <SidebarMenu>
          <SidebarMenuItem className="px-1 group-data-[collapsible=icon]:hidden">
            <Select
              value={locale}
              onValueChange={(value) => setLocale(value as Locale)}
            >
              <SelectTrigger
                className="h-8 w-full border-sidebar-border bg-sidebar-accent/60 text-xs text-sidebar-foreground"
                aria-label={t.common.language}
              >
                <Globe className="me-1.5 size-3.5 text-sidebar-foreground/70" />
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="fr">Français</SelectItem>
                <SelectItem value="en">English</SelectItem>
                <SelectItem value="ar">العربية</SelectItem>
              </SelectContent>
            </Select>
          </SidebarMenuItem>
        </SidebarMenu>
        <SidebarAppearance />
        <User user={currentUser} />
      </SidebarFooter>
    </Sidebar>
  )
}

export default AppSidebar
