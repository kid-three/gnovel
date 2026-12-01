// The only way the frontend talks to the network: our own backend API.
// Types in ./schema.ts are generated from the FastAPI OpenAPI schema (npm run gen:api).
import createClient from 'openapi-fetch';

import type { components, paths } from './schema';

export type Schemas = components['schemas'];
export type Project = Schemas['ProjectRead'];
export type ProjectOutline = Schemas['ProjectOutline'];
export type ContextDocument = Schemas['ContextDocumentSummary'];
export type SessionSummary = Schemas['SessionSummary'];
export type SessionDetail = Schemas['SessionDetail'];
export type Proposal = Schemas['ProposalRead'];
export type TurnResult = Schemas['TurnResult'];
export type ModeModels = Schemas['ModeModels'];
export type ImageVersion = Schemas['ImageVersionRead'];

export const api = createClient<paths>({
  baseUrl: typeof window === 'undefined' ? '' : window.location.origin,
  // Look up fetch at call time so tests can stub it.
  fetch: (request) => globalThis.fetch(request),
});

export class ApiError extends Error {}

/** Turn an openapi-fetch result into data, or throw with the backend's message. */
export function unwrap<T>(result: { data?: T; error?: unknown; response: Response }): T {
  if (result.error !== undefined || !result.response.ok) {
    const detail = (result.error as { detail?: unknown } | undefined)?.detail;
    throw new ApiError(
      typeof detail === 'string' ? detail : `Request failed (${result.response.status})`,
    );
  }
  return result.data as T;
}
