import { useEffect, useState, type ReactNode } from "react"
import { Link, Navigate, NavLink, Outlet, useLocation, useNavigate } from "react-router-dom"
import {
  Bell, Building2, CalendarCheck, CalendarOff, Clock, FileText, ChevronDown, ClipboardList, Clapperboard, Film, KeyRound, LayoutDashboard, LogOut, Menu,
  CalendarDays, History, Inbox, ListChecks, Megaphone, MessageSquare, ScrollText, MessageSquareText, Send, Settings, UserCircle2, Users, X,
} from "lucide-react"

import { ChangePasswordDialog } from "@/components/change-password"
import { ChatLiveProvider } from "@/components/chat-live"
import { NotificationBell } from "@/components/notifications"
import { StudioArt } from "@/components/reports/art"
import "@/components/reports/reports.css"
import { ThemeToggle } from "@/components/theme-toggle"
import { Button } from "@/components/ui/button"
import {
  DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuLabel, DropdownMenuSeparator, DropdownMenuTrigger,
} from "@/components/ui/misc"
import { twoStepPath, useAuth } from "@/lib/auth-context"
import { useChatUnread } from "@/lib/chat"
import { useLeave, useSubmissions } from "@/lib/queries"
import { AvatarDialog } from "@/components/avatar-dialog"
import { MyAvatar } from "@/components/user-avatar"
import { formatCurrentStudioTime, getStudioTimezone, titleCase } from "@/lib/format"
import type { Role } from "@/lib/types"
import { cn } from "@/lib/utils"

interface NavItem { to: string; label: string; icon: ReactNode; end?: boolean; badge?: "reviews" | "leave" | "chat" }

/** Only routes that are implemented appear here — no placeholder links. */
export const NAV: Record<Role, NavItem[]> = {
  admin: [
    { to: "/admin", label: "Overview", icon: <LayoutDashboard />, end: true },
    { to: "/admin/employees", label: "Employees", icon: <Users /> },
    { to: "/admin/projects", label: "Projects", icon: <Film /> },
    { to: "/admin/episodes", label: "Episodes & Scenes", icon: <Clapperboard /> },
    { to: "/admin/teams", label: "Teams", icon: <Building2 /> },
    { to: "/admin/leave", label: "Leave", icon: <CalendarDays />, badge: "leave" },
    { to: "/admin/announcements", label: "Announcements", icon: <Megaphone /> },
    { to: "/admin/holidays", label: "Holidays", icon: <CalendarOff /> },
    { to: "/admin/reports", label: "EOD Reports", icon: <FileText /> },
    { to: "/admin/chat", label: "Chat", icon: <MessageSquare />, badge: "chat" },
    { to: "/admin/activity", label: "Activity", icon: <ScrollText /> },
    { to: "/admin/settings", label: "Settings", icon: <Settings /> },
  ],
  team_lead: [
    { to: "/lead", label: "Overview", icon: <LayoutDashboard />, end: true },
    { to: "/lead/attendance", label: "Attendance", icon: <CalendarCheck /> },
    { to: "/lead/projects", label: "Projects", icon: <Film /> },
    { to: "/lead/episodes", label: "Episodes & Scenes", icon: <Clapperboard /> },
    { to: "/lead/assignments", label: "Assignments", icon: <ClipboardList /> },
    { to: "/lead/submissions", label: "Submissions", icon: <Inbox /> },
    { to: "/lead/reviews", label: "Reviews", icon: <ListChecks />, badge: "reviews" },
    { to: "/lead/artists", label: "Artists", icon: <Users /> },
    { to: "/lead/leave", label: "Leave", icon: <CalendarDays />, badge: "leave" },
    { to: "/lead/announcements", label: "Announcements", icon: <Megaphone /> },
    { to: "/lead/reports", label: "EOD Reports", icon: <FileText /> },
    { to: "/lead/chat", label: "Chat", icon: <MessageSquare />, badge: "chat" },
    { to: "/lead/notifications", label: "Notifications", icon: <Bell /> },
    { to: "/lead/settings", label: "Settings", icon: <Settings /> },
  ],
  artist: [
    { to: "/artist", label: "My Dashboard", icon: <LayoutDashboard />, end: true },
    { to: "/artist/attendance", label: "My Attendance", icon: <CalendarCheck /> },
    { to: "/artist/assignments", label: "My Assignments", icon: <ClipboardList /> },
    { to: "/artist/submit", label: "Submit Work", icon: <Send /> },
    { to: "/artist/reviews", label: "My Reviews", icon: <MessageSquareText /> },
    { to: "/artist/chat", label: "Chat", icon: <MessageSquare />, badge: "chat" },
    { to: "/artist/notifications", label: "Notifications", icon: <Bell /> },
    { to: "/artist/history", label: "Work History", icon: <History /> },
    { to: "/artist/settings", label: "Settings", icon: <Settings /> },
  ],
}

