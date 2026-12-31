import { create } from "zustand";
import {
  ApiError,
  api,
  isServerUnavailable,
  type AnalysisJob,
  type Case,
  type CapabilityRecord,
  type DatasetRegistryResponse,
  type DatasetTaskAuditResponse,
  type DocumentedAttribute,
  type Finding,
  type MedicalMeasurement,
  type ModelRegistryRecord,
  type ProvenanceEvent,
  type ReportStatement,
  type SystemHealth,
  type UploadedFile,
  type User,
} from "../services/api";
import { errorMessage } from "../lib/format";
import { retryTransient } from "../lib/jobPolling";

const CASE_KEY = "medtwin.selectedCase";

export function rememberCase(id: number | null) {
  try {
    if (id === null) window.localStorage.removeItem(CASE_KEY);
    else window.localStorage.setItem(CASE_KEY, String(id));
  } catch {
    // Remembering the selection is a convenience only.
  }
}

function recalledCase(): number | null {
  try {
    const value = window.localStorage.getItem(CASE_KEY);
    return value ? Number(value) : null;
  } catch {
    return null;
  }
}

export type CaseEvidence = {
  uploads: UploadedFile[];
  jobs: AnalysisJob[];
  findings: Finding[];
  statements: ReportStatement[];
  measurements: MedicalMeasurement[];
  provenance: ProvenanceEvent[];
  attributes: DocumentedAttribute[];
};

const EMPTY_EVIDENCE: CaseEvidence = { uploads: [], jobs: [], findings: [], statements: [], measurements: [], provenance: [], attributes: [] };

type Notice = { tone: "success" | "error" | "info"; text: string } | null;

/**
 * Why the entry page could not tell whether this browser is already signed in. While set, the entry page checks for
 * an existing session again before making a new profile, so a server outage never splits one person into two.
 */
export type SessionCheck = { unavailable: boolean; message: string } | null;

let bootstrapping: Promise<void> | null = null;

type WorkspaceState = {
  booting: boolean;
  sessionCheck: SessionCheck;
  /** An open-workspace installation: there is no sign-in or sign-out, and every case is shared. */
  openWorkspace: boolean;
  user: User | null;
  cases: Case[];
  caseId: number | null;
  evidence: CaseEvidence;
  evidenceVersion: number;
  loadingEvidence: boolean;
  health: SystemHealth | null;
  models: ModelRegistryRecord[];
  capabilities: CapabilityRecord[];
  datasets: DatasetRegistryResponse | null;
  datasetTaskAudit: DatasetTaskAuditResponse | null;
  loadingDatasetTaskAudit: boolean;
  notice: Notice;
  bootstrap: () => Promise<void>;
  signedIn: (user: User) => Promise<void>;
  logout: () => Promise<void>;
  loadShell: () => Promise<void>;
  selectCase: (id: number | null) => void;
  loadEvidence: () => Promise<void>;
  refreshCases: () => Promise<void>;
  upsertCase: (record: Case) => void;
  setNotice: (notice: Notice) => void;
};

let shellRevision = 0;
let sessionRevision = 0;
let evidenceRevision = 0;
let casesRevision = 0;

const EMPTY_SESSION_CONTEXT = {
  openWorkspace: false,
  cases: [],
  caseId: null,
  evidence: EMPTY_EVIDENCE,
  loadingEvidence: false,
  datasets: null,
  datasetTaskAudit: null,
  loadingDatasetTaskAudit: true,
  models: [],
  capabilities: [],
  health: null,
  notice: null,
};

