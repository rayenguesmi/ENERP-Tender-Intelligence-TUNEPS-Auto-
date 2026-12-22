import { zodResolver } from "@hookform/resolvers/zod"
import { useMutation, useQueryClient } from "@tanstack/react-query"
import { Plus } from "lucide-react"
import { useState } from "react"
import { useForm } from "react-hook-form"
import { z } from "zod"

import {
  type TenderCategoryPublic,
  type TenderCreate,
  type TenderStatus,
  TendersService,
} from "@/client"
import { Button } from "@/components/ui/button"
import {
  Dialog,
  DialogClose,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog"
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
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"
import useCustomToast from "@/hooks/useCustomToast"
import { handleError } from "@/utils"
import { TENDER_STATUS_OPTIONS } from "./constants"

const formSchema = z
  .object({
    title: z
      .string()
      .trim()
      .min(3, { message: "Le titre doit contenir au moins 3 caractères" })
      .max(500),
    reference_number: z
      .string()
      .trim()
      .min(1, { message: "Le numéro de référence est obligatoire" })
      .max(128),
    public_buyer: z
      .string()
      .trim()
      .min(2, { message: "L'acheteur public est obligatoire" })
      .max(255),
    category_id: z.string().optional(),
    status: z.string(),
    publication_date: z.string().optional(),
    submission_deadline: z.string().optional(),
    location: z.string().max(150).optional(),
    estimated_budget: z.string().optional(),
    currency: z.string().max(10).optional(),
    source_url: z.string().max(1024).optional(),
    source_reference: z.string().max(255).optional(),
    description: z.string().optional(),
    technical_notes: z.string().optional(),
  })
  .refine(
    (data) => {
      if (data.publication_date && data.submission_deadline) {
        return (
          new Date(data.submission_deadline) >= new Date(data.publication_date)
        )
      }
      return true
    },
    {
      message:
        "La date limite de soumission doit être postérieure à la date de publication",
      path: ["submission_deadline"],
    },
  )
  .refine(
    (data) => {
      if (!data.estimated_budget || data.estimated_budget.trim() === "") {
        return true
      }
      const n = Number(data.estimated_budget)
      return !Number.isNaN(n) && n >= 0
    },
    {
      message: "Le budget estimé doit être un nombre positif",
      path: ["estimated_budget"],
    },
  )

type FormData = z.infer<typeof formSchema>

interface CreateTenderDialogProps {
  categories: TenderCategoryPublic[]
}

export function CreateTenderDialog({ categories }: CreateTenderDialogProps) {
  const [isOpen, setIsOpen] = useState(false)
  const queryClient = useQueryClient()
  const { showSuccessToast, showErrorToast } = useCustomToast()

  const form = useForm<FormData>({
    resolver: zodResolver(formSchema),
    mode: "onBlur",
    defaultValues: {
      title: "",
      reference_number: "",
      public_buyer: "",
      category_id: "none",
      status: "new",
      publication_date: "",
      submission_deadline: "",
      location: "",
      estimated_budget: "",
      currency: "TND",
      source_url: "",
      source_reference: "",
      description: "",
      technical_notes: "",
    },
  })

  const mutation = useMutation({
    mutationFn: (body: TenderCreate) => TendersService.createTender({ body }),
    onSuccess: () => {
      showSuccessToast("Appel d'offres créé avec succès")
      form.reset()
      setIsOpen(false)
      queryClient.invalidateQueries({ queryKey: ["tenders"] })
      queryClient.invalidateQueries({ queryKey: ["dashboard-summary"] })
    },
    onError: handleError.bind(showErrorToast),
  })

  const onSubmit = (data: FormData) => {
    const payload: TenderCreate = {
      title: data.title.trim(),
      reference_number: data.reference_number.trim(),
      public_buyer: data.public_buyer.trim(),
      category_id:
        data.category_id && data.category_id !== "none"
          ? data.category_id
          : null,
      status: data.status as TenderStatus,
      publication_date: data.publication_date
        ? new Date(data.publication_date).toISOString()
        : null,
      submission_deadline: data.submission_deadline
        ? new Date(data.submission_deadline).toISOString()
        : null,
      location: data.location?.trim() || null,
      estimated_budget: data.estimated_budget?.trim()
        ? Number(data.estimated_budget)
        : null,
      currency: data.currency?.trim() || "TND",
      source_name: "manual",
      source_url: data.source_url?.trim() || null,
      source_reference: data.source_reference?.trim() || null,
      description: data.description?.trim() || null,
      technical_notes: data.technical_notes?.trim() || null,
    }
    mutation.mutate(payload)
  }

  return (
    <Dialog open={isOpen} onOpenChange={setIsOpen}>
      <DialogTrigger asChild>
        <Button>
          <Plus className="mr-2 size-4" />
          Nouvel appel d&apos;offres
        </Button>
      </DialogTrigger>
      <DialogContent className="max-h-[90vh] overflow-y-auto sm:max-w-2xl">
        <DialogHeader>
          <DialogTitle>Créer un appel d&apos;offres</DialogTitle>
          <DialogDescription>
            Enregistrez un appel d&apos;offres manuellement dans le référentiel
            ENERP.
          </DialogDescription>
        </DialogHeader>
        <Form {...form}>
          <form onSubmit={form.handleSubmit(onSubmit)} className="space-y-4">
            <FormField
              control={form.control}
              name="title"
              render={({ field }) => (
                <FormItem>
                  <FormLabel>
                    Titre <span className="text-destructive">*</span>
                  </FormLabel>
                  <FormControl>
                    <Input
                      placeholder="Ex: Fourniture et installation d'une centrale solaire photovoltaïque"
                      {...field}
                    />
                  </FormControl>
                  <FormMessage />
                </FormItem>
              )}
            />

            <div className="grid gap-4 sm:grid-cols-2">
              <FormField
                control={form.control}
                name="reference_number"
                render={({ field }) => (
                  <FormItem>
                    <FormLabel>
                      Numéro de référence{" "}
                      <span className="text-destructive">*</span>
                    </FormLabel>
                    <FormControl>
                      <Input placeholder="Ex: AO-2026-045" {...field} />
                    </FormControl>
                    <FormMessage />
                  </FormItem>
                )}
              />

              <FormField
                control={form.control}
                name="public_buyer"
                render={({ field }) => (
                  <FormItem>
                    <FormLabel>
                      Acheteur public{" "}
                      <span className="text-destructive">*</span>
                    </FormLabel>
                    <FormControl>
                      <Input
                        placeholder="Ex: STEG / SONEDE / CRDA"
                        {...field}
                      />
                    </FormControl>
                    <FormMessage />
                  </FormItem>
                )}
              />
            </div>

            <div className="grid gap-4 sm:grid-cols-2">
              <FormField
                control={form.control}
                name="category_id"
                render={({ field }) => (
                  <FormItem>
                    <FormLabel>Catégorie ENERP</FormLabel>
                    <Select value={field.value} onValueChange={field.onChange}>
                      <FormControl>
                        <SelectTrigger>
                          <SelectValue placeholder="Sélectionner une catégorie" />
                        </SelectTrigger>
                      </FormControl>
                      <SelectContent>
                        <SelectItem value="none">Non classifié</SelectItem>
                        {categories.map((cat) => (
                          <SelectItem key={cat.id} value={cat.id}>
                            {cat.name_fr}
                          </SelectItem>
                        ))}
                      </SelectContent>
                    </Select>
                    <FormMessage />
                  </FormItem>
                )}
              />

              <FormField
                control={form.control}
                name="status"
                render={({ field }) => (
                  <FormItem>
                    <FormLabel>Statut</FormLabel>
                    <Select value={field.value} onValueChange={field.onChange}>
                      <FormControl>
                        <SelectTrigger>
                          <SelectValue />
                        </SelectTrigger>
                      </FormControl>
                      <SelectContent>
                        {TENDER_STATUS_OPTIONS.map((opt) => (
                          <SelectItem key={opt.value} value={opt.value}>
                            {opt.label}
                          </SelectItem>
                        ))}
                      </SelectContent>
                    </Select>
                    <FormMessage />
                  </FormItem>
                )}
              />
            </div>

            <div className="grid gap-4 sm:grid-cols-2">
              <FormField
                control={form.control}
                name="publication_date"
                render={({ field }) => (
                  <FormItem>
                    <FormLabel>Date de publication</FormLabel>
                    <FormControl>
                      <Input type="datetime-local" {...field} />
                    </FormControl>
                    <FormMessage />
                  </FormItem>
                )}
              />

              <FormField
                control={form.control}
                name="submission_deadline"
                render={({ field }) => (
                  <FormItem>
                    <FormLabel>Date limite de soumission</FormLabel>
                    <FormControl>
                      <Input type="datetime-local" {...field} />
                    </FormControl>
                    <FormMessage />
                  </FormItem>
                )}
              />
            </div>

            <div className="grid gap-4 sm:grid-cols-3">
              <FormField
                control={form.control}
                name="location"
                render={({ field }) => (
                  <FormItem>
                    <FormLabel>Gouvernorat / Lieu</FormLabel>
                    <FormControl>
                      <Input placeholder="Ex: Tunis, Sfax, Gabès" {...field} />
                    </FormControl>
                    <FormMessage />
                  </FormItem>
                )}
              />

              <FormField
                control={form.control}
                name="estimated_budget"
                render={({ field }) => (
                  <FormItem>
                    <FormLabel>Budget estimé</FormLabel>
                    <FormControl>
                      <Input
                        type="number"
                        step="0.001"
                        min="0"
                        placeholder="Optionnel"
                        {...field}
                      />
                    </FormControl>
                    <FormMessage />
                  </FormItem>
                )}
              />

              <FormField
                control={form.control}
                name="currency"
                render={({ field }) => (
                  <FormItem>
                    <FormLabel>Devise</FormLabel>
                    <FormControl>
                      <Input placeholder="TND" {...field} />
                    </FormControl>
                    <FormMessage />
                  </FormItem>
                )}
              />
            </div>

            <div className="grid gap-4 sm:grid-cols-2">
              <FormField
                control={form.control}
                name="source_url"
                render={({ field }) => (
                  <FormItem>
                    <FormLabel>URL source</FormLabel>
                    <FormControl>
                      <Input placeholder="https://..." {...field} />
                    </FormControl>
                    <FormMessage />
                  </FormItem>
                )}
              />

              <FormField
                control={form.control}
                name="source_reference"
                render={({ field }) => (
                  <FormItem>
                    <FormLabel>Référence source</FormLabel>
                    <FormControl>
                      <Input
                        placeholder="Identifiant portail source"
                        {...field}
                      />
                    </FormControl>
                    <FormMessage />
                  </FormItem>
                )}
              />
            </div>

            <FormField
              control={form.control}
              name="description"
              render={({ field }) => (
                <FormItem>
                  <FormLabel>Description</FormLabel>
                  <FormControl>
                    <textarea
                      rows={3}
                      className="border-input bg-background placeholder:text-muted-foreground focus-visible:border-ring focus-visible:ring-ring/50 flex w-full rounded-md border px-3 py-2 text-sm shadow-xs outline-none focus-visible:ring-[3px]"
                      placeholder="Objet détaillé, lots et périmètre..."
                      {...field}
                    />
                  </FormControl>
                  <FormMessage />
                </FormItem>
              )}
            />

            <FormField
              control={form.control}
              name="technical_notes"
              render={({ field }) => (
                <FormItem>
                  <FormLabel>Notes techniques initiales</FormLabel>
                  <FormControl>
                    <textarea
                      rows={2}
                      className="border-input bg-background placeholder:text-muted-foreground focus-visible:border-ring focus-visible:ring-ring/50 flex w-full rounded-md border px-3 py-2 text-sm shadow-xs outline-none focus-visible:ring-[3px]"
                      placeholder="Observations techniques ou équipements clés..."
                      {...field}
                    />
                  </FormControl>
                  <FormMessage />
                </FormItem>
              )}
            />

            <DialogFooter>
              <DialogClose asChild>
                <Button
                  type="button"
                  variant="outline"
                  disabled={mutation.isPending}
                >
                  Annuler
                </Button>
              </DialogClose>
              <LoadingButton type="submit" loading={mutation.isPending}>
                Enregistrer
              </LoadingButton>
            </DialogFooter>
          </form>
        </Form>
      </DialogContent>
    </Dialog>
  )
}
