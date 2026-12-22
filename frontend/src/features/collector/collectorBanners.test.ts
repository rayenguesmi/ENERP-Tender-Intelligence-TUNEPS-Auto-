import assert from "node:assert/strict"
import { describe, it } from "node:test"

import type { CollectionRunPublic, CollectorStatusPublic } from "../../client"
import { en } from "../../lib/i18n/en.ts"
import { fr } from "../../lib/i18n/fr.ts"
import { buildCollectorBanners } from "./collectorBanners.ts"

function makeRun(
  overrides: Partial<CollectionRunPublic> = {},
): CollectionRunPublic {
  return {
    id: "00000000-0000-0000-0000-000000000001",
    source_name: "tuneps",
    status: "success",
    started_at: "2026-12-10T10:00:00Z",
    finished_at: "2026-12-10T10:00:05Z",
    tenders_found: 0,
    tenders_created: 0,
    tenders_updated: 0,
    tenders_skipped: 0,
    error_message: null,
    details: {},
    ...overrides,
  }
}

function makeStatus(
  overrides: Partial<CollectorStatusPublic> = {},
): CollectorStatusPublic {
  return {
    enabled: true,
    is_running: false,
    is_blocked: false,
    latest_run: null,
    last_success_at: null,
    recent_runs: [],
    ...overrides,
  }
}

describe("buildCollectorBanners", () => {
  it("distinguishes disabled by configuration from insufficient role", () => {
    const result = buildCollectorBanners({
      statusData: makeStatus({ enabled: false }),
      activeRun: null,
      canTrigger: true,
      roleName: "administrator",
      triggerErrorMessage: null,
      messages: fr.collector,
    })
    assert.ok(result.disabledMessage?.includes("TUNEPS_COLLECTOR_ENABLED=true"))
    assert.ok(result.disabledMessage?.includes("redémarrez"))
    assert.equal(result.insufficientRoleMessage, null)
  })

  it("displays current user role when role is insufficient", () => {
    const result = buildCollectorBanners({
      statusData: makeStatus({ enabled: true }),
      activeRun: null,
      canTrigger: false,
      roleName: "read_only",
      triggerErrorMessage: null,
      messages: fr.collector,
    })
    assert.equal(result.disabledMessage, null)
    assert.ok(result.insufficientRoleMessage?.includes("Droits insuffisants"))
    assert.ok(
      result.insufficientRoleMessage?.includes("Rôle actuel : read_only"),
    )
  })

  it("displays blocked banner when TUNEPS blocks access", () => {
    const blockedRun = makeRun({
      status: "blocked",
      error_message: "HTTP 403 reçu de TUNEPS",
    })
    const result = buildCollectorBanners({
      statusData: makeStatus({
        enabled: true,
        is_blocked: true,
        latest_run: blockedRun,
      }),
      activeRun: blockedRun,
      canTrigger: true,
      roleName: "commercial_manager",
      triggerErrorMessage: null,
      messages: fr.collector,
    })
    assert.ok(result.blockedMessage?.includes("Accès bloqué par TUNEPS"))
    assert.ok(result.blockedMessage?.includes("HTTP 403 reçu de TUNEPS"))
    assert.equal(result.runErrorMessage, null)
  })

  it("displays exact run error_message on failed run", () => {
    const failedRun = makeRun({
      status: "failed",
      error_message: "Timeout réseau lors de l'appel /bid/master/data",
    })
    const result = buildCollectorBanners({
      statusData: makeStatus({
        enabled: true,
        latest_run: failedRun,
      }),
      activeRun: failedRun,
      canTrigger: true,
      roleName: "administrator",
      triggerErrorMessage: null,
      messages: en.collector,
    })
    assert.ok(result.runErrorMessage?.includes("Collection failed:"))
    assert.ok(
      result.runErrorMessage?.includes(
        "Timeout réseau lors de l'appel /bid/master/data",
      ),
    )
  })
})
