export const ACTIVE_AX768_WORKFLOW = "device_adjustment_power" as const;
export const AX768_WORKFLOWS = [
  { id: ACTIVE_AX768_WORKFLOW, name: "기기위치조정/전원연결", available: true },
  { id: "information_update", name: "정보확인&수정", available: true },
  { id: "device_collection", name: "기기회수", available: true },
  { id: "device_replacement", name: "기기교체", available: true },
  { id: "fault_confirmation", name: "고장확인", available: true },
  { id: "installation_confirmation", name: "설치확인", available: true },
  { id: "device_loss", name: "기기분실", available: true },
  { id: "new_installation", name: "가입자신규설치", available: true }
] as const;
export type Ax768WorkflowId = typeof AX768_WORKFLOWS[number]["id"];
