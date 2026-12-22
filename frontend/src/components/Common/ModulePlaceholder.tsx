import type { LucideIcon } from "lucide-react"

import { Badge } from "@/components/ui/badge"
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card"
import { useI18n } from "@/lib/i18n"

interface ModulePlaceholderProps {
  title: string
  description: string
  phaseLabel: string
  icon: LucideIcon
}

export function ModulePlaceholder({
  title,
  description,
  phaseLabel,
  icon: Icon,
}: ModulePlaceholderProps) {
  const { t } = useI18n()

  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h1 className="text-2xl font-bold tracking-tight">{title}</h1>
          <p className="text-sm text-muted-foreground">{description}</p>
        </div>
        <Badge variant="secondary">{phaseLabel}</Badge>
      </div>

      <Card className="border-dashed">
        <CardHeader className="items-center text-center">
          <div className="mb-2 flex size-12 items-center justify-center rounded-full bg-primary/10 text-primary">
            <Icon className="size-6" />
          </div>
          <CardTitle className="text-lg">{title}</CardTitle>
          <CardDescription className="max-w-lg">
            {t.common.phasePlanned}
          </CardDescription>
        </CardHeader>
        <CardContent className="text-center text-xs text-muted-foreground">
          {description}
        </CardContent>
      </Card>
    </div>
  )
}
