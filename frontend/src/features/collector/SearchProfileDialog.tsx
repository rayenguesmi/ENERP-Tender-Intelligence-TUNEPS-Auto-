import { useMutation, useQueryClient } from "@tanstack/react-query"
import { useEffect, useState } from "react"

import { type SearchProfilePublic, SearchProfilesService } from "@/client"
import { Button } from "@/components/ui/button"
import { Checkbox } from "@/components/ui/checkbox"
import {
  Dialog,
  DialogContent,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import useCustomToast from "@/hooks/useCustomToast"
import { useI18n } from "@/lib/i18n"

function splitCsv(raw: string): string[] {
  return raw
    .split(",")
    .map((s) => s.trim())
    .filter(Boolean)
}

interface SearchProfileDialogProps {
  open: boolean
  onOpenChange: (open: boolean) => void
  profile: SearchProfilePublic | null
  onSaved: (saved: SearchProfilePublic) => void
}

export function SearchProfileDialog({
  open,
  onOpenChange,
  profile,
  onSaved,
}: SearchProfileDialogProps) {
  const { t } = useI18n()
  const { showErrorToast, showSuccessToast } = useCustomToast()
  const queryClient = useQueryClient()

  const [name, setName] = useState("")
  const [keywordsFr, setKeywordsFr] = useState("")
  const [keywordsAr, setKeywordsAr] = useState("")
  const [keywordsEn, setKeywordsEn] = useState("")
  const [categoryCodes, setCategoryCodes] = useState("")
  const [buyersInclude, setBuyersInclude] = useState("")
  const [buyersExclude, setBuyersExclude] = useState("")
  const [locations, setLocations] = useState("")
  const [openOnly, setOpenOnly] = useState(true)
  const [isDefault, setIsDefault] = useState(false)
  const [notes, setNotes] = useState("")

  useEffect(() => {
    if (!open) return
    if (profile) {
      setName(profile.name)
      setKeywordsFr((profile.keywords_fr ?? []).join(", "))
      setKeywordsAr((profile.keywords_ar ?? []).join(", "))
      setKeywordsEn((profile.keywords_en ?? []).join(", "))
      setCategoryCodes((profile.category_codes ?? []).join(", "))
      setBuyersInclude((profile.buyers_include ?? []).join(", "))
      setBuyersExclude((profile.buyers_exclude ?? []).join(", "))
      setLocations((profile.locations ?? []).join(", "))
      setOpenOnly(profile.open_only)
      setIsDefault(profile.is_default)
      setNotes(profile.notes ?? "")
    } else {
      setName("")
      setKeywordsFr("")
      setKeywordsAr("")
      setKeywordsEn("")
      setCategoryCodes("")
      setBuyersInclude("")
      setBuyersExclude("")
      setLocations("")
      setOpenOnly(true)
      setIsDefault(false)
      setNotes("")
    }
  }, [open, profile])

  const saveMutation = useMutation<SearchProfilePublic>({
    mutationFn: async () => {
      const payload = {
        name: name.trim(),
        keywords_fr: splitCsv(keywordsFr),
        keywords_ar: splitCsv(keywordsAr),
        keywords_en: splitCsv(keywordsEn),
        category_codes: splitCsv(categoryCodes),
        buyers_include: splitCsv(buyersInclude),
        buyers_exclude: splitCsv(buyersExclude),
        locations: splitCsv(locations),
        open_only: openOnly,
        is_default: isDefault,
        notes: notes.trim() || null,
      }
      if (profile) {
        const res = await SearchProfilesService.profilesUpdateSearchProfile({
          path: { profile_id: profile.id },
          body: payload,
        })
        return res.data
      }
      const res = await SearchProfilesService.profilesCreateSearchProfile({
        body: payload,
      })
      return res.data
    },
    onSuccess: (saved) => {
      showSuccessToast(t.collector.profileSaved)
      queryClient.invalidateQueries({ queryKey: ["search-profiles"] })
      onSaved(saved)
      onOpenChange(false)
    },
    onError: (err: unknown) => {
      const detail =
        (err as { body?: { detail?: string } })?.body?.detail ??
        (err instanceof Error ? err.message : "Erreur lors de l'enregistrement")
      showErrorToast(detail)
    },
  })

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-h-[90vh] overflow-y-auto sm:max-w-xl">
        <DialogHeader>
          <DialogTitle>
            {profile ? t.collector.editProfile : t.collector.newProfile}
          </DialogTitle>
        </DialogHeader>
        <div className="space-y-3 py-2 text-sm">
          <div className="space-y-1">
            <Label htmlFor="sp-name">{t.collector.profileNameLabel}</Label>
            <Input
              id="sp-name"
              value={name}
              onChange={(e) => setName(e.target.value)}
            />
          </div>
          <div className="space-y-1">
            <Label htmlFor="sp-kw-fr">{t.collector.profileKeywordsFr}</Label>
            <Input
              id="sp-kw-fr"
              value={keywordsFr}
              onChange={(e) => setKeywordsFr(e.target.value)}
            />
          </div>
          <div className="space-y-1">
            <Label htmlFor="sp-kw-ar">{t.collector.profileKeywordsAr}</Label>
            <Input
              id="sp-kw-ar"
              value={keywordsAr}
              onChange={(e) => setKeywordsAr(e.target.value)}
            />
          </div>
          <div className="space-y-1">
            <Label htmlFor="sp-kw-en">{t.collector.profileKeywordsEn}</Label>
            <Input
              id="sp-kw-en"
              value={keywordsEn}
              onChange={(e) => setKeywordsEn(e.target.value)}
            />
          </div>
          <div className="grid gap-3 sm:grid-cols-2">
            <div className="space-y-1">
              <Label htmlFor="sp-cats">{t.collector.profileCategories}</Label>
              <Input
                id="sp-cats"
                value={categoryCodes}
                onChange={(e) => setCategoryCodes(e.target.value)}
              />
            </div>
            <div className="space-y-1">
              <Label htmlFor="sp-locs">{t.collector.profileLocations}</Label>
              <Input
                id="sp-locs"
                value={locations}
                onChange={(e) => setLocations(e.target.value)}
              />
            </div>
          </div>
          <div className="grid gap-3 sm:grid-cols-2">
            <div className="space-y-1">
              <Label htmlFor="sp-bin">{t.collector.profileBuyersInclude}</Label>
              <Input
                id="sp-bin"
                value={buyersInclude}
                onChange={(e) => setBuyersInclude(e.target.value)}
              />
            </div>
            <div className="space-y-1">
              <Label htmlFor="sp-bex">{t.collector.profileBuyersExclude}</Label>
              <Input
                id="sp-bex"
                value={buyersExclude}
                onChange={(e) => setBuyersExclude(e.target.value)}
              />
            </div>
          </div>
          <div className="space-y-1">
            <Label htmlFor="sp-notes">{t.collector.profileNotes}</Label>
            <Input
              id="sp-notes"
              value={notes}
              onChange={(e) => setNotes(e.target.value)}
            />
          </div>
          <div className="flex flex-wrap gap-6 pt-1">
            <div className="flex items-center gap-2">
              <Checkbox
                id="sp-open-only"
                checked={openOnly}
                onCheckedChange={(v) => setOpenOnly(Boolean(v))}
              />
              <Label htmlFor="sp-open-only" className="text-xs">
                {t.collector.profileOpenOnly}
              </Label>
            </div>
            <div className="flex items-center gap-2">
              <Checkbox
                id="sp-is-default"
                checked={isDefault}
                onCheckedChange={(v) => setIsDefault(Boolean(v))}
              />
              <Label htmlFor="sp-is-default" className="text-xs">
                {t.collector.profileIsDefault}
              </Label>
            </div>
          </div>
        </div>
        <DialogFooter>
          <Button
            type="button"
            variant="outline"
            onClick={() => onOpenChange(false)}
          >
            {t.collector.profileCancel}
          </Button>
          <Button
            type="button"
            disabled={saveMutation.isPending || name.trim().length < 2}
            onClick={() => saveMutation.mutate()}
          >
            {t.collector.profileSave}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
