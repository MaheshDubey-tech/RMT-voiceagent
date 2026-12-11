"use client";

import { useState } from "react";
import { BookOpen, Globe, Plus, RefreshCw, Trash2, Upload } from "lucide-react";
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
  Textarea,
} from "@/components/ui/primitives";
import {
  adminApi,
  type AuthHeadersConfig,
  type CollegeProfile,
  type FAQItem,
  type KnowledgeDoc,
} from "@/lib/api";

export function KnowledgeBaseTab({
  auth,
  documents,
  faqs,
  college,
  onRefresh,
}: {
  auth: AuthHeadersConfig;
  documents: KnowledgeDoc[];
  faqs: FAQItem[];
  college: CollegeProfile | null;
  onRefresh: () => void;
}) {
  const [uploadTitle, setUploadTitle] = useState("");
  const [uploadCategory, setUploadCategory] = useState("Company Guide");
  const [uploadFile, setUploadFile] = useState<File | null>(null);
  const [urlTitle, setUrlTitle] = useState("");
  const [urlInput, setUrlInput] = useState("");
  const [busyMsg, setBusyMsg] = useState("");

  const [newFaq, setNewFaq] = useState<FAQItem>({
    category: "Company Services",
    language: "en-IN",
    question: "",
    answer: "",
    keywords: [],
    is_approved: true,
    is_active: true,
  });

  const [companyForm, setCompanyForm] = useState<Partial<CollegeProfile>>(college || {});

  async function handleFileUpload(e: React.FormEvent) {
    e.preventDefault();
    if (!uploadFile || !uploadTitle.trim()) return;
    setBusyMsg("Extracting and indexing company document...");
    try {
      const fd = new FormData();
      fd.append("file", uploadFile);
      fd.append("title", uploadTitle.trim());
      fd.append("category", uploadCategory);
      fd.append("language", "en-IN");
      await adminApi.uploadDocument(auth, fd);
      setUploadTitle("");
      setUploadFile(null);
      setBusyMsg("Company document indexed successfully.");
      onRefresh();
    } catch (err) {
      setBusyMsg(err instanceof Error ? err.message : "Upload failed");
    }
  }

  async function handleUrlIngest(e: React.FormEvent) {
    e.preventDefault();
    if (!urlTitle.trim() || !urlInput.trim()) return;
    setBusyMsg("Fetching URL and indexing...");
    try {
      await adminApi.ingestUrl(auth, {
        title: urlTitle.trim(),
        url: urlInput.trim(),
        category: "Website",
        language: "en-IN",
      });
      setUrlTitle("");
      setUrlInput("");
      setBusyMsg("Company webpage indexed.");
      onRefresh();
    } catch (err) {
      setBusyMsg(err instanceof Error ? err.message : "URL ingestion failed");
    }
  }

  async function handleAddFaq(e: React.FormEvent) {
    e.preventDefault();
    if (!newFaq.question || !newFaq.answer) return;
    await adminApi.createFaq(auth, newFaq);
    setNewFaq({
      category: "Company Services",
      language: "en-IN",
      question: "",
      answer: "",
      keywords: [],
      is_approved: true,
      is_active: true,
    });
    onRefresh();
  }

  async function handleSaveCompany(e: React.FormEvent) {
    e.preventDefault();
    await adminApi.updateCollege(auth, companyForm);
    setBusyMsg("Company details updated.");
    onRefresh();
  }

  return (
    <div className="space-y-6">
      {busyMsg && (
        <div className="rounded-lg border border-blue-200 bg-blue-50 px-4 py-2 text-xs text-blue-900">
          {busyMsg}
        </div>
      )}

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2">
              <Upload className="h-4 w-4 text-primary" /> Upload Company Document (PDF / CSV / TXT / MD)
            </CardTitle>
            <CardDescription>Company brochures, lab test tariffs, and OPD instructions</CardDescription>
          </CardHeader>
          <CardContent>
            <form onSubmit={handleFileUpload} className="space-y-3">
              <div>
                <Label>Document Title</Label>
                <Input
                  placeholder="e.g., Lab & Diagnostics Rate Card"
                  value={uploadTitle}
                  onChange={(e) => setUploadTitle(e.target.value)}
                  required
                />
              </div>
              <div>
                <Label>Category</Label>
                <Input value={uploadCategory} onChange={(e) => setUploadCategory(e.target.value)} />
              </div>
              <div>
                <Label>File</Label>
                <Input
                  type="file"
                  accept=".pdf,.csv,.txt,.md"
                  onChange={(e) => setUploadFile(e.target.files?.[0] || null)}
                  required
                />
              </div>
              <Button type="submit" size="sm">
                <Upload className="h-3.5 w-3.5" /> Upload & Index
              </Button>
            </form>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2">
              <Globe className="h-4 w-4 text-primary" /> Index Company Website URL
            </CardTitle>
            <CardDescription>Extract and embed official company webpage content</CardDescription>
          </CardHeader>
          <CardContent>
            <form onSubmit={handleUrlIngest} className="space-y-3">
              <div>
                <Label>Page Title</Label>
                <Input
                  placeholder="e.g., Company Services & Packages"
                  value={urlTitle}
                  onChange={(e) => setUrlTitle(e.target.value)}
                  required
                />
              </div>
              <div>
                <Label>HTTPS URL</Label>
                <Input
                  type="url"
                  placeholder="https://your-company.com/services"
                  value={urlInput}
                  onChange={(e) => setUrlInput(e.target.value)}
                  required
                />
              </div>
              <Button type="submit" size="sm">
                <Globe className="h-3.5 w-3.5" /> Fetch & Index URL
              </Button>
            </form>
          </CardContent>
        </Card>
      </div>

      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2">
            <BookOpen className="h-4 w-4 text-primary" /> Indexed Company Knowledge Sources
          </CardTitle>
          <CardDescription>Approve, deactivate, or re-index knowledge base documents</CardDescription>
        </CardHeader>
        <CardContent className="space-y-2">
          {documents.map((d) => (
            <div
              key={d.id}
              className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-border p-3 text-sm"
            >
              <div>
                <div className="font-medium">{d.title}</div>
                <div className="text-xs text-muted-foreground">
                  {d.source_type.toUpperCase()} • {d.category} • {d.chunk_count} chunks • status: {d.status}
                </div>
              </div>
              <div className="flex items-center gap-2">
                <Badge variant={d.is_approved ? "success" : "warning"}>
                  {d.is_approved ? "Approved" : "Pending"}
                </Badge>
                <Badge variant={d.is_active ? "default" : "secondary"}>
                  {d.is_active ? "Active" : "Inactive"}
                </Badge>
                <Button
                  size="sm"
                  variant="outline"
                  onClick={async () => {
                    await adminApi.reindexDocument(auth, d.id);
                    onRefresh();
                  }}
                >
                  <RefreshCw className="h-3.5 w-3.5" /> Re-index
                </Button>
                <Button
                  size="sm"
                  variant="outline"
                  onClick={async () => {
                    await adminApi.toggleDocument(auth, d.id, { is_approved: !d.is_approved });
                    onRefresh();
                  }}
                >
                  {d.is_approved ? "Unapprove" : "Approve"}
                </Button>
                <Button
                  size="sm"
                  variant="secondary"
                  onClick={async () => {
                    await adminApi.toggleDocument(auth, d.id, { is_active: !d.is_active });
                    onRefresh();
                  }}
                >
                  {d.is_active ? "Deactivate" : "Activate"}
                </Button>
              </div>
            </div>
          ))}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Company Frequently Asked Questions</CardTitle>
          <CardDescription>Approved Q&A entries grounded in company policies</CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="max-h-64 space-y-2 overflow-y-auto">
            {faqs.map((f) => (
              <div key={f.id} className="flex items-start justify-between gap-2 rounded-lg border border-border p-2.5 text-xs">
                <div>
                  <div className="font-semibold">{f.question}</div>
                  <div className="text-muted-foreground">{f.answer}</div>
                </div>
                {f.id && (
                  <Button
                    size="sm"
                    variant="ghost"
                    onClick={async () => {
                      await adminApi.deleteFaq(auth, f.id!);
                      onRefresh();
                    }}
                  >
                    <Trash2 className="h-3.5 w-3.5 text-destructive" />
                  </Button>
                )}
              </div>
            ))}
          </div>
          <form onSubmit={handleAddFaq} className="space-y-2 border-t border-border pt-3">
            <Input
              placeholder="Customer Question"
              value={newFaq.question}
              onChange={(e) => setNewFaq({ ...newFaq, question: e.target.value })}
              required
            />
            <Textarea
              placeholder="Verified Company Answer"
              value={newFaq.answer}
              onChange={(e) => setNewFaq({ ...newFaq, answer: e.target.value })}
              required
            />
            <Button type="submit" size="sm">
              <Plus className="h-3.5 w-3.5" /> Add FAQ
            </Button>
          </form>
        </CardContent>
      </Card>

      {college && (
        <Card>
          <CardHeader>
            <CardTitle>Company Profile & Contact Details</CardTitle>
          </CardHeader>
          <CardContent>
            <form onSubmit={handleSaveCompany} className="grid grid-cols-1 gap-3 md:grid-cols-2">
              <div>
                <Label>Company Name</Label>
                <Input
                  value={companyForm.name ?? college.name}
                  onChange={(e) => setCompanyForm({ ...companyForm, name: e.target.value })}
                />
              </div>
              <div>
                <Label>OPD Hours</Label>
                <Input
                  value={companyForm.office_hours ?? college.office_hours}
                  onChange={(e) => setCompanyForm({ ...companyForm, office_hours: e.target.value })}
                />
              </div>
              <div>
                <Label>Company Email</Label>
                <Input
                  value={companyForm.enquiry_email ?? college.enquiry_email ?? ""}
                  onChange={(e) => setCompanyForm({ ...companyForm, enquiry_email: e.target.value })}
                />
              </div>
              <div>
                <Label>Company Address</Label>
                <Input
                  value={companyForm.address ?? college.address ?? ""}
                  onChange={(e) => setCompanyForm({ ...companyForm, address: e.target.value })}
                />
              </div>
              <div className="md:col-span-2">
                <Button type="submit" size="sm">
                  Save Company Profile
                </Button>
              </div>
            </form>
          </CardContent>
        </Card>
      )}
    </div>
  );
}
