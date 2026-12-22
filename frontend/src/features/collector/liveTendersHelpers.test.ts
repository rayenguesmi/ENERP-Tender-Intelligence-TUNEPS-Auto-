import assert from "node:assert/strict"
import { describe, it } from "node:test"

import type { OpenTenderCategorySummary, OpenTenderItem } from "../../client"
import {
  applyLiveCounts,
  getDaysLeftBadge,
  mergeLiveTenders,
} from "./liveTendersHelpers.ts"

function makeItem(overrides: Partial<OpenTenderItem> = {}): OpenTenderItem {
  return {
    id: "00000000-0000-0000-0000-000000000001",
    reference_number: "2026001",
    title: "Test tender",
    public_buyer: "ANME",
    submission_deadline: "2026-12-25T10:00:00Z",
    days_left: 5,
    status: "new",
    categories: [],
    is_new: true,
    is_modified: false,
    ...overrides,
  }
}

describe("getDaysLeftBadge", () => {
  it("uses red for <=3 days, amber for <=7 days, emerald otherwise", () => {
    assert.ok(getDaysLeftBadge(2).className.includes("red"))
    assert.ok(getDaysLeftBadge(3).className.includes("red"))
    assert.ok(getDaysLeftBadge(5).className.includes("amber"))
    assert.ok(getDaysLeftBadge(7).className.includes("amber"))
    assert.ok(getDaysLeftBadge(12).className.includes("emerald"))
    assert.equal(getDaysLeftBadge(null).label, "—")
  })
})

describe("mergeLiveTenders and applyLiveCounts", () => {
  it("deduplicates by reference_number, sorts by deadline ASC, and updates counts", () => {
    const existing = [
      makeItem({
        id: "id-1",
        reference_number: "2026001",
        submission_deadline: "2026-12-30T10:00:00Z",
      }),
    ]
    const incoming = [
      makeItem({
        id: "id-1",
        reference_number: "2026001",
        title: "Updated title",
        submission_deadline: "2026-12-30T10:00:00Z",
      }),
      makeItem({
        id: "id-2",
        reference_number: "2026002",
        submission_deadline: "2026-12-20T10:00:00Z",
        categories: [
          {
            id: "cat-1",
            code: "photovoltaic_solar",
            name_fr: "Solaire",
            name_en: "Solar",
            name_ar: "شمسي",
          },
        ],
      }),
    ]

    const { items, insertedIds } = mergeLiveTenders(existing, incoming, "all")
    assert.equal(items.length, 2)
    assert.deepEqual(insertedIds, ["id-2"])
    assert.equal(items[0].reference_number, "2026002")
    assert.equal(items[1].title, "Updated title")

    const summary: {
      totalOpen: number
      uncategorizedCount: number
      categories: OpenTenderCategorySummary[]
    } = {
      totalOpen: 1,
      uncategorizedCount: 1,
      categories: [
        {
          id: "cat-1",
          code: "photovoltaic_solar",
          name_fr: "Solaire",
          name_en: "Solar",
          name_ar: "شمسي",
          count: 0,
        },
      ],
    }
    const updatedCounts = applyLiveCounts(summary, [incoming[1]])
    assert.equal(updatedCounts.totalOpen, 2)
    assert.equal(updatedCounts.categories[0].count, 1)
  })
})
