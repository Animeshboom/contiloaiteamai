import { useQuery } from "@tanstack/react-query"

import { useAuth } from "@/lib/auth-context"
import { drawnAvatar } from "@/lib/avatar"
import { useAvatarProfile } from "@/lib/avatar-profile"
import { initials } from "@/lib/format"
import { usePrivateImage } from "@/lib/images"
import { cn } from "@/lib/utils"

export function DrawnAvatar({ seed, className }: { seed: string; className?: string }) {
  const art = useQuery({ queryKey: ["drawn-avatar", seed], queryFn: () => drawnAvatar(seed), staleTime: Infinity })
  return art.data
    ? <img src={art.data} alt="" className={cn("rounded-full bg-muted", className)} />
    : <span className={cn("block animate-pulse rounded-full bg-muted", className)} />
}

/** The signed-in person's picture; their initials until they choose one. */
export function MyAvatar({ className }: { className?: string }) {
  const { user } = useAuth()
  const avatar = useAvatarProfile(user?.id).data?.avatar
  const photo = usePrivateImage("/profile/avatar/photo", avatar?.kind === "photo" ? avatar.version : null)
  if (avatar?.kind === "drawn" && avatar.seed) return <DrawnAvatar seed={avatar.seed} className={className} />
  if (photo.url) return <img src={photo.url} alt="" className={cn("rounded-full object-cover", className)} />
  return (
    <span className={cn("grid place-items-center rounded-full bg-primary/15 text-[11px] font-semibold text-primary", className)}>
      {initials(user?.full_name ?? "")}
    </span>
  )
}
