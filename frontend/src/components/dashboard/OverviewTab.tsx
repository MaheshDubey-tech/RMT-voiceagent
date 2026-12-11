"use client";

import { Activity, BellRing, CalendarCheck, Clock, Globe2, HelpCircle, PhoneCall, Stethoscope, Users } from "lucide-react";
import { Badge, Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/primitives";
import type { HealthResponse, OverviewMetrics } from "@/lib/api";

const LANG_LABELS: Record<string, string> = {
  "en-IN": "English (India)",
  "hi-IN": "Hindi",
  "mr-IN": "Marathi",
};

export function OverviewTab({
  overview,
  health,
}: {
  overview: OverviewMetrics | null;
  health: HealthResponse | null;
}) {
  if (!overview) {
    return <p className="text-sm text-muted-foreground">Loading company call and enquiry data...</p>;
  }

  const statCards = [
    { label: "Total Calls Handled", value: overview.total_calls, icon: PhoneCall, tone: "text-slate-700" },
    { label: "Qualified Enquiries", value: overview.enquiries_count ?? 0, icon: Users, tone: "text-indigo-600" },
    { label: "Avg Call Duration", value: `${overview.avg_call_duration_seconds}s`, icon: Clock, tone: "text-slate-700" },
    { label: "Avg Response Latency", value: `${overview.avg_response_latency_ms} ms`, icon: Activity, tone: "text-teal-600" },
  ];

  const totalLangCalls = Object.values(overview.language_distribution).reduce((acc, v) => acc + v, 0) || 1;

  return (
    <div className="space-y-6">
      {health && (
        <Card className="border-blue-100 bg-blue-50/40">
          <CardContent className="flex flex-wrap items-center justify-between gap-3 py-3 pt-3">
            <div className="text-xs text-slate-700">
              <span className="font-semibold">AI Reception Status:</span> {health.status.toUpperCase()} ({health.environment})
            </div>
            <div className="flex flex-wrap gap-2">
              {Object.entries(health.providers).map(([k, v]) => (
                <Badge key={k} variant={v === "live" || v === "supabase_pgvector" ? "success" : "warning"}>
                  {k}: {v}
                </Badge>
              ))}
            </div>
          </CardContent>
        </Card>
      )}

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {statCards.map((item) => {
          const Icon = item.icon;
          return (
            <Card key={item.label}>
              <CardHeader className="flex flex-row items-center justify-between pb-2">
                <CardDescription className="text-xs font-medium">{item.label}</CardDescription>
                <Icon className={`h-4 w-4 ${item.tone}`} />
              </CardHeader>
              <CardContent>
                <div className="text-2xl font-bold">{item.value}</div>
              </CardContent>
            </Card>
          );
        })}
      </div>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2">
              <Globe2 className="h-4 w-4 text-primary" /> Caller Language Distribution
            </CardTitle>
            <CardDescription>Detected languages across inbound and simulated reception calls</CardDescription>
          </CardHeader>
          <CardContent className="space-y-3">
            {Object.keys(overview.language_distribution).length === 0 ? (
              <p className="text-sm text-muted-foreground">No call language records yet.</p>
            ) : (
              Object.entries(overview.language_distribution).map(([lang, count]) => {
                const pct = Math.round((count / totalLangCalls) * 100);
                return (
                  <div key={lang} className="space-y-1">
                    <div className="flex justify-between text-xs font-medium">
                      <span>{LANG_LABELS[lang] || lang}</span>
                      <span>
                        {count} ({pct}%)
                      </span>
                    </div>
                    <div className="h-2 w-full overflow-hidden rounded-full bg-secondary">
                      <div className="h-full bg-primary transition-all" style={{ width: `${pct}%` }} />
                    </div>
                  </div>
                );
              })
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2">
              <HelpCircle className="h-4 w-4 text-primary" /> Top Caller Questions
            </CardTitle>
            <CardDescription>Most frequently matched company answers</CardDescription>
          </CardHeader>
          <CardContent>
            {overview.top_faqs.length === 0 ? (
              <p className="text-sm text-muted-foreground">No FAQ hits recorded yet.</p>
            ) : (
              <ul className="space-y-2.5">
                {overview.top_faqs.map((faq, idx) => (
                  <li
                    key={idx}
                    className="flex items-center justify-between gap-4 rounded-lg border border-border px-3 py-2 text-sm"
                  >
                    <span className="line-clamp-1">{faq.question}</span>
                    <Badge variant="secondary">{faq.ask_count} asks</Badge>
                  </li>
                ))}
              </ul>
            )}
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
