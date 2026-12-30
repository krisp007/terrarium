import { NextRequest, NextResponse } from "next/server";

const backend = process.env.TERRARIUM_API_URL ?? process.env.TERRARIUM_PI_URL ?? "http://127.0.0.1:8080";

async function readPayload(response: Response): Promise<Record<string, unknown>> {
  const text = await response.text();
  try {
    return JSON.parse(text) as Record<string, unknown>;
  } catch {
    return { error: text || "Pi settings API returned an invalid response" };
  }
}

export async function GET() {
  try {
    const response = await fetch(`${backend}/api/settings`, { cache: "no-store" });
    return NextResponse.json(await readPayload(response), { status: response.status });
  } catch {
    return NextResponse.json({ error: "Pi settings API unavailable" }, { status: 503 });
  }
}

export async function PUT(request: NextRequest) {
  try {
    const response = await fetch(`${backend}/api/settings`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(await request.json()),
    });
    return NextResponse.json(await readPayload(response), { status: response.status });
  } catch {
    return NextResponse.json({ error: "Could not save settings to the Raspberry Pi" }, { status: 503 });
  }
}
