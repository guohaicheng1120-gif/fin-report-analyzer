import { ref } from 'vue'

const TOKEN_KEY = 'finreport_token'
const USER_KEY = 'finreport_user'

function loadUser() {
  try {
    const raw = localStorage.getItem(USER_KEY)
    return raw ? JSON.parse(raw) : null
  } catch {
    return null
  }
}

export const authToken = ref(localStorage.getItem(TOKEN_KEY) || '')
export const currentUser = ref(loadUser())

export function setAuth(token, user) {
  authToken.value = token
  currentUser.value = user
  localStorage.setItem(TOKEN_KEY, token)
  localStorage.setItem(USER_KEY, JSON.stringify(user))
}

export function updateUser(user) {
  currentUser.value = user
  localStorage.setItem(USER_KEY, JSON.stringify(user))
}

export function clearAuth() {
  authToken.value = ''
  currentUser.value = null
  localStorage.removeItem(TOKEN_KEY)
  localStorage.removeItem(USER_KEY)
}

export function isLoggedIn() {
  return Boolean(authToken.value)
}
