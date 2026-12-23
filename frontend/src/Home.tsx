import { MicIcon } from "./icons";
import { PRODUCT_NAME } from "./brand";

export function Home() {
  return (
    <div className="grid min-h-dvh place-items-center px-5 text-ink">
      <main className="w-full max-w-lg rounded-[32px] bg-white p-6 shadow-paper">
        <div className="flex items-center gap-3">
          <span className="grid h-11 w-11 place-items-center rounded-2xl bg-marigold text-ink shadow-mic">
            <MicIcon />
          </span>
          <span className="text-[18px] font-semibold">{PRODUCT_NAME}</span>
        </div>
        <h1 className="mt-5 text-[32px] font-semibold leading-tight tracking-tight">Bills happen on WhatsApp.</h1>
        <p className="mt-3 text-[16px] leading-relaxed text-ink-soft">
          Send hi to the Bill Bolo WhatsApp chat. Choose a language, then send a voice note of the sale. The first 5 bills are free.
        </p>
        <p className="mt-6 text-[14px] text-ink-soft">
          <a href="/privacy" className="underline">Privacy</a>
          {" · "}
          <a href="/terms" className="underline">Terms</a>
        </p>
      </main>
    </div>
  );
}
