import { MicIcon } from "./icons";
import { CONTACT_EMAIL } from "./legal";

export function Privacy() {
  return (
    <div className="min-h-dvh text-ink">
      <header className="mx-auto flex w-full max-w-3xl items-center justify-between gap-4 px-5 py-4">
        <a href="/" className="flex items-center gap-3">
          <span className="grid h-11 w-11 place-items-center rounded-2xl bg-marigold text-ink shadow-mic">
            <MicIcon />
          </span>
          <span className="text-[18px] font-semibold tracking-tight">Bill Bolo</span>
        </a>
        <a href="/app" className="text-[14px] font-semibold underline">
          Open the app
        </a>
      </header>
      <main className="mx-auto max-w-3xl px-5 pb-16">
        <h1 className="text-[36px] font-semibold tracking-tight">Privacy policy</h1>
        <p className="mt-2 text-[14px] text-ink-soft">Bill Bolo · last updated 9 December 2026</p>
        <div className="mt-6 space-y-4 text-[16px] leading-relaxed text-ink-soft">
          <p>
            Bill Bolo is a voice billing tool for a shop counter. This page says what the app processes when you use the website or the WhatsApp number. It does not sell personal data, and it does not share it for advertising.
          </p>
          <h2 className="pt-2 text-[20px] font-semibold text-ink">What is processed</h2>
          <ul className="list-disc space-y-2 pl-5">
            <li>Voice notes you send on WhatsApp, or audio you record in the app. Those recordings are sent to OpenAI for transcription. The text that comes back is what the bill is built from.</li>
            <li>Bill data: item names, quantities, prices, discounts, and GST. If you say a customer name, phone, GSTIN, or state, that is stored on the bill too.</li>
            <li>The WhatsApp phone number the message came from, so the bill and the PDF can be sent back to that chat.</li>
            <li>Shop text you save in the layout: business name, address, phone, GSTIN, and footer.</li>
            <li>If you sign in with Google, the account email, name, and profile picture Google returns, used only to keep your bills separate.</li>
          </ul>
          <h2 className="pt-2 text-[20px] font-semibold text-ink">How long it is kept</h2>
          <p>
            On the public demo, without a database connection, this data lives in temporary storage and can disappear when the server restarts. When a database is configured, bills and WhatsApp chats stay until they are deleted. Voice audio is sent for transcription and is not kept as a library of recordings.
          </p>
          <h2 className="pt-2 text-[20px] font-semibold text-ink">Who else sees it</h2>
          <p>
            OpenAI receives the audio in order to transcribe it. Meta receives and delivers the WhatsApp messages, under WhatsApp’s own terms. Google receives the sign-in only if you choose Google. Bill Bolo does not sell this data.
          </p>
          <p>
            Questions about this policy: <a className="underline" href={`mailto:${CONTACT_EMAIL}`}>{CONTACT_EMAIL}</a>
          </p>
        </div>
      </main>
    </div>
  );
}
