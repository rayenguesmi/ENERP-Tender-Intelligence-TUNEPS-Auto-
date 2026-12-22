import { createContext, useContext, useEffect, useState } from "react"
import { ar } from "./ar"
import { en } from "./en"
import { fr } from "./fr"
import type { Locale, TranslationMessages } from "./types"

const DICTIONARIES: Record<Locale, TranslationMessages> = { fr, en, ar }
const STORAGE_KEY = "enerp_locale"

interface I18nContextValue {
  locale: Locale
  setLocale: (locale: Locale) => void
  t: TranslationMessages
  dir: "ltr" | "rtl"
}

const I18nContext = createContext<I18nContextValue>({
  locale: "fr",
  setLocale: () => {},
  t: fr,
  dir: "ltr",
})

export function I18nProvider({ children }: { children: React.ReactNode }) {
  const [locale, setLocaleState] = useState<Locale>(() => {
    const saved = localStorage.getItem(STORAGE_KEY)
    if (saved === "fr" || saved === "en" || saved === "ar") {
      return saved
    }
    return "fr"
  })

  const dir = locale === "ar" ? "rtl" : "ltr"

  useEffect(() => {
    localStorage.setItem(STORAGE_KEY, locale)
    document.documentElement.lang = locale
    document.documentElement.dir = dir
  }, [locale, dir])

  const setLocale = (nextLocale: Locale) => {
    setLocaleState(nextLocale)
  }

  return (
    <I18nContext.Provider
      value={{
        locale,
        setLocale,
        t: DICTIONARIES[locale],
        dir,
      }}
    >
      {children}
    </I18nContext.Provider>
  )
}

export function useI18n() {
  return useContext(I18nContext)
}

export type { Locale, TranslationMessages }
