import { zodResolver } from "@hookform/resolvers/zod"
import { useMutation, useQueryClient } from "@tanstack/react-query"
import { Pencil, Wrench } from "lucide-react"
import { useEffect, useState } from "react"
import { useForm } from "react-hook-form"
import { z } from "zod"

import {
  type TenderCategoryPublic,
  type TenderDetailPublic,
  type TenderStatus,
  TendersService,
  type TenderTechnicalUpdate,
  type TenderUpdateRequest,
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
import { TENDER_STATUS_OPTIONS, toDatetimeLocalInput } from "./constants"

const fullEditSchema = z
  .object({
    title: z.string().trim().min(3).max(500),
    reference_number: z.string().trim().min(1).max(128),
    public_buyer: z.string().trim().min(2).max(255),
    category_id: z.string(),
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

type FullEditData = z.infer<typeof fullEditSchema>

interface EditTenderDialogProps {
  tender: TenderDetailPublic
  categories: TenderCategoryPublic[]
  mode: "full" | "technical"
}

export function EditTenderDialog({
  tender,
  categories,
  mode,
}: EditTenderDialogProps) {
  const [isOpen, setIsOpen] = useState(false)
  const queryClient = useQueryClient()
  const { showSuccessToast, showErrorToast } = useCustomToast()

  const form = useForm<FullEditData>({
    resolver: zodResolver(fullEditSchema),
    defaultValues: {
      title: tender.title,
      reference_number: tender.reference_number,
      public_buyer: tender.public_buyer,
      category_id: tender.category_id ?? "none",
      status: tender.status ?? "new",
      publication_date: toDatetimeLocalInput(tender.publication_date),
      submission_deadline: toDatetimeLocalInput(tender.submission_deadline),
      location: tender.location ?? "",
      estimated_budget: tender.estimated_budget ?? "",
      currency: tender.currency ?? "TND",
      source_url: tender.source_url ?? "",
      source_reference: tender.source_reference ?? "",
      description: tender.description ?? "",
      technical_notes: tender.technical_notes ?? "",
    },
  })

  useEffect(() => {
    if (isOpen) {
      form.reset({
        title: tender.title,
        reference_number: tender.reference_number,
        public_buyer: tender.public_buyer,
        category_id: tender.category_id ?? "none",
        status: tender.status ?? "new",
        publication_date: toDatetimeLocalInput(tender.publication_date),
        submission_deadline: toDatetimeLocalInput(tender.submission_deadline),
        location: tender.location ?? "",
        estimated_budget: tender.estimated_budget ?? "",
        currency: tender.currency ?? "TND",
        source_url: tender.source_url ?? "",
        source_reference: tender.source_reference ?? "",
        description: tender.description ?? "",
        technical_notes: tender.technical_notes ?? "",
      })
    }
  }, [isOpen, tender, form])

  const mutation = useMutation({
    mutationFn: async (data: FullEditData) => {
      if (mode === "technical") {
        const body: TenderTechnicalUpdate = {
          category_id: data.category_id !== "none" ? data.category_id : null,
          description: data.description?.trim() || null,
          technical_notes: data.technical_notes?.trim() || null,
        }
        return TendersService.updateTenderTechnical({
          path: { tender_id: tender.id },
          body,
        })
      }
      const body: TenderUpdateRequest = {
        title: data.title.trim(),
        reference_number: data.reference_number.trim(),
        public_buyer: data.public_buyer.trim(),
        category_id: data.category_id !== "none" ? data.category_id : null,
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
        source_url: data.source_url?.trim() || null,
        source_reference: data.source_reference?.trim() || null,
        description: data.description?.trim() || null,
        technical_notes: data.technical_notes?.trim() || null,
      }
      return TendersService.updateTender({
        path: { tender_id: tender.id },
        body,
      })
    },
    onSuccess: () => {
      showSuccessToast("Modifications enregistrées dans l'historique")
      setIsOpen(false)
      queryClient.invalidateQueries({ queryKey: ["tender", tender.id] })
      queryClient.invalidateQueries({ queryKey: ["tenders"] })
      queryClient.invalidateQueries({ queryKey: ["dashboard-summary"] })
    },
    onError: handleError.bind(showErrorToast),
  })

  return (
    <Dialog open={isOpen} onOpenChange={setIsOpen}>
      <DialogTrigger asChild>
        <Button
          variant={mode === "technical" ? "outline" : "default"}
          size="sm"
        >
          {mode === "technical" ? (
            <>
              <Wrench className="mr-2 size-4" />
              Mettre à jour la fiche technique
            </>
          ) : (
            <>
              <Pencil className="mr-2 size-4" />
              Modifier
            </>
          )}
        </Button>
      </DialogTrigger>
      <DialogContent className="max-h-[90vh] overflow-y-auto sm:max-w-2xl">
        <DialogHeader>
          <DialogTitle>
            {mode === "technical"
              ? "Mise à jour technique de l'appel d'offres"
              : "Modifier l'appel d'offres"}
          </DialogTitle>
          <DialogDescription>
            Toute modification est tracée de manière immuable dans
            l&apos;historique.
          </DialogDescription>
        </DialogHeader>
        <Form {...form}>
          <form
            onSubmit={form.handleSubmit((data) => mutation.mutate(data))}
            className="space-y-4"
          >
            {mode === "full" && (
              <>
                <FormField
                  control={form.control}
                  name="title"
                  render={({ field }) => (
                    <FormItem>
                      <FormLabel>Titre *</FormLabel>
                      <FormControl>
                        <Input {...field} />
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
                        <FormLabel>Numéro de référence *</FormLabel>
                        <FormControl>
                          <Input {...field} />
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
                        <FormLabel>Acheteur public *</FormLabel>
                        <FormControl>
                          <Input {...field} />
                        </FormControl>
                        <FormMessage />
                      </FormItem>
                    )}
                  />
                </div>
              </>
            )}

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
                          <SelectValue />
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

              {mode === "full" && (
                <FormField
                  control={form.control}
                  name="status"
                  render={({ field }) => (
                    <FormItem>
                      <FormLabel>Statut</FormLabel>
                      <Select
                        value={field.value}
                        onValueChange={field.onChange}
                      >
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
              )}
            </div>

            {mode === "full" && (
              <>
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
                        <FormLabel>Date limite</FormLabel>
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
                        <FormLabel>Lieu</FormLabel>
                        <FormControl>
                          <Input {...field} />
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
                          <Input {...field} />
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
                          <Input {...field} />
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
                          <Input {...field} />
                        </FormControl>
                        <FormMessage />
                      </FormItem>
                    )}
                  />
                </div>
              </>
            )}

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
                  <FormLabel>Notes techniques</FormLabel>
                  <FormControl>
                    <textarea
                      rows={3}
                      className="border-input bg-background placeholder:text-muted-foreground focus-visible:border-ring focus-visible:ring-ring/50 flex w-full rounded-md border px-3 py-2 text-sm shadow-xs outline-none focus-visible:ring-[3px]"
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
