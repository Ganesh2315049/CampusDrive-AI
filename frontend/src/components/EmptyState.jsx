export default function EmptyState({ icon: Icon, title, description, badgeText }) {
  return (
    <div className="flex flex-col items-center justify-center rounded-xl border border-dashed border-slate-300 bg-white px-6 py-12 text-center">
      {Icon && (
        <div className="mb-4 rounded-full bg-slate-100 p-3 text-slate-500">
          <Icon className="h-6 w-6" />
        </div>
      )}
      {badgeText && (
        <span className="mb-2 inline-flex items-center rounded-full bg-slate-100 px-2.5 py-0.5 text-xs font-medium text-slate-600">
          {badgeText}
        </span>
      )}
      <h3 className="text-base font-semibold text-slate-900">{title}</h3>
      <p className="mt-1.5 max-w-md text-sm text-slate-500">{description}</p>
    </div>
  );
}
