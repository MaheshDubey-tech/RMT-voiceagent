"use client";

import { useState } from "react";
import { AlertTriangle, Mic, MicOff, Send, Volume2 } from "lucide-react";
import {
  Badge,
  Button,
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
  Input,
} from "@/components/ui/primitives";
import { adminApi, type AuthHeadersConfig } from "@/lib/api";

interface ChatTurn {
  role: "user" | "agent";
  text: string;
  language?: string;
  grounded?: boolean;
  latency_ms?: number;
  audioBase64?: string | null;
}

export function PlaygroundTab({
  auth,
  onRefresh,
}: {
  auth: AuthHeadersConfig;
  onRefresh?: () => void;
}) {
  const [sessionId, setSessionId] = useState<string | undefined>(undefined);
  const [language, setLanguage] = useState("en-IN");
  const [input, setInput] = useState("");
  const [withVoiceOut, setWithVoiceOut] = useState(true);
  const [listening, setListening] = useState(false);
  const [sending, setSending] = useState(false);
  const [turns, setTurns] = useState<ChatTurn[]>([]);

  function playBase64Wav(b64: string) {
    const audio = new Audio(`data:audio/wav;base64,${b64}`);
    audio.play().catch(() => {});
  }

  async function sendMessage(text: string) {
    const trimmed = text.trim();
    if (!trimmed || sending) return;
    setSending(true);
    setTurns((prev) => [...prev, { role: "user", text: trimmed }]);
    setInput("");

    try {
      const res = await adminApi.playgroundTurn(auth, {
        session_id: sessionId,
        message: trimmed,
        language,
        include_tts_audio: withVoiceOut,
      });
      setSessionId(res.session_id);
      setTurns((prev) => [
        ...prev,
        {
          role: "agent",
          text: res.reply_text,
          language: res.language,
          grounded: res.grounded,
          latency_ms: res.latency_ms,
          audioBase64: res.audio_wav_base64,
        },
      ]);
      if (res.audio_wav_base64) {
        playBase64Wav(res.audio_wav_base64);
      }
    } catch (err) {
      setTurns((prev) => [
        ...prev,
        {
          role: "agent",
          text: err instanceof Error ? err.message : "Failed to reach backend",
          grounded: false,
        },
      ]);
    } finally {
      setSending(false);
    }
  }

  function startBrowserMic() {
    const SpeechRec =
      (window as unknown as { SpeechRecognition?: new () => unknown; webkitSpeechRecognition?: new () => unknown })
        .SpeechRecognition ||
      (window as unknown as { webkitSpeechRecognition?: new () => unknown }).webkitSpeechRecognition;

    if (!SpeechRec) {
      alert("Your browser does not support Web Speech API microphone recognition. Use Chrome/Edge or type below.");
      return;
    }

    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    const rec = new (SpeechRec as any)();
    rec.lang = language;
    rec.interimResults = false;
    rec.maxAlternatives = 1;
    setListening(true);
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    rec.onresult = (event: any) => {
      const spoken = event.results?.[0]?.[0]?.transcript || "";
      setListening(false);
      if (spoken) {
        sendMessage(spoken);
      }
    };
    rec.onerror = () => setListening(false);
    rec.onend = () => setListening(false);
    rec.start();
  }

  return (
    <div className="space-y-4">
      <div className="flex items-center gap-3 rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-xs text-amber-900">
        <AlertTriangle className="h-4 w-4 shrink-0" />
        <div>
          <strong>SIMULATED RMT CALL PLAYGROUND:</strong> Explore company services, qualify an enquiry, switch languages, and hear Sarvam TTS. Sessions are marked <code>is_simulated=true</code> separately from live Plivo calls.
        </div>
      </div>

      <Card>
        <CardHeader className="flex flex-row flex-wrap items-center justify-between gap-3">
          <div>
            <CardTitle>Interactive RMT Voice Agent</CardTitle>
            <CardDescription>Test English, Hindi, Marathi, or code-mixed company enquiries</CardDescription>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <select
              value={language}
              onChange={(e) => setLanguage(e.target.value)}
              className="h-8 rounded-lg border border-input bg-background px-2 text-xs"
            >
              <option value="en-IN">English (en-IN)</option>
              <option value="hi-IN">Hindi (hi-IN)</option>
              <option value="mr-IN">Marathi (mr-IN)</option>
            </select>
            <label className="flex items-center gap-1.5 text-xs">
              <input
                type="checkbox"
                checked={withVoiceOut}
                onChange={(e) => setWithVoiceOut(e.target.checked)}
              />
              Play TTS Audio
            </label>
            <Button
              size="sm"
              variant="outline"
              onClick={() => {
                setSessionId(undefined);
                setTurns([]);
              }}
            >
              New Call Session
            </Button>
          </div>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="flex flex-wrap gap-2">
            {[
              "What services does Rainbow Media Tech provide?",
              "I run a real estate business in Mumbai and need more qualified leads. Can you help?",
              "Aapke video reel packages mein kya include hota hai?",
              "Can I speak with a human about an AI voice agent?",
            ].map((sample) => (
              <Button key={sample} size="sm" variant="secondary" onClick={() => sendMessage(sample)}>
                {sample}
              </Button>
            ))}
          </div>

          <div className="min-h-[280px] max-h-[420px] space-y-3 overflow-y-auto rounded-xl border border-border bg-muted/20 p-4">
            {turns.length === 0 && (
              <p className="text-center text-xs text-muted-foreground">
                Send a message or click the microphone button to simulate a customer calling Rainbow Media Tech.
              </p>
            )}
            {turns.map((t, i) => (
              <div
                key={i}
                className={`flex flex-col ${t.role === "user" ? "items-end" : "items-start"}`}
              >
                <div
                  className={`max-w-[82%] rounded-xl px-3.5 py-2.5 text-sm shadow-sm ${
                    t.role === "user"
                      ? "bg-primary text-primary-foreground"
                      : "border border-border bg-card text-foreground"
                  }`}
                >
                  <p>{t.text}</p>
                  {t.role === "agent" && (
                    <div className="mt-2 flex flex-wrap items-center gap-1.5">
                      {t.language && <Badge variant="outline">{t.language}</Badge>}
                      <Badge variant={t.grounded ? "success" : "warning"}>
                        {t.grounded ? "Grounded" : "No KB Match"}
                      </Badge>
                      {typeof t.latency_ms === "number" && (
                        <Badge variant="secondary">{t.latency_ms} ms</Badge>
                      )}
                      {t.audioBase64 && (
                        <Button
                          size="sm"
                          variant="ghost"
                          className="h-6 px-2 text-xs"
                          onClick={() => playBase64Wav(t.audioBase64!)}
                        >
                          <Volume2 className="h-3 w-3" /> Replay
                        </Button>
                      )}
                    </div>
                  )}
                </div>
              </div>
            ))}
          </div>

          <form
            onSubmit={(e) => {
              e.preventDefault();
              sendMessage(input);
            }}
            className="flex items-center gap-2"
          >
            <Button
              type="button"
              variant={listening ? "destructive" : "outline"}
              onClick={startBrowserMic}
              title="Speak via browser microphone"
            >
              {listening ? <MicOff className="h-4 w-4" /> : <Mic className="h-4 w-4" />}
              {listening ? "Listening..." : "Mic"}
            </Button>
            <Input
              placeholder="Ask about RMT services, pricing, or a consultation..."
              value={input}
              onChange={(e) => setInput(e.target.value)}
            />
            <Button type="submit" disabled={sending || !input.trim()}>
              <Send className="h-4 w-4" /> Send
            </Button>
          </form>
        </CardContent>
      </Card>
    </div>
  );
}
