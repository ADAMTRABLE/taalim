import { api, messageFrom } from "./api";

function save(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url; a.download = filename; a.rel = "noopener";
  document.body.appendChild(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 10_000);
}

/** Fetches the family's own PDF with their session and saves it. Throws a sentence a parent can read. */
export async function downloadReceipt(pupilId: string, paymentId: string, receiptNumber: string) {
  const { data, error } = await api.GET("/api/v1/parent/children/{pupil_id}/receipts/{payment_id}/pdf/", {
    params: { path: { pupil_id: pupilId, payment_id: paymentId } }, parseAs: "blob",
  });
  if (error || !data) throw new Error(messageFrom(error, "The receipt could not be downloaded. Please try again."));
  save(data as unknown as Blob, `receipt-${receiptNumber}.pdf`);
}

export async function downloadReportCard(pupilId: string, termId: string, filename: string) {
  const { data, error } = await api.GET("/api/v1/parent/children/{pupil_id}/report-cards/{term_id}/pdf/", {
    params: { path: { pupil_id: pupilId, term_id: termId } }, parseAs: "blob",
  });
  if (error || !data) throw new Error(messageFrom(error, "The report card could not be downloaded. Please try again."));
  save(data as unknown as Blob, filename);
}

export async function downloadStatement(pupilId: string, childName: string) {
  const { data, error } = await api.GET("/api/v1/parent/children/{pupil_id}/statement/pdf/", { params: { path: { pupil_id: pupilId } }, parseAs: "blob" });
  if (error || !data) throw new Error(messageFrom(error, "The statement could not be downloaded. Please try again."));
  save(data as unknown as Blob, `fee-statement-${childName.replace(/\s+/g, "-").toLowerCase()}.pdf`);
}
