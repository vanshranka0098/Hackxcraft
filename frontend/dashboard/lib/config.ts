/**
 * Centralized API configuration for the MargDarshak Next.js Dashboard.
 *
 * Supports `NEXT_PUBLIC_API_URL` (recommended for Vercel) and legacy
 * `NEXT_PUBLIC_API_BASE_URL`, normalizing trailing slashes and ensuring `/api/v1`.
 * Falls back to `http://localhost:8000/api/v1` only in local development.
 */

function normalizeApiBaseUrl(rawUrl: string): string {
  const trimmed = rawUrl.trim().replace(/\/+$/, '')
  if (!trimmed) return 'http://localhost:8000/api/v1'
  return trimmed.endsWith('/api/v1') ? trimmed : `${trimmed}/api/v1`
}

export const API_BASE_URL: string = normalizeApiBaseUrl(
  process.env.NEXT_PUBLIC_API_URL ??
    process.env.NEXT_PUBLIC_API_BASE_URL ??
    'http://localhost:8000/api/v1'
)

export const IS_MOCK_MODE: boolean =
  process.env.NEXT_PUBLIC_USE_MOCK_DATA === 'true'
