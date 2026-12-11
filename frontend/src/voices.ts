export type VoiceLike = { name: string; lang: string; localService?: boolean };

/** Higher is better. Voices for a different language score below zero and are ignored. */
export function voiceScore(voice: VoiceLike, locale: string): number {
  const wanted = locale.toLowerCase().replace("_", "-");
  const base = wanted.split("-")[0];
  const lang = voice.lang.toLowerCase().replace("_", "-");
  const name = voice.name.toLowerCase();
  let score = 0;
  if (lang === wanted) score += 50;
  else if (lang.startsWith(`${base}-`) || lang === base) score += 20;
  else return -1;
  if (name.includes("google")) score += 30;
  if (name.includes("natural") || name.includes("neural")) score += 25;
  if (name.includes("online") || name.includes("premium")) score += 12;
  if (wanted.endsWith("-in") && (lang.endsWith("-in") || name.includes("india"))) score += 18;
  if (voice.localService === false) score += 4;
  return score;
}

export function rankVoices<T extends VoiceLike>(voices: T[], locale: string): T | null {
  let best: T | null = null;
  let bestScore = -1;
  for (const voice of voices) {
    const score = voiceScore(voice, locale);
    if (score > bestScore) {
      best = voice;
      bestScore = score;
    }
  }
  return best;
}
