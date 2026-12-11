"use client";

import { useState } from "react";
import { Save, Shield, Trash2 } from "lucide-react";
import {
  Button,
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
  Input,
  Label,
  Switch,
  Textarea,
} from "@/components/ui/primitives";
import { adminApi, type AgentSettings, type AuthHeadersConfig } from "@/lib/api";

export function SettingsTab({
  auth,
  settings,
  onRefresh,
}: {
  auth: AuthHeadersConfig;
  settings: AgentSettings | null;
  onRefresh: () => void;
}) {
  const [form, setForm] = useState<Partial<AgentSettings>>({});
  const [statusMsg, setStatusMsg] = useState("");

  if (!settings) {
    return <p className="text-sm text-muted-foreground">Loading voice agent settings...</p>;
  }

  const current: AgentSettings = { ...settings, ...form };

  async function handleSave(e: React.FormEvent) {
    e.preventDefault();
    setStatusMsg("");
    try {
      await adminApi.updateSettings(auth, current);
      setStatusMsg("Voice agent settings saved.");
      onRefresh();
    } catch (err) {
      setStatusMsg(err instanceof Error ? err.message : "Failed to update settings");
    }
  }

  async function handlePurge() {
    const res = await adminApi.purgeExpired(auth);
    setStatusMsg(`Purged ${res.deleted_count} expired transcript rows.`);
  }

  return (
    <form onSubmit={handleSave} className="space-y-6">
      {statusMsg && (
        <div className="rounded-lg border border-emerald-200 bg-emerald-50 px-4 py-2 text-xs text-emerald-900">
          {statusMsg}
        </div>
      )}

      <Card>
        <CardHeader>
          <CardTitle>Voice Agent Identity & Models</CardTitle>
          <CardDescription>Configure greeting, language, Sarvam Bulbul voice, and hosted Gemini model</CardDescription>
        </CardHeader>
        <CardContent className="grid grid-cols-1 gap-4 md:grid-cols-2">
          <div>
            <Label>Agent Name</Label>
            <Input
              value={current.agent_name}
              onChange={(e) => setForm({ ...form, agent_name: e.target.value })}
            />
          </div>
          <div>
            <Label>Default Language</Label>
            <select
              value={current.default_language}
              onChange={(e) => setForm({ ...form, default_language: e.target.value })}
              className="flex h-9 w-full rounded-lg border border-input bg-background px-3 text-sm"
            >
              <option value="en-IN">English (en-IN)</option>
              <option value="hi-IN">Hindi (hi-IN)</option>
              <option value="mr-IN">Marathi (mr-IN)</option>
            </select>
          </div>
          <div className="md:col-span-2">
            <Label>Welcome Message</Label>
            <Textarea
              value={current.welcome_message}
              onChange={(e) => setForm({ ...form, welcome_message: e.target.value })}
            />
          </div>
          <div>
            <Label>Sarvam Bulbul Voice</Label>
            <select
              value={current.tts_voice}
              onChange={(e) => setForm({ ...form, tts_voice: e.target.value })}
              className="flex h-9 w-full rounded-lg border border-input bg-background px-3 text-sm"
            >
              <option value="simran_en_customer">simran_en_customer (Bulbul v4 Flash)</option>
              <option value="ritu">ritu (Bulbul v3 Female)</option>
              <option value="priya">priya (Bulbul v3 Female)</option>
              <option value="ishita">ishita (Bulbul v3 Female)</option>
              <option value="shubh">shubh (Bulbul v3 Male)</option>
              <option value="aditya">aditya (Bulbul v3 Male)</option>
            </select>
          </div>
          <div>
            <Label>Gemini Model</Label>
            <Input
              value={current.llm_model}
              onChange={(e) => setForm({ ...form, llm_model: e.target.value })}
            />
          </div>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Call Routing, Limits & Availability</CardTitle>
        </CardHeader>
        <CardContent className="grid grid-cols-1 gap-4 md:grid-cols-2">
          <div>
            <Label>Human Transfer Number (E.164)</Label>
            <Input
              placeholder="+919822000111"
              value={current.human_transfer_number || ""}
              onChange={(e) => setForm({ ...form, human_transfer_number: e.target.value })}
            />
          </div>
          <div>
            <Label>Office Hours</Label>
            <Input
              value={current.office_hours}
              onChange={(e) => setForm({ ...form, office_hours: e.target.value })}
            />
          </div>
          <div>
            <Label>Max Call Duration (seconds)</Label>
            <Input
              type="number"
              min={60}
              max={3600}
              value={current.max_call_duration_seconds}
              onChange={(e) => setForm({ ...form, max_call_duration_seconds: Number(e.target.value) })}
            />
          </div>
          <div>
            <Label>Silence Timeout (seconds)</Label>
            <Input
              type="number"
              min={5}
              max={60}
              value={current.silence_timeout_seconds}
              onChange={(e) => setForm({ ...form, silence_timeout_seconds: Number(e.target.value) })}
            />
          </div>
          <div className="flex items-center justify-between rounded-lg border border-border p-3 md:col-span-2">
            <div>
              <div className="text-sm font-medium">Agent Availability</div>
              <div className="text-xs text-muted-foreground">
                When disabled, incoming Plivo calls hear office hours and politely hang up.
              </div>
            </div>
            <Switch
              checked={current.is_agent_available}
              onCheckedChange={(v) => setForm({ ...form, is_agent_available: v })}
            />
          </div>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2">
            <Shield className="h-4 w-4 text-primary" /> Privacy & Data Retention
          </CardTitle>
          <CardDescription>
            Call recording and transcript storage are OFF by default. Enabling them triggers disclosure in the call greeting.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="flex items-center justify-between rounded-lg border border-border p-3">
            <div>
              <div className="text-sm font-medium">Enable Transcript Storage (Consent Required)</div>
              <div className="text-xs text-muted-foreground">Store caller-agent turns with automatic PII masking</div>
            </div>
            <Switch
              checked={current.enable_transcript_storage}
              onCheckedChange={(v) => setForm({ ...form, enable_transcript_storage: v })}
            />
          </div>
          <div className="flex items-center justify-between rounded-lg border border-border p-3">
            <div>
              <div className="text-sm font-medium">Enable Call Recording</div>
              <div className="text-xs text-muted-foreground">Disabled by default for caller privacy</div>
            </div>
            <Switch
              checked={current.enable_call_recording}
              onCheckedChange={(v) => setForm({ ...form, enable_call_recording: v })}
            />
          </div>
          <div className="flex flex-wrap items-end justify-between gap-3">
            <div className="w-48">
              <Label>Retention Period (Days)</Label>
              <Input
                type="number"
                min={1}
                max={365}
                value={current.transcript_retention_days}
                onChange={(e) => setForm({ ...form, transcript_retention_days: Number(e.target.value) })}
              />
            </div>
            <Button type="button" variant="outline" size="sm" onClick={handlePurge}>
              <Trash2 className="h-3.5 w-3.5" /> Purge Expired Transcripts Now
            </Button>
          </div>
        </CardContent>
      </Card>

      <Button type="submit">
        <Save className="h-4 w-4" /> Save Settings
      </Button>
    </form>
  );
}
