import { describe, expect, it } from 'vitest'
import {
  applicationFormSchema,
  authProfileFormSchema,
  credentialFormSchema,
  fromListField,
  parseConfigJson,
  toListField,
} from './validation'

const validApplication = {
  name: 'Demo App',
  base_url: 'http://127.0.0.1:9000',
  description: '',
  allowed_hosts: '',
  path_prefixes: '',
}

describe('applicationFormSchema', () => {
  it('accepts a valid form', () => {
    expect(applicationFormSchema.safeParse(validApplication).success).toBe(true)
  })

  it('requires a name', () => {
    const result = applicationFormSchema.safeParse({
      ...validApplication,
      name: '   ',
    })
    expect(result.success).toBe(false)
  })

  it('rejects non-http(s) URLs', () => {
    for (const base_url of ['ftp://example.com', 'not a url', '']) {
      const result = applicationFormSchema.safeParse({
        ...validApplication,
        base_url,
      })
      expect(result.success, base_url).toBe(false)
    }
  })

  it('trims whitespace from text fields', () => {
    const result = applicationFormSchema.safeParse({
      ...validApplication,
      name: '  Demo App  ',
    })
    expect(result.success).toBe(true)
    if (result.success) {
      expect(result.data.name).toBe('Demo App')
    }
  })
})

describe('toListField / fromListField', () => {
  it('splits on newlines and commas, dropping empties', () => {
    expect(toListField('a, b\n c \n\nd')).toEqual(['a', 'b', 'c', 'd'])
    expect(toListField('')).toEqual([])
  })

  it('round-trips lists and handles null', () => {
    expect(fromListField(toListField('x\ny'))).toBe('x\ny')
    expect(fromListField(null)).toBe('')
    expect(fromListField(undefined)).toBe('')
  })
})

describe('credentialFormSchema', () => {
  const base = {
    label: 'demo user',
    username: 'demo@acme.local',
    auth_type: 'password',
  }

  it('requires a password on create', () => {
    const result = credentialFormSchema(true).safeParse({
      ...base,
      password: '',
    })
    expect(result.success).toBe(false)
    if (!result.success) {
      expect(result.error.issues[0].path).toEqual(['password'])
    }
  })

  it('allows a blank password on edit (keeps stored secret)', () => {
    expect(
      credentialFormSchema(false).safeParse({ ...base, password: '' }).success,
    ).toBe(true)
  })

  it('rejects unknown auth types', () => {
    const result = credentialFormSchema(true).safeParse({
      ...base,
      auth_type: 'otp',
      password: 'secret',
    })
    expect(result.success).toBe(false)
  })
})

describe('authProfileFormSchema', () => {
  const base = {
    name: 'acme login',
    login_url: 'http://127.0.0.1:9000/login',
    method: 'form',
    credential_id: '',
  }

  it('accepts an empty config', () => {
    expect(
      authProfileFormSchema.safeParse({ ...base, config_json: '' }).success,
    ).toBe(true)
    expect(parseConfigJson('')).toEqual({})
  })

  it('accepts a valid JSON object config', () => {
    const result = authProfileFormSchema.safeParse({
      ...base,
      config_json: '{"username_selector": "#username"}',
    })
    expect(result.success).toBe(true)
    expect(parseConfigJson('{"a": 1}')).toEqual({ a: 1 })
  })

  it('rejects invalid JSON and JSON arrays', () => {
    for (const config_json of ['{oops', '[1,2]', '"plain string"']) {
      const result = authProfileFormSchema.safeParse({
        ...base,
        config_json,
      })
      expect(result.success, config_json).toBe(false)
    }
  })
})
