import { SILENCE } from './silence';

/** Plays samples of voices, one at a time. */
export class VoiceSampler {
  /** What loads or plays. */
  current: string | null = null;
  loading = false;
  private audio: HTMLAudioElement | null = null;
  private samples = new Map<string, string>();  // Object URLs

  /**
   * Play a sample, or stop the one that plays. In a tap, as Safari wants it.
   * @param key Names the sample: it is loaded once.
   * @return Why it couldn't be loaded; undefined if it plays, or another one was wanted meanwhile.
   */
  async play(key: string, load: () => Promise<Blob>): Promise<unknown> {
    const again = this.current === key;
    this.stop();
    if (again) return undefined;
    this.current = key;
    this.loading = true;
    if (!this.audio) {
      this.audio = new Audio(SILENCE);
      this.audio.play().catch(() => undefined);
    }
    const audio = this.audio;
    try {
      let url = this.samples.get(key);
      if (!url) {
        url = URL.createObjectURL(await load());
        this.samples.set(key, url);
      }
      if (this.current !== key) return undefined;
      audio.src = url;
      audio.onended = () => this.current = null;
      await audio.play();
      return undefined;
    } catch (error) {
      if (this.current !== key) return undefined;
      this.current = null;
      // A browser that wants a new tap for the sound: the next one has the sample already
      return error instanceof DOMException ? undefined : error;
    } finally {
      if (this.current === key || this.current === null) this.loading = false;
    }
  }

  /** The sample is loaded already, so it costs nothing to play it. */
  has(key: string): boolean {
    return this.samples.has(key);
  }

  stop(): void {
    this.audio?.pause();
    if (this.audio) this.audio.onended = null;
    this.current = null;
    this.loading = false;
  }

  close(): void {
    this.stop();
    this.audio = null;
    this.samples.forEach(url => URL.revokeObjectURL(url));
    this.samples.clear();
  }
}
