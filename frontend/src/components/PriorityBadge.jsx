const CATEGORY_STYLES = {
  High: 'border-emerald-200 bg-emerald-50 text-emerald-700',
  Medium: 'border-indigo-200 bg-indigo-50 text-indigo-700',
  Low: 'border-slate-200 bg-slate-100 text-slate-700',
  'Needs Evaluation': 'border-amber-200 bg-amber-50 text-amber-800',
  Ineligible: 'border-rose-200 bg-rose-50 text-rose-700',
  Expired: 'border-slate-200 bg-slate-100 text-slate-500',
};

export default function PriorityBadge({ category }) {
  const label = category || 'Unknown';
  const style = CATEGORY_STYLES[label] || 'border-slate-200 bg-slate-100 text-slate-600';

  return (
    <span
      className={`inline-flex items-center rounded-full border px-2.5 py-0.5 text-xs font-semibold ${style}`}
    >
      {label}
    </span>
  );
}
