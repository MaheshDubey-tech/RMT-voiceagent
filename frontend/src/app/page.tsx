"use client";

import { useCallback, useEffect, useState } from "react";
import {
  BookOpen,
  LayoutDashboard,
  LogOut,
  MessageSquareText,
  PhoneCall,
  RefreshCw,
  Settings,
  ShieldCheck,
} from "lucide-react";
import { CallsEnquiriesTab } from "@/components/dashboard/CallsEnquiriesTab";
import { KnowledgeBaseTab } from "@/components/dashboard/KnowledgeBaseTab";
import { OverviewTab } from "@/components/dashboard/OverviewTab";
import { PlaygroundTab } from "@/components/dashboard/PlaygroundTab";
import { SettingsTab } from "@/components/dashboard/SettingsTab";
import {
  Badge,
  Button,
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
  Input,
  Label,
} from "@/components/ui/primitives";
import {
  adminApi,
  type AgentSettings,
  type AuthHeadersConfig,
  type CallItem,
  type CollegeProfile,
  type EnquiryItem,
  type FAQItem,
  type HealthResponse,
  type KnowledgeDoc,
  type OverviewMetrics,
} from "@/lib/api";
import { getSupabaseClient } from "@/lib/supabase";

type TabId = "overview" | "calls" | "knowledge" | "settings" | "playground";

