import { useState } from "react"
import { useQueryClient } from "@tanstack/react-query"
import { Shuffle, Upload } from "lucide-react"

import { DrawnAvatar, MyAvatar } from "@/components/user-avatar"
import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { api } from "@/lib/api"
import { useAuth } from "@/lib/auth-context"
import { AVATAR_STYLE, randomSeed } from "@/lib/avatar"
import { useAvatarProfile, type AvatarProfile } from "@/lib/avatar-profile"
import { fitForUpload, imageProblem } from "@/lib/upload"
import { useAction } from "@/lib/queries"
import { cn } from "@/lib/utils"

export function AvatarDialog({ open, onOpenChange }: { open: boolean; onOpenChange: (open: boolean) => void }) {
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Profile picture</DialogTitle>
          <DialogDescription>Pick a drawn avatar or upload a photo of yourself.</DialogDescription>
        </DialogHeader>
        <Picker onDone={() => onOpenChange(false)} />
      </DialogContent>
    </Dialog>
  )
}

const EIGHT = (first: string) => [first, ...Array.from({ length: 7 }, randomSeed)]

function Picker({ onDone }: { onDone: () => void }) {
  const { user } = useAuth()
  const profile = useAvatarProfile(user?.id)
  if (profile.isError) return <p role="alert" className="text-sm text-destructive">Couldn't load your profile picture.</p>
  if (!profile.data) return <p className="text-sm text-muted-foreground">Loading…</p>
  if (!profile.data.available)
    return <p className="text-sm text-muted-foreground">Profile pictures are not available yet. Your initials are shown until then.</p>
  return <Choices profile={profile.data} onDone={onDone} />
}

function Choices({ profile, onDone }: { profile: AvatarProfile; onDone: () => void }) {
  const { user } = useAuth()
  const qc = useQueryClient()
  const current = profile.avatar?.seed ?? profile.default_seed
  const [seeds, setSeeds] = useState(() => EIGHT(current))
  const [picked, setPicked] = useState(current)
  const [problem, setProblem] = useState<string | null>(null)
  const refresh = () => qc.invalidateQueries({ queryKey: ["profile-avatar", user?.id] })
  const after = { onSuccess: async () => { await refresh(); onDone() } }
  const save = useAction(() => api.put("/profile/avatar", { style: AVATAR_STYLE, seed: picked }), { success: "Avatar saved", ...after })
  const upload = useAction(async (file: File) => api.upload("/profile/avatar/photo", await fitForUpload(file)), { success: "Photo saved", ...after })
  const remove = useAction(() => api.del("/profile/avatar"), { success: "Showing your initials", ...after })

  const choosePhoto = (file: File | undefined) => {
    if (!file) return
    const why = imageProblem(file)
    setProblem(why)
    if (!why) upload.mutate(file)
  }

  return (
    <div className="grid gap-4">
      <div className="flex items-center gap-4">
        <DrawnAvatar seed={picked} className="size-24" />
        <div className="text-center text-xs text-muted-foreground">
          <MyAvatar className="mx-auto mb-1 size-10" />
          Now showing
        </div>
      </div>
      <fieldset className="grid grid-cols-4 gap-2">
        <legend className="sr-only">Avatar choices</legend>
        {seeds.map((seed, i) => (
          <label key={seed} className={cn(
            "cursor-pointer rounded-lg border p-1.5 transition-colors has-[:focus-visible]:ring-2 has-[:focus-visible]:ring-ring",
            picked === seed ? "border-primary bg-primary/10" : "hover:border-primary/50")}>
            <input type="radio" name="avatar" value={seed} checked={picked === seed} onChange={() => setPicked(seed)}
              className="sr-only" aria-label={`Avatar ${i + 1}`} />
            <DrawnAvatar seed={seed} className="mx-auto aspect-square w-full" />
          </label>
        ))}
      </fieldset>
      <div className="flex flex-wrap gap-2">
        <Button type="button" variant="outline" size="sm" onClick={() => { const next = EIGHT(randomSeed()); setSeeds(next); setPicked(next[0]) }}>
          <Shuffle />Randomize
        </Button>
        <Button type="button" variant="outline" size="sm" asChild>
          <label className="cursor-pointer has-[:focus-visible]:ring-2 has-[:focus-visible]:ring-ring">
            <Upload />{upload.isPending ? "Uploading…" : "Upload a photo"}
            <input type="file" accept="image/jpeg,image/png,image/webp" className="sr-only" disabled={upload.isPending}
              onChange={(e) => { choosePhoto(e.target.files?.[0]); e.target.value = "" }} />
          </label>
        </Button>
        {profile.avatar && (
          <Button type="button" variant="ghost" size="sm" loading={remove.isPending} onClick={() => remove.mutate(undefined)}>
            Use my initials
          </Button>
        )}
      </div>
      {problem && <p role="alert" className="text-xs text-destructive">{problem}</p>}
      <DialogFooter>
        <Button type="button" variant="outline" onClick={onDone}>Cancel</Button>
        <Button type="button" loading={save.isPending} onClick={() => save.mutate(undefined)}>Save avatar</Button>
      </DialogFooter>
    </div>
  )
}
