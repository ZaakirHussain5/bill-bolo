import { useLang } from "./i18n";

export function Reports() {
  const { t } = useLang();
  return (
    <div className="grid min-h-0 w-full min-w-0 flex-1 place-items-center px-4 pb-28" data-testid="reports-page">
      <div className="w-full max-w-md rounded-[32px] bg-white px-8 py-10 text-center shadow-paper">
        <p className="text-[12px] font-semibold uppercase tracking-[0.16em] text-marigold">{t.reportsTitle}</p>
        <h2 className="mt-2 text-[32px] font-semibold tracking-tight">{t.reportsSoon}</h2>
        <p className="mt-3 text-[15px] leading-relaxed text-ink-soft">{t.reportsBody}</p>
        <div className="mx-auto mt-8 flex h-24 w-40 items-end justify-center gap-2" aria-hidden>
          {[36, 64, 48, 80, 56].map((height) => (
            <span key={height} className="w-4 rounded-t-md bg-[#F6E2C2]" style={{ height }} />
          ))}
        </div>
      </div>
    </div>
  );
}
