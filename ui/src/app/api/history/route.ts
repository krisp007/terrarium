import { NextResponse } from "next/server";
import { cached, container, deviceId } from "../cosmos";

export const dynamic = "force-dynamic";

const BUCKET_SECONDS = 15 * 60;

// The last reading of every quarter hour over the past 24 hours, newest first.
const dayOfReadings = cached(5 * 60_000, async () => {
  const { resources } = await container("sensor_readings").items.query({
    query: 'SELECT c.timestamp, c["values"] AS readings FROM c WHERE c.deviceId = @deviceId AND c.source = "esp32_sensors" AND c.timestamp > @since ORDER BY c.timestamp ASC',
    parameters: [{ name: "@deviceId", value: deviceId }, { name: "@since", value: Date.now() / 1000 - 24 * 60 * 60 }],
  }).fetchAll();
  const buckets = new Map(resources.map((item) => [Math.floor(item.timestamp / BUCKET_SECONDS), item]));
  return Array.from(buckets.values(), (item) => ({ timestamp: item.timestamp, source: "esp32_sensors", values: item.readings })).reverse();
});

export async function GET() {
  try {
    return NextResponse.json(await dayOfReadings());
  } catch (error) {
    console.error(error);
    return NextResponse.json({ error: "Cloud history unavailable" }, { status: 503 });
  }
}
