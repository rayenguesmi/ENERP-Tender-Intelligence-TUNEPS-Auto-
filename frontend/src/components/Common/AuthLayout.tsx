import { Globe } from "lucide-react"

import { Appearance } from "@/components/Common/Appearance"
import { Logo } from "@/components/Common/Logo"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"
import { type Locale, useI18n } from "@/lib/i18n"
import { Footer } from "./Footer"

interface AuthLayoutProps {
  children: React.ReactNode
}

export function AuthLayout({ children }: AuthLayoutProps) {
  const { locale, setLocale, t } = useI18n()

  return (
    <div className="relative flex min-h-svh flex-col bg-background text-foreground">
      <header className="flex items-center justify-end gap-2 px-6 py-4">
        <Select
          value={locale}
          onValueChange={(value) => setLocale(value as Locale)}
        >
          <SelectTrigger
            className="h-8 w-[140px] text-xs"
            aria-label={t.common.language}
          >
            <Globe className="me-1.5 size-3.5 text-muted-foreground" />
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="fr">Français</SelectItem>
            <SelectItem value="en">English</SelectItem>
            <SelectItem value="ar">العربية</SelectItem>
          </SelectContent>
        </Select>
        <Appearance />
      </header>

      <main className="flex flex-1 flex-col items-center justify-center px-4 py-8">
        <div className="w-full max-w-[400px] space-y-6">
          <div className="flex justify-center">
            <div className="inline-flex items-center justify-center rounded-lg border border-border bg-black px-5 py-3">
              <Logo
                variant="full"
                tone="sidebar"
                asLink={false}
                className="[&_img]:h-12"
              />
            </div>
          </div>

          <div className="rounded-lg border border-border bg-card p-6 sm:p-8 dark:shadow-none">
            {children}
          </div>
        </div>
      </main>

      <Footer />
    </div>
  )
}
