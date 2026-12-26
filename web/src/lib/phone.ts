/**
 * The app on a phone: installed on the home screen, and able to say "something needs your yes".
 * The helper is `public/sw.js`; it keeps no pages and no data.
 */

export const canNotify = () => "serviceWorker" in navigator && "PushManager" in window && "Notification" in window;

/** Called once at the start. Only in the built app: in development a helper would get in the way of live reload. */
export function startPhoneHelper(): void {
  if (!import.meta.env.PROD || !("serviceWorker" in navigator)) return;
  window.addEventListener("load", () => {
    navigator.serviceWorker.register("/sw.js").catch(() => {
      // Without it the app works the same; it only can't be told to look.
    });
  });
}

const bytes = (base64url: string): Uint8Array<ArrayBuffer> => {
  const plain = atob(base64url.replace(/-/g, "+").replace(/_/g, "/"));
  const out = new Uint8Array(plain.length);
  for (let i = 0; i < plain.length; i++) out[i] = plain.charCodeAt(i);
  return out;
};

export type NotifyAnswer = { ok: true; endpoint: string } | { ok: false; why: string };

/** Ask this browser for permission and an address to be told at. `publicKey` comes from the server. */
export async function turnOnNotices(publicKey: string): Promise<NotifyAnswer> {
  if (!canNotify())
    return { ok: false, why: "This browser can't show notices. On an iPhone, add the app to the home screen first." };
  const said = await Notification.requestPermission();
  if (said !== "granted") return { ok: false, why: "Notices are turned off for this site in your browser's settings." };
  try {
    const helper =
      (await navigator.serviceWorker.getRegistration()) ?? (await navigator.serviceWorker.register("/sw.js"));
    await navigator.serviceWorker.ready;
    const sub =
      (await helper.pushManager.getSubscription()) ??
      (await helper.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: bytes(publicKey) }));
    return { ok: true, endpoint: sub.endpoint };
  } catch {
    return { ok: false, why: "The browser's notice service couldn't be reached. Try again in a moment." };
  }
}
