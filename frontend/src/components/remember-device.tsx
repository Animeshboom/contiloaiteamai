export function RememberDeviceCheckbox({ checked, onChange }: { checked: boolean; onChange: (v: boolean) => void }) {
  return (
    <div className="space-y-1">
      <label className="flex cursor-pointer items-center gap-2 text-sm">
        <input type="checkbox" className="size-4 accent-primary" checked={checked} onChange={(e) => onChange(e.target.checked)} />
        Remember this device for 7 days
      </label>
      <p className="pl-6 text-xs text-muted-foreground">Only on your own computer or phone, never a shared one.</p>
    </div>
  )
}
