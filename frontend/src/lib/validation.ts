/**
 * Zod schemas shared by the forms (react-hook-form + @hookform/resolvers).
 * They mirror the backend Pydantic constraints in `backend/app/schemas/*`
 * so most invalid input is caught client-side before a request is made;
 * the server remains the source of truth.
 */

import { z } from 'zod'

/** Absolute http(s) URL (backend URL policy is stricter: no metadata IPs, etc.). */
export const absoluteUrlSchema = z
  .string()
  .trim()
  .min(1, 'URL is required')
  .refine((value) => {
    try {
      const parsed = new URL(value)
      return parsed.protocol === 'http:' || parsed.protocol === 'https:'
    } catch {
      return false
    }
  }, 'Enter an absolute http(s) URL, e.g. http://127.0.0.1:3000')

export const applicationFormSchema = z.object({
  name: z
    .string()
    .trim()
    .min(1, 'Name is required')
    .max(200, 'Keep the name under 200 characters'),
  base_url: absoluteUrlSchema,
  description: z.string().trim().max(2000, 'Keep the description under 2000 characters'),
  /** Newline- or comma-separated; empty means "let the backend derive defaults". */
  allowed_hosts: z.string(),
  path_prefixes: z.string(),
})
export type ApplicationFormValues = z.infer<typeof applicationFormSchema>

/** Split a textarea of hosts/prefixes into a trimmed, non-empty list. */
export function toListField(value: string): string[] {
  return value
    .split(/[\n,]/)
    .map((entry) => entry.trim())
    .filter(Boolean)
}

/** Join a stored list back into textarea lines. */
export function fromListField(value: string[] | undefined | null): string {
  return (value ?? []).join('\n')
}

/**
 * Credential form. `requirePassword` is true on create and false on edit
 * (blank password keeps the stored secret - secrets are write-only).
 */
export function credentialFormSchema(requirePassword: boolean) {
  return z
    .object({
      label: z
        .string()
        .trim()
        .min(1, 'Label is required')
        .max(120, 'Keep the label under 120 characters'),
      username: z
        .string()
        .trim()
        .min(1, 'Username is required')
        .max(512, 'Keep the username under 512 characters'),
      auth_type: z.enum(['password', 'basic', 'token']),
      password: z.string(),
    })
    .superRefine((values, ctx) => {
      if (requirePassword && !values.password) {
        ctx.addIssue({
          code: z.ZodIssueCode.custom,
          path: ['password'],
          message: 'Password is required',
        })
      }
    })
}
export type CredentialFormValues = z.infer<ReturnType<typeof credentialFormSchema>>

export const authProfileFormSchema = z.object({
  name: z
    .string()
    .trim()
    .min(1, 'Name is required')
    .max(120, 'Keep the name under 120 characters'),
  login_url: absoluteUrlSchema,
  method: z.enum(['form', 'basic', 'token']),
  /** JSON object as text; validated here, parsed on submit. */
  config_json: z.string().refine(
    (value) => {
      const trimmed = value.trim()
      if (!trimmed) {
        return true
      }
      try {
        const parsed: unknown = JSON.parse(trimmed)
        return (
          typeof parsed === 'object' && parsed !== null && !Array.isArray(parsed)
        )
      } catch {
        return false
      }
    },
    'Config must be a valid JSON object',
  ),
  /** Empty string means "no credential bound". */
  credential_id: z.string(),
})
export type AuthProfileFormValues = z.infer<typeof authProfileFormSchema>

/** Parse the config textarea; callers guarantee validity via the schema. */
export function parseConfigJson(value: string): Record<string, unknown> {
  const trimmed = value.trim()
  if (!trimmed) {
    return {}
  }
  return JSON.parse(trimmed) as Record<string, unknown>
}
