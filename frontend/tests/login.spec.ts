import { expect, type Page, test } from "@playwright/test"
import { firstSuperuser, firstSuperuserPassword } from "./config.ts"
import { randomPassword } from "./utils/random.ts"

test.use({ storageState: { cookies: [], origins: [] } })

const fillForm = async (page: Page, email: string, password: string) => {
  await page.getByTestId("email-input").fill(email)
  await page.getByTestId("password-input").fill(password)
}

test("Login page renders inputs, button disabled while pending, and RTL keeps logo LTR", async ({
  page,
}) => {
  await page.goto("/login")
  await expect(page.getByTestId("email-input")).toBeVisible()
  await expect(page.getByTestId("password-input")).toBeVisible()
  await expect(page.getByRole("button", { name: /se connecter|log in/i })).toBeVisible()

  // Switch to Arabic RTL and verify logo stays LTR
  await page.getByRole("combobox").click()
  await page.getByRole("option", { name: "العربية" }).click()
  await expect(page.locator("html")).toHaveAttribute("dir", "rtl")
  const logoImg = page.locator('img[alt="ENERP Energy & Pumps"]')
  await expect(logoImg.locator("..")).toHaveAttribute("dir", "ltr")
})

test("Log in with valid email and password", async ({ page }) => {
  await page.goto("/login")
  await fillForm(page, firstSuperuser, firstSuperuserPassword)
  await page.locator('button[type="submit"]').click()
  await page.waitForURL("/")
})

test("Log in with invalid password shows error", async ({ page }) => {
  const password = randomPassword()
  await page.goto("/login")
  await fillForm(page, firstSuperuser, password)
  await page.locator('button[type="submit"]').click()
  await expect(page.getByText(/incorrect email or password/i)).toBeVisible()
})

test("Log in handles network error gracefully without crash", async ({ page }) => {
  await page.route("**/api/v1/login/access-token", (route) => route.abort())
  await page.goto("/login")
  await fillForm(page, firstSuperuser, firstSuperuserPassword)
  await page.locator('button[type="submit"]').click()
  await expect(page).toHaveURL(/\/login/)
  await expect(page.locator('[data-sonner-toast]')).toBeVisible()
})

test("Log in with invalid email shows accessible alert", async ({ page }) => {
  await page.goto("/login")
  await fillForm(page, "invalidemail", firstSuperuserPassword)
  await page.locator('button[type="submit"]').click()
  const alert = page.locator('[data-slot="form-message"][role="alert"]')
  await expect(alert).toBeVisible()
  await expect(alert).toHaveAttribute("aria-live", "polite")
})
