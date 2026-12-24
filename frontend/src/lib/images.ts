import { useEffect, useState } from "react"
import { useQuery } from "@tanstack/react-query"

import { api } from "./api"

/** An image that needs sign-in: fetched with the token, shown through a temporary object URL.
 * `version` changes with every upload, so a replaced picture is never served from a cache. */
export function usePrivateImage(path: string, version: string | null | undefined) {
  const file = useQuery({
    queryKey: ["private-image", path, version], enabled: !!version, staleTime: Infinity,
    queryFn: () => api.blob(path, { v: version }),
  })
  const [url, setUrl] = useState<string>()
  useEffect(() => {
    if (!file.data) return setUrl(undefined)
    const next = URL.createObjectURL(file.data)
    setUrl(next)
    return () => URL.revokeObjectURL(next)
  }, [file.data])
  return { url, loading: file.isLoading, failed: file.isError }
}