const ROLE_LABEL: Record<Role, string> = { admin: "Administrator", team_lead: "Team Lead", artist: "Artist" }

function StudioClock() {
  const [time, setTime] = useState(() => formatCurrentStudioTime())
  useEffect(() => {
    const timer = setInterval(() => setTime(formatCurrentStudioTime()), 1000)
    return () => clearInterval(timer)
  }, [])

  return (
    <div className="mt-auto rounded-md border bg-card/60 p-3 text-[11px] text-muted-foreground">
      <div className="flex items-center justify-between font-mono uppercase tracking-wider text-[10px]">
        <span>Studio time</span>
        <span className="text-primary font-bold">{time}</span>
      </div>
      <div className="mt-1 text-foreground font-mono text-[11px]">{getStudioTimezone()}</div>
    </div>
  )
}

function Brand() {
  return (
    <div className="flex items-center gap-3 px-2">
      <div className="relative flex size-9 shrink-0 items-center justify-center rounded-lg border border-primary/40 bg-black/90 p-1 shadow-md shadow-primary/10">
        <img src="/contiloe-emblem.svg" alt="Contiloe Logo" className="size-full object-contain" />
      </div>
      <div className="leading-tight">
        <div className="flex items-center gap-1.5">
          <span className="text-sm font-bold tracking-tight text-foreground">Contiloe</span>
          <span className="rounded bg-primary/20 px-1 py-0.5 font-mono text-[9px] font-semibold text-primary">AI</span>
        </div>
        <div className="font-mono text-[10px] uppercase tracking-[0.18em] text-muted-foreground">StudioTrack</div>
      </div>
    </div>
  )
}

/** The report pages' wordmark. */
function ReportsBrand() {
  return (
    <div className="flex items-center gap-2.5 px-1">
      <span className="grid size-10 shrink-0 place-items-center rounded-lg bg-gradient-to-br from-[#e5384f] to-[#a4172f] shadow-md"><Clapperboard className="size-6 text-white" /></span>
      <div className="leading-tight">
        <div className="text-base font-extrabold tracking-tight text-white">StudioTrack AI</div>
        <div className="text-[9px] font-medium text-white/80">Animation Production Management</div>
      </div>
    </div>
  )
}

function SidebarNav({ role, onNavigate }: { role: Role; onNavigate?: () => void }) {
  const pending = useSubmissions({ status: "pending_review" }, role === "team_lead")
  const leave = useLeave({ status: "pending" }, role !== "artist")
  const chat = useChatUnread()
  const counts = { reviews: pending.data?.length ?? 0, leave: leave.data?.length ?? 0, chat: chat.data?.unread ?? 0 }
  return (
    <nav className="flex flex-col gap-0.5">
      {NAV[role].map((item) => (
        <NavLink
          key={item.to}
          to={item.to}
          end={item.end}
          onClick={onNavigate}
          className={({ isActive }) =>
            cn(
              "group relative flex items-center gap-2.5 rounded-md px-2.5 py-2 text-sm text-muted-foreground transition-colors hover:bg-accent hover:text-foreground [&_svg]:size-4",
              isActive && "bg-accent text-foreground before:absolute before:left-0 before:top-1.5 before:bottom-1.5 before:w-0.5 before:rounded-full before:bg-primary",
            )
          }
        >
          {item.icon}
          {item.label}
          {item.badge && counts[item.badge] > 0 && (
            <span className="ml-auto rounded-full bg-primary px-1.5 font-mono text-[10px] font-semibold text-primary-foreground" aria-label={`${counts[item.badge]} ${item.badge === "chat" ? "unread" : "pending"}`}>
              {counts[item.badge] > 99 ? "99+" : counts[item.badge]}
            </span>
          )}
        </NavLink>
      ))}
    </nav>
  )
}

