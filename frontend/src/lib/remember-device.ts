import { toast } from "sonner"

import { api, errorMessage } from "./api"

/** Right after a correct code, when "Remember this device" was ticked. The server sets an HttpOnly cookie, so
 * no device token is ever visible to this code. Failing to remember never undoes the sign-in. */
export async function rememberThisDevice() {
  try {
    await api.post("/auth/trusted-devices")
  } catch (e) {
    toast.error(`You're signed in, but this device was not remembered: ${errorMessage(e)}`)
  }
}

/** True when this password-only session may skip the code because the browser was trusted earlier. */
export async function resumeTrustedDevice(): Promise<boolean> {
  try {
    return (await api.post<{ trusted: boolean }>("/auth/trusted-devices/resume")).trusted
  } catch {
    return false
  }
}