export default function AdminDashboardPage() {
  const [auth, setAuth] = useState<AuthHeadersConfig | null>(null);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [secretInput, setSecretInput] = useState("");
  const [authError, setAuthError] = useState("");

  const [tab, setTab] = useState<TabId>("overview");
  const [loading, setLoading] = useState(false);
  const [errorMsg, setErrorMsg] = useState("");

  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [overview, setOverview] = useState<OverviewMetrics | null>(null);
  const [calls, setCalls] = useState<CallItem[]>([]);
  const [enquiries, setEnquiries] = useState<EnquiryItem[]>([]);
  const [documents, setDocuments] = useState<KnowledgeDoc[]>([]);
  const [faqs, setFaqs] = useState<FAQItem[]>([]);
  const [settings, setSettings] = useState<AgentSettings | null>(null);
  const [college, setCollege] = useState<CollegeProfile | null>(null);

  const supabase = getSupabaseClient();

  useEffect(() => {
    const savedSecret = sessionStorage.getItem("cva_admin_secret");
    if (savedSecret) {
      setAuth({ adminSecret: savedSecret });
      return;
    }
    if (supabase) {
      supabase.auth.getSession().then(({ data }) => {
        if (data.session?.access_token) {
          setAuth({ bearerToken: data.session.access_token });
        }
      });
    }
  }, [supabase]);

  const loadDashboard = useCallback(async () => {
    if (!auth) return;
    setLoading(true);
    setErrorMsg("");
    try {
      const [h, ov, cl, enq, docs, fq, st, col] = await Promise.all([
        adminApi.health(),
        adminApi.overview(auth),
        adminApi.calls(auth),
        adminApi.enquiries(auth),
        adminApi.documents(auth),
        adminApi.faqs(auth),
        adminApi.settings(auth),
        adminApi.college(auth),
      ]);
      setHealth(h);
      setOverview(ov);
      setCalls(cl.calls);
      setEnquiries(enq.enquiries);
      setDocuments(docs.documents);
      setFaqs(fq.faqs);
      setSettings(st);
      setCollege(col);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to load company reception data");
    } finally {
      setLoading(false);
    }
  }, [auth]);

  useEffect(() => {
    loadDashboard();
  }, [loadDashboard]);

  async function handleSupabaseLogin(e: React.FormEvent) {
    e.preventDefault();
    if (!supabase) return;
    setAuthError("");
    const { data, error } = await supabase.auth.signInWithPassword({ email, password });
    if (error || !data.session?.access_token) {
      setAuthError(error?.message || "Sign-in failed");
      return;
    }
    setAuth({ bearerToken: data.session.access_token });
  }

  function handleSecretLogin(e: React.FormEvent) {
    e.preventDefault();
    if (!secretInput.trim()) return;
    sessionStorage.setItem("cva_admin_secret", secretInput.trim());
    setAuth({ adminSecret: secretInput.trim() });
  }

  async function handleLogout() {
    sessionStorage.removeItem("cva_admin_secret");
    if (supabase) await supabase.auth.signOut();
    setAuth(null);
  }

  if (!auth) {
    return (
      <main className="flex min-h-screen items-center justify-center p-6">
        <Card className="w-full max-w-md">
          <CardHeader>
            <CardTitle className="flex items-center gap-2 text-xl">
              <ShieldCheck className="h-5 w-5 text-primary" /> RMT Voice Agent Console
            </CardTitle>
            <CardDescription>
              Sign in with Supabase Admin Auth or enter your backend Admin API Secret.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-6">
            {authError && (
              <div className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-800">
                {authError}
              </div>
            )}

            {supabase && (
              <form onSubmit={handleSupabaseLogin} className="space-y-3 border-b border-border pb-5">
                <div>
                  <Label>Admin Email</Label>
                  <Input type="email" value={email} onChange={(e) => setEmail(e.target.value)} required />
                </div>
                <div>
                  <Label>Password</Label>
                  <Input
                    type="password"
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    required
                  />
                </div>
                <Button type="submit" className="w-full">
                  Sign in with Supabase
                </Button>
              </form>
            )}

            <form onSubmit={handleSecretLogin} className="space-y-3">
              <div>
                <Label>Admin API Secret (Local / Service Auth)</Label>
                <Input
                  type="password"
                  placeholder="Enter ADMIN_API_SECRET from backend .env"
                  value={secretInput}
                  onChange={(e) => setSecretInput(e.target.value)}
                  required
                />
              </div>
              <Button type="submit" variant="secondary" className="w-full">
                Connect with Admin Secret
              </Button>
            </form>
          </CardContent>
        </Card>
      </main>
    );
  }

  const navItems: Array<{ id: TabId; label: string; icon: typeof LayoutDashboard }> = [
    { id: "overview", label: "Overview", icon: LayoutDashboard },
    { id: "calls", label: "Calls & Transcripts", icon: PhoneCall },
    { id: "knowledge", label: "Company Knowledge", icon: BookOpen },
    { id: "settings", label: "Agent Settings", icon: Settings },
    { id: "playground", label: "Test Playground", icon: MessageSquareText },
  ];

  return (
    <div className="min-h-screen bg-background">
      <header className="sticky top-0 z-20 border-b border-border bg-card/90 backdrop-blur">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-3 px-4 py-3 sm:px-6">
          <div className="flex items-center gap-3">
            <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-primary text-primary-foreground">
              <PhoneCall className="h-5 w-5" />
            </div>
            <div>
              <h1 className="text-base font-bold leading-tight">
                {college?.name || "Rainbow Media Tech Voice Agent"}
              </h1>
              <p className="text-xs text-muted-foreground">
                Plivo Voice • Sarvam AI STT/TTS • Gemini Flash-Lite • Supabase pgvector
              </p>
            </div>
          </div>

          <div className="flex items-center gap-2">
            <Badge variant={settings?.is_agent_available ? "success" : "warning"}>
              {settings?.is_agent_available ? "Agent Online" : "Agent Offline"}
            </Badge>
            <Button size="sm" variant="outline" onClick={loadDashboard} disabled={loading}>
              <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} /> Refresh
            </Button>
            <Button size="sm" variant="ghost" onClick={handleLogout}>
              <LogOut className="h-3.5 w-3.5" /> Sign out
            </Button>
          </div>
        </div>

        <div className="mx-auto flex max-w-7xl gap-1 overflow-x-auto px-4 pb-2 sm:px-6">
          {navItems.map((item) => {
            const Icon = item.icon;
            const active = tab === item.id;
            return (
              <button
                key={item.id}
                onClick={() => setTab(item.id)}
                className={`inline-flex items-center gap-2 whitespace-nowrap rounded-lg px-3.5 py-2 text-xs font-medium transition-colors ${
                  active
                    ? "bg-primary text-primary-foreground shadow-sm"
                    : "text-muted-foreground hover:bg-muted hover:text-foreground"
                }`}
              >
                <Icon className="h-3.5 w-3.5" />
                {item.label}
              </button>
            );
          })}
        </div>
      </header>

      <main className="mx-auto max-w-7xl px-4 py-6 sm:px-6">
        {errorMsg && (
          <div className="mb-4 rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-xs text-red-900">
            {errorMsg}
          </div>
        )}

        {tab === "overview" && <OverviewTab overview={overview} health={health} />}
        {tab === "calls" && (
          <CallsEnquiriesTab auth={auth} calls={calls} enquiries={enquiries} onRefresh={loadDashboard} />
        )}
        {tab === "knowledge" && (
          <KnowledgeBaseTab
            auth={auth}
            documents={documents}
            faqs={faqs}
            college={college}
            onRefresh={loadDashboard}
          />
        )}
        {tab === "settings" && <SettingsTab auth={auth} settings={settings} onRefresh={loadDashboard} />}
        {tab === "playground" && <PlaygroundTab auth={auth} onRefresh={loadDashboard} />}
      </main>
    </div>
  );
}
