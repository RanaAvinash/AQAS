export interface Health {
  status: string;
  version: string;
  database: boolean;
  ai_available: boolean;
}

export interface Project {
  id: number;
  name: string;
  description: string;
}

export interface DocumentSummary {
  id: number;
  project_id: number;
  name: string;
  kind: "txt" | "docx" | "pdf";
  size_bytes: number;
  created_at: string;
}

export interface DocumentFull extends DocumentSummary {
  content: string;
}

export interface ImportFailure {
  name: string;
  error: string;
}

export interface ImportResult {
  imported: DocumentSummary[];
  failed: ImportFailure[];
}

export const SUPPORTED_FILE_TYPES = ".txt,.docx,.pdf";

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const headers =
    init?.body instanceof FormData ? undefined : { "Content-Type": "application/json" };
  const res = await fetch(`/api${path}`, { headers, ...init });
  if (res.status === 204) return undefined as T;
  if (!res.ok) {
    const body = await res.json().catch(() => null);
    const detail = body?.detail;
    // An import where every file failed returns the per-file errors as detail.
    if (Array.isArray(detail) && detail.every((d) => "name" in d && "error" in d)) {
      return { imported: [], failed: detail } as T;
    }
    throw new Error(typeof detail === "string" ? detail : `Request failed (${res.status})`);
  }
  return (await res.json()) as T;
}

export const api = {
  health: () => request<Health>("/health"),
  listProjects: () => request<Project[]>("/projects"),
  createProject: (name: string, description = "") =>
    request<Project>("/projects", {
      method: "POST",
      body: JSON.stringify({ name, description }),
    }),
  listDocuments: (projectId: number) =>
    request<DocumentSummary[]>(`/projects/${projectId}/documents`),
  importDocuments: (projectId: number, files: File[]) => {
    const form = new FormData();
    files.forEach((f) => form.append("files", f));
    return request<ImportResult>(`/projects/${projectId}/documents`, {
      method: "POST",
      body: form,
    });
  },
  getDocument: (id: number) => request<DocumentFull>(`/documents/${id}`),
  deleteDocument: (id: number) => request<void>(`/documents/${id}`, { method: "DELETE" }),
};

export interface Code {
  id: number;
  project_id: number;
  parent_id: number | null;
  name: string;
  description: string;
  color: string;
  reference_count: number;
  document_count: number;
}

export interface CodeInput {
  name?: string;
  parent_id?: number | null;
  description?: string;
  color?: string;
  move_to_root?: boolean;
}

/** A coded span; start/end are Unicode code point offsets, end exclusive. */
export interface Reference {
  id: number;
  code_id: number;
  document_id: number;
  start: number;
  end: number;
  created_by: string;
}

export interface CodeReference extends Omit<Reference, "code_id"> {
  document_name: string;
  text: string;
  created_at: string;
}

const json = (body: unknown) => JSON.stringify(body);

export const codesApi = {
  list: (projectId: number) => request<Code[]>(`/projects/${projectId}/codes`),
  create: (projectId: number, input: CodeInput) =>
    request<Code>(`/projects/${projectId}/codes`, { method: "POST", body: json(input) }),
  update: (id: number, input: CodeInput) =>
    request<Code>(`/codes/${id}`, { method: "PATCH", body: json(input) }),
  remove: (id: number) => request<void>(`/codes/${id}`, { method: "DELETE" }),
  merge: (id: number, targetId: number) =>
    request<Code>(`/codes/${id}/merge-into/${targetId}`, { method: "POST" }),
  references: (id: number) => request<CodeReference[]>(`/codes/${id}/references`),
};

export const codingApi = {
  list: (documentId: number) => request<Reference[]>(`/documents/${documentId}/references`),
  code: (documentId: number, codeId: number, start: number, end: number) =>
    request<Reference[]>(`/documents/${documentId}/code`, {
      method: "POST",
      body: json({ code_id: codeId, start, end }),
    }),
  uncode: (documentId: number, codeId: number, start: number, end: number) =>
    request<Reference[]>(`/documents/${documentId}/uncode`, {
      method: "POST",
      body: json({ code_id: codeId, start, end }),
    }),
};
