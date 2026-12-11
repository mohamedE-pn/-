import express from "express";
import { createServer } from "node:http";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";
import { server as wisp, logging } from "@mercuryworkshop/wisp-js/server";
import { scramjetPath } from "@mercuryworkshop/scramjet/path";
import { libcurlPath } from "@mercuryworkshop/libcurl-transport";
import { baremuxPath } from "@mercuryworkshop/bare-mux/node";

const __dirname = dirname(fileURLToPath(import.meta.url));
const publicPath = join(__dirname, "public");
const app = express();
const PORT = Number(process.env.PORT || 8080);

logging.set_level(logging.WARN);
// Match the supported Scramjet-App Wisp configuration. UDP is unnecessary
// for normal page loads and can cause transport incompatibilities.
Object.assign(wisp.options, {
  allow_udp_streams: false,
  dns_servers: ["1.1.1.3", "1.0.0.3"],
});

app.use((req, res, next) => {
  res.setHeader("Cross-Origin-Opener-Policy", "same-origin");
  res.setHeader("Cross-Origin-Embedder-Policy", "require-corp");
  next();
});
app.get("/health", (_req, res) => res.json({ ok: true, engine: "scramjet" }));
app.get("/api/status", (_req, res) => res.json({ ok: true, engine: "scramjet", home: process.env.HOME_URL || "https://sprixportal.jp/" }));
const immutableAssets = { fallthrough: false, maxAge: "1d", immutable: true };
app.use("/scram", express.static(scramjetPath, immutableAssets));
app.use("/libcurl", express.static(libcurlPath, immutableAssets));
app.use("/baremux", express.static(baremuxPath, immutableAssets));
app.use(express.static(publicPath, {
  index: "index.html",
  maxAge: "5m",
  setHeaders(res, path) {
    if (["/sw.js", "/register-sw.js", "/index.html", "/index.js", "/search.js"].some(file => path.endsWith(file))) {
      res.setHeader("Cache-Control", "no-store, no-cache, must-revalidate, proxy-revalidate");
      res.setHeader("Pragma", "no-cache");
      res.setHeader("Expires", "0");
    }
  }
}));

const server = createServer(app);
server.on("upgrade", (req, socket, head) => {
  if (req.url?.endsWith("/wisp/")) {
    wisp.routeRequest(req, socket, head);
  } else {
    socket.destroy();
  }
});
server.listen(PORT, "0.0.0.0", () => console.log("Scramjet proxy listening on", PORT));
