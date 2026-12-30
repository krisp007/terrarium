import { NextResponse } from "next/server";
import { cached, container, deviceId } from "../cosmos";

export const dynamic = "force-dynamic";

// The Pi uploads every 15 minutes; two missed uploads mean it is offline.
const STALE_AFTER_SECONDS = 35 * 60;

const latestSnapshot = cached(60_000, async () => {
  const { resources } = await container("device_status").items.query({
    query: "SELECT TOP 1 * FROM c WHERE c.id = @id AND c.deviceId = @deviceId",
    parameters: [{ name: "@id", value: `status-${deviceId}` }, { name: "@deviceId", value: deviceId }],
  }).fetchAll();
  return resources[0];
});

export async function GET() {
  try {
    const snapshot = await latestSnapshot();
    if (!snapshot) return NextResponse.json({ error: "No status uploaded yet" }, { status: 503 });
    const status = snapshot.values;
    const stale = Date.now() / 1000 - snapshot.timestamp > STALE_AFTER_SECONDS;
    const state = (value: unknown) => stale ? "offline" : value;
    // Only pass on what the dashboard shows; the snapshot also holds network details.
    return NextResponse.json({
      updatedAt: snapshot.timestamp,
      stale,
      service: { status: state(status.service?.status) },
      mqtt: { status: state(status.mqtt?.status) },
      esp32: { status: state(status.esp32?.status), sensors: status.esp32?.sensors },
      moxa: { status: state(status.moxa?.status), outputs: status.moxa?.outputs },
      commands: {
        "esp32/cmd/fans": status.commands?.["esp32/cmd/fans"],
        "esp32/cmd/lights": status.commands?.["esp32/cmd/lights"],
        "moxa/cmd/output": status.commands?.["moxa/cmd/output"],
      },
      climate: status.climate,
    });
  } catch (error) {
    console.error(error);
    return NextResponse.json({ error: "Cloud status unavailable" }, { status: 503 });
  }
}
