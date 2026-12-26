import { useCallback, useEffect, useRef, useState } from "react";

/* Voice ordering (bonus): Web Speech API for speech-to-text and text-to-speech. Works in Chrome/Edge. */

// eslint-disable-next-line @typescript-eslint/no-explicit-any
type AnyRecognition = any;

export function useSpeechInput(onFinal: (text: string) => void, lang = "en-IN") {
  const [listening, setListening] = useState(false);
  const [interim, setInterim] = useState("");
  const recRef = useRef<AnyRecognition>(null);
  const w = window as unknown as { SpeechRecognition?: AnyRecognition; webkitSpeechRecognition?: AnyRecognition };
  const Impl = w.SpeechRecognition || w.webkitSpeechRecognition;
  const supported = Boolean(Impl);

  const start = useCallback(() => {
    if (!Impl) return;
    const rec = new Impl();
    rec.lang = lang;
    rec.interimResults = true;
    rec.continuous = false;
    rec.onresult = (e: AnyRecognition) => {
      let text = "";
      let final = false;
      for (let i = e.resultIndex; i < e.results.length; i++) {
        text += e.results[i][0].transcript;
        if (e.results[i].isFinal) final = true;
      }
      setInterim(text);
      if (final) {
        setInterim("");
        onFinal(text.trim());
      }
    };
    rec.onend = () => setListening(false);
    rec.onerror = () => setListening(false);
    recRef.current = rec;
    setListening(true);
    rec.start();
  }, [Impl, lang, onFinal]);

  const stop = useCallback(() => {
    recRef.current?.stop();
    setListening(false);
  }, []);

  useEffect(() => () => recRef.current?.abort?.(), []);
  return { supported, listening, interim, start, stop };
}

export function speak(text: string) {
  if (!("speechSynthesis" in window)) return;
  const clean = text.replace(/[*_#`>|]/g, "").replace(/₹/g, "rupees ").slice(0, 600);
  window.speechSynthesis.cancel();
  const u = new SpeechSynthesisUtterance(clean);
  u.lang = /[\u0900-\u097F]/.test(clean) ? "hi-IN" : "en-IN";
  u.rate = 1.05;
  window.speechSynthesis.speak(u);
}
