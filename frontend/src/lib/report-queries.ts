import { useQuery } from "@tanstack/react-query"

import { api } from "@/lib/api"
import type { Assignment, ReportTemplates, ReportAnalytics } from "@/lib/types"

export const useReportTemplates = () =>
  useQuery({ queryKey: ["report-templates"], queryFn: () => api.get<ReportTemplates>("/reports/templates"), staleTime: Infinity })

export const useReportAnalytics = (f: { date_from: string; date_to: string; team_id?: string }) =>
  useQuery({ queryKey: ["reports", "analytics", f], queryFn: () => api.get<ReportAnalytics>("/reports/analytics", f), enabled: !!f.date_from && !!f.date_to })

export const useArtistAssignments = (artistId: number | undefined) =>
  useQuery({ queryKey: ["assignments", "report-artist", artistId], queryFn: () => api.get<Assignment[]>("/assignments", { artist_id: artistId }), enabled: !!artistId })
