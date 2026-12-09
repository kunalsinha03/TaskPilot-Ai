export default function MetricCard({ label, value, hint, accent = false }) {
  return (
    <div className="bg-[#202020] border border-[#343434] rounded-lg p-6">
      <p className="text-xs uppercase tracking-[0.15em] text-[#A6A29D]">{label}</p>
      <p
        className={`mt-3 font-[var(--font-display)] text-4xl ${
          accent ? 'text-[#FF805C]' : 'text-[#F5F3EF]'
        }`}
      >
        {value}
      </p>
      {hint && <p className="mt-2 text-xs text-[#A6A29D]">{hint}</p>}
    </div>
  );
}
