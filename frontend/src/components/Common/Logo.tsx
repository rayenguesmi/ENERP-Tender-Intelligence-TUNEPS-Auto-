import { Link } from "@tanstack/react-router"

import { cn } from "@/lib/utils"

interface LogoProps {
  variant?: "full" | "icon" | "responsive"
  tone?: "sidebar" | "auto"
  className?: string
  asLink?: boolean
}

export function Logo({
  variant = "full",
  tone = "sidebar",
  className,
  asLink = true,
}: LogoProps) {
  // The provided ENERP brand assets are designed for a pure black (#000000) background.
  // In light mode ("auto" tone outside the dark sidebar), keep a dark container behind the mark
  // so white "ENER" lettering maintains full contrast without altering the original asset.
  const darkSurfaceWrap =
    tone === "auto"
      ? "rounded-md bg-black px-2.5 py-1.5 dark:bg-transparent dark:p-0"
      : ""

  const iconMark = (
    <span
      dir="ltr"
      className={cn(
        "inline-flex shrink-0 items-center justify-center overflow-hidden rounded-md bg-black",
        className,
      )}
    >
      <img
        src="/assets/brand/icon.png"
        alt="ENERP Energy & Pumps"
        className="h-8 w-8 object-contain"
      />
    </span>
  )

  const fullMark = (
    <span
      dir="ltr"
      className={cn(
        "inline-flex shrink-0 items-center",
        darkSurfaceWrap,
        className,
      )}
    >
      <img
        src="/assets/brand/logo.png"
        alt="ENERP Energy & Pumps"
        className="h-9 w-auto object-contain"
      />
    </span>
  )

  const content =
    variant === "responsive" ? (
      <>
        <div className="group-data-[collapsible=icon]:hidden">{fullMark}</div>
        <div className="hidden group-data-[collapsible=icon]:block">
          {iconMark}
        </div>
      </>
    ) : variant === "full" ? (
      fullMark
    ) : (
      iconMark
    )

  if (!asLink) {
    return content
  }

  return (
    <Link to="/" className="inline-flex items-center focus-visible:outline-none">
      {content}
    </Link>
  )
}
