import type { CollectionRunPublic, CollectorStatusPublic } from "@/client"
import type { TranslationMessages } from "@/lib/i18n/types"

export interface CollectorBannerState {
  disabledMessage: string | null
  insufficientRoleMessage: string | null
  blockedMessage: string | null
  runErrorMessage: string | null
}

export function buildCollectorBanners(params: {
  statusData?: CollectorStatusPublic
  activeRun: CollectionRunPublic | null
  canTrigger: boolean
  roleName: string
  triggerErrorMessage: string | null
  messages: TranslationMessages["collector"]
}): CollectorBannerState {
  const {
    statusData,
    activeRun,
    canTrigger,
    roleName,
    triggerErrorMessage,
    messages,
  } = params

  const disabledMessage =
    statusData && !statusData.enabled ? messages.disabledBanner : null

  const currentRole = roleName.trim() || messages.unknownRole
  const insufficientRoleMessage = !canTrigger
    ? `${messages.forbiddenTrigger} ${messages.currentRolePrefix} ${currentRole}.`
    : null

  const blockedMessage = statusData?.is_blocked
    ? activeRun?.status === "blocked" && activeRun.error_message
      ? `${messages.blockedBanner} (${activeRun.error_message})`
      : messages.blockedBanner
    : null

  let runErrorMessage: string | null = null
  if (triggerErrorMessage) {
    runErrorMessage = `${messages.runErrorPrefix} ${triggerErrorMessage}`
  } else if (activeRun?.status === "failed") {
    const detail = activeRun.error_message || messages.runFailedFallback
    runErrorMessage = `${messages.runErrorPrefix} ${detail}`
  }

  return {
    disabledMessage,
    insufficientRoleMessage,
    blockedMessage,
    runErrorMessage,
  }
}
