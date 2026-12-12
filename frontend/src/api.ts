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
