/*
 * The small helper that lets the app sit on a phone's home screen and say "something needs your yes".
 *
 * It keeps nothing: no page, no answer from the server. So nobody ever sees an old version, and nothing about the
 * business is left on a shared phone. A message carries no content either: it only says to look.
 */
self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", (event) => event.waitUntil(self.clients.claim()));

const NO_CONNECTION =
  '<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">' +
  "<title>No connection</title><style>body{font:16px/1.5 system-ui,sans-serif;display:grid;place-items:center;" +
  "min-height:100vh;margin:0;padding:24px;box-sizing:border-box;text-align:center;color-scheme:light dark}" +
  "button{font:inherit;padding:10px 20px;border-radius:12px;border:1px solid currentColor;background:none;color:inherit}" +
  '</style><div><h1 style="font-size:20px">No connection</h1><p>Your business is still running. Try again when you are' +
  ' back online.</p><button onclick="location.reload()">Try again</button></div></html>';

self.addEventListener("fetch", (event) => {
  if (event.request.mode !== "navigate") return; // everything else goes to the network as if we weren't here
  event.respondWith(
    fetch(event.request).catch(
      () => new Response(NO_CONNECTION, { status: 503, headers: { "Content-Type": "text/html; charset=utf-8" } }),
    ),
  );
});

self.addEventListener("push", (event) => {
  event.waitUntil(
    self.registration.showNotification("Something needs your yes", {
      body: "Open to see it and decide.",
      icon: "/icon-192.png",
      tag: "decision", // a second one replaces the first instead of piling up
      data: { url: "/" },
    }),
  );
});

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  event.waitUntil(
    self.clients.matchAll({ type: "window", includeUncontrolled: true }).then((open) => {
      const here = open.find((c) => new URL(c.url).origin === self.location.origin);
      return here ? here.focus() : self.clients.openWindow(event.notification.data?.url ?? "/");
    }),
  );
});
