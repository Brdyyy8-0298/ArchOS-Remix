import { spawn, type ChildProcessWithoutNullStreams } from "child_process";
import crypto from "crypto";
import dns from "dns/promises";
import express from "express";
import net from "net";
import path from "path";
import { createServer as createViteServer } from "vite";

const MAX_REDIRECTS = 5;
const PROBE_TIMEOUT_MS = 7000;
const PROBE_MAX_BYTES = 65536;
const DOWNLOAD_TIMEOUT_MS = 12000;
const DOWNLOAD_MAX_BYTES = 512 * 1024; // 512 KB cap for ephemeral in-memory VFS

function isBlockedIpv4(ip: string): boolean {
  const parts = ip.split(".").map((n) => Number(n));
  if (parts.length !== 4 || parts.some((n) => !Number.isInteger(n) || n < 0 || n > 255)) {
    return true;
  }
  const [a, b] = parts;
  if (a === 0 || a === 10 || a === 127) return true;
  if (a === 169 && b === 254) return true; // link-local & cloud metadata
  if (a === 172 && b >= 16 && b <= 31) return true; // RFC1918
  if (a === 192 && b === 168) return true; // RFC1918
  if (a === 100 && b >= 64 && b <= 127) return true; // CGNAT
  if (a === 192 && b === 0) return true; // IETF protocol / TEST-NET-1
  if (a >= 224) return true; // multicast / reserved
  return false;
}

function isBlockedIp(rawIp: string): boolean {
  const ip = rawIp.trim().toLowerCase().replace(/^\[|\]$/g, "");
  if (net.isIPv4(ip)) return isBlockedIpv4(ip);
  if (net.isIPv6(ip)) {
    if (ip === "::" || ip === "::1") return true;
    if (ip.startsWith("::ffff:")) {
      const mapped = ip.slice(7);
      if (net.isIPv4(mapped)) return isBlockedIpv4(mapped);
    }
    const firstHextet = parseInt(ip.split(":")[0] || "0", 16);
    if ((firstHextet & 0xfe00) === 0xfc00) return true; // fc00::/7 unique-local
    if ((firstHextet & 0xffc0) === 0xfe80) return true; // fe80::/10 link-local
    if ((firstHextet & 0xff00) === 0xff00) return true; // ff00::/8 multicast
    return false;
  }
  return true;
}

async function validatePublicHttpUrl(raw: string): Promise<{ ok: true; url: URL } | { ok: false; error: string }> {
  let parsed: URL;
  try {
    parsed = new URL(raw);
  } catch {
    return { ok: false, error: "Invalid URL syntax." };
  }
  if (parsed.protocol !== "http:" && parsed.protocol !== "https:") {
    return { ok: false, error: "Only http:// and https:// URLs are allowed." };
  }
  const host = parsed.hostname.toLowerCase();
  if (
    !host ||
    host === "localhost" ||
    host.endsWith(".localhost") ||
    host.endsWith(".local") ||
    host.endsWith(".internal") ||
    host === "metadata.google.internal"
  ) {
    return { ok: false, error: "Access to local or internal hosts is blocked." };
  }
  if (net.isIP(host)) {
    if (isBlockedIp(host)) {
      return { ok: false, error: "Access to private, loopback, or link-local IP addresses is blocked." };
    }
    return { ok: true, url: parsed };
  }
  try {
    const records = await dns.lookup(host, { all: true });
    if (!records.length) {
      return { ok: false, error: `Could not resolve hostname "${host}".` };
    }
    for (const rec of records) {
      if (isBlockedIp(rec.address)) {
        return { ok: false, error: "Resolved address points to a private or internal network and is blocked." };
      }
    }
  } catch {
    return { ok: false, error: `DNS lookup failed for "${host}".` };
  }
  return { ok: true, url: parsed };
}

