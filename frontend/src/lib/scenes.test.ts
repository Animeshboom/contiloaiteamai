import { describe, expect, it } from "vitest"

import { cropRect, maxZoom } from "./crop"
import { driveLink, episodeStats, viewScenes } from "./scenes"
import type { Scene } from "./types"

const scene = (n: number, over: Partial<Scene> = {}): Scene => ({
  id: n, episode_id: 1, scene_number: n, label: `SC0${n}`, title: `Scene ${n}`, description: null,
  status: "not_started", duration_sec: null, reference_links: [], characters: [], ...over,
})
const scenes = [
  scene(1, { title: "Market", duration_sec: 30, status: "approved", characters: ["RAMA"] }),
  scene(2, { title: "Alley", duration_sec: 90, status: "in_progress" }),
  scene(3, { title: "Temple", description: "A quiet dawn" }),
]
const ids = (list: Scene[]) => list.map((s) => s.id)
const all = { query: "", status: "all", sort: "number" } as const

describe("viewScenes", () => {
  it("searches number, title, text, cast and assigned people", () => {
    const people = new Map([[2, new Set(["Sara Okafor"])]])
    for (const [query, expected] of [["sc03", [3]], ["MARKET", [1]], ["dawn", [3]], ["rama", [1]], ["sara", [2]]] as const)
      expect(ids(viewScenes(scenes, { ...all, query }, people))).toEqual(expected)
  })
  it("filters by status", () => {
    expect(ids(viewScenes(scenes, { ...all, status: "in_progress" }))).toEqual([2])
  })
  it("sorts without changing the original list", () => {
    expect(ids(viewScenes(scenes, { ...all, sort: "title" }))).toEqual([2, 1, 3])
    expect(ids(viewScenes(scenes, { ...all, sort: "duration" }))).toEqual([2, 1, 3])
    expect(ids(viewScenes(scenes, { ...all, sort: "status" }))).toEqual([3, 2, 1])
    expect(ids(scenes)).toEqual([1, 2, 3])
  })
})

describe("episodeStats", () => {
  it("adds up runtime and progress", () => {
    expect(episodeStats(scenes)).toEqual({ total: 120, approvedSec: 30, percent: 25, approved: 1, inProgress: 1, pending: 1 })
    expect(episodeStats([]).percent).toBe(0)
  })
})

describe("driveLink", () => {
  it("prefers a Drive link and ignores unsafe addresses", () => {
    const links = [{ label: "Ref", url: "https://a.test" }, { label: "Drive", url: "https://drive.google.com/x" }]
    expect(driveLink(scene(1, { reference_links: links }))).toBe("https://drive.google.com/x")
    expect(driveLink(scene(1, { reference_links: [{ label: "Drive", url: "javascript:alert(1)" }] }))).toBeUndefined()
  })
})

describe("cropRect", () => {
  it("takes the largest 3:1 area and keeps it inside the picture", () => {
    expect(cropRect(3000, 2000, 3, 1, 0.5, 0.5)).toEqual({ x: 0, y: 500, width: 3000, height: 1000 })
    expect(cropRect(3000, 2000, 3, 2, 1, 1)).toEqual({ x: 1500, y: 1500, width: 1500, height: 500 })
    expect(cropRect(4000, 1000, 3, 1, 0, 0)).toEqual({ x: 0, y: 0, width: 3000, height: 1000 })
  })
  it("does not zoom past the smallest banner the server accepts", () => {
    expect(maxZoom(3000, 2000, 3, 960)).toBeCloseTo(3.125)
    expect(maxZoom(960, 320, 3, 960)).toBe(1)
  })
})
