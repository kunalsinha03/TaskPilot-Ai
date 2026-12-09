const STYLES = {
  completed: 'bg-[#79C99E]/15 text-[#79C99E] border-[#79C99E]/40',
  passed: 'bg-[#79C99E]/15 text-[#79C99E] border-[#79C99E]/40',
  executing: 'bg-[#FF805C]/15 text-[#FF805C] border-[#FF805C]/40',
  running: 'bg-[#FF805C]/15 text-[#FF805C] border-[#FF805C]/40',
  planning: 'bg-[#FFAA80]/15 text-[#FFAA80] border-[#FFAA80]/40',
  verifying: 'bg-[#FFAA80]/15 text-[#FFAA80] border-[#FFAA80]/40',
  awaiting_clarification: 'bg-[#FFAA80]/20 text-[#FFAA80] border-[#FFAA80]',
  awaiting_approval: 'bg-[#FF805C]/20 text-[#FFAA80] border-[#FF805C]',
  failed: 'bg-red-500/15 text-red-400 border-red-500/40',
  cancelled: 'bg-[#191919] text-[#A6A29D] border-[#343434]',
  skipped: 'bg-[#191919] text-[#A6A29D] border-[#343434]',
  pending: 'bg-[#191919] text-[#A6A29D] border-[#343434]',
};

export default function StatusBadge({ status }) {
  const key = (status || 'pending').toLowerCase();
  const label = key.replace(/_/g, ' ');
  const style = STYLES[key] || STYLES.pending;

  return (
    <span
      className={`inline-flex items-center px-2.5 py-0.5 rounded text-[11px] font-mono uppercase tracking-wider border ${style}`}
    >
      {label}
    </span>
  );
}