async function safeFetchWithRedirects(
  initialUrl: string,
  opts: { method: "GET" | "HEAD"; timeoutMs: number }
): Promise<{ res: Response; finalUrl: string }> {
  let current = initialUrl;
  for (let hop = 0; hop <= MAX_REDIRECTS; hop++) {
    const check = await validatePublicHttpUrl(current);
    if (!check.ok) {
      throw new Error(check.error);
    }
    const res = await fetch(check.url.toString(), {
      method: opts.method,
      redirect: "manual",
      signal: AbortSignal.timeout(opts.timeoutMs),
      headers: {
        "User-Agent": "Mozilla/5.0 (X11; Linux x86_64; rv:133.0) Gecko/20100101 Firefox/133.0",
        Accept: "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
      },
    });
    if (res.status >= 300 && res.status < 400) {
      const loc = res.headers.get("location");
      if (!loc) return { res, finalUrl: check.url.toString() };
      current = new URL(loc, check.url).toString();
      continue;
    }
    return { res, finalUrl: check.url.toString() };
  }
  throw new Error("Too many redirects.");
}

async function readBodyCapped(res: Response, maxBytes: number): Promise<{ buf: Buffer; truncated: boolean }> {
  const reader = res.body?.getReader();
  if (!reader) return { buf: Buffer.alloc(0), truncated: false };
  const chunks: Uint8Array[] = [];
  let total = 0;
  let truncated = false;
  try {
    while (true) {
      const { done, value } = await reader.read();
      if (done || !value) break;
      if (total + value.byteLength > maxBytes) {
        const keep = maxBytes - total;
        if (keep > 0) chunks.push(value.subarray(0, keep));
        total = maxBytes;
        truncated = true;
        await reader.cancel().catch(() => {});
        break;
      }
      chunks.push(value);
      total += value.byteLength;
    }
  } finally {
    reader.releaseLock();
  }
  return { buf: Buffer.concat(chunks, total), truncated };
}

function decodeBasicHtmlEntities(str: string): string {
  return str
    .replace(/&amp;/gi, "&")
    .replace(/&lt;/gi, "<")
    .replace(/&gt;/gi, ">")
    .replace(/&quot;/gi, '"')
    .replace(/&#39;|&apos;/gi, "'")
    .replace(/&nbsp;/gi, " ")
    .replace(/&#(\d+);/g, (_m, d) => {
      const code = Number(d);
      return Number.isFinite(code) && code > 0 && code < 0x110000 ? String.fromCodePoint(code) : "";
    })
    .replace(/\s+/g, " ")
    .trim();
}

function checkFrameBlocking(headers: Headers): { blocked: boolean; reason: string | null } {
  const xfo = (headers.get("x-frame-options") || "").trim();
  if (xfo) {
    const upper = xfo.toUpperCase();
    if (upper.includes("DENY") || upper.includes("SAMEORIGIN") || upper.includes("ALLOW-FROM")) {
      return { blocked: true, reason: `X-Frame-Options: ${xfo}` };
    }
  }
  const csp = headers.get("content-security-policy") || "";
  const match = csp.match(/frame-ancestors\s+([^;]+)/i);
  if (match) {
    const directive = match[1].trim();
    const tokens = directive.split(/\s+/).map((t) => t.toLowerCase());
    if (!tokens.includes("*")) {
      return { blocked: true, reason: `CSP frame-ancestors ${directive}` };
    }
  }
  return { blocked: false, reason: null };
}

