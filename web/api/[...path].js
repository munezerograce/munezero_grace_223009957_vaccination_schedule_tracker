module.exports = async function forward(request, response) {
  response.setHeader("Cache-Control", "no-store");
  const method = request.method;
  if (!["GET", "POST", "PATCH"].includes(method)) {
    return response.status(405).json({ error: "Method not allowed." });
  }
  try {
    const upstream = new URL(process.env.RENDER_BACKEND_URL);
    if (upstream.protocol !== "https:" || upstream.username || upstream.password) {
      throw new Error("Invalid backend configuration");
    }
    const path = new URL(request.url, "https://tracker.invalid");
    if (!path.pathname.startsWith("/api/")) {
      return response.status(404).json({ error: "API route not found." });
    }
    upstream.pathname = path.pathname;
    upstream.search = path.search;
    const headers = { Accept: "application/json" };
    for (const name of ["authorization", "origin", "sec-fetch-site"]) {
      if (request.headers[name]) headers[name] = request.headers[name];
    }
    let body;
    if (method !== "GET") {
      headers["Content-Type"] = "application/json";
      body = typeof request.body === "string" ? request.body : JSON.stringify(request.body ?? {});
    }
    const backend = await fetch(upstream, { method, headers, body, redirect: "error", signal: AbortSignal.timeout(25000) });
    response.status(backend.status);
    response.setHeader("Content-Type", backend.headers.get("content-type") || "application/json");
    return response.send(await backend.text());
  } catch {
    return response.status(502).json({ error: "The tracker backend is unavailable." });
  }
};
