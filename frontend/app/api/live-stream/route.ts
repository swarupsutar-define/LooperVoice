import { NextRequest } from "next/server";

export const dynamic = "force-dynamic";

export async function GET(request: NextRequest) {
  const token = request.nextUrl.searchParams.get("token");
  if (!token) {
    return new Response("Unauthorized", { status: 401 });
  }

  const backendUrl = `${process.env.API_BASE_URL || "http://localhost:8000"}/admin/live/stream?token=${encodeURIComponent(token)}`;

  let backendResponse: Response;
  try {
    backendResponse = await fetch(backendUrl, {
      headers: { Accept: "text/event-stream", "Cache-Control": "no-cache" },
      // @ts-expect-error — Node.js fetch supports duplex for streaming
      duplex: "half",
    });
  } catch {
    return new Response("Backend unreachable", { status: 502 });
  }

  if (!backendResponse.ok) {
    return new Response("Backend error", { status: backendResponse.status });
  }

  return new Response(backendResponse.body, {
    headers: {
      "Content-Type": "text/event-stream",
      "Cache-Control": "no-cache",
      "X-Accel-Buffering": "no",
      Connection: "keep-alive",
    },
  });
}