export function AppShell() {
  const { user, logout, mfaSetupRequired } = useAuth()
  const navigate = useNavigate()
  const [mobileOpen, setMobileOpen] = useState(false)
  const [pwOpen, setPwOpen] = useState(false)
  const [avatarOpen, setAvatarOpen] = useState(false)
  const [studioTime, setStudioTime] = useState(() => formatCurrentStudioTime())
  const reports = /\/reports(\/|$)/.test(useLocation().pathname)

  useEffect(() => {
    const t = setInterval(() => setStudioTime(formatCurrentStudioTime()), 5000)
    return () => clearInterval(t)
  }, [])

  const isEodWindow = studioTime >= "18:40:00" && studioTime <= "19:15:00"

  if (!user) return null
  // The API refuses admin data until two-step login is set up (403 "mfa_required"): go there instead of broken pages.
  if (mfaSetupRequired) return <Navigate to={twoStepPath(user.role)} replace />

  const sidebar = (
    <div className={cn("flex h-full flex-col px-3 py-4", reports ? "gap-4 overflow-y-auto" : "gap-6")}>
      {reports ? <ReportsBrand /> : <Brand />}
      {!reports && <div className="px-2.5 font-mono text-[10px] uppercase tracking-[0.16em] text-muted-foreground/70">{ROLE_LABEL[user.role]} workspace</div>}
      <SidebarNav role={user.role} onNavigate={() => setMobileOpen(false)} />
      <StudioClock />
      {reports && <div className="-mx-3 -mb-4 shrink-0"><StudioArt /></div>}
    </div>
  )

  return (
    <ChatLiveProvider>
    <div className={cn("min-h-screen", reports && "st-shell-reports")}>
      <aside className={cn("fixed inset-y-0 left-0 z-30 hidden border-r bg-sidebar lg:block", reports ? "w-52" : "w-60")}>{sidebar}</aside>

      {mobileOpen && (
        <div className="fixed inset-0 z-40 lg:hidden">
          <div className="absolute inset-0 bg-black/60" onClick={() => setMobileOpen(false)} />
          <aside className="absolute inset-y-0 left-0 w-64 border-r bg-sidebar">
            <button className="absolute right-3 top-4 text-muted-foreground cursor-pointer" onClick={() => setMobileOpen(false)} aria-label="Close menu">
              <X className="size-5" />
            </button>
            {sidebar}
          </aside>
        </div>
      )}

      <div className={reports ? "lg:pl-52" : "lg:pl-60"}>
        <header className="sticky top-0 z-20 flex h-14 items-center gap-2 border-b sm:gap-3 bg-background/85 px-4 backdrop-blur lg:px-8">
          <Button variant="ghost" size="icon" className="lg:hidden" onClick={() => setMobileOpen(true)} aria-label="Open menu">
            <Menu />
          </Button>
          {/* A page may place its own controls here (the report pages put breadcrumb and project picker). */}
          <div id="st-header-slot" className="flex min-w-0 flex-1 items-center gap-3" />
          <ThemeToggle />
          <NotificationBell />
          <DropdownMenu>
            <DropdownMenuTrigger asChild>
              <button className="flex items-center gap-2 rounded-md px-2 py-1.5 text-left hover:bg-accent cursor-pointer">
                <MyAvatar className="size-7" />
                <div className="hidden leading-tight sm:block">
                  <div className="text-sm font-medium">{user.full_name}</div>
                  <div className="text-[11px] text-muted-foreground">{titleCase(user.role)}{user.team ? ` · ${user.team.name}` : ""}</div>
                </div>
                <ChevronDown className="size-4 text-muted-foreground" />
              </button>
            </DropdownMenuTrigger>
            <DropdownMenuContent align="end" className="w-56">
              <DropdownMenuLabel>
                <div className="flex items-center gap-2"><UserCircle2 className="size-4" />{user.email}</div>
              </DropdownMenuLabel>
              <DropdownMenuSeparator />
              <DropdownMenuItem onSelect={() => setAvatarOpen(true)}><UserCircle2 />Profile picture</DropdownMenuItem>
              {/* Artists can't change their own password; an admin resets it for them. */}
              {user.role !== "artist" && <DropdownMenuItem onSelect={() => setPwOpen(true)}><KeyRound />Change password</DropdownMenuItem>}
              <DropdownMenuItem destructive onSelect={() => { logout(); navigate("/login") }}><LogOut />Sign out</DropdownMenuItem>
            </DropdownMenuContent>
          </DropdownMenu>
        </header>
        <main className={reports ? "mx-auto max-w-[1600px] px-3 py-3 lg:px-4" : "mx-auto max-w-7xl px-4 py-6 lg:px-8 lg:py-8"}>
          {isEodWindow && user.role === "team_lead" && (
            <div className="mb-6 flex flex-wrap items-center justify-between gap-3 rounded-lg border border-amber-500/40 bg-amber-500/10 px-4 py-3 text-xs text-amber-200 shadow-sm animate-pulse">
              <div className="flex items-center gap-2.5">
                <Clock className="size-4 text-amber-400 shrink-0" />
                <div>
                  <span className="font-semibold text-amber-300">6:40 PM EOD Review Window Active:</span>{" "}
                  Check today's scene submissions, review Google Drive deliverables, and submit your EOD report before 7:00 PM.
                </div>
              </div>
              <Button asChild size="sm" className="bg-amber-600 hover:bg-amber-500 text-white font-medium h-7 px-3 text-xs">
                <Link to="/lead/reports">Review &amp; Submit Report</Link>
              </Button>
            </div>
          )}
          <Outlet />
        </main>
      </div>
      <ChangePasswordDialog open={pwOpen} onOpenChange={setPwOpen} />
      <AvatarDialog open={avatarOpen} onOpenChange={setAvatarOpen} />
    </div>
    </ChatLiveProvider>
  )
}