export const useWorkspace = create<WorkspaceState>((set, get) => ({
  booting: true,
  sessionCheck: null,
  openWorkspace: false,
  user: null,
  cases: [],
  caseId: null,
  evidence: EMPTY_EVIDENCE,
  evidenceVersion: 0,
  loadingEvidence: false,
  health: null,
  models: [],
  capabilities: [],
  datasets: null,
  datasetTaskAudit: null,
  loadingDatasetTaskAudit: true,
  notice: null,

  // A returning browser goes straight to its workspace: the HttpOnly session cookie (or, once, a sign-in key an
  // earlier version stored) identifies it. Nothing is matched by name, age, gender, address or device.
  bootstrap: () => {
    // The first check shows the "Restoring session" screen (booting starts true); a retry from the entry page keeps
    // the page and its typed details in place until the answer arrives.
    const session = sessionRevision;
    bootstrapping ??= (async () => {
      try {
        let restored = await api.restoreSession();
        if (session !== sessionRevision) return;
        restored ??= await api.claimLegacySession();
        if (session !== sessionRevision) return;
        const user = restored?.user ?? null;
        const changedUser = user?.id !== get().user?.id;
        if (changedUser) sessionRevision++;
        set({ ...(changedUser ? EMPTY_SESSION_CONTEXT : {}), user, booting: false, sessionCheck: null, openWorkspace: restored?.open_workspace === true });
        if (restored) await get().loadShell();
      } catch (error) {
        if (session !== sessionRevision) return;
        sessionRevision++;
        set({ ...EMPTY_SESSION_CONTEXT, user: null, booting: false, sessionCheck: { unavailable: isServerUnavailable(error), message: errorMessage(error) } });
      } finally {
        bootstrapping = null;
      }
    })();
    return bootstrapping;
  },

  signedIn: async (user) => {
    sessionRevision++;
    set({ ...EMPTY_SESSION_CONTEXT, user, booting: false, sessionCheck: null });
    await get().loadShell();
  },

  logout: async () => {
    const session = ++sessionRevision;
    const confirmed = await api.logout();
    if (session !== sessionRevision) return;
    sessionRevision++;
    set({
      ...EMPTY_SESSION_CONTEXT, user: null, booting: false,
      sessionCheck: confirmed ? null : {
        unavailable: true,
        message: "Signed out on this screen, but the server could not be reached to end the session. Sign out again once it is back.",
      },
    });
  },

  loadShell: async () => {
    const revision = ++shellRevision;
    const session = sessionRevision;
    const current = () => revision === shellRevision && session === sessionRevision;
    const publish = (data: Partial<WorkspaceState>) => { if (current()) set(data); };
    publish({ loadingDatasetTaskAudit: true });
    try {
      const [cases, health] = await Promise.all([api.getCases(), api.getSystemHealth()]);
      if (!current()) return;
      const remembered = get().caseId ?? recalledCase();
      const caseId = remembered && cases.some((item) => item.id === remembered) ? remembered : cases[0]?.id ?? null;
      // Case access must not wait for optional registries, which can hash large
      // research checkpoints. Publish the authorised case context immediately.
      set({ cases, health, caseId, ...(caseId !== get().caseId ? { evidence: EMPTY_EVIDENCE } : {}) });
      rememberCase(caseId);
      await Promise.all([
        get().loadEvidence(),
        api.getModels().then(result => publish({ models: result.models }), () => publish({ models: [] })),
        api.getCapabilities().then(result => publish({ capabilities: result.capabilities }), () => publish({ capabilities: [] })),
        api.getDatasets().then(datasets => publish({ datasets }), () => publish({ datasets: null })),
        api.getDatasetTaskAudit().then(
          datasetTaskAudit => publish({ datasetTaskAudit, loadingDatasetTaskAudit: false }),
          () => publish({ datasetTaskAudit: null, loadingDatasetTaskAudit: false }),
        ),
      ]);
    } catch (error) {
      if (!current()) return;
      publish({ loadingDatasetTaskAudit: false });
      if (error instanceof ApiError && error.status === 401) void get().logout();
      else set({ notice: { tone: "error", text: errorMessage(error) } });
    }
  },

  selectCase: (id) => {
    set({ caseId: id, evidence: EMPTY_EVIDENCE });
    rememberCase(id);
    void get().loadEvidence();
  },

  loadEvidence: async () => {
    const revision = ++evidenceRevision;
    const session = sessionRevision;
    const caseId = get().caseId;
    const current = () => revision === evidenceRevision && session === sessionRevision && get().caseId === caseId;
    if (caseId === null) {
      set({ evidence: EMPTY_EVIDENCE, evidenceVersion: get().evidenceVersion + 1, loadingEvidence: false });
      return;
    }
    set({ loadingEvidence: true });
    const readCurrent = <T>(load: () => Promise<T>) => retryTransient(async () => {
      if (!current()) throw new Error("The case evidence request is no longer current.");
      return load();
    }, { isTransient: (error) => current() && isServerUnavailable(error) });
    try {
      const [uploads, jobs, findings, statements, measurements, provenance, attributes] = await Promise.all([
        readCurrent(() => api.getCaseUploads(caseId)),
        readCurrent(() => api.getCaseAnalysisJobs(caseId)),
        readCurrent(() => api.getCaseFindings(caseId)),
        readCurrent(() => api.getReportStatements(caseId)),
        readCurrent(() => api.getCaseMeasurements(caseId)),
        readCurrent(() => api.getCaseProvenance(caseId)),
        readCurrent(() => api.getDocumentedAttributes(caseId)),
      ]);
      if (current()) set({ evidence: { uploads, jobs, findings, statements, measurements, provenance, attributes }, evidenceVersion: get().evidenceVersion + 1 });
    } catch (error) {
      if (current()) set({ notice: { tone: "error", text: errorMessage(error) } });
    } finally {
      if (current()) set({ loadingEvidence: false });
    }
  },

  refreshCases: async () => {
    const revision = ++casesRevision;
    const session = sessionRevision;
    const caseId = get().caseId;
    const current = () => revision === casesRevision && session === sessionRevision;
    try {
      const cases = await api.getCases();
      if (!current()) return;
      const detail = caseId ? await api.getCase(caseId) : null;
      if (current()) set({ cases: cases.map((item) => (detail && item.id === detail.id ? detail : item)) });
    } catch (error) {
      if (current()) throw error;
    }
  },

  upsertCase: (record) => {
    casesRevision++;
    const cases = get().cases.some((item) => item.id === record.id) ? get().cases.map((item) => (item.id === record.id ? record : item)) : [record, ...get().cases];
    set({ cases });
  },

  setNotice: (notice) => set({ notice }),
}));

export function useSelectedCase(): Case | null {
  return useWorkspace((state) => state.cases.find((item) => item.id === state.caseId) ?? null);
}
