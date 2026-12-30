import { CosmosClient, type Container } from "@azure/cosmos";

export const deviceId = process.env.COSMOS_DEVICE_ID ?? "terrarium-pi";

let client: CosmosClient | undefined;

export function container(name: string): Container {
  const endpoint = process.env.COSMOS_URL;
  const key = process.env.COSMOS_KEY;
  if (!endpoint || !key) throw new Error("COSMOS_URL and COSMOS_KEY are not configured");
  client ??= new CosmosClient({ endpoint, key });
  return client.database(process.env.COSMOS_DATABASE ?? "db-terrarium").container(name);
}

// The dashboard is public: caching keeps visitor traffic from multiplying database costs.
export function cached<T>(milliseconds: number, load: () => Promise<T>): () => Promise<T> {
  let expires = 0;
  let value: Promise<T> | undefined;
  return () => {
    if (!value || Date.now() >= expires) {
      expires = Date.now() + milliseconds;
      value = load().catch((error) => {
        expires = 0;
        throw error;
      });
    }
    return value;
  };
}
