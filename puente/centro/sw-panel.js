// Service worker del panel: solo muestra los avisos (Web Push) y abre el panel al tocarlos.
// No guarda nada en cache ni intercepta peticiones.
self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", (ev) => ev.waitUntil(self.clients.claim()));

self.addEventListener("push", (ev) => {
  let d = {};
  try { d = ev.data ? ev.data.json() : {}; } catch (e) { d = { texto: ev.data ? ev.data.text() : "" }; }
  ev.waitUntil(self.registration.showNotification(d.titulo || "Nebulous", {
    body: d.texto || "",
    icon: "/icono.png",
    badge: "/icono.png",
    tag: "nebulous-" + Date.now(),
    requireInteraction: true,         // un recordatorio no debe desaparecer solo
    vibrate: [200, 100, 200],
    data: { url: d.url || "/panel" },
  }));
});

self.addEventListener("notificationclick", (ev) => {
  ev.notification.close();
  const url = new URL(ev.notification.data?.url || "/panel", self.location.origin).href;
  ev.waitUntil((async () => {
    const abiertas = await self.clients.matchAll({ type: "window", includeUncontrolled: true });
    const panel = abiertas.find((c) => c.url.startsWith(url));
    if (panel) return panel.focus();
    return self.clients.openWindow(url);
  })());
});
