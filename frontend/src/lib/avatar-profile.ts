import { useQuery } from "@tanstack/react-query"

import { api } from "./api"

export interface AvatarProfile {
  available: boolean
  default_seed: string
  avatar: { kind: "drawn" | "photo"; style: string | null; seed: string | null; version: string | null } | null
}

export const useAvatarProfile = (userId: number | undefined) =>
  useQuery({
    queryKey: ["profile-avatar", userId], enabled: !!userId, staleTime: 5 * 60_000,
    queryFn: () => api.get<AvatarProfile>("/profile/avatar"),
  })
