import { extractInformation } from "../../shared/api/ax768ExtractionClient";
import { ACTIVE_AX768_WORKFLOW, type Ax768WorkflowId } from "../../shared/api/ax768Workflows";
import { makeImageDraft, type ImageDraft, type OcrPage } from "./ax768ImageInput";

export function rawImageDraft(pages: OcrPage[], original: string): ImageDraft {
  return { original, pages, message: [original, ...pages.map(page => page.text)].filter(Boolean).join("\n\n"), needsReview: true, conflicts: false };
}

// Consent images can wrap a field below its label. Keep ambiguous OCR editable.
function consentDraft(pages: OcrPage[], original: string): ImageDraft {
  const raw = rawImageDraft(pages, original);
  const labels = /^(관리자|S\s*\/?\s*N|가입자(?:\s*(?:번호|성명|명|연락처|생년월일))?|성별|생년월일|주민등록번호|(?:상세\s*|도로명\s*)?주소|보호자\s*[12]?\s*(?:성명|이름|번호|연락처|관계)|대상자와의\s*관계|관계)(?:\s*:\s*|\s+|$)(.*)$/i;
  const lines = raw.message.normalize("NFKC").split(/\r?\n/).map(s => s.trim()).filter(Boolean);
  const fields: string[] = [];
  let unrecognized = false;
  for (let i = 0; i < lines.length; i++) {
    const match = lines[i].match(labels);
    if (!match) {
      if (!/^(?:가입자\s*)?신규\s*설치$|동의서$/.test(lines[i])) unrecognized = true;
      continue;
    }
    const label = match[1].replace(/\s+/g, "").replace("주민등록번호", "생년월일");
    let value = match[2].trim();
    if (!value && lines[i+1] && !labels.test(lines[i+1])) value = lines[++i];
    if (label.endsWith("생년월일")) value = value.replace(/^(\d{6})\s*-?\s*([1-4])\d{6}$/, "$1-$2");
    fields.push(`${label}: ${value}`);
  }
  if (!fields.length || unrecognized) return raw;
  return {...raw, structured: true, message: fields.join("\n")};
}

export async function extractWorkflowDraft(workflow: Ax768WorkflowId | "", pages: OcrPage[], original: string, signal: AbortSignal): Promise<ImageDraft> {
  if (workflow === "new_installation") return pages.length ? consentDraft(pages, original) : rawImageDraft(pages, original);
  if (workflow === ACTIVE_AX768_WORKFLOW) return makeImageDraft(pages, original);
  if (workflow !== "information_update") return rawImageDraft(pages, original);
  const sources = [
    ...(original.trim() ? [{ text: original }] : []),
    ...pages.map(page => ({ text: page.text }))
  ];
  const fields = await extractInformation(sources.map(({ text }) => ({ text })), signal);
  const message = sources.map((_, index) => {
    const values = fields.filter(field => field.source_index === index);
    // A successful empty result may be chat chrome/noise; do not reinsert it.
    return values.length ? values.map(field => `${field.label}${field.uncertain ? " (확인 필요)" : ""}: ${field.value}`).join("\n") : "";
  }).filter(Boolean).join("\n\n");
  return { original, pages, message, structured: true, noInformation: fields.length === 0, conflicts: fields.some(field => field.uncertain),
    needsReview: fields.length > 0 && (fields.some(field => field.uncertain) || pages.some(page => page.confidence < 65)) };
}
