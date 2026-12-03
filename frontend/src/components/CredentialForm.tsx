import { useMutation, useQueryClient } from '@tanstack/react-query'
import { zodResolver } from '@hookform/resolvers/zod'
import { useForm } from 'react-hook-form'
import { useMemo } from 'react'
import {
  credentialsApi,
  type CredentialCreatePayload,
  type CredentialUpdatePayload,
} from '../api/endpoints'
import type { Credential } from '../api/types'
import {
  credentialFormSchema,
  type CredentialFormValues,
} from '../lib/validation'
import { Field } from './Field'
import { Modal } from './Modal'
import { SecretInput } from './SecretInput'
import { useToast } from './toasts'

interface CredentialFormProps {
  mode: 'create' | 'edit'
  applicationId: string
  /** Required when `mode === 'edit'`. */
  credential?: Credential
  onClose: () => void
}

/**
 * Store/update a vault credential. The password is write-only: it is
 * encrypted before storage and never returned by the API, so editing with a
 * blank password keeps the stored secret.
 */
export function CredentialForm({
  mode,
  applicationId,
  credential,
  onClose,
}: CredentialFormProps) {
  const queryClient = useQueryClient()
  const toast = useToast()
  const schema = useMemo(
    () => credentialFormSchema(mode === 'create'),
    [mode],
  )
  const {
    register,
    handleSubmit,
    formState: { errors },
  } = useForm<CredentialFormValues>({
    resolver: zodResolver(schema),
    defaultValues: credential
      ? {
          label: credential.label,
          username: credential.username,
          auth_type: credential.auth_type as CredentialFormValues['auth_type'],
          password: '',
        }
      : { label: '', username: '', auth_type: 'password', password: '' },
  })

  const mutation = useMutation({
    mutationFn: async (values: CredentialFormValues) => {
      if (credential) {
        const payload: CredentialUpdatePayload = {
          label: values.label,
          username: values.username,
          auth_type: values.auth_type,
        }
        if (values.password) {
          payload.password = values.password
        }
        return credentialsApi.update(applicationId, credential.id, payload)
      }
      const payload: CredentialCreatePayload = {
        label: values.label,
        username: values.username,
        auth_type: values.auth_type,
        password: values.password,
      }
      return credentialsApi.create(applicationId, payload)
    },
    onSuccess: (data) => {
      queryClient.invalidateQueries({ queryKey: ['applications'] })
      toast.notifySuccess(
        credential ? 'Credential updated' : 'Credential stored',
        `${data.label} (${data.username}) — encrypted at rest`,
      )
      onClose()
    },
    onError: (error) => toast.notifyError(error),
  })

  return (
    <Modal
      title={credential ? `Edit credential “${credential.label}”` : 'Add credential'}
      onClose={onClose}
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
            onClick={handleSubmit((values) => mutation.mutate(values))}
          >
            {mutation.isPending
              ? 'Saving…'
              : credential
                ? 'Save changes'
                : 'Store credential'}
          </button>
        </>
      }
    >
      <form noValidate>
        <p className="form-note">
          Secrets are encrypted (Fernet) before storage and are{' '}
          <strong>write-only</strong>: the API never returns them, and this
          form is the only place they exist in plaintext.
        </p>
        <Field
          label="Label"
          htmlFor="cred-label"
          required
          error={errors.label?.message}
          hint="Human-readable name, e.g. “main tester account”."
        >
          <input
            id="cred-label"
            className={errors.label ? 'input input-error' : 'input'}
            placeholder="demo user"
            {...register('label')}
          />
        </Field>
        <Field
          label="Username"
          htmlFor="cred-username"
          required
          error={errors.username?.message}
        >
          <input
            id="cred-username"
            className={errors.username ? 'input input-error' : 'input'}
            placeholder="demo@acme.local"
            {...register('username')}
          />
        </Field>
        <Field
          label="Auth type"
          htmlFor="cred-auth-type"
          error={errors.auth_type?.message}
          hint="How the runner will use the secret (form login, HTTP Basic, or bearer token). Execution arrives in M4."
        >
          <select
            id="cred-auth-type"
            className="input"
            {...register('auth_type')}
          >
            <option value="password">password (form login)</option>
            <option value="basic">basic (HTTP Basic auth)</option>
            <option value="token">token (bearer header)</option>
          </select>
        </Field>
        <Field
          label="Password / secret"
          htmlFor="cred-password"
          required={mode === 'create'}
          error={errors.password?.message}
        >
          <SecretInput
            id="cred-password"
            placeholder={mode === 'create' ? '••••••••' : 'Leave blank to keep current'}
            hint={
              mode === 'create'
                ? 'Stored once, encrypted; never sent back by the API.'
                : 'Write-only field — leave blank to keep the stored secret.'
            }
            {...register('password')}
          />
        </Field>
      </form>
    </Modal>
  )
}
