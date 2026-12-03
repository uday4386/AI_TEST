import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from 'react'
import { asApiError } from '../api/client'

export type ToastKind = 'success' | 'error' | 'info'

interface ToastItem {
  id: number
  kind: ToastKind
  title: string
  message?: string
  requestId?: string | null
}

interface ToastContextValue {
  pushToast: (toast: Omit<ToastItem, 'id'>) => void
  notifySuccess: (title: string, message?: string) => void
  /** Maps ApiError -> code/message/request-id toast; anything else -> generic. */
  notifyError: (error: unknown, title?: string) => void
}

const ToastContext = createContext<ToastContextValue | null>(null)

let nextToastId = 1
const MAX_VISIBLE_TOASTS = 5

export function ToastProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<ToastItem[]>([])
  const timers = useRef<Map<number, ReturnType<typeof setTimeout>>>(new Map())

  const remove = useCallback((id: number) => {
    setToasts((current) => current.filter((toast) => toast.id !== id))
    const timer = timers.current.get(id)
    if (timer) {
      clearTimeout(timer)
      timers.current.delete(id)
    }
  }, [])

  const pushToast = useCallback(
    (toast: Omit<ToastItem, 'id'>) => {
      const id = nextToastId++
      setToasts((current) => [...current.slice(-(MAX_VISIBLE_TOASTS - 1)), { ...toast, id }])
      const ttl = toast.kind === 'error' ? 12_000 : 4_500
      timers.current.set(
        id,
        setTimeout(() => remove(id), ttl),
      )
    },
    [remove],
  )

  useEffect(() => {
    const pending = timers.current
    return () => {
      pending.forEach((timer) => clearTimeout(timer))
      pending.clear()
    }
  }, [])

  const notifySuccess = useCallback(
    (title: string, message?: string) => {
      pushToast({ kind: 'success', title, message })
    },
    [pushToast],
  )

  const notifyError = useCallback(
    (error: unknown, title?: string) => {
      const apiError = asApiError(error)
      pushToast({
        kind: 'error',
        title: title ?? apiError?.code ?? 'Request failed',
        message:
          apiError?.message ??
          (error instanceof Error ? error.message : String(error)),
        requestId: apiError?.requestId ?? null,
      })
    },
    [pushToast],
  )

  const value = useMemo(
    () => ({ pushToast, notifySuccess, notifyError }),
    [pushToast, notifySuccess, notifyError],
  )

  return (
    <ToastContext.Provider value={value}>
      {children}
      <div className="toast-stack" role="status" aria-live="polite">
        {toasts.map((toast) => (
          <div key={toast.id} className={`toast toast-${toast.kind}`}>
            <div className="toast-content">
              <strong className="toast-title">{toast.title}</strong>
              {toast.message ? (
                <p className="toast-message">{toast.message}</p>
              ) : null}
              {toast.requestId ? (
                <code className="toast-request-id">
                  request_id: {toast.requestId}
                </code>
              ) : null}
            </div>
            <button
              type="button"
              className="toast-close"
              onClick={() => remove(toast.id)}
              aria-label="Dismiss notification"
            >
              ✕
            </button>
          </div>
        ))}
      </div>
    </ToastContext.Provider>
  )
}

export function useToast(): ToastContextValue {
  const context = useContext(ToastContext)
  if (!context) {
    throw new Error('useToast must be used within a ToastProvider')
  }
  return context
}
