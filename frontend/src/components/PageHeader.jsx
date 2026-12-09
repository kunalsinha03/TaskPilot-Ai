export default function PageHeader({ eyebrow, title, description, action }) {
  return (
    <header className="pb-8 mb-8 border-b border-[#343434] flex flex-col gap-4 md:flex-row md:items-end md:justify-between">
      <div>
        {eyebrow && (
          <p className="text-xs uppercase tracking-[0.2em] text-[#FF805C] mb-2">
            {eyebrow}
          </p>
        )}
        <h2 className="font-[var(--font-display)] text-4xl md:text-5xl tracking-tight text-[#F5F3EF]">
          {title}
        </h2>
        {description && (
          <p className="mt-2 text-sm md:text-base text-[#A6A29D] max-w-2xl">
            {description}
          </p>
        )}
      </div>
      {action && <div className="shrink-0">{action}</div>}
    </header>
  );
}
