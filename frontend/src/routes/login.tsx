import { zodResolver } from "@hookform/resolvers/zod"
import {
  createFileRoute,
  Link as RouterLink,
  redirect,
} from "@tanstack/react-router"
import { useForm } from "react-hook-form"
import { z } from "zod"

import type { Body_login_login_access_token as AccessToken } from "@/client"
import { AuthLayout } from "@/components/Common/AuthLayout"
import {
  Form,
  FormControl,
  FormField,
  FormItem,
  FormLabel,
  FormMessage,
} from "@/components/ui/form"
import { Input } from "@/components/ui/input"
import { LoadingButton } from "@/components/ui/loading-button"
import { PasswordInput } from "@/components/ui/password-input"
import useAuth, { isLoggedIn } from "@/hooks/useAuth"
import { useI18n } from "@/lib/i18n"

const formSchema = z.object({
  username: z.email({ message: "Adresse e-mail invalide" }),
  password: z
    .string()
    .min(1, { message: "Mot de passe requis" })
    .min(8, { message: "Au moins 8 caractères requis" }),
}) satisfies z.ZodType<AccessToken>

type FormData = z.infer<typeof formSchema>

export const Route = createFileRoute("/login")({
  component: Login,
  beforeLoad: async () => {
    if (isLoggedIn()) {
      throw redirect({
        to: "/",
      })
    }
  },
  head: () => ({
    meta: [
      {
        title: "Connexion - ENERP Tender Intelligence",
      },
    ],
  }),
})

function Login() {
  const { loginMutation } = useAuth()
  const { t } = useI18n()
  const form = useForm<FormData>({
    resolver: zodResolver(formSchema),
    mode: "onBlur",
    criteriaMode: "all",
    defaultValues: {
      username: "",
      password: "",
    },
  })

  const onSubmit = (data: FormData) => {
    if (loginMutation.isPending) return
    loginMutation.mutate(data)
  }

  return (
    <AuthLayout>
      <Form {...form}>
        <form
          onSubmit={form.handleSubmit(onSubmit)}
          className="flex flex-col gap-6"
        >
          <div className="flex flex-col gap-1.5 text-start">
            <h1 className="font-display text-xl font-bold tracking-wide uppercase">
              {t.auth.loginTitle}
            </h1>
            <p className="text-xs text-muted-foreground">
              {t.auth.loginSubtitle}
            </p>
          </div>

          <div className="grid gap-4">
            <FormField
              control={form.control}
              name="username"
              render={({ field }) => (
                <FormItem>
                  <FormLabel>{t.auth.emailLabel}</FormLabel>
                  <FormControl>
                    <Input
                      data-testid="email-input"
                      placeholder="nom@enerp.tn"
                      type="email"
                      autoComplete="email"
                      {...field}
                    />
                  </FormControl>
                  <FormMessage className="text-xs" />
                </FormItem>
              )}
            />

            <FormField
              control={form.control}
              name="password"
              render={({ field }) => (
                <FormItem>
                  <div className="flex items-center justify-between gap-2">
                    <FormLabel>{t.auth.passwordLabel}</FormLabel>
                    <RouterLink
                      to="/recover-password"
                      className="text-xs text-muted-foreground underline-offset-4 transition-colors duration-150 hover:text-primary hover:underline"
                    >
                      {t.auth.forgotPassword}
                    </RouterLink>
                  </div>
                  <FormControl>
                    <PasswordInput
                      data-testid="password-input"
                      placeholder="••••••••"
                      autoComplete="current-password"
                      {...field}
                    />
                  </FormControl>
                  <FormMessage className="text-xs" />
                </FormItem>
              )}
            />

            <LoadingButton
              type="submit"
              className="mt-1 h-10 w-full font-semibold"
              loading={loginMutation.isPending}
            >
              {t.auth.loginButton}
            </LoadingButton>
          </div>
        </form>
      </Form>
    </AuthLayout>
  )
}
