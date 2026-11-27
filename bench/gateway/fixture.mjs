// Shared deterministic fixture naming for seed.ts and gmail-mock.mjs.
// A user index + thread index fully determine every Gmail-side id and header, so the
// mock can answer threads.list / threads.get for any seeded user without any state file.
export const THREADS_PER_USER = 50;
export const MESSAGES_PER_THREAD = 2;
export const BASE_TIME_MS = Date.UTC(2026, 10, 1, 12, 0, 0); // fixed so reseeds are reproducible

export const pad = (n, w) => String(n).padStart(w, '0');
export const userEmail = (u) => `bench-user-${pad(u, 4)}@bench.draftly.test`;
export const accessTokenFor = (u) => `mock-at-u${pad(u, 4)}`;
export const refreshTokenFor = (u) => `mock-rt-u${pad(u, 4)}`;
export const threadExtId = (u, t) => `thr-u${pad(u, 4)}-${pad(t, 3)}`;
export const messageExtId = (u, t, m) => `msg-u${pad(u, 4)}-${pad(t, 3)}-${m}`;
export const senderEmail = (u, t) => `sender-${pad(t % 20, 2)}@partner-${pad(u % 10, 2)}.example.test`;
export const CLASSES = ['reply_needed', 'info', 'promotions', 'junk'];
export const classFor = (t) => CLASSES[t % 4];

export function parseThreadExtId(id) {
  const m = /^thr-u(\d+)-(\d+)$/.exec(id || '');
  return m ? { u: Number(m[1]), t: Number(m[2]) } : null;
}
export function parseUserFromToken(tok) {
  const m = /^mock-at-u(\d+)$/.exec(tok || '');
  return m ? Number(m[1]) : null;
}

/** Thread t of user u. Thread 0 is the newest; last_message_at decreases by 1h per index. */
export function threadFixture(u, t) {
  const lastMs = BASE_TIME_MS - t * 3_600_000;
  const subject = `Bench thread ${pad(u, 4)}-${pad(t, 3)}: ${['project update', 'invoice question', 'meeting request', 'newsletter', 'follow up'][t % 5]}`;
  const from = senderEmail(u, t);
  const to = userEmail(u);
  const messages = [];
  for (let m = 0; m < MESSAGES_PER_THREAD; m++) {
    messages.push({
      id: messageExtId(u, t, m),
      from,
      to,
      cc: null,
      subject: m === 0 ? subject : `Re: ${subject}`,
      receivedMs: lastMs - (MESSAGES_PER_THREAD - 1 - m) * 600_000,
      body: `Hello,\n\nThis is message ${m + 1} of ${MESSAGES_PER_THREAD} in synthetic bench thread ${pad(u, 4)}-${pad(t, 3)}. ` +
        `Could you let me know your thoughts when you get a chance?\n\nThanks,\n${from.split('@')[0]}`,
      isSentByUser: false,
      isDraft: false,
    });
  }
  return { id: threadExtId(u, t), subject, participants: [from, to], messages, lastMs };
}
