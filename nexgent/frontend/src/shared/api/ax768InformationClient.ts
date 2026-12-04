import { authenticatedFetch } from "./authenticatedFetch";

import { isStage, type WorkflowStage } from "./ax768WorkflowClient";

export type InformationRegion = "울진" | "영덕" | "광명";
export type InformationReceipt = { status: "updated" | "skipped" | "blocked" | "unknown"; reason: string; rows: number[]; changes: string[]; verified: boolean };
export type InformationResult = { workflow_id: "information_update"; id: string; region: InformationRegion | null; status: "completed" | "blocked" | "failed"; response: string; duration_ms: number; receipts: Record<"roster" | "inventory" | "as_update" | "member_note", InformationReceipt> };
export type CollectionResult = Omit<InformationResult, "workflow_id" | "receipts"> & {
  workflow_id: "device_collection";
  receipts: Record<"roster" | "inventory" | "as_update" | "member", InformationReceipt>;
};
export type ReplacementResult = Omit<CollectionResult, "workflow_id"> & { workflow_id: "device_replacement" };
export type DeviceLossResult = Omit<InformationResult, "workflow_id" | "receipts"> & {
  workflow_id: "device_loss";
  verified: boolean;
  receipts: Record<"roster" | "inventory" | "member", InformationReceipt> & { as_update?: InformationReceipt };
};
export function isDeviceLossResult(value: unknown): value is DeviceLossResult {
  if (!validSheetResult(value, "device_loss", ["roster", "inventory", "as_update", "member"]) &&
      !validSheetResult(value, "device_loss", ["roster", "inventory", "member"])) return false;
  const result = value as DeviceLossResult;
  return result.verified === (result.status === "completed");
}
export function runDeviceLoss(message: string, receivedDate: string): Promise<DeviceLossResult> {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(receivedDate)) throw new Error("카톡을 받은 날짜를 입력해 주세요.");
  return runSheetRequest({ workflow_id: "device_loss", message, received_date: receivedDate },
    isDeviceLossResult, "기기분실", "기기분실 처리 결과를 확인하지 못했습니다. 명부·기기 시트·마스터페이지를 확인해 주세요.");
}
export type NewInstallationResult = Omit<InformationResult, "workflow_id" | "receipts"> & {
  workflow_id: "new_installation";
  guardian_count: number;
  verified: boolean;
  sms: { should_send: boolean; recipients: string[]; title: string; text: string };
  receipts: Record<"roster" | "inventory" | "member", InformationReceipt>;
};
export function isNewInstallationResult(value: unknown): value is NewInstallationResult {
  if (!validSheetResult(value, "new_installation", ["roster", "inventory", "member"])) return false;
  const r = value as NewInstallationResult;
  const count = r.guardian_count;
  const sms = r.sms;
  if (![0, 1, 2].includes(count) || (r.region !== null && count === 0) ||
      r.verified !== (r.status === "completed") || !sms || sms.should_send !== r.verified ||
      !Array.isArray(sms.recipients) || typeof sms.title !== "string" || typeof sms.text !== "string") return false;
  if (!sms.should_send) return sms.recipients.length === 0 && sms.title === "" && sms.text === "";
  return count > 0 && sms.recipients.length === count && new Set(sms.recipients).size === count &&
    sms.recipients.every(n => typeof n === "string" && /^01[016789][0-9]{7,8}$/.test(n)) &&
    sms.title.trim().length > 0 && sms.title.length <= 100 && sms.text.trim().length > 0 && sms.text.length <= 3000;
}
export function runNewInstallation(message: string): Promise<NewInstallationResult> {
  return runSheetRequest({workflow_id:"new_installation", message},
    isNewInstallationResult, "가입자신규설치", "신규설치 결과를 확인하지 못했습니다. 명부와 마스터페이지를 확인해 주세요.");
}
export type FaultResult = Omit<InformationResult, "workflow_id" | "receipts"> & {
  workflow_id: "fault_confirmation";
  verified: boolean;
  receipts: { fault: InformationReceipt };
};
export function isFaultResult(value: unknown): value is FaultResult {
  if (!validSheetResult(value, "fault_confirmation", ["fault"])) return false;
  const result = value as FaultResult;
  return result.verified === (result.status === "completed");
}
export function runFaultConfirmation(message: string, manager: string, receivedDate: string): Promise<FaultResult> {
  if (!/^[가-힣]{1,10}$/.test(manager.trim())) throw new Error("카톡을 보낸 현지관리자의 성함을 입력해 주세요.");
  if (!/^\d{4}-\d{2}-\d{2}$/.test(receivedDate)) throw new Error("카톡을 받은 날짜를 입력해 주세요.");
  return runSheetRequest({workflow_id: "fault_confirmation", message, manager: manager.trim(), received_date: receivedDate},
    isFaultResult, "고장확인", "저장 결과를 확인하지 못했습니다. 고장 기기 탭을 확인해 주세요.");
}
const uncertain = "결과를 확인하지 못했습니다. 재실행 전에 명부·AS·마스터페이지를 확인해 주세요.";
export function isInformationResult(value: unknown): value is InformationResult {
  return validSheetResult(value, "information_update", ["roster", "inventory", "as_update", "member_note"]);
}
export function isCollectionResult(value: unknown): value is CollectionResult {
  return validSheetResult(value, "device_collection", ["roster", "inventory", "member", "as_update"]);
}
export function isReplacementResult(value: unknown): value is ReplacementResult {
  return validSheetResult(value, "device_replacement", ["roster", "inventory", "as_update", "member"]);
}
function validSheetResult(value: unknown, workflowId: string, keys: string[]) {
  if (!value || typeof value !== "object") return false;
  const v = value as Omit<InformationResult, "receipts" | "workflow_id"> & { workflow_id: string; receipts: Record<string, InformationReceipt> };
  if (v.workflow_id !== workflowId || typeof v.id !== "string" || (v.region !== null && !["울진", "영덕", "광명"].includes(v.region)) || !["completed", "blocked", "failed"].includes(v.status) || typeof v.response !== "string" || v.response.length > 2000 || !Number.isFinite(v.duration_ms) || v.duration_ms < 0 || !v.receipts) return false;
  if (Object.keys(v.receipts).length !== keys.length) return false;
  for (const key of keys) {
    const r = v.receipts[key];
    if (!r || !["updated", "skipped", "blocked", "unknown"].includes(r.status) || typeof r.reason !== "string" || r.reason.length > 1000 || typeof r.verified !== "boolean" || !Array.isArray(r.rows) || r.rows.length > 100 || !r.rows.every(n => Number.isSafeInteger(n) && n > 0) || new Set(r.rows).size !== r.rows.length || !Array.isArray(r.changes) || r.changes.length > 20 || !r.changes.every(s => typeof s === "string" && s.length <= 600)) return false;
    const replacement = workflowId === "device_replacement";
    const skipAllowed = key === "as_update" || (workflowId === "information_update" && ["roster", "inventory"].includes(key)) || (replacement && key === "roster" && v.region === "광명");
    if (replacement && key === "roster" && v.region === "광명" && ["updated", "unknown"].includes(r.status)) return false;
    if (r.status === "updated" && (!r.verified || !r.rows.length || key !== "as_update" && r.rows.length !== (replacement && key === "inventory" ? 2 : 1) && !(workflowId === "information_update" && key === "inventory" && r.rows.length <= 20))) return false;
    if (["unknown", "blocked"].includes(r.status) && r.verified) return false;
    if (r.status === "skipped" && (r.rows.length || r.changes.length || r.verified && !skipAllowed)) return false;
  }
  if ((v.receipts[keys[0]].verified || v.receipts[keys[0]].status === "unknown") && v.region === null) return false;
  let priorVerified = true;
  for (const key of keys) {
    const r = v.receipts[key];
    if ((r.verified || r.status === "unknown") && !priorVerified) return false;
    priorVerified = priorVerified && r.verified;
  }
  return ((v.status === "completed") === priorVerified) && (!keys.some(k => v.receipts[k].status === "unknown") || v.status === "failed");
}
export async function runInformationUpdate(message: string): Promise<InformationResult> {
  return runSheetRequest({ workflow_id: "information_update", message }, isInformationResult, "정보확인&수정");
}
export async function runCollection(message: string): Promise<CollectionResult> {
  return runSheetRequest({ workflow_id: "device_collection", message }, isCollectionResult, "기기회수");
}
export async function runReplacement(message: string, manager: string): Promise<ReplacementResult> {
  if (!/^[가-힣]{1,10}$/.test(manager.trim())) throw new Error("카톡을 보낸 현지관리자의 성함을 입력해 주세요.");
  return runSheetRequest({ workflow_id: "device_replacement", message, manager: manager.trim() }, isReplacementResult, "기기교체");
}
export interface InstallationResult {
  workflow_id: "installation_confirmation";
  status: "completed" | "not_found" | "needs_confirmation" | "blocked" | "failed";
  response: string;
  verified: boolean;
  roster: WorkflowStage | null;
}
export function isInstallationResult(value: unknown): value is InstallationResult {
  if (!value || typeof value !== "object") return false;
  const v = value as InstallationResult;
  if (v.workflow_id !== "installation_confirmation" || typeof v.response !== "string" || !v.response.trim() ||
      !["completed", "not_found", "needs_confirmation", "blocked", "failed"].includes(v.status) ||
      v.verified !== (v.status === "completed")) return false;
  if (!v.verified) return v.roster === null;
  return isStage(v.roster) && v.roster.status === "found" && !!v.roster.address &&
    ["울진", "영덕", "광명"].includes(v.roster.city ?? "");
}
export function runInstallationConfirmation(message: string): Promise<InstallationResult> {
  return runSheetRequest({ workflow_id: "installation_confirmation", message },
    isInstallationResult, "설치확인", "가입자 명부 조회 결과를 확인하지 못했습니다.");
}
async function runSheetRequest<T>(request: { workflow_id: string; message: string; manager?: string; received_date?: string }, validate: (v: unknown) => v is T, label: string, errorMessage = uncertain): Promise<T> {
  if (!request.message.trim() || request.message.length > 8000) throw new Error("한 가입자의 요청을 8,000자 이내로 입력해 주세요.");
  const restart = label === "정보확인&수정" ? "정보확인&수정을 활성화하려면 Agent Server를 재시작해 주세요." : `${label} 활성화를 위해 Agent Server를 재시작해 주세요.`;
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 555_000);
  try {
    const response = await authenticatedFetch("/api/ax768/runs", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(request), signal: controller.signal });
    if ([401, 403].includes(response.status)) throw new Error("관리자 권한이 필요합니다.");
    if (response.status === 409) throw new Error(restart);
    if (!response.ok) throw new Error(errorMessage);
    const value: unknown = await response.json();
    if (!validate(value)) throw new Error(errorMessage);
    return value;
  } catch (error) {
    if (error instanceof Error && ["관리자 권한이 필요합니다.", restart].includes(error.message)) throw error;
    throw new Error(errorMessage);
  } finally { clearTimeout(timer); }
}
