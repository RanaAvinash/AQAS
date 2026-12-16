export interface Health {
  status: string;
  version: string;
  database: boolean;
  ai_available: boolean;
  transcription_available?: boolean;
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
  kind: "txt" | "docx" | "pdf" | "audio" | "video";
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

export const MEDIA_FILE_TYPES = ".mp3,.m4a,.wav,.ogg,.oga,.flac,.mp4,.m4v,.webm,.mov";
export const SUPPORTED_FILE_TYPES = `.txt,.docx,.pdf,${MEDIA_FILE_TYPES}`;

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

export interface QdpxImport {
  project: Project;
  counts: Record<string, number>;
  warnings: string[];
}

export const api = {
  health: () => request<Health>("/health"),
  importQdpx: (file: File) => {
    const form = new FormData();
    form.append("file", file);
    return request<QdpxImport>("/import/qdpx", { method: "POST", body: form });
  },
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

const CODER_KEY = "aqas.coder";
export const DEFAULT_CODER = "human";

/** The name new coding is recorded under, kept per browser. */
export function getCoder(): string {
  try {
    return localStorage.getItem(CODER_KEY)?.trim() || DEFAULT_CODER;
  } catch {
    return DEFAULT_CODER;
  }
}

export function setCoder(name: string): void {
  try {
    if (name.trim()) localStorage.setItem(CODER_KEY, name.trim().slice(0, 32));
    else localStorage.removeItem(CODER_KEY);
  } catch {
    // Storage can be unavailable (private mode); coding then uses the default name.
  }
}

export const codingApi = {
  list: (documentId: number) => request<Reference[]>(`/documents/${documentId}/references`),
  code: (documentId: number, codeId: number, start: number, end: number) =>
    request<Reference[]>(`/documents/${documentId}/code`, {
      method: "POST",
      body: json({ code_id: codeId, start, end, coder: getCoder() }),
    }),
  uncode: (documentId: number, codeId: number, start: number, end: number) =>
    request<Reference[]>(`/documents/${documentId}/uncode`, {
      method: "POST",
      body: json({ code_id: codeId, start, end, coder: getCoder() }),
    }),
};

export type AttributeType = "text" | "number" | "date";

export interface Attribute {
  id: number;
  name: string;
  type: AttributeType;
}

export interface Classification {
  id: number;
  name: string;
  attributes: Attribute[];
  case_count: number;
}

export interface Case {
  id: number;
  name: string;
  description: string;
  classification_id: number | null;
  /** attribute id -> value */
  values: Record<string, string>;
  document_ids: number[];
  passage_count: number;
}

export interface CaseReference {
  id: number;
  case_id: number;
  document_id: number;
  start: number;
  end: number;
}

export interface CaseImportSummary {
  classification: Classification;
  cases_created: number;
  cases_updated: number;
  attributes_created: string[];
  errors: string[];
}

export const casesApi = {
  classifications: (projectId: number) =>
    request<Classification[]>(`/projects/${projectId}/classifications`),
  createClassification: (projectId: number, name: string) =>
    request<Classification>(`/projects/${projectId}/classifications`, {
      method: "POST",
      body: json({ name }),
    }),
  deleteClassification: (id: number) =>
    request<void>(`/classifications/${id}`, { method: "DELETE" }),
  createAttribute: (classificationId: number, name: string, type: AttributeType) =>
    request<Attribute>(`/classifications/${classificationId}/attributes`, {
      method: "POST",
      body: json({ name, type }),
    }),
  deleteAttribute: (id: number) => request<void>(`/attributes/${id}`, { method: "DELETE" }),
  list: (projectId: number) => request<Case[]>(`/projects/${projectId}/cases`),
  create: (projectId: number, name: string, classificationId: number | null) =>
    request<Case>(`/projects/${projectId}/cases`, {
      method: "POST",
      body: json({ name, classification_id: classificationId }),
    }),
  fromDocuments: (projectId: number, documentIds: number[], classificationId: number | null) =>
    request<Case[]>(`/projects/${projectId}/cases/from-documents`, {
      method: "POST",
      body: json({ document_ids: documentIds, classification_id: classificationId }),
    }),
  update: (
    id: number,
    input: { name?: string; classification_id?: number; unclassify?: boolean },
  ) => request<Case>(`/cases/${id}`, { method: "PATCH", body: json(input) }),
  setValues: (id: number, values: Record<number, string>) =>
    request<Case>(`/cases/${id}/values`, { method: "PUT", body: json(values) }),
  setDocuments: (id: number, documentIds: number[]) =>
    request<Case>(`/cases/${id}/documents`, { method: "PUT", body: json(documentIds) }),
  remove: (id: number) => request<void>(`/cases/${id}`, { method: "DELETE" }),
  importSheet: (projectId: number, file: File, classificationName: string) => {
    const form = new FormData();
    form.append("file", file);
    form.append("classification_name", classificationName);
    return request<CaseImportSummary>(`/projects/${projectId}/cases/import`, {
      method: "POST",
      body: form,
    });
  },
};

export type SurveyRole = "id" | "attribute" | "open" | "ignore";

export interface SurveyColumn {
  index: number;
  name: string;
  role: SurveyRole;
  type: string;
  filled: number;
  samples: string[];
}

export interface SurveyImportResult {
  classification: { id: number; name: string };
  cases_created: number;
  cases_updated: number;
  documents: { id: number; name: string; answers: number }[];
  errors: string[];
}

export const surveysApi = {
  preview: (projectId: number, file: File) => {
    const form = new FormData();
    form.append("file", file);
    return request<{ rows: number; columns: SurveyColumn[] }>(
      `/projects/${projectId}/surveys/preview`,
      { method: "POST", body: form },
    );
  },
  import: (
    projectId: number,
    file: File,
    config: { roles: Record<number, SurveyRole>; classification: string; case_prefix: string },
  ) => {
    const form = new FormData();
    form.append("file", file);
    form.append("config", JSON.stringify(config));
    return request<SurveyImportResult>(`/projects/${projectId}/surveys/import`, {
      method: "POST",
      body: form,
    });
  },
};

export interface TranscriptSegment {
  id: number;
  start_ms: number;
  end_ms: number;
  start: number;
  end: number;
  speaker: string;
}

export interface Transcript {
  status: "" | "running" | "done" | "failed";
  error: string;
  content: string;
  segments: TranscriptSegment[];
}

export const mediaApi = {
  url: (documentId: number) => `/api/documents/${documentId}/media`,
  transcript: (documentId: number) => request<Transcript>(`/documents/${documentId}/transcript`),
  importTranscript: (documentId: number, file: File) => {
    const form = new FormData();
    form.append("file", file);
    return request<Transcript>(`/documents/${documentId}/transcript`, {
      method: "POST",
      body: form,
    });
  },
  transcribe: (documentId: number) =>
    request<Transcript>(`/documents/${documentId}/transcribe`, { method: "POST" }),
};

export type LinkType = "document" | "code" | "case";

export interface Memo {
  id: number;
  title: string;
  body: string;
  link: { type: LinkType; id: number } | null;
  link_name: string | null;
  created_at: string;
  updated_at: string;
}

export interface Annotation {
  id: number;
  document_id: number;
  document_name: string;
  start: number;
  end: number;
  body: string;
  text: string;
  created_at: string;
}

export const memosApi = {
  list: (projectId: number) => request<Memo[]>(`/projects/${projectId}/memos`),
  get: (id: number) => request<Memo>(`/memos/${id}`),
  create: (projectId: number, title: string, link?: { type: LinkType; id: number }) =>
    request<Memo>(`/projects/${projectId}/memos`, {
      method: "POST",
      body: json({ title, link: link ?? null }),
    }),
  update: (id: number, input: { title?: string; body?: string }) =>
    request<Memo>(`/memos/${id}`, { method: "PATCH", body: json(input) }),
  remove: (id: number) => request<void>(`/memos/${id}`, { method: "DELETE" }),
  linked: (projectId: number, type: LinkType, id: number) =>
    request<Memo | null>(`/projects/${projectId}/linked-memo?type=${type}&id=${id}`),
  /** Open the memo linked to an item, creating it on first use. */
  openLinked: async (projectId: number, type: LinkType, id: number, name: string) =>
    (await memosApi.linked(projectId, type, id)) ??
    memosApi.create(projectId, `${name} memo`, { type, id }),
};

export const annotationsApi = {
  forDocument: (documentId: number) =>
    request<Annotation[]>(`/documents/${documentId}/annotations`),
  create: (documentId: number, start: number, end: number, body: string) =>
    request<Annotation>(`/documents/${documentId}/annotations`, {
      method: "POST",
      body: json({ start, end, body }),
    }),
  remove: (id: number) => request<void>(`/annotations/${id}`, { method: "DELETE" }),
};

export interface TextHit {
  start: number;
  end: number;
  before: string;
  match: string;
  after: string;
}

export interface SearchResults {
  query: string;
  documents: { id: number; name: string; hit_count: number; hits: TextHit[] }[];
  items: {
    type: "code" | "case" | "memo" | "annotation";
    id: number;
    name: string;
    snippet: string;
    document_id: number | null;
  }[];
}

export type SetItemType = "document" | "code" | "case";

export interface ItemSet {
  id: number;
  name: string;
  description: string;
  members: { type: SetItemType; id: number; name: string }[];
}

export interface SeeAlsoLink {
  id: number;
  document_id: number;
  start: number;
  end: number;
  target_document_id: number;
  target_document_name: string;
  target_start: number | null;
  target_end: number | null;
  target_text: string | null;
  note: string;
  direction: "outgoing" | "incoming";
  source_document_name: string;
}

export const searchApi = {
  search: (projectId: number, q: string) =>
    request<SearchResults>(`/projects/${projectId}/search?q=${encodeURIComponent(q)}`),
};

export const setsApi = {
  list: (projectId: number) => request<ItemSet[]>(`/projects/${projectId}/sets`),
  create: (projectId: number, name: string) =>
    request<ItemSet>(`/projects/${projectId}/sets`, { method: "POST", body: json({ name }) }),
  remove: (id: number) => request<void>(`/sets/${id}`, { method: "DELETE" }),
  addMembers: (id: number, members: { type: SetItemType; id: number }[]) =>
    request<ItemSet>(`/sets/${id}/members`, { method: "POST", body: json(members) }),
  removeMembers: (id: number, members: { type: SetItemType; id: number }[]) =>
    request<ItemSet>(`/sets/${id}/members/remove`, { method: "POST", body: json(members) }),
};

export const linksApi = {
  forDocument: (documentId: number) => request<SeeAlsoLink[]>(`/documents/${documentId}/links`),
  create: (
    documentId: number,
    input: { start: number; end: number; target_document_id: number; note?: string },
  ) =>
    request<SeeAlsoLink>(`/documents/${documentId}/links`, {
      method: "POST",
      body: json(input),
    }),
  remove: (id: number) => request<void>(`/links/${id}`, { method: "DELETE" }),
};

export const caseCodingApi = {
  list: (documentId: number) =>
    request<CaseReference[]>(`/documents/${documentId}/case-references`),
  code: (documentId: number, caseId: number, start: number, end: number) =>
    request<CaseReference[]>(`/documents/${documentId}/case-code`, {
      method: "POST",
      body: json({ case_id: caseId, start, end }),
    }),
  uncode: (documentId: number, caseId: number, start: number, end: number) =>
    request<CaseReference[]>(`/documents/${documentId}/case-uncode`, {
      method: "POST",
      body: json({ case_id: caseId, start, end }),
    }),
  passages: (caseId: number) =>
    request<(CaseReference & { document_name: string; text: string })[]>(
      `/cases/${caseId}/references`,
    ),
};

/** Which text a query looks at. Leave a field out for no limit. */
export interface QueryScope {
  document_ids?: number[];
  set_id?: number;
  case_ids?: number[];
  attribute_id?: number;
  attribute_value?: string;
}

export interface WordFrequencyInput extends QueryScope {
  code_id?: number;
  min_length?: number;
  limit?: number;
  exclude_stop_words?: boolean;
  extra_stop_words?: string[];
}

export interface WordCount {
  word: string;
  count: number;
  percentage: number;
  document_count: number;
}

export interface WordFrequencyResult {
  total_words: number;
  document_count: number;
  words: WordCount[];
}

export interface CodingQueryInput extends QueryScope {
  all_of: number[];
  any_of: number[];
  none_of: number[];
  include_subcodes: boolean;
}

export interface Passage {
  document_id: number;
  document_name: string;
  start: number;
  end: number;
  text: string;
  truncated: boolean;
}

export interface CodingQueryResult {
  passage_count: number;
  document_count: number;
  character_count: number;
  passages: Passage[];
}

export type MatrixColumnKind = "codes" | "cases" | "attribute";

export interface MatrixInput extends QueryScope {
  rows: number[];
  column_kind: MatrixColumnKind;
  column_ids?: number[];
  column_attribute_id?: number;
  include_subcodes: boolean;
}

export interface MatrixCell {
  references: number;
  documents: number;
  characters: number;
}

export interface MatrixResult {
  rows: { id: number; label: string }[];
  /** id is a code or case id; value is an attribute value. */
  columns: { label: string; id: number | null; value: string | null }[];
  cells: MatrixCell[][];
}

export interface Coder {
  name: string;
  reference_count: number;
}

export interface ComparisonRow {
  code_id: number;
  code_name: string;
  /** null on the summary row that pools all files for a code */
  document_id: number | null;
  document_name: string | null;
  both: number;
  a_only: number;
  b_only: number;
  neither: number;
  agreement: number;
  kappa: number;
}

export interface ComparisonResult {
  coder_a: string;
  coder_b: string;
  rows: ComparisonRow[];
}

export interface ComparisonInput extends QueryScope {
  coder_a: string;
  coder_b: string;
  code_ids: number[];
}

export interface CodeSummary {
  id: number;
  parent_id: number | null;
  name: string;
  color: string;
  references: number;
  documents: number;
  characters: number;
}

export interface FileCoverage {
  document_id: number;
  document_name: string;
  references: number;
  characters: number;
  length: number;
  coverage: number;
}

export const queriesApi = {
  codeSummary: (projectId: number, input: QueryScope & { include_subcodes: boolean }) =>
    request<CodeSummary[]>(`/projects/${projectId}/queries/code-summary`, {
      method: "POST",
      body: json(input),
    }),
  codeCoverage: (
    projectId: number,
    input: QueryScope & { code_id: number; include_subcodes: boolean },
  ) =>
    request<FileCoverage[]>(`/projects/${projectId}/queries/code-coverage`, {
      method: "POST",
      body: json(input),
    }),
  coders: (projectId: number) => request<Coder[]>(`/projects/${projectId}/coders`),
  comparison: (projectId: number, input: ComparisonInput) =>
    request<ComparisonResult>(`/projects/${projectId}/queries/coding-comparison`, {
      method: "POST",
      body: json(input),
    }),
  matrix: (projectId: number, input: MatrixInput) =>
    request<MatrixResult>(`/projects/${projectId}/queries/matrix`, {
      method: "POST",
      body: json(input),
    }),
  wordFrequency: (projectId: number, input: WordFrequencyInput) =>
    request<WordFrequencyResult>(`/projects/${projectId}/queries/word-frequency`, {
      method: "POST",
      body: json(input),
    }),
  coding: (projectId: number, input: CodingQueryInput) =>
    request<CodingQueryResult>(`/projects/${projectId}/queries/coding`, {
      method: "POST",
      body: json(input),
    }),
};

export interface AiSummary {
  summary: string;
  key_points: string[];
  model: string;
  created_at: string;
}

export interface CodeSuggestion {
  id: number;
  document_id: number;
  code_id: number | null;
  code_name: string;
  is_new_code: boolean;
  /** "codes" for thematic suggestions, "sentiment" for codes under "Sentiment". */
  kind: "codes" | "sentiment";
  start: number;
  end: number;
  text: string;
  rationale: string;
  status: "pending" | "accepted" | "rejected";
  model: string;
}

export interface CodebookProposal {
  action: "describe" | "rename" | "merge";
  code_id: number;
  code_name: string;
  target_code_id: number | null;
  target_code_name: string | null;
  new_name: string | null;
  description: string | null;
  rationale: string;
}

export interface AiEvent {
  id: number;
  action: string;
  document_name: string;
  detail: string;
  model: string;
  created_at: string;
}

export const aiApi = {
  reviewCodebook: (projectId: number) =>
    request<CodebookProposal[]>(`/projects/${projectId}/ai/codebook-review`, { method: "POST" }),
  applyProposal: (projectId: number, proposal: CodebookProposal) =>
    request<Code>(`/projects/${projectId}/ai/codebook-review/apply`, {
      method: "POST",
      body: json(proposal),
    }),
  audit: (projectId: number) => request<AiEvent[]>(`/projects/${projectId}/ai/audit`),
  summary: (documentId: number) => request<AiSummary | null>(`/documents/${documentId}/ai/summary`),
  summarize: (documentId: number) =>
    request<AiSummary>(`/documents/${documentId}/ai/summary`, { method: "POST" }),
  suggestions: (documentId: number) =>
    request<CodeSuggestion[]>(`/documents/${documentId}/ai/suggestions`),
  suggest: (documentId: number, allowNewCodes: boolean) =>
    request<CodeSuggestion[]>(`/documents/${documentId}/ai/suggestions`, {
      method: "POST",
      body: json({ allow_new_codes: allowNewCodes }),
    }),
  accept: (id: number) =>
    request<{ suggestion: CodeSuggestion; references: Reference[] }>(`/suggestions/${id}/accept`, {
      method: "POST",
    }),
  reject: (id: number) => request<CodeSuggestion>(`/suggestions/${id}/reject`, { method: "POST" }),
  sentiment: (documentId: number) =>
    request<CodeSuggestion[]>(`/documents/${documentId}/ai/sentiment`, { method: "POST" }),
  acceptAll: (documentId: number, kind: CodeSuggestion["kind"]) =>
    request<{ accepted: number; references: Reference[] }>(
      `/documents/${documentId}/ai/suggestions/accept-all`,
      { method: "POST", body: json({ kind }) },
    ),
};
