import { useMutation, useQueryClient } from '@tanstack/react-query'
import { zodResolver } from '@hookform/resolvers/zod'
import { useForm } from 'react-hook-form'
import {
  authProfilesApi,
  type AuthProfileCreatePayload,
} from '../api/endpoints'
import type { AuthMethod, AuthProfile, Credential } from '../api/types'
import { formatRelativeTime } from '../lib/format'
import {
  authProfileFormSchema,
  parseConfigJson,
  type AuthProfileFormValues,
} from '../lib/validation'
import { Field } from './Field'
import { Modal } from './Modal'
import { useToast } from './toasts'

interface AuthProfileFormProps {
  applicationId: string
  /** Pass the profile to edit; omit for the create dialog. */
  profile?: AuthProfile
  /** Credentials of the same application (for the binding select). */
  credentials: Credential[]
  onClose: () => void
}

const CONFIG_PLACEHOLDER: Record<AuthMethod, string> = {
  form: [
    '{',
    '  "username_selector": "#username",',
    '  "password_selector": "#password",',
    '  "submit_selector": "button[type=submit]",',
    '  "success_criteria": { "redirect_url": "/" }',
    '}',
  ].join('\n'),
  basic: '{}',
  token: '{}',
}

/** Create/edit a login strategy (module 2 auth profile). */
export function AuthProfileForm({
  applicationId,
  profile,
  credentials,
  onClose,
}: AuthProfileFormProps) {
  const queryClient = useQueryClient()
  const toast = useToast()
  const {
    register,
    handleSubmit,
    formState: { errors },
  } = useForm<AuthProfileFormValues>({
    resolver: zodResolver(authProfileFormSchema),
    defaultValues: profile
      ? {
          name: profile.name,
          login_url: profile.login_url,
          method: profile.method as AuthProfileFormValues['method'],
          config_json:
            Object.keys(profile.config).length > 0
              ? JSON.stringify(profile.config, null, 2)
              : '',
          credential_id: profile.credential_id ?? '',
        }
      : { name: '', login_url: '', method: 'form', config_json: '', credential_id: '' },
  })

  const mutation = useMutation({
    mutationFn: (values: AuthProfileFormValues) => {
      const payload: AuthProfileCreatePayload = {
        name: values.name,
        login_url: values.login_url,
        method: values.method,
        config: parseConfigJson(values.config_json),
        credential_id: values.credential_id || null,
      }
      return profile
        ? authProfilesApi.update(applicationId, profile.id, payload)
        : authProfilesApi.create(applicationId, payload)
    },
    onSuccess: (data) => {
      queryClient.invalidateQueries({ queryKey: ['applications'] })
      toast.notifySuccess(
        profile ? 'Auth profile updated' : 'Auth profile created',
        data.name,
      )
      onClose()
    },
    onError: (error) => toast.notifyError(error),
  })

  return (
    <Modal
      title={profile ? `Edit auth profile “${profile.name}”` : 'Add auth profile'}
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
            onClick={handleSubmit((values) => mutation.mutate(values))}
          >
            {mutation.isPending ? 'Saving…' : profile ? 'Save changes' : 'Create profile'}
          </button>
        </>
      }
    >
      <form noValidate>
        <Field
          label="Name"
          htmlFor="profile-name"
          required
          error={errors.name?.message}
        >
          <input
            id="profile-name"
            className={errors.name ? 'input input-error' : 'input'}
            placeholder="acme login"
            {...register('name')}
          />
        </Field>
        <Field
          label="Login URL"
          htmlFor="profile-login-url"
          required
          error={errors.login_url?.message}
          hint="Page the runner navigates to in order to authenticate (URL-policy validated, same rules as base URL)."
        >
          <input
            id="profile-login-url"
            className={errors.login_url ? 'input input-error' : 'input'}
            placeholder="http://127.0.0.1:9000/login"
            {...register('login_url')}
          />
        </Field>
        <Field
          label="Method"
          htmlFor="profile-method"
          required
          error={errors.method?.message}
        >
          <select
            id="profile-method"
            className="input"
            {...register('method')}
          >
            <option value="form">form (username/password fields)</option>
            <option value="basic">basic (HTTP Basic auth)</option>
            <option value="token">token (bearer/header auth)</option>
          </select>
        </Field>
        <Field
          label="Bound credential"
          htmlFor="profile-credential"
          hint="Optional. Must belong to this application (server-enforced)."
        >
          <select
            id="profile-credential"
            className="input"
            {...register('credential_id')}
          >
            <option value="">— no credential —</option>
            {credentials.map((credential) => (
              <option key={credential.id} value={credential.id}>
                {credential.label} ({credential.username})
                {credential.revoked_at
                  ? ` — revoked ${formatRelativeTime(credential.revoked_at)}`
                  : ''}
              </option>
            ))}
          </select>
        </Field>
        <Field
          label="Config (JSON)"
          htmlFor="profile-config"
          error={errors.config_json?.message}
          hint="Method-specific settings as a JSON object — for form login, typically selectors and success criteria. The exact contract is formalised with the runner in M4; any valid JSON object is accepted now."
        >
          <textarea
            id="profile-config"
            className={errors.config_json ? 'input input-error input-mono' : 'input input-mono'}
            rows={6}
            spellCheck={false}
            placeholder={CONFIG_PLACEHOLDER.form}
            {...register('config_json')}
          />
        </Field>
      </form>
    </Modal>
  )
}
