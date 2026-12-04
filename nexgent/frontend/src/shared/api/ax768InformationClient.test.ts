import { afterEach, describe, expect, it, vi } from "vitest";
import { runCollection, isDeviceLossResult, isNewInstallationResult, isFaultResult, isInstallationResult, isCollectionResult, isInformationResult, isReplacementResult } from "./ax768InformationClient";
const stage = { status: "updated", reason: "확인", rows: [6], changes: ["생년월일: 380215"], verified: true };
function result() { return { workflow_id: "information_update", id: "test", region: "영덕", status: "completed", response: "완료", duration_ms: 12, receipts: { roster: {...stage}, inventory: {...stage}, as_update: {...stage}, member_note: {...stage} } }; }
describe("information workflow evidence", () => {
  it("accepts verified stages and confirmed AS absence", () => {
    const r = result(); expect(isInformationResult(r)).toBe(true);
    r.receipts.as_update = {status:"skipped",reason:"없음",rows:[],changes:[],verified:true};
    expect(isInformationResult(r)).toBe(true);
  });
  it("rejects unverified writes, multiple roster rows and missing predecessors", () => {
    for (const key of ["roster", "inventory", "as_update", "member_note"] as const) {
      const r = result(); r.receipts[key].verified = false; expect(isInformationResult(r)).toBe(false);
    }
    const r = result(); r.receipts.roster.rows = [6,7]; expect(isInformationResult(r)).toBe(false);
    r.receipts.roster.rows = [6]; r.receipts.as_update.status = "unknown"; expect(isInformationResult(r)).toBe(false);
  });
});

it("requires a resolved region for saved rows but allows no-match results", () => {
  expect(isInformationResult({...result(), region:null})).toBe(false);
  const skipped = {status:"skipped",reason:"not run",rows:[],changes:[],verified:false};
  expect(isInformationResult({...result(),status:"blocked",region:null,receipts:{roster:skipped,inventory:skipped,as_update:skipped,member_note:skipped}})).toBe(true);
});

it("requires inventory and master evidence for collection completion", () => {
  const r = { ...result(), workflow_id: "device_collection", receipts: {
    roster: {...stage}, inventory: {...stage}, as_update: {...stage}, member: {...stage},
  }};
  expect(isCollectionResult(r)).toBe(true);
  expect(isInformationResult(r)).toBe(false);
  expect(isCollectionResult({ ...r, receipts: {...r.receipts, member: undefined} })).toBe(false);
  r.receipts.inventory.verified = false;
  expect(isCollectionResult(r)).toBe(false);
});

it("keeps verified collection stages when AS is unavailable", () => {
  const r = { ...result(), workflow_id: "device_collection", status: "blocked", receipts: {
    roster: {...stage}, inventory: {...stage}, member: {...stage},
    as_update: {status: "blocked", reason: "AS 확인 필요", rows: [], changes: [], verified: false},
  }};
  expect(isCollectionResult(r)).toBe(true);
});

it("verifies both replacement inventory rows and the regional roster policy", () => {
  const skipped = {status:"skipped", verified:true, reason:"대상 없음", rows:[], changes:[]};
  const r = { ...result(), workflow_id:"device_replacement", region:"광명", receipts:{
    roster:skipped, inventory:{...stage,rows:[5,9]}, as_update:skipped, member:stage,
  }};
  expect(isReplacementResult(r)).toBe(true);
  expect(isCollectionResult(r)).toBe(false);
  expect(isReplacementResult({...r,region:"영덕"})).toBe(false);
  expect(isReplacementResult({...r,receipts:{...r.receipts,roster:stage}})).toBe(false);
  r.receipts.inventory.rows=[5];
  expect(isReplacementResult(r)).toBe(false);
});

