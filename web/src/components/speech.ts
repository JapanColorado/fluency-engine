// Audio playback: server-synthesised WAV when available, browser TTS otherwise.

let jaVoice: SpeechSynthesisVoice | null = null;

function pickVoice(): SpeechSynthesisVoice | null {
  if (typeof speechSynthesis === "undefined") return null;
  if (jaVoice) return jaVoice;
  const voices = speechSynthesis.getVoices();
  jaVoice = voices.find((v) => v.lang === "ja-JP") || voices.find((v) => v.lang.startsWith("ja")) || null;
  return jaVoice;
}

export function browserSpeak(text: string, rate = 1): Promise<void> {
  return new Promise((resolve) => {
    if (typeof speechSynthesis === "undefined") return resolve();
    speechSynthesis.cancel();
    const u = new SpeechSynthesisUtterance(text);
    u.lang = "ja-JP";
    u.rate = rate;
    const v = pickVoice();
    if (v) u.voice = v;
    u.onend = () => resolve();
    u.onerror = () => resolve();
    speechSynthesis.speak(u);
  });
}

export function stopAll(audio?: HTMLAudioElement | null) {
  if (audio) audio.pause();
  if (typeof speechSynthesis !== "undefined") speechSynthesis.cancel();
}

export function playUrl(audio: HTMLAudioElement, url: string, rate = 1): Promise<void> {
  return new Promise((resolve, reject) => {
    audio.src = url;
    audio.playbackRate = rate;
    audio.onended = () => resolve();
    audio.onerror = () => reject(new Error("audio failed"));
    audio.play().catch(reject);
  });
}
