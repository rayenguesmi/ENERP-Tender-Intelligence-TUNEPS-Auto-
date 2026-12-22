export interface DashboardCategoryCount {
  code: string
  name_fr: string
  count: number
}

export interface DashboardBuyerCount {
  public_buyer: string
  count: number
}

export interface DashboardSummary {
  total_tenders: number
  new_tenders: number
  relevant_opportunities: number
  tenders_requiring_review: number
  upcoming_deadlines: number
  expired_tenders: number
  demo_tenders_count: number
  by_category: DashboardCategoryCount[]
  by_public_buyer: DashboardBuyerCount[]
  last_sync_at: string | null
  last_sync_status: string | null
  last_sync_source: string | null
}
