import { MicIcon } from "./icons";
import { CONTACT_EMAIL } from "./legal";

export function Terms() {
  return (
    <div className="min-h-dvh text-ink">
      <header className="mx-auto flex w-full max-w-3xl items-center justify-between gap-4 px-5 py-4">
        <a href="/" className="flex items-center gap-3">
          <span className="grid h-11 w-11 place-items-center rounded-2xl bg-marigold text-ink shadow-mic">
            <MicIcon />
          </span>
          <span className="text-[18px] font-semibold tracking-tight">Bill Bolo</span>
        </a>
        <a href="/" className="text-[14px] font-semibold underline">
          Home
        </a>
      </header>
      <main className="mx-auto max-w-3xl px-5 pb-16">
        <h1 className="text-[36px] font-semibold tracking-tight">Terms of use</h1>
        <p className="mt-2 text-[14px] text-ink-soft">Bill Bolo · last updated 9 December 2026</p>
        <div className="mt-6 space-y-4 text-[16px] leading-relaxed text-ink-soft">
          <p>
            Bill Bolo helps a shop turn a WhatsApp voice note or text into a bill. You are responsible for the bills you send, including the items, the prices, the GST, and whether a customer should receive them. The operator can access customer chats, voice notes, transcripts, and bills to operate and support the service.
          </p>
          <p>
            The figures follow the catalogue and the words that were recognised. Check a bill before you rely on it. Bill Bolo is not a chartered accountant and does not file returns for you.
          </p>
          <p>
            WhatsApp messages are also covered by Meta’s terms. Speech transcription is performed by OpenAI. Do not send a voice note you do not have the right to share.
          </p>
          <p>
            The service is provided as it is. It can be interrupted, and a bill stored only on the demo server can be lost when that server restarts.
          </p>
          <p>
            Questions: <a className="underline" href={`mailto:${CONTACT_EMAIL}`}>{CONTACT_EMAIL}</a>
          </p>
        </div>
      </main>
    </div>
  );
}
