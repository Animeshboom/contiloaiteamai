/** DiceBear "Jonna Kids" (CC0), drawn in the browser: no request leaves the app. */
export const AVATAR_STYLE = "jonna-kids"

let style: Promise<(seed: string) => string> | null = null

async function load() {
  const [{ Avatar, Style }, definition] = await Promise.all([
    import("@dicebear/core"),
    import("@dicebear/styles/jonna-kids.json"),
  ])
  const jonnaKids = new Style(definition.default as ConstructorParameters<typeof Style>[0])
  return (seed: string) => new Avatar(jonnaKids, { seed, size: 128 }).toDataUri()
}

export async function drawnAvatar(seed: string): Promise<string> {
  style ??= load()
  return (await style)(seed)
}

export function randomSeed(): string {
  return Array.from(crypto.getRandomValues(new Uint8Array(8)), (b) => b.toString(16).padStart(2, "0")).join("")
}
