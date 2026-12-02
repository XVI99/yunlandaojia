export const SESSION_EXPIRED_EVENT = 'yunlan:session-expired'

export class SessionExpiredError extends Error {
  constructor() {
    super('登录已失效，请重新登录')
    this.name = 'SessionExpiredError'
  }
}

export function isSessionExpired(error: unknown): boolean {
  return error instanceof SessionExpiredError
}

// A permission denial alone must not log a valid user out. The gateway uses
// HTTP 200 with business code 403 for an invalid or expired signed token.
export function isExpiredSessionResponse(body: any): boolean {
  const code = Number(body?.code)
  return [600, 601, 602].includes(code) ||
    (code === 403 && body?.msg === '登录过期或访问被拒绝')
}

export function rejectExpiredSession(): never {
  window.dispatchEvent(new Event(SESSION_EXPIRED_EVENT))
  throw new SessionExpiredError()
}
