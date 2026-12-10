export default function StatCard({ title, value, helperText, icon: Icon }) {
  return (
    <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-xs">
      <div className="flex items-start justify-between gap-3">
        <div>
          <p className="text-sm font-medium text-slate-500">{title}</p>
          <p className="mt-2 text-3xl font-semibold tracking-tight text-slate-900">{value}</p>
        </div>
        {Icon && (
          <div className="rounded-lg bg-indigo-50 p-2.5 text-indigo-600">
            <Icon className="h-5 w-5" />
          </div>
        )}
      </div>
      {helperText && <p className="mt-3 text-xs text-slate-500">{helperText}</p>}
    </div>
  );
}
