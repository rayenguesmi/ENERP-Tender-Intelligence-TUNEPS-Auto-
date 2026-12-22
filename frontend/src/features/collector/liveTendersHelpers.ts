import type { OpenTenderCategorySummary, OpenTenderItem } from "@/client"

export interface DaysLeftBadge {
  label: string
  className: string
}

export function getDaysLeftBadge(
  daysLeft: number | null | undefined,
): DaysLeftBadge {
  if (daysLeft === null || daysLeft === undefined) {
    return {
      label: "—",
      className: "border-slate-300 text-muted-foreground",
    }
  }
  const label = `J-${Math.max(0, daysLeft)}`
  if (daysLeft <= 3) {
    return {
      label,
      className:
        "border-red-500/40 bg-red-500/15 text-red-700 dark:text-red-300",
    }
  }
  if (daysLeft <= 7) {
    return {
      label,
      className:
        "border-amber-500/40 bg-amber-500/15 text-amber-700 dark:text-amber-300",
    }
  }
  return {
    label,
    className:
      "border-emerald-500/30 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300",
  }
}

export function mergeLiveTenders(
  existing: OpenTenderItem[],
  incoming: OpenTenderItem[],
  selectedCategory: string,
): { items: OpenTenderItem[]; insertedIds: string[] } {
  const byRef = new Map<string, OpenTenderItem>()
  for (const item of existing) {
    byRef.set(item.reference_number, item)
  }

  const insertedIds: string[] = []
  for (const item of incoming) {
    const matchesCategory =
      selectedCategory === "all" ||
      (selectedCategory === "uncategorized" &&
        (item.categories?.length ?? 0) === 0) ||
      (item.categories ?? []).some((c) => c.code === selectedCategory)

    if (!matchesCategory) continue

    const prev = byRef.get(item.reference_number)
    if (!prev) {
      insertedIds.push(item.id)
    }
    byRef.set(item.reference_number, item)
  }

  const merged = Array.from(byRef.values()).sort((a, b) => {
    const da = a.submission_deadline
      ? new Date(a.submission_deadline).getTime()
      : Number.MAX_SAFE_INTEGER
    const db = b.submission_deadline
      ? new Date(b.submission_deadline).getTime()
      : Number.MAX_SAFE_INTEGER
    return da - db
  })

  return { items: merged, insertedIds }
}

export function applyLiveCounts(
  current: {
    totalOpen: number
    uncategorizedCount: number
    categories: OpenTenderCategorySummary[]
  },
  newlyInserted: OpenTenderItem[],
): {
  totalOpen: number
  uncategorizedCount: number
  categories: OpenTenderCategorySummary[]
} {
  if (newlyInserted.length === 0) return current

  const catDelta = new Map<string, number>()
  let uncatDelta = 0
  for (const item of newlyInserted) {
    const cats = item.categories ?? []
    if (cats.length === 0) {
      uncatDelta += 1
    } else {
      for (const c of cats) {
        catDelta.set(c.code, (catDelta.get(c.code) ?? 0) + 1)
      }
    }
  }

  return {
    totalOpen: current.totalOpen + newlyInserted.length,
    uncategorizedCount: current.uncategorizedCount + uncatDelta,
    categories: current.categories.map((cat) => ({
      ...cat,
      count: cat.count + (catDelta.get(cat.code) ?? 0),
    })),
  }
}
