export default function StatusBadge({ status, label }) {
  const styles = {
    connected: 'bg-emerald-50 text-emerald-700 border-emerald-200',
    checking: 'bg-amber-50 text-amber-700 border-amber-200',
    disconnected: 'bg-rose-50 text-rose-700 border-rose-200',
    neutral: 'bg-slate-100 text-slate-700 border-slate-200',
  };

  const dotStyles = {
    connected: 'bg-emerald-500',
    checking: 'bg-amber-500 animate-pulse',
    disconnected: 'bg-rose-500',
    neutral: 'bg-slate-400',
  };

  const currentStyle = styles[status] || styles.neutral;
  const currentDot = dotStyles[status] || dotStyles.neutral;

  return (
    <span
      className={`inline-flex items-center gap-2 rounded-full border px-3 py-1 text-xs font-medium ${currentStyle}`}
    >
      <span className={`h-2 w-2 rounded-full ${currentDot}`} />
      {label}
    </span>
  );
}
