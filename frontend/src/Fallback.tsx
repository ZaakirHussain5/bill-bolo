import { useEffect, useMemo, useState } from "react";
import { filterCatalogue, quickPicks, suggestItems } from "./cataloguePick";
import { MicIcon } from "./icons";
import { useLang } from "./i18n";
import { rupee } from "./speech";
import type { CatalogueItem } from "./types";

export type VoiceFailure = "denied" | "unsupported" | "network" | "stt" | "empty" | "low";

export function FallbackPanel({
  kind,
  heard,
  catalogue,
  busy,
  onAdd,
  onTryAgain,
  onCorrect,
}: {
  kind: VoiceFailure;
  heard: string;
  catalogue: CatalogueItem[];
  busy: boolean;
  onAdd: (item: CatalogueItem) => void;
  onTryAgain: () => void;
  onCorrect: (text: string) => void;
}) {
  const { t } = useLang();
  const [query, setQuery] = useState("");
  const [editing, setEditing] = useState(false);
  const [correction, setCorrection] = useState(heard);
  useEffect(() => setCorrection(heard), [heard]);

  const picks = useMemo(() => quickPicks(catalogue), [catalogue]);
  const suggestions = useMemo(() => (kind === "low" ? suggestItems(heard, catalogue) : []), [kind, heard, catalogue]);
  const results = useMemo(() => filterCatalogue(query, catalogue), [query, catalogue]);
  const uncertain = kind === "low" || kind === "empty";

  const banner =
    kind === "denied"
      ? t.micOff
      : kind === "unsupported"
        ? t.noBrowserMic
        : kind === "empty"
          ? t.heardNothing
          : t.voiceFailed;

  return (
    <div className="space-y-3" data-testid="voice-fallback">
      {uncertain && suggestions.length > 0 ? (
        <div className="rounded-[24px] bg-[#FFF8EC] p-3 shadow-paper" data-testid="did-you-mean">
          <p className="text-center text-[18px] font-semibold">{t.didYouMean}</p>
          <div className="mt-3 space-y-2">
            {suggestions.map((item) => (
              <button
                key={item.id}
                type="button"
                disabled={busy}
                onClick={() => onAdd(item)}
                className="flex h-12 w-full items-center justify-center rounded-2xl bg-ink px-4 text-[16px] font-semibold text-cream disabled:opacity-50"
              >
                {item.name}
              </button>
            ))}
          </div>
        </div>
      ) : (
        <div className="rounded-[20px] bg-[#F8E3C0] px-4 py-3 text-[15px] leading-snug text-ink" role="status">
          {banner}
        </div>
      )}

      <label className="flex h-12 items-center gap-2 rounded-full border border-ink/10 bg-white px-4 shadow-paper">
        <span className="text-ink-soft" aria-hidden>
          ⌕
        </span>
        <input
          value={query}
          onChange={(event) => setQuery(event.target.value)}
          placeholder={t.searchCatalogue}
          aria-label={t.searchCatalogue}
          className="h-11 min-w-0 flex-1 bg-transparent text-[16px] outline-none placeholder:text-ink-soft/70"
          data-testid="catalogue-search"
        />
      </label>
      {results.length > 0 ? (
        <ul className="max-h-48 space-y-1 overflow-y-auto rounded-2xl bg-white p-2 shadow-paper">
          {results.map((item) => (
            <li key={item.id}>
              <button
                type="button"
                disabled={busy}
                onClick={() => {
                  onAdd(item);
                  setQuery("");
                }}
                className="flex min-h-11 w-full items-center justify-between gap-3 rounded-xl px-3 text-left hover:bg-cream"
              >
                <span className="font-medium">{item.name}</span>
                <span className="tabular text-[13px] text-ink-soft">{rupee(item.price, true)}</span>
              </button>
            </li>
          ))}
        </ul>
      ) : null}
      <div className="flex gap-2 overflow-x-auto pb-1">
        {picks.map((pick) => (
          <button
            key={pick.item.id}
            type="button"
            disabled={busy}
            onClick={() => onAdd(pick.item)}
            className="h-11 shrink-0 rounded-full border border-ink/10 bg-white px-4 text-[14px] font-semibold shadow-sm disabled:opacity-50"
            data-testid={`pick-${pick.label}`}
          >
            {pick.label}
          </button>
        ))}
      </div>

      <div className="flex items-center gap-2">
        <button
          type="button"
          onClick={onTryAgain}
          className="flex h-12 items-center gap-2 rounded-full bg-marigold px-4 text-[15px] font-semibold text-ink shadow-mic"
          data-testid="try-again"
        >
          <MicIcon className="h-5 w-5" />
          {t.tryAgain}
        </button>
        <button
          type="button"
          onClick={() => setEditing(true)}
          className="h-12 rounded-full bg-ink px-4 text-[15px] font-semibold text-cream"
          data-testid="edit-text"
        >
          {t.editText}
        </button>
      </div>
      {editing ? (
        <form
          className="flex items-center gap-2 rounded-full bg-white p-1.5 shadow-paper"
          onSubmit={(event) => {
            event.preventDefault();
            const text = correction.trim();
            if (text) onCorrect(text);
          }}
        >
          <input
            autoFocus
            value={correction}
            onChange={(event) => setCorrection(event.target.value)}
            aria-label={t.correctHeard}
            placeholder={t.correctHeard}
            className="h-11 min-w-0 flex-1 bg-transparent px-3 text-[16px] outline-none"
            data-testid="edit-heard"
          />
          <button type="submit" className="h-11 rounded-full bg-ink px-4 text-[14px] font-semibold text-cream" disabled={busy}>
            {t.send}
          </button>
        </form>
      ) : null}
    </div>
  );
}
