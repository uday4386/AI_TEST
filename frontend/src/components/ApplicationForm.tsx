import { useMutation, useQueryClient } from '@tanstack/react-query'
import { zodResolver } from '@hookform/resolvers/zod'
import { useForm } from 'react-hook-form'
import { asApiError } from '../api/client'
import { applicationsApi } from '../api/endpoints'
import type { ApplicationCreatePayload } from '../api/endpoints'
import type { Application } from '../api/types'
import {
  applicationFormSchema,
  fromListField,
  toListField,
  type ApplicationFormValues,
} from '../lib/validation'
import { Field } from './Field'
import { Modal } from './Modal'
import { useToast } from './toasts'

interface ApplicationFormProps {
  /** Pass the application to edit; omit for the create dialog. */
  app?: Application
  onClose: () => void
}

/** Register/edit dialog. Scope fields are optional: empty means "derive
 * from base URL" on create and "keep current" on edit. */
export function ApplicationForm({ app, onClose }: ApplicationFormProps) {
  const queryClient = useQueryClient()
  const toast = useToast()
  const {
    register,
    handleSubmit,
    setError,
    formState: { errors },
  } = useForm<ApplicationFormValues>({
    resolver: zodResolver(applicationFormSchema),
    defaultValues: app
      ? {
          name: app.name,
          base_url: app.base_url,
          description: app.description ?? '',
          allowed_hosts: fromListField(app.scope?.allowed_hosts),
          path_prefixes: fromListField(app.scope?.path_prefixes),
        }
      : {
          name: '',
          base_url: '',
          description: '',
          allowed_hosts: '',
          path_prefixes: '',
        },
  })

  const mutation = useMutation({
    mutationFn: (payload: ApplicationCreatePayload): Promise<Application> =>
      app
        ? applicationsApi.update(app.id, payload)
        : applicationsApi.create(payload),
    onSuccess: (data) => {
      queryClient.invalidateQueries({ queryKey: ['applications'] })
      toast.notifySuccess(
        app ? 'Application updated' : 'Application registered',
        app
          ? data.name
          : `${data.name} — next: open the app to store login credentials (write-only, encrypted).`,
      )
      onClose()
    },
    onError: (error) => {
      const apiError = asApiError(error)
      if (apiError?.code === 'duplicate_name') {
        setError('name', { message: apiError.message })
      } else if (
        apiError?.code === 'invalid_target_url' ||
        apiError?.code === 'scope_violation'
      ) {
        setError('base_url', { message: apiError.message })
      }
      toast.notifyError(error)
    },
  })

  function onSubmit(values: ApplicationFormValues) {
    const payload: ApplicationCreatePayload = {
      name: values.name,
      base_url: values.base_url,
    }
    if (values.description) {
      payload.description = values.description
    }
    const allowedHosts = toListField(values.allowed_hosts)
    const pathPrefixes = toListField(values.path_prefixes)
    if (allowedHosts.length > 0 || pathPrefixes.length > 0) {
      payload.scope = {
        allowed_hosts: allowedHosts,
        path_prefixes: pathPrefixes,
      }
    }
    mutation.mutate(payload)
  }

  return (
    <Modal
      title={app ? `Edit “${app.name}”` : 'Register application'}
      onClose={onClose}
      wide
      footer={
        <>
          <button
            type="button"
            className="btn btn-secondary"
            onClick={onClose}
            disabled={mutation.isPending}
          >
            Cancel
          </button>
          <button
            type="button"
            className="btn btn-primary"
            disabled={mutation.isPending}
            onClick={handleSubmit(onSubmit)}
          >
            {mutation.isPending
              ? 'Saving…'
              : app
                ? 'Save changes'
                : 'Register application'}
          </button>
        </>
      }
    >
      <form onSubmit={handleSubmit(onSubmit)} noValidate>
        <Field label="Name" htmlFor="app-name" required error={errors.name?.message}>
          <input
            id="app-name"
            className={errors.name ? 'input input-error' : 'input'}
            placeholder="Acme Demo (target)"
            {...register('name')}
          />
        </Field>
        <Field
          label="Base URL"
          htmlFor="app-base-url"
          required
          error={errors.base_url?.message}
          hint="Absolute http(s) URL. localhost, private-network and authorised dev hosts are all accepted; cloud metadata endpoints are blocked."
        >
          <input
            id="app-base-url"
            className={errors.base_url ? 'input input-error' : 'input'}
            placeholder="http://127.0.0.1:9000"
            {...register('base_url')}
          />
        </Field>
        <Field
          label="Description"
          htmlFor="app-description"
          error={errors.description?.message}
        >
          <textarea
            id="app-description"
            className="input"
            rows={2}
            placeholder="What this application is (optional)"
            {...register('description')}
          />
        </Field>
        <p className="field-hint">
          Any absolute http(s) web link works — localhost, private-network or
          public URLs. Login credentials are stored separately on the
          application&apos;s detail page (write-only, encrypted at rest).
        </p>
        <details className="advanced">
          <summary>Scope restrictions (optional)</summary>
          <Field
            label="Allowed hosts"
            htmlFor="app-hosts"
            hint="One per line (or comma-separated). Matches exactly or as *.example.com wildcards. Empty = derived from the base URL host on create; keeps current scope on edit."
          >
            <textarea
              id="app-hosts"
              className="input"
              rows={2}
              {...register('allowed_hosts')}
            />
          </Field>
          <Field
            label="Path prefixes"
            htmlFor="app-prefixes"
            hint="Restrict testing to paths below these prefixes (optional)."
          >
            <textarea
              id="app-prefixes"
              className="input"
              rows={2}
              {...register('path_prefixes')}
            />
          </Field>
        </details>
      </form>
    </Modal>
  )
}
