"use client";

import { useState } from "react";
import { FileText, Phone, ShieldAlert, UserCheck } from "lucide-react";
import {
  Badge,
  Button,
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/primitives";
import { adminApi, type AuthHeadersConfig, type CallItem, type EnquiryItem } from "@/lib/api";

export function CallsEnquiriesTab({
  auth,
  calls,
  enquiries,
  onRefresh,
}: {
  auth: AuthHeadersConfig;
  calls: CallItem[];
  enquiries: EnquiryItem[];
  onRefresh: () => void;
}) {
  const [selectedCall, setSelectedCall] = useState<string | null>(null);
  const [transcriptState, setTranscriptState] = useState<{
    retention_enabled: boolean;
    notice?: string;
    transcripts: Array<{ speaker: string; content: string; language: string; latency_ms?: number }>;
  } | null>(null);
  const [loadingTranscript, setLoadingTranscript] = useState(false);

  async function viewTranscript(callUuid: string) {
    setSelectedCall(callUuid);
    setLoadingTranscript(true);
    try {
      const res = await adminApi.transcripts(auth, callUuid);
      setTranscriptState(res);
    } catch (e) {
      setTranscriptState({
        retention_enabled: false,
        notice: e instanceof Error ? e.message : "Failed to load transcript",
        transcripts: [],
      });
    } finally {
      setLoadingTranscript(false);
    }
  }

  async function changeEnquiryStatus(id: string, status: string) {
    await adminApi.updateEnquiryStatus(auth, id, status);
    onRefresh();
  }

  return (
    <div className="space-y-6">
      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2">
            <Phone className="h-4 w-4 text-primary" /> Call History & Transcripts
          </CardTitle>
          <CardDescription>
            Caller numbers are masked. Transcripts are only accessible when retention is enabled and caller consent is granted.
          </CardDescription>
        </CardHeader>
        <CardContent className="overflow-x-auto">
          {calls.length === 0 ? (
            <p className="text-sm text-muted-foreground">No calls recorded yet.</p>
          ) : (
            <table className="w-full text-left text-sm">
              <thead>
                <tr className="border-b border-border text-xs text-muted-foreground">
                  <th className="py-2 pr-3">Call ID</th>
                  <th className="py-2 pr-3">Type</th>
                  <th className="py-2 pr-3">Date & Time</th>
                  <th className="py-2 pr-3">Caller</th>
                  <th className="py-2 pr-3">Duration</th>
                  <th className="py-2 pr-3">Language</th>
                  <th className="py-2 pr-3">Status</th>
                  <th className="py-2 pr-3">Summary</th>
                  <th className="py-2">Transcript</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {calls.map((c) => (
                  <tr key={c.call_uuid} className="hover:bg-muted/40">
                    <td className="py-2.5 pr-3 font-mono text-xs">{c.call_uuid.slice(0, 14)}</td>
                    <td className="py-2.5 pr-3">
                      <Badge variant={c.is_simulated ? "warning" : "success"}>
                        {c.is_simulated ? "Simulated" : "Plivo Live"}
                      </Badge>
                    </td>
                    <td className="py-2.5 pr-3 text-xs text-muted-foreground">
                      {c.started_at ? new Date(c.started_at).toLocaleString() : "-"}
                    </td>
                    <td className="py-2.5 pr-3 font-mono text-xs">{c.caller_masked}</td>
                    <td className="py-2.5 pr-3 text-xs">{c.duration_seconds}s</td>
                    <td className="py-2.5 pr-3">
                      <Badge variant="outline">{c.detected_language}</Badge>
                    </td>
                    <td className="py-2.5 pr-3">
                      <Badge
                        variant={
                          c.status === "completed" || c.status === "transferred"
                            ? "success"
                            : c.status === "failed" || c.status === "missed"
                            ? "destructive"
                            : "default"
                        }
                      >
                        {c.status}
                      </Badge>
                    </td>
                    <td className="max-w-[220px] truncate py-2.5 pr-3 text-xs text-muted-foreground">
                      {c.call_summary || "-"}
                    </td>
                    <td className="py-2.5">
                      <Button size="sm" variant="outline" onClick={() => viewTranscript(c.call_uuid)}>
                        <FileText className="h-3.5 w-3.5" /> View
                      </Button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}

          {selectedCall && (
            <div className="mt-4 rounded-lg border border-border bg-muted/30 p-4">
              <div className="mb-2 flex items-center justify-between">
                <h4 className="text-sm font-semibold">Transcript for {selectedCall}</h4>
                <Button size="sm" variant="ghost" onClick={() => setSelectedCall(null)}>
                  Close
                </Button>
              </div>
              {loadingTranscript ? (
                <p className="text-xs text-muted-foreground">Loading transcript...</p>
              ) : transcriptState && !transcriptState.retention_enabled ? (
                <div className="flex items-center gap-2 text-xs text-amber-800">
                  <ShieldAlert className="h-4 w-4" />
                  <span>{transcriptState.notice || "Transcript storage is disabled."}</span>
                </div>
              ) : transcriptState?.transcripts.length ? (
                <div className="space-y-2">
                  {transcriptState.transcripts.map((t, i) => (
                    <div key={i} className="rounded bg-card p-2 text-xs shadow-sm">
                      <span className="font-semibold uppercase text-primary">{t.speaker}</span>{" "}
                      <span className="text-muted-foreground">({t.language})</span>: {t.content}
                    </div>
                  ))}
                </div>
              ) : (
                <p className="text-xs text-muted-foreground">No turns stored for this call.</p>
              )}
            </div>
          )}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2">
            <UserCheck className="h-4 w-4 text-primary" /> Admission Callback Enquiries
          </CardTitle>
          <CardDescription>
            Student and parent enquiries captured only with explicit caller consent
          </CardDescription>
        </CardHeader>
        <CardContent className="overflow-x-auto">
          {enquiries.length === 0 ? (
            <p className="text-sm text-muted-foreground">No enquiries submitted yet.</p>
          ) : (
            <table className="w-full text-left text-sm">
              <thead>
                <tr className="border-b border-border text-xs text-muted-foreground">
                  <th className="py-2 pr-3">Name</th>
                  <th className="py-2 pr-3">Contact</th>
                  <th className="py-2 pr-3">Service</th>
                  <th className="py-2 pr-3">Preferred Time</th>
                  <th className="py-2 pr-3">Language</th>
                  <th className="py-2 pr-3">Consent</th>
                  <th className="py-2 pr-3">Status</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {enquiries.map((e) => (
                  <tr key={e.id}>
                    <td className="py-2.5 pr-3 font-medium">{e.caller_name}</td>
                    <td className="py-2.5 pr-3 font-mono text-xs">{e.contact_number_masked}</td>
                    <td className="py-2.5 pr-3 text-xs">{e.interested_course || "-"}</td>
                    <td className="py-2.5 pr-3 text-xs">{e.preferred_callback_time || "-"}</td>
                    <td className="py-2.5 pr-3">
                      <Badge variant="outline">{e.preferred_language}</Badge>
                    </td>
                    <td className="py-2.5 pr-3">
                      <Badge variant={e.consent_given ? "success" : "destructive"}>
                        {e.consent_given ? "Yes" : "No"}
                      </Badge>
                    </td>
                    <td className="py-2.5 pr-3">
                      <select
                        value={e.status}
                        onChange={(ev) => changeEnquiryStatus(e.id, ev.target.value)}
                        className="rounded border border-input bg-background px-2 py-1 text-xs"
                      >
                        <option value="new">new</option>
                        <option value="contacted">contacted</option>
                        <option value="scheduled">scheduled</option>
                        <option value="closed">closed</option>
                      </select>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
