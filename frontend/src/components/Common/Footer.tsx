export function Footer() {
  const currentYear = new Date().getFullYear()

  return (
    <footer className="border-t bg-card/50 py-3 px-6">
      <div className="flex flex-col items-center justify-between gap-2 sm:flex-row">
        <p className="text-muted-foreground text-xs">
          ENERP Tender Intelligence &copy; {currentYear}
        </p>
        <p className="text-muted-foreground text-xs">
          Veille &amp; Analyse des Appels d&apos;Offres Publics
        </p>
      </div>
    </footer>
  )
}
