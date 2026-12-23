import type {
  AdminStatusResponse,
  AuthResponse,
  LoginPayload,
  SignupPayload,
  UserPublic,
} from '../types/api'
import { apiRequest } from './client'

export async function signupUser(payload: SignupPayload): Promise<AuthResponse> {
  const result = await apiRequest<AuthResponse>('/api/auth/signup', {
    method: 'POST',
    body: JSON.stringify(payload),
  })
  return result.data
}

export async function loginUser(payload: LoginPayload): Promise<AuthResponse> {
  const result = await apiRequest<AuthResponse>('/api/auth/login', {
    method: 'POST',
    body: JSON.stringify(payload),
  })
  return result.data
}

export async function fetchCurrentUser(token: string, signal?: AbortSignal): Promise<UserPublic> {
  const result = await apiRequest<UserPublic>('/api/auth/me', {
    token,
    signal,
  })
  return result.data
}

export async function fetchAdminStatus(
  token: string,
  signal?: AbortSignal,
): Promise<AdminStatusResponse> {
  const result = await apiRequest<AdminStatusResponse>('/api/admin/status', {
    token,
    signal,
  })
  return result.data
}