it("shows a confirmed installation only with a regional sheet row", () => {
  const row = {
    status: "found", name: "김하늘", address: "가상로 58", city: "울진", row: 8,
    sheet_alias: null, sheet_title: null, reason: null,
    sheet_url: "https://docs.google.com/spreadsheets/d/fixture/edit#gid=12&range=A8",
  };
  const lookup = { workflow_id: "installation_confirmation", status: "completed", verified: true, response: "일치", roster: row };
  expect(isInstallationResult(lookup)).toBe(true);
  expect(isInstallationResult({ ...lookup, roster: null })).toBe(false);
  expect(isInstallationResult({ ...lookup, roster: { ...row, city: "서울" } })).toBe(false);
  expect(isInstallationResult({ ...lookup, roster: { ...row, sheet_url: "https://example.com/" } })).toBe(false);
  for (const status of ["not_found", "needs_confirmation", "failed", "blocked"]) {
    expect(isInstallationResult({ ...lookup, status, verified: false, roster: null })).toBe(true);
    expect(isInstallationResult({ ...lookup, status, verified: false })).toBe(false);
  }
});

it("requires one verified regional fault row for completion", () => {
  const report = { ...result(), workflow_id: "fault_confirmation", verified: true, receipts: { fault: stage } };
  expect(isFaultResult(report)).toBe(true);
  expect(isFaultResult({...report, verified:false})).toBe(false);
  expect(isFaultResult({...report, region:null})).toBe(false);
  expect(isFaultResult({...report, receipts:{ fault:{...stage,rows:[5,6]} }})).toBe(false);
  expect(isFaultResult({...report, receipts:{ fault:{...stage,verified:false} }})).toBe(false);
  expect(isFaultResult({...report, verified:false, status:"failed", receipts:{fault:{...stage,status:"unknown",verified:false}}})).toBe(true);
});

it("accepts guardian message instructions only for a completed installation", () => {
  const sms = {should_send:true, recipients:["01000002000"], title:"설치 안내", text:"보호자 앱 설치 안내"};
  const r = {...result(), workflow_id:"new_installation", guardian_count:1, verified:true, sms,
    receipts:{roster:stage, inventory:stage, member:stage}};
  expect(isNewInstallationResult(r)).toBe(true);
  expect(isNewInstallationResult({...r,guardian_count:2})).toBe(false);
  expect(isNewInstallationResult({...r,guardian_count:2,sms:{...sms,recipients:["01000002000","01000003000"]}})).toBe(true);
  expect(isNewInstallationResult({...r,sms:{...sms,should_send:false}})).toBe(false);
  expect(isNewInstallationResult({...r,receipts:{...r.receipts,member:undefined}})).toBe(false);
  const failed = {...r, status:"failed", verified:false, receipts:{...r.receipts, member:{...stage,status:"unknown",verified:false}}};
  expect(isNewInstallationResult(failed)).toBe(false);
  expect(isNewInstallationResult({...failed,sms:{should_send:false,recipients:[],title:"",text:""}})).toBe(true);
});

it("requires all three verified device loss records before completion", () => {
  const loss = { ...result(), workflow_id: "device_loss", verified: true,
    receipts: { roster: stage, inventory: stage, member: stage } };
  expect(isDeviceLossResult(loss)).toBe(true);
  expect(isDeviceLossResult({ ...loss, receipts: { ...loss.receipts, as_update: stage } })).toBe(true);
  expect(isDeviceLossResult({ ...loss, verified: false })).toBe(false);
  expect(isDeviceLossResult({ ...loss, receipts: { ...loss.receipts, inventory: { ...stage, rows: [6, 7] } } })).toBe(false);
  const partial = { ...loss, status: "failed", verified: false,
    receipts: { ...loss.receipts, member: { ...stage, status: "unknown", verified: false } } };
  expect(isDeviceLossResult(partial)).toBe(true);
});


afterEach(() => vi.unstubAllGlobals());

it("submits a collection reason in the message without manager or faulty fields", async () => {
  const response = { ...result(), workflow_id: "device_collection", receipts: {
    roster: {...stage}, inventory: {...stage}, as_update: {...stage}, member: {...stage},
  }};
  const fetch = vi.fn().mockResolvedValue(new Response(JSON.stringify(response)));
  vi.stubGlobal("fetch", fetch);
  const message = "기기회수/사망/김천희/경기 광명시 광명로927번길";
  expect(await runCollection(message)).toEqual(response);
  expect(fetch).toHaveBeenCalledTimes(1);
  expect(JSON.parse(fetch.mock.calls[0][1].body)).toEqual({workflow_id: "device_collection", message});
});