function sanitizeDownloadFilename(rawName: string, fallbackUrl: URL): string {
  const fromPath = fallbackUrl.pathname.split("/").filter(Boolean).pop() || "download.txt";
  const base = path.basename((rawName || fromPath).trim());
  const cleaned = base.replace(/[\x00-\x1f/\\<>:"|?*]/g, "_").replace(/^\.+/, "");
  return (cleaned || "download.txt").slice(0, 120);
}

interface GuiWaiter {
  resolve: (result: { ok: boolean; seq?: number; state?: unknown }) => void;
  timer: ReturnType<typeof setTimeout>;
}

interface PtySession {
  id: string;
  proc: ChildProcessWithoutNullStreams;
  clients: Set<express.Response>;
  buffer: string[];
  latestGuiState: string | null;
  guiSeq: number;
  pendingGuiReqs: Map<string, GuiWaiter>;
  exited: boolean;
}

const sessions = new Map<string, PtySession>();

async function startServer() {
  const app = express();
  app.use(express.json({ limit: "2mb" }));

  app.post("/api/terminal/session", (req, res) => {
    const cols = Math.max(40, Math.min(240, Number(req.body?.cols) || 100));
    const rows = Math.max(12, Math.min(80, Number(req.body?.rows) || 30));
    const id = crypto.randomUUID();

    const proc = spawn("python3", ["-u", "-m", "archos.pty_bridge", String(cols), String(rows)], {
      cwd: process.cwd(),
      stdio: ["pipe", "pipe", "pipe"],
    });

    const session: PtySession = {
      id,
      proc,
      clients: new Set(),
      buffer: [],
      latestGuiState: null,
      guiSeq: 0,
      pendingGuiReqs: new Map(),
      exited: false,
    };
    sessions.set(id, session);

    let lineBuf = "";
    proc.stdout.on("data", (chunk: Buffer) => {
      lineBuf += chunk.toString("utf-8");
      let nl = lineBuf.indexOf("\n");
      while (nl !== -1) {
        const line = lineBuf.slice(0, nl).trim();
        lineBuf = lineBuf.slice(nl + 1);
        if (line) {
          let outLine = line;
          try {
            const parsed = JSON.parse(line);
            if (parsed && parsed.type === "gui_state") {
              session.guiSeq += 1;
              const seq = session.guiSeq;
              const reqId = typeof parsed.reqId === "string" ? parsed.reqId : null;
              outLine = JSON.stringify({ type: "gui_state", seq, state: parsed.state });
              session.latestGuiState = outLine;
              if (reqId) {
                const waiter = session.pendingGuiReqs.get(reqId);
                if (waiter) {
                  clearTimeout(waiter.timer);
                  session.pendingGuiReqs.delete(reqId);
                  waiter.resolve({ ok: true, seq, state: parsed.state });
                }
              }
            } else {
              session.buffer.push(line);
              if (session.buffer.length > 400) {
                session.buffer.shift();
              }
            }
          } catch {
            session.buffer.push(line);
            if (session.buffer.length > 400) {
              session.buffer.shift();
            }
          }
          for (const client of session.clients) {
            client.write(`data: ${outLine}\n\n`);
          }
        }
        nl = lineBuf.indexOf("\n");
      }
    });

    proc.on("close", () => {
      session.exited = true;
      for (const [, waiter] of session.pendingGuiReqs) {
        clearTimeout(waiter.timer);
        waiter.resolve({ ok: false });
      }
      session.pendingGuiReqs.clear();
      const exitMsg = JSON.stringify({ type: "exit", code: 0 });
      for (const client of session.clients) {
        client.write(`data: ${exitMsg}\n\n`);
      }
      setTimeout(() => sessions.delete(id), 15000);
    });

    res.json({ sessionId: id });
  });

  app.get("/api/terminal/stream", (req, res) => {
    const id = String(req.query.id || "");
    const session = sessions.get(id);
    if (!session) {
      res.status(404).json({ error: "Session not found" });
      return;
    }

    res.setHeader("Content-Type", "text/event-stream");
    res.setHeader("Cache-Control", "no-cache, no-transform");
    res.setHeader("Connection", "keep-alive");
    res.setHeader("X-Accel-Buffering", "no");
    res.flushHeaders();
    res.write(": connected\n\n");

    for (const buffered of session.buffer) {
      res.write(`data: ${buffered}\n\n`);
    }
    if (session.latestGuiState) {
      res.write(`data: ${session.latestGuiState}\n\n`);
    }

    session.clients.add(res);
    req.on("close", () => {
      session.clients.delete(res);
    });
  });

  app.post("/api/terminal/input", (req, res) => {
    const id = String(req.body?.sessionId || "");
    const data = String(req.body?.data || "");
    const session = sessions.get(id);
    if (!session || session.exited) {
      res.status(404).json({ error: "Session unavailable" });
      return;
    }
    const b64 = Buffer.from(data, "utf-8").toString("base64");
    session.proc.stdin.write(JSON.stringify({ type: "input", data: b64 }) + "\n");
    res.json({ ok: true });
  });

  app.post("/api/terminal/resize", (req, res) => {
    const id = String(req.body?.sessionId || "");
    const cols = Number(req.body?.cols) || 100;
    const rows = Number(req.body?.rows) || 30;
    const session = sessions.get(id);
    if (!session || session.exited) {
      res.status(404).json({ error: "Session unavailable" });
      return;
    }
    session.proc.stdin.write(JSON.stringify({ type: "resize", cols, rows }) + "\n");
    res.json({ ok: true });
  });

  app.post("/api/terminal/gui", async (req, res) => {
    const id = String(req.body?.sessionId || "");
    const event = req.body?.event ?? {};
    const session = sessions.get(id);
    if (!session || session.exited) {
      res.status(404).json({ error: "Session unavailable" });
      return;
    }
    const reqId = crypto.randomUUID();
    const result = await new Promise<{ ok: boolean; seq?: number; state?: unknown }>((resolve) => {
      const timer = setTimeout(() => {
        session.pendingGuiReqs.delete(reqId);
        resolve({ ok: true });
      }, 4000);
      session.pendingGuiReqs.set(reqId, { resolve, timer });
      session.proc.stdin.write(JSON.stringify({ type: "gui_event", reqId, event }) + "\n");
    });
    res.json(result);
  });

  app.delete("/api/terminal/session", (req, res) => {
    const id = String(req.query.id || "");
    const session = sessions.get(id);
    if (session) {
      session.proc.kill();
      sessions.delete(id);
    }
    res.json({ ok: true });
  });

  // Real HTTP/HTTPS URL probe for the in-app Firefox browser (inspects status, title, and frame-blocking headers)
  app.get("/api/browser/probe", async (req, res) => {
    const rawUrl = String(req.query.url || "").trim();
    if (!rawUrl) {
      res.status(400).json({ ok: false, error: "Missing url parameter." });
      return;
    }
    try {
      const { res: upstream, finalUrl } = await safeFetchWithRedirects(rawUrl, {
        method: "GET",
        timeoutMs: PROBE_TIMEOUT_MS,
      });
      const contentType = upstream.headers.get("content-type") || "";
      const { blocked, reason } = checkFrameBlocking(upstream.headers);
      let title = "";
      if (contentType.toLowerCase().includes("text/html")) {
        const { buf } = await readBodyCapped(upstream, PROBE_MAX_BYTES);
        const htmlHead = buf.toString("utf-8");
        const tm = htmlHead.match(/<title[^>]*>([\s\S]*?)<\/title>/i);
        if (tm && tm[1]) {
          title = decodeBasicHtmlEntities(tm[1]).slice(0, 160);
        }
      } else {
        await upstream.body?.cancel().catch(() => {});
      }
      const isDownloadable =
        (upstream.headers.get("content-disposition") || "").toLowerCase().includes("attachment");
      res.json({
        ok: true,
        status: upstream.status,
        statusText: upstream.statusText,
        finalUrl,
        contentType,
        title,
        embeddable: !blocked && !isDownloadable,
        blockReason: isDownloadable ? "Content-Disposition: attachment" : reason,
      });
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Network request failed.";
      res.status(200).json({
        ok: false,
        error: msg.includes("aborted") || msg.includes("timeout") ? "Request timed out." : msg,
      });
    }
  });

  // Download a real external file into the active ArchOS ephemeral VFS (~/Downloads/)
  app.post("/api/browser/download", async (req, res) => {
    const rawUrl = String(req.body?.url || "").trim();
    const sessionId = String(req.body?.sessionId || "").trim();
    const winId = String(req.body?.winId || "").trim();
    const requestedName = typeof req.body?.filename === "string" ? req.body.filename : "";

    const session = sessions.get(sessionId);
    if (!session || session.exited) {
      res.status(404).json({ ok: false, error: "Active ArchOS session not found." });
      return;
    }
    if (!rawUrl) {
      res.status(400).json({ ok: false, error: "Missing download URL." });
      return;
    }
    try {
      const { res: upstream, finalUrl } = await safeFetchWithRedirects(rawUrl, {
        method: "GET",
        timeoutMs: DOWNLOAD_TIMEOUT_MS,
      });
      if (!upstream.ok) {
        await upstream.body?.cancel().catch(() => {});
        res.json({ ok: false, error: `HTTP ${upstream.status} ${upstream.statusText || "error"}` });
        return;
      }
      const { buf, truncated } = await readBodyCapped(upstream, DOWNLOAD_MAX_BYTES + 1);
      if (truncated || buf.byteLength > DOWNLOAD_MAX_BYTES) {
        res.json({
          ok: false,
          error: `File exceeds the ${Math.round(DOWNLOAD_MAX_BYTES / 1024)} KB ephemeral VFS download limit. Open the URL externally to download larger files.`,
        });
        return;
      }
      const contentType = upstream.headers.get("content-type") || "application/octet-stream";
      const cd = upstream.headers.get("content-disposition") || "";
      const cdMatch = cd.match(/filename\*?=(?:UTF-8''|"?)([^";\n]+)"?/i);
      const parsedFinal = new URL(finalUrl);
      const filename = sanitizeDownloadFilename(
        requestedName || (cdMatch ? decodeURIComponent(cdMatch[1]) : ""),
        parsedFinal
      );
      const isText =
        /^text\//i.test(contentType) ||
        /(json|xml|javascript|svg|csv|yaml|x-sh|x-python)/i.test(contentType);

      const reqId = crypto.randomUUID();
      const guiRes = await new Promise<{ ok: boolean; seq?: number; state?: unknown }>((resolve) => {
        const timer = setTimeout(() => {
          session.pendingGuiReqs.delete(reqId);
          resolve({ ok: false });
        }, 4000);
        session.pendingGuiReqs.set(reqId, { resolve, timer });
        session.proc.stdin.write(
          JSON.stringify({
            type: "gui_event",
            reqId,
            event: {
              type: "app.action",
              payload: {
                winId,
                action: "saveDownload",
                filename,
                url: finalUrl,
                contentType,
                isText,
                size: buf.byteLength,
                contentBase64: buf.toString("base64"),
              },
            },
          }) + "\n"
        );
      });

      if (!guiRes.ok) {
        res.json({ ok: false, error: "Timed out saving file to ArchOS VFS." });
        return;
      }

      res.json({
        ok: true,
        filename,
        vfsPath: `~/Downloads/${filename}`,
        size: buf.byteLength,
        contentType,
        isText,
        finalUrl,
        seq: guiRes.seq,
        state: guiRes.state,
      });
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Download failed.";
      res.json({
        ok: false,
        error: msg.includes("aborted") || msg.includes("timeout") ? "Download timed out." : msg,
      });
    }
  });

  if (process.env.NODE_ENV !== "production") {
    const vite = await createViteServer({
      server: { middlewareMode: true },
      appType: "spa",
    });
    app.use(vite.middlewares);
  } else {
    const distDir = path.resolve(process.cwd(), "dist");
    app.use(express.static(distDir));
    app.get("*", (_req, res) => {
      res.sendFile(path.join(distDir, "index.html"));
    });
  }

  app.listen(3000, "0.0.0.0", () => {
    console.log("ArchOS Web Terminal server listening on http://localhost:3000");
  });
}

startServer();
