import {
  forwardRef,
  useId,
  useState,
  type InputHTMLAttributes,
} from 'react'

interface SecretInputProps extends InputHTMLAttributes<HTMLInputElement> {
  /** Explains the write-only secret semantics (docs/SECURITY.md §1). */
  hint?: string
}

/**
 * Write-only secret field: value goes to the backend once (encrypted at
 * rest, never returned by the API) and can be revealed locally while typing.
 */
export const SecretInput = forwardRef<HTMLInputElement, SecretInputProps>(
  function SecretInput({ hint, className, ...props }, ref) {
    const [visible, setVisible] = useState(false)
    const hintId = useId()
    return (
      <div className="secret-input">
        <input
          {...props}
          ref={ref}
          type={visible ? 'text' : 'password'}
          className={className ? `secret-field ${className}` : 'secret-field'}
          aria-describedby={hint ? hintId : undefined}
          autoComplete="new-password"
        />
        <button
          type="button"
          className="btn btn-ghost btn-sm"
          onClick={() => setVisible((current) => !current)}
          aria-label={visible ? 'Hide secret' : 'Show secret'}
        >
          {visible ? 'Hide' : 'Show'}
        </button>
        {hint ? (
          <p className="field-hint" id={hintId}>
            {hint}
          </p>
        ) : null}
      </div>
    )
  },
)
