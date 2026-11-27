// All network calls go to our own backend. Never call external APIs from here.
// Types will be generated from the FastAPI OpenAPI schema in a later step.

export type HealthResponse = { status: 'ok' };

export async function fetchHealth(): Promise<HealthResponse> {
  const response = await fetch('/health');
  if (!response.ok) throw new Error(`Health check failed: ${response.status}`);
  return (await response.json()) as HealthResponse;
}
